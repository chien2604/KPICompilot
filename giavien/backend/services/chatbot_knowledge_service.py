"""Lập chỉ mục và truy xuất tri thức có kiểm quyền cho Copilot Gia Viên."""

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from io import BytesIO
from time import perf_counter

import requests
from ai_layer.rag.embedding_client import INDEX_MODEL, get_embedding_client
from ai_layer.rag.kuzu_graph_store import KuzuGraphStore
from core.config import get_settings
from core.organization import UNIT_DEPUTY_ROLE, UNIT_HEAD_ROLE, UBND_AUTHORITY_ROLE
from core.permissions import is_admin
from db.models.evidences import TaskEvidence
from db.models.departments import Department
from db.models.kpi import DocumentTypeRule, KPICriterion, KPITemplate, WorkCatalogItem
from db.models.rag import DocumentChunk, KnowledgeChunk
from db.models.tasks import Task, TaskAssignment
from db.models.users import User
from pypdf import PdfReader
from services.ocr_client import ocr_document
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

LOGGER = logging.getLogger(__name__)
DECREE_URL = (
    "https://xdcs.cdnchinhphu.vn/446259493575335936/2025/12/26/"
    "335-cp-signed-1766719686593157452106.pdf"
)
MANAGER_ROLES = {UNIT_HEAD_ROLE, UNIT_DEPUTY_ROLE, UBND_AUTHORITY_ROLE}


@dataclass(frozen=True)
class KnowledgeEntry:
    """Mô tả một đoạn tri thức cùng nguồn và quan hệ nghiệp vụ."""

    key: str
    source_type: str
    title: str
    content: str
    source_uri: str | None = None
    task_id: int | None = None
    user_id: int | None = None
    metadata: dict = field(default_factory=dict)


def authorized_task_ids(db: Session, user: User) -> list[int]:
    """Giới hạn chuyên viên vào việc được nhận và cấp trên vào việc chính họ giao."""

    if is_admin(user):
        return []
    if user.organization_role in MANAGER_ROLES:
        statement = select(Task.id).where(Task.creator_id == user.id)
    else:
        statement = select(TaskAssignment.task_id).where(
            TaskAssignment.user_id == user.id
        )
    return list(dict.fromkeys(db.scalars(statement).all()))


def may_create_task(user: User) -> bool:
    """Chỉ vai trò quản lý nghiệp vụ được mở biểu mẫu giao nhiệm vụ."""

    return (
        not is_admin(user)
        and user.is_active
        and user.organization_domain == "UBND"
        and user.organization_role in MANAGER_ROLES
    )


