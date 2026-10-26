"""Exercise task details, failed status writes and permissions with API fixtures.

Requires a frontend production build and Chrome. No real tasks are changed.
"""

import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from smoke_test_internal_chat_browser import DevTools


def main():
    workspace = Path(__file__).resolve().parents[2]
    review = workspace / "backend/storage/imports/task-detail-review"
    review.mkdir(parents=True, exist_ok=True)
    dist = workspace / "frontend/dist"
    user = {"user_id": 1, "full_name": "Nguyễn Minh Anh", "role": "user", "is_admin": False,
            "organization_role": "SPECIALIST", "department_id": 2}
    task = {"id": 9, "title": "Rà soát và tổng hợp hồ sơ phục vụ công tác quản lý tại phường Gia Viên",
            "description": "Rà soát hồ sơ, đối chiếu thông tin và lập báo cáo tổng hợp.\nPhối hợp xử lý các hồ sơ còn thiếu.",
            "creator_id": 7, "status": "OVERDUE", "priority": "HIGH", "work_catalog_code": "VP.01",
            "catalog_name": "Tổng hợp và tham mưu", "expected_output": "Báo cáo tổng hợp và danh sách hồ sơ đã đối chiếu",
            "conversion_factor": 1.5, "complexity_group": "B", "position_scope": "Văn phòng",
            "deadline": "2026-10-01T16:59:59", "created_at": "2026-09-25T03:00:00",
            "updated_at": "2026-10-02T04:00:00", "evidence_count": 3,
            "assignees": [
                {"assignment_id": 101, "user_id": 1, "full_name": "Nguyễn Minh Anh", "status": "IN_PROGRESS", "progress_percent": 20,
                 "quality_status": "PENDING", "evidence_count": 1, "submitted_output_count": 1, "verified_output_count": 0},
                {"assignment_id": 102, "user_id": 2, "full_name": "Trần Thị Hương", "status": "VERIFIED", "progress_percent": 100,
                 "quality_status": "FAIL", "evidence_count": 1, "submitted_output_count": 1, "verified_output_count": 1,
                 "submitted_at": "2026-09-30T03:00:00", "result_verified_at": "2026-10-01T03:00:00",
                 "result_verification_note": "Đã kiểm tra; kết quả chưa đạt yêu cầu chất lượng.", "major_error_count": 1, "late_count": 0},
                {"assignment_id": 103, "user_id": 3, "full_name": "Lê Quốc Huy", "status": "SUBMITTED", "progress_percent": 100,
                 "quality_status": "PENDING", "evidence_count": 1, "submitted_output_count": 1, "verified_output_count": 1},
            ]}
    fixture = {"fail": True, "writes": [], "list_calls": 0, "task": deepcopy(task)}
    app = FastAPI()

    @app.get("/api/auth/me")
    def me():
        return {**user, "access_token": "task-detail-fixture"}

    @app.get("/api/auth/assignable-users")
    def assignable():
        return [{"id": 3, "full_name": "Lê Quốc Huy", "department_name": "Văn phòng"}] if user["user_id"] == 7 else []

    @app.get("/api/tasks")
    def list_tasks(assigned_user_id: int | None = None, creator_id: int | None = None):
        fixture["list_calls"] += 1
        current = fixture["task"]
        if assigned_user_id and not any(item["user_id"] == assigned_user_id for item in current["assignees"]):
            return []
        if creator_id and creator_id != current["creator_id"]:
            return []
        return [current]

    @app.patch("/api/tasks/{task_id}/status")
    async def update_status(task_id: int, request: Request):
        payload = await request.json()
        fixture["writes"].append(payload)
        await __import__("asyncio").sleep(0.3)
        if fixture["fail"]:
            raise HTTPException(status_code=503, detail="Không thể lưu tiến độ lúc này.")
        current = fixture["task"]
        mine = current["assignees"][0]
        mine.update(status=payload["status"], progress_percent=payload["progress_percent"])
        current["status"] = "SUBMITTED"
        return current

    @app.get("/api/kpi/users/{user_id}/profile")
    def profile(user_id: int):
        return {"user": {**user, "id": user_id, "work_areas": []}, "tasks": [fixture["task"]]}

    @app.get("/api/kpi/users/{user_id}/score")
    def score(user_id: int):
        raise HTTPException(status_code=404)

    @app.get("/api/evidences")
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
        with tempfile.TemporaryDirectory(prefix="task-detail-review-", ignore_cleanup_errors=True) as browser_profile:
            chrome = os.environ.get("CHAT_TEST_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
            browser = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                "--remote-debugging-port=0", f"--user-data-dir={browser_profile}", "about:blank"], stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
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
            setup = f"if(location.origin==={json.dumps(origin)}){{localStorage.setItem('kpi_access_token','task-detail-fixture');localStorage.setItem('kpi_user',{json.dumps(json.dumps(user))});}}"
            tools.call("Page.addScriptToEvaluateOnNewDocument", {"source": setup}, page)

            def evaluate(script):
                return tools.evaluate(page, script)

            def wait(script):
                tools.wait(page, script)

            def open_task(path="/tasks"):
                tools.call("Page.navigate", {"url": origin + path}, page)
                if path.startswith("/employees"):
                    wait("document.querySelector('[data-node-key=tasks]')")
                    evaluate("document.querySelector('[data-node-key=tasks] .ant-tabs-tab-btn').click()")
                wait("document.querySelector('.ant-table-tbody tr[data-row-key]')")
                evaluate("document.querySelector('.ant-table-tbody tr[data-row-key]').click()")
                wait("document.querySelector('.task-detail')")

            def screenshot(name):
                evaluate("new Promise(resolve=>setTimeout(resolve,350))")
                shot = tools.call("Page.captureScreenshot", {"format": "png"}, page)
                (review / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            tools.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1100, "deviceScaleFactor": 1, "mobile": False}, page)
            open_task()
            assert evaluate("document.querySelectorAll('.task-detail__metrics strong')[1].textContent") == "73%", "Progress was inferred from status"
            assert "Không đạt yêu cầu" in evaluate("document.querySelector('.task-detail__assignees').textContent"), "Verified and quality result were conflated"
            assert not evaluate("[...document.querySelectorAll('.task-detail__footer button')].some(e=>e.textContent.includes('Sửa nhiệm vụ'))"), "Participant can edit a task created by someone else"
            assert evaluate("document.querySelector('.task-detail__update-form button').disabled"), "Unchanged progress should not be submitted"
            screenshot("desktop-overdue")
            evaluate("document.querySelector('.task-detail__update .ant-select-selector').dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))")
            wait("document.querySelector('.ant-select-dropdown:not(.ant-select-dropdown-hidden)')")
            choices = evaluate("[...document.querySelectorAll('.ant-select-item-option')].map(e=>e.title)")
            assert "Đã xác minh" not in choices and "Quá hạn" not in choices, choices
            evaluate("[...document.querySelectorAll('.ant-select-item-option')].find(e=>e.title==='Chờ xác minh').click()")
            before_lists = fixture["list_calls"]
            evaluate("document.querySelector('.task-detail__update-form button').click()")
            assert "Quá hạn" in evaluate("document.querySelector('.task-detail__hero .status-tag').textContent"), "UI changed status before API success"
            wait("document.querySelector('.task-detail__update .ant-alert')")
            assert "Quá hạn" in evaluate("document.querySelector('.task-detail__hero .status-tag').textContent"), "Failed write left a fabricated status"
            assert fixture["task"]["assignees"][0]["status"] == "IN_PROGRESS"
            fixture["fail"] = False
            evaluate("document.querySelector('.task-detail__update-form button').click()")
            wait("document.querySelector('.task-detail__hero .status-tag').textContent.includes('Chờ xác minh')")
            assert fixture["writes"][-1] == {"status": "SUBMITTED", "progress_percent": 100}
            assert evaluate("document.querySelectorAll('.task-detail__metrics strong')[1].textContent") == "100%"
            assert fixture["list_calls"] == before_lists, "Successful update unnecessarily reloaded all task lists"
            assert not evaluate("document.querySelector('.task-detail__update .ant-alert')")
            print("Actual assignment progress, allowed choices, failed write without optimistic status, successful retry and server response sync: PASS", flush=True)

            for width in (768, 390, 320):
                tools.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 1100, "deviceScaleFactor": 1, "mobile": False}, page)
                assert evaluate("document.querySelector('.task-detail-drawer .ant-drawer-body').scrollWidth <= document.querySelector('.task-detail-drawer .ant-drawer-body').clientWidth + 1"), width
                if width == 390:
                    evaluate("new Promise(resolve=>setTimeout(resolve,2500))")
                    screenshot("mobile-submitted")
            print("Drawer fits 768/390/320px: PASS", flush=True)

            tools.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1100, "deviceScaleFactor": 1, "mobile": False}, page)
            open_task("/employees/1")
            assert not evaluate("document.querySelector('.task-detail__update')"), "Read-only profile exposed status controls"
            assert len(fixture["writes"]) == 2
            evaluate("document.querySelector('.task-detail__footer .ant-btn-primary').click()")
            wait("location.pathname==='/evidences' && location.search==='?task_id=9'")
            wait("document.querySelector('.page .ant-alert')")
            assert "#9" in evaluate("document.querySelector('.page .ant-alert').textContent")
            print("Profile stays read-only; evidence link selects and filters the correct task: PASS", flush=True)

            user.update(user_id=7, organization_role="UNIT_HEAD")
            tools.call("Page.navigate", {"url": origin + "/tasks"}, page)
            wait("document.querySelector('[data-node-key=assigned]')")
            evaluate("document.querySelector('[data-node-key=assigned] .ant-tabs-tab-btn').click()")
            wait("document.querySelector('.ant-tabs-tabpane-active .ant-table-tbody tr[data-row-key]')")
            evaluate("document.querySelector('.ant-tabs-tabpane-active .ant-table-tbody tr[data-row-key]').click()")
            wait("document.querySelector('.task-detail')")
            assert not evaluate("document.querySelector('.task-detail__update')"), "Manager can change a subordinate's progress"
            assert evaluate("[...document.querySelectorAll('.task-detail__footer button')].some(e=>e.textContent.includes('Sửa nhiệm vụ'))")
            assert evaluate("document.querySelectorAll('.task-detail__verify button').length") == 1, "Verification is not scoped to permitted recipients"
            screenshot("manager-review")
            evaluate("document.querySelector('.task-detail__verify button').click()")
            wait("document.querySelector('.ant-modal-title')?.textContent.includes('Lê Quốc Huy')")
            print("Creator edit permission, participant-only progress and manager verification action: PASS", flush=True)
            assert not tools.errors, tools.errors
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
