"""Seed 100 labelled demo tasks with real DOCX evidence and computed monthly KPI.

Run from backend: python -m scripts.seed_mock_tasks [--apply]
Without --apply this only previews the plan. Existing business records are kept.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from sqlalchemy import text

from core.config import get_settings
from core.permissions import can_assign_task, can_confirm_kpi, can_verify_task_result
from db.database import SessionLocal, engine
from db.models import (
    Department, KPIAssessmentInput, KPIScore, KPITemplate, Task,
    TaskAssignment, TaskEvidence, User, WorkCatalogItem,
)
from services.audit_service import record_audit_event
from services.kpi_engine import KPIEngine
from services.task_service import effective_task_status
from services.work_catalog_service import is_catalog_item_assignable

MOCK_NOTE = "DỮ LIỆU GIẢ LẬP – CHỈ DÙNG KIỂM THỬ, KHÔNG PHẢI KẾT QUẢ THỰC TẾ."
TOTAL_TASKS = 100
ROLE_ORDER = {"SPECIALIST": 0, "UNIT_DEPUTY": 1, "UNIT_HEAD": 2}
STATUS_LABELS = {
    "VERIFIED": "Đã xác minh kết quả mẫu", "SUBMITTED": "Chờ xác minh",
    "IN_PROGRESS": "Đang thực hiện", "NOT_STARTED": "Chưa bắt đầu",
}


def complete_mock_management(db, users):
    """Fill missing links only; retain a reversible before/after audit trail."""
    authority = db.query(User).filter(
        User.organization_role == "UBND_AUTHORITY", User.is_active.is_(True)
    ).order_by(User.id).first()
    if authority is None:
        raise ValueError("Cần tài khoản lãnh đạo UBND đang hoạt động.")
    changes = []
    for user in users:
        if user.manager_id is not None:
            continue
        peers = [u for u in users if u.department_id == user.department_id and u.id != user.id]
        heads = sorted((u for u in peers if u.organization_role == "UNIT_HEAD"), key=lambda u: u.id)
        deputies = sorted((u for u in peers if u.organization_role == "UNIT_DEPUTY"), key=lambda u: u.id)
        if user.organization_role == "UNIT_HEAD":
            manager = authority
        elif user.organization_role == "UNIT_DEPUTY":
            manager = heads[0] if heads else authority
        else:
            managers = heads or deputies
            if not managers:
                raise ValueError(f"Không tìm được quản lý mẫu cho hồ sơ #{user.id}.")
            manager = managers[0]
        changes.append({"user_id": user.id, "full_name": user.full_name,
                        "before_manager_id": None, "after_manager_id": manager.id})
        user.manager_id = manager.id
    for user in users:
        manager = db.get(User, user.manager_id)
        if manager is None or not can_confirm_kpi(manager, user) or not can_assign_task(manager, user):
            raise ValueError(f"Tuyến quản lý của hồ sơ #{user.id} không đủ quyền giao việc/chấm KPI.")
    return changes


def ordered_users(db, users):
    """Score staff before every manager whose KPI depends on their results."""
    result, visiting, done = [], set(), set()
    eligible = {u.id: u for u in users}
    kpi = KPIEngine(db)

    def visit(user):
        if user.id in visiting:
            raise ValueError("Tuyến quản lý có vòng lặp; dừng tạo dữ liệu mẫu.")
        if user.id in done:
            return
        visiting.add(user.id)
        for child in kpi._managed_users(user):
            if child.id not in eligible:
                raise ValueError("Có nhân sự thuộc quyền chưa nằm trong kế hoạch tạo dữ liệu.")
            visit(child)
        visiting.remove(user.id)
        done.add(user.id)
        result.append(user)

    for user in sorted(users, key=lambda u: (ROLE_ORDER[u.organization_role], u.id)):
        visit(user)
    return result


def task_dates(now, sequence, status, late):
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    elapsed = now - start
    created = start + elapsed * 0.05
    anchor = start + elapsed * (0.35 + (sequence % 10) * 0.02)
    delta = min(timedelta(hours=12), elapsed * 0.04)
    submitted = None
    if status in {"VERIFIED", "SUBMITTED"}:
        deadline = anchor
        submitted = anchor + delta if late else anchor - delta
    elif status == "IN_PROGRESS" and sequence % 20 in {12, 13}:
        deadline = anchor
    else:
        deadline = now + (end - now) * 0.65
    return created, deadline, submitted, delta


def evidence_document(path, lines, metrics):
    document = Document()
    document.add_heading("Hồ sơ kết quả nhiệm vụ mẫu", 0)
    document.add_paragraph(MOCK_NOTE)
    for label, value in lines:
        document.add_paragraph(f"{label}: {value}")
    table = document.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for cell, label in zip(table.rows[0].cells, ("Tiêu chí nghiệm thu", "Mục tiêu", "Kết quả mẫu")):
        cell.text = label
    for metric in metrics:
        for cell, value in zip(table.add_row().cells, metric):
            cell.text = str(value)
    document.add_paragraph("Việc xác nhận trong hồ sơ này là mô phỏng, không phải ký duyệt thật.")
    document.save(path)
    return "\n".join([MOCK_NOTE, *(f"{label}: {value}" for label, value in lines),
                      *(f"{name}: mục tiêu {target}; kết quả {actual}" for name, target, actual in metrics)])


def create_task(db, *, user, catalog, number, slot, now, batch, folder, files):
    manager = db.get(User, user.manager_id)
    status = ("VERIFIED" if slot < 12 else "IN_PROGRESS" if slot < 16
              else "SUBMITTED" if slot < 18 else "NOT_STARTED")
    verified = status == "VERIFIED"
    late = int(verified and slot in {4, 9})
    errors = int(verified and slot in {3, 8})
    progress = 100 if status in {"VERIFIED", "SUBMITTED"} else 30 + slot if status == "IN_PROGRESS" else 0
    created, deadline, submitted, delta = task_dates(now, slot, status, late)
    verification_time = submitted + delta * 0.25 if verified else None
    metrics = [
        ("Sản phẩm theo danh mục", catalog.output, catalog.output if progress == 100 else f"Hoàn thành {progress}%"),
        ("Tiến độ bàn giao", deadline.isoformat(sep=" ", timespec="minutes"),
         submitted.isoformat(sep=" ", timespec="minutes") if submitted else "Chưa nộp sản phẩm cuối"),
        ("Chất lượng", "Không có lỗi lớn; đủ nội dung bắt buộc", f"{errors} lỗi lớn" if progress == 100 else "Chưa nghiệm thu"),
        ("Nghiệm thu", "Người quản lý xác minh sản phẩm", STATUS_LABELS[status]),
        ("Khối lượng quy đổi KPI", f"Hệ số {catalog.conversion_factor}", catalog.conversion_factor if verified else 0),
    ]
    description = "\n".join([
        MOCK_NOTE, f"Mã đợt: {batch}", catalog.details,
        f"Sản phẩm cần bàn giao: {catalog.output}.",
        "Tiêu chí nghiệm thu: đủ sản phẩm theo danh mục, đúng hạn, kiểm tra lỗi lớn và xác minh bởi quản lý trực tiếp.",
        f"Hệ số quy đổi: {catalog.conversion_factor}; mỗi lỗi lớn hoặc lần trễ bị giảm 25% trục tương ứng theo KPIEngine.",
    ])
    task = Task(
        title=f"[MẪU {number:03d}] {catalog.name}"[:500], description=description,
        creator_id=manager.id, department_id=user.department_id,
        work_catalog_item_id=catalog.id, catalog_code_snapshot=catalog.code,
        catalog_name_snapshot=catalog.name, expected_output_snapshot=catalog.output,
        complexity_group_snapshot=catalog.complexity_group,
        catalog_score_snapshot=catalog.conversion_score,
        conversion_factor_snapshot=catalog.conversion_factor,
        assignment_authority=manager.organization_role, position_scope=user.primary_position_code,
        deadline=deadline, completed_at=submitted if verified else None,
        weight=catalog.conversion_factor, status=status,
        priority=("HIGH", "MEDIUM", "LOW")[number % 3], created_at=created, updated_at=now,
    )
    db.add(task)
    db.flush()
    assignment = TaskAssignment(
        task_id=task.id, user_id=user.id, progress_percent=progress, status=status,
        quality_status="PASS" if verified else "PENDING", quality_percent=100 - 25 * errors,
        major_error_count=errors, late_count=late, submitted_at=submitted,
        self_score=100 - 10 * errors if submitted else None,
        leader_score=100 - 25 * errors if verified else None,
        final_score=100 - 25 * errors if verified else None,
        result_verified_by=manager.id if verified else None,
        result_verified_at=verification_time,
        result_verification_note=f"{MOCK_NOTE} Đã đối chiếu sản phẩm, hạn nộp và số lỗi." if verified else None,
    )
    db.add(assignment)
    db.flush()
    document_number = f"MOCK-{now:%Y%m}-{number:03d}"
    file_path = folder / f"{document_number}.docx"
    if file_path.exists():
        raise ValueError(f"Không ghi đè tệp có sẵn: {file_path}")
    files.append(file_path)
    extracted = evidence_document(file_path, [
        ("Đợt dữ liệu", batch), ("Mã nhiệm vụ", task.id), ("Tên nhiệm vụ", task.title),
        ("Đơn vị", user.department.name), ("Người thực hiện", user.full_name),
        ("Quản lý trực tiếp", manager.full_name), ("Mã danh mục", catalog.code),
        ("Nội dung công việc", catalog.details), ("Trạng thái", STATUS_LABELS[status]),
        ("Loại hồ sơ", "Sản phẩm bàn giao" if submitted else "Hồ sơ chuẩn bị/báo cáo tiến độ, chưa phải kết quả hoàn thành"),
    ], metrics)
    evidence = TaskEvidence(
        task_id=task.id, assignment_id=assignment.id, uploaded_by=user.id,
        result_type="PRIMARY_OUTPUT" if submitted else "SUPPORTING_DOCUMENT",
        source_type="FILE_UPLOAD", source_system="MOCK_DATA_GENERATOR",
        source_record_id=f"{batch}:{number}", document_number=document_number,
        issued_date=submitted or now, metadata_json={"mock_batch": batch, "is_mock": True,
            "catalog_code": catalog.code, "acceptance_metrics": metrics},
        ai_analysis_json={"is_mock": True, "ai_evaluated": False},
        file_name=file_path.name,
        file_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        file_path=str(file_path), extracted_text=extracted,
        file_hash_sha256=hashlib.sha256(file_path.read_bytes()).hexdigest(), status="UPLOADED",
        verification_status="VERIFIED" if verified else "PENDING_REVIEW" if submitted else "DRAFT",
        verified_by=manager.id if verified else None, verified_at=verification_time,
        verification_note=f"{MOCK_NOTE} Kiểm tra theo bảng tiêu chí trong tài liệu." if verified else None,
        created_at=submitted or now,
    )
    db.add(evidence)
    record_audit_event(db, actor_id=manager.id, action="MOCK_TASK_CREATED", entity_type="TASK",
        entity_id=task.id, after={"batch": batch, "assignee_id": user.id, "status": status}, reason=MOCK_NOTE)
    return task


def add_assessment(db, user, period, now, batch):
    template = db.query(KPITemplate).filter_by(code=user.kpi_role_template).one()
    if not template.criteria:
        raise ValueError(f"Mẫu KPI {template.code} chưa có tiêu chí.")
    if db.query(KPIAssessmentInput.id).filter_by(user_id=user.id, period_month=period).first():
        raise ValueError(f"Đã có phiếu chấm KPI của hồ sơ #{user.id} kỳ {period}; không ghi đè.")
    factor = (0.82, 0.86, 0.90, 0.94, 0.98)[user.id % 5]
    reviewed = {c.criterion_code: round(c.max_score * factor, 2) for c in template.criteria}
    row = KPIAssessmentInput(
        user_id=user.id, period_month=period, common_scores_json=reviewed,
        self_scores_json={c.criterion_code: round(min(c.max_score, reviewed[c.criterion_code] + .05 * c.max_score), 2) for c in template.criteria},
        reviewed_scores_json=reviewed, management_metrics_json={},
        management_review_json={"implementation_level": "FULL", "cohesion_level": "FULL"},
        self_assessed_at=now, reviewed_by=user.manager_id, reviewed_at=now,
        review_note=f"{MOCK_NOTE} Đợt {batch}. Điểm tiêu chí mô phỏng ở mức {factor * 100:.0f}% điểm tối đa; phần nhiệm vụ tính từ sản phẩm và nghiệm thu.",
    )
    db.add(row)
    return row


def add_score(db, user, period, now, batch):
    if db.query(KPIScore.id).filter_by(user_id=user.id, period_month=period).first():
        raise ValueError(f"Đã có điểm KPI của hồ sơ #{user.id} kỳ {period}; không ghi đè.")
    result = KPIEngine(db).compute_user_score(user.id, period)
    if not result["is_complete"]:
        raise ValueError(f"KPI hồ sơ #{user.id} thiếu dữ liệu: {result['missing_inputs']}")
    score = KPIScore(
        user_id=user.id, period_month=period, template_id=result["template_id"],
        total_score=result["total_score"], classification=result["classification"],
        score_status="CONFIRMED", confirmed_by=user.manager_id, confirmed_at=now,
        risk_level=result["risk_level"], created_at=now,
        breakdown_json={key: result[key] for key in (
            "breakdown", "raw_reasons", "formula", "missing_inputs", "is_complete", "legal_basis")},
        ai_explanation=f"{MOCK_NOTE} Điểm do KPIEngine tính. " + " ".join(result["raw_reasons"]),
    )
    score.breakdown_json.update({"mock_batch": batch, "is_mock": True})
    db.add(score)
    db.flush()  # Managers need their reports' confirmed scores in this transaction.
    record_audit_event(db, actor_id=user.manager_id, action="MOCK_KPI_CONFIRMED", entity_type="KPI_SCORE",
        entity_id=score.id, after={"batch": batch, "period": period, "score": score.total_score}, reason=MOCK_NOTE)
    return score


def batch_summary(db, batch):
    tasks = db.query(Task).filter(Task.description.contains(f"Mã đợt: {batch}\n")).order_by(Task.id).all()
    scores = [s for s in db.query(KPIScore) if s.breakdown_json.get("mock_batch") == batch]
    departments = {d.id: d.name for d in db.query(Department)}
    return {"batch": batch, "tasks": len(tasks), "evidences": sum(len(t.evidences) for t in tasks),
        "assigned_users": len({a.user_id for t in tasks for a in t.assignments}), "kpi_scores": len(scores),
        "departments": dict(Counter(departments[t.department_id] for t in tasks)),
        "statuses": dict(Counter(effective_task_status(t) for t in tasks)),
        "evidence_statuses": dict(Counter(e.verification_status for t in tasks for e in t.evidences)),
        "kpi_range": [min((s.total_score for s in scores), default=0), max((s.total_score for s in scores), default=0)]}


def write_workbook(path, tasks, users, scores, assessments, changes, templates):
    book = Workbook()
    notes = book.active
    notes.title = "Hướng dẫn"
    notes.append([MOCK_NOTE])
    notes.append(["100 nhiệm vụ mẫu, chia đều cho các đơn vị; không gọi AI hoặc gửi thông báo."])
    notes.append(["Chỉ nhiệm vụ VERIFIED có minh chứng VERIFIED mới được tính hoàn thành."])
    notes.append(["Điểm tiêu chí chung và mẫu cá nhân là đầu vào mô phỏng; KPIEngine tính điểm cuối."])
    notes.append(["Mẫu Nguyễn Hữu Tùng dùng cách chấm thủ công riêng theo cấu hình hiện hành."])
    people = {u.id: u for u in users}
    sheet = book.create_sheet("Nhiệm vụ")
    sheet.append(["ID", "Tên nhiệm vụ", "Đơn vị", "Người thực hiện", "Mã danh mục", "Sản phẩm cần bàn giao", "Hệ số KPI", "Hạn", "Trạng thái", "% tiến độ", "Số lỗi lớn", "Số lần trễ", "Minh chứng DOCX"])
    for task in tasks:
        a = task.assignments[0]
        sheet.append([task.id, task.title, people[a.user_id].department.name, people[a.user_id].full_name,
            task.catalog_code_snapshot, task.expected_output_snapshot, task.weight, task.deadline,
            effective_task_status(task), a.progress_percent, a.major_error_count, a.late_count, task.evidences[0].file_path])
    sheet = book.create_sheet("KPI")
    sheet.append(["Hồ sơ", "Họ tên", "Đơn vị", "Kỳ", "Điểm", "Mức tham chiếu", "Công thức", "Chi tiết tính"])
    for score in scores:
        user = people[score.user_id]
        sheet.append([user.id, user.full_name, user.department.name, score.period_month, score.total_score,
            score.classification, score.breakdown_json["formula"], " ".join(score.breakdown_json["raw_reasons"])])
    sheet = book.create_sheet("Chi tiết tiêu chí")
    sheet.append(["Hồ sơ", "Họ tên", "Mã tiêu chí", "Tên tiêu chí", "Điểm tối đa", "Tự đánh giá mẫu", "Duyệt mẫu"])
    for assessment in assessments:
        user = people[assessment.user_id]
        for criterion in templates[user.kpi_role_template].criteria:
            sheet.append([user.id, user.full_name, criterion.criterion_code, criterion.criterion_name,
                criterion.max_score, assessment.self_scores_json[criterion.criterion_code], assessment.reviewed_scores_json[criterion.criterion_code]])
    sheet = book.create_sheet("Tuyến quản lý bổ sung")
    sheet.append(["Hồ sơ", "Họ tên", "manager_id trước", "manager_id sau"])
    for change in changes:
        sheet.append(list(change.values()))
    for sheet in book.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = min(70, max(18, len(str(column[0].value or "")) + 3))
    book.save(path)


def seed(apply=False):
    now = datetime.utcnow().replace(microsecond=0)
    period = now.strftime("%Y-%m")
    batch = f"MOCK_TASKS_100_{period.replace('-', '')}_V1"
    settings = get_settings()
    folder = settings.upload_dir / batch.lower()
    files = []
    with SessionLocal() as db:
        try:
            if apply:
                db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:batch))"), {"batch": batch})
            existing = batch_summary(db, batch)
            if existing["tasks"]:
                if existing["tasks"] != TOTAL_TASKS:
                    raise ValueError("Đợt mẫu chưa đủ 100 nhiệm vụ; cần kiểm tra trước khi chạy tiếp.")
                return {"status": "already_exists", **existing}
            departments = db.query(Department).filter(Department.unit_type == "UNIT").order_by(Department.id).all()
            if not departments or len(departments) > TOTAL_TASKS:
                raise ValueError("Số đơn vị không phù hợp để phân bổ 100 nhiệm vụ.")
            users = db.query(User).filter(User.department_id.in_([d.id for d in departments]),
                User.is_active.is_(True), User.is_kpi_eligible.is_(True)).order_by(User.id).all()
            templates = {t.code: t for t in db.query(KPITemplate)}
            changes = complete_mock_management(db, users)
            catalogs = db.query(WorkCatalogItem).filter_by(is_active=True, catalog_scope="DEPARTMENT").order_by(WorkCatalogItem.code).all()
            plan = []
            for index, department in enumerate(departments):
                members = sorted((u for u in users if u.department_id == department.id), key=lambda u: (ROLE_ORDER[u.organization_role], u.id))
                count = TOTAL_TASKS // len(departments) + int(index < TOTAL_TASKS % len(departments))
                if not members or len(members) > count:
                    raise ValueError(f"Không đủ số nhiệm vụ để phủ tất cả hồ sơ của {department.name}.")
                for slot in range(count):
                    user = members[slot % len(members)]
                    candidates = [c for c in catalogs if is_catalog_item_assignable(c, user)]
                    if not candidates:
                        raise ValueError(f"Hồ sơ #{user.id} chưa có mã danh mục phù hợp.")
                    plan.append((user, candidates[slot % len(candidates)], slot))
            score_order = ordered_users(db, users)
            preview = {"batch": batch, "period": period, "tasks": len(plan), "assigned_users": len(users),
                "departments": dict(Counter(u.department.name for u, _, _ in plan)),
                "missing_manager_links_to_fill": len(changes), "database": {"host": engine.url.host,
                    "port": engine.url.port, "name": engine.url.database}, "folder": str(folder)}
            if not apply:
                return {"status": "preview", **preview}
            # Refuse to overwrite any existing monthly KPI before creating files.
            for model in (KPIAssessmentInput, KPIScore):
                if db.query(model.id).filter(model.user_id.in_([u.id for u in users]), model.period_month == period).first():
                    raise ValueError(f"Đã có {model.__tablename__} kỳ {period}; dừng để giữ dữ liệu hiện có.")
            folder.mkdir(parents=True, exist_ok=True)
            backup = folder / "manager_links_before.json"
            if backup.exists():
                raise ValueError("Đã có bản sao tuyến quản lý; không ghi đè đợt cũ.")
            files.append(backup)
            backup.write_text(json.dumps({"batch": batch, "changes": changes}, ensure_ascii=False, indent=2), encoding="utf-8")
            for change in changes:
                record_audit_event(db, actor_id=None, action="MOCK_MANAGER_LINK_FILLED", entity_type="USER",
                    entity_id=change["user_id"], before={"manager_id": change["before_manager_id"]},
                    after={"manager_id": change["after_manager_id"], "batch": batch}, reason=MOCK_NOTE)
            db.flush()
            tasks = [create_task(db, user=user, catalog=catalog, number=index, slot=slot,
                now=now, batch=batch, folder=folder, files=files) for index, (user, catalog, slot) in enumerate(plan, 1)]
            assessments = [add_assessment(db, user, period, now, batch) for user in users]
            db.flush()
            scores = [add_score(db, user, period, now, batch) for user in score_order]
            db.flush()
            db.expire_all()
            summary = batch_summary(db, batch)
            assert summary["tasks"] == TOTAL_TASKS and summary["evidences"] == TOTAL_TASKS
            assert summary["assigned_users"] == len(users) == summary["kpi_scores"]
            for task in tasks:
                assignment = task.assignments[0]
                target = db.get(User, assignment.user_id)
                reviewer = db.get(User, task.creator_id)
                assert can_assign_task(reviewer, target) and can_verify_task_result(reviewer, target)
                assert is_catalog_item_assignable(task.work_catalog_item, target)
                for evidence in task.evidences:
                    assert hashlib.sha256(Path(evidence.file_path).read_bytes()).hexdigest() == evidence.file_hash_sha256
            for score in scores:
                result = KPIEngine(db).compute_user_score(score.user_id, period)
                assert result["is_complete"] and abs(result["total_score"] - score.total_score) < .001
                assert 0 <= score.total_score <= 100
            workbook = folder / "tong_hop_nhiem_vu_kpi_minh_chung.xlsx"
            files.append(workbook)
            write_workbook(workbook, tasks, users, scores, assessments, changes, templates)
            manifest = folder / "manifest.json"
            files.append(manifest)
            manifest.write_text(json.dumps({**preview, **summary, "task_ids": [t.id for t in tasks],
                "score_ids": [s.id for s in scores], "assessment_ids": [a.id for a in assessments],
                "manager_changes": changes, "workbook": str(workbook)}, ensure_ascii=False, indent=2), encoding="utf-8")
            db.commit()
            return {"status": "created", **summary, "period": period, "manager_links_filled": len(changes),
                    "workbook": str(workbook), "manifest": str(manifest)}
        except Exception:
            db.rollback()
            # Only unlink files this run created; never recursively remove a directory.
            for path in files:
                path.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Lưu dữ liệu mẫu vào database đã cấu hình.")
    arguments = parser.parse_args()
    print(json.dumps(seed(apply=arguments.apply), ensure_ascii=False, indent=2))
