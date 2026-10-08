"""Call the PaddleOCR-VL service without losing PDF page boundaries."""

import time

import requests

from core.config import get_settings


def ocr_document(data: bytes, filename: str) -> dict[int, str]:
    base_url = get_settings().ocr_api_url.rstrip("/")
    if not base_url:
        raise RuntimeError("OCR_API_URL chưa được cấu hình.")

    try:
        with requests.Session() as session:
            upload = session.post(
                f"{base_url}/api/jobs",
                files={"file": (filename, data, "application/pdf")},
                timeout=60,
            )
            upload.raise_for_status()
            job_id = upload.json()["id"]

            started = session.post(f"{base_url}/api/jobs/{job_id}/extract", timeout=30)
            started.raise_for_status()

            deadline = time.monotonic() + 1800
            while True:
                status = session.get(f"{base_url}/api/jobs/{job_id}", timeout=30)
                status.raise_for_status()
                job = status.json()
                if job.get("status") == "done":
                    break
                if job.get("status") == "error":
                    raise RuntimeError(f"OCR thất bại: {job.get('error', 'không rõ lỗi')}.")
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"OCR quá 30 phút cho {filename} (job {job_id}).")
                time.sleep(2)

            result = session.get(f"{base_url}/api/jobs/{job_id}/text", timeout=60)
            result.raise_for_status()
            pages = result.json()["pages"]
            return {int(page["page"]): page["text"] for page in pages}
    except (requests.RequestException, KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"Không gọi được OCR API cho {filename}.") from error
