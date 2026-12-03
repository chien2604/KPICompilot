from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException
from api.routes import kpi
from db.models.kpi import KPICriterion, KPIAssessmentInput, KPIScore
from tests.test_permissions import user


class EvaluationDataTest(unittest.TestCase):
    def setUp(self):
        self.viewer = user(7, "UNIT_HEAD")
        self.target = user(2, "SPECIALIST", manager_id=7)
        self.target.full_name = "Nguyễn Minh Anh"
        self.target.avatar_url = None
        self.target.position_title = "Chuyên viên"
        self.target.department = SimpleNamespace(name="Văn phòng")
        self.target.kpi_role_template = "CHUYEN_MON_NGHIEP_VU"
        self.db = MagicMock()
        self.db.get.return_value = self.target
        self.queries = {model: MagicMock() for model in (KPICriterion, KPIAssessmentInput, KPIScore)}
        self.db.query.side_effect = lambda model: self.queries[model]  # Task queries fail this test.
        self.queries[KPICriterion].join.return_value.filter.return_value.order_by.return_value.all.return_value = []
        self.queries[KPIAssessmentInput].filter.return_value.first.return_value = None
        self.queries[KPIScore].filter.return_value.order_by.return_value.first.return_value = None

    def test_bundle_matches_existing_inputs_and_criteria_without_task_history(self):
        bundle = kpi.evaluation_data(2, "2026-10", self.db, self.viewer)
        self.assertEqual(bundle["user"]["id"], 2)
        self.assertEqual(bundle["inputs"], kpi.get_assessment_inputs(2, "2026-10", self.db, self.viewer))
        self.assertEqual(bundle["criteria"], kpi.criteria(self.target.kpi_role_template, self.db, self.viewer))
        self.assertIsNone(bundle["score"])
        self.assertNotIn("tasks", bundle)
        for query in (self.queries[KPIAssessmentInput], self.queries[KPIScore]):
            filters = query.filter.call_args.args
            self.assertEqual([predicate.right.value for predicate in filters], [2, "2026-10"])

    def test_zero_and_confirmed_scores_keep_the_existing_serialization(self):
        for value in (0, 92):
            score = SimpleNamespace(id=1, user_id=2, period_month="2026-10", template_id=1, total_score=value,
                classification="Đạt", score_status="CONFIRMED", confirmed_by=7, confirmed_at=datetime(2026, 10, 26),
                breakdown_json={"is_complete": True}, ai_explanation=None, risk_level="LOW", created_at=datetime(2026, 10, 25))
            self.queries[KPIScore].filter.return_value.order_by.return_value.first.return_value = score
            self.assertEqual(kpi.evaluation_data(2, "2026-10", self.db, self.viewer)["score"], kpi._score_dict(score))

    def test_permission_missing_user_and_invalid_period_are_not_cached_empty_results(self):
        self.viewer = user(20, "SPECIALIST", department_id=99)
        with self.assertRaises(HTTPException) as failure:
            kpi.evaluation_data(2, "2026-10", self.db, self.viewer)
        self.assertEqual(failure.exception.status_code, 403)
        self.db.query.assert_not_called()
        self.db.get.return_value = None
        with self.assertRaises(HTTPException) as failure:
            kpi.evaluation_data(2, "2026-10", self.db, self.viewer)
        self.assertEqual(failure.exception.status_code, 404)
        with self.assertRaises(HTTPException) as failure:
            kpi.evaluation_data(2, "bad-period", self.db, self.viewer)
        self.assertEqual(failure.exception.status_code, 400)

    def test_out_of_scope_person_has_no_scoring_queries(self):
        self.target.is_kpi_eligible = False
        result = kpi.evaluation_data(2, "2026-10", self.db, self.viewer)
        self.assertFalse(result["user"]["is_kpi_eligible"])
        self.db.query.assert_not_called()
