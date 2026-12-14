"""Удалённая печать: телефон (страница по Wi-Fi), папки (в т. ч. Google Диск), Telegram-бот.
Все задания попадают сюда и печатаются (или ставятся в очередь) без лишних окон."""
import os, re, json, time, shutil, secrets, threading, urllib.request, urllib.parse, ssl

from PySide6.QtCore import QObject, Signal, QTimer, QThread

from . import core, jobs

TEMPLATES = [("a4", "Целиком на A4"), ("10x15", "Фото 10×15"), ("2a4", "2 фото на A4"), ("4a4", "4 фото на A4"),
             ("scan", "Документ (как скан)")]
ACTIONS = [("print", "Печатать сразу"), ("queue", "В очередь (печать позже)"), ("open", "Только открыть в программе")]
DOC_EXT = (".pdf", ".txt", ".md") + (".docx", ".doc", ".odt", ".rtf", ".xlsx", ".xls", ".csv", ".pptx", ".ppt",
                                      ".html", ".htm")


def supported(path):
    low = path.lower()
    return low.endswith(core.IMAGE_EXT) or low.endswith(DOC_EXT) or low.endswith((".heic", ".heif"))


def parse_caption(text, base=None):
    """«2 копии чб 10x15 очередь» → опции."""
    o = dict(base or {})
    t = (text or "").lower().replace("х", "x")
    m = re.search(r"(?:^|\s)(?:x|×)?\s*(\d{1,2})\s*(?:копи|шт|экз|x\b|раз)", t) or re.search(r"\bx(\d{1,2})\b", t)
    if m:
        o["copies"] = max(1, min(30, int(m.group(1))))
    if re.search(r"ч\s*/?\s*б|черно|чёрно|серый|gray|bw", t):
        o["gray"] = True
    if re.search(r"10\s*x\s*15", t):
        o["template"] = "10x15"
    elif re.search(r"\b4\s*на", t):
        o["template"] = "4a4"
    elif re.search(r"\b2\s*на", t):
        o["template"] = "2a4"
    elif re.search(r"скан|документ|лист", t):
        o["template"] = "scan"
    elif re.search(r"\b[aа]4\b", t):
        o["template"] = "a4"
    if "очеред" in t or "позже" in t:
        o["action"] = "queue"
    if "сразу" in t:
        o["action"] = "print"
    return o


# ------------------------------------------------------------------ голосовые и текстовые команды
VOICE_HELP = ("Голосом или текстом можно сказать:\n"
              "• «распечатай последнее фото, две копии»\n• «последний файл чёрно-белым»\n"
              "• «добавь последнее в очередь»\n• «напечатай очередь»\n• «сколько чернил» / «статус»")


def voice_intent(text):
    """Текст команды → {'action': print_last|queue_last|print_queue|status|help|unknown, copies, gray, template}."""
    t = (text or "").lower().replace("ё", "е")
    o = {k: v for k, v in parse_caption(t).items() if k != "action"}
    words = {"одну": 1, "один": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
             "восемь": 8, "девять": 9, "десять": 10}
    m = re.search(r"(" + "|".join(words) + r")\s+(?:копи|экземпляр|штук|раз)", t)
    if m and "copies" not in o:
        o["copies"] = words[m.group(1)]
    if re.search(r"черно[- ]?бел|в сером|без цвета", t):
        o["gray"] = True
    if re.search(r"статус|чернил|краск|сколько|состояни", t):
        act = "status"
    elif "очеред" in t and re.search(r"печата|распечат|запуст|отправ|напечат", t) and \
            not re.search(r"добав|постав|полож|отлож|последн|фото|файл", t):
        act = "print_queue"
    elif re.search(r"добав|постав|полож|отлож", t) or "очеред" in t:
        act = "queue_last"
    elif re.search(r"печат|распечат|напечат|копи|еще раз|повтор|последн", t):
        act = "print_last"
    elif re.search(r"помощ|помоги|умеешь|команд|help", t):
        act = "help"
    else:
        act = "unknown"
    o["action"] = act
    return o


