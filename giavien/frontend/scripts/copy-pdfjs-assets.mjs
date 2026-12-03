import { cpSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Keep PDF fonts, character maps and image decoders local, including on a LAN.
const root = new URL("../", import.meta.url);
for (const directory of ["cmaps", "standard_fonts", "wasm"]) {
  const destination = new URL(`public/pdfjs/${directory}/`, root);
  mkdirSync(destination, { recursive: true });
  cpSync(
    fileURLToPath(new URL(`node_modules/pdfjs-dist/${directory}/`, root)),
    fileURLToPath(destination),
    { recursive: true },
  );
}
