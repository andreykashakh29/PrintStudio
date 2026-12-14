"""Настоящий уровень чернил — из самого принтера по сети (IPP, запасной путь — SNMP).
Если принтер не отвечает (подключён по USB или не сообщает уровень), индикатор чернил скрывается."""
import os, re, json, socket, struct, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from . import core

CHANNELS = ("K", "C", "M", "Y")


class _Bus(QObject):
    changed = Signal()


bus = _Bus()
_busy = threading.Lock()


# ----------------------------------------------------------------- IPP
def _attr(tag, name, value):
    n, v = name.encode(), value if isinstance(value, bytes) else value.encode()
    return bytes([tag]) + struct.pack(">H", len(n)) + n + struct.pack(">H", len(v)) + v


def _ipp_request(uri):
    b = struct.pack(">BBHI", 2, 0, 0x000B, 1) + b"\x01"
    b += _attr(0x47, "attributes-charset", "utf-8")
    b += _attr(0x48, "attributes-natural-language", "en")
    b += _attr(0x45, "printer-uri", uri)
    req = ["marker-names", "marker-levels", "marker-colors", "marker-types", "printer-make-and-model"]
    b += _attr(0x44, "requested-attributes", req[0])
    for r in req[1:]:
        b += _attr(0x44, "", r)
    return b + b"\x03"


def parse_ipp(data):
    """Ответ IPP → {имя: [значения]} (только атрибуты принтера)."""
    out, i, name = {}, 8, None
    while i < len(data):
        tag = data[i]
        i += 1
        if tag == 0x03:
            break
        if tag < 0x10:          # разделитель группы
            continue
        nl = struct.unpack(">H", data[i:i + 2])[0]
        i += 2
        nm = data[i:i + nl].decode("utf-8", "replace")
        i += nl
        vl = struct.unpack(">H", data[i:i + 2])[0]
        i += 2
        raw = data[i:i + vl]
        i += vl
        if nm:
            name = nm
        if name is None:
            continue
        if tag in (0x21, 0x23) and vl == 4:
            val = struct.unpack(">i", raw)[0]
        else:
            val = raw.decode("utf-8", "replace")
        out.setdefault(name, []).append(val)
    return out


