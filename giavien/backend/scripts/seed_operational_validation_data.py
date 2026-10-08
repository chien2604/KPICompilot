"""Tạo dữ liệu vận hành có kiểm soát từ danh mục và nhân sự thật của Gia Viên.

Đợt dữ liệu này dùng 25 chuyên viên thuộc các phòng có tuyến quản lý đầy đủ,
50 mã công việc thật trong Quyết định 283, kết quả/minh chứng và điểm KPI do
KPIEngine tính cho tháng 09 và 10/2026. Script có chốt idempotent để không tạo
trùng khi chạy lại.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta

from db.database import SessionLocal
from db.models.evidences import TaskEvidence
from db.models.kpi import (
    KPIAssessmentInput,
    KPICriterion,
    KPIScore,
    KPITemplate,
    WorkCatalogItem,
)
from db.models.tasks import Task, TaskAssignment
from db.models.users import User
from services.audit_service import record_audit_event
from services.chatbot_knowledge_service import ChatbotKnowledgeService
from services.kpi_engine import KPIEngine
from services.work_catalog_service import is_catalog_item_assignable

BATCH_KEY = "GIA_VIEN_VALIDATION_2026_08_09_V1"
PERIODS = ("2026-09", "2026-10")
TARGETS_PER_DEPARTMENT = {
    "PHONG_VAN_HOA_XA_HOI": 9,
    "PHONG_XAY_DUNG_MOI_TRUONG": 9,
    "PHONG_KINH_TE": 7,
}


def _month_dates(period: str, target_index: int) -> tuple[datetime, datetime]:
    year, month = map(int, period.split("-"))
    if period == "2026-10":
        # Dữ liệu kỳ hiện tại không mang thời điểm tương lai so với ngày chạy 07/10.
        return (
            datetime(year, month, 1 + target_index % 2, 8, 0),
            datetime(year, month, 3 + target_index % 3, 17, 0),
        )
    created_at = datetime(year, month, 2 + target_index % 5, 8, 0)
    deadline = datetime(year, month, 12 + target_index % 15, 17, 0)
    return created_at, deadline


def _assessment_time(period: str) -> datetime:
    if period == "2026-10":
        return datetime(2026, 10, 7, 9, 0)
    return datetime.strptime(period + "-28", "%Y-%m-%d").replace(hour=16)


def _select_targets(db) -> list[User]:
    targets: list[User] = []
    for department_code, expected_count in TARGETS_PER_DEPARTMENT.items():
        rows = (
            db.query(User)
            .join(User.department)
            .filter(
                User.organization_role == "SPECIALIST",
                User.is_kpi_eligible.is_(True),
                User.manager_id.is_not(None),
                User.department.has(code=department_code),
            )
            .order_by(User.id)
            .limit(expected_count)
            .all()
        )
        if len(rows) != expected_count:
            raise RuntimeError(
                f"{department_code} chỉ có {len(rows)}/{expected_count} chuyên viên hợp lệ."
            )
        targets.extend(rows)
    if len(targets) != 25:
        raise RuntimeError(f"Cần đúng 25 chuyên viên, hiện có {len(targets)}.")
    return targets


def _catalog_by_department(db) -> dict[str, list[WorkCatalogItem]]:
    result: dict[str, list[WorkCatalogItem]] = {}
    for department_code in TARGETS_PER_DEPARTMENT:
        rows = (
            db.query(WorkCatalogItem)
            .filter(
                WorkCatalogItem.is_active.is_(True),
                WorkCatalogItem.catalog_scope == "DEPARTMENT",
                WorkCatalogItem.department_code == department_code,
            )
            .order_by(WorkCatalogItem.code)
            .all()
        )
        if not rows:
            raise RuntimeError(f"Không có mã công việc cho {department_code}.")
        result[department_code] = rows
    return result


def _upsert_assessment(
    db,
    target: User,
    manager: User,
    period: str,
    target_index: int,
) -> KPIAssessmentInput:
    template = (
        db.query(KPITemplate)
        .filter(KPITemplate.code == target.kpi_role_template)
        .one()
    )
    criteria = (
        db.query(KPICriterion)
        .filter(KPICriterion.template_id == template.id)
        .order_by(KPICriterion.sort_order)
        .all()
    )
    if not criteria:
        raise RuntimeError(f"Mẫu {template.code} chưa có tiêu chí.")
    factor = (0.95, 0.925, 0.90)[target_index % 3]
    reviewed_scores = {
        item.criterion_code: round(float(item.max_score) * factor, 2)
        for item in criteria
    }
    self_scores = {
        item.criterion_code: min(
            float(item.max_score), round(score + float(item.max_score) * 0.025, 2)
        )
        for item, score in zip(criteria, reviewed_scores.values(), strict=True)
    }
    assessed_at = _assessment_time(period)
    row = KPIAssessmentInput(
        user_id=target.id,
        period_month=period,
        common_scores_json=reviewed_scores,
        management_metrics_json={},
        self_scores_json=self_scores,
        reviewed_scores_json=reviewed_scores,
        management_review_json={},
        self_assessed_at=assessed_at - timedelta(days=2),
        reviewed_by=manager.id,
        reviewed_at=assessed_at,
        review_note=(
            "Đánh giá theo kết quả nhiệm vụ, sản phẩm đã xác minh và tiêu chí KPI hiện hành."
        ),
    )
    db.add(row)
    return row


def _save_kpi_score(db, target: User, manager: User, period: str) -> KPIScore:
    result = KPIEngine(db).compute_user_score(target.id, period)
    confirmed_at = _assessment_time(period) + timedelta(hours=1)
    explanation = " ".join(result["raw_reasons"])
    row = KPIScore(
        user_id=target.id,
        period_month=period,
        template_id=result["template_id"],
        total_score=result["total_score"],
        classification=result["classification"],
        score_status="CONFIRMED",
        confirmed_by=manager.id,
        confirmed_at=confirmed_at,
        breakdown_json={
            "breakdown": result["breakdown"],
            "raw_reasons": result["raw_reasons"],
            "formula": result["formula"],
            "missing_inputs": result["missing_inputs"],
            "is_complete": result["is_complete"],
            "legal_basis": result["legal_basis"],
            "validation_batch": BATCH_KEY,
        },
        ai_explanation=explanation,
        risk_level=result["risk_level"],
        created_at=confirmed_at,
    )
    db.add(row)
    return row


def seed() -> dict:
    db = SessionLocal()
    created_tasks: list[Task] = []
    created_evidences: list[TaskEvidence] = []
    try:
        existing = (
            db.query(Task.id)
            .filter(Task.description.contains(BATCH_KEY))
            .first()
        )
        if existing:
            raise RuntimeError(
                f"Đợt {BATCH_KEY} đã tồn tại; dừng để không tạo dữ liệu trùng."
            )

        admin = db.query(User).filter(User.role.ilike("admin")).order_by(User.id).first()
        inactive_count = db.query(User).filter(User.is_active.is_(False)).count()
        db.query(User).filter(User.is_active.is_(False)).update(
            {User.is_active: True}, synchronize_session=False
        )
        record_audit_event(
            db,
            actor_id=admin.id if admin else None,
            action="USERS_BULK_ACTIVATED",
            entity_type="USER",
            entity_id=None,
            after={"activated_count": inactive_count, "batch": BATCH_KEY},
            reason="Kích hoạt tài khoản để kiểm tra vận hành theo yêu cầu.",
        )
        db.flush()

        targets = _select_targets(db)
        catalogs = _catalog_by_department(db)

        for period_index, period in enumerate(PERIODS):
            department_offsets: Counter[str] = Counter()
            for target_index, target in enumerate(targets):
                manager = db.get(User, target.manager_id)
                if manager is None:
                    raise RuntimeError(f"{target.full_name} chưa có quản lý trực tiếp.")
                department_code = target.department.code
                candidates = catalogs[department_code]
                catalog_index = department_offsets[department_code] + period_index * 17
                catalog_item = candidates[catalog_index % len(candidates)]
                department_offsets[department_code] += 1
                if not is_catalog_item_assignable(catalog_item, target):
                    raise RuntimeError(
                        f"Mã {catalog_item.code} không phù hợp {target.full_name}."
                    )

                created_at, deadline = _month_dates(period, target_index)
                outcome_slot = (target_index + period_index * 5) % 25
                is_incomplete = outcome_slot >= 23
                has_quality_or_delay_issue = 19 <= outcome_slot < 23
                priority = ("MEDIUM", "HIGH", "LOW")[target_index % 3]
                title = f"{catalog_item.name} - kỳ {period[5:7]}/{period[:4]}"
                description = (
                    f"{catalog_item.details}\n"
                    f"Sản phẩm phải bàn giao: {catalog_item.output}.\n"
                    f"Mã đợt kiểm tra: {BATCH_KEY}."
                )
                task = Task(
                    title=title[:500],
                    description=description,
                    creator_id=manager.id,
                    department_id=target.department_id,
                    work_catalog_item_id=catalog_item.id,
                    catalog_code_snapshot=catalog_item.code,
                    catalog_name_snapshot=catalog_item.name,
                    expected_output_snapshot=catalog_item.output,
                    complexity_group_snapshot=catalog_item.complexity_group,
                    catalog_score_snapshot=catalog_item.conversion_score,
                    conversion_factor_snapshot=catalog_item.conversion_factor,
                    assignment_authority=manager.organization_role,
                    position_scope=target.primary_position_code,
                    deadline=deadline,
                    weight=catalog_item.conversion_factor,
                    status="IN_PROGRESS" if is_incomplete else "VERIFIED",
                    priority=priority,
                    created_at=created_at,
                    updated_at=deadline,
                )
                db.add(task)
                db.flush()

                if is_incomplete:
                    assignment = TaskAssignment(
                        task_id=task.id,
                        user_id=target.id,
                        progress_percent=60,
                        status="IN_PROGRESS",
                        quality_status="PENDING",
                    )
                else:
                    late_count = 1 if has_quality_or_delay_issue else 0
                    major_error_count = (
                        1 + outcome_slot % 2 if has_quality_or_delay_issue else 0
                    )
                    submitted_at = deadline + timedelta(days=late_count or -1)
                    task.completed_at = submitted_at
                    assignment = TaskAssignment(
                        task_id=task.id,
                        user_id=target.id,
                        progress_percent=100,
                        self_score=100 - major_error_count * 10,
                        leader_score=100 - major_error_count * 15,
                        final_score=100 - major_error_count * 15,
                        quality_percent=100 - major_error_count * 25,
                        major_error_count=major_error_count,
                        late_count=late_count,
                        status="VERIFIED",
                        submitted_at=submitted_at,
                        quality_status="PASS",
                        result_verified_by=manager.id,
                        result_verified_at=submitted_at + timedelta(hours=4),
                        result_verification_note=(
                            "Sản phẩm phù hợp mã công việc và đã được quản lý trực tiếp xác nhận."
                        ),
                    )
                db.add(assignment)
                db.flush()

                if not is_incomplete:
                    evidence_text = (
                        f"Kết quả thực hiện mã {catalog_item.code}: {catalog_item.name}. "
                        f"Sản phẩm bàn giao: {catalog_item.output}. "
                        f"Người thực hiện: {target.full_name}. Kỳ: {period}. "
                        "Quản lý trực tiếp đã đối chiếu danh mục và xác nhận kết quả."
                    )
                    document_number = f"GV-{period.replace('-', '')}-{target_index + 1:03d}"
                    evidence = TaskEvidence(
                        task_id=task.id,
                        assignment_id=assignment.id,
                        uploaded_by=target.id,
                        result_type="PRIMARY_OUTPUT",
                        source_type="INTERNAL_SYSTEM",
                        source_system="AI KPI Copilot Gia Viên",
                        source_record_id=f"{BATCH_KEY}:{period}:{target.id}",
                        document_number=document_number,
                        issued_date=assignment.submitted_at,
                        metadata_json={
                            "validation_batch": BATCH_KEY,
                            "catalog_code": catalog_item.code,
                            "expected_output": catalog_item.output,
                        },
                        ai_analysis_json={
                            "catalog_match": True,
                            "content_verified": True,
                        },
                        file_hash_sha256=hashlib.sha256(
                            evidence_text.encode("utf-8")
                        ).hexdigest(),
                        file_name=f"{document_number}-xac-nhan-ket-qua.txt",
                        file_type="text/plain",
                        file_path=f"internal://evidence/{document_number}",
                        extracted_text=evidence_text,
                        ai_relevance_score=1.0,
                        ai_summary=(
                            f"Sản phẩm {catalog_item.output} khớp mã {catalog_item.code}."
                        ),
                        ai_missing_points="",
                        status="VERIFIED",
                        verification_status="VERIFIED",
                        verified_by=manager.id,
                        verified_at=assignment.result_verified_at,
                        verification_note="Đã đối chiếu sản phẩm và xác nhận hoàn thành.",
                        created_at=assignment.submitted_at,
                    )
                    db.add(evidence)
                    created_evidences.append(evidence)

                record_audit_event(
                    db,
                    actor_id=manager.id,
                    action="TASK_ASSIGNED",
                    entity_type="TASK",
                    entity_id=task.id,
                    after={
                        "assignee_ids": [target.id],
                        "catalog_code": catalog_item.code,
                        "period": period,
                        "batch": BATCH_KEY,
                    },
                    reason="Dữ liệu kiểm tra vận hành dựa trên danh mục chính thức.",
                )
                created_tasks.append(task)

        for period in PERIODS:
            for target_index, target in enumerate(targets):
                manager = db.get(User, target.manager_id)
                _upsert_assessment(db, target, manager, period, target_index)
        db.flush()
        scores = []
        for period in PERIODS:
            for target in targets:
                manager = db.get(User, target.manager_id)
                scores.append(_save_kpi_score(db, target, manager, period))
        db.commit()

        knowledge_updated = 0
        graph_updated = 0
        try:
            knowledge = ChatbotKnowledgeService(db)
            entries = [knowledge.task_entry(task) for task in created_tasks]
            for evidence in created_evidences:
                entries.extend(knowledge.evidence_entries(evidence))
            knowledge_updated = knowledge.upsert_entries(entries)
            for task in created_tasks:
                knowledge.sync_task_graph(task)
                graph_updated += 1
        except Exception as error:
            db.rollback()
            print(
                json.dumps(
                    {"knowledge_sync_warning": f"{type(error).__name__}: {error}"},
                    ensure_ascii=False,
                )
            )

        return {
            "batch": BATCH_KEY,
            "activated_accounts": inactive_count,
            "active_accounts_total": db.query(User).filter(User.is_active.is_(True)).count(),
            "selected_users": len(targets),
            "tasks_created": len(created_tasks),
            "evidences_created": len(created_evidences),
            "kpi_scores_created": len(scores),
            "periods": list(PERIODS),
            "task_statuses": dict(Counter(task.status for task in created_tasks)),
            "score_risks": dict(Counter(score.risk_level for score in scores)),
            "score_min": min(float(score.total_score) for score in scores),
            "score_max": max(float(score.total_score) for score in scores),
            "knowledge_chunks_updated": knowledge_updated,
            "graph_tasks_updated": graph_updated,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(seed(), ensure_ascii=False, indent=2))
