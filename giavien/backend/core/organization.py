"""Khai báo vai trò tổ chức và mẫu KPI của UBND phường Gia Viên."""

from dataclasses import dataclass

ADMIN_ROLE = "admin"
USER_ROLE = "user"
ADMIN_TEMPLATE = "ADMIN"

SYSTEM_ADMIN_ROLE = "SYSTEM_ADMIN"
UBND_AUTHORITY_ROLE = "UBND_AUTHORITY"
# Giữ bí danh để các mô-đun cũ và dữ liệu đã lưu tiếp tục hoạt động khi chuyển đổi.
LEADERSHIP_ROLE = UBND_AUTHORITY_ROLE
UNIT_HEAD_ROLE = "UNIT_HEAD"
UNIT_DEPUTY_ROLE = "UNIT_DEPUTY"
SPECIALIST_ROLE = "SPECIALIST"
OUT_OF_SCOPE_ROLE = "OUT_OF_SCOPE"
NGUYEN_HUU_TUNG_KPI_TEMPLATE = "NGUYEN_HUU_TUNG_TRUONG_PHONG_KINH_TE"
NGUYEN_HUU_TUNG_FULL_NAME = "Nguyễn Hữu Tùng"


@dataclass(frozen=True)
class PositionTemplate:
    """Mô tả một vai trò tổ chức, mẫu KPI và cấp phân quyền."""

    code: str
    name: str
    permission_level: int
    organization_role: str
    restricted_to_full_name: str | None = None


POSITION_TEMPLATES = (
    PositionTemplate(
        code="LANH_DAO_XA",
        name="Người có thẩm quyền UBND phường",
        permission_level=1,
        organization_role=UBND_AUTHORITY_ROLE,
    ),
    PositionTemplate(
        code="LANH_DAO_DON_VI",
        name="Trưởng đơn vị",
        permission_level=2,
        organization_role=UNIT_HEAD_ROLE,
    ),
    PositionTemplate(
        code=NGUYEN_HUU_TUNG_KPI_TEMPLATE,
        name="Nguyễn Hữu Tùng - Trưởng phòng Kinh tế",
        permission_level=2,
        organization_role=UNIT_HEAD_ROLE,
        restricted_to_full_name=NGUYEN_HUU_TUNG_FULL_NAME,
    ),
    PositionTemplate(
        code="PHO_LANH_DAO_DON_VI",
        name="Phó trưởng đơn vị",
        permission_level=3,
        organization_role=UNIT_DEPUTY_ROLE,
    ),
    PositionTemplate(
        code="CHUYEN_MON_NGHIEP_VU",
        name="Công chức chuyên môn, nghiệp vụ",
        permission_level=4,
        organization_role=SPECIALIST_ROLE,
    ),
    PositionTemplate(
        code="CHUA_THUOC_PHAM_VI_KPI",
        name="Nhân sự ngoài phạm vi KPI UBND",
        permission_level=5,
        organization_role=OUT_OF_SCOPE_ROLE,
    ),
)

TEMPLATE_BY_CODE = {template.code: template for template in POSITION_TEMPLATES}


def resolve_position_template(
    organization_role: str,
    full_name: str | None = None,
) -> PositionTemplate:
    """Chọn mẫu chức vụ từ vai trò và họ tên do trình nhập sinh ra."""

    for template in POSITION_TEMPLATES:
        if (
            template.organization_role == organization_role
            and template.restricted_to_full_name == full_name
        ):
            return template
    for template in POSITION_TEMPLATES:
        if (
            template.organization_role == organization_role
            and template.restricted_to_full_name is None
        ):
            return template
    raise ValueError(f"Vai trò tổ chức không hợp lệ: {organization_role}")


def get_template_or_error(
    template_code: str,
    full_name: str | None = None,
) -> PositionTemplate:
    """Trả về mẫu chức vụ hợp lệ hoặc báo lỗi bằng tiếng Việt."""

    template = TEMPLATE_BY_CODE.get(template_code)
    if template is None:
        raise ValueError(f"Mẫu chức vụ không hợp lệ: {template_code}")
    if (
        template.restricted_to_full_name is not None
        and template.restricted_to_full_name != full_name
    ):
        raise ValueError(
            f"Mẫu KPI {template.code} chỉ dành cho "
            f"{template.restricted_to_full_name}."
        )
    return template


def list_position_templates() -> list[dict]:
    """Trả về danh sách mẫu chức vụ dùng cho API quản trị."""

    return [
        {
            "code": template.code,
            "name": template.name,
            "permission_level": template.permission_level,
            "organization_role": template.organization_role,
            "restricted_to_full_name": template.restricted_to_full_name,
        }
        for template in POSITION_TEMPLATES
    ]
