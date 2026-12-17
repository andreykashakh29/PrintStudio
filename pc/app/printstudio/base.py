"""Общая база ПК ↔ телефон: папка на компьютере, которую приложение PrintStudio для Android видит,
пополняет и печатает. HTTP API живёт в phone.PhoneServer (/api/...), поиск ПК — UDP-ответчик."""
import os, io, json, time, socket, shutil, threading, hashlib, urllib.parse

from . import core

API_VERSION = 2
DISCOVERY_PORT = 48765
DISCOVERY_ASK = b"PRINTSTUDIO?"
FROM_PHONE = "С телефона"
FROM_PC = "С компьютера"
SKIP = {"Thumbs.db", "desktop.ini", ".DS_Store"}


def base_dir():
    s = core.settings()
    d = s.get("base_dir") or os.path.join(s["save_dir"] or core.default_save_dir(), "Общая база")
    for sub in ("", FROM_PHONE, FROM_PC):
        try:
            os.makedirs(os.path.join(d, sub), exist_ok=True)
        except Exception:
            pass
    return d


def safe_path(rel):
    """Относительный путь из запроса → абсолютный внутри базы (или None, если пытаются выйти наружу)."""
    root = os.path.realpath(base_dir())
    rel = (rel or "").replace("\\", "/").strip("/")
    p = os.path.realpath(os.path.join(root, *[x for x in rel.split("/") if x not in ("", ".")]))
    if p != root and not p.startswith(root + os.sep):
        return None
    return p


def rel_of(path):
    return os.path.relpath(path, base_dir()).replace("\\", "/")


def kind_of(name):
    low = name.lower()
    if low.endswith(core.IMAGE_EXT):
        return "image"
    if low.endswith(".pdf"):
        return "pdf"
    if low.endswith((".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ppt", ".pptx")):
        return "doc"
    return "other"


def listing(rel=""):
    d = safe_path(rel)
    if not d or not os.path.isdir(d):
        raise FileNotFoundError(rel)
    dirs, files = [], []
    for name in os.listdir(d):
        if name.startswith(".") or name in SKIP:
            continue
        p = os.path.join(d, name)
        try:
            st = os.stat(p)
        except OSError:
            continue
        item = {"name": name, "path": rel_of(p), "mtime": int(st.st_mtime)}
        if os.path.isdir(p):
            try:
                item["count"] = sum(1 for x in os.listdir(p) if not x.startswith(".") and x not in SKIP)
            except OSError:
                item["count"] = 0
            dirs.append(item)
        else:
            item.update(size=st.st_size, kind=kind_of(name))
            files.append(item)
    dirs.sort(key=lambda x: x["name"].lower())
    files.sort(key=lambda x: -x["mtime"])
    return {"dir": "" if d == os.path.realpath(base_dir()) else rel_of(d), "dirs": dirs, "files": files}


def unique_path(folder, name):
    name = os.path.basename(name.replace("\\", "/")).strip() or "file"
    for ch in '<>:"|?*':
        name = name.replace(ch, "_")
    base, ext = os.path.splitext(name)
    p = os.path.join(folder, name)
    k = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{base} ({k}){ext}")
        k += 1
    return p


def thumb_dir():
    d = os.path.join(core.data_dir(), "thumbs")
    os.makedirs(d, exist_ok=True)
    return d


def thumbnail(path, size=360):
    """JPEG-миниатюра (bytes) для картинки или первой страницы PDF; None — показать значок."""
    st = os.stat(path)
    key = hashlib.md5(f"{path}|{st.st_mtime}|{st.st_size}|{size}".encode("utf-8")).hexdigest()
    cache = os.path.join(thumb_dir(), key + ".jpg")
    if os.path.exists(cache):
        with open(cache, "rb") as f:
            return f.read()
    k = kind_of(path)
    from PIL import Image, ImageOps
    im = None
    try:
        if k == "image":
            im = Image.open(path)
            im.draft("RGB", (size * 2, size * 2))
            im = ImageOps.exif_transpose(im)
        elif k == "pdf":
            import fitz
            doc = fitz.open(path)
            pg = doc[0]
            z = size / max(pg.rect.width, pg.rect.height)
            pix = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    except Exception:
        im = None
    if im is None:
        return None
    im = im.convert("RGB")
    im.thumbnail((size, size))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    data = b.getvalue()
    try:
        with open(cache, "wb") as f:
            f.write(data)
    except Exception:
        pass
    return data


