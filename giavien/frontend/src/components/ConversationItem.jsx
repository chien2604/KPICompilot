import { Button, Tooltip } from "antd";
import { DeleteOutlined } from "@ant-design/icons";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function ConversationItem({
  conversation,
  active,
  onSelect,
  onDelete,
}) {
  return (
    <div
      className={`conversation-item ${active ? "conversation-item--active" : ""}`}
    >
      <button
        type="button"
        className="conversation-item__title"
        onClick={() => onSelect(conversation.conversation_id)}
        aria-current={active ? "true" : undefined}
      >
        {conversation.title || "Cuộc hội thoại mới"}
      </button>
      <Tooltip title="Xóa hội thoại">
        <Button
          type="text"
          size="small"
          icon={<DeleteOutlined />}
          onClick={(event) => {
            event.stopPropagation();
            onDelete(conversation.conversation_id);
          }}
        />
      </Tooltip>
    </div>
  );
}
