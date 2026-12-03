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
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from smoke_test_internal_chat_browser import DevTools


def check_dashboard_loading(tools, page, origin, fixture, review):
    """Exercise navigation and slow/failing auxiliary APIs in a real browser."""
    fixture.update(dashboard_delay=0.3, organization_delay=2, scope="organization")
    tools.call("Page.navigate", {"url":origin+"/dashboard"}, page)
    tools.wait(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
    assert tools.evaluate(page,"Boolean(document.querySelector('.dashboard-organization-loading'))"), "Slow organization data blocked the main charts"
    tools.wait(page,"document.querySelectorAll('.commune-org-summary__unit').length===6")
    assert not any(fixture["calls"].get(path,0) for path in ("/api/users","/api/departments","/api/kpi/ranking")), "Overview fetched redundant lists"

    # Navigate through the actual SPA menu, preserving the protected layout.
    tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Hồ sơ')).click()")
    tools.wait(page,"document.querySelector('.profile-avatar-card')")
    fixture.update(dashboard_delay=1.5,avg_kpi=91.2)
    start=time.monotonic()
    tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Tổng quan')).click()")
    tools.wait(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
    elapsed=time.monotonic()-start
    assert elapsed<1.2, "Returning to overview waited for the delayed dashboard response"
    assert tools.evaluate(page,"document.querySelectorAll('.stat-card__value')[1].textContent")=="86.5", "Previous snapshot was discarded"
    tools.wait(page,"document.querySelectorAll('.stat-card__value')[1].textContent==='91.2'")
    tools.wait(page,"!document.querySelector('.page-intro__period .ant-spin-spinning')")
    print(f"Slow organization API did not block charts; return navigation rendered cached data in {elapsed:.3f}s, then refreshed: PASS",flush=True)

    # A fresh session must not need organization endpoints in personal scope.
    fixture.update(scope="personal",dashboard_delay=0.1,organization_delay=0)
    fixture["calls"].clear()
    tools.call("Page.navigate", {"url":origin+"/dashboard"},page)
    tools.wait(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
    assert fixture["calls"].get("/api/kpi/dashboard")==1, "Personal overview requested dashboard repeatedly"
    assert not fixture["calls"].get("/api/kpi/heatmap",0), "Personal overview fetched unused organization data"

    # Logout/login through React routing must discard the earlier account's
    # snapshot even without a full document reload.
    tools.evaluate(page,"document.querySelector('#logout-btn').click()")
    tools.wait(page,"document.querySelector('#login-form')")
    fixture.update(dashboard_delay=1.5,avg_kpi=42.3,login_user_id=2)
    tools.evaluate(page,"""(() => {
        const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
        for(const [selector,value] of [['input:not([type=password])','other@example.test'],['input[type=password]','layout-fixture']]){
            const input=document.querySelector('#login-form '+selector);
            set.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));
        }
        document.querySelector('#login-form button[type=submit]').click();
    })()""")
    tools.wait(page,"location.pathname==='/dashboard'")
    assert tools.evaluate(page,"document.querySelectorAll('.dashboard-chart-card').length")==0, "Another account received the previous account's cached overview"
    tools.wait(page,"document.querySelector('.stat-card__value')?.textContent==='42.3'")
    print("Personal overview uses one API; logout/login discards the previous account's snapshot: PASS",flush=True)

    fixture.update(scope="organization",dashboard_delay=0.1,organization_error=True)
    tools.call("Page.navigate", {"url":origin+"/dashboard"},page)
    tools.wait(page,"document.querySelector('.dashboard-organization-card .ant-alert')")
    assert tools.evaluate(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length")==2, "Organization API error hid the main charts"
    fixture["organization_error"]=False
    tools.evaluate(page,"document.querySelector('.dashboard-organization-card .ant-alert button').click()")
    tools.wait(page,"document.querySelectorAll('.commune-org-summary__unit').length===6")
    assert not tools.evaluate(page,"Boolean(document.querySelector('.dashboard-organization-card .ant-alert'))"), "Retry did not recover the organization panel"
    shot=tools.call("Page.captureScreenshot", {"format":"png"},page)
    (review/"overview-loading-review.png").write_bytes(base64.b64decode(shot["data"]))
    print("Organization API failure keeps charts visible; retry recovers only that panel: PASS",flush=True)

    # A failed refresh must retain the snapshot, identify it as stale and allow
    # a retry. It must not unnecessarily refetch organization data on failure.
    previous_values = tools.evaluate(page,"[...document.querySelectorAll('.stat-card__value')].map(e=>e.textContent)")
    tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Hồ sơ')).click()")
    tools.wait(page,"document.querySelector('.profile-avatar-card')")
    organization_calls = fixture["calls"].get("/api/kpi/heatmap",0)
    fixture.update(dashboard_error=True,dashboard_delay=0.3)
    tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Tổng quan')).click()")
    tools.wait(page,"[...document.querySelectorAll('.ant-alert-message')].some(e=>e.textContent.includes('Chưa cập nhật được số liệu'))")
    assert tools.evaluate(page,"[...document.querySelectorAll('.stat-card__value')].map(e=>e.textContent)")==previous_values, "Failed dashboard refresh changed the cached snapshot"
    assert fixture["calls"].get("/api/kpi/heatmap",0)==organization_calls, "A failed dashboard request fetched organization data"
    fixture.update(dashboard_error=False,avg_kpi=65.7)
    before_retry = fixture["calls"].get("/api/kpi/dashboard",0)
    tools.evaluate(page,"[...document.querySelectorAll('.ant-alert')].find(e=>e.textContent.includes('Chưa cập nhật được số liệu')).querySelector('button').click()")
    tools.wait(page,"document.querySelectorAll('.stat-card__value')[1].textContent==='65.7'")
    tools.wait(page,"!document.querySelector('.page-intro__period .ant-spin-spinning')")
    assert fixture["calls"].get("/api/kpi/dashboard",0)==before_retry+1, "Retry duplicated the main dashboard request"
    assert not tools.evaluate(page,"[...document.querySelectorAll('.ant-alert-message')].some(e=>e.textContent.includes('Chưa cập nhật được số liệu'))"), "Recovered dashboard still shows a stale-data warning"
    print("Failed main API refresh keeps the cached snapshot with a warning; one retry refreshes the figures: PASS",flush=True)

    fixture.update(dashboard_error=True,dashboard_delay=0.1)
    tools.call("Page.navigate", {"url":origin+"/dashboard"},page)
    tools.wait(page,"[...document.querySelectorAll('.ant-empty-description')].some(e=>e.textContent.includes('Không thể tải dữ liệu Tổng quan'))")
    assert tools.evaluate(page,"document.querySelectorAll('.dashboard-chart-card').length")==0, "Initial API failure fabricated dashboard data"
    fixture.update(dashboard_error=False,avg_kpi=78.4,scope="department")
    fixture["calls"].clear()
    tools.evaluate(page,"document.querySelector('.ant-empty button').click()")
    tools.wait(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
    tools.wait(page,"document.querySelectorAll('.dashboard-ranking-card').length===2")
    assert fixture["calls"].get("/api/kpi/dashboard")==1, "Department overview duplicated dashboard requests"
    assert not any(fixture["calls"].get(path,0) for path in ("/api/kpi/heatmap","/api/users","/api/departments","/api/kpi/ranking")), "Department overview fetched unused APIs"
    assert tools.evaluate(page,"document.querySelectorAll('.stat-card__value')[1].textContent")=="78.4"
    assert tools.evaluate(page,"document.querySelectorAll('.dashboard-ranking-row').length")==10, "Removing the ranking API lost department rankings"
    print("Initial dashboard failure can recover; department figures/rankings use exactly one API: PASS",flush=True)

    # Re-entering during an unfinished refresh must reuse its request. Both
    # navigation attempts continue displaying the existing snapshot immediately.
    fixture.update(dashboard_delay=1.5,avg_kpi=89.6)
    before_navigation = fixture["calls"].get("/api/kpi/dashboard",0)
    for _ in range(2):
        tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Hồ sơ')).click()")
        tools.wait(page,"document.querySelector('.profile-avatar-card')")
        tools.evaluate(page,"[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Tổng quan')).click()")
        tools.wait(page,"document.querySelectorAll('.dashboard-chart-card .recharts-surface').length===2")
    tools.wait(page,"document.querySelectorAll('.stat-card__value')[1].textContent==='89.6'")
    assert fixture["calls"].get("/api/kpi/dashboard",0)==before_navigation+1, "Rapid re-entry duplicated an in-flight request"
    print("Rapid navigation reuses one in-flight request and still receives updated server figures: PASS",flush=True)
    assert not tools.errors,tools.errors


def main():
    workspace = Path(__file__).resolve().parents[2]
    dist = workspace / "frontend" / "dist"
    review = workspace / "backend" / "storage" / "imports" / "dashboard-resize-review"
    review.mkdir(parents=True, exist_ok=True)
    user = {"user_id": 1, "full_name": "Nhân sự kiểm thử", "role": "user",
            "is_admin": False, "department_id": None, "organization_role": "SPECIALIST"}
    app = FastAPI()
    chart_fixture = {"scope": "organization", "trend": [
        {"month": f"2026-{month:02d}", "score": 24.6 if month == 1 else 53 + month * 3.4}
        for month in range(1, 11)
    ], "tasks": {"VERIFIED": 60, "IN_PROGRESS": 10, "SUBMITTED": 10, "NOT_STARTED": 10, "OVERDUE": 10}}
    chart_fixture["calls"]={}

    @app.middleware("http")
    async def count_requests(request, call_next):
        path=request.url.path
        chart_fixture["calls"][path]=chart_fixture["calls"].get(path,0)+1
        return await call_next(request)

    @app.get("/api/auth/me")
    def me():
        return {**user, "access_token": "local-layout-fixture"}

    @app.post("/api/auth/login")
    def login():
        return {**user,"user_id":chart_fixture.get("login_user_id",1),"access_token":"another-local-fixture"}

    @app.get("/api/kpi/users/{user_id}/profile")
    def profile(user_id:int):
        return {"user":{**user,"id":user_id,"email":"fixture@example.test","work_areas":[]},"tasks":[]}

    @app.get("/api/kpi/users/{user_id}/score")
    def score(user_id:int):
        return None

    @app.get("/api/kpi/dashboard")
    def dashboard():
        time.sleep(chart_fixture.get("dashboard_delay",0))
        if chart_fixture.get("dashboard_error"):
            raise HTTPException(status_code=503,detail="Fixture: dashboard unavailable")
        return {"scope": chart_fixture["scope"], "avg_kpi": chart_fixture.get("avg_kpi",86.5), "task_total": sum(chart_fixture["tasks"].values()),
                "task_completed": chart_fixture["tasks"].get("VERIFIED", 0), "task_overdue": chart_fixture["tasks"].get("OVERDUE", 0),
                "task_status": chart_fixture["tasks"], "kpi_trend": chart_fixture["trend"],
                "top_users": [{"user_id":i + 1,"full_name":name,"score":score} for i,(name,score) in enumerate([
                    ("Nguyễn Minh Anh",96.5),("Trần Hoàng Phương",94.2),("Lê Thị Ngọc Hà",91.8),
                    ("Phạm Quốc Huy",89.6),("Đặng Thị Bích Ngọc",87.3)])],
                "low_users": [{"user_id":i + 11,"full_name":name,"score":score} for i,(name,score) in enumerate([
                    ("Võ Văn Thành",51.4),("Nguyễn Thị Thanh Huyền",58.2),("Bùi Quang Dũng",63.7),
                    ("Đỗ Thị Mai",68.5),("Hoàng Minh Tuấn",72.1)])],
                "kpi_eligible_users":70, "total_users":73,"department_name":"Văn phòng HĐND và UBND","period_month":"2026-10"}

    @app.get("/api/departments")
    def departments():
        return [{"id":i + 1,"name":name,"unit_type":"LEADERSHIP" if i == 0 else "UNIT"}
                for i,name in enumerate(["Lãnh đạo phường","Văn phòng HĐND và UBND","Phòng Văn hóa - Xã hội",
                    "Phòng Kinh tế, Hạ tầng và Đô thị","Trung tâm Phục vụ hành chính công","Ban Chỉ huy quân sự"])]

    @app.get("/api/kpi/heatmap")
    def heatmap():
        time.sleep(chart_fixture.get("organization_delay",0))
        if chart_fixture.get("organization_error"):
            raise HTTPException(status_code=503,detail="Fixture: organization unavailable")
        return [{"department_id":unit["id"],"department":unit["name"],"unit_type":unit["unit_type"],
                 "user_count":0,"kpi_eligible_count":0,"avg_kpi":None,"members":[]} for unit in departments()]

    @app.get("/api/kpi/ranking")
    @app.get("/api/users")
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
            if "--loading-only" in sys.argv:
                check_dashboard_loading(tools,page,origin,chart_fixture,review)
                return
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
            for width,height in ((1440,900),(1366,768),(1280,720),(1100,768),(1024,768),(992,720),(980,768),(901,768),(900,768),(768,900),(767,900),(390,844),(320,844)):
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
            tools.call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False}, page)
            scenarios = [
                ("single-period", [{"month":"2026-10", "score":70.7}], "personal"),
                ("empty", [], "personal"),
                ("zero-score", [{"month":"2026-10", "score":0}], "personal"),
                ("decreasing", [{"month":"2026-09","score":87},{"month":"2026-10","score":70.7}], "department"),
                ("organization", [{"month":"2026-09","score":65},{"month":"2026-10","score":70.7}], "organization"),
            ]
            for name,trend,scope in scenarios:
                chart_fixture.update({"trend":trend,"scope":scope})
                if name=="empty":
                    chart_fixture["tasks"]={}
                elif name=="organization":
                    chart_fixture["tasks"]={"VERIFIED":60,"IN_PROGRESS":10,"SUBMITTED":10,"NOT_STARTED":10,"OVERDUE":10}
                tools.call("Page.navigate", {"url":origin+"/dashboard"},page)
                tools.wait(page,"document.querySelector('.kpi-trend')")
                tools.evaluate(page,"new Promise(resolve=>setTimeout(resolve,500))")
                if trend:
                    assert tools.evaluate(page,"document.querySelectorAll('.kpi-trend .recharts-area-dot').length")>=1, "Actual score data did not draw a point"
                    assert tools.evaluate(page,"document.querySelector('.kpi-trend .kpi-chart-value').textContent").startswith(str(trend[-1]["score"]).replace('.',',')), "Latest score is incorrect"
                    if len(trend)==1:
                        assert tools.evaluate(page,"document.querySelector('.kpi-trend-comparison').textContent").startswith("1 kỳ dữ liệu"), "Single period invented a comparison"
                else:
                    assert tools.evaluate(page,"Boolean(document.querySelector('.kpi-chart-empty'))"), "Empty data should have a deliberate empty state"
                    assert tools.evaluate(page,"document.querySelector('.donut-chart-center__total').textContent")=="0", "Empty tasks should show zero"
                if name=="decreasing":
                    assert tools.evaluate(page,"Boolean(document.querySelector('.kpi-chart-pill--down'))"), "Decreasing score has the wrong direction"
                shot=tools.call("Page.captureScreenshot", {"format":"png"},page)
                (review/f"chart-{name}.png").write_bytes(base64.b64decode(shot["data"]))
                if name=="organization":
                    tools.evaluate(page,"document.querySelector('.dashboard-organization-card').scrollIntoView({block:'end'})")
                    shot=tools.call("Page.captureScreenshot", {"format":"png"},page)
                    (review/"overview-organization-expanded.png").write_bytes(base64.b64decode(shot["data"]))
                    tools.evaluate(page,"document.querySelector('.dashboard-organization-toggle').click()")
                    tools.evaluate(page,"new Promise(resolve=>setTimeout(resolve,100))")
                    print("Organization collapse:",tools.evaluate(page,"({expanded:document.querySelector('.dashboard-organization-toggle').getAttribute('aria-expanded'),bodyVisible:document.querySelector('.dashboard-organization-card > .ant-card-body').getBoundingClientRect().height>0})"),flush=True)
                    shot=tools.call("Page.captureScreenshot", {"format":"png"},page)
                    (review/"overview-organization-collapsed.png").write_bytes(base64.b64decode(shot["data"]))
            print("Actual API fields, single-period, empty, zero score, decreasing trend and all dashboard scopes: PASS",flush=True)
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
