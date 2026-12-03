import assert from "node:assert/strict";
import test from "node:test";
import {
  mergeChatMessages,
  latestSavedMessageId,
  validateChatFiles,
  pruneChatFiles,
} from "../src/utils/internalChat.js";

const saved = (id, client = `uuid-${id}`) => ({
  id,
  sender_id: 1,
  client_message_id: client,
  body: "hello",
  created_at: "2026-10-21T00:00:00Z",
  status: "sent",
});

test("ACK and repeated broadcast replace optimistic rows without duplicates", () => {
  const local = {
    ...saved("local"),
    client_message_id: "uuid-3",
    status: "pending",
  };
  const rows = mergeChatMessages(
    [saved(1), local],
    [saved(3), saved(3), saved(2)],
  );
  assert.deepEqual(
    rows.map((row) => row.id),
    [1, 2, 3],
  );
  assert.equal(rows[2].status, "sent");
});

test("late timeout cannot overwrite a message already saved", () => {
  const rows = mergeChatMessages(
    [saved(3)],
    [{ ...saved("local"), client_message_id: "uuid-3", status: "error" }],
  );
  assert.equal(rows[0].status, "sent");
  assert.equal(rows[0].id, 3);
});

test("reconnect/older pages keep server order and preserve unsent messages", () => {
  const local = { ...saved("local"), status: "error" };
  const rows = mergeChatMessages(
    [saved(50), local],
    [saved(2), saved(49), saved(50), saved(51)],
  );
  assert.deepEqual(
    rows.map((row) => row.id),
    [2, 49, 50, 51, "local"],
  );
  assert.equal(latestSavedMessageId(rows), 51);
  assert.equal(latestSavedMessageId([]), 0);
});

test("identical client IDs from different senders are distinct", () => {
  const rows = mergeChatMessages(
    [saved(1, "same")],
    [{ ...saved(2, "same"), sender_id: 2 }],
  );
  assert.equal(rows.length, 2);
});

test("office attachment selection enforces the combined 100 MB limit and rejects images", () => {
  const file = (name, size) => ({ name, size });
  assert.equal(
    validateChatFiles([
      file("word.DOCX", 60_000_000),
      file("sheet.xlsx", 40_000_000),
    ]),
    "",
  );
  assert.match(
    validateChatFiles([file("a.pdf", 60_000_000), file("b.pdf", 40_000_001)]),
    /100 MB/,
  );
  assert.match(validateChatFiles([file("photo.png", 10)]), /không nhận ảnh/);
  assert.match(validateChatFiles([file("macro.xlsm", 10)]), /Chỉ nhận/);
  assert.match(validateChatFiles([file("empty.txt", 0)]), /rỗng/);
});

test("retention watermark prevents stale history or a late ACK restoring deleted files", () => {
  const old = {
    ...saved(1),
    attachments: [{ id: 5, filename: "old.txt", deleted_at: null }],
  };
  const recent = {
    ...saved(2),
    attachments: [{ id: 8, filename: "new.txt", deleted_at: null }],
  };
  let rows = pruneChatFiles([old, recent], 5);
  rows = pruneChatFiles(mergeChatMessages(rows, [old]), 5);
  assert.ok(rows[0].attachments[0].deleted_at);
  assert.equal(rows[1].attachments[0].deleted_at, null);
  assert.equal(old.attachments[0].deleted_at, null);
});
