import { useEffect, useMemo, useState } from "react";
import {
  Avatar,
  Badge,
  Button,
  Drawer,
  Empty,
  Input,
  Popover,
  Segmented,
  Spin,
  message,
} from "antd";
import {
  MessageFilled,
  SearchOutlined,
  TeamOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import { useInternalChat } from "../contexts/InternalChatContext";
import { internalChatApi } from "../api/internalChatApi";
import InternalChatPage from "../pages/InternalChatPage";
import "../styles/internal-chat.css";

const searchable = (value) =>
  value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/đ/g, "d");
const recentTime = (value) => {
  const date = new Date(value);
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
};

export default function HeaderInternalChat() {
  const chat = useInternalChat();
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [conversationId, setConversationId] = useState(null);
  const [expanded, setExpanded] = useState(false);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [starting, setStarting] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (location.pathname === "/internal-chat") setConversationId(null);
    else if (location.state?.internalChatConversationId)
      setConversationId(location.state.internalChatConversationId);
  }, [location.key, location.pathname, location.state]);

  const people = useMemo(
    () =>
      chat.colleagues
        .map((person) => ({
          ...person,
          room: chat.conversations.find((room) => room.peer.id === person.id),
        }))
        .filter(
          (person) =>
            searchable(person.full_name).includes(searchable(query.trim())) &&
            (filter === "all" || person.room?.unread_count > 0),
        )
        .sort(
          (a, b) =>
            new Date(b.room?.last_message_at || 0) -
              new Date(a.room?.last_message_at || 0) ||
            a.full_name.localeCompare(b.full_name, "vi"),
        ),
    [chat.colleagues, chat.conversations, query, filter],
  );

  const changeOpen = (value) => {
    setOpen(value);
    if (value) {
      setRefreshing(true);
      setError("");
      chat
        .refresh()
        .catch(() =>
          setError("Chưa tải được đồng nghiệp. Hãy mở lại danh sách."),
        )
        .finally(() => setRefreshing(false));
    }
  };

  const select = async (person) => {
    if (starting) return;
    setStarting(person.id);
    try {
      let room = person.room;
      if (!room) {
        room = await internalChatApi.direct(person.id);
        await chat.refresh();
      }
      setOpen(false);
      setExpanded(false);
      if (location.pathname === "/internal-chat") {
        setConversationId(null);
        navigate(`/internal-chat?conversation=${room.id}`, {
          state: location.state,
        });
      } else setConversationId(room.id);
    } catch (err) {
      message.error(
        err.response?.data?.detail || "Chưa mở được cuộc trò chuyện.",
      );
    } finally {
      setStarting(null);
    }
  };

  if (!chat.eligible) return null;

  return (
    <>
      <Popover
        trigger="click"
        placement="bottomLeft"
        autoAdjustOverflow={{
          adjustX: false,
          adjustY: false,
          shiftX: true,
          shiftY: false,
        }}
        getPopupContainer={() => document.body}
        open={open}
        onOpenChange={changeOpen}
        overlayClassName="header-chat-popover"
        arrow={false}
        content={
          <section
            className="chat-quick-panel"
            aria-label="Đồng nghiệp cùng ban"
          >
            <div className="chat-quick-department">
              <TeamOutlined />
              <span>{user.department_name || "Phòng ban của bạn"}</span>
            </div>
            <div className="chat-quick-tools">
              <Input
                prefix={<SearchOutlined />}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                allowClear
                placeholder="Tìm đồng nghiệp…"
                aria-label="Tìm đồng nghiệp cùng ban"
              />
              <Segmented
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: "Tất cả" },
                  {
                    value: "unread",
                    label: (
                      <span>
                        Chưa đọc
                        {chat.unreadCount > 0 && (
                          <span
                            className="chat-unread-dot"
                            aria-label="Có tin nhắn chưa đọc"
                          />
                        )}
                      </span>
                    ),
                  },
                ]}
              />
            </div>
            <div
              className="chat-quick-list"
              aria-busy={refreshing || !!starting}
            >
              {error && (
                <p className="chat-quick-error" role="alert">
                  {error}
                </p>
              )}
              {!people.length && refreshing ? (
                <div className="chat-documents-loading">
                  <Spin />
                </div>
              ) : (
                people.map((person) => (
                  <button
                    type="button"
                    key={person.id}
                    data-peer-id={person.id}
                    className={`chat-quick-person ${person.room?.unread_count ? "is-unread" : ""}`}
                    disabled={!!starting}
                    onClick={() => select(person)}
                  >
                    <Avatar
                      size={44}
                      src={person.avatar_url}
                      icon={<UserOutlined />}
                    />
                    <span className="chat-quick-person-copy">
                      <strong>{person.full_name}</strong>
                      <span>
                        {person.room?.last_message
                          ? `${person.room.last_message.sender_id === user.user_id ? "Bạn: " : ""}${person.room.last_message.attachments?.length ? "Đã gửi tài liệu" : person.room.last_message.body}`
                          : "Bắt đầu trò chuyện"}
                      </span>
                    </span>
                    <span className="chat-quick-person-meta">
                      {person.room?.last_message_at && (
                        <time>{recentTime(person.room.last_message_at)}</time>
                      )}
                      {starting === person.id ? (
                        <Spin size="small" />
                      ) : (
                        person.room?.unread_count > 0 && (
                          <span
                            className="chat-unread-dot"
                            aria-label="Có tin nhắn chưa đọc"
                          />
                        )
                      )}
                    </span>
                  </button>
                ))
              )}
              {!people.length && !refreshing && !error && (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={
                    query
                      ? "Không tìm thấy đồng nghiệp."
                      : filter === "unread"
                        ? "Bạn đã đọc hết tin nhắn."
                        : "Chưa có đồng nghiệp cùng ban."
                  }
                />
              )}
            </div>
            <div className="chat-quick-footer">
              <span
                className={`chat-connection-dot ${chat.status === "connected" ? "is-connected" : ""}`}
              />
              <span>
                {chat.status === "connected"
                  ? `${chat.colleagues.length} đồng nghiệp cùng ban`
                  : chat.status === "denied"
                    ? "Phiên chat cần kết nối lại"
                    : "Đang kết nối lại…"}
              </span>
            </div>
          </section>
        }
      >
        <Badge
          className="header-chat-anchor"
          dot={chat.unreadCount > 0}
          color="#d9364c"
          offset={[-3, 3]}
        >
          <Button
            type="text"
            className={`header-icon-button header-chat-trigger ${open ? "header-icon-button--active" : ""}`}
            aria-label={
              chat.unreadCount ? "Chat, có tin nhắn chưa đọc" : "Chat"
            }
            aria-haspopup="dialog"
            aria-expanded={open}
          >
            <span>Chat</span>
            <MessageFilled />
          </Button>
        </Badge>
      </Popover>
      <Drawer
        closable={false}
        open={!!conversationId}
        onClose={() => {
          setConversationId(null);
          setExpanded(false);
        }}
        width="var(--internal-chat-width)"
        push={false}
        mask={false}
        rootStyle={{
          top: 64,
          bottom: 0,
          pointerEvents: "none",
          outline: "none",
        }}
        destroyOnHidden
        rootClassName={`internal-chat-overlay ${expanded ? "internal-chat-overlay--expanded" : ""}`}
        className={`internal-chat-drawer ${expanded ? "internal-chat-drawer--expanded" : ""}`}
        styles={{
          wrapper: {
            pointerEvents: "auto",
            top: "var(--internal-chat-inset)",
            right: "var(--internal-chat-inset)",
            bottom: "var(--internal-chat-inset)",
            borderRadius: "var(--internal-chat-radius)",
            boxShadow: "none",
            transition: "transform 0.3s",
          },
          body: { padding: 0, overflow: "hidden" },
        }}
      >
        {conversationId && (
          <InternalChatPage
            key={conversationId}
            embedded
            expanded={expanded}
            conversationId={conversationId}
            onClose={() => {
              setConversationId(null);
              setExpanded(false);
            }}
            onExpand={() => setExpanded((value) => !value)}
            onBack={() => {
              setConversationId(null);
              setExpanded(false);
              changeOpen(true);
            }}
          />
        )}
      </Drawer>
    </>
  );
}
