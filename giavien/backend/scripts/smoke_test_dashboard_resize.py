"""Measure the real dashboard during navigation/window resizing with fixture data.

Serves the production frontend with local API fixtures; no database is used.
"""

import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from smoke_test_internal_chat_browser import DevTools


def main():
    workspace = Path(__file__).resolve().parents[2]
    dist = workspace / "frontend" / "dist"
    review = workspace / "backend" / "storage" / "imports" / "dashboard-resize-review"
    review.mkdir(parents=True, exist_ok=True)
    user = {"user_id": 1, "full_name": "Nhân sự kiểm thử", "role": "user",
            "is_admin": False, "department_id": None, "organization_role": "SPECIALIST"}
    app = FastAPI()

    @app.get("/api/auth/me")
    def me():
        return {**user, "access_token": "local-layout-fixture"}

    @app.get("/api/kpi/dashboard")
    def dashboard():
        return {"scope": "personal", "avg_kpi": 86.5, "task_total": 24,
                "task_completed": 16, "task_overdue": 2,
                "task_status": {"COMPLETED": 16, "IN_PROGRESS": 4, "NOT_STARTED": 2, "OVERDUE": 2},
                "kpi_trend": [{"month": f"T{month}", "value": 68 + month * 2} for month in range(1, 11)]}

    @app.get("/api/kpi/heatmap")
    @app.get("/api/kpi/ranking")
    @app.get("/api/users")
    @app.get("/api/departments")
    @app.get("/api/conversations")
    def empty():
        return []

    app.mount("/assets", StaticFiles(directory=dist / "assets"))

    @app.get("/{path:path}")
    def frontend(path: str):
        return FileResponse(dist / "index.html")

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    browser = tools = None
    try:
        with tempfile.TemporaryDirectory(prefix="dashboard-layout-", ignore_cleanup_errors=True) as profile:
            chrome = os.environ.get("CHAT_TEST_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
            browser = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            active_port = Path(profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 15
            while not active_port.is_file() and time.monotonic() < deadline:
                time.sleep(0.1)
            lines = active_port.read_text().splitlines()
            tools = DevTools(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
            target = tools.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            page = tools.call("Target.attachToTarget", {"targetId":target,"flatten":True})["sessionId"]
            for domain in ("Page", "Runtime", "Network"):
                tools.call(f"{domain}.enable", session=page)
            setup = """window.resizeEvents=0;window.chartRenders=0;
                new MutationObserver(records=>{
                    window.chartRenders+=records.filter(r=>r.target.matches?.('.recharts-surface')).length;
                }).observe(document,{subtree:true,attributes:true,attributeFilter:['width']});
                const OriginalResizeObserver=window.ResizeObserver;
                window.ResizeObserver=class extends OriginalResizeObserver {
                    constructor(callback){super((entries,observer)=>{
                        if(entries.some(e=>e.target.matches('.stable-chart-container,.recharts-responsive-container')))window.resizeEvents++;
                        callback(entries,observer);
                    });}
                };
            """
            setup += f"if(location.origin==={json.dumps(origin)}){{localStorage.setItem('kpi_access_token','local-layout-fixture');localStorage.setItem('kpi_user',{json.dumps(json.dumps(user))});}}"
            tools.call("Page.addScriptToEvaluateOnNewDocument", {"source":setup}, page)
            tools.call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":900,"deviceScaleFactor":1,"mobile":False}, page)
            tools.call("Page.navigate", {"url":origin+"/dashboard"}, page)
            tools.wait(page, "document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
            tools.evaluate(page, "new Promise(resolve=>setTimeout(resolve,1800))")

            measure = """(() => {
                const r=e=>{const a=e.getBoundingClientRect();return {x:a.x,y:a.y,w:a.width,h:a.height,right:a.right,bottom:a.bottom};};
                const content=document.querySelector('.app-content');
                return {bodyWidth:document.body.clientWidth,rootHeight:document.documentElement.scrollHeight,
                    viewportHeight:innerHeight,scroll:content.scrollTop,gutter:content.offsetWidth-content.clientWidth,
                    content:r(content),main:r(document.querySelector('.app-main')),sidebar:document.querySelector('.app-sidebar')?r(document.querySelector('.app-sidebar')):null,
                    contentScrollHeight:content.scrollHeight,chartResizes:window.resizeEvents,chartRenders:window.chartRenders,
                    charts:[...document.querySelectorAll('.dashboard-chart-card')].map(e=>({card:r(e),body:r(e.querySelector('.ant-card-body')),
                        svg:r(e.querySelector('.recharts-surface')),container:r(e.querySelector('.stable-chart-container')),
                        scrollWidth:e.querySelector('.ant-card-body').scrollWidth,
                        clientWidth:e.querySelector('.ant-card-body').clientWidth,
                        legend:e.querySelector('.donut-chart-legend')?r(e.querySelector('.donut-chart-legend')):null}))};
            })()"""
            results = []
            diagnose = "--diagnose" in sys.argv
            for width,height in ((1440,900),(1366,768),(1280,720),(1100,768),(1024,768),(992,720),(980,768),(901,768),(900,768),(768,900),(767,900),(390,844)):
                tools.call("Emulation.setDeviceMetricsOverride", {"width":width,"height":height,"deviceScaleFactor":1,"mobile":width<768}, page)
                tools.evaluate(page, "new Promise(resolve=>setTimeout(resolve,500))")
                states = [tools.evaluate(page, measure)]
                if not diagnose:
                    assert states[0]["rootHeight"]==height, "The document should not acquire a second vertical scrollbar"
                    assert (states[0]["sidebar"] is not None)==(width>=768), "CSS and React use different navigation breakpoints"
                    if width>=768:
                        assert states[0]["sidebar"]["w"]>0, "Desktop sidebar is hidden before the mobile breakpoint"
                        assert abs(states[0]["sidebar"]["w"]-232)<1, "An old flex rule overrode the configured sidebar width"
                if width>=768:
                    for _ in range(2):
                        frames = tools.evaluate(page, """(async()=>{
                            document.querySelector('.sidebar-collapse-btn').click();
                            const frames=[];const start=performance.now();
                            do{await new Promise(requestAnimationFrame);frames.push("""+measure+""");}while(performance.now()-start<700);
                            return frames;
                        })()""")
                        results.append({"viewport":[width,height],"frames":frames})
                        if not diagnose:
                            expected=72 if len(states)==1 else 232
                            assert abs(frames[-1]["sidebar"]["w"]-expected)<1, "Sidebar did not reach its configured width"
                            assert len({round(frame["sidebar"]["w"],1) for frame in frames})>3, "Sidebar jumped instead of animating"
                            assert frames[-1]["chartRenders"]-states[-1]["chartRenders"]<=4, "Charts redraw too often during a sidebar transition"
                            for frame in frames:
                                assert abs(frame["main"]["x"]-frame["sidebar"]["right"])<1, "Sidebar and main motion diverged"
                                assert frame["gutter"]==states[0]["gutter"] and frame["bodyWidth"]==width, "Scrollbar changes shifted the document"
                                assert all(abs(chart["card"]["h"]-initial["card"]["h"])<1 for chart,initial in zip(frame["charts"],states[0]["charts"])), "Chart panels changed height while the sidebar moved"
                                assert all(chart["scrollWidth"]<=chart["clientWidth"]+1 for chart in frame["charts"]), "Chart content overflows its panel"
                                assert all(chart["legend"] is None or chart["legend"]["right"]<=chart["body"]["right"]+1 for chart in frame["charts"]), "Donut legend escapes its panel"
                        states.append(frames[-1])
                print(json.dumps({"viewport":[width,height],"sidebarWidths":[s["sidebar"]["w"] if s["sidebar"] else None for s in states],
                    "chartHeights":[s["charts"][0]["card"]["h"] for s in states],
                    "overflow":[max(c["scrollWidth"]-c["clientWidth"] for c in s["charts"]) for s in states],
                    "chartUpdates":[states[i+1]["chartRenders"]-states[i]["chartRenders"] for i in range(len(states)-1)]},ensure_ascii=True),flush=True)
                shot=tools.call("Page.captureScreenshot", {"format":"png"},page)
                (review/f"{'before' if diagnose else 'after'}-dashboard-{width}.png").write_bytes(base64.b64decode(shot["data"]))

            # A short viewport makes the real dashboard scroll. Interrupt the
            # sidebar animation twice while scrolled, not just from the top.
            tools.call("Emulation.setDeviceMetricsOverride", {"width":1366,"height":400,"deviceScaleFactor":1,"mobile":False}, page)
            tools.evaluate(page, "new Promise(resolve=>setTimeout(resolve,500))")
            tools.evaluate(page, "document.querySelector('.app-content').scrollTop=100")
            initial=tools.evaluate(page,measure)
            assert initial["scroll"]==100, "Scrolled scenario did not scroll"
            frames=tools.evaluate(page, """(async()=>{
                const button=document.querySelector('.sidebar-collapse-btn');
                button.click();setTimeout(()=>button.click(),70);setTimeout(()=>button.click(),145);
                const frames=[];const start=performance.now();
                do{await new Promise(requestAnimationFrame);frames.push("""+measure+""");}while(performance.now()-start<900);
                return frames;
            })()""")
            for frame in frames:
                assert abs(frame["scroll"]-initial["scroll"])<1, "Scrolled content jumped on an interrupted toggle"
                assert abs(frame["main"]["x"]-frame["sidebar"]["right"])<1, "Main lagged behind navigation"
                assert all(abs(chart["card"]["y"]-before["card"]["y"])<1 for chart,before in zip(frame["charts"],initial["charts"])), "Dashboard jumped vertically while scrolled"
            assert frames[-1]["chartRenders"]-initial["chartRenders"]<=4, "Interrupted toggles redrew charts repeatedly"
            results.append({"scenario":"scrolled-interrupted-toggle","frames":frames})

            # Drag back and forth through responsive breakpoints rather than
            # waiting for every viewport change to finish before the next.
            tools.evaluate(page,"window.dragFrames=[];window.captureDrag=true;(async()=>{while(window.captureDrag){await new Promise(requestAnimationFrame);window.dragFrames.push("+measure+");}})();true")
            for width in (1320,1260,1190,1100,1024,995,985,950,905,895,840,790,770,760,700,600,390,600,760,770,900,980,995,1100,1280,1366):
                tools.call("Emulation.setDeviceMetricsOverride", {"width":width,"height":400,"deviceScaleFactor":1,"mobile":width<768}, page)
                tools.evaluate(page,"new Promise(resolve=>setTimeout(resolve,35))")
            tools.evaluate(page,"new Promise(resolve=>setTimeout(resolve,500))")
            tools.evaluate(page,"window.captureDrag=false")
            frames=tools.evaluate(page,"window.dragFrames")
            for frame in frames:
                assert frame["main"]["w"]>0, "Main collapsed during continuous resizing"
                assert abs(frame["main"]["right"]-frame["bodyWidth"])<1, "Main escaped the viewport"
                if frame["sidebar"]:
                    assert abs(frame["main"]["x"]-frame["sidebar"]["right"])<1, "Layout separated during continuous resizing"
            for chart in frames[-1]["charts"]:
                assert abs(chart["svg"]["w"]-chart["container"]["w"])<1, "Chart did not receive the final debounced width"
            results.append({"scenario":"continuous-window-resize","frames":frames})

            gutters=[]
            for height in (1200,500,1200):
                tools.call("Emulation.setDeviceMetricsOverride", {"width":1366,"height":height,"deviceScaleFactor":1,"mobile":False}, page)
                tools.evaluate(page,"new Promise(resolve=>setTimeout(resolve,200))")
                state=tools.evaluate(page,measure)
                gutters.append(state["gutter"])
                assert state["bodyWidth"]==1366 and state["rootHeight"]==height, "Document acquired a scrollbar"
            assert len(set(gutters))==1, "Content moved when overflow appeared/disappeared"
            tools.call("Emulation.setEmulatedMedia", {"features":[{"name":"prefers-reduced-motion","value":"reduce"}]},page)
            assert tools.evaluate(page,"getComputedStyle(document.querySelector('.app-sidebar')).transitionDuration")=="0s", "Reduced motion ignored"
            print("Scrolled toggles, continuous resizing, overflow changes and reduced motion: PASS",flush=True)
            (review/("baseline.json" if diagnose else "measurements.json")).write_text(json.dumps(results),encoding="utf-8")
            print("Measurements:",review, "JS errors:",tools.errors,flush=True)
            assert not tools.errors,tools.errors
            tools.call("Browser.close")
            browser.wait(timeout=10)
            browser=None
    finally:
        if browser:
            browser.terminate()
            browser.wait(timeout=10)
        if tools:
            tools.ws.close()
        server.should_exit=True
        thread.join(timeout=10)


if __name__=="__main__":
    main()
