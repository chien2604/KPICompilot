import json
import logging
from abc import ABC, abstractmethod
from functools import lru_cache
from time import perf_counter

import requests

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

        settings = get_settings()
        self.model = settings.openai_model
        self.is_openrouter = bool(
            settings.openai_base_url and "openrouter.ai" in settings.openai_base_url
        )
        self.max_tokens = getattr(settings, "llm_max_tokens", 1600)
        self.timeout_seconds = getattr(settings, "llm_timeout_seconds", 18.0)
        base_url = settings.openai_base_url or "https://api.openai.com/v1"
        self.endpoint = f"{base_url.rstrip('/')}/chat/completions"
        default_headers = {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        if settings.openai_base_url and "openrouter.ai" in settings.openai_base_url:
            default_headers["HTTP-Referer"] = settings.openrouter_site_url
        self.session = requests.Session()
        self.session.headers.update(default_headers)

    def complete(
        self, prompt: str, system_prompt: str | None = None, expect_json: bool = False
    ) -> str:
        """Gửi một yêu cầu hoàn thiện và trả về nội dung văn bản."""

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt
                    or "Bạn là trợ lý AI trả lời tiếng Việt.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.0,
            "max_tokens": self.max_tokens,
            # Streaming nội bộ giúp OpenRouter trả token ngay thay vì giữ toàn bộ
            # response. Backend vẫn ghép lại thành chuỗi cho API hiện tại.
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if expect_json or _expects_json(prompt, system_prompt):
            payload["response_format"] = {"type": "json_object"}
        if self.is_openrouter:
            payload["provider"] = {"sort": "latency", "allow_fallbacks": True}
            payload["reasoning"] = {"effort": "minimal", "exclude": True}
        started = perf_counter()
        first_content_at = None
        response_id = None
        prompt_tokens = None
        completion_tokens = None
        parts: list[str] = []
        try:
            with self.session.post(
                self.endpoint,
                json=payload,
                stream=True,
                timeout=(3, self.timeout_seconds),
            ) as response:
                response.raise_for_status()
                for raw_bytes in response.iter_lines(decode_unicode=False):
                    now = perf_counter()
                    if now - started > self.timeout_seconds:
                        raise TimeoutError(
                            f"LLM vượt quá {self.timeout_seconds:g} giây."
                        )
                    if not raw_bytes:
                        continue
                    raw_line = raw_bytes.decode("utf-8")
                    if not raw_line.startswith("data: "):
                        continue
                    raw_data = raw_line[6:]
                    if raw_data == "[DONE]":
                        break
                    event = json.loads(raw_data)
                    if event.get("error"):
                        raise RuntimeError("Nhà cung cấp LLM trả về lỗi trong stream.")
                    response_id = response_id or event.get("id")
                    usage = event.get("usage") or {}
                    prompt_tokens = usage.get("prompt_tokens", prompt_tokens)
                    completion_tokens = usage.get(
                        "completion_tokens", completion_tokens
                    )
                    for choice in event.get("choices", []):
                        content = (choice.get("delta") or {}).get("content") or ""
                        if content:
                            first_content_at = first_content_at or now
                            parts.append(content)
        except Exception:
            LOGGER.exception(
                "[LLM timing] model=%s status=error elapsed_ms=%.1f prompt_chars=%d",
                self.model,
                (perf_counter() - started) * 1000,
                len(prompt),
            )
            raise
        content = "".join(parts)
        LOGGER.info(
            "[LLM timing] model=%s status=ok first_token_ms=%s elapsed_ms=%.1f "
            "generation_ms=%s prompt_chars=%d prompt_tokens=%s "
            "completion_tokens=%s response_id=%s",
            self.model,
            f"{(first_content_at - started) * 1000:.1f}"
            if first_content_at
            else None,
            (perf_counter() - started) * 1000,
            f"{(perf_counter() - first_content_at) * 1000:.1f}"
            if first_content_at
            else None,
            len(prompt),
            prompt_tokens,
            completion_tokens,
            response_id,
        )
        return content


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


@lru_cache(maxsize=1)
def get_llm_client() -> BaseLLMClient:
    """Tạo trình khách AI đã cấu hình hoặc trình khách báo không khả dụng."""

    settings = get_settings()
    if settings.openai_api_key:
        try:
            return OpenAILLMClient()
        except Exception as error:
            LOGGER.warning("Không thể khởi tạo nhà cung cấp mô hình ngôn ngữ: %s", error)
    return UnavailableLLMClient()
