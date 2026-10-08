"""
ai_layer/report_generator.py – Sinh báo cáo giao ban dưới dạng HTML fragment bằng LLM.

THIẾT KẾ: Đây là nguồn dữ liệu CHÍNH cho báo cáo (không qua JSON blocks abstraction).
LLM được yêu cầu trả về HTML fragment đầy đủ (kèm tiêu ngữ hành chính, các mục theo
report_generator_prompt.txt) và HTML đó được lưu trực tiếp vào Report.content.

Có retry 1 lần nếu output của LLM không hợp lệ (ví dụ: bị bọc trong ```html, thiếu
tiêu ngữ bắt buộc, hoặc rỗng), để tránh rơi vào fallback cứng khi LLM thật ra có khả
năng tạo đúng nhưng output lần đầu sai format do model tự ý thêm code fence/giải thích.

Mọi lần fallback đều được log WARNING rõ lý do, kèm cờ "_source" gắn vào kết quả
trả về để bên gọi (ReportService) biết và lưu vào summary_json, giúp debug từ DB/API
mà không cần đọc log server.
"""

import logging
import re
from pathlib import Path
from time import perf_counter

from ai_layer.llm_client import BaseLLMClient, get_llm_client

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "report_generator_prompt.txt"

_RETRY_SUFFIX = """

LƯU Ý: Lần trả lời trước của bạn KHÔNG đúng yêu cầu (lỗi: {error}).
Lần này PHẢI tuân thủ NGHIÊM NGẶT các quy tắc:
- CHỈ xuất Markdown thuần, KHÔNG bọc trong ```markdown hoặc bất kỳ markdown code fence nào (ngoại trừ khối tiêu ngữ HTML ở đầu được chấp nhận).
- KHÔNG thêm lời giải thích, lời chào, hoặc ghi chú nào trước/sau báo cáo.
- PHẢI có đúng khối tiêu ngữ hành chính ở đầu.
- PHẢI có đủ 5 mục chính: "## 1. Tình hình chung", "## 2. Điểm sáng", "## 3. Nhiệm vụ chậm",
  "## 4. Cá nhân/đơn vị rủi ro", "## 5. Kiến nghị"."""

_REQUIRED_HEADINGS = [
    "1. Tình hình chung",
    "2. Điểm sáng",
    "3. Nhiệm vụ chậm",
    "4. Cá nhân/đơn vị rủi ro",
    "5. Kiến nghị",
]

_TIEU_NGU_LINE_1 = "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"
_TIEU_NGU_LINE_2 = "Độc lập - Tự do - Hạnh phúc"
_MAX_FIRST_CALL_MS_FOR_RETRY = 8_000
_REPORT_SYSTEM_PROMPT = (
    "Bạn tạo báo cáo hành chính tiếng Việt. Tuân thủ tuyệt đối mẫu, giữ nguyên "
    "từng tiêu đề bắt buộc và chỉ trả về nội dung báo cáo."
)


