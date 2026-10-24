"""Membership rules independent of KPI and administration privileges."""


def can_use_internal_chat(user) -> bool:
    return bool(
        user and user.is_active and user.role == "user"
        and user.organization_role not in {"SYSTEM_ADMIN", "ADMIN"}
        and user.department_id is not None
    )


def can_chat_direct(actor, peer) -> bool:
    return bool(
        can_use_internal_chat(actor) and can_use_internal_chat(peer)
        and actor.id != peer.id and actor.department_id == peer.department_id
    )


def can_access_internal_conversation(actor, peer, conversation) -> bool:
    return bool(
        conversation and can_chat_direct(actor, peer)
        and conversation.department_id == actor.department_id
        and {actor.id, peer.id} == {conversation.user_low_id, conversation.user_high_id}
    )
