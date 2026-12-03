"""Check review layouts and assistant interactions using isolated API fixtures.

Requires a production frontend build and Chrome; does not change real records.
"""
import asyncio
import base64
from copy import deepcopy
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
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from smoke_test_internal_chat_browser import DevTools


def main():
    workspace = Path(__file__).resolve().parents[2]
    dist = workspace / "frontend/dist"
    review = workspace / "backend/storage/imports/review-assistant-ui"
    review.mkdir(parents=True, exist_ok=True)
    user = {"user_id": 7, "full_name": "Trần Minh Quân", "role": "user", "is_admin": False,
            "organization_role": "UNIT_HEAD", "department_id": 2}
    criteria = [{"criterion_code": f"A{i}", "criterion_name": name, "max_score": 10} for i, name in enumerate([
        "Chấp hành chủ trương, chính sách và pháp luật", "Tinh thần trách nhiệm và phối hợp trong công việc",
        "Năng lực chuyên môn và đổi mới phương pháp thực hiện"], 1)]
    result = {"total_score": 83.5, "classification": "Hoàn thành tốt nhiệm vụ", "risk_level": "LOW", "score_status": "DRAFT",
              "breakdown_json": {"is_complete": True, "missing_inputs": [], "breakdown": [
                  {"group_code": "A", "group_name": "Tiêu chí chung", "max_score": 30, "score": 27,
                   "reasons": ["Điểm tiêu chí đã được người có thẩm quyền duyệt."]},
                  {"group_code": "B", "group_name": "Kết quả thực hiện nhiệm vụ", "max_score": 70, "score": 56.5,
                   "reasons": ["Tổng hợp khối lượng, chất lượng và tiến độ nhiệm vụ trong kỳ."]}]}}
    analysis = {"evidence_id": 9, "task_id": 9, "relevance_score": .82, "status": "ANALYZED",
                "summary": "Báo cáo phù hợp với nhiệm vụ được giao. Cần bổ sung căn cứ cho các hồ sơ chưa hoàn tất.",
                "extracted_text": "BÁO CÁO KẾT QUẢ RÀ SOÁT HỒ SƠ\n\n" + "Đối chiếu thông tin, tổng hợp kết quả và kiến nghị xử lý các hồ sơ còn thiếu.\n" * 15,
                "checklist": [{"item": "Đúng nội dung nhiệm vụ", "met": True, "note": "Đã tổng hợp kết quả rà soát."},
                              {"item": "Đầy đủ căn cứ đối chiếu", "met": False, "note": "Cần bổ sung danh sách hồ sơ."},
                              {"item": "Có kiến nghị xử lý cụ thể", "met": True}],
                "strengths": ["Bố cục rõ ràng, trình bày đúng trọng tâm."], "weaknesses": ["Bổ sung phụ lục và căn cứ đối chiếu."]}
    fixture = {"score": deepcopy(result), "analysis": deepcopy(analysis), "evidence_error": False,
               "score_error": False, "analyze_error": False, "chat_error": False, "history_error": False,
               "writes": [], "conversations": [], "messages": {}, "next_id": 100, "chat_calls": 0,
               "evaluation_delay": 0, "reads": []}
    app = FastAPI()

    @app.middleware("http")
    async def record_reads(request: Request, call_next):
        if request.method == "GET" and request.url.path.startswith("/api/"):
            fixture["reads"].append(request.url.path)
        return await call_next(request)

    @app.get("/api/auth/me")
    def me():
        return {**user, "access_token": "review-ui-fixture"}

    @app.get("/api/auth/assignable-users")
    def people():
        return [{"id": 2, "full_name": "Nguyễn Minh Anh", "department_name": "Văn phòng", "position_title": "Chuyên viên"}]

    @app.get("/api/kpi/dashboard")
    def dashboard():
        return {"avg_kpi": 83.5, "task_total": 25, "task_completed": 20, "task_overdue": 2}

    @app.get("/api/kpi/users/{person_id}/profile")
    def profile(person_id: int):
        return {"user": {"id": person_id, "full_name": "Nguyễn Minh Anh" if person_id == 2 else user["full_name"],
                         "position_title": "Chuyên viên", "department": "Văn phòng UBND phường Gia Viên", "manager_id": 7,
                         "organization_role": "SPECIALIST", "is_kpi_eligible": True, "kpi_role_template": "CHUYEN_MON_NGHIEP_VU"}}

    @app.get("/api/kpi/criteria")
    def common_criteria():
        return criteria

    @app.get("/api/kpi/users/{person_id}/assessment-inputs")
    def assessment(person_id: int):
        return {"self_scores": {"A1": 9, "A2": 9, "A3": 9}, "reviewed_scores": {"A1": 9, "A2": 9, "A3": 9}, "management_review": {}}

    @app.get("/api/kpi/users/{person_id}/score")
    def score(person_id: int):
        if fixture["score_error"]:
            raise HTTPException(503, "Lỗi tải điểm thử nghiệm")
        if fixture["score"] is None:
            raise HTTPException(404, "Chưa có điểm KPI cho kỳ đã chọn.")
        return fixture["score"]

    @app.get("/api/kpi/users/{person_id}/evaluation")
    async def evaluation(person_id: int, month: str):
        await asyncio.sleep(fixture["evaluation_delay"])
        try:
            current_score = score(person_id)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            current_score = None
        return {"user": profile(person_id)["user"], "score": current_score, "inputs": assessment(person_id),
                "criteria": criteria, "period_month": month}

    @app.put("/api/kpi/users/{person_id}/review")
    @app.put("/api/kpi/users/{person_id}/self-assessment")
    async def save(person_id: int, request: Request):
        fixture["writes"].append({"path": request.url.path, "body": await request.json()})
        return assessment(person_id)

    @app.post("/api/kpi/users/{person_id}/score/recompute")
    def recompute(person_id: int):
        fixture["score"] = deepcopy(result)
        return fixture["score"]

    @app.post("/api/kpi/users/{person_id}/score/confirm")
    def confirm(person_id: int):
        fixture["writes"].append({"path": "confirm"})
        fixture["score"]["score_status"] = "CONFIRMED"
        return fixture["score"]

    @app.get("/api/evidences/9/analysis")
    def evidence():
        if fixture["evidence_error"]:
            raise HTTPException(503, "Lỗi tải minh chứng thử nghiệm")
        return fixture["analysis"]

    @app.get("/api/evidences/9/download")
    def download_evidence():
        if fixture.get("download_error"):
            raise HTTPException(404, "Không tìm thấy tệp minh chứng gốc.")
        return Response(b"%PDF-1.4 original evidence fixture", media_type="application/octet-stream")

    @app.get("/api/evidences")
    def evidence_list():
        item = fixture["analysis"]
        return [{"id": 9, "task_id": 9, "file_name": item.get("file_name"),
                 "source_type": item.get("source_type"), "file_path": item.get("source_url"),
                 "extracted_text": item.get("extracted_text"), "ai_relevance_score": item.get("relevance_score"),
                 "status": "UPLOADED", "verification_status": "PENDING_REVIEW"}]

    @app.get("/api/tasks")
    def task_list():
        return []

    @app.post("/api/evidences/9/analyze")
    def analyze():
        if fixture["analyze_error"]:
            raise HTTPException(503, "Không thể phân tích thử nghiệm")
        fixture["analysis"] = deepcopy(analysis)
        return fixture["analysis"]

    @app.get("/api/tasks/9")
    def task():
        return {"id": 9, "title": "Rà soát và tổng hợp hồ sơ phục vụ công tác quản lý tại phường Gia Viên",
                "status": "SUBMITTED", "work_catalog_code": "VP.01", "deadline": "2026-10-31T16:59:59",
                "conversion_factor": 1.5, "description": "Rà soát hồ sơ, đối chiếu thông tin và lập báo cáo.",
                "assignees": [{"full_name": "Nguyễn Minh Anh"}]}

    @app.get("/api/conversations")
    def conversations():
        if fixture["history_error"]:
            raise HTTPException(503, "Không tải được lịch sử")
        return fixture["conversations"]

    @app.post("/api/conversations")
    def create():
        fixture["next_id"] += 1
        row = {"conversation_id": fixture["next_id"], "title": "Cuộc hội thoại mới"}
        fixture["conversations"].insert(0, row)
        fixture["messages"][row["conversation_id"]] = []
        return row

    @app.get("/api/conversations/{conversation_id}")
    def detail(conversation_id: int):
        if fixture["history_error"]:
            raise HTTPException(503, "Không tải được lịch sử")
        return {"conversation": next(row for row in fixture["conversations"] if row["conversation_id"] == conversation_id),
                "messages": fixture["messages"][conversation_id]}

    @app.post("/api/chatbot/message")
    async def chat(request: Request):
        payload = await request.json()
        fixture["chat_calls"] += 1
        await asyncio.sleep(.6)
        if fixture["chat_error"]:
            raise HTTPException(503, "Trợ lý tạm thời không phản hồi")
        cid = payload["conversation_id"]
        answer = "### Kết quả tra cứu\n\nCó **2 nhiệm vụ quá hạn** cần kiểm tra tiến độ.\n\n- Đối chiếu thời hạn và minh chứng.\n- Liên hệ người phụ trách."
        sources = [{"key": "rule", "title": "Quy định đánh giá KPI", "metadata": {"page": 12}}]
        fixture["messages"][cid].extend([{"message_id": len(fixture["messages"][cid]) + 1, "role": "user", "content": payload["message"]},
                                        {"message_id": len(fixture["messages"][cid]) + 2, "role": "assistant", "content": answer,
                                         "metadata_json": {"sources": sources, "action": "CREATE_TASK_FORM" if "giao nhiệm vụ" in payload["message"] else None}}])
        return {"answer": answer, "conversation_id": cid, "sources": sources, "action": None}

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
        with tempfile.TemporaryDirectory(prefix="review-ui-", ignore_cleanup_errors=True) as browser_profile:
            browser = subprocess.Popen([os.environ.get("CHAT_TEST_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--remote-debugging-port=0",
                f"--user-data-dir={browser_profile}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            port_file = Path(browser_profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 15
            while not port_file.is_file() and time.monotonic() < deadline:
                time.sleep(.1)
            lines = port_file.read_text().splitlines()
            tools = DevTools(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
            target = tools.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            page = tools.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            for domain in ("Page", "Runtime", "Network"):
                tools.call(f"{domain}.enable", session=page)
            tools.call("Page.addScriptToEvaluateOnNewDocument", {"source": f"if(location.origin==={json.dumps(origin)}){{localStorage.setItem('kpi_access_token','review-ui-fixture');localStorage.setItem('kpi_user',{json.dumps(json.dumps(user))});}}"}, page)
            evaluate = lambda script: tools.evaluate(page, script)
            wait = lambda script: tools.wait(page, script)

            def navigate(path, ready):
                tools.call("Page.navigate", {"url": origin + path}, page)
                wait(ready)

            def click(text, selector=".page button"):
                evaluate(f"[...document.querySelectorAll({json.dumps(selector)})].find(e=>e.textContent.includes({json.dumps(text)})).click()")

            def fill(selector, value):
                evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)}); Object.getOwnPropertyDescriptor(e instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype,'value').set.call(e,{json.dumps(value)}); e.dispatchEvent(new Event('input',{{bubbles:true}})); e.dispatchEvent(new Event('change',{{bubbles:true}}));}})()")

            def size(width):
                tools.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 1100, "deviceScaleFactor": 1, "mobile": False}, page)
                evaluate("new Promise(resolve=>setTimeout(resolve,250))")

            def screenshot(name):
                wait("!document.querySelector('.ant-message-notice-content')")
                evaluate("new Promise(resolve=>setTimeout(resolve,350))")
                data = tools.call("Page.captureScreenshot", {"format": "png"}, page)
                (review / f"{name}.png").write_bytes(base64.b64decode(data["data"]))

            def no_overflow():
                assert evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), evaluate("({width:innerWidth,scroll:document.documentElement.scrollWidth})")

            if "--external-link" in sys.argv:
                original_url = "https://example.test/documents/report.pdf?download=1"
                fixture["analysis"] = {
                    **deepcopy(analysis), "source_type": "EXTERNAL_LINK",
                    "source_url": original_url, "file_name": "Báo cáo nhân viên",
                    "extracted_text": None, "relevance_score": 0, "status": "FAILED",
                    "summary": "STALE_FORMAT_ERROR",
                }
                size(1440)
                navigate("/evidences/9/analysis", "document.querySelector('.analysis-review__source')")
                assert evaluate("document.querySelector('.analysis-review__source a').href") == original_url
                assert evaluate("[...document.querySelectorAll('.page a.ant-btn')].filter(e=>e.href===" + json.dumps(original_url) + " && e.target==='_blank').length") == 2
                assert evaluate("[...document.querySelectorAll('.page button')].find(e=>e.textContent.includes('Phân tích lại')).disabled")
                assert "STALE_FORMAT_ERROR" not in evaluate("document.querySelector('.page').textContent")
                assert evaluate("!!document.querySelector('.review-score-placeholder') && !document.querySelector('.page .ant-alert-error')")
                screenshot("evidence-link-desktop")
                for width in (768, 390, 320):
                    size(width)
                    no_overflow()
                    if width == 390:
                        screenshot("evidence-link-mobile")
                fixture["analysis"]["source_url"] = "javascript:alert(1)"
                navigate("/evidences/9/analysis", "document.querySelector('.analysis-review__source .ant-alert-warning')")
                assert not evaluate("document.querySelector('.analysis-review__source a')")
                fixture["analysis"]["source_url"] = original_url
                size(1440)
                navigate("/evidences", "document.querySelector('.evidence-file-name')")
                assert evaluate("[...document.querySelectorAll('.ant-table a.ant-btn')].some(e=>e.href===" + json.dumps(original_url) + " && e.target==='_blank' && e.textContent.includes('Mở liên kết'))")
                assert "Chưa trích xuất" in evaluate("document.querySelector('.ant-table').textContent")
                assert not evaluate("document.querySelector('.ant-table .evidence-score')")
                no_overflow()
                screenshot("evidence-link-list")
                fixture["analysis"] = deepcopy(analysis)
                fixture["analysis"].update(source_type="FILE_UPLOAD", file_name="fixture-evidence.pdf")
                navigate("/evidences/9/analysis", "document.querySelector('.analysis-review__checklist')")
                assert evaluate("document.querySelector('.analysis-review__source').textContent.includes('Tải tệp gốc')")
                assert evaluate("!!document.querySelector('.analysis-review__document pre')")
                assert "82" in evaluate("document.querySelector('.analysis-review__score').textContent")
                downloads = Path(browser_profile) / "downloads"
                downloads.mkdir()
                tools.call("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(downloads)})
                click("Tải tệp gốc", ".analysis-review__source button")
                deadline = time.monotonic() + 10
                downloaded = downloads / "fixture-evidence.pdf"
                while not downloaded.is_file() and time.monotonic() < deadline:
                    time.sleep(.1)
                assert downloaded.read_bytes() == b"%PDF-1.4 original evidence fixture"
                screenshot("evidence-file-desktop")
                fixture["download_error"] = True
                click("Tải tệp gốc", ".analysis-review__source button")
                wait("document.querySelector('.ant-message-error')")
                fixture["download_error"] = False
                for width in (768, 390, 320):
                    size(width)
                    no_overflow()
                size(1440)
                navigate("/evidences", "document.querySelector('.evidence-file-name')")
                assert evaluate("document.querySelector('.ant-table').textContent.includes('Tải tệp gốc')")
                assert not tools.errors, tools.errors
                print("Evidence: original links and file downloads in list/analysis, original bytes downloaded, download error shown, stale link AI result hidden, unsafe URL blocked, file analysis preserved; widths 1440/768/390/320: PASS", flush=True)
                return

            size(1440)
            navigate("/evidences/9/analysis", "document.querySelector('.analysis-review__checklist')")
            assert "82" in evaluate("document.querySelector('.analysis-review__score').textContent")
            assert "Chờ xác minh" in evaluate("document.querySelector('.analysis-review__context').textContent")
            assert "undefined" not in evaluate("document.querySelector('.page').textContent")
            assert evaluate("parseFloat(getComputedStyle(document.querySelector('.analysis-review__context h3')).fontSize) <= 16"), "Legacy heading style overrode the review layout"
            screenshot("evidence-desktop")
            click("Điểm mạnh & cải thiện", ".ant-tabs-tab")
            assert "Bổ sung phụ lục" in evaluate("document.querySelector('.ant-tabs-tabpane-active').textContent")
            for width in (768, 390, 320):
                size(width); no_overflow()
                if width == 390: screenshot("evidence-mobile")
            fixture["analysis"].update(relevance_score=None, summary=None, checklist=[])
            navigate("/evidences/9/analysis", "document.querySelector('.review-score-placeholder')")
            assert "Chưa có điểm phân tích" in evaluate("document.querySelector('.page').textContent")
            fixture["analyze_error"] = True
            click("Phân tích lại")
            wait("document.querySelector('.ant-message-error')")
            fixture["analyze_error"] = False
            click("Phân tích lại")
            wait("document.querySelector('.analysis-review__checklist')")
            fixture["evidence_error"] = True
            navigate("/evidences/9/analysis", "document.querySelector('.page .ant-alert-error')")
            fixture["evidence_error"] = False
            click("Thử lại")
            wait("document.querySelector('.analysis-review__checklist')")
            print("Evidence score normalization, no-score state, localized task status, tabs and API failure/retry: PASS", flush=True)

            size(1440)
            fixture["reads"].clear()
            navigate("/kpi/2", "document.querySelector('.kpi-criterion-row')")
            assert fixture["reads"].count("/api/kpi/users/2/evaluation") == 1
            assert not any(path.endswith(("/profile", "/score", "/assessment-inputs", "/criteria", "/assignable-users")) for path in fixture["reads"]), fixture["reads"]
            assert "Công chức chuyên môn" in evaluate("document.querySelector('.kpi-person-card').textContent")
            assert evaluate("getComputedStyle(document.querySelector('.kpi-person-card .ant-card-body')).display === 'block'"), "Legacy person-card flex layout squeezed the identity"
            screenshot("evaluation-desktop")
            fill(".kpi-criterion-row input", "8")
            assert evaluate("[...document.querySelectorAll('.kpi-sticky-actions button')].find(e=>e.textContent.includes('Xác nhận')).disabled")
            click("Lưu và tính điểm")
            wait("document.querySelector('.kpi-evaluation__save-state')?.textContent==='Đánh giá tháng hiện tại'")
            assert fixture["writes"][-1]["body"]["common_scores"]["A1"] == 8
            click("Xác nhận điểm")
            wait("document.querySelector('.kpi-result-card')?.textContent.includes('Đã xác nhận')")
            for width in (768, 390, 320):
                size(width); no_overflow()
                if width == 390: screenshot("evaluation-mobile")
            fixture["score"] = None
            navigate("/kpi/2", "document.querySelector('.kpi-assistant-card')")
            assert "Chưa có kết quả tính điểm" in evaluate("document.querySelector('.kpi-assistant-card').textContent")
            assert not evaluate("document.querySelector('.kpi-assistant-card__complete')")
            fixture["score_error"] = True
            navigate("/kpi/2", "document.querySelector('.page .ant-alert-error')")
            fixture["score_error"] = False
            click("Thử lại")
            wait("document.querySelector('.kpi-criterion-row')")
            fixture["score"] = deepcopy(result)
            navigate("/kpi/7", "document.querySelector('.kpi-criterion-row')")
            click("Lưu tự đánh giá")
            wait("document.querySelector('.ant-message-success')")
            assert fixture["writes"][-1]["path"].endswith("self-assessment")
            print("Evaluation self/reviewer actions, save payload, confirm after recompute, no-score and 503 distinction: PASS", flush=True)

            # Client navigation keeps the provider; revisits show a snapshot immediately and refresh it.
            size(1440)
            click("Trợ lý", ".ant-menu-item")
            wait("document.querySelector('.assistant-page')")
            evaluate("new Promise(resolve=>setTimeout(resolve,1100))")
            fixture["evaluation_delay"] = 1.5
            fixture["score"]["total_score"] = 92
            before = fixture["reads"].count("/api/kpi/users/7/evaluation")
            started = time.monotonic()
            click("Đánh giá", ".ant-menu-item")
            wait("document.querySelector('.kpi-evaluation')")
            assert time.monotonic() - started < 1.0, "Cached navigation still waited for the API"
            assert "83.5" in evaluate("document.querySelector('.kpi-result-card').textContent")
            assert evaluate("[...document.querySelectorAll('.kpi-sticky-actions button')].find(e=>e.textContent.includes('Lưu')).disabled")
            wait("document.querySelector('.kpi-result-card')?.textContent.includes('92/100')")
            assert fixture["reads"].count("/api/kpi/users/7/evaluation") == before + 1
            # A failed refresh keeps a visible snapshot but blocks writes until a successful retry.
            click("Trợ lý", ".ant-menu-item")
            wait("document.querySelector('.assistant-page')")
            evaluate("new Promise(resolve=>setTimeout(resolve,1100))")
            fixture["score_error"] = True
            click("Đánh giá", ".ant-menu-item")
            wait("document.querySelector('.kpi-evaluation .ant-alert-warning')")
            assert "92/100" in evaluate("document.querySelector('.kpi-result-card').textContent")
            assert evaluate("[...document.querySelectorAll('.kpi-sticky-actions button')].find(e=>e.textContent.includes('Lưu')).disabled")
            fixture["score_error"] = False
            fixture["evaluation_delay"] = 0
            click("Thử lại")
            wait("!document.querySelector('.kpi-evaluation .ant-alert-warning') && !document.querySelector('.kpi-evaluation [role=status]')")
            # First-load hover prefetch starts before navigation and is reused on entry.
            navigate("/copilot", "document.querySelector('.assistant-page')")
            fixture["evaluation_delay"] = .8
            before = fixture["reads"].count("/api/kpi/users/7/evaluation")
            evaluate("[...document.querySelectorAll('.ant-menu-item')].find(e=>e.textContent.includes('Đánh giá')).dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))")
            wait(f"document.querySelector('.assistant-page')")
            evaluate("new Promise(resolve=>setTimeout(resolve,150))")
            assert fixture["reads"].count("/api/kpi/users/7/evaluation") == before + 1, "Menu hover did not prefetch evaluation"
            click("Đánh giá", ".ant-menu-item")
            wait("document.querySelector('.kpi-evaluation')")
            assert fixture["reads"].count("/api/kpi/users/7/evaluation") == before + 1, "Navigation duplicated the hover prefetch"
            fixture["evaluation_delay"] = 0
            print("Evaluation: 1 cold-load API, immediate cached revisit, fresh API result, writes blocked on refresh/error, retry and shared hover prefetch: PASS", flush=True)

            size(1440)
            fixture["history_error"] = True
            navigate("/copilot", "document.querySelector('.assistant-page .ant-alert-warning')")
            fixture["history_error"] = False
            click("Thử lại")
            wait("document.querySelector('.assistant-thread__suggestions button:not(:disabled)')")
            navigate("/copilot", "document.querySelector('.assistant-thread__suggestions button:not(:disabled)')")
            screenshot("assistant-welcome-desktop")
            evaluate("document.querySelector('.assistant-thread__suggestions button').click()")
            wait("document.querySelector('.assistant-thread__pending')")
            assert "Phân tích kết quả KPI" in evaluate("document.querySelector('.assistant-thread__messages').textContent"), "First optimistic message disappeared"
            wait("document.querySelector('.assistant-thread__sources')")
            assert "Trang 12" in evaluate("document.querySelector('.assistant-thread__sources').textContent")
            screenshot("assistant-conversation-desktop")
            fixture["chat_error"] = True
            fill(".assistant-thread__composer textarea", "Kiểm tra nhiệm vụ giúp tôi")
            evaluate("document.querySelector('[aria-label=\"Gửi tin nhắn\"]').click()")
            wait("document.querySelector('.assistant-thread__message--error')")
            assert evaluate("document.querySelector('.assistant-thread__composer textarea').value") == "Kiểm tra nhiệm vụ giúp tôi"
            fixture["chat_error"] = False
            evaluate("document.querySelector('[aria-label=\"Gửi tin nhắn\"]').click()")
            wait("!document.querySelector('.assistant-thread__message--error') && !document.querySelector('.assistant-thread__pending')")
            fixture["history_error"] = True
            fill(".assistant-thread__composer textarea", "Tải phản hồi khi lịch sử gián đoạn")
            evaluate("document.querySelector('[aria-label=\"Gửi tin nhắn\"]').click()")
            wait("document.querySelector('.assistant-thread__pending')")
            wait("!document.querySelector('.assistant-thread__pending')")
            assert not evaluate("document.querySelector('.assistant-thread__message--error')"), "Successful chat was marked as failed when history refresh failed"
            assert evaluate("document.querySelectorAll('.assistant-thread__sources').length") == 3
            fixture["history_error"] = False
            fill(".assistant-thread__composer textarea", "giao nhiệm vụ")
            evaluate("document.querySelector('[aria-label=\"Gửi tin nhắn\"]').click()")
            wait("document.querySelector('.assistant-thread__bubble button')")
            click("Điền biểu mẫu")
            wait("document.querySelector('.ant-modal-title')?.textContent.includes('Giao nhiệm vụ')")
            evaluate("document.querySelector('.ant-modal-close').click()")
            for width in (768, 390, 320):
                size(width); no_overflow()
                assert not evaluate("document.querySelector('.conversation-sidebar')"), "History should collapse when entering the mobile layout"
                if width == 390:
                    screenshot("assistant-conversation-mobile")
                    evaluate("document.querySelector('[aria-label=\"Hiện lịch sử hội thoại\"]').click()")
                    assert evaluate("document.querySelector('.conversation-sidebar').getBoundingClientRect().height > 400")
                    evaluate("document.querySelector('[aria-label=\"Ẩn lịch sử hội thoại\"]').click()")
            print("Assistant conversation persistence, optimistic first message, source citations, failed-send draft restore and task action: PASS", flush=True)

            navigate("/evidences/9/analysis", "document.querySelector('.analysis-review__checklist')")
            evaluate("document.querySelector('.assistant-floating__trigger').click()")
            wait("document.querySelector('.assistant-floating__popup')")
            assert evaluate("(()=>{const r=document.querySelector('.assistant-floating__popup').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()")
            evaluate("document.querySelector('.assistant-floating__popup .assistant-thread__suggestions button').click()")
            wait("document.querySelector('.assistant-floating__popup .assistant-thread__sources')")
            no_overflow()
            screenshot("floating-assistant-mobile")
            size(1440)
            screenshot("floating-assistant-desktop")
            assert not tools.errors, tools.errors
            print(f"Floating assistant fits mobile, preserves citations; desktop/mobile widths 1440/768/390/320: PASS\nScreenshots: {review}", flush=True)
    finally:
        if tools: tools.ws.close()
        if browser:
            browser.terminate()
            browser.wait(timeout=10)
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()


if __name__ == "__main__":
    main()
