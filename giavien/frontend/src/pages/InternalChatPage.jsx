import {
  Alert,
  Avatar,
  Badge,
  Button,
  Empty,
  Input,
  Select,
  Spin,
  Tooltip,
  Typography,
  message as toast,
} from "antd";
import {
  ArrowLeftOutlined,
  CloseOutlined,
  ExpandOutlined,
  ShrinkOutlined,
  FolderOpenOutlined,
  SendOutlined,
  UserOutlined,
} from "@ant-design/icons";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { internalChatApi } from "../api/internalChatApi";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import ChatSharedDocuments from "../components/ChatSharedDocuments";
import { useAuth } from "../contexts/AuthContext";
import { useInternalChat } from "../contexts/InternalChatContext";
import {
  ChatAttachment,
  ChatFileUpload,
} from "../components/InternalChatFiles";
import "../styles/internal-chat.css";

const time = (value) =>
  new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  }).format(new Date(value));

const connectionLabels = {
  connected: "Đã kết nối",
  connecting: "Đang kết nối…",
  offline: "Mất kết nối · Đang thử lại…",
  denied: "Không có quyền kết nối",
};

export default function InternalChatPage({
  embedded = false,
  expanded = false,
  conversationId = null,
  onBack,
  onClose,
  onExpand,
}) {
  const chat = useInternalChat();
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const requestedId = Number(params.get("conversation")) || null;
  const [activeId, setActiveId] = useState(conversationId || requestedId);
  const [documentsOpen, setDocumentsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [drafts, setDrafts] = useState({});
  const [loading, setLoading] = useState(false);
  const [olderLoading, setOlderLoading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [newMessages, setNewMessages] = useState(false);
  const container = useRef(null);
  const nearBottom = useRef(true);
  const typingStop = useRef(null);
  const typingStart = useRef(null);
  const lastTyping = useRef(0);
  const chatRef = useRef(chat);
  chatRef.current = chat;
  const selected = chat.conversations.find((row) => row.id === activeId);
  const rows = chat.messages[activeId] || [];
  const lastSaved = rows.filter((row) => typeof row.id === "number").at(-1)?.id;
  const lastMessage = rows.at(-1);
  const lastSeen = useRef({});
  const draft = drafts[activeId] || "";
  const isExpanded = !embedded || expanded;

  const minimize = () => {
    const previous = location.state?.internalChatReturnTo;
    const target =
      previous?.pathname && previous.pathname !== "/internal-chat"
        ? previous
        : { pathname: "/copilot" };
    navigate(
      {
        pathname: target.pathname,
        search: target.search || "",
        hash: target.hash || "",
      },
      {
        replace: true,
        state: { ...target.state, internalChatConversationId: activeId },
      },
    );
  };

  useEffect(() => {
    setActiveId(embedded ? conversationId : requestedId);
  }, [conversationId, requestedId, embedded]);

  useEffect(() => {
    setDocumentsOpen(false);
  }, [activeId]);

  const selectConversation = (id) => {
    setActiveId(id);
    if (!embedded)
      setParams(id ? { conversation: String(id) } : {}, {
        replace: true,
        state: location.state,
      });
  };

  const report = (error) =>
    toast.error(
      error.response?.data?.detail || "Không tải được cuộc trò chuyện.",
    );
  const stopTyping = useCallback((id) => {
    clearTimeout(typingStop.current);
    clearTimeout(typingStart.current);
    typingStop.current = null;
    typingStart.current = null;
    lastTyping.current = 0;
    if (id)
      chatRef.current.transmit({ type: "typing.stop", conversation_id: id });
  }, []);

  useEffect(() => {
    nearBottom.current = true;
    setNewMessages(false);
    let cancelled = false;
    if (activeId) {
      setLoading(true);
      chatRef.current
        .openConversation(activeId)
        .catch((err) => {
          if (!cancelled) {
            report(err);
            if ([403, 404].includes(err.response?.status)) setActiveId(null);
          }
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    } else chatRef.current.openConversation(null);
    return () => {
      cancelled = true;
      stopTyping(activeId);
      chatRef.current.openConversation(null);
    };
  }, [activeId, stopTyping]);

  const readVisible = useCallback(() => {
    if (
      !activeId ||
      documentsOpen ||
      !lastSaved ||
      loading ||
      !nearBottom.current ||
      document.hidden ||
      !document.hasFocus()
    )
      return;
    if ((lastSeen.current[activeId] || 0) >= lastSaved) return;
    lastSeen.current[activeId] = lastSaved;
    chatRef.current.markRead(activeId, lastSaved).catch(() => {
      lastSeen.current[activeId] = 0;
    });
  }, [activeId, lastSaved, loading, documentsOpen]);

  useEffect(() => {
    readVisible();
    window.addEventListener("focus", readVisible);
    document.addEventListener("visibilitychange", readVisible);
    return () => {
      window.removeEventListener("focus", readVisible);
      document.removeEventListener("visibilitychange", readVisible);
    };
  }, [readVisible, chat.status]);

  useLayoutEffect(() => {
    if (!container.current || loading) return;
    if (nearBottom.current || lastMessage?.status === "pending") {
      container.current.scrollTop = container.current.scrollHeight;
      nearBottom.current = true;
      setNewMessages(false);
    } else if (lastMessage) setNewMessages(true);
  }, [activeId, lastMessage?.id, loading]);

  useLayoutEffect(() => {
    if (container.current && nearBottom.current)
      container.current.scrollTop = container.current.scrollHeight;
  }, [expanded]);

  const start = async (targetId) => {
    if (!targetId) return;
    setStarting(true);
    try {
      const room = await internalChatApi.direct(targetId);
      await chat.refresh();
      selectConversation(room.id);
    } catch (err) {
      report(err);
    } finally {
      setStarting(false);
    }
  };

  const changeDraft = (value) => {
    setDrafts((old) => ({ ...old, [activeId]: value }));
    clearTimeout(typingStop.current);
    if (!value.trim()) {
      stopTyping(activeId);
      return;
    }
    if (chat.status !== "connected") return;
    if (Date.now() - lastTyping.current > 2000 && !typingStart.current) {
      typingStart.current = setTimeout(() => {
        chatRef.current.transmit({
          type: "typing.start",
          conversation_id: activeId,
        });
        lastTyping.current = Date.now();
        typingStart.current = null;
      }, 300);
    }
    typingStop.current = setTimeout(() => stopTyping(activeId), 2700);
  };

  const send = () => {
    if (!activeId || !draft.trim() || draft.length > 2000) return;
    if (chat.send(activeId, draft)) {
      stopTyping(activeId);
      nearBottom.current = true;
      setDrafts((old) => ({ ...old, [activeId]: "" }));
    }
  };

  const older = async () => {
    const height = container.current.scrollHeight;
    const top = container.current.scrollTop;
    setOlderLoading(true);
    try {
      await chat.loadOlder(activeId);
      requestAnimationFrame(() => {
        if (container.current)
          container.current.scrollTop =
            top + container.current.scrollHeight - height;
      });
    } catch (err) {
      report(err);
    } finally {
      setOlderLoading(false);
    }
  };

  if (!chat.eligible)
    return (
      <div className="page">
        <Alert
          type="info"
          showIcon
          message={
            user?.is_admin
              ? "Tài khoản quản trị kỹ thuật không có quyền chat nhân sự."
              : "Chưa được phân vào phòng ban."
          }
        />
      </div>
    );

  return (
    <div
      className={`${embedded ? "internal-chat-embedded" : "page"} internal-chat-page`}
    >
      {!embedded && (
        <div className="page-intro">
          <div>
            <Typography.Text>
              Trao đổi riêng với đồng nghiệp trong{" "}
              {user.department_name || "phòng ban của bạn"}.
            </Typography.Text>
          </div>
          <Badge
            status={chat.status === "connected" ? "success" : "warning"}
            text={connectionLabels[chat.status] || "Chưa kết nối"}
          />
        </div>
      )}
      {chat.error && <Alert type="warning" showIcon message={chat.error} />}
      <div
        className={`internal-chat-shell ${selected ? "internal-chat-shell--selected" : ""}`}
      >
        {!embedded && (
          <aside className="internal-chat-sidebar" aria-label="Cuộc trò chuyện">
            <div className="internal-chat-sidebar-top">
              <strong>Cuộc trò chuyện</strong>
              <Select
                showSearch
                allowClear
                value={null}
                placeholder="Nhắn tin cho đồng nghiệp…"
                optionFilterProp="label"
                aria-label="Chọn đồng nghiệp cùng phòng"
                loading={starting}
                disabled={starting || chat.status !== "connected"}
                options={chat.colleagues.map((person) => ({
                  value: person.id,
                  label: person.full_name,
                }))}
                onChange={start}
              />
              <Input.Search
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm cuộc trò chuyện"
                allowClear
              />
            </div>
            <div className="internal-chat-conversations">
              {chat.conversations
                .filter((room) =>
                  room.peer.full_name
                    .toLocaleLowerCase("vi")
                    .includes(search.toLocaleLowerCase("vi")),
                )
                .map((room) => (
                  <button
                    type="button"
                    key={room.id}
                    className={`internal-chat-contact ${activeId === room.id ? "is-active" : ""}`}
                    onClick={() => selectConversation(room.id)}
                    aria-pressed={activeId === room.id}
                  >
                    <Avatar
                      src={room.peer.avatar_url}
                      icon={<UserOutlined />}
                    />
                    <span className="internal-chat-contact-copy">
                      <strong>{room.peer.full_name}</strong>
                      <span>
                        {room.last_message?.body || "Chưa có tin nhắn"}
                      </span>
                      {room.last_message_at && (
                        <small>{time(room.last_message_at)}</small>
                      )}
                    </span>
                    {room.unread_count > 0 && (
                      <span
                        className="chat-unread-dot"
                        aria-label="Có tin nhắn chưa đọc"
                      />
                    )}
                  </button>
                ))}
              {!chat.conversations.length && (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="Chọn đồng nghiệp để bắt đầu trò chuyện."
                />
              )}
            </div>
          </aside>
        )}
        <section
          className="internal-chat-window"
          aria-label="Nội dung cuộc trò chuyện"
        >
          {!selected ? (
            <div className="internal-chat-empty">
              <Empty description="Chọn một cuộc trò chuyện" />
            </div>
          ) : (
            <>
              <header className="internal-chat-header">
                <Button
                  type="text"
                  icon={<ArrowLeftOutlined />}
                  onClick={() =>
                    embedded ? onBack?.() : selectConversation(null)
                  }
                  aria-label="Về danh sách cuộc trò chuyện"
                />
                <Avatar
                  src={selected.peer.avatar_url}
                  icon={<UserOutlined />}
                />
                <div className="internal-chat-peer-copy">
                  <strong>{selected.peer.full_name}</strong>
                </div>
                <Tooltip title="Tài liệu đã chia sẻ">
                  <Button
                    type="text"
                    icon={<FolderOpenOutlined />}
                    className="chat-shared-documents-trigger"
                    onClick={() => setDocumentsOpen(true)}
                    aria-label="Tài liệu đã chia sẻ"
                  ></Button>
                </Tooltip>
                <Tooltip
                  title={
                    isExpanded
                      ? "Thu nhỏ cuộc trò chuyện"
                      : "Mở rộng cuộc trò chuyện"
                  }
                >
                  <Button
                    type="text"
                    icon={isExpanded ? <ShrinkOutlined /> : <ExpandOutlined />}
                    aria-label={
                      isExpanded
                        ? "Thu nhỏ cuộc trò chuyện"
                        : "Mở rộng cuộc trò chuyện"
                    }
                    onClick={embedded ? onExpand : minimize}
                  />
                </Tooltip>
                {embedded && (
                  <>
                    <Tooltip title="Đóng cuộc trò chuyện">
                      <Button
                        type="text"
                        className="chat-close-conversation"
                        icon={<CloseOutlined />}
                        aria-label="Đóng cuộc trò chuyện"
                        onClick={onClose}
                      />
                    </Tooltip>
                  </>
                )}
              </header>
              <div
                className="internal-chat-messages"
                ref={container}
                onScroll={() => {
                  const element = container.current;
                  nearBottom.current =
                    element.scrollHeight -
                      element.scrollTop -
                      element.clientHeight <
                    100;
                  if (nearBottom.current) {
                    setNewMessages(false);
                    readVisible();
                  }
                }}
              >
                {loading ? (
                  <div className="internal-chat-empty">
                    <Spin />
                  </div>
                ) : (
                  <>
                    {chat.hasMore[activeId] && (
                      <div className="internal-chat-history">
                        <Button
                          size="small"
                          loading={olderLoading}
                          onClick={older}
                        >
                          Xem tin cũ hơn
                        </Button>
                      </div>
                    )}
                    {!rows.length && (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description="Chưa có tin nhắn nào."
                      />
                    )}
                    {rows.map((row) => (
                      <div
                        key={row.id}
                        className={`internal-chat-message ${row.sender_id === user.user_id ? "is-mine" : ""}`}
                      >
                        <div className="internal-chat-bubble">
                          {row.body}
                          {(row.attachments || []).map((file) => (
                            <ChatAttachment key={file.id} file={file} />
                          ))}
                        </div>
                        <small>
                          {time(row.created_at)}
                          {row.sender_id === user.user_id &&
                            ` · ${row.status === "pending" ? "Đang gửi…" : row.status === "error" ? "Gửi lỗi" : "Đã gửi"}`}
                        </small>
                        {row.status === "error" && (
                          <Button
                            size="small"
                            type="link"
                            disabled={chat.status !== "connected"}
                            onClick={() => chat.retry(row.client_message_id)}
                          >
                            Thử lại
                          </Button>
                        )}
                      </div>
                    ))}
                  </>
                )}
              </div>
              {newMessages && (
                <Button
                  className="internal-chat-new"
                  onClick={() => {
                    container.current.scrollTop =
                      container.current.scrollHeight;
                    nearBottom.current = true;
                    setNewMessages(false);
                    readVisible();
                  }}
                >
                  Có tin nhắn mới ↓
                </Button>
              )}
              <div className="internal-chat-typing" aria-live="polite">
                {chat.typing[activeId]
                  ? `${chat.typing[activeId].name} đang nhập…`
                  : ""}
              </div>
              <ChatFileUpload
                key={`upload-${activeId}`}
                conversationId={activeId}
                disabled={chat.status !== "connected"}
              >
                <Input.TextArea
                  value={draft}
                  onChange={(e) => changeDraft(e.target.value)}
                  maxLength={2000}
                  autoSize={{ minRows: 1, maxRows: 4 }}
                  aria-label="Nội dung tin nhắn"
                  placeholder="Nhập tin nhắn…"
                  onKeyDown={(event) => {
                    if (
                      event.key === "Enter" &&
                      !event.shiftKey &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();
                      send();
                    }
                  }}
                />
                <Tooltip title="Gửi tin nhắn">
                  <Button
                    type="primary"
                    icon={<SendOutlined />}
                    aria-label="Gửi tin nhắn"
                    onClick={send}
                    disabled={!draft.trim() || chat.status !== "connected"}
                  />
                </Tooltip>
              </ChatFileUpload>
              <ChatSharedDocuments
                key={`documents-${activeId}`}
                room={selected}
                open={documentsOpen}
                onClose={() => setDocumentsOpen(false)}
              />
            </>
          )}
        </section>
      </div>
    </div>
  );
}
