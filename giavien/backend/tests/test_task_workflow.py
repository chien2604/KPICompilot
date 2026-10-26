from copy import deepcopy
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from api.routes import tasks
from schemas.tasks import AssignmentVerification, TaskStatusUpdate, TaskCreate, TaskUpdate
from services.task_service import effective_task_status, mark_assignment_submitted, sync_task_status
from tests.test_task_serialization import make_task


def workflow_task(*statuses):
    task = make_task(status="IN_PROGRESS")
    prototype = task.assignments[0]
    task.assignments = [deepcopy(prototype) for _ in statuses]
    task.completed_at = None
    task.deadline = datetime.utcnow() + timedelta(days=1)
    for index, (assignment, status) in enumerate(zip(task.assignments, statuses)):
        assignment.id = 101 + index
        assignment.user_id = 53 + index
        assignment.status = status
        assignment.progress_percent = 100 if status in {"SUBMITTED", "VERIFIED"} else 30
        assignment.task = task
    return task


class TaskWorkflowTest(unittest.TestCase):
    def test_aggregate_status_for_partial_submission_and_verification(self):
        scenarios = [
            ((), "NOT_STARTED"),
            (("NOT_STARTED", "NOT_STARTED"), "NOT_STARTED"),
            (("SUBMITTED", "NOT_STARTED"), "IN_PROGRESS"),
            (("VERIFIED", "IN_PROGRESS"), "IN_PROGRESS"),
            (("SUBMITTED", "SUBMITTED"), "SUBMITTED"),
            (("VERIFIED", "SUBMITTED"), "SUBMITTED"),
            (("VERIFIED", "VERIFIED"), "VERIFIED"),
        ]
        for statuses, expected in scenarios:
            with self.subTest(statuses=statuses):
                task = workflow_task(*statuses)
                sync_task_status(task)
                self.assertEqual(task.status, expected)
                self.assertEqual(task.completed_at is not None, expected == "VERIFIED")

    def test_overdue_applies_only_to_open_work(self):
        for status in ("NOT_STARTED", "IN_PROGRESS", "SUBMITTED", "VERIFIED"):
            task = workflow_task(status)
            task.status = status
            task.deadline = datetime.utcnow() - timedelta(days=1)
            self.assertEqual(effective_task_status(task), "OVERDUE" if status in {"NOT_STARTED", "IN_PROGRESS"} else status)

    def test_progress_is_bounded_and_finite(self):
        for value in (-1, 101, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                TaskStatusUpdate(status="IN_PROGRESS", progress_percent=value)
        self.assertEqual(TaskStatusUpdate(status="IN_PROGRESS", progress_percent=0).progress_percent, 0)

    def test_deadline_offsets_normalize_to_utc_without_losing_end_of_day(self):
        expected = datetime(2026, 10, 26, 16, 59, 59)
        self.assertEqual(TaskCreate(title="Test", deadline="2026-10-26T23:59:59+07:00").deadline, expected)
        self.assertEqual(TaskUpdate(deadline="2026-10-26T16:59:59Z").deadline, expected)
        self.assertIsNone(TaskUpdate(deadline=None).deadline)

    def update(self, task, status, progress=None, actor_id=53):
        database = MagicMock()
        database.get.return_value = task
        with patch.object(tasks, "record_audit_event"):
            result = tasks.update_status(task.id, TaskStatusUpdate(status=status, progress_percent=progress),
                                         db=database, current_user=SimpleNamespace(id=actor_id))
        return result, database

    def test_participant_cannot_self_verify_or_manually_set_overdue(self):
        for status in ("VERIFIED", "OVERDUE", "COMPLETED"):
            with self.subTest(status=status), self.assertRaises(HTTPException) as failure:
                self.update(workflow_task("IN_PROGRESS"), status)
            self.assertEqual(failure.exception.status_code, 400)

    def test_non_participant_cannot_change_progress(self):
        with self.assertRaises(HTTPException) as failure:
            self.update(workflow_task("IN_PROGRESS"), "SUBMITTED", actor_id=7)
        self.assertEqual(failure.exception.status_code, 403)

    def test_submission_without_output_does_not_change_assignment(self):
        task = workflow_task("IN_PROGRESS")
        task.evidences = []
        with self.assertRaises(HTTPException) as failure:
            self.update(task, "SUBMITTED")
        self.assertEqual(failure.exception.status_code, 400)
        self.assertEqual(task.assignments[0].status, "IN_PROGRESS")
        self.assertEqual(task.assignments[0].progress_percent, 30)

    def test_supporting_draft_or_rejected_evidence_cannot_submit_the_result(self):
        for result_type, verification_status in (("SUPPORTING_DOCUMENT", "VERIFIED"),
                                                  ("PRIMARY_OUTPUT", "DRAFT"),
                                                  ("PRIMARY_OUTPUT", "REJECTED")):
            task = workflow_task("IN_PROGRESS")
            task.evidences[0].result_type = result_type
            task.evidences[0].verification_status = verification_status
            with self.subTest(kind=result_type, status=verification_status), self.assertRaises(HTTPException):
                self.update(task, "SUBMITTED")
            self.assertEqual(task.assignments[0].status, "IN_PROGRESS")

    def test_repeated_submission_keeps_mixed_verified_submitted_task_pending(self):
        task = workflow_task("SUBMITTED", "VERIFIED")
        payload, database = self.update(task, "SUBMITTED")
        self.assertEqual(payload["status"], "SUBMITTED")
        self.assertEqual(task.assignments[0].progress_percent, 100)
        database.commit.assert_called_once()

    def test_reset_not_started_clears_progress_and_submission_time(self):
        task = workflow_task("SUBMITTED")
        self.update(task, "NOT_STARTED", progress=80)
        self.assertEqual(task.assignments[0].progress_percent, 0)
        self.assertIsNone(task.assignments[0].submitted_at)

    def test_verified_assignment_is_locked_even_when_others_are_open(self):
        with self.assertRaises(HTTPException) as failure:
            self.update(workflow_task("VERIFIED", "IN_PROGRESS"), "IN_PROGRESS")
        self.assertEqual(failure.exception.status_code, 409)

    def verify(self, task, index, has_verified_output=True):
        assignment = task.assignments[index]
        database = MagicMock()
        database.get.return_value = SimpleNamespace(id=assignment.user_id)
        assignment_query, evidence_query = MagicMock(), MagicMock()
        assignment_query.filter.return_value.first.return_value = assignment
        evidence_query.filter.return_value.first.return_value = (1,) if has_verified_output else None
        database.query.side_effect = [assignment_query, evidence_query]
        with patch.object(tasks, "can_verify_task_result", return_value=True), patch.object(tasks, "record_audit_event"):
            return tasks.verify_assignment_result(task.id, assignment.user_id, AssignmentVerification(quality_status="PASS"),
                                                  db=database, current_user=SimpleNamespace(id=7))

    def test_all_results_must_be_verified_before_task_completes(self):
        task = workflow_task("SUBMITTED", "SUBMITTED")
        self.assertEqual(self.verify(task, 0)["status"], "SUBMITTED")
        self.assertIsNone(task.completed_at)
        self.assertEqual(self.verify(task, 1)["status"], "VERIFIED")
        self.assertIsNotNone(task.completed_at)

    def test_result_requires_a_verified_output(self):
        task = workflow_task("SUBMITTED")
        with self.assertRaises(HTTPException) as failure:
            self.verify(task, 0, has_verified_output=False)
        self.assertEqual(failure.exception.status_code, 409)
        self.assertEqual(task.assignments[0].status, "SUBMITTED")

    def test_submitting_output_updates_assignment_and_parent_together(self):
        task = workflow_task("IN_PROGRESS", "VERIFIED")
        mark_assignment_submitted(task.assignments[0])
        self.assertEqual(task.status, "SUBMITTED")
        self.assertEqual(task.assignments[0].progress_percent, 100)
        self.assertIsNotNone(task.assignments[0].submitted_at)
