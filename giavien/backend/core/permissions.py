"""Tập trung quyền truy cập và quy tắc giao việc của phường."""

from db.models.users import User

from core.organization import (
    ADMIN_ROLE,
    SPECIALIST_ROLE,
    UBND_AUTHORITY_ROLE,
    UNIT_DEPUTY_ROLE,
    UNIT_HEAD_ROLE,
)


def is_admin(user: User) -> bool:
    """Kiểm tra người dùng có vai trò quản trị hệ thống hay không."""

    return user.role.lower() == ADMIN_ROLE


def get_user_level(user: User) -> int:
    """Trả về cấp quyền, trong đó quản trị viên luôn ở cấp không."""

    return 0 if is_admin(user) else user.permission_level


def can_view_user(viewer: User, target: User) -> bool:
    """Kiểm tra người xem có quyền truy cập hồ sơ cán bộ mục tiêu hay không."""

    if is_admin(viewer) or viewer.id == target.id:
        return True
    if viewer.organization_role == UBND_AUTHORITY_ROLE:
        return True
    if viewer.organization_role == UNIT_HEAD_ROLE:
        return viewer.department_id == target.department_id
    if viewer.organization_role == UNIT_DEPUTY_ROLE:
        return can_assign_to(viewer, target)
    return False


def can_assign_to(
    assigner: User,
    target: User,
    *,
    require_active_target: bool = True,
    allow_whole_unit_code: bool = False,
) -> bool:
    """Kiểm tra tuyến quản lý và lĩnh vực trước khi cho phép giao việc."""

    if assigner.id == target.id:
        return False
    if (
        is_admin(assigner)
        or not assigner.is_active
        or assigner.organization_domain != "UBND"
    ):
        return False
    if (
        target.organization_domain != "UBND"
        or not target.is_kpi_eligible
        or (require_active_target and not target.is_active)
    ):
        return False
    if assigner.organization_role == UBND_AUTHORITY_ROLE:
        return target.manager_id == assigner.id
    if assigner.department_id is None or assigner.department_id != target.department_id:
        return False
    if assigner.organization_role == UNIT_HEAD_ROLE:
        return (
            target.manager_id == assigner.id
            and target.organization_role in {UNIT_DEPUTY_ROLE, SPECIALIST_ROLE}
        )
    if assigner.organization_role == UNIT_DEPUTY_ROLE:
        scope = assigner.management_scope_json or {}
        if (
            not scope.get("all_department")
            and not (
                allow_whole_unit_code
                and "TOAN_DON_VI" in scope.get("work_area_codes", [])
            )
        ):
            allowed_areas = set(scope.get("work_area_codes", []))
            target_areas = {area.area_code for area in target.work_areas}
            if not allowed_areas or not allowed_areas.intersection(target_areas):
                return False
        return target.organization_role == SPECIALIST_ROLE
    return False


def can_score(scorer: User, target: User) -> bool:
    """Kiểm tra người chấm có quyền duyệt tiêu chí chung của cán bộ hay không."""

    return can_review_common_criteria(scorer, target)


def can_assign_task(assigner: User, target: User) -> bool:
    """Kiểm tra người giao có quyền tạo nhiệm vụ cho cán bộ mục tiêu hay không."""

    return can_assign_to(assigner, target, allow_whole_unit_code=True)


def can_review_task_result(reviewer: User, target: User) -> bool:
    """Kiểm tra quyền đánh giá kết quả nhiệm vụ của cán bộ mục tiêu."""

    return can_assign_to(
        reviewer, target,
        require_active_target=False,
        allow_whole_unit_code=True,
    )


def can_verify_task_result(reviewer: User, target: User) -> bool:
    """Kiểm tra quyền xác minh sản phẩm nhiệm vụ của cán bộ mục tiêu."""

    return can_review_task_result(reviewer, target)


def can_self_assess(actor: User, target: User) -> bool:
    """Kiểm tra người dùng có thể tự đánh giá hồ sơ KPI của chính mình."""

    return (
        not is_admin(actor)
        and actor.id == target.id
        and actor.is_active
        and target.organization_domain == "UBND"
        and target.is_kpi_eligible
    )


def can_review_common_criteria(reviewer: User, target: User) -> bool:
    """Chỉ cho quản lý trực tiếp duyệt điểm tiêu chí chung của cán bộ."""

    return target.manager_id == reviewer.id and can_assign_to(reviewer, target)


def can_confirm_kpi(reviewer: User, target: User) -> bool:
    """Kiểm tra quản lý trực tiếp có quyền xác nhận điểm KPI cuối cùng."""

    return can_review_common_criteria(reviewer, target)


def get_assignable_users(assigner: User, all_users: list[User]) -> list[User]:
    """Lọc tài khoản đang hoạt động trong tuyến giao việc được phép."""

    return [user for user in all_users if user.is_active and can_assign_task(assigner, user)]


def get_visible_users(viewer: User, all_users: list[User]) -> list[User]:
    """Lọc danh sách cán bộ nằm trong phạm vi xem của người dùng."""

    return [user for user in all_users if can_view_user(viewer, user)]


def can_manage_task(user: User, task_creator_id: int | None) -> bool:
    """Chỉ cho người tạo không phải quản trị viên sửa hoặc xóa nhiệm vụ."""

    return not is_admin(user) and user.id == task_creator_id
