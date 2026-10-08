from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest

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
        assignments=[assignee],
        evidences=[SimpleNamespace(id=index) for index in range(evidence_count)],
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
