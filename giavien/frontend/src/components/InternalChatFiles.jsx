import {
  Alert,
  Button,
  Modal,
  Progress,
  Select,
  Spin,
  Tooltip,
  message,
} from "antd";
import {
  CloseOutlined,
  DownloadOutlined,
  EyeOutlined,
  FileTextOutlined,
  FilePdfOutlined,
  FileWordOutlined,
  FileExcelOutlined,
  FilePptOutlined,
  PaperClipOutlined,
  SendOutlined,
} from "@ant-design/icons";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { internalChatApi } from "../api/internalChatApi";
import { useInternalChat } from "../contexts/InternalChatContext";
import {
  CHAT_FILE_ACCEPT,
  formatChatFileSize,
  newChatMessageId,
  validateChatFiles,
} from "../utils/internalChat";

const ChatPdfPreview = lazy(() => import("./ChatPdfPreview"));
const fileIcons = {
  ".pdf": FilePdfOutlined,
  ".docx": FileWordOutlined,
  ".xlsx": FileExcelOutlined,
  ".csv": FileExcelOutlined,
  ".pptx": FilePptOutlined,
};

async function fileError(error) {
  let data = error.response?.data;
  if (data instanceof Blob) {
    try {
      data = JSON.parse(await data.text());
    } catch {
      /* Generic message below. */
    }
  }
  return typeof data?.detail === "string"
    ? data.detail
    : "Chưa thực hiện được thao tác với tệp. Vui lòng thử lại.";
}