def info():
    s = core.settings()
    try:
        from . import jobs
        q = len(jobs.queue())
    except Exception:
        q = 0
    try:
        printer = s.get("printer") or core.guess_printer() or ""
    except Exception:
        printer = ""
    return {"app": "PrintStudio", "api": API_VERSION, "version": core.APP_VERSION, "name": socket.gethostname(),
            "printer": printer, "ink": __import__("printstudio.inklevel", fromlist=["x"]).levels() or {}, "queue": q,
            "print": bool(s.get("phone_print", True)), "base": os.path.basename(base_dir()),
            "theme": {"dark": bool(core.is_dark()), "accent": core.palette().get("accent", "#2F6FED")},
            "presets": [{"name": p.get("name", ""), "page": p.get("page", "")} for p in s.get("presets", [])][:20],
            "eco": bool(s.get("eco", False)), "today": today_pages(), "history": history()}


def today_pages():
    """Сколько страниц напечатано сегодня (по архиву)."""
    try:
        from . import jobs
        t0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        return sum(int(it.get("pages") or 0) * max(1, int(it.get("copies") or 1))
                   for it in jobs.archive_items() if it.get("kind") == "print" and it.get("time", 0) >= t0)
    except Exception:
        return 0


def history(n=10):
    """Последние записи архива для телефона: печать снова одним касанием."""
    try:
        from . import jobs
        out = []
        for it in jobs.archive_items()[:n]:
            out.append({"id": it.get("id"), "title": it.get("title") or "Без названия", "time": int(it.get("time", 0)),
                        "kind": it.get("kind", "print"), "pages": int(it.get("pages") or 0)})
        return out
    except Exception:
        return []


def archive_item(aid):
    from . import jobs
    return next((it for it in jobs.archive_items() if str(it.get("id")) == str(aid)), None)


def queue_list():
    from . import jobs
    return [{"id": j["id"], "title": j.get("title") or os.path.basename(j.get("pdf", "")), "pages": j.get("pages", 1),
             "copies": (j.get("opts") or {}).get("copies", 1), "duplex": bool((j.get("opts") or {}).get("duplex"))}
            for j in jobs.queue()]


def delete(rels):
    n = 0
    for r in rels:
        p = safe_path(r)
        if p and p != os.path.realpath(base_dir()) and os.path.isfile(p):
            os.remove(p)
            n += 1
    return n


def add_files(paths, sub=FROM_PC):
    """Скопировать файлы с компьютера в базу (их увидит телефон)."""
    d = os.path.join(base_dir(), sub)
    os.makedirs(d, exist_ok=True)
    out = []
    for p in paths:
        if os.path.isfile(p):
            q = unique_path(d, os.path.basename(p))
            shutil.copy2(p, q)
            out.append(q)
    return out


# ------------------------------------------------------------------ поиск ПК в сети
class Discovery:
    """Отвечает на широковещательный вопрос приложения «PRINTSTUDIO?» своим адресом."""

    def __init__(self, port_getter):
        self.port_getter = port_getter
        self.sock = None

    def start(self):
        if self.sock:
            return
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", DISCOVERY_PORT))
        self.sock = s
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        s = self.sock
        while self.sock is s:
            try:
                data, addr = s.recvfrom(256)
            except OSError:
                break
            if not data.startswith(DISCOVERY_ASK):
                continue
            try:
                from .phone import lan_ip
                ans = {"app": "PrintStudio", "name": socket.gethostname(), "ip": lan_ip(), "port": self.port_getter(),
                       "version": core.APP_VERSION, "api": API_VERSION}
                s.sendto(json.dumps(ans, ensure_ascii=False).encode("utf-8"), addr)
            except OSError:
                pass

    def stop(self):
        s, self.sock = self.sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass


