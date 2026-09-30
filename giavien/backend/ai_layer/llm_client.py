import json
import logging
from abc import ABC, abstractmethod

from core.config import get_settings

LOGGER = logging.getLogger(__name__)


class BaseLLMClient(ABC):
    """Khai báo giao diện sinh văn bản dùng trong tầng AI."""

    @abstractmethod
    def complete(
        self, prompt: str, system_prompt: str | None = None, expect_json: bool = False
    ) -> str:
        """Hoàn thiện câu lệnh và có thể trả về chuỗi đối tượng JSON."""

        raise NotImplementedError


class UnavailableLLMClient(BaseLLMClient):
    """Trả lời rõ trạng thái không khả dụng mà không bịa dữ liệu."""

    def complete(
        self, prompt: str, system_prompt: str | None = None, expect_json: bool = False
    ) -> str:
        """Trả phản hồi kiểm soát ổn định khi chưa cấu hình nhà cung cấp AI."""

        if "Tóm tắt câu hỏi dưới đây thành tiêu đề ngắn" in prompt:
            question = prompt.split("Câu hỏi:", 1)[-1].strip()
            words = question.replace("?", "").replace(".", "").split()
            return " ".join(words[:8]) or "Hội thoại KPI"
        if expect_json or _expects_json(prompt, system_prompt):
            return json.dumps({}, ensure_ascii=False)
        return "Dịch vụ AI chưa được cấu hình hoặc đang không khả dụng. Hệ thống không tạo nội dung thay thế để tránh sai lệch dữ liệu."


class OpenAILLMClient(BaseLLMClient):
    """Gọi nhà cung cấp hoàn thiện hội thoại tương thích OpenAI."""

    def __init__(self) -> None:
        """Khởi tạo trình khách tương thích OpenAI theo cấu hình."""

        from openai import OpenAI

        settings = get_settings()
        self.model = settings.openai_model
        default_headers = {}
        if settings.openai_base_url and "openrouter.ai" in settings.openai_base_url:
            default_headers = {
                "HTTP-Referer": settings.openrouter_site_url,
                "X-Title": settings.openrouter_app_name,
            }
        self.client = OpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            default_headers=default_headers or None,
            timeout=120.0,  # Tăng timeout của LLM lên 120 giây (2 phút)
        )

    def complete(
        self, prompt: str, system_prompt: str | None = None, expect_json: bool = False
    ) -> str:
        """Gửi một yêu cầu hoàn thiện và trả về nội dung văn bản."""

        kwargs = {}
        if expect_json or _expects_json(prompt, system_prompt):
            kwargs["response_format"] = {"type": "json_object"}
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt or "Bạn là trợ lý AI trả lời tiếng Việt.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.0,
            seed=42,
            **kwargs,
        )
        return response.choices[0].message.content or ""


def _expects_json(prompt: str, system_prompt: str | None) -> bool:
    """Phát hiện câu lệnh yêu cầu rõ phản hồi dạng JSON."""

    content = (prompt + " " + (system_prompt or "")).lower()
    # Tránh tự động nhận diện nhầm khi prompt chứa dữ liệu JSON dumps hoặc cấm hiển thị JSON
    if (
        "dữ liệu hệ thống" in content
        or "graph rag" in content
        or "không hiển thị json" in content
    ):
        return False
    return any(
        x in content
        for x in [
            "trả về json",
            "định dạng json",
            "cấu trúc json",
            "format: json",
            "json_object",
            "return json",
        ]
    )


def get_llm_client() -> BaseLLMClient:
    """Tạo trình khách AI đã cấu hình hoặc trình khách báo không khả dụng."""

    settings = get_settings()
    if settings.openai_api_key:
        try:
            return OpenAILLMClient()
        except Exception as error:
            LOGGER.warning("Không thể khởi tạo nhà cung cấp mô hình ngôn ngữ: %s", error)
    return UnavailableLLMClient()
