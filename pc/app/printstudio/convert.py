"""Превращение Word, Excel, HTML, Markdown, RTF, веб-страниц в PDF — без Microsoft Office.

Порядок: установленный Office (точнее всего) → LibreOffice → встроенный конвертер.
HTML и веб-страницы печатает браузер Edge/Chrome, который есть в каждой Windows, в фоновом режиме."""
import os, re, io, sys, base64, tempfile, subprocess, shutil, html, urllib.request, urllib.parse, ssl, time

from . import core

WORD_EXT = (".docx", ".doc", ".odt", ".rtf")
EXCEL_EXT = (".xlsx", ".xlsm", ".xls", ".ods", ".csv")
HTML_EXT = (".html", ".htm", ".mht", ".mhtml")
MD_EXT = (".md", ".markdown")
SLIDES_EXT = (".pptx", ".ppt", ".odp")
CONVERT_EXT = WORD_EXT + EXCEL_EXT + HTML_EXT + MD_EXT + SLIDES_EXT


def needs_convert(path):
    return path.lower().endswith(CONVERT_EXT)


def tmp_pdf(src):
    d = os.path.join(tempfile.gettempdir(), "PrintStudio_conv")
    os.makedirs(d, exist_ok=True)
    base = os.path.splitext(os.path.basename(src))[0][:60] or "file"
    return os.path.join(d, f"{base}_{int(time.time() * 1000) % 10 ** 8}.pdf")


# ------------------------------------------------------------------ поиск программ
def find_browser():
    cands = []
    if core.IS_WIN:
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env, "")
            if base:
                cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    else:
        for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            p = shutil.which(n)
            if p:
                cands.append(p)
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def find_soffice():
    if core.IS_WIN:
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
            p = os.path.join(os.environ.get(env, ""), "LibreOffice", "program", "soffice.exe")
            if os.path.exists(p):
                return p
        return None
    return shutil.which("soffice") or shutil.which("libreoffice")


def _run(cmd, timeout=120):
    kw = {}
    if core.IS_WIN:
        kw["creationflags"] = 0x08000000      # без окна консоли
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **kw)
    return r.returncode


# ------------------------------------------------------------------ Office через COM
def office_convert(path, out):
    if not core.IS_WIN:
        return False
    low = path.lower()
    try:
        import comtypes.client
        import pythoncom  # noqa — может отсутствовать
    except Exception:
        pass
    try:
        import comtypes, comtypes.client
        comtypes.CoInitialize()
        ap = os.path.abspath(path)
        if low.endswith(WORD_EXT):
            app = comtypes.client.CreateObject("Word.Application", dynamic=True)
            app.Visible = False
            app.DisplayAlerts = 0
            try:
                d = app.Documents.Open(ap, False, True)
                d.ExportAsFixedFormat(os.path.abspath(out), 17)
                d.Close(0)
            finally:
                app.Quit()
            return os.path.exists(out)
        if low.endswith(EXCEL_EXT):
            app = comtypes.client.CreateObject("Excel.Application", dynamic=True)
            app.Visible = False
            app.DisplayAlerts = False
            try:
                wb = app.Workbooks.Open(ap, 0, True)
                wb.ExportAsFixedFormat(0, os.path.abspath(out))
                wb.Close(False)
            finally:
                app.Quit()
            return os.path.exists(out)
        if low.endswith(SLIDES_EXT):
            app = comtypes.client.CreateObject("PowerPoint.Application", dynamic=True)
            try:
                pr = app.Presentations.Open(ap, True, False, False)
                pr.SaveAs(os.path.abspath(out), 32)
                pr.Close()
            finally:
                app.Quit()
            return os.path.exists(out)
    except Exception:
        return False
    return False


def soffice_convert(path, out):
    so = find_soffice()
    if not so:
        return False
    d = os.path.dirname(out)
    try:
        _run([so, "--headless", "--convert-to", "pdf", "--outdir", d, path], 180)
    except Exception:
        return False
    produced = os.path.join(d, os.path.splitext(os.path.basename(path))[0] + ".pdf")
    if os.path.exists(produced):
        os.replace(produced, out)
        return True
    return False


# ------------------------------------------------------------------ браузер: HTML → PDF
def browser_pdf(src, out, landscape=False):
    """src: путь к .html или URL. Печать фоном, без колонтитулов браузера."""
    br = find_browser()
    if not br:
        return False
    url = src if re.match(r"^https?://", src) else "file:///" + os.path.abspath(src).replace("\\", "/")
    prof = os.path.join(tempfile.gettempdir(), "PrintStudio_browser")
    cmd = [br, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           f"--user-data-dir={prof}", "--run-all-compositor-stages-before-draw", "--virtual-time-budget=8000",
           "--no-pdf-header-footer", "--print-to-pdf-no-header", f"--print-to-pdf={os.path.abspath(out)}", url]
    if not core.IS_WIN:
        cmd.insert(1, "--no-sandbox")
    try:
        _run(cmd, 120)
    except Exception:
        return False
    return os.path.exists(out) and os.path.getsize(out) > 500


