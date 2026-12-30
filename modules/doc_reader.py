"""[Модуль] Чтение документов и таблиц (PDF / DOCX / XLSX / CSV) через Drag & Drop — AURA 5.9.1:
- PDF: pypdf -> pdfplumber -> системный pdftotext (постраничное чтение).
- DOCX: python-docx -> встроенный zero-dependency парсер ZIP + word/document.xml (параграфы и таблицы).
- XLSX: openpyxl -> встроенный zero-dependency парсер ZIP + xl/sharedStrings.xml + sheet*.xml.
- CSV / TSV: автоопределение разделителя и компактная табличная выдача.
- Обычные текстовые/кодовые файлы (UTF-8 / CP1251 fallback)."""

import csv
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

from core.module_manager import is_module_enabled

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "doc_reader",
    "title": "Чтение документов (PDF, DOCX, XLSX, CSV)",
    "description": "Полноценный парсинг PDF-учебников, Word (.docx), Excel (.xlsx) и таблиц CSV при перетаскивании на Ауру (Drag & Drop).",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Чтение PDF, DOCX, XLSX и CSV",
    "guide_body": (
        "Просто перетащи PDF-учебник, Word-документ (.docx), Excel-таблицу (.xlsx) или CSV прямо на персонажа:\n"
        "• DOCX и XLSX работают даже без установки сторонних библиотек (встроенный XML-парсер) и ещё полнее при наличии python-docx / openpyxl.\n"
        "• PDF читается через pypdf, pdfplumber или pdftotext.\n"
        "• После перетаскивания напиши, что нужно: «сделай конспект», «найди формулу», «посчитай итоги по таблице»."
    ),
}

RICH_DOC_EXTS = {".pdf", ".docx", ".xlsx", ".csv", ".tsv"}


def is_rich_document(path: Path) -> bool:
    return path.suffix.lower() in RICH_DOC_EXTS


def _read_pdf(path: Path, max_pages: int = 35) -> tuple[bool, str]:
    # 1. pypdf / PyPDF2
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            total = len(reader.pages)
            chunks: list[str] = []
            for idx in range(min(total, max_pages)):
                txt = (reader.pages[idx].extract_text() or "").strip()
                if txt:
                    chunks.append(f"[Стр. {idx + 1}/{total}]\n{txt}")
            if chunks:
                note = f"\n...[показано {max_pages} из {total} стр.]" if total > max_pages else ""
                return True, "\n\n".join(chunks) + note
        except ImportError:
            continue
        except Exception as e:
            print(f"[DocReader] {mod_name} ошибка: {e}")

    # 2. pdfplumber
    try:
        import pdfplumber  # type: ignore

        chunks = []
        with pdfplumber.open(str(path)) as pdf:
            total = len(pdf.pages)
            for idx in range(min(total, max_pages)):
                txt = (pdf.pages[idx].extract_text() or "").strip()
                if txt:
                    chunks.append(f"[Стр. {idx + 1}/{total}]\n{txt}")
        if chunks:
            return True, "\n\n".join(chunks)
    except ImportError:
        pass
    except Exception as e:
        print(f"[DocReader] pdfplumber ошибка: {e}")

    # 3. Системная утилита pdftotext (poppler-utils)
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            kwargs: dict = {"capture_output": True, "text": True, "timeout": 20, "check": False}
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            res = subprocess.run([pdftotext, "-l", str(max_pages), str(path), "-"], **kwargs)
            if res.returncode == 0 and res.stdout.strip():
                return True, res.stdout.strip()
        except Exception:
            pass

    return False, "Не удалось прочитать PDF — установи pypdf (`pip install pypdf`) или poppler (pdftotext)."


def _read_docx_stdlib(path: Path) -> str:
    """Zero-dependency парсер .docx через zipfile + word/document.xml."""
    ns_w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
        for p_el in root.iter(f"{ns_w}p"):
            parts = [t.text for t in p_el.iter(f"{ns_w}t") if t.text]
            txt = "".join(parts).strip()
            if txt:
                lines.append(txt)
    return "\n".join(lines)


def _read_docx(path: Path) -> tuple[bool, str]:
    try:
        import docx  # type: ignore

        doc = docx.Document(str(path))
        out: list[str] = []
        for para in doc.paragraphs:
            t = para.text.strip()
            if t:
                out.append(t)
        for t_idx, table in enumerate(doc.tables[:10]):
            out.append(f"\n[Таблица {t_idx + 1}]")
            for row in table.rows[:60]:
                cells = [" ".join(c.text.split()) for c in row.cells]
                if any(cells):
                    out.append(" | ".join(cells))
        if out:
            return True, "\n".join(out)
    except ImportError:
        pass
    except Exception as e:
        print(f"[DocReader] python-docx ошибка: {e}")

    try:
        txt = _read_docx_stdlib(path)
        if txt:
            return True, txt
        return False, "Документ DOCX пустой."
    except Exception as e:
        return False, f"Ошибка чтения DOCX: {e}"


