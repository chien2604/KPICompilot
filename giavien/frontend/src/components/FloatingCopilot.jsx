import { useEffect, useRef, useState } from "react";
import {
  CloseOutlined,
  ExpandOutlined,
  RobotOutlined,
} from "@ant-design/icons";
import { Link, useLocation } from "react-router-dom";
import { chatbotApi } from "../api/chatbotApi";
import { conversationApi } from "../api/conversationApi";
import ChatbotTaskModal from "./ChatbotTaskModal";
import ChatBox from "./ChatBox";
import { useAuth } from "../contexts/AuthContext";

const QUICK_QUESTIONS = [
  "Tổng quan KPI tháng này?",
  "Đơn vị nào cần cải thiện?",
  "Có bao nhiêu nhiệm vụ quá hạn?",
  "Hướng dẫn đánh giá KPI?",
];

export default function FloatingCopilot() {
  const { user } = useAuth();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [convId, setConvId] = useState(null);
  const [taskFormOpen, setTaskFormOpen] = useState(false);
  const [pos, setPos] = useState({ right: 24, bottom: 24 });
  const drag = useRef(null);
  const moved = useRef(false);
  const sending = useRef(false);
  const identity = useRef(0);
  const trigger = useRef(null);

  useEffect(() => {
    identity.current += 1;
    setMessages([]);
    setConvId(null);
    setOpen(false);
    setLoading(false);
    setTaskFormOpen(false);
    sending.current = false;
    return () => {
      identity.current += 1;
    };
  }, [user?.user_id]);

  useEffect(() => {
    if (!open) return;
    const escape = (event) => {
      if (event.key === "Escape" && !taskFormOpen) {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("keydown", escape);
    return () => document.removeEventListener("keydown", escape);
  }, [open, taskFormOpen]);

  const send = async (question) => {
    if (sending.current) return false;
    sending.current = true;
    const version = identity.current;
    setLoading(true);
    setMessages((items) => [
      ...items,
      { role: "user", content: question, message_id: `local-${Date.now()}` },
    ]);
    try {
      let cid = convId;
      if (!cid) {
        const conversation = await conversationApi.create({});
        if (version !== identity.current) return;
        cid = conversation.conversation_id;
        setConvId(cid);
      }
      const now = new Date();
      const response = await chatbotApi.send({
        conversation_id: cid,
        message: question,
        month: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`,
        department_id: user?.department_id ?? null,
      });
      if (version !== identity.current) return;
      setMessages((items) => [
        ...items,
        {
          role: "assistant",
          content: response.answer,
          message_id: `reply-${Date.now()}`,
          metadata_json: { sources: response.sources, action: response.action },
        },
      ]);
      if (response.action === "CREATE_TASK_FORM") setTaskFormOpen(true);
      // Keep the received answer visible if the separate history refresh fails.
      try {
        const detail = await conversationApi.get(
          response.conversation_id || cid,
        );
        if (version === identity.current) setMessages(detail.messages || []);
      } catch {
        /* The answer above is already available. */
      }
      return true;
    } catch (error) {
      if (version !== identity.current) return;
      setMessages((items) => [
        ...items,
        {
          role: "assistant",
          isError: true,
          content:
            error.response?.data?.detail ||
            "Không kết nối được trợ lý. Bạn có thể gửi lại câu hỏi bên dưới.",
          message_id: `error-${Date.now()}`,
        },
      ]);
      return false;
    } finally {
      if (version === identity.current) {
        sending.current = false;
        setLoading(false);
      }
    }
  };

  if (location.pathname === "/copilot") return null;

  return (
    <div
      className="floating-copilot assistant-floating"
      style={{
        right: pos.right,
        bottom: pos.bottom,
        "--copilot-right": `${pos.right}px`,
        "--copilot-bottom": `${pos.bottom}px`,
      }}
    >
      {open && (
        <section
          className="assistant-floating__popup"
          role="dialog"
          aria-label="Trợ lý công việc"
        >
          <header className="assistant-floating__header">
            <span className="assistant-floating__brand">
              <RobotOutlined />
              <span>
                <strong>Trợ lý công việc</strong>
                <small>KPI · Nhiệm vụ · Minh chứng</small>
              </span>
            </span>
            <div>
              <Link
                to="/copilot"
                aria-label="Mở trang trợ lý"
                title="Mở trang trợ lý"
              >
                <ExpandOutlined />
              </Link>
              <button
                type="button"
                aria-label="Đóng trợ lý"
                onClick={() => {
                  setOpen(false);
                  trigger.current?.focus();
                }}
              >
                <CloseOutlined />
              </button>
            </div>
          </header>
          <ChatBox
            compact
            messages={messages}
            onSend={send}
            loading={loading}
            disabled={taskFormOpen}
            suggestions={QUICK_QUESTIONS}
            onAction={() => setTaskFormOpen(true)}
          />
        </section>
      )}
      <button
        ref={trigger}
        type="button"
        className={`assistant-floating__trigger ${open ? "is-open" : ""}`}
        aria-label={open ? "Đóng trợ lý công việc" : "Mở trợ lý công việc"}
        aria-expanded={open}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          moved.current = false;
          drag.current = { x: event.clientX, y: event.clientY, ...pos };
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          if (!drag.current) return;
          const dx = drag.current.x - event.clientX;
          const dy = drag.current.y - event.clientY;
          if (Math.abs(dx) + Math.abs(dy) > 5) moved.current = true;
          if (moved.current)
            setPos({
              right: Math.max(
                8,
                Math.min(window.innerWidth - 60, drag.current.right + dx),
              ),
              bottom: Math.max(
                8,
                Math.min(window.innerHeight - 60, drag.current.bottom + dy),
              ),
            });
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
        onPointerCancel={() => {
          drag.current = null;
        }}
        onClick={() => {
          if (!moved.current) setOpen((value) => !value);
          moved.current = false;
        }}
      >
        {open ? <CloseOutlined /> : <RobotOutlined />}
      </button>
      <ChatbotTaskModal
        open={taskFormOpen}
        conversationId={convId}
        onClose={() => setTaskFormOpen(false)}
        onCreated={async () => {
          const detail = await conversationApi.get(convId);
          setMessages(detail.messages || []);
        }}
      />
    </div>
  );
}
