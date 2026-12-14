"""Приём фото со смартфона по Wi-Fi: в программе QR-код → телефон открывает страницу → выбирает фото.
Работает с любым телефоном (Android/iPhone) без приложений; из Google Фото — кнопкой «Поделиться» → браузер
или через выбор файлов на странице (Google Фото показывается в списке источников)."""
import os, io, socket, secrets, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget

from . import core

PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PrintStudio — отправка фото</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#F4F6FA;color:#16181D}
.wrap{max-width:520px;margin:0 auto;padding:22px 18px}
h1{font-size:22px;margin:4px 0 4px}p{color:#5B6372;margin:0 0 18px;font-size:15px}
.pick{display:block;background:ACC;color:#fff;text-align:center;padding:20px;border-radius:16px;font-size:18px;font-weight:600}
#f,#v{display:none}.app{background:#16181D;margin-bottom:12px;padding:14px;font-size:16px;text-decoration:none}.list{margin-top:18px}
.mic{background:#16723A;margin-top:10px;padding:14px;font-size:16px}#vs{margin-top:8px;font-size:14px;color:#333;min-height:18px}
.opts{background:#fff;border-radius:14px;padding:12px 14px;margin-bottom:14px;box-shadow:0 1px 3px #0001;display:grid;grid-template-columns:1fr 1fr;gap:10px}
.opts label{font-size:13px;color:#5B6372;display:block;margin-bottom:4px}.opts select,.opts input[type=number]{width:100%;font-size:16px;padding:8px;border:1px solid #D6DBE4;border-radius:10px;background:#fff}
.full{grid-column:1/3}.chk{display:flex;align-items:center;gap:8px;font-size:15px;padding-top:18px}
.item{display:flex;align-items:center;gap:12px;background:#fff;border-radius:12px;padding:8px;margin-bottom:8px;box-shadow:0 1px 3px #0001}
.item img{width:52px;height:52px;object-fit:cover;border-radius:8px;background:#eee}
.bar{height:6px;background:#E3E7EE;border-radius:3px;overflow:hidden;flex:1}.bar i{display:block;height:100%;width:0;background:ACC;transition:width .2s}
.ok{color:#16723A;font-weight:600}.err{color:#B42318}.name{font-size:13px;color:#5B6372;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:150px}
.tip{font-size:13px;color:#5B6372;margin-top:22px;line-height:1.5}
</style></head><body><div class="wrap">
<h1>📷 Отправить на компьютер</h1>
<p>Фото появятся в PrintStudio сразу после отправки.</p>
<a class="pick app" href="APPLINK">📲 Подключить приложение PrintStudio</a>
OPTS<label class="pick">Выбрать фото или файл<input id="f" type="file" accept="image/*,application/pdf,.doc,.docx,.xls,.xlsx,.txt" multiple></label>
MIC<div class="list" id="list"></div>
<div class="tip">💡 <b>Google Фото:</b> в окне выбора нажмите «Обзор» / «Google Фото» (Android) или откройте
Google Фото → выберите снимки → «Поделиться» → «Сохранить на устройство», затем выберите их здесь.</div>
</div><script>
const T="TOKEN";
document.getElementById('f').onchange=async e=>{
 for(const file of e.target.files){
  const row=document.createElement('div');row.className='item';
  const img=document.createElement('img');if(file.type.startsWith('image/'))img.src=URL.createObjectURL(file);
  const nm=document.createElement('div');nm.className='name';nm.textContent=file.name;
  const bar=document.createElement('div');bar.className='bar';bar.innerHTML='<i></i>';
  const st=document.createElement('span');row.append(img,nm,bar,st);document.getElementById('list').prepend(row);
  await new Promise(res=>{const x=new XMLHttpRequest();x.open('POST','/upload?t='+T);
   x.setRequestHeader('X-Name',encodeURIComponent(file.name));
   const g=id=>document.getElementById(id);
   if(g('act'))x.setRequestHeader('X-Opts',encodeURIComponent(JSON.stringify({action:g('act').value,template:g('tpl').value,copies:+g('cp').value||1,gray:g('gr').checked})));
   x.upload.onprogress=ev=>{if(ev.lengthComputable)bar.firstChild.style.width=(ev.loaded/ev.total*100)+'%'};
   x.onload=()=>{if(x.status==200){bar.firstChild.style.width='100%';st.textContent=x.responseText=='queued'?'в печать ✓':'✓';st.className='ok'}else{st.textContent='ошибка';st.className='err'}res()};
   x.onerror=()=>{st.textContent='нет связи';st.className='err';res()};x.send(file)});
 }
 e.target.value='';
};
const v=document.getElementById('v');if(v)v.onchange=e=>{const file=e.target.files[0];if(!file)return;
 const vs=document.getElementById('vs');vs.textContent='🎤 Отправляю…';
 const x=new XMLHttpRequest();x.open('POST','/voice?t='+T);x.setRequestHeader('X-Name',encodeURIComponent(file.name));
 x.setRequestHeader('X-Mime',file.type||'audio/mp4');
 x.onload=()=>{vs.textContent=x.status==200?x.responseText:'ошибка: '+x.responseText};x.onerror=()=>{vs.textContent='нет связи'};
 x.send(file);e.target.value=''};
</script></body></html>"""


MIC = """<label class="pick mic">🎤 Голосовая команда<input id="v" type="file" accept="audio/*" capture></label><div id="vs">Например: «распечатай последнее фото две копии», «напечатай очередь»</div>"""
OPTS = """<div class="opts"><div class="full"><label>Что сделать</label><select id="act"><option value="open">Открыть в программе</option><option value="print">Сразу напечатать</option><option value="queue">В очередь (напечатать позже)</option></select></div><div><label>Как</label><select id="tpl"><option value="a4">Целиком на A4</option><option value="10x15">Фото 10×15</option><option value="2a4">2 фото на A4</option><option value="4a4">4 фото на A4</option><option value="scan">Документ (как скан)</option></select></div><div><label>Копии</label><input id="cp" type="number" min="1" max="20" value="1"></div><label class="chk full"><input id="gr" type="checkbox"> Чёрно-белая</label></div>"""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"
    finally:
        s.close()


def inbox_dir():
    from . import base
    d = os.path.join(base.base_dir(), base.FROM_PHONE)
    os.makedirs(d, exist_ok=True)
    return d


class Bridge(QObject):
    received = Signal(str)
    job = Signal(str, str)
    command = Signal(str)
    stored = Signal(str)                 # файл сохранён в общую базу из приложения
    jobs = Signal(list, str)             # печать файлов базы: пути, опции(json)
    pair = Signal(str, object, object)   # устройство, {"ok"}, threading.Event — спросить на ПК


class PhoneServer:
    def __init__(self):
        self.bridge = Bridge()
        st = core.settings()
        if not st.get("phone_token"):
            st["phone_token"] = secrets.token_urlsafe(6)
        self.token = st["phone_token"]
        self.httpd = None
        self.port = None
        self.discovery = None

    @property
    def running(self):
        return self.httpd is not None

    def url(self):
        return f"http://{lan_ip()}:{self.port}/?t={self.token}"

    def start(self):
        if self.httpd:
            return
        srv = self
        from . import base
        api = base.Api(self)

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"
            def log_message(self, *a):
                pass

            def _ok_token(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return q.get("t", [""])[0] == srv.token

            def do_OPTIONS(self):
                api.handle(self, "OPTIONS")

            def do_GET(self):
                if self.path.startswith("/api/"):
                    api.handle(self, "GET")
                    return
                if not self._ok_token():
                    self.send_error(403)
                    return
                allow = core.settings().get("phone_print", True)
                body = PAGE.replace("OPTS", OPTS if allow else "").replace("MIC", MIC if allow else "")
                link = f"printstudio://pair?h={lan_ip()}&p={srv.port}&t={srv.token}"
                body = body.replace("APPLINK", link)
                body = body.replace("TOKEN", srv.token).replace("ACC", core.palette()["accent"])
                body = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _reply(self, code, text):
                b = text.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_voice(self):
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 20 * 1024 * 1024 or not core.settings().get("phone_print", True):
                    self._reply(413 if n > 0 else 400, "команды отключены или файл слишком большой")
                    return
                data = self.rfile.read(n)
                mime = (self.headers.get("X-Mime") or "audio/mp4").split(";")[0]
                if mime in ("audio/x-m4a", "audio/m4a"):
                    mime = "audio/mp4"
                try:
                    from . import ai, remote
                    said = ai.transcribe(data, mime)
                    intent = remote.voice_intent(said)
                except Exception as ex:
                    self._reply(500, f"не удалось распознать: {ex}")
                    return
                import json as _json
                srv.bridge.command.emit(_json.dumps(intent))
                what = {"print_last": "печатаю последний файл", "queue_last": "ставлю последний файл в очередь",
                        "print_queue": "печатаю очередь", "status": "статус — в журнале программы",
                        "help": "подсказка", "unknown": "команда не понята"}[intent["action"]]
                self._reply(200, f"🎤 «{said}» → {what}")

            def do_POST(self):
                if self.path.startswith("/api/"):
                    api.handle(self, "POST")
                    return
                if self._ok_token() and self.path.startswith("/voice"):
                    self.do_voice()
                    return
                if not self._ok_token() or not self.path.startswith("/upload"):
                    self.send_error(403)
                    return
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 300 * 1024 * 1024:
                    self.send_error(413)
                    return
                name = urllib.parse.unquote(self.headers.get("X-Name") or "photo.jpg")
                name = os.path.basename(name).replace("\\", "_") or "photo.jpg"
                base, ext = os.path.splitext(name)
                from .remote import DOC_EXT
                if ext.lower() not in core.IMAGE_EXT + DOC_EXT + (".heic", ".heif"):
                    ext = ".jpg"
                path = os.path.join(inbox_dir(), f"{time.strftime('%Y%m%d_%H%M%S')}_{base[:60]}{ext}")
                left = n
                with open(path, "wb") as f:
                    while left > 0:
                        chunk = self.rfile.read(min(left, 1 << 16))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                path = convert_heic(path)
                opts = urllib.parse.unquote(self.headers.get("X-Opts") or "")
                act = ""
                try:
                    import json as _json
                    act = _json.loads(opts).get("action", "") if opts else ""
                except Exception:
                    opts = ""
                remote = act in ("print", "queue") and core.settings().get("phone_print", True)
                resp = b"queued" if remote else b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)
                if remote:
                    srv.bridge.job.emit(path, opts)
                else:
                    srv.bridge.received.emit(path)

        for port in (8765, 8766, 8780, 8790, 0):
            try:
                self.httpd = ThreadingHTTPServer(("0.0.0.0", port), H)
                break
            except OSError:
                continue
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        try:
            self.discovery = base.Discovery(lambda: self.port)
            self.discovery.start()
        except OSError:
            self.discovery = None
            core.log_error("discovery")

    def stop(self):
        if self.discovery:
            self.discovery.stop()
            self.discovery = None
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


def convert_heic(path):
    """iPhone присылает HEIC — пробуем открыть; если Pillow не умеет, оставляем как есть."""
    if not path.lower().endswith((".heic", ".heif")):
        return path
    try:
        from PIL import Image
        im = Image.open(path)
        new = os.path.splitext(path)[0] + ".jpg"
        im.convert("RGB").save(new, quality=95)
        os.remove(path)
        return new
    except Exception:
        return path


_server = None


def server():
    global _server
    if _server is None:
        _server = PhoneServer()
    return _server


def qr_pixmap(text, size=260):
    import segno
    b = io.BytesIO()
    segno.make(text, error="m").save(b, kind="png", scale=10, border=2)
    img = QImage.fromData(b.getvalue())
    return QPixmap.fromImage(img).scaled(size, size, Qt.KeepAspectRatio, Qt.FastTransformation)


class PhoneDialog(QDialog):
    """Окно с QR-кодом. on_files(list_of_paths) — куда отдавать принятые файлы."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Фото с телефона")
        self.setMinimumWidth(460)
        srv = server()
        try:
            srv.start()
        except Exception as ex:
            core.log_error("phone server")
        lay = QVBoxLayout(self)
        t = QLabel("<b style='font-size:13pt'>Отправьте фото с телефона</b>")
        lay.addWidget(t)
        steps = QLabel("1. Телефон и компьютер — в одной сети Wi-Fi.<br>"
                       "2. Наведите камеру телефона на код и откройте ссылку.<br>"
                       "3. Нажмите «Выбрать фото» (или Google Фото) — снимки появятся здесь.")
        steps.setWordWrap(True)
        lay.addWidget(steps)
        qr = QLabel()
        qr.setAlignment(Qt.AlignCenter)
        if srv.running:
            qr.setPixmap(qr_pixmap(srv.url()))
        lay.addWidget(qr)
        url = QLabel(f"<span style='color:gray'>или введите в браузере телефона:</span><br><b>{srv.url() if srv.running else '—'}</b>")
        url.setAlignment(Qt.AlignCenter)
        url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(url)
        fw = QLabel("Если Windows спросит про брандмауэр — разрешите доступ в <b>частных сетях</b>.")
        fw.setWordWrap(True)
        fw.setObjectName("Muted")
        lay.addWidget(fw)
        self.count = QLabel("Получено: 0")
        lay.addWidget(self.count)
        self.list = QListWidget()
        self.list.setMaximumHeight(110)
        lay.addWidget(self.list)
        hint = QLabel("Фото сразу попадают в раздел «Фото». Окно можно закрыть — приём продолжится.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        row = QHBoxLayout()
        opn = QPushButton("Открыть папку")
        opn.clicked.connect(lambda: core.open_path(inbox_dir()))
        row.addWidget(opn)
        row.addStretch(1)
        close = QPushButton("Готово")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        self.total = 0
        srv.bridge.received.connect(self.got, Qt.QueuedConnection)

    def got(self, path):
        self.total += 1
        self.count.setText(f"Получено: {self.total}")
        self.list.insertItem(0, os.path.basename(path))

    def done(self, r):
        try:
            server().bridge.received.disconnect(self.got)
        except Exception:
            pass
        super().done(r)