def _read_xlsx_stdlib(path: Path, max_rows: int = 120) -> str:
    """Zero-dependency парсер .xlsx через zipfile + sharedStrings.xml + sheet*.xml."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in s_root.iter(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))

        sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        out: list[str] = []
        for s_idx, sname in enumerate(sheet_names[:5]):
            out.append(f"[Лист {s_idx + 1}: {Path(sname).stem}]")
            root = ET.fromstring(zf.read(sname))
            row_cnt = 0
            for row_el in root.iter(f"{ns}row"):
                if row_cnt >= max_rows:
                    out.append(f"...[показаны первые {max_rows} строк]")
                    break
                vals: list[str] = []
                for c_el in row_el.findall(f"{ns}c"):
                    ctype = c_el.attrib.get("t", "")
                    v_el = c_el.find(f"{ns}v")
                    is_el = c_el.find(f"{ns}is")
                    val = ""
                    if ctype == "s" and v_el is not None and v_el.text and v_el.text.isdigit():
                        idx = int(v_el.text)
                        val = shared[idx] if 0 <= idx < len(shared) else ""
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.iter(f"{ns}t"))
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    vals.append(val.strip())
                if any(vals):
                    out.append(" | ".join(vals))
                    row_cnt += 1
        return "\n".join(out)


def _read_xlsx(path: Path, max_rows: int = 120) -> tuple[bool, str]:
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        out: list[str] = []
        for sheet_name in wb.sheetnames[:5]:
            ws = wb[sheet_name]
            out.append(f"[Лист: {sheet_name}]")
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx >= max_rows:
                    out.append(f"...[показаны первые {max_rows} строк]")
                    break
                vals = ["" if v is None else str(v).strip() for v in row]
                if any(vals):
                    out.append(" | ".join(vals))
        wb.close()
        if out:
            return True, "\n".join(out)
    except ImportError:
        pass
    except Exception as e:
        print(f"[DocReader] openpyxl ошибка: {e}")

    try:
        txt = _read_xlsx_stdlib(path, max_rows=max_rows)
        if txt:
            return True, txt
        return False, "Таблица XLSX пустая."
    except Exception as e:
        return False, f"Ошибка чтения XLSX: {e}"


def _read_csv(path: Path, max_rows: int = 150) -> tuple[bool, str]:
    raw = ""
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            raw = path.read_text(encoding=enc)
            break
        except Exception:
            continue
    if not raw.strip():
        return False, "Файл CSV/TSV пустой."

    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|")
        delim = dialect.delimiter
    except Exception:
        pass

    lines: list[str] = []
    reader = csv.reader(raw.splitlines(), delimiter=delim)
    for idx, row in enumerate(reader):
        if idx >= max_rows:
            lines.append(f"...[показаны первые {max_rows} строк]")
            break
        if any(c.strip() for c in row):
            lines.append(" | ".join(c.strip() for c in row))
    return True, "\n".join(lines)


def read_document_for_llm(path: Path, max_chars: int = 14000) -> tuple[bool, str]:
    """Читает любой документ (PDF, DOCX, XLSX, CSV или текстовый/кодовый файл) для передачи в LLM."""
    p = Path(path).expanduser()
    if not p.is_file():
        return False, f"Файл не найден: {p}"

    ext = p.suffix.lower()
    if ext in RICH_DOC_EXTS and not is_module_enabled("doc_reader"):
        return False, "Модуль «Чтение документов (PDF, DOCX, XLSX, CSV)» выключен в Настройках."

    if ext == ".pdf":
        ok, content = _read_pdf(p)
    elif ext == ".docx":
        ok, content = _read_docx(p)
    elif ext == ".xlsx":
        ok, content = _read_xlsx(p)
    elif ext in (".csv", ".tsv"):
        ok, content = _read_csv(p)
    else:
        try:
            content = p.read_text(encoding="utf-8", errors="replace")
            ok = True
        except Exception as e:
            return False, f"Не удалось прочитать файл «{p.name}»: {e}"

    if not ok:
        return False, content

    if len(content) > max_chars:
        content = content[:max_chars] + f"\n...[обрезано, всего {len(content)} симв.]"
    return True, content
