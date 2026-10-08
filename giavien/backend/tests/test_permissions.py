import unittest
from types import SimpleNamespace

from core.permissions import (
    can_assign_to,
    can_confirm_kpi,
    can_manage_task,
    can_score,
    can_self_assess,
    can_verify_task_result,
    can_assign_task,
    get_assignable_users,
)


def user(
    user_id: int,
    organization_role: str,
    *,
    role: str = "user",
    department_id: int | None = 10,
    manager_id: int | None = None,
    domain: str = "UBND",
    eligible: bool = True,
    scope: dict | None = None,
    areas: tuple[str, ...] = (),
    active: bool = True,
):
    """Tạo đối tượng nhân sự tối giản phục vụ kiểm thử."""

    return SimpleNamespace(
        id=user_id,
        role=role,
        organization_role=organization_role,
        organization_domain=domain,
        department_id=department_id,
        manager_id=manager_id,
        is_kpi_eligible=eligible,
        management_scope_json=scope or {},
        work_areas=[SimpleNamespace(area_code=code) for code in areas],
        is_active=active,
    )


class PermissionMatrixTest(unittest.TestCase):
    """Kiểm tra các quy tắc nghiệp vụ quan trọng của thành phần tương ứng."""

    def test_system_admin_cannot_perform_business_actions(self):
        """Bảo đảm quản trị hệ thống không giao việc hoặc chấm KPI nghiệp vụ."""
        administrator = user(1, "SYSTEM_ADMIN", role="admin", domain="SYSTEM")
        specialist = user(2, "SPECIALIST", manager_id=3)
        self.assertFalse(can_assign_to(administrator, specialist))
        self.assertFalse(can_score(administrator, specialist))
        self.assertFalse(can_manage_task(administrator, 1))

    def test_ubnd_authority_assigns_configured_direct_reports(self):
        """Cho phép lãnh đạo giao việc cho tuyến trực tiếp đã cấu hình."""

        authority = user(1, "UBND_AUTHORITY", department_id=1, eligible=False)
        head = user(2, "UNIT_HEAD", manager_id=1)
        specialist = user(3, "SPECIALIST", manager_id=2)
        headless_unit_specialist = user(
            4,
            "SPECIALIST",
            department_id=30,
            manager_id=1,
        )
        self.assertTrue(can_assign_to(authority, head))
        self.assertFalse(can_assign_to(authority, specialist))
        self.assertTrue(can_assign_to(authority, headless_unit_specialist))

    def test_unit_head_assigns_only_same_unit_staff(self):
        """Bảo đảm trưởng đơn vị chỉ giao việc cho cán bộ cùng đơn vị."""
        head = user(1, "UNIT_HEAD")
        own_specialist = user(2, "SPECIALIST", manager_id=1)
        other_specialist = user(3, "SPECIALIST", department_id=20, manager_id=4)
        self.assertTrue(can_assign_to(head, own_specialist))
        self.assertFalse(can_assign_to(head, other_specialist))

    def test_inactive_personnel_cannot_receive_task(self):
        """Tài khoản chưa kích hoạt không được nhận nhiệm vụ."""

        head = user(1, "UNIT_HEAD")
        inactive_specialist = user(
            2,
            "SPECIALIST",
            manager_id=1,
            active=False,
        )
        self.assertFalse(can_assign_to(head, inactive_specialist))
        self.assertFalse(can_assign_task(head, inactive_specialist))
        self.assertEqual(get_assignable_users(head, [inactive_specialist]), [])

    def test_deputy_with_whole_unit_scope_assigns_unconfigured_colleagues(self):
        deputy = user(1, "UNIT_DEPUTY", scope={"work_area_codes": ["TOAN_DON_VI"]})
        colleague = user(2, "SPECIALIST", manager_id=3, active=True)
        outsider = user(4, "SPECIALIST", department_id=20, active=True)
        self.assertTrue(can_assign_task(deputy, colleague))
        self.assertTrue(can_verify_task_result(deputy, colleague))
        self.assertFalse(can_score(deputy, colleague))
        self.assertFalse(can_assign_task(deputy, outsider))

    def test_deputy_requires_explicit_overlapping_scope(self):
        """Bảo đảm cấp phó chỉ giao việc trong lĩnh vực được cấu hình."""
        deputy = user(
            1,
            "UNIT_DEPUTY",
            scope={"all_department": False, "work_area_codes": ["KTNN"]},
        )
        in_scope = user(2, "SPECIALIST", areas=("KTNN",))
        out_of_scope = user(3, "SPECIALIST", areas=("KTTC",))
        self.assertTrue(can_assign_to(deputy, in_scope))
        self.assertFalse(can_assign_to(deputy, out_of_scope))

    def test_only_direct_manager_can_review(self):
        """Bảo đảm chỉ quản lý trực tiếp được duyệt điểm tiêu chí chung."""
        head = user(1, "UNIT_HEAD")
        specialist = user(2, "SPECIALIST", manager_id=1)
        unrelated_head = user(3, "UNIT_HEAD")
        self.assertTrue(can_score(head, specialist))
        self.assertFalse(can_score(unrelated_head, specialist))

    def test_invalid_manager_role_cannot_review(self):
        """Bảo đảm chuyên viên không thể đóng vai quản lý để duyệt điểm."""

        specialist_manager = user(1, "SPECIALIST")
        specialist = user(2, "SPECIALIST", manager_id=1)
        self.assertFalse(can_score(specialist_manager, specialist))

    def test_inactive_manager_cannot_review(self):
        """Bảo đảm quản lý đã vô hiệu hóa không được duyệt điểm."""

        inactive_head = user(1, "UNIT_HEAD", active=False)
        specialist = user(2, "SPECIALIST", manager_id=1)
        self.assertFalse(can_score(inactive_head, specialist))

    def test_scoped_deputy_can_verify_but_cannot_confirm_kpi(self):
        """Phân biệt quyền xác minh minh chứng và quyền xác nhận KPI của cấp phó."""
        deputy = user(
            1,
            "UNIT_DEPUTY",
            scope={"all_department": False, "work_area_codes": ["KTNN"]},
        )
        specialist = user(2, "SPECIALIST", manager_id=3, areas=("KTNN",))
        self.assertTrue(can_verify_task_result(deputy, specialist))
        self.assertFalse(can_confirm_kpi(deputy, specialist))

    def test_specialist_can_only_self_assess_own_eligible_profile(self):
        """Bảo đảm chuyên viên chỉ tự chấm hồ sơ KPI hợp lệ của chính mình."""
        specialist = user(1, "SPECIALIST")
        colleague = user(2, "SPECIALIST")
        self.assertTrue(can_self_assess(specialist, specialist))
        self.assertFalse(can_self_assess(specialist, colleague))


if __name__ == "__main__":
    unittest.main()
