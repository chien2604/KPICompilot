"""Đồng bộ các mẫu KPI và tiêu chí đã được phê duyệt."""

from collections.abc import Iterable

from core.organization import NGUYEN_HUU_TUNG_KPI_TEMPLATE, POSITION_TEMPLATES
from db.models.kpi import DocumentTypeRule, KPICriterion, KPIScore, KPITemplate
from sqlalchemy.orm import Session

DOCUMENT_TYPE_RULES = (
    ("A", "Nhóm A", "Sản phẩm chiến lược hoặc hồ sơ tác động lớn."),
    ("B", "Nhóm B", "Kế hoạch, báo cáo, chuyên đề hoặc văn bản tham mưu."),
    ("C", "Nhóm C", "Hồ sơ hành chính hoặc báo cáo, phối hợp định kỳ."),
    ("D", "Nhóm D", "Biên bản, trao đổi hoặc thông tin nghiệp vụ ngắn."),
)


class KPITemplateService:
    """Tạo lại mẫu chung và mẫu riêng của Nguyễn Hữu Tùng."""

    def __init__(self, database_session: Session) -> None:
        """Lưu phiên cơ sở dữ liệu dùng khi đồng bộ mẫu KPI."""

        self.database_session = database_session

    def replace_templates(
        self,
        common_criteria: Iterable,
        individual_criteria: Iterable | None = None,
    ) -> None:
        """Tạo các mẫu chức vụ và chép đúng bộ tiêu chí tương ứng."""

        self.database_session.query(KPIScore).delete()
        self.database_session.query(KPICriterion).delete()
        self.database_session.query(KPITemplate).delete()
        criteria = list(common_criteria)
        personal_criteria = list(individual_criteria or [])
        for position_template in POSITION_TEMPLATES:
            is_individual_template = (
                position_template.code == NGUYEN_HUU_TUNG_KPI_TEMPLATE
            )
            template = KPITemplate(
                code=position_template.code,
                name=position_template.name,
                target_role=position_template.organization_role,
                total_score=100,
            )
            self.database_session.add(template)
            self.database_session.flush()
            if position_template.code == "CHUA_THUOC_PHAM_VI_KPI":
                continue
            template_criteria = personal_criteria if is_individual_template else criteria
            if is_individual_template and not template_criteria:
                raise ValueError(
                    "Chưa có tiêu chí KPI riêng của Nguyễn Hữu Tùng."
                )
            for criterion in template_criteria:
                self.database_session.add(
                    KPICriterion(
                        template_id=template.id,
                        group_code=criterion.group_code,
                        group_name=criterion.group_name,
                        criterion_code=criterion.criterion_code,
                        criterion_name=criterion.criterion_name,
                        description=(
                            criterion.description
                            if getattr(criterion, "description", "")
                            else "Tiêu chí chung theo Quyết định 283/QĐ-UBND."
                        ),
                        calculation_rule_text=(
                            "Điểm do người có thẩm quyền đánh giá; "
                            "không do mô hình ngôn ngữ tính."
                        ),
                        max_score=criterion.max_score,
                        sort_order=criterion.sort_order,
                    )
                )
        self._replace_document_type_rules()
        self.database_session.flush()

    def _replace_document_type_rules(self) -> None:
        """Giữ nhóm văn bản làm siêu dữ liệu, không dùng làm hệ số tự tạo."""

        self.database_session.query(DocumentTypeRule).delete()
        for code, name, description in DOCUMENT_TYPE_RULES:
            self.database_session.add(
                DocumentTypeRule(
                    code=code,
                    name=name,
                    description=description,
                    scoring_rule_text=(
                        "Không trực tiếp nhân điểm KPI theo Nghị định 335/2025/NĐ-CP."
                    ),
                )
            )
