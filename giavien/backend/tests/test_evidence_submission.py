from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from db.models.tasks import TaskAssignment
from db.models.evidences import TaskEvidence
from api.routes import evidences
from fastapi import HTTPException
from schemas.evidences import EvidenceReferenceCreate, EvidenceVerificationUpdate
from services import evidence_service
from services.evidence_service import EvidenceService
from tests.test_task_workflow import workflow_task


class EvidenceSubmissionTest(unittest.TestCase):
    def service(self):
        task = workflow_task("IN_PROGRESS", "VERIFIED")
        database = MagicMock()
        database.get.side_effect = lambda model, identifier: task.assignments[0] if model is TaskAssignment else task
        service = object.__new__(EvidenceService)
        service.db = database
        service.storage = MagicMock()
        service.storage.save_upload.return_value = ("result.docx", "unused-test-file")
        return service, task, database

    def test_link_submission_and_status_are_committed_together(self):
        service, task, database = self.service()
        payload = EvidenceReferenceCreate(task_id=1, assignment_id=101, url="https://example.test/result", title="Sản phẩm")
        database.commit.side_effect = lambda: self.assertEqual(task.status, "SUBMITTED")
        with patch.object(evidence_service, "record_audit_event"):
            evidence = service.create_reference(task_id=1, assignment_id=101, uploaded_by=53, payload=payload)
        self.assertEqual(evidence.verification_status, "PENDING_REVIEW")
        self.assertEqual(task.assignments[0].progress_percent, 100)
        database.commit.assert_called_once()

    def test_supporting_document_does_not_claim_the_assignment_is_complete(self):
        service, task, _ = self.service()
        payload = EvidenceReferenceCreate(task_id=1, assignment_id=101, url="https://example.test/support", title="Hồ sơ chuẩn bị", result_type="SUPPORTING_DOCUMENT")
        with patch.object(evidence_service, "record_audit_event"):
            service.create_reference(task_id=1, assignment_id=101, uploaded_by=53, payload=payload)
        self.assertEqual(task.assignments[0].status, "IN_PROGRESS")
        self.assertEqual(task.assignments[0].progress_percent, 30)

    def test_uploaded_output_submits_even_if_analysis_fails(self):
        for analysis_failure in (False, True):
            with self.subTest(analysis_failure=analysis_failure):
                service, task, database = self.service()
                task.title = "Nhiệm vụ"
                task.description = "Mô tả"
                task.full_name = "Người thực hiện"
                task.department = None
                with patch.object(evidence_service, "Path") as path, \
                     patch.object(evidence_service, "GraphRAGService") as rag, \
                     patch.object(evidence_service, "EvidenceAnalyzer") as analyzer, \
                     patch.object(evidence_service, "record_audit_event"), \
                     patch.object(evidence_service.logger, "exception"):
                    path.return_value.read_bytes.return_value = b"output"
                    rag.return_value.index_evidence.return_value = {"text": "Sản phẩm"}
                    if analysis_failure:
                        analyzer.return_value.analyze.side_effect = RuntimeError("Fixture: analysis unavailable")
                    else:
                        analyzer.return_value.analyze.return_value = {"relevance_score": 0.9}
                    evidence = service.upload_and_process(1, 101, 53, SimpleNamespace(content_type="application/test"))
                self.assertEqual(task.status, "SUBMITTED")
                self.assertEqual(task.assignments[0].status, "SUBMITTED")
                self.assertEqual(task.assignments[0].progress_percent, 100)
                self.assertEqual(evidence.status, "AI_CHECK_FAILED" if analysis_failure else "ANALYZED")
                database.commit.assert_called_once()

    def test_verified_assignment_cannot_accept_additional_outputs(self):
        service, task, database = self.service()
        task.assignments[0].status = "VERIFIED"
        with self.assertRaises(ValueError):
            service._submit_output(SimpleNamespace(result_type="PRIMARY_OUTPUT", assignment_id=101))
        database.commit.assert_not_called()

    def verify_evidence(self, task, item, status):
        database = MagicMock()
        assignment = task.assignments[0]
        database.get.side_effect = lambda model, identifier: item if model is TaskEvidence else assignment if model is TaskAssignment else SimpleNamespace(id=53)
        with patch.object(evidences, "can_verify_task_result", return_value=True), patch.object(evidences, "record_audit_event"):
            return evidences.verify_evidence(item.id, EvidenceVerificationUpdate(verification_status=status), db=database,
                                             current_user=SimpleNamespace(id=7))

    def test_rejecting_last_output_returns_work_to_in_progress_without_inventing_progress(self):
        task = workflow_task("SUBMITTED", "VERIFIED")
        item = TaskEvidence(id=1, assignment_id=101, task_id=1, result_type="PRIMARY_OUTPUT",
                            verification_status="PENDING_REVIEW", file_name="result", file_path="unused")
        task.evidences = [item]
        self.verify_evidence(task, item, "REJECTED")
        self.assertEqual(task.assignments[0].status, "IN_PROGRESS")
        self.assertIsNone(task.assignments[0].submitted_at)
        self.assertEqual(task.assignments[0].progress_percent, 100)
        self.assertEqual(task.status, "IN_PROGRESS")

    def test_rejecting_one_of_multiple_outputs_keeps_other_output_pending(self):
        task = workflow_task("SUBMITTED")
        item = TaskEvidence(id=1, assignment_id=101, task_id=1, result_type="PRIMARY_OUTPUT",
                            verification_status="PENDING_REVIEW", file_name="result", file_path="unused")
        other = SimpleNamespace(assignment_id=101, result_type="PRIMARY_OUTPUT", verification_status="VERIFIED")
        task.evidences = [item, other]
        self.verify_evidence(task, item, "REJECTED")
        self.assertEqual(task.assignments[0].status, "SUBMITTED")

    def test_evidence_cannot_invalidate_a_result_already_verified(self):
        task = workflow_task("VERIFIED")
        item = TaskEvidence(id=1, assignment_id=101, task_id=1, result_type="PRIMARY_OUTPUT", verification_status="VERIFIED")
        with self.assertRaises(HTTPException) as failure:
            self.verify_evidence(task, item, "REJECTED")
        self.assertEqual(failure.exception.status_code, 409)
        self.assertEqual(item.verification_status, "VERIFIED")
