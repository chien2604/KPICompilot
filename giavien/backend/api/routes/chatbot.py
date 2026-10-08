import logging

from core.deps import get_current_user
from db.database import get_db
from db.models.users import User
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from schemas.tasks import TaskCreate
from schemas.chatbot import ChatbotMessageIn
from services.chatbot_service import ChatbotService
from services.task_service import TaskService
from repositories.conversation_repository import ConversationRepository
from sqlalchemy.orm import Session

router = APIRouter(prefix="/chatbot", tags=["chatbot"])
LOGGER = logging.getLogger(__name__)


class ChatbotTaskCreate(BaseModel):
    """Yêu cầu tạo nhiệm vụ sau khi người dùng xác nhận biểu mẫu."""

    conversation_id: int
    title: str = Field(min_length=1)
    description: str | None = None
    deadline: str | None = None
    priority: str = "MEDIUM"
    work_catalog_item_id: int
    assigned_user_ids: list[int] = Field(min_length=1)


@router.post("/message")
def chatbot_message(
    payload: ChatbotMessageIn,
    database_session: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Gửi tin nhắn tới AI Copilot. Yêu cầu Bearer token hợp lệ."""
    try:
        return ChatbotService(database_session).answer(
            user=current_user,
            message=payload.message,
            month=payload.month,
            department_id=payload.department_id,
            conversation_id=payload.conversation_id,
        )
    except Exception as error:
        LOGGER.exception("Không thể xử lý câu hỏi của chatbot Gia Viên")
        raise HTTPException(
            status_code=503,
            detail="Chatbot chưa thể truy xuất tri thức lúc này. Vui lòng kiểm tra OpenRouter API key, chỉ mục và kết nối dữ liệu.",
        ) from error


@router.post("/tasks")
def create_task_from_chatbot(
    payload: ChatbotTaskCreate,
    database_session: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Chỉ tạo nhiệm vụ khi chủ hội thoại gửi biểu mẫu đầy đủ và có quyền."""

    from datetime import datetime

    conversation = ConversationRepository(database_session).get_active(
        payload.conversation_id, current_user.id
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hội thoại của đồng chí.")
    try:
        if not payload.title.strip():
            raise ValueError("Tên nhiệm vụ không được để trống.")
        if payload.priority not in {"LOW", "MEDIUM", "HIGH"}:
            raise ValueError("Mức ưu tiên không hợp lệ.")
        deadline = datetime.fromisoformat(payload.deadline) if payload.deadline else None
        task_payload = TaskCreate(
            title=payload.title.strip(), description=payload.description,
            deadline=deadline, priority=payload.priority,
            work_catalog_item_id=payload.work_catalog_item_id,
            assigned_user_ids=payload.assigned_user_ids,
        )
        task = TaskService(database_session).create_authorized(task_payload, current_user)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    repo = ConversationRepository(database_session)
    repo.add_message(conversation.conversation_id, "user", f"Xác nhận giao nhiệm vụ: {task.title}", "CREATE_TASK")
    answer = f"Đã tạo nhiệm vụ **{task.title}** (mã #{task.id}) và giao cho {len(task.assignments)} người thực hiện."
    repo.add_message(conversation.conversation_id, "assistant", answer, "CREATE_TASK",
                     {"task_id": task.id})
    return {"task_id": task.id, "answer": answer, "conversation_id": conversation.conversation_id}