def ipp_query(host, timeout=3.0):
    for path in ("/ipp/print", "/ipp", "/ipp/printer", "/"):
        try:
            req = urllib.request.Request(f"http://{host}:631{path}", data=_ipp_request(f"ipp://{host}{path}"),
                                         headers={"Content-Type": "application/ipp"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = r.read()
            if len(d) >= 8 and struct.unpack(">H", d[2:4])[0] < 0x0400:
                a = parse_ipp(d)
                if a:
                    return a
        except Exception:
            continue
    return None


# ----------------------------------------------------------------- SNMP (запасной путь)
def _ber_len(n):
    return bytes([n]) if n < 128 else bytes([0x81, n]) if n < 256 else bytes([0x82]) + struct.pack(">H", n)


def _tlv(t, v):
    return bytes([t]) + _ber_len(len(v)) + v


def _oid_enc(oid):
    p = [int(x) for x in oid.split(".")]
    out = bytes([40 * p[0] + p[1]])
    for n in p[2:]:
        s = [n & 0x7F]
        n >>= 7
        while n:
            s.append(0x80 | (n & 0x7F))
            n >>= 7
        out += bytes(reversed(s))
    return out


def _int_enc(n):
    return _tlv(0x02, n.to_bytes(max(1, (n.bit_length() + 8) // 8), "big", signed=True))


def _read(d, i):
    t = d[i]
    ln = d[i + 1]
    i += 2
    if ln & 0x80:
        k = ln & 0x7F
        ln = int.from_bytes(d[i:i + k], "big")
        i += k
    return t, d[i:i + ln], i + ln


def _oid_dec(v):
    p = [v[0] // 40, v[0] % 40]
    n = 0
    for b in v[1:]:
        n = (n << 7) | (b & 0x7F)
        if not b & 0x80:
            p.append(n)
            n = 0
    return ".".join(map(str, p))


def _snmp_next(sock, host, oid, rid):
    vb = _tlv(0x30, _tlv(0x06, _oid_enc(oid)) + b"\x05\x00")
    pdu = _tlv(0xA1, _int_enc(rid) + _int_enc(0) + _int_enc(0) + _tlv(0x30, vb))
    sock.sendto(_tlv(0x30, _int_enc(0) + _tlv(0x04, b"public") + pdu), (host, 161))
    d, _ = sock.recvfrom(4096)
    _, msg, _ = _read(d, 0)
    i = 0
    for _ in range(2):
        _, _, i = _read(msg, i)
    _, pdu, _ = _read(msg, i)
    i = 0
    for _ in range(3):
        _, _, i = _read(pdu, i)
    _, vbl, _ = _read(pdu, i)
    _, vb1, _ = _read(vbl, 0)
    _, o, j = _read(vb1, 0)
    t, v, _ = _read(vb1, j)
    val = int.from_bytes(v, "big", signed=True) if t == 0x02 else v.decode("utf-8", "replace")
    return _oid_dec(o), val


def snmp_query(host, timeout=1.5):
    base = "1.3.6.1.2.1.43.11.1.1"
    cols = {"6": "names", "8": "max", "9": "level"}
    res = {"names": [], "max": [], "level": []}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        oid, rid = base + ".6", 1
        for _ in range(60):
            oid, val = _snmp_next(s, host, oid, rid)
            rid += 1
            if not oid.startswith(base + "."):
                break
            col = oid[len(base) + 1:].split(".")[0]
            if col in cols:
                res[cols[col]].append(val)
            elif int(col) > 9:
                break
    except Exception:
        pass
    finally:
        s.close()
    if not res["names"] or len(res["level"]) != len(res["names"]):
        return None
    lv = []
    for mx, v in zip(res["max"] or [100] * len(res["level"]), res["level"]):
        lv.append(round(v * 100 / mx) if isinstance(v, int) and v >= 0 and isinstance(mx, int) and mx > 0 else v)
    return {"marker-names": res["names"], "marker-levels": lv}


# ----------------------------------------------------------------- разбор
def _channel(name, color=""):
    n, c = str(name).lower(), str(color).lower()
    if "black" in n or "чёрн" in n or "черн" in n or "pgbk" in n or c in ("#000000", "#000"):
        return "K"
    if "cyan" in n or "голуб" in n or c.startswith("#00ffff"):
        return "C"
    if "magenta" in n or "пурпур" in n or c.startswith("#ff00ff"):
        return "M"
    if "yellow" in n or "жёлт" in n or "желт" in n or c.startswith("#ffff00"):
        return "Y"
    return None


def levels_from(attrs):
    """{'K': 0..100, ...} или None, если принтер не сообщает настоящий уровень."""
    if not attrs:
        return None
    names = attrs.get("marker-names") or []
    lv = attrs.get("marker-levels") or []
    cols = attrs.get("marker-colors") or [""] * len(names)
    out = {}
    for i, n in enumerate(names):
        if i >= len(lv):
            break
        ch = _channel(n, cols[i] if i < len(cols) else "")
        v = lv[i]
        if ch and isinstance(v, int) and 0 <= v <= 100:
            out[ch] = v
    return out if out else None


# ----------------------------------------------------------------- где принтер
def _ps(cmd):
    from .netfix import ps
    return ps(cmd)[1]


def windows_host(printer):
    """IP/имя хоста сетевого порта принтера из Windows (TCP/IP-порт или WSD)."""
    if os.name != "nt" or not printer:
        return ""
    name = printer.replace("'", "''")
    out = _ps(f"$p=Get-Printer -Name '{name}' -ErrorAction SilentlyContinue; if($p){{"
              f"$o=Get-PrinterPort -Name $p.PortName -ErrorAction SilentlyContinue; "
              f"@{{port=$p.PortName; host=[string]$o.PrinterHostAddress; desc=[string]$o.Description}}"
              f" | ConvertTo-Json -Compress}}")
    try:
        d = json.loads(out.strip() or "{}")
    except Exception:
        d = {}
    host = (d.get("host") or "").strip()
    if host:
        return host
    port = d.get("port") or ""
    m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", port)
    if m:
        return m.group(1)
    # WSD-порт: адрес хранится в свойствах устройства
    out = _ps("Get-PnpDevice -Class PrintQueue,Printer -ErrorAction SilentlyContinue | ForEach-Object { "
              "(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_PNPX_IpAddress' "
              "-ErrorAction SilentlyContinue).Data } | Select-Object -First 3")
    m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", out or "")
    return m.group(1) if m else ""


def is_usb(printer):
    if os.name != "nt" or not printer:
        return False
    out = _ps(f"(Get-Printer -Name '{printer.replace(chr(39), chr(39) * 2)}' -ErrorAction SilentlyContinue).PortName")
    return (out or "").strip().upper().startswith("USB")


def scan_lan(timeout=0.35):
    """Ищет в сети Canon с открытым IPP (порт 631)."""
    from .netfix import local_ips
    hosts = []
    for ip in local_ips():
        pre = ip.rsplit(".", 1)[0]
        hosts += [f"{pre}.{i}" for i in range(1, 255) if f"{pre}.{i}" != ip]

    def probe(h):
        try:
            with socket.create_connection((h, 631), timeout=timeout):
                return h
        except Exception:
            return None
    with ThreadPoolExecutor(64) as ex:
        found = [h for h in ex.map(probe, hosts) if h]
    for h in found:
        a = ipp_query(h, 2.0)
        mm = " ".join(map(str, (a or {}).get("printer-make-and-model", [])))
        if a and re.search(r"canon|g3\d{3}", mm, re.I):
            return h
    return ""


# ----------------------------------------------------------------- состояние
def state():
    """{'levels': {...} | None, 'time': t, 'host': str, 'why': str}"""
    return core.settings().get("ink_dev") or {}


def levels():
    """Настоящие уровни, полученные не раньше чем 3 дня назад, иначе None (индикатор скрыт)."""
    s = state()
    lv = s.get("levels")
    if lv and time.time() - s.get("time", 0) < 3 * 86400:
        return lv
    return None


def refresh(printer=None, deep=False):
    """Опросить принтер (в фоне). deep — дополнительно искать принтер по всей сети."""
    if not _busy.acquire(blocking=False):
        return

    def work():
        try:
            st = dict(state())
            host = (core.settings().get("printer_ip") or "").strip() or st.get("host") or ""
            why = ""
            attrs = ipp_query(host) if host else None
            if not attrs and not core.settings().get("printer_ip"):
                h = windows_host(printer or core.guess_printer())
                if h and h != host:
                    host, attrs = h, ipp_query(h)
            if not attrs and deep and not core.settings().get("printer_ip"):
                h = scan_lan()
                if h:
                    host, attrs = h, ipp_query(h)
            lv = levels_from(attrs)
            if not lv and host:
                lv = levels_from(snmp_query(host))
            if not host:
                why = ("Принтер подключён по USB — по USB уровень не передаётся."
                       if is_usb(printer or core.guess_printer()) else "Принтер не найден в сети.")
            elif not lv:
                why = "Принтер на связи, но не сообщает уровень чернил."
            st.update(host=host, why=why, checked=time.time())
            if lv:
                st.update(levels=lv, time=time.time())
            elif attrs is not None or not host:
                st["levels"] = None
            core.settings()["ink_dev"] = st
            core.settings().save()
        except Exception:
            core.log_error("inklevel")
        finally:
            _busy.release()
            bus.changed.emit()
    threading.Thread(target=work, daemon=True).start()
