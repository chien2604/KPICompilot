"""Check profile status counts, month states and responsive layout with API fixtures.

Run after the frontend production build. Uses headless Chrome and no database.
"""

import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from smoke_test_internal_chat_browser import DevTools


def main():
    workspace = Path(__file__).resolve().parents[2]
    review = workspace / "backend/storage/imports/profile-review"
    review.mkdir(parents=True, exist_ok=True)
    dist = workspace / "frontend/dist"
    user = {"user_id": 1, "full_name": "Nguyễn Minh Anh", "role": "user",
            "is_admin": False, "organization_role": "SPECIALIST", "department_id": 2}
    counts = {"VERIFIED": 12, "SUBMITTED": 5, "IN_PROGRESS": 4, "NOT_STARTED": 3, "OVERDUE": 2}
    tasks = []
    for status, count in counts.items():
        for _ in range(count):
            identifier = len(tasks) + 1
            tasks.append({"id": identifier, "title": f"Nhiệm vụ {identifier}", "status": status,
                          "work_catalog_code": "VP.01", "deadline": "2026-12-30",
                          "assignees": [], "evidence_count": 0})
    fixture = {"mode": "score", "score": 86.5, "score_status": "CONFIRMED", "months": []}
    app = FastAPI()

    @app.get("/api/auth/me")
    def me():
        return {**user, "access_token": "profile-fixture"}

    @app.get("/api/kpi/users/{user_id}/profile")
    def profile(user_id: int):
        return {"user": {**user, "id": user_id, "position_title": "Chuyên viên",
                "department": "Văn phòng HĐND và UBND", "is_kpi_eligible": True,
                "kpi_role_template": "CHUYEN_MON_NGHIEP_VU", "birth_year": 1988,
                "email": "nguyen.minh.anh@example.test", "phone_number": "0901234567",
                "ethnicity": "Kinh", "party_joined_date": "12/06/2014",
                "general_education": "12/12", "professional_qualification": "Đại học Luật",
                "political_theory": "Trung cấp", "work_areas": [{"area_name": "Tổng hợp, văn thư"}]},
                "tasks": tasks}

    @app.get("/api/kpi/users/{user_id}/score")
    def score(user_id: int, month: str):
        fixture["months"].append(month)
        if fixture["mode"] == "empty":
            raise HTTPException(status_code=404, detail="Chưa có điểm KPI")
        if fixture["mode"] == "error":
            raise HTTPException(status_code=503, detail="Fixture error")
        return {"user_id": user_id, "period_month": month, "total_score": fixture["score"],
                "reference_level": "Hoàn thành tốt nhiệm vụ", "score_status": fixture["score_status"],
                "confirmed_at": "2026-10-25T09:00:00", "risk_level": "LOW"}

    @app.get("/api/conversations")
    def conversations():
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
        with tempfile.TemporaryDirectory(prefix="profile-review-", ignore_cleanup_errors=True) as browser_profile:
            chrome = os.environ.get("CHAT_TEST_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
            browser = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--remote-debugging-port=0", f"--user-data-dir={browser_profile}", "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            active_port = Path(browser_profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 15
            while not active_port.is_file() and time.monotonic() < deadline:
                time.sleep(0.1)
            lines = active_port.read_text().splitlines()
            tools = DevTools(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
            target = tools.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            page = tools.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            for domain in ("Page", "Runtime", "Network"):
                tools.call(f"{domain}.enable", session=page)
            setup = f"if(location.origin==={json.dumps(origin)}){{localStorage.setItem('kpi_access_token','profile-fixture');localStorage.setItem('kpi_user',{json.dumps(json.dumps(user))});}}"
            tools.call("Page.addScriptToEvaluateOnNewDocument", {"source": setup}, page)

            def evaluate(script):
                return tools.evaluate(page, script)

            def tab(key):
                evaluate(f"document.querySelector('[data-node-key={key}] .ant-tabs-tab-btn').click()")

            def screenshot(name):
                evaluate("new Promise(resolve => setTimeout(resolve, 350))")
                shot = tools.call("Page.captureScreenshot", {"format": "png"}, page)
                (review / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            def resize(width):
                tools.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 1000,
                    "deviceScaleFactor": 1, "mobile": False}, page)

            def select_other_month():
                evaluate("document.querySelector('.employee-profile__month-picker input').click()")
                tools.wait(page, "document.querySelector('.ant-picker-month-panel')")
                title = evaluate("[...document.querySelectorAll('.ant-picker-month-panel td[title]')].find(e=>!e.classList.contains('ant-picker-cell-selected')).title")
                evaluate(f"document.querySelector('.ant-picker-month-panel td[title={json.dumps(title)}]').click()")
                tools.wait(page, "!document.querySelector('.employee-profile__score-loading')")
                assert fixture["months"][-1] == title, fixture["months"]
                return title

            resize(1440)
            tools.call("Page.navigate", {"url": origin + "/employees/1"}, page)
            tools.wait(page, "document.querySelectorAll('.employee-profile__info-group').length===3")
            assert evaluate("getComputedStyle(document.querySelector('.employee-profile__info-grid')).gridTemplateColumns.split(' ').length") == 2
            assert evaluate("document.querySelectorAll('.employee-profile a[href^=mailto]').length") == 1
            assert "1988" in evaluate("document.querySelector('.employee-profile__info-grid').textContent")
            screenshot("desktop-information")

            tab("tasks")
            tools.wait(page, "document.querySelectorAll('.employee-profile__stat').length===6")
            assert evaluate("[...document.querySelectorAll('.employee-profile__stat strong')].map(e=>Number(e.textContent))") == [26, 12, 5, 4, 3, 2]
            for index, (status, count) in enumerate(counts.items(), start=1):
                evaluate(f"document.querySelectorAll('.employee-profile__filter')[{index}].click()")
                tools.wait(page, f"document.querySelectorAll('.ant-table-tbody tr[data-row-key]').length==={min(count, 10)}")
                assert evaluate("document.querySelector('.employee-profile__result-count').textContent").startswith(f"{count} / 26")
                if status == "SUBMITTED":
                    assert evaluate("[...document.querySelectorAll('.ant-table-tbody .status-tag')].every(e=>e.textContent.includes('Chờ xác minh'))")
                if status == "VERIFIED":
                    assert evaluate("[...document.querySelectorAll('.ant-table-tbody .status-tag')].every(e=>e.textContent.includes('Đã xác minh'))")
            evaluate("document.querySelector('.employee-profile__filter').click()")
            screenshot("desktop-tasks")
            print("Task counts and all five filters, including VERIFIED and SUBMITTED, with 26 tasks: PASS", flush=True)

            tab("kpi")
            tools.wait(page, "document.querySelector('.employee-profile__score-number')")
            assert "Đã xác nhận" in evaluate("document.querySelector('.employee-profile__score-details').textContent")
            assert evaluate("document.querySelector('.employee-profile__score-circle .ant-progress').getBoundingClientRect().width") == 136
            screenshot("desktop-kpi")
            fixture["mode"] = "empty"
            title = select_other_month()
            assert "Chưa có điểm KPI tháng " + "/".join(reversed(title.split("-"))) in evaluate("document.querySelector('.employee-profile__empty').textContent")
            screenshot("empty-kpi")
            fixture.update(mode="score", score=0, score_status="PENDING_CONFIRMATION")
            select_other_month()
            assert evaluate("document.querySelector('.employee-profile__score-number strong').textContent") == "0"
            assert "Chờ xác nhận" in evaluate("document.querySelector('.employee-profile__score-details').textContent")
            fixture["mode"] = "error"
            select_other_month()
            assert "Không tải được điểm KPI" in evaluate("document.querySelector('.employee-profile .ant-alert').textContent")
            fixture.update(mode="score", score=86.5, score_status="CONFIRMED")
            evaluate("document.querySelector('.employee-profile .ant-alert button').click()")
            tools.wait(page, "document.querySelector('.employee-profile__score-number')")
            print("Monthly API selection, confirmed/pending states, zero, missing score, error and retry: PASS", flush=True)

            for width in (768, 390, 320):
                resize(width)
                for key in ("information", "kpi", "tasks"):
                    tab(key)
                    tools.wait(page, f"document.querySelector('[data-node-key={key}]').classList.contains('ant-tabs-tab-active')")
                    assert evaluate("document.querySelector('.employee-profile').scrollWidth <= document.querySelector('.employee-profile').clientWidth + 1"), (width, key, "Profile overflows")
                    assert evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, key, "Document overflows")
                    if width < 768 and key == "information":
                        assert evaluate("getComputedStyle(document.querySelector('.employee-profile__info-grid')).gridTemplateColumns.split(' ').length") == 1
                        assert evaluate("document.querySelector('.employee-profile__identity').getBoundingClientRect().width >= 150"), (width, "Header identity is squeezed")
                    if width == 390:
                        screenshot("mobile-" + key)
            assert not tools.errors, tools.errors
            print("All tabs fit 768/390/320px; personal/work/education stack on mobile; no JS errors: PASS", flush=True)
            print(f"Screenshots: {review}", flush=True)
    finally:
        if tools:
            tools.ws.close()
        if browser:
            browser.terminate()
            browser.wait(timeout=10)
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()


if __name__ == "__main__":
    main()
