import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { useAuth } from "./AuthContext";
import { internalChatApi as api } from "../api/internalChatApi";
import {
  chatWebSocketUrl,
  latestSavedMessageId,
  mergeChatMessages,
  newChatMessageId,
  pruneChatFiles,
} from "../utils/internalChat";

const Context = createContext(null);

export function InternalChatProvider({ children }) {
  const { user, loading: authLoading } = useAuth();
  const eligible =
    !authLoading &&
    !!user &&
    !user.is_admin &&
    user.role === "user" &&
    !!user.department_id;
  const [status, setStatus] = useState("offline");
  const [error, setError] = useState("");
  const [conversations, setConversations] = useState([]);
  const [colleagues, setColleagues] = useState([]);
  const [messages, setMessages] = useState({});
  const [hasMore, setHasMore] = useState({});
  const [typing, setTyping] = useState({});
  const socket = useRef(null);
  const cache = useRef({});
  const loaded = useRef(new Set());
  const replayCursors = useRef(new Map());
  const pending = useRef(new Map());
  const ackTimers = useRef(new Map());
  const active = useRef(null);
  const ready = useRef(false);
  const refreshTimer = useRef(null);
  const generation = useRef(0);
  const fileWatermarks = useRef({});

  const merge = useCallback((id, rows) => {
    cache.current = {
      ...cache.current,
      [id]: pruneChatFiles(
        mergeChatMessages(cache.current[id] || [], rows),
        fileWatermarks.current[id],
      ),
    };
    setMessages(cache.current);
  }, []);

  const pruneFiles = useCallback((id, throughId) => {
    if (!throughId || throughId <= (fileWatermarks.current[id] || 0)) return;
    fileWatermarks.current[id] = throughId;
    cache.current = {
      ...cache.current,
      [id]: pruneChatFiles(cache.current[id] || [], throughId),
    };
    setMessages(cache.current);
  }, []);

  const transmit = useCallback((event) => {
    if (!ready.current || socket.current?.readyState !== WebSocket.OPEN)
      return false;
    socket.current.send(JSON.stringify(event));
    return true;
  }, []);

  const refresh = useCallback(async () => {
    const current = generation.current;
    const [rooms, people] = await Promise.all([
      api.conversations(),
      api.colleagues(),
    ]);
    if (current !== generation.current) return;
    rooms.forEach((room) =>
      pruneFiles(room.id, room.attachments_pruned_through_id),
    );
    setConversations(rooms);
    setColleagues(people);
    const permitted = new Set(rooms.map((room) => room.id));
    cache.current = Object.fromEntries(
      Object.entries(cache.current).filter(([id]) => permitted.has(Number(id))),
    );
    setMessages(cache.current);
    for (const id of loaded.current)
      if (!permitted.has(id)) loaded.current.delete(id);
  }, [pruneFiles]);

  const failed = useCallback(
    (clientId) => {
      const item = pending.current.get(clientId);
      if (item) merge(item.conversation_id, [{ ...item, status: "error" }]);
    },
    [merge],
  );

  const sendPending = useCallback(
    (item) => {
      if (
        !transmit({
          type: "message.send",
          conversation_id: item.conversation_id,
          client_message_id: item.client_message_id,
          body: item.body,
        })
      )
        return false;
      clearTimeout(ackTimers.current.get(item.client_message_id));
      merge(item.conversation_id, [{ ...item, status: "pending" }]);
      ackTimers.current.set(
        item.client_message_id,
        setTimeout(() => failed(item.client_message_id), 12000),
      );
      return true;
    },
    [failed, merge, transmit],
  );

  useEffect(() => {
    generation.current += 1;
    const current = generation.current;
    setConversations([]);
    setColleagues([]);
    setMessages({});
    setHasMore({});
    setTyping({});
    setError("");
    cache.current = {};
    loaded.current.clear();
    replayCursors.current.clear();
    fileWatermarks.current = {};
    pending.current.clear();
    active.current = null;
    if (!eligible) {
      setStatus("unavailable");
      return;
    }
    let disposed = false;
    let denied = false;
    let attempt = 0;
    let reconnectTimer;
    let heartbeatTimer;
    let watchdogTimer;
    let lastHeartbeat = Date.now();
    const isCurrent = () => !disposed && current === generation.current;
    const scheduleRefresh = () => {
      clearTimeout(refreshTimer.current);
      refreshTimer.current = setTimeout(() => refresh().catch(() => {}), 150);
    };
    const onSaved = (message) => {
      if (message.sender_id === user.user_id) {
        clearTimeout(ackTimers.current.get(message.client_message_id));
        ackTimers.current.delete(message.client_message_id);
        pending.current.delete(message.client_message_id);
      }
      merge(message.conversation_id, [{ ...message, status: "sent" }]);
      scheduleRefresh();
    };
    const synchronize = async (ws) => {
      const connected = () =>
        isCurrent() && socket.current === ws && ready.current;
      // Freeze cursors before live broadcasts/retries can advance the cache.
      const cursors = [...loaded.current].map((id) => [
        id,
        replayCursors.current.get(id) ??
          latestSavedMessageId(cache.current[id]),
      ]);
      for (const [id, cursor] of cursors) replayCursors.current.set(id, cursor);
      await refresh();
      if (!connected()) return;
      for (const [id, cursor] of cursors) {
        if (!loaded.current.has(id)) {
          replayCursors.current.delete(id);
          continue;
        }
        let after = cursor;
        let more = true;
        while (more && connected()) {
          const result = await api.history(id, { after_id: after, limit: 100 });
          if (!connected()) return;
          merge(
            id,
            result.messages.map((row) => ({ ...row, status: "sent" })),
          );
          after = latestSavedMessageId(result.messages);
          more = result.has_more && after > 0;
        }
        if (connected()) replayCursors.current.delete(id);
      }
    };
    const connect = () => {
      if (!isCurrent() || denied) return;
      setStatus("connecting");
      const ws = new WebSocket(chatWebSocketUrl());
      socket.current = ws;
      ws.onopen = () => {
        if (!isCurrent()) {
          ws.close();
          return;
        }
        ws.send(
          JSON.stringify({
            type: "auth",
            token: localStorage.getItem("kpi_access_token"),
          }),
        );
      };
      ws.onmessage = ({ data }) => {
        if (!isCurrent()) return;
        let event;
        try {
          event = JSON.parse(data);
        } catch {
          return;
        }
        if (event.type === "auth.ok") {
          ready.current = true;
          attempt = 0;
          setStatus("connected");
          setError("");
          lastHeartbeat = Date.now();
          if (active.current)
            transmit({ type: "subscribe", conversation_id: active.current });
          synchronize(ws).catch((err) => {
            if (isCurrent())
              setError(
                err.response?.data?.detail ||
                  "Chưa đồng bộ được lịch sử. Hãy mở lại cuộc trò chuyện.",
              );
          });
          for (const item of pending.current.values())
            if (item.autoRetry !== false) sendPending(item);
          clearInterval(heartbeatTimer);
          heartbeatTimer = setInterval(
            () => transmit({ type: "heartbeat" }),
            15000,
          );
        } else if (event.type === "heartbeat") {
          lastHeartbeat = Date.now();
        } else if (
          event.type === "message.ack" ||
          event.type === "message.new"
        ) {
          onSaved(event.message);
          setTyping((old) => ({
            ...old,
            [event.message.conversation_id]: null,
          }));
        } else if (event.type === "attachments.pruned") {
          pruneFiles(event.conversation_id, event.through_id);
          scheduleRefresh();
        } else if (event.type === "typing") {
          setTyping((old) => ({
            ...old,
            [event.conversation_id]: event.is_typing
              ? {
                  name: event.display_name,
                  expires: Date.now() + event.expires_in_ms,
                }
              : null,
          }));
        } else if (event.type === "access.revoked") {
          if (!event.conversation_id) {
            denied = true;
            ready.current = false;
            setStatus("denied");
            setError(
              "Quyền chat hoặc phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.",
            );
            cache.current = {};
            setMessages({});
            setConversations([]);
            setColleagues([]);
            setTyping({});
            pending.current.clear();
            ws.close();
          } else {
            const id = event.conversation_id;
            delete cache.current[id];
            loaded.current.delete(id);
            setMessages({ ...cache.current });
            setConversations((old) => old.filter((room) => room.id !== id));
            setTyping((old) => ({ ...old, [id]: null }));
            for (const [key, item] of pending.current)
              if (item.conversation_id === id) pending.current.delete(key);
            setError("Quyền truy cập cuộc trò chuyện đã thay đổi.");
            if (active.current === id) active.current = null;
            scheduleRefresh();
          }
        } else if (event.type === "error") {
          if (event.client_message_id) {
            const item = pending.current.get(event.client_message_id);
            if (item) item.autoRetry = false;
            clearTimeout(ackTimers.current.get(event.client_message_id));
            failed(event.client_message_id);
          }
          setError(event.message || "Không thể thực hiện thao tác chat.");
        }
      };
      ws.onclose = (event) => {
        if (!isCurrent()) return;
        for (const id of loaded.current) {
          if (!replayCursors.current.has(id))
            replayCursors.current.set(
              id,
              latestSavedMessageId(cache.current[id]),
            );
        }
        ready.current = false;
        clearInterval(heartbeatTimer);
        setTyping({});
        for (const id of pending.current.keys()) failed(id);
        if (event.code === 1008) {
          denied = true;
          setStatus("denied");
          setError(
            "Phiên hoặc quyền chat không hợp lệ, hoặc đã mở quá nhiều tab. Vui lòng tải lại trang.",
          );
        }
        if (denied) return;
        setStatus("offline");
        reconnectTimer = setTimeout(
          connect,
          Math.min(30000, 1000 * 2 ** attempt++) * (0.8 + Math.random() * 0.4),
        );
      };
      ws.onerror = () => ws.close();
    };
    connect();
    watchdogTimer = setInterval(() => {
      if (ready.current && Date.now() - lastHeartbeat > 45000)
        socket.current?.close();
      setTyping((old) => {
        const valid = Object.entries(old).filter(
          ([, value]) => value && value.expires > Date.now(),
        );
        return valid.length === Object.keys(old).length
          ? old
          : Object.fromEntries(valid);
      });
    }, 1000);
    const wake = () => {
      if (ready.current) transmit({ type: "heartbeat" });
    };
    window.addEventListener("online", wake);
    return () => {
      disposed = true;
      generation.current += 1;
      ready.current = false;
      clearTimeout(reconnectTimer);
      clearTimeout(refreshTimer.current);
      clearInterval(heartbeatTimer);
      clearInterval(watchdogTimer);
      for (const timer of ackTimers.current.values()) clearTimeout(timer);
      ackTimers.current.clear();
      window.removeEventListener("online", wake);
      socket.current?.close();
    };
  }, [
    eligible,
    user?.user_id,
    user?.department_id,
    failed,
    merge,
    refresh,
    sendPending,
    transmit,
    pruneFiles,
  ]);

  const openConversation = useCallback(
    async (id) => {
      if (active.current && active.current !== id) {
        transmit({ type: "typing.stop", conversation_id: active.current });
        transmit({ type: "unsubscribe", conversation_id: active.current });
      }
      active.current = id;
      if (!id) return;
      transmit({ type: "subscribe", conversation_id: id });
      const current = generation.current;
      const result = await api.history(id);
      if (current !== generation.current) return;
      merge(
        id,
        result.messages.map((row) => ({ ...row, status: "sent" })),
      );
      loaded.current.add(id);
      setHasMore((old) => ({ ...old, [id]: result.has_more }));
    },
    [merge, transmit],
  );

  const loadOlder = async (id) => {
    const saved = (cache.current[id] || []).filter(
      (row) => typeof row.id === "number",
    );
    if (!saved.length) return;
    const current = generation.current;
    const result = await api.history(id, { before_id: saved[0].id });
    if (current !== generation.current) return;
    merge(
      id,
      result.messages.map((row) => ({ ...row, status: "sent" })),
    );
    setHasMore((old) => ({ ...old, [id]: result.has_more }));
  };

  const send = (id, body) => {
    if (!ready.current) return false;
    const clientId = newChatMessageId();
    const item = {
      id: `local-${clientId}`,
      conversation_id: id,
      client_message_id: clientId,
      sender_id: user.user_id,
      body: body.trim(),
      created_at: new Date().toISOString(),
      status: "pending",
    };
    pending.current.set(clientId, item);
    sendPending(item);
    return true;
  };

  const retry = (clientId) => {
    const item = pending.current.get(clientId);
    if (item) {
      item.autoRetry = true;
      sendPending(item);
    }
  };

  const markRead = async (id, messageId) => {
    await api.read(id, messageId);
    setConversations((old) =>
      old.map((room) => (room.id === id ? { ...room, unread_count: 0 } : room)),
    );
  };

  return (
    <Context.Provider
      value={{
        eligible,
        status,
        error,
        conversations,
        colleagues,
        messages,
        hasMore,
        typing,
        refresh,
        openConversation,
        loadOlder,
        send,
        retry,
        markRead,
        transmit,
        acceptUpload: (result) => {
          const id = result.message.conversation_id;
          pruneFiles(id, result.removed_through_id);
          merge(id, [{ ...result.message, status: "sent" }]);
          refresh().catch(() => {});
        },
        unreadCount: conversations.filter((room) => room.unread_count > 0)
          .length,
      }}
    >
      {children}
    </Context.Provider>
  );
}

export const useInternalChat = () => useContext(Context);
