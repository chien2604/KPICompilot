import { Alert, Button, InputNumber, Select, Spin } from "antd";
import { LeftOutlined, RightOutlined } from "@ant-design/icons";
import { useEffect, useRef, useState } from "react";
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

GlobalWorkerOptions.workerSrc = workerUrl;

export default function ChatPdfPreview({ blob }) {
  const [document, setDocument] = useState(null);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState("fit");
  const [width, setWidth] = useState(700);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const canvas = useRef(null);
  const viewport = useRef(null);

  useEffect(() => {
    let disposed = false;
    let task;
    setBusy(true);
    setError("");
    setDocument(null);
    setPage(1);
    (async () => {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      if (disposed) return;
      const assets = `${import.meta.env.BASE_URL}pdfjs/`;
      task = getDocument({
        data: bytes,
        isEvalSupported: false,
        cMapUrl: `${assets}cmaps/`,
        cMapPacked: true,
        standardFontDataUrl: `${assets}standard_fonts/`,
        wasmUrl: `${assets}wasm/`,
      });
      const pdf = await task.promise;
      if (!disposed) setDocument(pdf);
    })().catch(() => {
      if (!disposed) {
        setError("Không hiển thị được tài liệu PDF này.");
        setBusy(false);
      }
    });
    return () => {
      disposed = true;
      task?.destroy();
    };
  }, [blob]);

  useEffect(() => {
    if (!viewport.current) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(entry.contentRect.width),
    );
    observer.observe(viewport.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!document || !canvas.current) return;
    let disposed = false;
    let render;
    setBusy(true);
    setError("");
    (async () => {
      const pdfPage = await document.getPage(page);
      if (disposed) return;
      const original = pdfPage.getViewport({ scale: 1 });
      const scale =
        zoom === "fit" ? Math.max(0.1, (width - 32) / original.width) : zoom;
      const view = pdfPage.getViewport({ scale });
      const ratio = Math.min(
        window.devicePixelRatio || 1,
        2,
        Math.sqrt(16_000_000 / (view.width * view.height)),
      );
      const element = canvas.current;
      element.width = Math.max(1, Math.floor(view.width * ratio));
      element.height = Math.max(1, Math.floor(view.height * ratio));
      element.style.width = `${view.width}px`;
      element.style.height = `${view.height}px`;
      render = pdfPage.render({
        canvasContext: element.getContext("2d"),
        viewport: view,
        transform: [ratio, 0, 0, ratio, 0, 0],
      });
      await render.promise;
      if (!disposed) setBusy(false);
    })().catch((reason) => {
      if (!disposed && reason.name !== "RenderingCancelledException") {
        setError("Không vẽ được trang tài liệu này.");
        setBusy(false);
      }
    });
    return () => {
      disposed = true;
      render?.cancel();
    };
  }, [document, page, zoom, width]);

  return (
    <div className="internal-chat-pdf">
      <div className="internal-chat-pdf-toolbar">
        <Button
          icon={<LeftOutlined />}
          aria-label="Trang trước"
          disabled={!document || page <= 1}
          onClick={() => setPage((value) => value - 1)}
        />
        <span>
          Trang{" "}
          <InputNumber
            aria-label="Số trang"
            value={page}
            min={1}
            max={document?.numPages || 1}
            disabled={!document}
            onChange={(value) => {
              if (
                Number.isInteger(value) &&
                value >= 1 &&
                value <= (document?.numPages || 1)
              )
                setPage(value);
            }}
          />{" "}
          / {document?.numPages || "…"}
        </span>
        <Button
          icon={<RightOutlined />}
          aria-label="Trang sau"
          disabled={!document || page >= document.numPages}
          onClick={() => setPage((value) => value + 1)}
        />
        <Select
          aria-label="Thu phóng tài liệu"
          value={zoom}
          onChange={setZoom}
          options={[
            { value: "fit", label: "Vừa chiều rộng" },
            ...[0.5, 0.75, 1, 1.25, 1.5, 2].map((value) => ({
              value,
              label: `${value * 100}%`,
            })),
          ]}
        />
        {busy && <Spin size="small" />}
      </div>
      {error && <Alert type="warning" showIcon message={error} />}
      <div
        className="internal-chat-pdf-viewport"
        ref={viewport}
        aria-busy={busy}
      >
        <canvas ref={canvas} aria-label={`Trang ${page} của tài liệu`} />
      </div>
    </div>
  );
}
