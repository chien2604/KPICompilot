"""Export Office documents using a layout engine, keeping original page geometry."""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.internal_chat_documents import restrict_worker, xml_bytes


def required_fonts(path, extension):
    """Inspect fonts actually selected by runs/styles, avoiding unused CJK themes."""
    fonts = set()
    theme_families = set()

    def collect_fonts(root):
        for element in root.iter():
            if element.tag.endswith("}latin") and element.attrib.get("typeface"):
                value = element.attrib["typeface"]
                if value.startswith("+mj"):
                    theme_families.add("major")
                elif value.startswith("+mn"):
                    theme_families.add("minor")
                else:
                    fonts.add(value)
            if element.tag.endswith("}sym"):
                value = element.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}font")
                if value:
                    fonts.add(value)
            if not element.tag.endswith("}rFonts"):
                continue
            for key, value in element.attrib.items():
                local = key.rsplit("}", 1)[-1]
                if local in {"ascii", "hAnsi", "cs"} and value:
                    fonts.add(value)
                elif local in {"asciiTheme", "hAnsiTheme"}:
                    theme_families.add("major" if value.startswith("major") else "minor")

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if extension == ".docx":
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            w = "{" + ns["w"] + "}"
            styles_used = set()
            parts = [name for name in names if name in {"word/document.xml", "word/footnotes.xml", "word/endnotes.xml"}
                     or name.startswith(("word/header", "word/footer", "word/charts/")) and name.endswith(".xml")]
            for name in parts:
                root = ET.fromstring(xml_bytes(archive, name))
                collect_fonts(root)
                for element in root.iter():
                    if element.tag in {w + "pStyle", w + "rStyle"}:
                        styles_used.add(element.attrib.get(w + "val"))
            if "word/styles.xml" in names:
                styles = ET.fromstring(xml_bytes(archive, "word/styles.xml"))
                defaults = styles.find("w:docDefaults", ns)
                if defaults is not None:
                    collect_fonts(defaults)
                by_id = {item.attrib.get(w + "styleId"): item for item in styles.findall("w:style", ns)}
                styles_used.update(key for key, item in by_id.items() if item.attrib.get(w + "default") == "1")
                visited = set()
                while styles_used - visited:
                    key = (styles_used - visited).pop()
                    visited.add(key)
                    item = by_id.get(key)
                    if item is not None:
                        collect_fonts(item)
                        base = item.find("w:basedOn", ns)
                        if base is not None:
                            styles_used.add(base.attrib.get(w + "val"))
            theme = "word/theme/theme1.xml"
        elif extension == ".xlsx":
            root = ET.fromstring(xml_bytes(archive, "xl/styles.xml"))
            for element in root.iter():
                if element.tag.endswith("}name") and element.attrib.get("val"):
                    fonts.add(element.attrib["val"])
                if element.tag.endswith("}scheme"):
                    theme_families.add(element.attrib.get("val", "minor"))
            theme = "xl/theme/theme1.xml"
            for name in names:
                if name.startswith(("xl/charts/", "xl/drawings/")) and name.endswith(".xml"):
                    collect_fonts(ET.fromstring(xml_bytes(archive, name)))
        else:
            parts = [name for name in names if name.startswith(("ppt/slides/", "ppt/slideMasters/", "ppt/slideLayouts/")) and name.endswith(".xml")]
            for name in parts:
                for element in ET.fromstring(xml_bytes(archive, name)).iter():
                    if element.tag.endswith("}latin") and element.attrib.get("typeface"):
                        fonts.add(element.attrib["typeface"])
            theme_families.update({"major", "minor"})
            theme = "ppt/theme/theme1.xml"
        if theme in names:
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            root = ET.fromstring(xml_bytes(archive, theme))
            for family in theme_families:
                for element in root.findall(f".//a:fontScheme/a:{family}Font/a:latin", ns):
                    if element.attrib.get("typeface"):
                        fonts.add(element.attrib["typeface"])
    return sorted(font for font in fonts if font and not font.startswith("+"))


