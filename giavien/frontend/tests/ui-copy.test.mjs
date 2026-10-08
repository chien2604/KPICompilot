import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const userFacingFiles = [
  "index.html",
  "src/components/ChatBox.jsx",
  "src/components/FloatingCopilot.jsx",
  "src/layouts/AppLayout.jsx",
  "src/pages/CopilotChatPage.jsx",
  "src/pages/EmployeeProfilePage.jsx",
  "src/pages/EvidenceAnalysisPage.jsx",
  "src/pages/KpiEvaluationPage.jsx",
  "src/pages/LoginPage.jsx",
];

test("giao diện không còn các nhãn AI cũ", async () => {
  for (const path of userFacingFiles) {
    const source = await readFile(
      new URL(`../${path}`, import.meta.url),
      "utf8",
    );
    assert.doesNotMatch(
      source,
      /AI KPI Copilot|AI Copilot|NHẬN XÉT AI|Cán bộ AI/,
    );
  }
});

test("nhãn chức năng dùng cách gọi tự nhiên", async () => {
  const layout = await readFile(
    new URL("../src/layouts/AppLayout.jsx", import.meta.url),
    "utf8",
  );
  const analysis = await readFile(
    new URL("../src/pages/EvidenceAnalysisPage.jsx", import.meta.url),
    "utf8",
  );

  assert.match(layout, /label: "Đánh giá"/);
  assert.match(layout, /label: "Trợ lý"/);
  assert.match(analysis, />\s*Nhận xét\s*</);
});
