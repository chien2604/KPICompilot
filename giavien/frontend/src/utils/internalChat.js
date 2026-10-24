// ACKs, retries and multiple tabs can deliver a message more than once.
export function mergeChatMessages(existing, incoming) {
  const rows = [...existing];
  for (const message of incoming) {
    const index = rows.findIndex(
      (row) =>
        row.id === message.id ||
        (row.sender_id === message.sender_id &&
          row.client_message_id === message.client_message_id),
    );
    if (index < 0) rows.push(message);
    else if (
      typeof rows[index].id !== "number" ||
      typeof message.id === "number"
    ) {
      rows[index] = { ...rows[index], ...message };
    }
  }
  return rows.sort((a, b) => {
    const aSaved = typeof a.id === "number";
    const bSaved = typeof b.id === "number";
    if (aSaved && bSaved) return a.id - b.id;
    if (aSaved !== bSaved) return aSaved ? -1 : 1;
    return a.created_at.localeCompare(b.created_at);
  });
}

export function latestSavedMessageId(messages = []) {
  return messages.reduce(
    (latest, row) =>
      typeof row.id === "number" ? Math.max(latest, row.id) : latest,
    0,
  );
}

export const CHAT_FILE_ACCEPT = ".pdf,.docx,.xlsx,.pptx,.txt,.csv";
export const CHAT_MAX_UPLOAD_BYTES = 100_000_000;

export function validateChatFiles(files) {
  if (!files.length || files.length > 20)
    return "Chọn từ 1 đến 20 tệp mỗi lần gửi.";
  const allowed = new Set(CHAT_FILE_ACCEPT.split(","));
  for (const file of files) {
    const extension = "." + file.name.split(".").at(-1).toLowerCase();
    if (!allowed.has(extension))
      return "Chỉ nhận PDF, DOCX, XLSX, PPTX, TXT và CSV; không nhận ảnh.";
    if (!file.size) return "Không gửi được tệp rỗng.";
  }
  if (files.reduce((sum, file) => sum + file.size, 0) > CHAT_MAX_UPLOAD_BYTES)
    return "Tổng tệp mỗi lần gửi tối đa 100 MB.";
  return "";
}

export function formatChatFileSize(bytes) {
  if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
  if (bytes >= 1000) return `${(bytes / 1000).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function pruneChatFiles(rows, throughId) {
  if (!throughId) return rows;
  return rows.map((row) => ({
    ...row,
    attachments: (row.attachments || []).map((file) =>
      file.id <= throughId
        ? { ...file, deleted_at: file.deleted_at || "pruned" }
        : file,
    ),
  }));
}

// randomUUID is restricted to secure contexts; HTTP on a LAN IP still needs UUIDs.
export function newChatMessageId() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = [...bytes]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function chatWebSocketUrl() {
  const base = import.meta.env.VITE_INTERNAL_CHAT_WS_URL;
  if (base) return base;
  return `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws/internal-chat`;
}