def _clean_markdown(raw: str) -> str:
    """Loại bỏ code fence markdown nếu LLM lỡ bọc Markdown trong ```markdown ... ```."""
    cleaned = (raw or "").strip()
    cleaned = re.sub(r"^```(?:markdown|html)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _validate_markdown(md: str) -> str | None:
    """Kiểm tra Markdown có đáp ứng các ràng buộc BẮT BUỘC của prompt hay không.

    Trả về None nếu hợp lệ, hoặc chuỗi mô tả lý do không hợp lệ để dùng cho retry/log.
    """
    if not md or len(md.strip()) < 50:
        return "Nội dung quá ngắn hoặc rỗng"

    if _TIEU_NGU_LINE_1 not in md:
        return f"Thiếu tiêu ngữ '{_TIEU_NGU_LINE_1}'"

    if _TIEU_NGU_LINE_2 not in md:
        return f"Thiếu tiêu ngữ '{_TIEU_NGU_LINE_2}'"

    missing_headings = [h for h in _REQUIRED_HEADINGS if h not in md]
    if missing_headings:
        return f"Thiếu các mục bắt buộc: {', '.join(missing_headings)}"

    return None


class ReportGenerator:
    """Đóng gói chức năng AI tương ứng mà không thay đổi quy tắc nghiệp vụ."""

    def __init__(self, llm: BaseLLMClient | None = None) -> None:
        """Khởi tạo bộ sinh báo cáo và nạp mẫu câu lệnh."""

        self.llm = llm or get_llm_client()
        self._prompt_template = PROMPT_PATH.read_text(encoding="utf-8")

    def generate(self, data: dict) -> dict:
        """Sinh báo cáo dạng Markdown từ dữ liệu thống kê.

        Trả về dict {"content": str, "_source": "llm" | "llm_retry" | "fallback"}.
        """
        import json as _json

        prompt = f"{self._prompt_template}\n\nDữ liệu:\n{_json.dumps(data, ensure_ascii=False, indent=2)}"
        llm_class_name = type(self.llm).__name__
        logger.info(
            "[Bộ sinh báo cáo] Gọi mô hình ngôn ngữ (%s) để sinh báo cáo Markdown",
            llm_class_name,
        )

        started = perf_counter()
        md, error, call_failed = self._call_and_validate(prompt)
        first_call_ms = (perf_counter() - started) * 1000
        if md:
            logger.info(
                "[Bộ sinh báo cáo] Mô hình sinh báo cáo thành công ở lần đầu "
                "(%d ký tự, %.1f ms)",
                len(md),
                first_call_ms,
            )
            return {"content": md, "_source": "llm"}

        if call_failed or first_call_ms > _MAX_FIRST_CALL_MS_FOR_RETRY:
            logger.warning(
                "[Bộ sinh báo cáo] Không retry để giữ ngân sách latency "
                "(call_failed=%s, elapsed_ms=%.1f, lỗi=%s).",
                call_failed,
                first_call_ms,
                error,
            )
            return {"content": self._fallback_markdown(error), "_source": "fallback"}

        logger.warning(
            "[Bộ sinh báo cáo] Lần gọi đầu không đạt yêu cầu (%s), đang thử lần hai.",
            error,
        )
        retry_prompt = prompt + _RETRY_SUFFIX.format(error=error)
        md, second_error, _ = self._call_and_validate(retry_prompt)
        if md:
            logger.info(
                "[Bộ sinh báo cáo] Mô hình sinh báo cáo thành công ở lần thử lại (%d ký tự)",
                len(md),
            )
            return {"content": md, "_source": "llm_retry"}

        logger.warning(
            "[Bộ sinh báo cáo] Cả hai lần gọi mô hình (%s) đều không đạt "
            "(lần một: %s | lần hai: %s), dùng báo cáo dự phòng.",
            llm_class_name,
            error,
            second_error,
        )
        return {"content": self._fallback_markdown(second_error), "_source": "fallback"}

    def _call_and_validate(
        self, prompt: str
    ) -> tuple[str | None, str | None, bool]:
        """Gọi mô hình và kiểm tra nội dung Markdown trả về."""

        started = perf_counter()
        try:
            raw = self.llm.complete(prompt, system_prompt=_REPORT_SYSTEM_PROMPT)
        except Exception as exc:
            logger.exception(
                "[Bộ sinh báo cáo] Trình khách mô hình phát sinh ngoại lệ khi hoàn thiện"
            )
            return None, f"Lỗi khi gọi mô hình ngôn ngữ: {exc}", True

        logger.debug(
            "[Bộ sinh báo cáo] Phản hồi gốc, tối đa 500 ký tự đầu: %s",
            raw[:500] if raw else "(rỗng)",
        )
        cleaned = _clean_markdown(raw)
        error = _validate_markdown(cleaned)
        logger.info(
            "[Bộ sinh báo cáo timing] llm_and_validate_ms=%.1f output_chars=%d "
            "valid=%s",
            (perf_counter() - started) * 1000,
            len(cleaned),
            error is None,
        )
        if error:
            return None, error, False
        return cleaned, None, False

    def _fallback_markdown(self, reason: str | None) -> str:
        """Trả về báo cáo Markdown dự phòng khi AI không khả dụng."""

        return (
            "<p style='text-align:center;'><strong>CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM</strong></p>\n"
            "<p style='text-align:center;'><strong>Độc lập - Tự do - Hạnh phúc</strong></p>\n"
            "<h2 style='text-align:center;'>BÁO CÁO GIAO BAN</h2>\n\n"
            "## 1. Tình hình chung\n\n"
            "*Không sinh được báo cáo từ AI"
            f"{f' (lý do: {reason})' if reason else ''}. "
            "Vui lòng kiểm tra cấu hình LLM (GROQ_API_KEY/OPENAI_API_KEY) hoặc thử sinh lại báo cáo.*"
        )
