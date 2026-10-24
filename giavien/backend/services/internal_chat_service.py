from datetime import timezone

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from core.internal_chat_permissions import can_access_internal_conversation, can_chat_direct, can_use_internal_chat
from db.models.departments import Department
from db.models.internal_chat import InternalAttachment as Attachment, InternalConversation as Conversation, InternalMessage as Message, InternalReadState as ReadState
from db.models.users import User


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def message_out(message):
    from services.internal_chat_attachments import attachment_out
    return {"id": message.id, "conversation_id": message.conversation_id,
            "sender_id": message.sender_id, "client_message_id": message.client_message_id,
            "body": message.body, "created_at": timestamp(message.created_at),
            "attachments": [attachment_out(item) for item in message.attachments]}


class InternalChatService:
    def __init__(self, db: Session):
        self.db = db

    def actor(self, user_id: int):
        # Fresh short-lived sessions are used for every WS operation / broadcast.
        user = self.db.get(User, user_id, populate_existing=True)
        if not can_use_internal_chat(user) or self.db.get(Department, user.department_id) is None:
            raise HTTPException(403, "Tài khoản chưa được cấp quyền chat trong phòng ban.")
        return user

    def access(self, user_id: int, conversation_id: int):
        actor = self.actor(user_id)
        room = self.db.get(Conversation, conversation_id)
        if not room or user_id not in (room.user_low_id, room.user_high_id):
            raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.")
        peer = self.db.get(User, room.user_high_id if user_id == room.user_low_id else room.user_low_id, populate_existing=True)
        if not can_access_internal_conversation(actor, peer, room):
            raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.")
        return actor, peer, room

    @staticmethod
    def colleague_out(user):
        return {"id": user.id, "full_name": user.full_name, "position_title": user.position_title,
                "avatar_url": user.avatar_url}

    def colleagues(self, user_id):
        actor = self.actor(user_id)
        rows = self.db.scalars(select(User).where(
            User.department_id == actor.department_id, User.id != actor.id,
            User.is_active.is_(True), User.role == "user",
            User.organization_role.notin_(["SYSTEM_ADMIN", "ADMIN"]),
        ).order_by(User.full_name)).all()
        return [self.colleague_out(row) for row in rows]

    def shared_files(self, user_id, conversation_id, query="", extension=None, before_id=None, limit=30):
        from services.internal_chat_attachments import attachment_out

        self.access(user_id, conversation_id)
        stmt = (select(Attachment, Message.sender_id, User.full_name)
                .join(Message, Message.id == Attachment.message_id)
                .join(User, User.id == Message.sender_id)
                .where(Message.conversation_id == conversation_id, Attachment.deleted_at.is_(None)))
        if query.strip():
            stmt = stmt.where(Attachment.original_filename.icontains(query.strip(), autoescape=True))
        if extension:
            stmt = stmt.where(Attachment.extension == "." + extension)
        if before_id:
            stmt = stmt.where(Attachment.id < before_id)
        rows = self.db.execute(stmt.order_by(Attachment.id.desc()).limit(limit + 1)).all()
        files = [{**attachment_out(item), "sender_id": sender_id, "sender_name": sender_name,
                  "created_at": timestamp(item.created_at)} for item, sender_id, sender_name in rows[:limit]]
        return {"files": files, "has_more": len(rows) > limit,
                "next_before_id": files[-1]["id"] if len(rows) > limit else None}

    def create_direct(self, user_id, peer_id):
        actor = self.actor(user_id)
        peer = self.db.get(User, peer_id)
        if not can_chat_direct(actor, peer):
            raise HTTPException(404, "Không tìm thấy đồng nghiệp phù hợp.")
        low, high = sorted((user_id, peer_id))
        stmt = insert(Conversation).values(department_id=actor.department_id, user_low_id=low, user_high_id=high)
        self.db.execute(stmt.on_conflict_do_nothing(constraint="uq_chat_department_pair"))
        self.db.commit()
        room = self.db.scalar(select(Conversation).where(
            Conversation.department_id == actor.department_id,
            Conversation.user_low_id == low, Conversation.user_high_id == high))
        return self.conversation_out(actor, peer, room)

    def conversation_out(self, actor, peer, room):
        latest = self.db.scalar(select(Message).where(Message.conversation_id == room.id).order_by(Message.id.desc()).limit(1))
        read = self.db.get(ReadState, (actor.id, room.id))
        unread = self.db.scalar(select(func.count()).select_from(Message).where(
            Message.conversation_id == room.id, Message.sender_id != actor.id,
            Message.id > (read.last_read_message_id if read else 0)))
        pruned = self.db.scalar(select(func.max(Attachment.id)).join(Message, Message.id == Attachment.message_id).where(
            Message.conversation_id == room.id, Attachment.deleted_at.is_not(None))) or 0
        return {"id": room.id, "type": "DIRECT", "department_id": room.department_id,
                "peer": self.colleague_out(peer), "last_message": message_out(latest) if latest else None,
                "last_message_at": timestamp(room.last_message_at), "unread_count": unread,
                "attachments_pruned_through_id": pruned}

    def conversations(self, user_id):
        actor = self.actor(user_id)
        peer = aliased(User)
        rows = self.db.execute(select(Conversation, peer).join(peer, or_(
            and_(Conversation.user_low_id == user_id, peer.id == Conversation.user_high_id),
            and_(Conversation.user_high_id == user_id, peer.id == Conversation.user_low_id),
        )).where(Conversation.department_id == actor.department_id, peer.department_id == actor.department_id,
                 peer.is_active.is_(True), peer.role == "user",
                 peer.organization_role.notin_(["SYSTEM_ADMIN", "ADMIN"]))
            .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())).all()
        return [self.conversation_out(actor, peer_user, room) for room, peer_user in rows]

    def history(self, user_id, room_id, before_id=None, after_id=None, limit=30):
        self.access(user_id, room_id)
        if before_id is not None and after_id is not None:
            raise HTTPException(400, "Chỉ dùng một hướng phân trang.")
        query = select(Message).where(Message.conversation_id == room_id)
        if before_id:
            query = query.where(Message.id < before_id)
        if after_id is not None:
            query = query.where(Message.id > after_id)
        query = query.order_by(Message.id.asc() if after_id is not None else Message.id.desc()).limit(limit + 1)
        rows = list(self.db.scalars(query))
        more = len(rows) > limit
        rows = rows[:limit]
        if after_id is None:
            rows.reverse()
        return {"messages": [message_out(row) for row in rows], "has_more": more}

    def send(self, user_id, room_id, client_id, body):
        _, _, room = self.access(user_id, room_id)
        # Serialize sends in a conversation so cursor IDs follow commit order.
        self.db.execute(select(Conversation.id).where(Conversation.id == room_id).with_for_update())
        stmt = insert(Message).values(conversation_id=room_id, sender_id=user_id,
                                      client_message_id=client_id, body=body)
        inserted = self.db.scalar(stmt.on_conflict_do_nothing(constraint="uq_chat_sender_client_message").returning(Message.id))
        row = self.db.scalar(select(Message).where(Message.sender_id == user_id, Message.client_message_id == client_id))
        if row.conversation_id != room_id or row.body != body or row.attachments:
            self.db.rollback()
            raise HTTPException(409, "Mã gửi tin đã được dùng cho nội dung khác.")
        if inserted:
            room.last_message_at = row.created_at
        self.db.commit()
        return message_out(row)

    def read(self, user_id, room_id, message_id):
        self.access(user_id, room_id)
        row = self.db.get(Message, message_id)
        if not row or row.conversation_id != room_id:
            raise HTTPException(400, "Tin nhắn không thuộc cuộc trò chuyện.")
        stmt = insert(ReadState).values(user_id=user_id, conversation_id=room_id, last_read_message_id=message_id)
        self.db.execute(stmt.on_conflict_do_update(
            index_elements=[ReadState.user_id, ReadState.conversation_id],
            set_={"last_read_message_id": func.greatest(ReadState.last_read_message_id, message_id), "last_read_at": func.now()},
        ))
        self.db.commit()
        return {"status": "ok"}
