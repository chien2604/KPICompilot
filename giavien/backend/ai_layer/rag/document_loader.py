from pathlib import Path


class DocumentLoader:
    """Đóng gói chức năng truy xuất và xử lý dữ liệu phục vụ hệ thống RAG."""

    def extract_text(self, file_path: str) -> str:
        """Trích xuất nội dung cần thiết từ nguồn dữ liệu."""

        path = Path(file_path)
        suffix = path.suffix.lower()
        try:
            if suffix in {".txt", ".md", ".csv"}:
                text = path.read_text(encoding="utf-8", errors="ignore")
            elif suffix == ".pdf":
                text = self._extract_pdf(path)
            elif suffix == ".docx":
                text = self._extract_docx(path)
            elif suffix in {".xlsx", ".xls"}:
                text = self._extract_excel(path)
            else:
                # Không đọc trực tiếp file nhị phân chưa hỗ trợ thành text
                text = f"Đã upload file {path.name} định dạng {suffix} chưa được hỗ trợ trích xuất toàn văn."
        except Exception as error:
            text = f"Không đọc được nội dung file {path.name}: {error}"

        # Bắt buộc: Loại bỏ ký tự null (\x00) vì PostgreSQL không chấp nhận ký tự này trong trường TEXT
        return text.replace("\x00", "")

    def _extract_excel(self, path: Path) -> str:
        """Trích xuất nội dung nội bộ cần thiết."""

        if path.suffix.lower() == ".xls":
            import xlrd

            workbook = xlrd.open_workbook(str(path))
            text_parts: list[str] = []
            for worksheet in workbook.sheets():
                text_parts.append(f"--- Sheet: {worksheet.name} ---")
                for row_index in range(worksheet.nrows):
                    row_values = [
                        str(worksheet.cell_value(row_index, column_index))
                        for column_index in range(worksheet.ncols)
                    ]
                    text_parts.append("\t".join(row_values))
            return "\n".join(text_parts)

        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        text_parts = []
        for worksheet in workbook.worksheets:
            text_parts.append(f"--- Sheet: {worksheet.title} ---")
            for row in worksheet.iter_rows(values_only=True):
                text_parts.append(
                    "\t".join("" if value is None else str(value) for value in row)
                )
        workbook.close()
        return "\n".join(text_parts)

    def _extract_pdf(self, path: Path) -> str:
        """Trích xuất nội dung nội bộ cần thiết."""

        from pypdf import PdfReader
        from services.ocr_client import ocr_document

        reader = PdfReader(str(path))
        page_texts = [page.extract_text() or "" for page in reader.pages]
        if any(not text.strip() for text in page_texts):
            ocr_pages = ocr_document(path.read_bytes(), path.name)
            page_texts = [
                text if text.strip() else ocr_pages.get(index, "")
                for index, text in enumerate(page_texts, start=1)
            ]
        if any(not text.strip() for text in page_texts):
            raise ValueError(f"OCR chưa đọc đủ trang của {path.name}.")
        return "\n\n".join(
            f"--- Trang {index} ---\n{text}"
            for index, text in enumerate(page_texts, start=1) if text.strip()
        )

    def _extract_docx(self, path: Path) -> str:
        """Trích xuất nội dung nội bộ cần thiết."""

        from docx import Document

        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            paragraphs.extend(
                " | ".join(cell.text for cell in row.cells)
                for row in table.rows
            )
        return "\n".join(paragraphs)