def status_text():
    s = core.settings()
    ink = s.get("ink", {})
    inks = " ".join(f"{k}:{int(v)}%" for k, v in ink.items()) if isinstance(ink, dict) else ""
    return f"🖨 {core.guess_printer() or 'принтер не найден'}\nОчередь: {len(jobs.queue())}\nЧернила (оценка): {inks}"


def last_paths():
    """Последний полученный файл (телефон/Telegram/папка), иначе — последняя запись архива."""
    lp = [p for p in (core.settings().get("remote_last") or []) if os.path.isfile(p)]
    if lp:
        return lp, os.path.basename(lp[0])
    for it in jobs.archive_items()[:5]:
        f = jobs.archive_file(it)
        if f and os.path.isfile(f):
            return [f], it.get("title") or os.path.basename(f)
    return [], ""


# ------------------------------------------------------------------ сборка листов
def _photo_sheets(paths, template, dpi_hint=300):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter
    imgs = [core.load_image(p) for p in paths]
    if template == "10x15":
        paper, per = "10x15", 1
    elif template == "2a4":
        paper, per = "A4", 2
    elif template == "4a4":
        paper, per = "A4", 4
    else:
        paper, per = "A4", 1
    seq = imgs if per == 1 or len(imgs) > 1 else imgs * per
    n = max(1, -(-len(seq) // per))

    def render(i, dpi):
        land = False
        if per == 1:
            land = seq[i].width() > seq[i].height()
        sheet = core.new_sheet(paper, land, dpi)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        W, H = sheet.width(), sheet.height()
        m = 0 if paper == "10x15" else core.mm2px(5, dpi)
        g = core.mm2px(4, dpi)
        if per == 1:
            core.draw_image_in(p, seq[i], QRectF(m, m, W - 2 * m, H - 2 * m), "fill" if paper == "10x15" else "fit")
        else:
            rows = 2
            cols = 1 if per == 2 else 2
            cw, ch = (W - 2 * m - (cols - 1) * g) / cols, (H - 2 * m - (rows - 1) * g) / rows
            for k in range(per):
                j = i * per + k
                if j >= len(seq):
                    break
                r, c = divmod(k, cols)
                core.draw_image_in(p, seq[j], QRectF(m + c * (cw + g), m + r * (ch + g), cw, ch), "fill")
        p.end()
        return sheet
    return n, render, paper


def build_job(paths, o):
    """→ (count, render, PrintOptions, title)."""
    paths = [p for p in paths if os.path.isfile(p)]
    if not paths:
        raise RuntimeError("файл не найден")
    title = os.path.basename(paths[0]) + (f" и ещё {len(paths) - 1}" if len(paths) > 1 else "")
    template = o.get("template", "a4")
    imgs = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
    copies = int(o.get("copies", 1))
    gray = bool(o.get("gray", False))
    if imgs and template == "scan":
        from .docscan import auto_docscan
        pages = [auto_docscan(p, "bw" if gray else "gray") for p in imgs]

        def render(i, dpi):
            from .pages_art import fit_on_sheet
            return fit_on_sheet(pages[i], "A4", dpi, margin=5, landscape=False)
        return len(pages), render, core.PrintOptions(copies=copies, gray=True, kind="scan", title="Скан: " + title,
                                                     dialog=False), title
    if imgs and len(imgs) == len(paths):
        n, render, paper = _photo_sheets(imgs, template)
        return n, render, core.PrintOptions(paper=paper, copies=copies, gray=gray, kind="photo", title=title,
                                            borderless=paper == "10x15", dialog=False,
                                            media="Фотобумага глянцевая" if paper == "10x15" else "Обычная бумага",
                                            source=imgs[0]), title
    # документы
    import fitz
    from . import convert
    doc = fitz.open()
    for p in paths:
        low = p.lower()
        if low.endswith(".pdf"):
            doc.insert_pdf(fitz.open(p))
        elif low.endswith((".txt",)):
            pdf = convert.tmp_pdf(p)
            txt = open(p, encoding="utf-8", errors="replace").read()
            n, r = core.text_to_sheets(txt, "A4")
            jobs.sheets_to_pdf(pdf, n, r, 150, "A4")
            doc.insert_pdf(fitz.open(pdf))
        elif convert.needs_convert(p):
            doc.insert_pdf(fitz.open(convert.to_pdf(p)[0]))
        elif low.endswith(core.IMAGE_EXT):
            n, r, _ = _photo_sheets([p], "a4")
            pdf = convert.tmp_pdf(p)
            jobs.sheets_to_pdf(pdf, n, r, 200, "A4")
            doc.insert_pdf(fitz.open(pdf))
    if not doc.page_count:
        raise RuntimeError("не удалось прочитать файл")

    def render(i, dpi):
        return core.render_pdf_page(doc, i, dpi)
    return doc.page_count, render, core.PrintOptions(copies=copies, gray=gray, kind="doc", title=title, dialog=False,
                                                     source=paths[0] if len(paths) == 1 else None), title


# ------------------------------------------------------------------ центр заданий
class Hub(QObject):
    logChanged = Signal()
    openFiles = Signal(list)

    def __init__(self):
        super().__init__()
        self.busy = False
        self.pending = []

    def log(self, text):
        s = core.settings()
        lg = s.setdefault("remote_log", [])
        lg.insert(0, f"{time.strftime('%d.%m %H:%M')}  {text}")
        del lg[60:]
        s.save()
        self.logChanged.emit()

    def submit(self, paths, opts, source="", reply=None):
        """Вызывается в главном потоке."""
        self.pending.append((paths, opts, source, reply))
        QTimer.singleShot(0, self._next)

    def _next(self):
        if self.busy or not self.pending:
            return
        self.busy = True
        paths, o, source, reply = self.pending.pop(0)
        try:
            action = o.get("action", "print")
            if o.get("url"):
                from . import convert
                pdf, t = convert.web_to_pdf(o["url"])
                paths = [pdf]
            if action == "open":
                self.openFiles.emit(paths)
                self.log(f"{source}: открыто в программе — {os.path.basename(paths[0])}")
                reply and reply("📂 Открыто в программе на компьютере.")
                return
            n, render, opts, title = build_job(paths, o)
            if not o.get("url") and not o.get("is_last"):
                core.settings()["remote_last"] = list(paths)
            if action == "queue":
                with jobs.capture_mode():
                    core.print_pages(n, render, opts, None)
                self.log(f"{source}: в очередь — {title} ({n} л.)")
                reply and reply(f"🕓 Добавлено в очередь: {title}. Всего заданий: {len(jobs.queue())}.")
            else:
                ok = core.print_pages(n, render, opts, None)
                self.log(f"{source}: {'напечатано' if ok else 'ОШИБКА печати'} — {title} ({n} л. × {opts.copies})")
                reply and reply(f"✅ Напечатано: {title} — {n} л. × {opts.copies}" if ok else
                                "⚠️ Не удалось напечатать. Проверьте, что принтер включён и есть бумага.")
        except Exception as ex:
            core.log_error("remote job")
            self.log(f"{source}: ошибка — {ex}")
            reply and reply(f"⚠️ Ошибка: {ex}")
        finally:
            self.busy = False
            if self.pending:
                QTimer.singleShot(200, self._next)


def _hub_command(self, intent, source="", reply=None):
    """Голосовая/текстовая команда (главный поток)."""
    act = intent.get("action")
    if act == "status":
        reply and reply(status_text())
        return
    if act == "help" or act == "unknown":
        reply and reply(("Не понял команду. " if act == "unknown" else "") + VOICE_HELP)
        return
    if act == "print_queue":
        ids = [j["id"] for j in jobs.queue() if not (j.get("opts") or {}).get("duplex")]
        if not ids:
            reply and reply("Очередь пуста." if not jobs.queue() else
                            "В очереди только двусторонние задания — их нужно печатать у компьютера.")
            return
        done = jobs.print_queue(None, ids)
        self.log(f"{source}: напечатана очередь — {done} зад.")
        reply and reply(f"✅ Напечатано заданий из очереди: {done}. Осталось: {len(jobs.queue())}.")
        return
    paths, name = last_paths()
    if not paths:
        reply and reply("Нет последнего файла — пришлите фото или документ.")
        return
    o = {k: v for k, v in intent.items() if k in ("copies", "gray", "template")}
    o["action"] = "queue" if act == "queue_last" else "print"
    o["is_last"] = True
    if paths[0].lower().endswith(".pdf") and "template" not in o:
        o["template"] = "a4"
    reply and reply(f"{'🕓 В очередь' if act == 'queue_last' else '🖨 Печатаю'}: {name}"
                    + (f" × {o['copies']}" if o.get("copies", 1) > 1 else "") + (" ч/б" if o.get("gray") else ""))
    self.submit(paths, o, source, reply)


Hub.command = _hub_command

_hub = None


def hub():
    global _hub
    if _hub is None:
        _hub = Hub()
    return _hub


# ------------------------------------------------------------------ папки
class FolderWatcher(QObject):
    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.known = {}          # path -> (size, mtime, stable_count)
        self.done = set()

    def folders(self):
        return [f for f in core.settings().get("watch_folders", []) if f.get("on", True) and os.path.isdir(f["path"])]

    def start(self):
        self.prime()
        self.timer.start(4000)

    def stop(self):
        self.timer.stop()

    def prime(self):
        """Файлы, которые уже лежали в папке, не печатаем."""
        for f in self.folders():
            for p in self.list(f["path"]):
                self.done.add(p)

    @staticmethod
    def list(folder):
        try:
            names = os.listdir(folder)
        except OSError:
            return []
        out = []
        for n in names:
            if n.startswith((".", "~$")) or n.lower().endswith((".tmp", ".part", ".crdownload", ".ini")):
                continue
            p = os.path.join(folder, n)
            if os.path.isfile(p) and supported(p):
                out.append(p)
        return out

    def tick(self):
        for f in self.folders():
            for p in self.list(f["path"]):
                if p in self.done:
                    continue
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                prev = self.known.get(p)
                sig = (st.st_size, st.st_mtime)
                if prev and prev[:2] == sig and st.st_size > 0:
                    if prev[2] >= 1:
                        self.done.add(p)
                        self.known.pop(p, None)
                        self.fire(f, p)
                    else:
                        self.known[p] = sig + (prev[2] + 1,)
                else:
                    self.known[p] = sig + (0,)

    def fire(self, f, p):
        o = {"action": f.get("action", "print"), "template": f.get("template", "a4"),
             "copies": f.get("copies", 1), "gray": f.get("gray", False)}
        o = parse_caption(os.path.splitext(os.path.basename(p))[0], o)     # «чб x2 отчёт.pdf»
        folder = f["path"]

        def moved(msg):
            # убрать в «Напечатано», чтобы папка оставалась пустой
            if f.get("move", True) and o["action"] != "open":
                dst = os.path.join(folder, "Напечатано")
                try:
                    os.makedirs(dst, exist_ok=True)
                    shutil.move(p, os.path.join(dst, os.path.basename(p)))
                except Exception:
                    pass
        hub().submit([p], o, f"Папка «{os.path.basename(folder)}»", moved)


def find_google_drive():
    """Корень «Мой диск» Google Диска для компьютера (если установлен)."""
    cands = []
    if core.IS_WIN:
        import string
        for d in string.ascii_uppercase[3:]:
            for n in ("Мой диск", "My Drive"):
                cands.append(f"{d}:\\{n}")
        home = os.path.expanduser("~")
        cands += [os.path.join(home, "Google Drive", "Мой диск"), os.path.join(home, "Google Drive", "My Drive"),
                  os.path.join(home, "Google Drive"), os.path.join(home, "GoogleDrive")]
    else:
        home = os.path.expanduser("~")
        cands += [os.path.join(home, "Google Drive"), os.path.join(home, "GoogleDrive")]
    for c in cands:
        if os.path.isdir(c):
            return c
    return None


# ------------------------------------------------------------------ Telegram
API = "https://api.telegram.org"


class TelegramBot(QThread):
    incoming = Signal(list, str, object)   # пути, опции(json), chat_id
    command = Signal(str, object)          # команда(json), chat_id
    status = Signal(str)

    def __init__(self, token):
        super().__init__()
        self.token = token.strip()
        self.stop_flag = False
        self.ctx = ssl.create_default_context()
        self.me = ""

    def call(self, method, params=None, timeout=35):
        url = f"{API}/bot{self.token}/{method}"
        data = urllib.parse.urlencode(params or {}).encode() if params else None
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=timeout, context=self.ctx) as r:
            res = json.loads(r.read().decode("utf-8"))
        if not res.get("ok"):
            raise RuntimeError(res.get("description", "ошибка Telegram"))
        return res["result"]

    def send(self, chat, text):
        def go():
            try:
                self.call("sendMessage", {"chat_id": chat, "text": text}, 20)
            except Exception:
                core.log_error("tg send")
        threading.Thread(target=go, daemon=True).start()

    def download(self, file_id, name):
        f = self.call("getFile", {"file_id": file_id}, 30)
        url = f"{API}/file/bot{self.token}/{f['file_path']}"
        d = os.path.join(core.settings()["save_dir"] or core.default_save_dir(), "Telegram")
        os.makedirs(d, exist_ok=True)
        base = os.path.basename(name or f["file_path"])
        path = os.path.join(d, f"{time.strftime('%Y%m%d_%H%M%S')}_{base}")
        with urllib.request.urlopen(url, timeout=120, context=self.ctx) as r, open(path, "wb") as out:
            shutil.copyfileobj(r, out)
        from .phone import convert_heic
        return convert_heic(path)

    def run(self):
        s = core.settings()
        try:
            me = self.call("getMe", timeout=20)
            self.me = me.get("username", "")
            self.status.emit(f"Бот @{self.me} работает")
        except Exception as ex:
            self.status.emit(f"Не удалось подключиться: {ex}")
            return
        offset = s.get("tg_offset", 0)
        albums = {}
        while not self.stop_flag:
            try:
                ups = self.call("getUpdates", {"offset": offset, "timeout": 25,
                                               "allowed_updates": json.dumps(["message"])}, 40)
            except Exception as ex:
                self.status.emit(f"Нет связи с Telegram, повторяю… ({str(ex)[:60]})")
                for _ in range(20):
                    if self.stop_flag:
                        return
                    time.sleep(0.5)
                continue
            self.status.emit(f"Бот @{self.me} работает")
            for u in ups:
                offset = u["update_id"] + 1
                s["tg_offset"] = offset
                m = u.get("message") or {}
                try:
                    self.handle(m)
                except Exception as ex:
                    core.log_error("tg handle")
                    self.send(m.get("chat", {}).get("id"), f"⚠️ Ошибка: {ex}")

    def handle(self, m):
        s = core.settings()
        chat = (m.get("chat") or {}).get("id")
        if chat is None:
            return
        text = (m.get("text") or m.get("caption") or "").strip()
        allowed = s.setdefault("tg_chats", [])
        if chat not in [c["id"] for c in allowed]:
            code = s.get("tg_code", "")
            if code and code in text.replace(" ", ""):
                who = (m.get("from") or {}).get("first_name", "") or str(chat)
                allowed.append({"id": chat, "name": who})
                s.save()
                self.send(chat, "✅ Готово! Теперь присылайте фото и документы — они напечатаются дома.\n\n"
                                "В подписи можно написать: «2 копии», «чб», «10x15», «2 на лист», «скан», «очередь». "
                                "Ссылка на статью тоже печатается. /status — состояние принтера.")
                self.status.emit(f"Подключён: {who}")
            else:
                self.send(chat, "Это бот домашнего принтера. Отправьте код подключения из программы PrintStudio "
                                "(раздел «Удалённая печать» → Telegram).")
            return
        base = {"action": s.get("tg_action", "print"), "template": s.get("tg_template", "a4")}
        if text.startswith("/start") or text.startswith("/help"):
            self.send(chat, "Присылайте фото, PDF, Word, Excel или ссылку на статью.\nПодпись: «2 копии», «чб», "
                            "«10x15», «2 на лист», «4 на лист», «скан», «очередь».\n/status — принтер и очередь.\n\n"
                            + VOICE_HELP + "\n(голосовые понимает при ключе Gemini)")
            return
        if text.startswith("/status"):
            self.send(chat, status_text())
            return
        voice = m.get("voice") or m.get("audio")
        if voice:
            if (voice.get("file_size") or 0) > 15 * 1024 * 1024:
                self.send(chat, "Слишком длинное голосовое.")
                return
            path = self.download(voice["file_id"], "voice.ogg")
            self.send(chat, "🎤 Слушаю…")
            from . import ai
            try:
                with open(path, "rb") as f:
                    said = ai.transcribe(f.read(), voice.get("mime_type") or "audio/ogg")
            except Exception as ex:
                self.send(chat, f"⚠️ Не удалось распознать: {ex}")
                return
            intent = voice_intent(said)
            self.send(chat, f"🎤 «{said}»")
            self.command.emit(json.dumps(intent), chat)
            return
        o = parse_caption(text, base)
        if m.get("photo"):
            ph = max(m["photo"], key=lambda p: p.get("file_size", 0) or p.get("width", 0))
            path = self.download(ph["file_id"], "photo.jpg")
            self.send(chat, "📥 Получил фото, готовлю печать…")
            self.incoming.emit([path], json.dumps(o), chat)
        elif m.get("document"):
            d = m["document"]
            name = d.get("file_name") or "file"
            if not supported(name):
                self.send(chat, f"Этот формат не печатаю: {name}")
                return
            if (d.get("file_size") or 0) > 20 * 1024 * 1024:
                self.send(chat, "Файл больше 20 МБ — Telegram не даёт ботам скачивать такие. Сожмите или пришлите ссылкой.")
                return
            path = self.download(d["file_id"], name)
            self.send(chat, f"📥 Получил {name}, готовлю печать…")
            self.incoming.emit([path], json.dumps(o), chat)
        elif re.search(r"https?://\S+", text):
            url = re.search(r"https?://\S+", text).group(0)
            o["url"] = url
            self.send(chat, "🌐 Загружаю страницу (без рекламы)…")
            self.incoming.emit([], json.dumps(o), chat)
        else:
            intent = voice_intent(text)
            if intent["action"] != "unknown":
                self.command.emit(json.dumps(intent), chat)
            else:
                self.send(chat, "Пришлите фото, документ или ссылку — или команду: «распечатай последнее», "
                                "«напечатай очередь», «статус». /help — подсказка.")


class Services(QObject):
    """Запускает и держит фоновые службы."""
    tgStatus = Signal(str)

    def __init__(self):
        super().__init__()
        self.watcher = FolderWatcher()
        self.bot = None
        self.tg_text = "Выключен"

    def start_all(self):
        s = core.settings()
        if s.get("watch_folders"):
            self.watcher.start()
        if s.get("tg_enabled") and s.get("tg_token"):
            self.start_bot()

    def restart_watcher(self):
        self.watcher.stop()
        self.watcher.done.clear()
        if core.settings().get("watch_folders"):
            self.watcher.start()

    def start_bot(self):
        self.stop_bot()
        s = core.settings()
        if not s.get("tg_code"):
            s["tg_code"] = f"{secrets.randbelow(900000) + 100000}"
        self.bot = TelegramBot(s.get("tg_token", ""))
        self.bot.incoming.connect(self.on_tg)
        self.bot.command.connect(self.on_cmd)
        self.bot.status.connect(self._status)
        self.bot.start()

    def stop_bot(self):
        if self.bot:
            self.bot.stop_flag = True
            self.bot.wait(1500)
            self.bot = None
        self._status("Выключен")

    def _status(self, t):
        self.tg_text = t
        self.tgStatus.emit(t)

    def on_tg(self, paths, opts, chat):
        bot = self.bot
        hub().submit(paths, json.loads(opts), "Telegram", (lambda msg: bot.send(chat, msg)) if bot else None)


def _on_cmd(self, intent, chat):
    bot = self.bot
    hub().command(json.loads(intent), "Telegram", (lambda msg: bot.send(chat, msg)) if bot else None)


Services.on_cmd = _on_cmd

_services = None


def services():
    global _services
    if _services is None:
        _services = Services()
    return _services
