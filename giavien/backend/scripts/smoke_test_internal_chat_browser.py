"""Exercise the built React app in headless Chrome with an isolated DB schema.

Requires Chrome, websockets (uvicorn[standard]), and a frontend production build.
Uses two browser contexts; no real personnel accounts are changed.
"""

import asyncio
import base64
import io
from contextlib import ExitStack, asynccontextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from websockets.sync.client import connect

from api.routes.auth import router as auth_router, user_to_token_response
from core.config import get_settings
from core.security import create_access_token
from db.models.users import User
from realtime.connection_manager import manager
from services.internal_chat_service import InternalChatService
from db.models.internal_chat import InternalAttachment
from sqlalchemy import select
from tests.test_internal_chat import InternalChatIntegrationTest


class DevTools:
    def __init__(self, url):
        self.ws = connect(url, proxy=None, max_size=10_000_000)
        self.counter = 0
        self.errors = []

    def call(self, method, params=None, session=None):
        self.counter += 1
        identifier = self.counter
        command = {"id": identifier, "method": method, "params": params or {}}
        if session:
            command["sessionId"] = session
        self.ws.send(json.dumps(command))
        while True:
            event = json.loads(self.ws.recv(timeout=15))
            if event.get("method") == "Runtime.exceptionThrown":
                self.errors.append(event["params"]["exceptionDetails"].get("text", "JS error"))
            if event.get("id") != identifier:
                continue
            if "error" in event:
                raise RuntimeError(event["error"])
            return event.get("result", {})

    def evaluate(self, session, expression):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True}, session)
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"].get("text", "Browser evaluation failed"))
        return result.get("result", {}).get("value")

    def wait(self, session, expression, timeout=12):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.evaluate(session, f"Boolean({expression})"):
                return
            time.sleep(0.1)
        debug_dir = get_settings().import_dir / "chat-ui-review"
        debug_dir.mkdir(parents=True, exist_ok=True)
        snapshot = self.call("Page.captureScreenshot", {"format": "png"}, session)
        (debug_dir / "timeout.png").write_bytes(base64.b64decode(snapshot["data"]))
        (debug_dir / "timeout.html").write_text(self.evaluate(session, "document.body.innerHTML"), encoding="utf-8")
        raise AssertionError(f"Browser condition timed out: {expression}")


