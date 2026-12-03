import { Button, Input } from "antd";
import {
  ArrowUpOutlined,
  ArrowRightOutlined,
  BookOutlined,
  RobotOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import "../styles/assistant.css";

export default function ChatBox({
  messages = [],
  onSend,
  loading,
  suggestions = [],
  onAction,
  compact = false,
  disabled = false,
}) {
  const [value, setValue] = useState("");
  const scrollRef = useRef(null);
  const sending = useRef(false);

  useEffect(() => {
    const container = scrollRef.current;
    if (container)
      container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  const submit = async (suggestion) => {
    const question = (suggestion ?? value).trim();
    if (!question || loading || disabled || sending.current) return;
    sending.current = true;
    setValue("");
    try {
      const success = await onSend(question);
      if (success === false) setValue(question);
    } finally {
      sending.current = false;
    }
  };

  return (
    <div
      className={`assistant-thread ${compact ? "assistant-thread--compact" : ""}`}
    >
      <div
        className="assistant-thread__messages"
        ref={scrollRef}
        role="log"
        aria-label="Nội dung hội thoại"
        aria-busy={loading}
      >
        {!messages.length && (
          <div className="assistant-thread__welcome">
            <span className="assistant-thread__welcome-icon">
              <RobotOutlined />
            </span>
            <span className="assistant-thread__eyebrow">TRỢ LÝ CÔNG VIỆC</span>
            <h2>Hôm nay bạn cần hỗ trợ gì?</h2>
            <p>
              Tra cứu KPI, theo dõi nhiệm vụ và chuẩn bị nội dung điều hành.
            </p>
            <div className="assistant-thread__suggestions">
              {suggestions.map((suggestion, index) => (
                <button
                  key={suggestion}
                  type="button"
                  disabled={loading || disabled}
                  onClick={() => submit(suggestion)}
                >
                  <span className="assistant-thread__suggestion-number">
                    0{index + 1}
                  </span>
                  <span>{suggestion}</span>
                  <ArrowRightOutlined />
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((msg, index) => (
          <div
            key={msg.message_id ?? msg.id ?? index}
            className={`assistant-thread__message assistant-thread__message--${msg.role} ${msg.isError ? "assistant-thread__message--error" : ""}`}
          >
            <span className="assistant-thread__avatar">
              {msg.role === "user" ? <UserOutlined /> : <RobotOutlined />}
            </span>
            <div className="assistant-thread__message-body">
              <span className="assistant-thread__author">
                {msg.isError
                  ? "Chưa gửi thành công"
                  : msg.role === "user"
                    ? "Bạn"
                    : "Trợ lý công việc"}
              </span>
              <div
                className="assistant-thread__bubble"
                role={msg.isError ? "alert" : undefined}
              >
                <div className="ai-markdown-container">
                  <ReactMarkdown
                    components={{
                      a: ({ node, ...props }) => (
                        <a {...props} target="_blank" rel="noreferrer" />
                      ),
                    }}
                  >
                    {msg.content || ""}
                  </ReactMarkdown>
                </div>
                {!!msg.metadata_json?.sources?.some(
                  (source) => source?.title,
                ) && (
                  <div className="assistant-thread__sources">
                    <strong>
                      <BookOutlined /> Nguồn tham khảo
                    </strong>
                    {msg.metadata_json.sources
                      .filter((source) => source?.title)
                      .slice(0, 4)
                      .map((source, sourceIndex) => (
                        <span key={source.key ?? sourceIndex}>
                          {source.title}
                          {source.metadata?.page
                            ? ` · Trang ${source.metadata.page}`
                            : ""}
                        </span>
                      ))}
                  </div>
                )}
                {msg.metadata_json?.action === "CREATE_TASK_FORM" && (
                  <Button onClick={() => onAction?.(msg)}>
                    Điền biểu mẫu giao nhiệm vụ
                  </Button>
                )}
              </div>
            </div>
          </div>
        ))}
        {loading && (
          <div
            className="assistant-thread__message assistant-thread__message--assistant"
            role="status"
          >
            <span className="assistant-thread__avatar">
              <RobotOutlined />
            </span>
            <div className="assistant-thread__pending">
              <span className="assistant-thread__dots">
                <i />
                <i />
                <i />
              </span>{" "}
              Đang xử lý yêu cầu…
            </div>
          </div>
        )}
      </div>
      <div className="assistant-thread__composer">
        <div className="assistant-thread__input-row">
          <Input.TextArea
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder="Nhập câu hỏi hoặc yêu cầu của bạn…"
            aria-label="Câu hỏi cho trợ lý"
            autoSize={{ minRows: compact ? 1 : 2, maxRows: 5 }}
            disabled={loading || disabled}
          />
          <Button
            type="primary"
            icon={<ArrowUpOutlined />}
            aria-label="Gửi tin nhắn"
            title="Gửi tin nhắn"
            onClick={() => submit()}
            loading={loading}
            disabled={!value.trim() || disabled}
          />
        </div>
        <div className="assistant-thread__composer-note">
          <span>Enter để gửi · Shift + Enter xuống dòng</span>
          {!compact && <span>Đối chiếu nguồn trước khi sử dụng kết quả</span>}
        </div>
      </div>
    </div>
  );
}
