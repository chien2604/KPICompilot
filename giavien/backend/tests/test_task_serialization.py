from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from api.routes import kpi, tasks
from services.task_service import task_to_dict


def make_task(*, evidence_count: int = 1, status: str = "VERIFIED"):
    """Tạo nhiệm vụ tối giản để kiểm tra dữ liệu dùng chung giữa các API."""

    assignee = SimpleNamespace(
        id=101,
        user_id=53,
        user=SimpleNamespace(full_name="Bùi Thị Thúy Hà"),
        progress_percent=100,
        status="VERIFIED",
        submitted_at=datetime(2026, 10, 3),
        self_score=100,
        leader_score=100,
        final_score=100,
        quality_status="PASS",
        major_error_count=0,
        late_count=0,
        result_verified_at=datetime(2026, 10, 4),
        result_verification_note="Đã kiểm tra sản phẩm",
    )
    return SimpleNamespace(
        id=1,
        title="Tham mưu chính sách người có công, bảo trợ xã hội",
        description="Rà soát và trình hồ sơ.",
        creator_id=7,
        department_id=3,
        work_catalog_item_id=11,
        catalog_code_snapshot="ASXH.01",
        deadline=datetime(2026, 10, 3),
        catalog_name_snapshot="Tham mưu chính sách",
        expected_output_snapshot="Hồ sơ trình",
        complexity_group_snapshot="B",
        catalog_score_snapshot=15,
        conversion_factor_snapshot=15,
        assignment_authority="UNIT_HEAD",
        position_scope="VHXH",
        status=status,
        priority="MEDIUM",
        created_at=datetime(2026, 10, 1),
        updated_at=datetime(2026, 10, 3),
        completed_at=datetime(2026, 10, 4) if status == "VERIFIED" else None,
        assignments=[assignee],
        evidences=[SimpleNamespace(id=index, assignment_id=101, verification_status="VERIFIED", result_type="PRIMARY_OUTPUT")
                   for index in range(evidence_count)],
    )


class TaskSerializationTest(unittest.TestCase):
    def test_returns_real_evidence_count_and_assignee_details(self):
        payload = task_to_dict(make_task(evidence_count=2))

        self.assertEqual(payload["evidence_count"], 2)
        self.assertEqual(payload["work_catalog_code"], "ASXH.01")
        self.assertEqual(payload["status"], "VERIFIED")
        self.assertEqual(
            payload["assignees"],
            [
                {
                    "assignment_id": 101,
                    "user_id": 53,
                    "full_name": "Bùi Thị Thúy Hà",
                    "progress_percent": 100,
                    "status": "VERIFIED",
                    "submitted_at": datetime(2026, 10, 3),
                    "result_verified_at": datetime(2026, 10, 4),
                    "result_verification_note": "Đã kiểm tra sản phẩm",
                    "evidence_count": 2,
                    "submitted_output_count": 2,
                    "verified_output_count": 2,
                    "self_score": 100,
                    "leader_score": 100,
                    "final_score": 100,
                    "quality_status": "PASS",
                    "major_error_count": 0,
                    "late_count": 0,
                }
            ],
        )

    def test_uses_effective_overdue_status(self):
        task = make_task(evidence_count=0, status="NOT_STARTED")
        task.deadline = datetime.utcnow() - timedelta(days=1)

        payload = task_to_dict(task)

        self.assertEqual(payload["status"], "OVERDUE")
        self.assertEqual(payload["evidence_count"], 0)

    def test_profile_and_task_routes_share_the_same_serializer(self):
        self.assertIs(kpi.task_to_dict, task_to_dict)
        self.assertIs(tasks.task_to_dict, task_to_dict)

    def test_profile_returns_all_assigned_tasks_and_avatar(self):
        user = kpi.User(id=53, full_name="Bùi Thị Thúy Hà", role="user",
                        avatar_url="/uploads/avatar.png")
        assigned_tasks = [make_task(status="VERIFIED") for _ in range(25)]
        assigned_tasks.append(make_task(status="SUBMITTED"))
        for identifier, task in enumerate(assigned_tasks, start=1):
            task.id = identifier

        score_query = MagicMock()
        score_query.filter.return_value = score_query
        score_query.order_by.return_value = score_query
        score_query.first.return_value = None
        task_query = MagicMock()
        task_query.join.return_value = task_query
        task_query.filter.return_value = task_query
        task_query.order_by.return_value = task_query
        task_query.all.return_value = assigned_tasks
        database = MagicMock()
        database.get.return_value = user
        database.query.side_effect = [score_query, task_query]

        payload = kpi.user_profile(53, month="2026-10", database_session=database,
                                   current_user=user)

        self.assertEqual(len(payload["tasks"]), 26)
        self.assertEqual(payload["tasks"][-1]["status"], "SUBMITTED")
        self.assertEqual(payload["user"]["avatar_url"], "/uploads/avatar.png")
