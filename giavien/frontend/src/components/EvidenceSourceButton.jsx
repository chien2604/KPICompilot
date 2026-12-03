import { DownloadOutlined, LinkOutlined } from "@ant-design/icons";
import { Button, message } from "antd";
import { useState } from "react";
import { evidenceApi } from "../api/evidenceApi";
import { getEvidenceSourceUrl } from "../utils/evidenceSources";

export default function EvidenceSourceButton({ evidence, type, original = false }) {
  const [loading, setLoading] = useState(false);
  const sourceUrl = getEvidenceSourceUrl(evidence);
  if (!evidence) return null;
  if (evidence.source_type === "EXTERNAL_LINK") {
    return sourceUrl ? (
      <Button type={type} icon={<LinkOutlined />} href={sourceUrl} target="_blank" rel="noopener noreferrer">
        {original ? "Mở liên kết gốc" : "Mở liên kết"}
      </Button>
    ) : null;
  }
  const download = async () => {
    setLoading(true);
    try {
      const blob = await evidenceApi.download(evidence.evidence_id ?? evidence.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = evidence.file_name || "minh-chung";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) {
      let detail;
      try {
        detail = JSON.parse(await error.response.data.text()).detail;
      } catch { /* Use the fallback when the server cannot return a message. */ }
      message.error(typeof detail === "string" ? detail : "Không thể tải tệp minh chứng gốc. Vui lòng thử lại.");
    } finally {
      setLoading(false);
    }
  };
  return <Button type={type} icon={<DownloadOutlined />} loading={loading} onClick={download}>Tải tệp gốc</Button>;
}
