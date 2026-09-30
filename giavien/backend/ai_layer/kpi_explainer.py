import json
from pathlib import Path

from ai_layer.llm_client import BaseLLMClient, get_llm_client

PROMPT = Path(__file__).parent / "prompts" / "kpi_explainer_prompt.txt"


class KPIExplainer:
    """Đóng gói chức năng AI tương ứng mà không thay đổi quy tắc nghiệp vụ."""

    def __init__(self, llm: BaseLLMClient | None = None) -> None:
        """Khởi tạo đối tượng và lưu các phụ thuộc cần thiết."""

        self.llm = llm or get_llm_client()

    def explain(self, payload: dict) -> str:
        """Giải thích kết quả đã được hệ thống tính toán."""

        prompt = f"{PROMPT.read_text(encoding='utf-8')}\n\nDữ liệu KPI:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
        try:
            # expect_json=False (mặc định): kết quả là Markdown thuần, không phải JSON.
            return self.llm.complete(prompt)
        except Exception:
            return "Điểm KPI được tính từ Rule Engine dựa trên tiến độ nhiệm vụ, hạn xử lý và minh chứng liên quan."
