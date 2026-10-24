import { useEffect, useRef, useState } from "react";
import { Alert, Button, Drawer, Empty, Input, Select, Spin } from "antd";
import { FileSearchOutlined, SearchOutlined } from "@ant-design/icons";
import { internalChatApi } from "../api/internalChatApi";
import { ChatAttachment } from "./InternalChatFiles";
import { useInternalChat } from "../contexts/InternalChatContext";
import { useAuth } from "../contexts/AuthContext";

export default function ChatSharedDocuments({ room, open, onClose }) {
  const chat = useInternalChat();
  const { user } = useAuth();
  const [query, setQuery] = useState("");
  const [type, setType] = useState("all");
  const [files, setFiles] = useState([]);
  const [cursor, setCursor] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const version = useRef(0);
  const request = useRef(null);
  const latestAttachment = (chat.messages[room.id] || [])
    .flatMap((row) => row.attachments || [])
    .reduce((id, file) => Math.max(id, file.id), 0);
  const watermark = room.attachments_pruned_through_id || 0;

  useEffect(() => {
    const current = ++version.current;
    request.current?.abort();
    if (!open) return;
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    setFiles([]);
    setCursor(null);
    const timer = setTimeout(
      async () => {
        try {
          const result = await internalChatApi.files(
            room.id,
            { q: query, file_type: type === "all" ? undefined : type },
            controller.signal,
          );
          if (current !== version.current || controller.signal.aborted) return;
          setFiles(result.files);
          setCursor(result.next_before_id);
        } catch (err) {
          if (!controller.signal.aborted && current === version.current)
            setError(
              err.response?.data?.detail || "Chưa tải được danh sách tài liệu.",
            );
        } finally {
          if (!controller.signal.aborted && current === version.current)
            setLoading(false);
        }
      },
      query ? 300 : 0,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
      request.current?.abort();
    };
  }, [
    open,
    room.id,
    query,
    type,
    latestAttachment,
    watermark,
    reload,
    chat.status,
  ]);

  const more = async () => {
    if (!cursor || loading) return;
    const current = version.current;
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    try {
      const result = await internalChatApi.files(
        room.id,
        {
          q: query,
          file_type: type === "all" ? undefined : type,
          before_id: cursor,
        },
        controller.signal,
      );
      if (current !== version.current || controller.signal.aborted) return;
      setFiles((old) => [
        ...old,
        ...result.files.filter(
          (file) => !old.some((existing) => existing.id === file.id),
        ),
      ]);
      setCursor(result.next_before_id);
    } catch (err) {
      if (!controller.signal.aborted && current === version.current)
        setError(
          err.response?.data?.detail || "Chưa tải được danh sách tài liệu.",
        );
    } finally {
      if (!controller.signal.aborted && current === version.current)
        setLoading(false);
    }
  };

  return (
    <Drawer
      title={
        <span>
          <FileSearchOutlined /> Tài liệu đã chia sẻ
        </span>
      }
      open={open}
      onClose={onClose}
      width="100%"
      push={false}
      getContainer={false}
      rootStyle={{ position: "absolute" }}
      rootClassName="chat-documents-drawer"
      styles={{ body: { padding: 0 } }}
    >
      <div className="chat-documents-intro">
        <p>
          Tài liệu giữa bạn và <strong>{room.peer.full_name}</strong>
        </p>
        <Input
          prefix={<SearchOutlined />}
          value={query}
          maxLength={160}
          onChange={(event) => setQuery(event.target.value)}
          allowClear
          placeholder="Tìm theo tên tài liệu…"
          aria-label="Tìm tài liệu đã chia sẻ"
        />
        <div className="chat-documents-filters">
          <Select
            value={type}
            onChange={setType}
            aria-label="Lọc loại tài liệu"
            options={[
              { value: "all", label: "Tất cả định dạng" },
              ...["pdf", "docx", "xlsx", "pptx", "txt", "csv"].map((value) => ({
                value,
                label: value.toUpperCase(),
              })),
            ]}
          />
        </div>
      </div>
      <div className="chat-documents-list" aria-busy={loading}>
        {error && (
          <Alert
            type="warning"
            showIcon
            message={error}
            action={
              <Button size="small" onClick={() => setReload((old) => old + 1)}>
                Thử lại
              </Button>
            }
          />
        )}
        {files
          .filter((file) => file.id > watermark)
          .map((file) => (
            <article className="chat-document-item" key={file.id}>
              <ChatAttachment file={file} />
              <div className="chat-document-meta">
                <span>
                  {file.sender_id === user.user_id ? "Bạn" : file.sender_name}
                </span>
                <time dateTime={file.created_at}>
                  {new Date(file.created_at).toLocaleDateString("vi-VN")}
                </time>
              </div>
            </article>
          ))}
        {loading && (
          <div className="chat-documents-loading">
            <Spin />
          </div>
        )}
        {!loading && !error && !files.length && (
          <Empty
            image={<FileSearchOutlined />}
            description={
              query || type !== "all"
                ? "Không tìm thấy tài liệu phù hợp."
                : "Tài liệu hai bạn gửi sẽ xuất hiện ở đây."
            }
          />
        )}
        {cursor && (
          <Button block onClick={more} loading={loading}>
            Xem thêm tài liệu
          </Button>
        )}
      </div>
    </Drawer>
  );
}