# ------------------------------------------------------------------ обработчик /api
class Api:
    """Подключается к http.server-обработчику: api.handle(handler, method)."""

    def __init__(self, server):
        self.srv = server

    # -- ответы
    @staticmethod
    def cors(h):
        h.send_header("Access-Control-Allow-Origin", "*")
        h.send_header("Access-Control-Allow-Headers", "X-Token, X-Name, X-Opts, Content-Type")
        h.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        h.send_header("Access-Control-Allow-Private-Network", "true")

    def send(self, h, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h.send_response(code)
        self.cors(h)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(body)

    def err(self, h, code, text):
        self.send(h, code, {"ok": False, "error": text})

    def body_json(self, h):
        n = int(h.headers.get("Content-Length") or 0)
        if n <= 0 or n > 2 * 1024 * 1024:
            return {}
        try:
            return json.loads(h.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # -- вход
    def handle(self, h, method):
        u = urllib.parse.urlparse(h.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        route = u.path[len("/api/"):].strip("/")
        if method == "OPTIONS":
            h.send_response(204)
            self.cors(h)
            h.send_header("Content-Length", "0")
            h.end_headers()
            return
        if route == "hello":                       # без токена: «это PrintStudio?»
            self.send(h, 200, {"app": "PrintStudio", "name": socket.gethostname(), "api": API_VERSION,
                               "version": core.APP_VERSION})
            return
        if route == "pair" and method == "POST":
            self.pair(h)
            return
        token = h.headers.get("X-Token") or q.get("t", "")
        if token != self.srv.token:
            self.err(h, 403, "нет доступа — подключите телефон заново")
            return
        try:
            fn = getattr(self, f"{method.lower()}_{route.replace('/', '_')}", None)
            if not fn:
                self.err(h, 404, "неизвестная команда")
                return
            fn(h, q)
        except FileNotFoundError:
            self.err(h, 404, "файл не найден")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as ex:
            core.log_error("api " + route)
            try:
                self.err(h, 500, str(ex))
            except Exception:
                pass

    # -- подключение телефона: подтверждение на компьютере
    def pair(self, h):
        d = self.body_json(h)
        device = str(d.get("device") or "телефон")[:60]
        ev = threading.Event()
        box = {"ok": False}
        self.srv.bridge.pair.emit(device, box, ev)
        ev.wait(90)
        if box["ok"]:
            self.send(h, 200, {"ok": True, "token": self.srv.token, "name": socket.gethostname()})
        else:
            self.err(h, 403, "подключение отклонено на компьютере")

    # -- GET
    def get_info(self, h, q):
        self.send(h, 200, info())

    def get_list(self, h, q):
        self.send(h, 200, listing(q.get("dir", "")))

    def get_thumb(self, h, q):
        p = safe_path(q.get("f", ""))
        if not p or not os.path.isfile(p):
            raise FileNotFoundError
        data = thumbnail(p, int(q.get("s", 360)))
        if data is None:
            self.err(h, 415, "нет миниатюры")
            return
        self.send(h, 200, data, "image/jpeg", {"Cache-Control": "max-age=86400"})

    def get_file(self, h, q):
        p = safe_path(q.get("f", ""))
        if not p or not os.path.isfile(p):
            raise FileNotFoundError
        size = os.path.getsize(p)
        h.send_response(200)
        self.cors(h)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Content-Length", str(size))
        h.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(p)))
        h.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, h.wfile, 1 << 16)

    def get_athumb(self, h, q):
        """Миниатюра записи архива (сохранённые листы или исходный файл)."""
        from . import jobs
        it = archive_item(q.get("id", ""))
        if not it:
            raise FileNotFoundError
        p = it.get("pdf") if it.get("pdf") and os.path.isfile(it.get("pdf")) else jobs.archive_file(it)
        if not p or not os.path.isfile(p):
            raise FileNotFoundError
        data = thumbnail(p, int(q.get("s", 280)))
        if data is None:
            self.err(h, 415, "нет миниатюры")
            return
        self.send(h, 200, data, "image/jpeg", {"Cache-Control": "max-age=86400"})

    def get_queue(self, h, q):
        self.send(h, 200, {"jobs": queue_list()})

    # -- POST
    def post_upload(self, h, q):
        n = int(h.headers.get("Content-Length") or 0)
        if n <= 0 or n > 500 * 1024 * 1024:
            self.err(h, 413, "файл пустой или больше 500 МБ")
            return
        folder = safe_path(q.get("dir", FROM_PHONE))
        if not folder:
            self.err(h, 403, "неверная папка")
            return
        os.makedirs(folder, exist_ok=True)
        name = urllib.parse.unquote(h.headers.get("X-Name") or q.get("name") or "photo.jpg")
        path = unique_path(folder, name)
        tmp = path + ".part"
        left = n
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = h.rfile.read(min(left, 1 << 16))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left > 0:
            os.remove(tmp)
            self.err(h, 400, "связь прервалась")
            return
        os.replace(tmp, path)
        from .phone import convert_heic
        path = convert_heic(path)
        self.send(h, 200, {"ok": True, "path": rel_of(path)})
        self.srv.bridge.stored.emit(path)

    def post_print(self, h, q):
        d = self.body_json(h)
        if d.get("url"):                       # ссылка на веб-страницу — печатает программа на ПК
            if not core.settings().get("phone_print", True):
                self.err(h, 403, "печать с телефона выключена в программе")
                return
            url = str(d["url"])
            if not url.startswith(("http://", "https://")):
                self.err(h, 400, "неверная ссылка")
                return
            self.srv.bridge.jobs.emit([], json.dumps({"url": url, "action": "print"}))
            self.send(h, 200, {"ok": True, "count": 1})
            return
        paths = [safe_path(r) for r in d.get("files", [])]
        paths = [p for p in paths if p and os.path.isfile(p)]
        if not paths:
            self.err(h, 404, "файлы не найдены")
            return
        action = d.get("action", "print")
        if action in ("print", "queue") and not core.settings().get("phone_print", True):
            self.err(h, 403, "печать с телефона выключена в программе")
            return
        o = {k: d[k] for k in ("action", "template", "copies", "gray") if k in d}
        o["copies"] = max(1, min(50, int(o.get("copies", 1))))
        self.srv.bridge.jobs.emit(paths, json.dumps(o))
        self.send(h, 200, {"ok": True, "count": len(paths)})

    def post_delete(self, h, q):
        d = self.body_json(h)
        self.send(h, 200, {"ok": True, "deleted": delete(d.get("files", []))})

    def post_queue_remove(self, h, q):
        d = self.body_json(h)
        ids = [str(x) for x in d.get("ids", [])][:100]
        self.srv.bridge.command.emit(json.dumps({"action": "queue_remove", "ids": ids}))
        self.send(h, 200, {"ok": True})

    def post_reprint(self, h, q):
        if not core.settings().get("phone_print", True):
            self.err(h, 403, "печать с телефона выключена в программе")
            return
        d = self.body_json(h)
        if not archive_item(d.get("id", "")):
            self.err(h, 404, "запись не найдена в архиве")
            return
        copies = max(1, min(50, int(d.get("copies") or 1)))
        self.srv.bridge.command.emit(json.dumps({"action": "reprint_id", "id": str(d["id"]), "copies": copies}))
        self.send(h, 200, {"ok": True})

    def post_queue_print(self, h, q):
        if not core.settings().get("phone_print", True):
            self.err(h, 403, "печать с телефона выключена в программе")
            return
        self.srv.bridge.command.emit(json.dumps({"action": "print_queue"}))
        self.send(h, 200, {"ok": True})