export function ChatFileUpload({ conversationId, disabled, children }) {
  const chat = useInternalChat();
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const picker = useRef(null);
  const clientId = useRef(null);
  const request = useRef(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      request.current?.abort();
    };
  }, []);

  const choose = (event) => {
    const selected = [...files, ...Array.from(event.target.files || [])];
    event.target.value = "";
    const error = validateChatFiles(selected);
    if (error) {
      message.error(error);
      return;
    }
    setFiles(selected);
    clientId.current = newChatMessageId();
  };

  const send = async () => {
    if (busy || disabled || !files.length) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setProgress(0);
    try {
      const result = await internalChatApi.upload(
        conversationId,
        files,
        clientId.current || (clientId.current = newChatMessageId()),
        "",
        {
          signal: controller.signal,
          onUploadProgress: (event) => {
            if (mounted.current && event.total)
              setProgress(
                Math.min(100, Math.round((event.loaded / event.total) * 100)),
              );
          },
        },
      );
      if (!mounted.current) return;
      chat.acceptUpload(result);
      setFiles([]);
      clientId.current = null;
    } catch (error) {
      if (mounted.current && !controller.signal.aborted) {
        // A definite conflict needs a new send ID. Network errors keep the UUID
        // so retries can recover a committed upload without duplicating it.
        if (error.response?.status === 409)
          clientId.current = newChatMessageId();
        message.error(await fileError(error));
      }
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  return (
    <div className="internal-chat-upload">
      <input
        ref={picker}
        type="file"
        multiple
        accept={CHAT_FILE_ACCEPT}
        hidden
        onChange={choose}
        aria-label="Chọn tài liệu để gửi"
      />
      {!!files.length && (
        <div className="internal-chat-upload-tray">
          <div className="internal-chat-upload-actions">
            <span>Tệp đính kèm</span>
            <Button
              type="primary"
              size="small"
              icon={<SendOutlined />}
              disabled={disabled}
              loading={busy}
              onClick={send}
            >
              Gửi {files.length} tệp
            </Button>
          </div>
          <ul className="internal-chat-upload-list">
            {files.map((file, index) => (
              <li key={`${index}-${file.name}`}>
                <span>
                  {file.name} · {formatChatFileSize(file.size)}
                </span>
                <Button
                  type="text"
                  size="small"
                  icon={<CloseOutlined />}
                  disabled={busy}
                  aria-label={`Bỏ tệp ${file.name}`}
                  onClick={() => {
                    setFiles((current) =>
                      current.filter((_, i) => i !== index),
                    );
                    clientId.current = newChatMessageId();
                  }}
                />
              </li>
            ))}
          </ul>
        </div>
      )}
      {busy && (
        <div className="internal-chat-upload-progress" role="status">
          <Progress percent={progress} size="small" />
          {progress === 100
            ? "Đang kiểm tra và lưu tài liệu…"
            : "Đang tải tài liệu lên…"}
        </div>
      )}
      <div className="internal-chat-composer">
        <Tooltip title="Đính kèm tài liệu · PDF, DOCX, XLSX, PPTX, TXT, CSV">
          <Button
            type="text"
            className="internal-chat-attach-button"
            icon={<PaperClipOutlined />}
            aria-label="Đính kèm tài liệu"
            disabled={disabled || busy}
            onClick={() => picker.current.click()}
          />
        </Tooltip>
        {children}
      </div>
    </div>
  );
}

export function ChatAttachment({ file }) {
  const FileIcon = fileIcons[file.extension] || FileTextOutlined;
  const [open, setOpen] = useState(false);
  const [sheet, setSheet] = useState(0);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");
  const downloadRequest = useRef(null);

  useEffect(() => () => downloadRequest.current?.abort(), []);

  useEffect(() => {
    if (file.deleted_at) {
      setOpen(false);
      setPreview(null);
      downloadRequest.current?.abort();
      return;
    }
    if (!open) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setPreview(null);
    internalChatApi
      .preview(file.id, sheet, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setPreview(data);
      })
      .catch(async (reason) => {
        if (!controller.signal.aborted) setError(await fileError(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, sheet, file.id, file.deleted_at]);

  const download = async () => {
    if (downloading || file.deleted_at) return;
    const controller = new AbortController();
    downloadRequest.current = controller;
    setDownloading(true);
    try {
      const blob = await internalChatApi.download(file.id, controller.signal);
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = file.filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) {
      if (!controller.signal.aborted) message.error(await fileError(reason));
    } finally {
      if (!controller.signal.aborted) setDownloading(false);
    }
  };

  return (
    <div
      className={`internal-chat-attachment ${file.deleted_at ? "is-deleted" : ""}`}
      data-file-type={file.extension}
    >
      <FileIcon className="internal-chat-file-icon" />
      <div className="internal-chat-file-copy">
        <strong title={file.filename}>{file.filename}</strong>
        <small>
          {formatChatFileSize(file.size_bytes)}
          {file.deleted_at ? " · Tệp đã bị xóa do vượt giới hạn lưu trữ" : ""}
        </small>
      </div>
      {!file.deleted_at && (
        <>
          <Tooltip title="Xem trước">
            <Button
              type="text"
              icon={<EyeOutlined />}
              aria-label={`Xem trước ${file.filename}`}
              onClick={() => {
                setSheet(0);
                setOpen(true);
              }}
            />
          </Tooltip>
          <Tooltip title="Tải xuống">
            <Button
              type="text"
              icon={<DownloadOutlined />}
              loading={downloading}
              aria-label={`Tải xuống ${file.filename}`}
              onClick={download}
            />
          </Tooltip>
        </>
      )}
      <Modal
        title={file.filename}
        zIndex={1300}
        open={open}
        onCancel={() => setOpen(false)}
        width={1200}
        destroyOnClose
        footer={
          <Button
            icon={<DownloadOutlined />}
            loading={downloading}
            onClick={download}
          >
            Tải tệp gốc
          </Button>
        }
      >
        {loading ? (
          <div className="internal-chat-preview-loading">
            <Spin tip="Đang tạo bản xem trước…">
              <div style={{ minHeight: 80 }} />
            </Spin>
          </div>
        ) : error ? (
          <Alert type="warning" showIcon message={error} />
        ) : (
          preview && (
            <>
              {preview.kind === "pdf" ? (
                <Suspense fallback={<Spin />}>
                  <ChatPdfPreview blob={preview.blob} />
                </Suspense>
              ) : (
                <>
                  {!!preview.sheets?.length && (
                    <Select
                      aria-label="Chọn sheet"
                      value={sheet}
                      onChange={setSheet}
                      options={preview.sheets.map((name, index) => ({
                        label: name,
                        value: index,
                      }))}
                      style={{ minWidth: 200, marginBottom: 12 }}
                    />
                  )}
                  <div className="internal-chat-preview">
                    {preview.kind === "table" ? (
                      <table>
                        <tbody>
                          {preview.rows.map((row, i) => (
                            <tr key={i}>
                              <th>{i + 1}</th>
                              {row.map((cell, j) => (
                                <td key={j}>{cell}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    ) : (
                      <pre>
                        {preview.text ||
                          "Không trích xuất được nội dung chữ. Tài liệu có thể là bản scan; hãy tải tệp gốc để xem đầy đủ."}
                      </pre>
                    )}
                  </div>
                  <TypographyNote truncated={preview.truncated} />
                </>
              )}
            </>
          )
        )}
      </Modal>
    </div>
  );
}

function TypographyNote({ truncated }) {
  return (
    <p className="internal-chat-preview-note">
      {truncated ? "Nội dung đã được rút gọn; tải tệp gốc để xem đầy đủ." : ""}
    </p>
  );
}
