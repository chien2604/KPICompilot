import { apiClient } from "./client";

export const chatbotApi = {
  send: (payload) =>
    apiClient.post("/chatbot/message", payload).then((res) => res.data),
  createTask: (payload) =>
    apiClient.post("/chatbot/tasks", payload).then((res) => res.data),
};