def main():
    chrome = os.environ.get("CHAT_TEST_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not Path(chrome).is_file():
        raise RuntimeError("Set CHAT_TEST_CHROME to Chrome/Edge executable")
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError("Run npm run build in frontend first")
    fixture = InternalChatIntegrationTest
    fixture.setUpClass()
    case = fixture("test_acl_colleagues_and_conversation_guessing")
    browser = server = tools = None
    try:
        case.setUp()
        with fixture.factory() as db:
            db.add(User(id=7, full_name="New department colleague", role="user", kpi_role_template="SPECIALIST",
                        organization_role="SPECIALIST", department_id=10, is_active=True))
            db.commit()
            room = InternalChatService(db).create_direct(1, 2)
            identities = {}
            for user_id in (1, 2):
                token = create_access_token({"sub": str(user_id)})
                info = user_to_token_response(db.get(User, user_id), token).model_dump()
                info.pop("access_token")
                identities[user_id] = (token, info)
        app = fixture.app
        app.include_router(auth_router, prefix="/api")

        # Keep the host Copilot page empty: only internal chat is exercised here.
        @app.get("/api/conversations")
        def empty_copilot_conversations():
            return []

        @app.get("/api/kpi/dashboard")
        def empty_kpi_dashboard():
            return None

        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
        app.mount("/pdfjs", StaticFiles(directory=dist / "pdfjs"), name="pdfjs")

        @app.get("/{path:path}")
        def frontend(path: str):
            return FileResponse(dist / "index.html")

        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        get_settings().cors_origins += "," + origin
        loop_holder = []

        @asynccontextmanager
        async def save_loop(_app):
            loop_holder.append(asyncio.get_running_loop())
            yield

        app.router.lifespan_context = save_loop

        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        # This generated directory contains only this test browser's profile.
        with ExitStack() as cleanup:
            profile = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="internal-chat-browser-", ignore_cleanup_errors=True))
            browser = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            def stop_browser():
                if browser and browser.poll() is None:
                    try:
                        if tools:
                            tools.call("Browser.close")
                        else:
                            browser.terminate()
                        browser.wait(timeout=10)
                    except Exception:
                        browser.kill()
                        browser.wait(timeout=5)
            cleanup.callback(stop_browser)
            active_port = Path(profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 15
            while not active_port.is_file() and time.monotonic() < deadline:
                time.sleep(0.1)
            lines = active_port.read_text().splitlines()
            tools = DevTools(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
            pages = {}
            contexts = {}

            def open_chat(session, peer):
                tools.wait(session, "!!document.querySelector('.header-chat-trigger')")
                tools.evaluate(session, "document.querySelector('.header-chat-trigger').click()")
                tools.wait(session, f"!!document.querySelector('.chat-quick-person[data-peer-id=\"{peer}\"]')")
                assert tools.evaluate(session, "document.querySelectorAll('.chat-quick-person').length === 2")
                if peer == 2:
                    screenshot_dir = get_settings().import_dir / "chat-ui-review"
                    screenshot_dir.mkdir(parents=True, exist_ok=True)
                    snapshot = tools.call("Page.captureScreenshot", {"format": "png"}, session)
                    (screenshot_dir / "chat-inbox-desktop.png").write_bytes(base64.b64decode(snapshot["data"]))
                tools.evaluate(session, f"document.querySelector('.chat-quick-person[data-peer-id=\"{peer}\"]').click()")
                tools.wait(session, "!!document.querySelector('textarea[aria-label=\"Nội dung tin nhắn\"]')")
                tools.wait(session, "!document.querySelector('.internal-chat-messages .ant-spin')")
                assert tools.evaluate(session, "document.querySelectorAll('.internal-chat-upload').length === 1")
                assert tools.evaluate(session, "!document.querySelector('.chat-quick-heading,.internal-chat-peer-copy small,button[aria-label=\"Tải lại tin nhắn\"]')")
                assert tools.evaluate(session, "!document.querySelector('.internal-chat-drawer').innerText.includes('Chat nội bộ')")
                assert tools.evaluate(session, "!document.querySelector('.internal-chat-upload-tray')")
                assert tools.evaluate(session, "(() => {const a=document.querySelector('.internal-chat-attach-button').getBoundingClientRect();const t=document.querySelector('.internal-chat-composer textarea').getBoundingClientRect();return a.right<=t.left && a.width<=36 && Math.abs(a.bottom-t.bottom)<8;})()"), "Compact attachment button should sit left of the input"

            for user_id, (token, info) in identities.items():
                context = tools.call("Target.createBrowserContext")["browserContextId"]
                contexts[user_id] = context
                target = tools.call("Target.createTarget", {"url": "about:blank", "browserContextId": context})["targetId"]
                session = tools.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
                pages[user_id] = session
                tools.call("Page.enable", session=session)
                tools.call("Runtime.enable", session=session)
                tools.call("Network.enable", session=session)
                tools.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000,
                    "deviceScaleFactor": 1, "mobile": False}, session)
                source = f"if(location.origin==={json.dumps(origin)}){{localStorage.setItem('kpi_access_token',{json.dumps(token)});localStorage.setItem('kpi_user',{json.dumps(json.dumps(info))});}}"
                tools.call("Page.addScriptToEvaluateOnNewDocument", {"source": source}, session)
                tools.call("Page.navigate", {"url": origin + "/copilot"}, session)
                open_chat(session, 2 if user_id == 1 else 1)
                assert tools.evaluate(session, "![...document.querySelectorAll('.app-sidebar .ant-menu-item')].some(e=>e.textContent.includes('Chat nội bộ'))")

            a, b = pages[1], pages[2]

            if "--geometry-only" in sys.argv:
                geometry = """(() => {
                    const panel=document.querySelector('.internal-chat-drawer');
                    const wrapper=panel.closest('.ant-drawer-content-wrapper');
                    const r=panel.getBoundingClientRect();
                    const s=getComputedStyle(wrapper);
                    return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height,
                        hostScroll:document.querySelector('.app-content').scrollTop,
                        bodyWidth:document.body.clientWidth,windowScroll:scrollY,
                        wrapperRadius:s.borderTopLeftRadius,wrapperShadow:s.boxShadow};
                })()"""
                for width, height in ((1440, 900), (1440, 600), (1366, 768), (1280, 720), (1024, 768), (768, 1024), (767, 900), (390, 844)):
                    tools.call("Emulation.setDeviceMetricsOverride", {"width":width,"height":height,"deviceScaleFactor":1,"mobile":width<768}, b)
                    tools.evaluate(b, "new Promise(resolve=>setTimeout(resolve,400))")
                    baseline = tools.evaluate(b, geometry)
                    for cycle in range(3):
                        for icon in ("expand", "shrink"):
                            frames = tools.evaluate(b, """(async () => {
                                document.querySelector('.internal-chat-header .anticon-""" + icon + """').closest('button').click();
                                const frames=[]; const start=performance.now();
                                do {await new Promise(requestAnimationFrame);frames.push(""" + geometry + """);} while(performance.now()-start<400);
                                return frames;
                            })()""")
                            if cycle==0:
                                print(f"GEOMETRY {width}x{height} {icon}: " + json.dumps({label:[frame[key] for key in ("x","y","right","bottom","width")] for label,frame in (("before",baseline),("first",frames[0]),("last",frames[-1]))}), flush=True)
                            for frame in frames:
                                assert all(abs(frame[key]-baseline[key])<1 for key in ("y","right","bottom")), ("Resizing moved the panel anchor",baseline,frame)
                                assert frame["hostScroll"]==baseline["hostScroll"] and frame["bodyWidth"]==baseline["bodyWidth"] and frame["windowScroll"]==baseline["windowScroll"], "Resizing moved the host page"
                                assert frame["x"]>=-1 and frame["right"]<=width+1 and frame["bottom"]<=height+1, ("Panel extends outside viewport",frame)
                            if icon=="shrink":
                                assert abs(frames[-1]["width"]-baseline["width"])<1, "Compact width was not restored"
                    assert baseline["wrapperShadow"]=="none" or baseline["wrapperRadius"]!="0px", "Square wrapper shadow leaks around rounded content"
                    review_dir = get_settings().import_dir / "chat-ui-review"
                    review_dir.mkdir(parents=True, exist_ok=True)
                    shot=tools.call("Page.captureScreenshot", {"format":"png"}, b)
                    (review_dir/f"chat-geometry-{width}.png").write_bytes(base64.b64decode(shot["data"]))
                    print(f"PASS: {width}x{height} panel keeps its top/right/bottom anchor across every resize frame",flush=True)
                assert not tools.errors,tools.errors
                tools.call("Browser.close")
                browser.wait(timeout=10)
                browser=None
                return

            if "--filters-only" in sys.argv:
                # Reproduce the populated inbox, rather than testing only two peers.
                with fixture.factory() as db:
                    db.add_all([User(id=uid, full_name=f"Department colleague {uid}", role="user",
                        kpi_role_template="SPECIALIST", organization_role="SPECIALIST",
                        department_id=10, is_active=True) for uid in range(100, 118)])
                    db.commit()
                    InternalChatService(db).send(1, room["id"], "12345678-1234-4123-8123-123456789abc", "Unread filter check")
                tools.evaluate(b, "document.querySelector('.internal-chat-drawer .chat-close-conversation').click()")
                tools.wait(b, "!document.querySelector('.internal-chat-drawer') || document.querySelector('.internal-chat-drawer').closest('.ant-drawer-content-wrapper').classList.contains('ant-drawer-content-wrapper-hidden')")
                for width, height in ((1440, 600), (1024, 768), (390, 844)):
                    tools.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                        "deviceScaleFactor": 1, "mobile": width < 768}, b)
                    tools.evaluate(b, "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                    tools.evaluate(b, "document.querySelector('.header-chat-trigger').click()")
                    tools.wait(b, "document.querySelectorAll('.chat-quick-person').length === 20")
                    tools.evaluate(b, "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                    tools.wait(b, "(() => {const e=document.querySelector('.header-chat-popover:not(.ant-popover-hidden)');const s=getComputedStyle(e);return s.animationName==='none' && s.transform==='none' && Math.abs(e.getBoundingClientRect().width-Math.min(390,innerWidth-24))<1;})()")
                    bounds = "(() => {const r=document.querySelector('.header-chat-popover:not(.ant-popover-hidden)').getBoundingClientRect();const t=document.querySelector('.header-chat-trigger').getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom,triggerBottom:t.bottom,triggerX:t.x,bodyWidth:document.body.clientWidth,windowScroll:scrollY,scroll:document.querySelector('.app-content').scrollTop};})()"
                    baseline = tools.evaluate(b, bounds)
                    for mode in ("unread", "all", "unread", "all"):
                        index = 0 if mode == "all" else 1
                        tools.evaluate(b, f"document.querySelectorAll('.chat-quick-tools .ant-segmented-item')[{index}].click()")
                        tools.wait(b, f"document.querySelectorAll('.chat-quick-person').length === {20 if mode == 'all' else 1}")
                        assert tools.evaluate(b, "!document.querySelector('.chat-quick-person .ant-badge-count,.chat-unread-pill') && !!document.querySelector('.chat-quick-person .chat-unread-dot')"), "Unread contacts should use red dots without counts"
                        tools.evaluate(b, "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                        actual = tools.evaluate(b, bounds)
                        print(f"FILTER {width} {mode}: {json.dumps(actual)}", flush=True)
                        assert actual["y"] >= actual["triggerBottom"] - 1, ("Inbox flipped above the header", actual)
                        assert actual["bottom"] <= height + 1, ("Inbox overflows below viewport", actual)
                        assert abs(actual["x"] - baseline["x"]) < 1 and abs(actual["y"] - baseline["y"]) < 1, ("Switching filters moved the anchor", baseline, actual)
                        assert abs(actual["height"] - baseline["height"]) < 1, "Switching filters resized the inbox"
                        assert actual["bodyWidth"] == baseline["bodyWidth"] and actual["windowScroll"] == baseline["windowScroll"] and actual["triggerX"] == baseline["triggerX"], "Switching filters shifted the page or header"
                        assert actual["scroll"] == baseline["scroll"], "Switching filters scrolled the host page"
                    tools.evaluate(b, "document.querySelector('.chat-quick-list').scrollTop=10000")
                    tools.wait(b, "document.querySelector('.chat-quick-list').scrollTop > 0")
                    assert tools.evaluate(b, bounds) == baseline, "Scrolling contacts changed the anchor or host page"
                    review_dir = get_settings().import_dir / "chat-ui-review"
                    review_dir.mkdir(parents=True, exist_ok=True)
                    shot = tools.call("Page.captureScreenshot", {"format":"png"}, b)
                    (review_dir / f"chat-filters-{width}.png").write_bytes(base64.b64decode(shot["data"]))
                    tools.evaluate(b, "document.querySelector('.header-chat-trigger').click()")
                    tools.wait(b, "!document.querySelector('.header-chat-popover:not(.ant-popover-hidden)')")
                    print(f"PASS: {width}px populated inbox switches All/Unread without moving its anchor or host page", flush=True)
                assert not tools.errors, tools.errors
                tools.call("Browser.close")
                browser.wait(timeout=10)
                browser = None
                return

            if "--header-only" in sys.argv:
                # A scrolling host page must retain its coordinates when the inbox
                # or conversation opens. Test actual hover as well as click.
                with fixture.factory() as db:
                    service = InternalChatService(db)
                    service.send(1, room["id"], "12345678-1234-4123-8123-123456789001", "Mình gửi bạn bản tổng hợp công việc tuần này nhé.")
                    service.send(2, room["id"], "12345678-1234-4123-8123-123456789002", "Mình nhận được rồi, cảm ơn bạn. Mình sẽ xem lại và phản hồi trong chiều nay.")
                tools.call("Page.navigate", {"url": origin + "/copilot?chat-review=1#resize"}, b)
                open_chat(b, 1)
                resize_file = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="chat-resize-"))) / "resize.txt"
                resize_file.write_text("Keep this selected attachment while resizing", encoding="utf-8")
                for width, height in ((1440, 1000), (390, 844)):
                    tools.evaluate(b, "document.querySelector('.internal-chat-drawer .chat-close-conversation')?.click()")
                    tools.wait(b, "!document.querySelector('textarea[aria-label=\"Nội dung tin nhắn\"]')")
                    tools.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                        "deviceScaleFactor": 1, "mobile": width < 768}, b)
                    tools.evaluate(b, "(() => {let spacer=document.getElementById('chat-scroll-test');if(!spacer){spacer=document.createElement('div');spacer.id='chat-scroll-test';spacer.style.height='1600px';document.querySelector('.app-content').append(spacer);}document.querySelector('.app-content').scrollTop=160;})()")
                    tools.wait(b, "document.querySelector('.app-content').scrollTop === 160")
                    snapshot = "JSON.stringify({rects:['.app-header','.app-content','.header-chat-trigger','.app-header__datetime'].map(s=>{const r=document.querySelector(s).getBoundingClientRect();return [r.x,r.y,r.width,r.height];}),scroll:document.querySelector('.app-content').scrollTop,windowScroll:scrollY,bodyWidth:document.body.clientWidth,bodyOverflow:document.body.style.overflow})"
                    baseline = tools.evaluate(b, snapshot)
                    trigger = tools.evaluate(b, "(() => {const r=document.querySelector('.header-chat-trigger').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()")
                    tools.call("Input.dispatchMouseEvent", {"type":"mouseMoved",**trigger}, b)
                    tools.evaluate(b, "document.querySelector('.header-chat-trigger').click()")
                    tools.wait(b, "!!document.querySelector('.header-chat-popover:not(.ant-popover-hidden) .chat-quick-person')")
                    tools.wait(b, "getComputedStyle(document.querySelector('.header-chat-popover:not(.ant-popover-hidden)')).animationName === 'none'")
                    actual = tools.evaluate(b, snapshot)
                    assert actual == baseline, ("Opening the inbox moved the host page", baseline, actual)
                    assert tools.evaluate(b, "(() => {const e=document.querySelector('.header-chat-trigger');return e.textContent.trim()==='Chat' && e.querySelector('span:not(.anticon)').getBoundingClientRect().right<=e.querySelector('.anticon').getBoundingClientRect().left && getComputedStyle(e.querySelector('.anticon')).color==='rgb(213, 34, 59)';})()"), "Chat label/icon order or red color incorrect"
                    tools.wait(b, "(() => {const r=document.querySelector('.header-chat-popover:not(.ant-popover-hidden)').getBoundingClientRect();return r.left>=0 && r.right<=innerWidth;})()")
                    if width > 768:
                        assert tools.evaluate(b, "document.querySelector('.header-chat-trigger').getBoundingClientRect().right < document.querySelector('.app-header__datetime').getBoundingClientRect().left")
                        tools.wait(b, "Math.abs(document.querySelector('.header-chat-popover:not(.ant-popover-hidden)').getBoundingClientRect().left-document.querySelector('.header-chat-anchor').getBoundingClientRect().left)<2")
                    review_dir = get_settings().import_dir / "chat-ui-review"
                    review_dir.mkdir(parents=True, exist_ok=True)
                    shot = tools.call("Page.captureScreenshot", {"format":"png"}, b)
                    (review_dir / f"header-chat-fixed-{width}.png").write_bytes(base64.b64decode(shot["data"]))
                    tools.evaluate(b, "document.querySelector('.chat-quick-person[data-peer-id=\"1\"]').click()")
                    tools.wait(b, "!!document.querySelector('textarea[aria-label=\"Nội dung tin nhắn\"]')")
                    tools.wait(b, "!document.querySelector('.header-chat-popover:not(.ant-popover-hidden)')")
                    actual = tools.evaluate(b, snapshot)
                    assert actual == baseline, ("Opening the conversation moved the host page", baseline, actual)
                    assert tools.evaluate(b, "!document.querySelector('.internal-chat-drawer .ant-drawer-mask')")
                    tools.wait(b, "!document.querySelector('.internal-chat-messages .ant-spin') && !!document.querySelector('.internal-chat-bubble')")
                    tools.evaluate(b, "document.querySelector('button[aria-label=\"Tài liệu đã chia sẻ\"]').click()")
                    tools.wait(b, "!!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
                    actual = tools.evaluate(b, snapshot)
                    assert actual == baseline, ("Opening documents moved the host page", baseline, actual)
                    tools.evaluate(b, "document.querySelector('.chat-documents-drawer .ant-drawer-close').click()")
                    tools.wait(b, "!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
                    print(f"PASS: {width}px header label/order/red icon, stable hover/inbox/drawer/documents coordinates, retained scroll and viewport bounds", flush=True)
                    tools.wait(b, "!document.querySelector('.chat-documents-drawer') || !!document.querySelector('.chat-documents-drawer .ant-drawer-content-wrapper-hidden')")
                    assert tools.evaluate(b, "document.querySelector('.internal-chat-composer textarea').getBoundingClientRect().height <= 38"), "Empty composer should stay compact"
                    tools.evaluate(b, "(() => {const e=document.querySelector('.internal-chat-composer textarea');window.resizeComposer=e;window.resizeUrl=location.href;Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,'Resize draft');e.dispatchEvent(new Event('input',{bubbles:true}));})()")
                    document_node = tools.call("DOM.getDocument", session=b)["root"]["nodeId"]
                    picker_node = tools.call("DOM.querySelector", {"nodeId": document_node, "selector": ".internal-chat-upload input[type=file]"}, b)["nodeId"]
                    tools.call("DOM.setFileInputFiles", {"nodeId": picker_node, "files": [str(resize_file)]}, b)
                    tools.wait(b, "document.querySelector('.internal-chat-upload-list')?.textContent.includes('resize.txt')")
                    for cycle in range(2):
                        tools.evaluate(b, "document.querySelector('button[aria-label=\"Mở rộng cuộc trò chuyện\"]').click()")
                        tools.wait(b, "!!document.querySelector('button[aria-label=\"Thu nhỏ cuộc trò chuyện\"]')")
                        assert tools.evaluate(b, "location.href === window.resizeUrl && window.resizeComposer === document.querySelector('.internal-chat-composer textarea')"), "Expansion must keep the URL and mounted composer"
                        assert tools.evaluate(b, snapshot) == baseline, "Expansion moved the host page or header"
                        assert tools.evaluate(b, "getComputedStyle(document.querySelector('.internal-chat-drawer').closest('.ant-drawer')).outlineStyle === 'none'"), "Expanded container should not draw a page-wide focus outline"
                        if width > 768:
                            tools.wait(b, "document.querySelector('.internal-chat-drawer--expanded').getBoundingClientRect().width > 900")
                        tools.wait(b, "document.querySelectorAll('.internal-chat-upload').length === 1")
                        assert tools.evaluate(b, "document.querySelector('.internal-chat-composer textarea').value === 'Resize draft' && document.querySelector('.internal-chat-upload-list').textContent.includes('resize.txt')")
                        if cycle == 0:
                            shot = tools.call("Page.captureScreenshot", {"format":"png"}, b)
                            (review_dir / f"chat-overlay-expanded-{width}.png").write_bytes(base64.b64decode(shot["data"]))
                            tools.evaluate(b, "document.querySelector('button[aria-label=\"Tài liệu đã chia sẻ\"]').click()")
                            tools.wait(b, "!!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
                            assert tools.evaluate(b, snapshot) == baseline, "Expanded shared documents shifted the host page"
                            tools.wait(b, "(() => {const r=document.querySelector('.chat-documents-drawer .ant-drawer-content-wrapper').getBoundingClientRect();return r.left>=0 && r.right<=innerWidth;})()")
                            tools.evaluate(b, "document.querySelector('.chat-documents-drawer .ant-drawer-close').click()")
                            tools.wait(b, "!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
                            tools.wait(b, "!document.querySelector('.chat-documents-drawer') || !!document.querySelector('.chat-documents-drawer .ant-drawer-content-wrapper-hidden')")
                        tools.evaluate(b, "document.querySelector('button[aria-label=\"Thu nhỏ cuộc trò chuyện\"]').click()")
                        tools.wait(b, "!!document.querySelector('button[aria-label=\"Mở rộng cuộc trò chuyện\"]')")
                        assert tools.evaluate(b, "location.href === window.resizeUrl && window.resizeComposer === document.querySelector('.internal-chat-composer textarea')"), "Minimizing must keep the URL and composer"
                        assert tools.evaluate(b, snapshot) == baseline, "Minimizing moved the host page or header"
                        assert tools.evaluate(b, "document.querySelector('.internal-chat-drawer .internal-chat-peer-copy').textContent === 'Person 1'")
                        assert tools.evaluate(b, "document.querySelector('.internal-chat-composer textarea').value === 'Resize draft' && document.querySelector('.internal-chat-upload-list').textContent.includes('resize.txt')")
                        tools.wait(b, "document.querySelectorAll('.internal-chat-upload').length === 1")
                    shot = tools.call("Page.captureScreenshot", {"format":"png"}, b)
                    (review_dir / f"chat-overlay-compact-{width}.png").write_bytes(base64.b64decode(shot["data"]))
                    tools.evaluate(b, "document.querySelector('.internal-chat-attach-button').dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))")
                    tools.wait(b, "[...document.querySelectorAll('.ant-tooltip:not(.ant-tooltip-hidden) .ant-tooltip-inner')].some(e=>e.textContent.includes('Đính kèm tài liệu'))")
                    assert tools.evaluate(b, "![...document.querySelectorAll('.ant-tooltip-inner')].some(e=>e.textContent.includes('100 MB'))")
                    tools.evaluate(b, "document.querySelector('.internal-chat-composer .ant-btn-primary').click()")
                    tools.wait(b, "document.querySelector('.internal-chat-composer textarea').value === '' && [...document.querySelectorAll('.internal-chat-message')].at(-1)?.textContent.includes('Đã gửi')")
                    assert tools.evaluate(b, "[...document.querySelectorAll('.internal-chat-bubble')].at(-1).textContent === 'Resize draft'")
                    assert tools.evaluate(b, "document.querySelector('.internal-chat-upload-list').textContent.includes('resize.txt')")
                    print(f"PASS: {width}px overlay expand/minimize keeps URL, host coordinates, selected conversation, draft and attachment; compact composer and no size-limit tooltip", flush=True)
                tools.call("Page.navigate", {"url": origin + f"/internal-chat?conversation={room['id']}"}, b)
                tools.wait(b, "!!document.querySelector('button[aria-label=\"Thu nhỏ cuộc trò chuyện\"]')")
                tools.evaluate(b, "document.querySelector('button[aria-label=\"Thu nhỏ cuộc trò chuyện\"]').click()")
                tools.wait(b, "location.pathname === '/copilot' && !!document.querySelector('.internal-chat-drawer .internal-chat-peer-copy')")
                print("PASS: direct chat link can also minimize into a conversation drawer", flush=True)
                assert not tools.errors, tools.errors
                tools.call("Browser.close")
                browser.wait(timeout=10)
                browser = None
                return

            def compose(value):
                tools.evaluate(a, "(() => {const e=document.querySelector('textarea[aria-label=\"Nội dung tin nhắn\"]');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e," + json.dumps(value) + ");e.dispatchEvent(new Event('input',{bubbles:true}));})()")

            async def disconnect_b():
                for connection in tuple(manager.connections):
                    if connection.user_id == 2:
                        await connection.websocket.close(code=1012)

            tools.call("Network.emulateNetworkConditions", {"offline": True, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)
            asyncio.run_coroutine_threadsafe(disconnect_b(), loop_holder[0]).result(timeout=5)
            compose("First message while the empty room is offline")
            tools.evaluate(a, "document.querySelector('.internal-chat-composer .ant-btn-primary').click()")
            tools.wait(a, "document.body.innerText.includes('Đã gửi')")
            tools.call("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)
            tools.wait(b, "document.querySelectorAll('.internal-chat-bubble').length === 1", timeout=20)
            print("PASS: reconnect from an initially empty conversation")

            compose("Xin chào <script>window.chatInjected=true</script>")
            tools.wait(b, "document.body.innerText.includes('Person 1 đang nhập')")
            tools.evaluate(a, "document.querySelector('.internal-chat-composer .ant-btn-primary').click()")
            tools.wait(b, "document.querySelectorAll('.internal-chat-bubble').length === 2")
            assert tools.evaluate(b, "window.chatInjected !== true")
            tools.wait(a, "document.body.innerText.includes('Đã gửi')")
            print("PASS: two browser identities, typing, ACK, realtime, plain text")

            # Disconnect B and hold its network offline while A sends more messages.
            tools.call("Network.emulateNetworkConditions", {"offline": True, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)

            asyncio.run_coroutine_threadsafe(disconnect_b(), loop_holder[0]).result(timeout=5)
            for index in range(3):
                compose(f"Offline message {index}")
                tools.evaluate(a, "document.querySelector('.internal-chat-composer .ant-btn-primary').click()")
                tools.wait(a, f"document.querySelectorAll('.internal-chat-bubble').length === {index + 3}")
            tools.call("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)
            tools.wait(b, "document.querySelectorAll('.internal-chat-bubble').length === 5", timeout=20)
            tools.call("Page.reload", session=b)
            open_chat(b, 1)
            tools.wait(b, "document.querySelectorAll('.internal-chat-bubble').length === 5")
            print("PASS: reconnect catches missed messages; reload keeps history; no duplicates")

            upload_dir = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="internal-chat-upload-"))

            def attach(filename, contents, binary=False):
                upload_path = Path(upload_dir) / filename
                upload_path.write_bytes(contents if binary else contents.encode("utf-8"))
                document = tools.call("DOM.getDocument", session=a)["root"]["nodeId"]
                picker = tools.call("DOM.querySelector", {"nodeId": document,
                    "selector": ".internal-chat-upload input[type=file]"}, a)["nodeId"]
                tools.call("DOM.setFileInputFiles", {"nodeId": picker, "files": [str(upload_path)]}, a)

            attach("photo.png", "not an office file")
            tools.wait(a, "document.body.innerText.includes('không nhận ảnh')")
            assert not tools.evaluate(a, "!!document.querySelector('.internal-chat-upload-list')")
            attach("office.txt", "Preview <script>window.chatFileInjected=true</script>")
            tools.wait(a, "!!document.querySelector('.internal-chat-upload-actions .ant-btn-primary')")
            assert tools.evaluate(a, "document.querySelector('.internal-chat-upload-tray').textContent.includes('office.txt')")
            tools.evaluate(a, "document.querySelector('button[aria-label=\"Bỏ tệp office.txt\"]').click()")
            tools.wait(a, "!document.querySelector('.internal-chat-upload-tray')")
            attach("office.txt", "Preview <script>window.chatFileInjected=true</script>")
            tools.wait(a, "!!document.querySelector('.internal-chat-upload-actions .ant-btn-primary')")
            tools.evaluate(a, "document.querySelector('.internal-chat-upload-actions .ant-btn-primary').click()")
            tools.wait(b, "document.querySelectorAll('.internal-chat-attachment').length === 1")
            tools.wait(a, "!document.querySelector('.internal-chat-upload-list')")
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Xem trước office.txt\"]').click()")
            tools.wait(b, "document.querySelector('.ant-modal pre')?.textContent.includes('<script>')", timeout=20)
            assert tools.evaluate(b, "window.chatFileInjected !== true")
            download_dir = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="internal-chat-download-"))
            tools.call("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": download_dir, "browserContextId": contexts[2]})
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Tải xuống office.txt\"]').click()")
            downloaded = Path(download_dir) / "office.txt"
            deadline = time.monotonic() + 10
            while not downloaded.is_file() and time.monotonic() < deadline:
                time.sleep(0.1)
            assert downloaded.read_text() == "Preview <script>window.chatFileInjected=true</script>"
            print("PASS: upload from picker, reject images, realtime attachment, safe preview, authenticated download")

            # Simulate a full conversation with metadata, not a 1 GB test file.
            with fixture.factory() as db:
                old = db.scalar(select(InternalAttachment).order_by(InternalAttachment.id))
                old.size_bytes = 1_000_000_000
                db.commit()
            tools.call("Network.emulateNetworkConditions", {"offline": True, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)
            asyncio.run_coroutine_threadsafe(disconnect_b(), loop_holder[0]).result(timeout=5)
            attach("latest.txt", "new file")
            tools.wait(a, "!!document.querySelector('.internal-chat-upload-actions .ant-btn-primary')")
            tools.evaluate(a, "document.querySelector('.internal-chat-upload-actions .ant-btn-primary').click()")
            tools.wait(a, "document.querySelectorAll('.internal-chat-attachment').length === 2")
            tools.wait(a, "!!document.querySelector('.internal-chat-attachment.is-deleted')")
            tools.call("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}, b)
            tools.wait(b, "document.querySelectorAll('.internal-chat-attachment').length === 2 && !!document.querySelector('.internal-chat-attachment.is-deleted')", timeout=20)
            tools.wait(b, "!document.querySelector('.ant-modal pre')")
            assert tools.evaluate(b, "!document.querySelector('button[aria-label=\"Tải xuống office.txt\"]')")
            tools.call("Page.reload", session=b)
            open_chat(b, 1)
            tools.wait(b, "document.querySelectorAll('.internal-chat-attachment').length === 2 && !!document.querySelector('.internal-chat-attachment.is-deleted')")
            print("PASS: quota eviction, offline retention sync, close expired preview, tombstones persist after reload")

            from docx import Document
            from docx.shared import Pt, RGBColor
            document = Document()
            run = document.add_paragraph().add_run("Báo cáo tiếng Việt – Giữ phông chữ và định dạng")
            run.font.name = "Times New Roman"
            run.font.size = Pt(18)
            run.bold = True
            run.font.color.rgb = RGBColor(160, 0, 0)
            document.add_page_break()
            document.add_paragraph("Trang thứ hai của tài liệu")
            word = io.BytesIO()
            document.save(word)
            attach("formatted.docx", word.getvalue(), binary=True)
            tools.wait(a, "!!document.querySelector('.internal-chat-upload-actions .ant-btn-primary')")
            tools.evaluate(a, "document.querySelector('.internal-chat-upload-actions .ant-btn-primary').click()")
            tools.wait(b, "!!document.querySelector('button[aria-label=\"Xem trước formatted.docx\"]')")
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Xem trước formatted.docx\"]').click()")
            tools.wait(b, "document.querySelector('.internal-chat-pdf-viewport[aria-busy=false] canvas')?.width > 0", timeout=100)
            assert tools.evaluate(b, "document.querySelector('.internal-chat-pdf-toolbar').textContent.includes('/ 2')")
            assert tools.evaluate(b, "(() => {const c=document.querySelector('.internal-chat-pdf canvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let count=0;for(let i=0;i<d.length;i+=4)if(d[i]>100&&d[i+1]<100&&d[i+2]<100)count++;return count>100;})()")
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Trang sau\"]').click()")
            tools.wait(b, "!!document.querySelector('.internal-chat-pdf-viewport[aria-busy=false] canvas[aria-label=\"Trang 2 của tài liệu\"]')")
            print("PASS: native Office export, Vietnamese PDF fonts, original text color, all pages, canvas rendering and navigation")
            tools.evaluate(b, "document.querySelector('.ant-modal-close').click()")
            tools.wait(b, "!document.querySelector('.ant-modal-wrap:not([style*=\"display: none\"])')")
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Tài liệu đã chia sẻ\"]').click()")
            tools.wait(b, "document.querySelectorAll('.chat-document-item').length === 2")
            assert tools.evaluate(b, "!document.querySelector('.chat-documents-list').textContent.includes('office.txt')")
            assert tools.evaluate(b, "document.querySelector('.chat-documents-list').textContent.includes('formatted.docx')")
            tools.evaluate(b, "(() => {const e=document.querySelector('input[aria-label=\"Tìm tài liệu đã chia sẻ\"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'latest');e.dispatchEvent(new Event('input',{bubbles:true}));})()")
            tools.wait(b, "document.querySelectorAll('.chat-document-item').length === 1 && document.querySelector('.chat-document-item').textContent.includes('latest.txt')")
            tools.evaluate(b, "document.querySelector('.chat-document-item button[aria-label=\"Xem trước latest.txt\"]').click()")
            tools.wait(b, "document.querySelector('.ant-modal pre')?.textContent.includes('new file')")
            tools.evaluate(b, "[...document.querySelectorAll('.ant-modal-close')].at(-1).click()")
            tools.evaluate(b, "document.querySelector('.chat-documents-drawer .ant-drawer-close').click()")
            tools.wait(b, "!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
            tools.evaluate(b, "document.querySelector('.internal-chat-drawer .chat-close-conversation').click()")
            tools.wait(b, "!document.querySelector('textarea[aria-label=\"Nội dung tin nhắn\"]')")
            compose("Header notification message")
            tools.evaluate(a, "document.querySelector('.internal-chat-composer .ant-btn-primary').click()")
            tools.wait(b, "document.querySelector('.header-chat-trigger').getAttribute('aria-label').includes('chưa đọc')")
            assert tools.evaluate(b, "(() => {const dot=document.querySelector('.header-chat-anchor .ant-badge-dot');return !!dot && dot.textContent==='' && getComputedStyle(dot).backgroundColor==='rgb(217, 54, 76)' && !document.querySelector('.header-chat-anchor .ant-badge-count');})()")
            open_chat(b, 1)
            tools.call("Page.bringToFront", session=b)
            tools.wait(b, "document.querySelector('.internal-chat-messages').textContent.includes('Header notification message')")
            tools.wait(b, "!document.querySelector('.header-chat-trigger').getAttribute('aria-label').includes('chưa đọc')")
            assert tools.evaluate(b, "location.pathname === '/copilot'")
            print("PASS: header colleagues including new contacts, drawer without navigation, red unread badge and read clearing, searchable shared files, preview from file library")
            tools.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True}, b)
            tools.wait(b, "document.documentElement.scrollWidth <= 390")
            assert tools.evaluate(b, "(() => {const a=document.querySelector('.internal-chat-attach-button').getBoundingClientRect();const t=document.querySelector('.internal-chat-composer textarea').getBoundingClientRect();return a.left>=0 && a.right<=t.left && t.width>150;})()"), "Mobile composer should retain space for typing"
            screenshot_dir = get_settings().import_dir / "chat-ui-review"
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            mobile_chat = tools.call("Page.captureScreenshot", {"format":"png"}, b)
            (screenshot_dir / "chat-conversation-mobile.png").write_bytes(base64.b64decode(mobile_chat["data"]))
            tools.evaluate(b, "document.querySelector('button[aria-label=\"Tài liệu đã chia sẻ\"]').click()")
            tools.wait(b, "document.querySelector('.chat-documents-drawer.ant-drawer-open') && document.querySelectorAll('.chat-document-item').length === 2")
            assert tools.evaluate(b, "document.documentElement.scrollWidth <= 390")
            tools.wait(b, "(() => {const r=document.querySelector('.chat-documents-drawer > .ant-drawer-content-wrapper').getBoundingClientRect();return r.left>=0 && Math.abs(r.right-innerWidth)<1;})()")
            assert tools.evaluate(b, "[...document.querySelectorAll('.chat-document-item button')].every(e=>{const r=e.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth;})")
            screenshot_dir = get_settings().import_dir / "chat-ui-review"
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            mobile = tools.call("Page.captureScreenshot", {"format":"png"}, b)
            (screenshot_dir / "chat-documents-mobile.png").write_bytes(base64.b64decode(mobile["data"]))
            tools.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False}, b)
            tools.evaluate(b, "document.querySelector('.chat-documents-drawer .ant-drawer-close').click()")
            tools.wait(b, "!document.querySelector('.chat-documents-drawer.ant-drawer-open')")
            tools.wait(b, "!document.querySelector('.chat-documents-drawer') || !!document.querySelector('.chat-documents-drawer .ant-drawer-content-wrapper-hidden')")
            desktop = tools.call("Page.captureScreenshot", {"format":"png"}, b)
            (screenshot_dir / "chat-conversation-desktop.png").write_bytes(base64.b64decode(desktop["data"]))
            assert not tools.errors, tools.errors
            print("PASS: mobile width; no uncaught JavaScript exceptions")
            tools.call("Browser.close")
            browser.wait(timeout=10)
            browser = None
    except Exception:
        if tools:
            debug_dir = get_settings().import_dir / "chat-ui-review"
            debug_dir.mkdir(parents=True, exist_ok=True)
            for identifier, session in pages.items():
                try:
                    snapshot = tools.call("Page.captureScreenshot", {"format": "png"}, session)
                    (debug_dir / f"failure-{identifier}.png").write_bytes(base64.b64decode(snapshot["data"]))
                    html = tools.evaluate(session, "document.body.innerHTML")
                    (debug_dir / f"failure-{identifier}.html").write_text(html, encoding="utf-8")
                except Exception:
                    pass
            print("Browser failure diagnostics:", debug_dir, "JS errors:", tools.errors, flush=True)
        raise
    finally:
        if browser:
            browser.terminate(); browser.wait(timeout=10)
        if tools:
            tools.ws.close()
        if server:
            server.should_exit = True
            thread.join(timeout=10)
        case.tearDown()
        fixture.tearDownClass()


if __name__ == "__main__":
    main()
