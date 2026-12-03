"""Bounded office validation and text previews; no macros, formulas or HTML run.

Preview extraction runs in a separate process with a hard timeout in the caller.
"""

import codecs
import csv
import io
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".csv": "text/csv",
}
OFFICE_PARTS = {
    ".docx": ("word/document.xml", "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "document"),
    ".xlsx": ("xl/workbook.xml", "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "workbook"),
    ".pptx": ("ppt/presentation.xml", "http://schemas.openxmlformats.org/presentationml/2006/main", "presentation"),
}
MAX_XML_BYTES = 32 * 1024 * 1024
MAX_PREVIEW_CHARS = 80_000


def xml_bytes(archive, name):
    member = archive.getinfo(name)
    if member.file_size > MAX_XML_BYTES:
        raise ValueError("Phần nội dung quá lớn để xem trước.")
    data = archive.read(name)
    # Office XML has no reason to contain a DTD or entity declarations.
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper() or b"\x00" in data:
        raise ValueError("XML không được hỗ trợ.")
    return data


def text_encoding(path):
    with open(path, "rb") as source:
        head = source.read(4)
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    return "utf-8-sig"


def validate_document(path, extension):
    if extension not in TYPES:
        raise ValueError("Chỉ nhận PDF, DOCX, XLSX, PPTX, TXT và CSV.")
    if extension in (".txt", ".csv"):
        with open(path, encoding=text_encoding(path), errors="strict") as source:
            while chunk := source.read(64 * 1024):
                if any(ord(char) < 32 and char not in "\t\r\n\f" for char in chunk):
                    raise ValueError("Tệp chứa dữ liệu nhị phân.")
        return
    if extension == ".pdf":
        with open(path, "rb") as source:
            if not source.read(8).startswith(b"%PDF-"):
                raise ValueError("Nội dung không phải PDF.")
            source.seek(max(0, Path(path).stat().st_size - 4096))
            if b"%%EOF" not in source.read():
                raise ValueError("PDF chưa đầy đủ.")
        return
    with open(path, "rb") as source:
        if source.read(4) != b"PK\x03\x04":
            raise ValueError("Nội dung không phải gói Office.")
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        names = {item.filename for item in members}
        if len(names) != len(members) or len(members) > 20_000:
            raise ValueError("Cấu trúc Office không được hỗ trợ.")
        if sum(item.file_size for item in members) > 512 * 1024 * 1024:
            raise ValueError("Tệp giải nén vượt giới hạn.")
        for item in members:
            lowered = item.filename.lower()
            if (item.flag_bits & 1 or "vbaproject" in lowered or "/activex/" in lowered
                    or "/embeddings/" in lowered or ".." in Path(lowered).parts):
                raise ValueError("Không nhận tài liệu có macro, đối tượng nhúng hoặc mã hóa.")
        required, namespace, root_name = OFFICE_PARTS[extension]
        if required not in names or "[Content_Types].xml" not in names:
            raise ValueError("Nội dung không khớp định dạng Office.")
        if archive.getinfo("[Content_Types].xml").file_size > 256 * 1024:
            raise ValueError("Cấu trúc Office không hợp lệ.")
        content_types = ET.fromstring(xml_bytes(archive, "[Content_Types].xml"))
        if any("macroenabled" in item.attrib.get("ContentType", "").lower() for item in content_types):
            raise ValueError("Không nhận tài liệu có macro.")
        expected = {
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        }[extension]
        if not any(item.attrib.get("PartName") == "/" + required and item.attrib.get("ContentType") == expected
                   for item in content_types):
            raise ValueError("Loại nội dung Office không khớp phần mở rộng.")
        with archive.open(required) as source:
            head = source.read(8192)
        if b"\x00" in head or b"<!DOCTYPE" in head.upper() or b"<!ENTITY" in head.upper():
            raise ValueError("XML không được hỗ trợ.")
        parser = ET.XMLPullParser(events=["start"])
        parser.feed(head)
        root = next(parser.read_events(), (None, None))[1]
        if root is None or root.tag != "{" + namespace + "}" + root_name:
            raise ValueError("Nội dung không khớp định dạng Office.")


def preview_document(path, extension, sheet=0):
    result = {"kind": "text", "text": "", "truncated": False}
    if extension in (".txt", ".csv"):
        with open(path, encoding=text_encoding(path)) as source:
            text = source.read(MAX_PREVIEW_CHARS + 1)
        result["truncated"] = len(text) > MAX_PREVIEW_CHARS
        if extension == ".csv":
            try:
                dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            rows = []
            for row in csv.reader(io.StringIO(text[:MAX_PREVIEW_CHARS]), dialect):
                if len(rows) >= 200:
                    result["truncated"] = True
                    break
                rows.append([cell[:1000] for cell in row[:30]])
                result["truncated"] |= len(row) > 30 or any(len(cell) > 1000 for cell in row)
            result.update(kind="table", rows=rows)
        else:
            result["text"] = text[:MAX_PREVIEW_CHARS]
        return result
    raise ValueError("Office/PDF must use the original-layout renderer.")


def restrict_worker(memory_mb=512, cpu_seconds=10, job_name=None):
    if sys.platform == "win32":
        # A Job Object caps parser memory and CPU time on Windows too.
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD), ("minimum_working_set", ctypes.c_size_t),
                ("maximum_working_set", ctypes.c_size_t), ("active_processes", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("basic", BasicLimits), ("io", IoCounters), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        limits = ExtendedLimits()
        limits.basic.flags = 0x100 | 0x2 | 0x2000  # MEMORY | CPU | KILL_ON_JOB_CLOSE
        limits.basic.process_time = cpu_seconds * 10_000_000  # 100 ns units
        limits.process_memory = memory_mb * 1024 * 1024
        job = kernel.CreateJobObjectW(None, job_name)
        if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise OSError("Cannot limit document worker")
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise OSError("Cannot isolate document worker")
        # Keep the handle open until this short-lived child process exits.
    else:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))


if __name__ == "__main__":
    try:
        restrict_worker()
        if len(sys.argv) > 4 and sys.argv[4] == "validate":
            from pypdf import PdfReader
            reader = PdfReader(sys.argv[1])
            if reader.is_encrypted or not len(reader.pages):
                raise ValueError("Encrypted or empty PDF")
            output = {"valid": True}
        else:
            output = preview_document(sys.argv[1], sys.argv[2], int(sys.argv[3]))
        print(json.dumps(output, ensure_ascii=True))
    except Exception:
        # Do not echo document text, paths or parser diagnostics to clients.
        print(json.dumps({"error": "Không thể xem trước tài liệu này. Bạn vẫn có thể tải tệp gốc."}))
