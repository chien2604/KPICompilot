import unittest
from types import SimpleNamespace

from services.work_catalog_service import is_catalog_item_assignable


def catalog(
    scope: str,
    *,
    code: str = "DC.01",
    department_code: str | None = None,
):
    """Tạo bản ghi danh mục tối giản phục vụ kiểm thử."""

    return SimpleNamespace(
        is_active=True,
        catalog_scope=scope,
        code=code,
        department_code=department_code,
    )


def target(
    role: str,
    *,
    department_code: str = "PHONG_KINH_TE",
    areas=(),
):
    """Tạo hồ sơ đích tối giản phục vụ kiểm thử."""

    return SimpleNamespace(
        is_kpi_eligible=True,
        organization_role=role,
        department=SimpleNamespace(code=department_code),
        work_areas=[SimpleNamespace(area_code=area) for area in areas],
    )


class WorkCatalogMatchingTest(unittest.TestCase):
    """Kiểm tra các quy tắc nghiệp vụ quan trọng của thành phần tương ứng."""

    def test_common_item_is_available_to_eligible_personnel(self):
        """Cho phép cán bộ thuộc diện KPI sử dụng mã công việc dùng chung."""

        self.assertTrue(
            is_catalog_item_assignable(catalog("COMMON"), target("SPECIALIST"))
        )

    def test_leadership_item_is_not_available_to_specialist(self):
        """Không cho chuyên viên sử dụng mã công việc dành cho lãnh đạo."""

        self.assertFalse(
            is_catalog_item_assignable(
                catalog("LEADERSHIP"),
                target("SPECIALIST"),
            )
        )

    def test_department_item_requires_department_and_area(self):
        """Yêu cầu mã riêng khớp cả đơn vị và lĩnh vực của cán bộ."""

        item = catalog(
            "DEPARTMENT",
            code="KTNN.01",
            department_code="PHONG_KINH_TE",
        )
        self.assertTrue(
            is_catalog_item_assignable(
                item,
                target("SPECIALIST", areas=("KTNN",)),
            )
        )
        self.assertFalse(
            is_catalog_item_assignable(
                item,
                target("SPECIALIST", areas=("KTTC",)),
            )
        )

    def test_unit_head_can_use_department_catalog(self):
        """Cho phép trưởng đơn vị sử dụng danh mục riêng của đơn vị mình."""

        item = catalog(
            "DEPARTMENT",
            code="KTNN.01",
            department_code="PHONG_KINH_TE",
        )
        self.assertTrue(is_catalog_item_assignable(item, target("UNIT_HEAD")))

    def test_department_wide_area_allows_catalog_when_source_has_no_specialism(self):
        """Cho phép danh mục của đơn vị khi nguồn chỉ ghi chức danh chung."""

        item = catalog(
            "DEPARTMENT",
            code="KTNN.01",
            department_code="PHONG_KINH_TE",
        )
        self.assertTrue(
            is_catalog_item_assignable(
                item,
                target("SPECIALIST", areas=("TOAN_DON_VI",)),
            )
        )


if __name__ == "__main__":
    unittest.main()