def find_libreoffice(configured=None):
    candidates = [configured, shutil.which("soffice"), shutil.which("libreoffice")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            candidates.append(str(Path(base) / "LibreOffice/program/soffice.com"))
    return next((str(Path(item).resolve()) for item in candidates if item and Path(item).is_file()), None)


def choose_engine(engine, extension, libreoffice):
    if engine not in {"auto", "msoffice", "libreoffice"}:
        return None
    if engine == "msoffice":
        return "msoffice" if os.name == "nt" else None
    if engine == "auto" and os.name == "nt":
        app = {".docx": "WINWORD.EXE", ".xlsx": "EXCEL.EXE", ".pptx": "POWERPNT.EXE"}[extension]
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base and (Path(base) / "Microsoft Office/root/Office16" / app).is_file():
                return "msoffice"
    return "libreoffice" if libreoffice else None


def installed_font_families():
    if os.name == "nt":
        script = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
            "Add-Type -AssemblyName System.Drawing; "
            "$fonts=New-Object System.Drawing.Text.InstalledFontCollection; "
            "@($fonts.Families | ForEach-Object {$_.Name}) | ConvertTo-Json -Compress")
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        families = json.loads(result.stdout.decode("utf-8-sig"))
        return {family.casefold() for family in (families if isinstance(families, list) else [families])}
    listed = subprocess.run(["fc-list", "--format=%{family}\n"], capture_output=True, check=True)
    return {name.strip().casefold() for line in listed.stdout.decode("utf-8").splitlines() for name in line.split(",")}


def export_pdf(source, extension, work, engine, libreoffice):
    output = work / "document.pdf"
    with zipfile.ZipFile(source) as archive:
        for name in archive.namelist():
            if name.endswith(".rels"):
                for relation in ET.fromstring(xml_bytes(archive, name)):
                    if (relation.attrib.get("TargetMode") == "External"
                            and not relation.attrib.get("Type", "").endswith("/hyperlink")):
                        return {"error": "EXTERNAL_CONTENT"}
            if name in {"xl/connections.xml", "xl/vbaProject.bin"}:
                return {"error": "EXTERNAL_CONTENT"}
    fonts = required_fonts(source, extension)
    if engine == "msoffice":
        fonts_path = work / "fonts.json"
        fonts_path.write_text(json.dumps(fonts), encoding="utf-8")
        script = Path(__file__).with_name("export_chat_office.ps1")
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
            "-InputPath", str(source), "-OutputPath", str(output), "-FontsPath", str(fonts_path)],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            try:
                error = json.loads(result.stdout.decode("utf-8-sig", errors="replace").strip())
            except ValueError:
                error = {"error": "OFFICE_EXPORT_FAILED"}
            return error
    else:
        # Check actual installed families instead of allowing silent substitution.
        available = installed_font_families()
        missing = [font for font in fonts if font.casefold() not in available]
        if missing:
            return {"error": "MISSING_FONTS", "fonts": missing}
        profile = work / "profile"
        profile.mkdir()
        # Disable macros and external document/link updates in this disposable profile.
        (profile / "user").mkdir()
        (profile / "user/registrymodifications.xcu").write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
</oor:items>''', encoding="utf-8")
        filter_name = {".docx": "writer_pdf_Export", ".xlsx": "calc_pdf_Export", ".pptx": "impress_pdf_Export"}[extension]
        options = json.dumps({"SelectPdfVersion": {"type": "long", "value": "1"},
            "EmbedStandardFonts": {"type": "boolean", "value": "true"}})
        subprocess.run([libreoffice, "-env:UserInstallation=" + profile.as_uri(), "--headless", "--nologo",
            "--nodefault", "--norestore", "--convert-to", "pdf:" + filter_name + ":" + options,
            "--outdir", str(work), str(source)], capture_output=True, check=True)
    if not output.is_file() or output.stat().st_size > 100_000_000:
        return {"error": "OFFICE_EXPORT_FAILED"}
    from pypdf import PdfReader
    reader = PdfReader(output)
    if not len(reader.pages):
        return {"error": "OFFICE_EXPORT_FAILED"}
    return {"ok": True}


if __name__ == "__main__":
    try:
        source, extension, work, engine = sys.argv[1:5]
        work = Path(work)
        job_name = "kpi-chat-preview-" + uuid4().hex if os.name == "nt" else None
        if job_name:
            os.environ["KPI_PREVIEW_JOB_NAME"] = job_name
        restrict_worker(memory_mb=2048, cpu_seconds=60, job_name=job_name)
        result = export_pdf(Path(source), extension, work, engine, sys.argv[5] if len(sys.argv) > 5 else None)
    except Exception:
        result = {"error": "OFFICE_EXPORT_FAILED"}
    print(json.dumps(result, ensure_ascii=True))