class ChatbotKnowledgeService:
    """Duy trì chỉ mục Voyage và ghép tìm kiếm lai với quan hệ Kùzu."""

    def __init__(self, db: Session) -> None:
        """Lưu phiên dữ liệu; chỉ khởi tạo mô hình khi thực sự cần nhúng."""

        self.db = db

    @staticmethod
    def _pdf_entries(data: bytes, key: str, title: str, uri: str) -> list[KnowledgeEntry]:
        """Giữ số trang và ranh giới đoạn khi chuyển PDF thành tri thức."""

        entries = []
        reader = PdfReader(BytesIO(data))
        page_texts = [page.extract_text() or "" for page in reader.pages]
        if any(not value.strip() for value in page_texts):
            ocr_texts = ChatbotKnowledgeService._ocr_pdf_pages(data, title)
            page_texts = [
                value if value.strip() else ocr_texts.get(page_number, "")
                for page_number, value in enumerate(page_texts, start=1)
            ]
        for page_number, value in enumerate(page_texts, start=1):
            text = re.sub(r"[ \t]+", " ", value).strip()
            if not text:
                raise ValueError(f"Không trích xuất được trang {page_number} của {title}.")
            paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
            if not paragraphs:
                paragraphs = [text]
            chunks: list[str] = []
            current = ""
            for paragraph in paragraphs:
                for fragment in [paragraph[i : i + 1400] for i in range(0, len(paragraph), 1400)]:
                    if current and len(current) + len(fragment) > 1400:
                        chunks.append(current)
                        current = ""
                    current = f"{current}\n\n{fragment}".strip()
            if current:
                chunks.append(current)
            for index, content in enumerate(chunks):
                entries.append(
                    KnowledgeEntry(
                        key=f"{key}:p{page_number}:c{index}",
                        source_type="LEGAL",
                        title=title,
                        content=content,
                        source_uri=uri,
                        metadata={"page": page_number, "jurisdiction": "áp dụng Gia Viên theo xác nhận"},
                    )
                )
        return entries

    @staticmethod
    def _ocr_pdf_pages(data: bytes, title: str) -> dict[int, str]:
        """Dùng PaddleOCR-VL API khi PDF là bản scan không có lớp chữ."""

        cache_dir = get_settings().import_dir / "ocr_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = cache_dir / f"vl16-{hashlib.sha256(data).hexdigest()}.json"
        if cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                return {int(page): value for page, value in cached.items()}
            except (ValueError, TypeError, OSError):
                LOGGER.warning("Cache OCR của %s không đọc được; sẽ nhận dạng lại.", title)
        try:
            pages = ocr_document(data, "nguon-phap-ly.pdf")
            cache_path.write_text(
                json.dumps(pages, ensure_ascii=False), encoding="utf-8"
            )
            return pages
        except Exception as error:
            raise RuntimeError(f"Không OCR được văn bản scan: {title}.") from error

    def build_reference_entries(self) -> list[KnowledgeEntry]:
        """Đọc Nghị định 335, quyết định 283 và dữ liệu tiêu chí đã nhập."""

        try:
            response = requests.get(DECREE_URL, timeout=60)
            response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError("Không tải được Nghị định 335 từ nguồn Chính phủ.") from error
        if not response.content.startswith(b"%PDF"):
            raise ValueError("Nguồn Nghị định 335 không trả về tệp PDF hợp lệ.")
        decision_path = get_settings().decision_import_path
        if not decision_path.is_file():
            raise FileNotFoundError("Không tìm thấy Quyết định 283 đã được xác nhận.")
        entries = self._pdf_entries(
            response.content,
            "legal:decree335",
            "Nghị định 335/2025/NĐ-CP",
            DECREE_URL,
        )
        entries.extend(
            self._pdf_entries(
                decision_path.read_bytes(),
                "legal:decision283",
                "Quyết định 283/QĐ-UBND của UBND xã Nghĩa Lâm (áp dụng Gia Viên)",
                decision_path.name,
            )
        )
        for template in self.db.query(KPITemplate):
            entries.append(KnowledgeEntry(
                key=f"template:{template.id}", source_type="CRITERION",
                title=f"Mẫu đánh giá {template.name}",
                content=(f"Mẫu đánh giá KPI: {template.name}. Mã: {template.code}. "
                         f"Vai trò áp dụng: {template.target_role}. Tổng điểm: {template.total_score}."),
                metadata={"template_code": template.code},
            ))
        for rule in self.db.query(DocumentTypeRule):
            entries.append(KnowledgeEntry(
                key=f"document-rule:{rule.id}", source_type="CRITERION",
                title=f"Quy tắc đánh giá loại văn bản {rule.name}",
                content=(f"Loại {rule.code}: {rule.name}. {rule.description}. "
                         f"Quy tắc chấm: {rule.scoring_rule_text}."),
                metadata={"rule_code": rule.code},
            ))
        for criterion, template in self.db.query(KPICriterion, KPITemplate).join(
            KPITemplate, KPITemplate.id == KPICriterion.template_id
        ):
            entries.append(
                KnowledgeEntry(
                    key=f"criterion:{criterion.id}",
                    source_type="CRITERION",
                    title=f"{template.name} — {criterion.criterion_name}",
                    content=(
                        f"Mẫu: {template.name}. Nhóm: {criterion.group_name}. "
                        f"Mã: {criterion.criterion_code}. Tiêu chí: {criterion.criterion_name}. "
                        f"Mô tả: {criterion.description or 'Chưa có'}. "
                        f"Điểm tối đa: {criterion.max_score}. "
                        f"Quy tắc: {criterion.calculation_rule_text or 'Chưa có'}."
                    ),
                    metadata={"template_code": template.code, "criterion_code": criterion.criterion_code},
                )
            )
        for item in self.db.query(WorkCatalogItem).filter(WorkCatalogItem.is_active.is_(True)):
            entries.append(
                KnowledgeEntry(
                    key=f"catalog:{item.id}",
                    source_type="CATALOG",
                    title=f"Mã {item.code} — {item.name}",
                    content=(
                        f"Mã công việc {item.code}. {item.name}. Chi tiết: {item.details}. "
                        f"Sản phẩm: {item.output}. Điểm quy đổi: {item.conversion_score}. "
                        f"Nguồn: {item.legal_source}."
                    ),
                    metadata={"catalog_code": item.code, "department_code": item.department_code},
                )
            )
        return entries

    def build_operational_entries(self) -> list[KnowledgeEntry]:
        """Tạo đoạn tra cứu từ nhân sự, nhiệm vụ và minh chứng đang có trong DB."""

        entries = []
        for user in self.db.query(User).filter(User.role == "user", User.is_active.is_(True)):
            entries.append(
                KnowledgeEntry(
                    key=f"personnel:{user.id}",
                    source_type="PERSONNEL",
                    title=user.full_name,
                    content=(
                        f"Cán bộ: {user.full_name}. Chức vụ: {user.position_title or 'Chưa cập nhật'}. "
                        f"Đơn vị: {user.department.name if user.department else 'Chưa cập nhật'}."
                    ),
                    user_id=user.id,
                )
            )
        for task in self.db.query(Task):
            entries.append(self.task_entry(task))
        for evidence in self.db.query(TaskEvidence):
            entries.extend(self.evidence_entries(evidence))
        return entries

    @staticmethod
    def task_entry(task: Task) -> KnowledgeEntry:
        """Tạo một đoạn tra cứu cho nhiệm vụ từ dữ liệu nghiệp vụ chuẩn."""

        return KnowledgeEntry(
            key=f"task:{task.id}",
            source_type="TASK",
            title=task.title,
            content=(
                f"Nhiệm vụ: {task.title}. Mã công việc: {task.catalog_code_snapshot or 'Chưa có'}. "
                f"Mô tả: {task.description or 'Chưa có'}. "
                f"Hạn: {task.deadline.isoformat() if task.deadline else 'Chưa đặt'}. "
                f"Trạng thái: {task.status}. Sản phẩm dự kiến: {task.expected_output_snapshot or 'Chưa có'}."
            ),
            task_id=task.id,
            metadata={"creator_id": task.creator_id, "status": task.status},
        )

    @staticmethod
    def evidence_entries(evidence: TaskEvidence) -> list[KnowledgeEntry]:
        """Chia toàn bộ nội dung minh chứng thành đoạn có nguồn và quyền theo nhiệm vụ."""

        text = (evidence.extracted_text or "").strip()
        if text.startswith(("Không đọc được", "Đã upload file")):
            text = ""
        header = (
            f"Minh chứng: {evidence.file_name}. Loại nguồn: {evidence.source_type}. "
            f"Số văn bản: {evidence.document_number or 'Chưa có'}. "
            f"Hệ thống nguồn: {evidence.source_system or 'Chưa có'}. "
            f"Mã nguồn: {evidence.source_record_id or 'Chưa có'}. "
            f"Trạng thái xác minh: {evidence.verification_status}. "
            f"Tóm tắt phân tích: {evidence.ai_summary or 'Chưa có'}."
        )
        entries = [KnowledgeEntry(
            key=f"evidence:{evidence.id}:metadata", source_type="EVIDENCE",
            title=evidence.file_name, content=header,
            source_uri=evidence.file_path if evidence.source_type == "EXTERNAL_LINK" else None,
            task_id=evidence.task_id,
            metadata={"evidence_id": evidence.id, "assignment_id": evidence.assignment_id},
        )]
        entries.extend(KnowledgeEntry(
            key=f"evidence:{evidence.id}:c{index}",
            source_type="EVIDENCE",
            title=evidence.file_name,
            content=text[start:start + 1400],
            task_id=evidence.task_id,
            metadata={"evidence_id": evidence.id, "assignment_id": evidence.assignment_id,
                      "chunk_index": index},
        ) for index, start in enumerate(range(0, len(text), 1400)))
        return entries

    def upsert_entries(self, entries: list[KnowledgeEntry], *, commit: bool = True) -> int:
        """Nhúng theo lô và cập nhật từng nguồn khi nội dung thực sự thay đổi."""

        if not entries:
            return 0
        keys = [entry.key for entry in entries]
        existing = {
            row.source_key: row
            for row in self.db.query(KnowledgeChunk).filter(KnowledgeChunk.source_key.in_(keys))
        }
        expected_model = INDEX_MODEL if get_settings().use_real_embeddings else "mock"
        changed = []
        for entry in entries:
            digest = hashlib.sha256(json.dumps(
                [entry.content, entry.title, entry.source_uri, entry.task_id,
                 entry.user_id, entry.metadata], ensure_ascii=False,
                sort_keys=True, default=str,
            ).encode("utf-8")).hexdigest()
            if (existing.get(entry.key)
                    and existing[entry.key].metadata_json.get("content_hash") == digest
                    and existing[entry.key].metadata_json.get("model") == expected_model):
                continue
            changed.append((entry, digest))
        if not changed:
            return 0
        embedder = get_embedding_client()
        for start in range(0, len(changed), 16):
            batch = changed[start : start + 16]
            vectors = embedder.embed_texts([item.content for item, _ in batch])
            for (entry, digest), vector in zip(batch, vectors, strict=True):
                row = existing.get(entry.key)
                if row is None:
                    row = KnowledgeChunk(source_key=entry.key)
                    self.db.add(row)
                row.source_type = entry.source_type
                row.title = entry.title
                row.source_uri = entry.source_uri
                row.task_id = entry.task_id
                row.user_id = entry.user_id
                row.content = entry.content
                row.metadata_json = {**entry.metadata, "content_hash": digest,
                                     "model": embedder.index_model}
                row.embedding = vector
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return len(changed)

    def sync_all(self) -> dict:
        """Đồng bộ tài liệu, bản ghi nghiệp vụ và quan hệ đồ thị theo nguồn chuẩn."""

        if not get_settings().use_real_embeddings:
            raise RuntimeError("Chưa bật Voyage embedding; không lập knowledge bằng embedding giả.")
        entries = self.build_reference_entries() + self.build_operational_entries()
        updated = self.upsert_entries(entries)
        keys = {entry.key for entry in entries}
        stale = [row for row in self.db.query(KnowledgeChunk) if row.source_key not in keys]
        for row in stale:
            self.db.delete(row)
        if stale:
            self.db.commit()
        self.sync_graph()
        return {"indexed": len(entries), "updated": updated, "removed": len(stale)}

    def sync_graph(self) -> None:
        """Đồng bộ quan hệ người giao, người nhận, nhiệm vụ và minh chứng vào Kùzu."""

        graph = KuzuGraphStore(str(get_settings().kuzu_db_path))
        graph.init_schema()
        if not graph.available:
            LOGGER.warning("Kùzu chưa sẵn sàng; phần đồ thị sẽ không có dữ liệu.")
            return
        for department in self.db.query(Department):
            graph.upsert_department(department)
        for user in self.db.query(User):
            graph.upsert_user(user)
            if user.department_id:
                graph.link_user_department(user.id, user.department_id)
        for task in self.db.query(Task):
            graph.upsert_task(task)
            if task.creator_id:
                graph.link_user_created_task(task.creator_id, task.id)
            for assignment in task.assignments:
                graph.link_user_task(assignment.user_id, task.id)
            for evidence in task.evidences:
                graph.upsert_evidence(evidence)
                graph.link_task_evidence(task.id, evidence.id)
        for criterion in self.db.query(KPICriterion):
            graph.upsert_criterion(criterion)

    def sync_task_graph(self, task: Task) -> None:
        """Cập nhật quan hệ đồ thị của một nhiệm vụ sau khi SQL đã lưu thành công."""

        graph = KuzuGraphStore(str(get_settings().kuzu_db_path))
        graph.init_schema()
        if not graph.available:
            return
        graph.upsert_task(task)
        if task.creator_id:
            creator = self.db.get(User, task.creator_id)
            if creator:
                graph.upsert_user(creator)
                graph.link_user_created_task(creator.id, task.id)
        for assignment in task.assignments:
            assignee = self.db.get(User, assignment.user_id)
            if assignee:
                graph.upsert_user(assignee)
                graph.link_user_task(assignee.id, task.id)
        for evidence in task.evidences:
            graph.upsert_evidence(evidence)
            graph.link_task_evidence(task.id, evidence.id)

    def retrieve(self, question: str, user: User, limit: int = 6) -> dict:
        """Lọc quyền trước tìm kiếm từ khóa/vectơ, rồi mở rộng đồ thị theo task hợp lệ."""

        started = perf_counter()
        stage_started = perf_counter()
        if not get_settings().use_real_embeddings:
            raise RuntimeError("Chatbot Gia Viên cần Voyage embedding để truy xuất tri thức.")
        task_ids = authorized_task_ids(self.db, user)
        allowed_users = [user.id]
        if user.organization_role in MANAGER_ROLES:
            allowed_users.extend(
                row.id for row in self.db.query(User).filter(User.manager_id == user.id)
            )
        scope = or_(
            KnowledgeChunk.source_type.in_(["LEGAL", "CRITERION", "CATALOG"]),
            and_(KnowledgeChunk.source_type == "PERSONNEL", KnowledgeChunk.user_id.in_(allowed_users)),
            and_(KnowledgeChunk.source_type.in_(["TASK", "EVIDENCE"]),
                 KnowledgeChunk.task_id.in_(task_ids)),
        )
        scope_ms = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        lexical_query = func.websearch_to_tsquery("simple", question)
        lexical = (
            self.db.query(KnowledgeChunk)
            .filter(scope, func.to_tsvector("simple", KnowledgeChunk.content).op("@@")(lexical_query))
            .order_by(func.ts_rank_cd(func.to_tsvector("simple", KnowledgeChunk.content), lexical_query).desc())
            .limit(24)
            .all()
        )
        lexical_ms = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        vector = None
        try:
            vector = get_embedding_client().embed_query(question)
        except RuntimeError as error:
            # Truy xuất từ khóa vẫn trả lời được khi OpenRouter embedding chậm hoặc
            # gián đoạn; không để một dịch vụ phụ làm hỏng toàn bộ chatbot.
            LOGGER.warning(
                "Không lấy được query embedding; tiếp tục bằng tìm kiếm từ khóa: %s",
                error,
            )
        embedding_ms = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        dense = []
        if vector is not None:
            dense = (
                self.db.query(KnowledgeChunk)
                .filter(
                    scope,
                    KnowledgeChunk.metadata_json["model"].astext == INDEX_MODEL,
                )
                .order_by(KnowledgeChunk.embedding.cosine_distance(vector))
                .limit(24)
                .all()
            )
        dense_ms = (perf_counter() - stage_started) * 1000
        fused: dict[int, tuple[KnowledgeChunk, float]] = {}
        for rows in (dense, lexical):
            for rank, row in enumerate(rows, start=1):
                previous = fused.get(row.id, (row, 0.0))[1]
                fused[row.id] = (row, previous + 1 / (60 + rank))
        ranked = [row for row, _ in sorted(fused.values(), key=lambda item: -item[1])[:limit]]
        stage_started = perf_counter()
        fresh_chunks = []
        if vector is not None and task_ids:
            fresh_chunks = (
                self.db.query(DocumentChunk)
                .filter(
                    DocumentChunk.task_id.in_(task_ids),
                    DocumentChunk.metadata_json["model"].astext == INDEX_MODEL,
                )
                .order_by(DocumentChunk.embedding.cosine_distance(vector))
                .limit(3)
                .all()
            )
        fresh_ms = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        graph = KuzuGraphStore(str(get_settings().kuzu_db_path))
        graph_context = []
        context_task_ids = [row.task_id for row in ranked if row.task_id in task_ids]
        context_task_ids.extend(row.task_id for row in fresh_chunks)
        for task_id in dict.fromkeys(context_task_ids):
            graph_context.extend(graph.find_task_context(task_id))
        graph_ms = (perf_counter() - stage_started) * 1000
        sources = [
            {
                "key": row.source_key,
                "type": row.source_type,
                "title": row.title,
                "content": row.content[:1300],
                "uri": row.source_uri,
                "task_id": row.task_id,
                "metadata": {k: v for k, v in row.metadata_json.items() if k != "content_hash"},
            }
            for row in ranked
        ]
        for chunk in fresh_chunks:
            evidence = self.db.get(TaskEvidence, chunk.evidence_id)
            if evidence is None:
                continue
            sources.append({
                "key": f"live-evidence:{chunk.id}", "type": "EVIDENCE",
                "title": evidence.file_name, "content": chunk.content[:1300],
                "uri": None, "task_id": chunk.task_id,
                "metadata": {"evidence_id": evidence.id, "chunk_index": chunk.chunk_index},
            })
        LOGGER.info(
            "[RAG timing] total_ms=%.1f scope_ms=%.1f lexical_ms=%.1f "
            "embedding_ms=%.1f dense_ms=%.1f fresh_ms=%.1f graph_ms=%.1f "
            "vector_ok=%s lexical_hits=%d dense_hits=%d sources=%d question_chars=%d",
            (perf_counter() - started) * 1000,
            scope_ms,
            lexical_ms,
            embedding_ms,
            dense_ms,
            fresh_ms,
            graph_ms,
            vector is not None,
            len(lexical),
            len(dense),
            len(sources),
            len(question),
        )
        return {
            "sources": sources,
            "graph": graph_context[:12],
        }
