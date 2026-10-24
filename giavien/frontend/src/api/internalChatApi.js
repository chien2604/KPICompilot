import { apiClient } from "./client";

export const internalChatApi = {
  colleagues: () =>
    apiClient.get("/internal-chat/colleagues").then((r) => r.data),
  conversations: () =>
    apiClient.get("/internal-chat/conversations").then((r) => r.data),
  direct: (targetUserId) =>
    apiClient
      .post("/internal-chat/direct", { target_user_id: targetUserId })
      .then((r) => r.data),
  history: (id, params = {}) =>
    apiClient
      .get(`/internal-chat/conversations/${id}/messages`, { params })
      .then((r) => r.data),
  files: (id, params = {}, signal) =>
    apiClient
      .get(`/internal-chat/conversations/${id}/attachments`, { params, signal })
      .then((r) => r.data),
  read: (id, messageId) =>
    apiClient.post(`/internal-chat/conversations/${id}/read`, {
      last_read_message_id: messageId,
    }),
  upload: (id, files, clientId, body, options = {}) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    form.append("client_message_id", clientId);
    form.append("body", body || "");
    return apiClient
      .post(`/internal-chat/conversations/${id}/attachments`, form, options)
      .then((r) => r.data);
  },
  preview: (id, sheet = 0, signal) =>
    apiClient
      .get(`/internal-chat/attachments/${id}/preview`, {
        params: { sheet },
        signal,
        responseType: "blob",
      })
      .then(async (r) =>
        r.headers["content-type"]?.includes("application/pdf")
          ? { kind: "pdf", blob: r.data }
          : JSON.parse(await r.data.text()),
      ),
  download: (id, signal) =>
    apiClient
      .get(`/internal-chat/attachments/${id}/download`, {
        responseType: "blob",
        signal,
      })
      .then((r) => r.data),
};