# ------------------------------------------------------------------ встроенные конвертеры
PRINT_CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 11pt; line-height: 1.45; color: #111; }
h1 { font-size: 20pt; margin: 0 0 10pt; } h2 { font-size: 15pt; margin: 14pt 0 6pt; } h3 { font-size: 12.5pt; }
img { max-width: 100%; height: auto; } figure { margin: 8pt 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; font-size: 10pt; }
td, th { border: 1px solid #999; padding: 3pt 5pt; vertical-align: top; }
th { background: #eee; } pre, code { font-family: Consolas, monospace; font-size: 9.5pt; }
blockquote { border-left: 3pt solid #bbb; margin: 6pt 0; padding-left: 8pt; color: #444; }
a { color: #1a4fb8; text-decoration: none; }
.src { color: #777; font-size: 8.5pt; margin-bottom: 12pt; }
"""


def wrap_html(body, title="", extra_css="", src=""):
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{PRINT_CSS}{extra_css}</style></head><body>"
            + (f"<h1>{html.escape(title)}</h1>" if title else "")
            + (f"<div class='src'>{html.escape(src)}</div>" if src else "") + body + "</body></html>")


def docx_html(path):
    import mammoth
    with open(path, "rb") as f:
        res = mammoth.convert_to_html(f)
    return res.value


def xlsx_html(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    parts = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            if row is None:
                continue
            rows.append(["" if v is None else v for v in row])
        while rows and not any(str(v).strip() for v in rows[-1]):
            rows.pop()
        if not rows:
            continue
        width = max(len(r) for r in rows)
        # убираем пустые столбцы справа
        while width > 1 and not any(len(r) >= width and str(r[width - 1]).strip() for r in rows):
            width -= 1
        h = [f"<h2>{html.escape(ws.title)}</h2><table>"]
        for k, r in enumerate(rows):
            tag = "th" if k == 0 else "td"
            cells = []
            for v in list(r)[:width] + [""] * (width - len(r)):
                if isinstance(v, float):
                    v = f"{v:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
                al = " style='text-align:right'" if isinstance(v, (int, float)) or re.fullmatch(r"[\d\s.,−-]+", str(v) or "x") else ""
                cells.append(f"<{tag}{al}>{html.escape(str(v))}</{tag}>")
            h.append("<tr>" + "".join(cells) + "</tr>")
        h.append("</table>")
        parts.append("".join(h))
    return "".join(parts), max(1, sum(1 for _ in [0]))


def csv_html(path):
    import csv
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    try:
        dialect = csv.Sniffer().sniff(txt[:4000], delimiters=",;\t")
    except Exception:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(txt), dialect))
    h = ["<table>"]
    for k, r in enumerate(rows):
        tag = "th" if k == 0 else "td"
        h.append("<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in r) + "</tr>")
    h.append("</table>")
    return "".join(h)


def md_html(path_or_text, is_text=False):
    from PySide6.QtGui import QTextDocument
    txt = path_or_text if is_text else open(path_or_text, encoding="utf-8", errors="replace").read()
    d = QTextDocument()
    d.setMarkdown(txt)
    return d.toHtml()


def qt_html_pdf(html_text, out, landscape=False, base_dir=None):
    """Запасной вариант без браузера: QTextDocument (простые стили)."""
    from PySide6.QtGui import QTextDocument, QPdfWriter, QPageSize, QPageLayout, QPainter
    from PySide6.QtCore import QMarginsF, QUrl
    d = QTextDocument()
    if base_dir:
        d.setBaseUrl(QUrl.fromLocalFile(base_dir + os.sep))
    d.setDefaultStyleSheet(PRINT_CSS)
    d.setHtml(html_text)
    w = QPdfWriter(out)
    w.setResolution(150)
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageOrientation(QPageLayout.Landscape if landscape else QPageLayout.Portrait)
    w.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
    d.print_(w)
    return os.path.exists(out)


def html_to_pdf(html_text, out, landscape=False, base_dir=None):
    d = os.path.dirname(out)
    tmp = os.path.join(base_dir or d, f"_ps_{int(time.time() * 1000) % 10 ** 8}.html")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(html_text if not landscape else html_text.replace("size: A4;", "size: A4 landscape;"))
        if browser_pdf(tmp, out, landscape):
            return True
    except Exception:
        core.log_error("browser pdf")
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass
    return qt_html_pdf(html_text, out, landscape, base_dir)


# ------------------------------------------------------------------ главный вход
def to_pdf(path, progress=None):
    """Возвращает (путь_к_pdf, способ). Бросает RuntimeError с понятным текстом."""
    low = path.lower()
    out = tmp_pdf(path)
    name = os.path.splitext(os.path.basename(path))[0]
    if low.endswith(HTML_EXT):
        if browser_pdf(path, out):
            return out, "браузер"
        txt = open(path, encoding="utf-8", errors="replace").read()
        qt_html_pdf(txt, out, base_dir=os.path.dirname(path))
        return out, "встроенный"
    if low.endswith(MD_EXT):
        html_to_pdf(wrap_html(md_html(path)), out)
        return out, "встроенный"
    if low.endswith(".csv"):
        html_to_pdf(wrap_html(csv_html(path), name), out, landscape=True)
        return out, "встроенный"
    # Office-форматы
    if office_convert(path, out):
        return out, "Microsoft Office"
    if soffice_convert(path, out):
        return out, "LibreOffice"
    if low.endswith(".docx"):
        html_to_pdf(wrap_html(docx_html(path)), out, base_dir=os.path.dirname(path))
        return out, "встроенный"
    if low.endswith((".xlsx", ".xlsm")):
        body, _ = xlsx_html(path)
        wide = body.count("<th") > 7
        html_to_pdf(wrap_html(body, name), out, landscape=wide)
        return out, "встроенный"
    if low.endswith(".rtf"):
        from PySide6.QtGui import QTextDocument
        raw = open(path, "rb").read().decode("latin-1", errors="replace")
        text = rtf_to_text(raw)
        html_to_pdf(wrap_html("<pre style='white-space:pre-wrap;font-family:inherit'>" + html.escape(text) + "</pre>"), out)
        return out, "встроенный (только текст)"
    raise RuntimeError("для этого формата нужен Microsoft Office или бесплатный LibreOffice "
                       "(libreoffice.org). Сохраните файл как .docx/.xlsx/PDF — его программа откроет сама.")


def rtf_to_text(s):
    s = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1251"), s)
    s = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), s)
    s = re.sub(r"\\par[d]?", "\n", s)
    s = re.sub(r"\{\\\*[^{}]*\}", "", s)
    s = re.sub(r"\\[a-z]+-?\d* ?", "", s)
    return s.replace("{", "").replace("}", "").strip()


# ------------------------------------------------------------------ веб-страницы
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ru,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        raw = r.read()
        cs = r.headers.get_content_charset()
    if not cs:
        m = re.search(rb'charset=["\']?([\w-]+)', raw[:3000])
        cs = m.group(1).decode() if m else "utf-8"
    return raw.decode(cs, errors="replace")


def web_to_pdf(url, reader=True, images=True):
    """reader=True — только статья (без рекламы, меню и комментариев)."""
    if not re.match(r"^https?://", url):
        url = "https://" + url
    out = tmp_pdf(urllib.parse.urlparse(url).netloc.replace(".", "_") + ".pdf")
    if not reader:
        if browser_pdf(url, out):
            return out, url
        raise RuntimeError("не найден браузер Edge/Chrome для печати страницы целиком")
    try:
        page = fetch(url)
    except Exception as ex:
        raise RuntimeError(f"не удалось открыть страницу: {ex}")
    from readability import Document
    doc = Document(page)
    title = doc.short_title()
    body = doc.summary(html_partial=True)
    # абсолютные ссылки на картинки, ленивые картинки
    body = re.sub(r'<img([^>]*?)\sdata-src="([^"]+)"', r'<img\1 src="\2"', body)

    def absu(m):
        return f'{m.group(1)}="{urllib.parse.urljoin(url, m.group(2))}"'
    body = re.sub(r'(src|href)="([^"]+)"', absu, body)
    if not images:
        body = re.sub(r"<img[^>]*>", "", body)
    body = re.sub(r"<(script|iframe|form|button|noscript)[\s\S]*?</\1>", "", body, flags=re.I)
    body = re.sub(r"<h1[^>]*>\s*" + re.escape(html.escape(title, quote=False)) + r"\s*</h1>", "", body, count=1)
    html_to_pdf(wrap_html(body, title, src=url), out)
    return out, title


def convert_ui(parent, path):
    """Конвертация с песочными часами. Возвращает путь к PDF или None (с сообщением)."""
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from .widgets import warn
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        QApplication.processEvents()
        out, how = to_pdf(path)
        return out
    except RuntimeError as ex:
        QApplication.restoreOverrideCursor()
        warn(parent, f"{os.path.basename(path)}: {ex}")
        return None
    except Exception:
        QApplication.restoreOverrideCursor()
        core.log_error("convert")
        warn(parent, f"Не удалось преобразовать {os.path.basename(path)}.")
        return None
    finally:
        if QApplication.overrideCursor():
            QApplication.restoreOverrideCursor()
