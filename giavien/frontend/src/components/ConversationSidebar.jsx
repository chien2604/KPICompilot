import { Button } from "antd";
import { PlusOutlined } from "@ant-design/icons";
import ConversationList from "./ConversationList";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function ConversationSidebar({
  conversations,
  activeId,
  loading,
  disabled,
  onCreate,
  onSelect,
  onDelete,
}) {
  return (
    <aside className="conversation-sidebar">
      <div className="conversation-sidebar__heading">
        <strong>Hội thoại</strong>
        <span>{conversations.length}</span>
      </div>
      <Button
        type="primary"
        icon={<PlusOutlined />}
        block
        onClick={onCreate}
        loading={loading}
        disabled={disabled}
      >
        Cuộc hội thoại mới
      </Button>
      <div
        className="conversation-sidebar__list"
        inert={disabled ? "" : undefined}
      >
        <ConversationList
          conversations={conversations}
          activeId={activeId}
          onSelect={onSelect}
          onDelete={onDelete}
        />
      </div>
      <p className="conversation-sidebar__note">
        Các cuộc trao đổi được lưu trong lịch sử để bạn tiếp tục khi cần.
      </p>
    </aside>
  );
}
