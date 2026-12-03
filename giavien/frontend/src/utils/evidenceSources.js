export function getEvidenceSourceUrl(evidence) {
  if (evidence?.source_type !== "EXTERNAL_LINK") return null;
  try {
    const url = new URL(evidence.source_url || evidence.file_path);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}
