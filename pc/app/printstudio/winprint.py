"""Настройки драйвера Windows: тип бумаги и черновое качество через DEVMODE.

Qt не умеет выбирать тип бумаги в драйвере, поэтому перед печатью мы временно меняем
пользовательские настройки принтера по умолчанию (PRINTER_INFO_9), Qt берёт их при
создании задания, а после начала печати прежние значения возвращаются.
"""
import contextlib
import ctypes
import sys

DM_PRINTQUALITY = 0x00000400
DM_MEDIATYPE = 0x02000000
DMRES_DRAFT = -1
DC_MEDIATYPENAMES = 34
DC_MEDIATYPES = 35
PRINTER_ACCESS_USE = 0x00000008

OFF_FIELDS = 72
OFF_QUALITY = 90
OFF_MEDIA = 196

# ключевые слова для поиска типа бумаги в списке драйвера (англ. и рус. драйверы Canon)
MEDIA_KEYS = {
    "Обычная бумага": (["plain", "обычн"], ["hagaki", "envelope", "конверт"]),
    "Фотобумага глянцевая": (["glossy", "глянц"], ["semi", "полу", "matte", "мат"]),
    "Фотобумага матовая": (["matte", "матов"], []),
    "Плотная / открытки": (["card", "hagaki", "открыт", "плотн", "fine art", "heavy"], []),
    "Конверт": (["envelope", "конверт"], []),
}

_cache = {}


def available():
    return sys.platform == "win32"


def _ws():
    return ctypes.WinDLL("winspool.drv", use_last_error=True)


def media_types(printer):
    """[(id, name)] типов бумаги, которые знает драйвер."""
    if printer in _cache:
        return _cache[printer]
    if not available() or not printer:
        return []
    res = []
    try:
        ws = _ws()
        f = ws.DeviceCapabilitiesW
        f.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ushort, ctypes.c_void_p, ctypes.c_void_p]
        f.restype = ctypes.c_int
        n = f(printer, None, DC_MEDIATYPES, None, None)
        if n > 0:
            ids = (ctypes.c_uint32 * n)()
            f(printer, None, DC_MEDIATYPES, ids, None)
            names = ctypes.create_unicode_buffer(64 * n)
            f(printer, None, DC_MEDIATYPENAMES, names, None)
            raw = ctypes.wstring_at(ctypes.addressof(names), 64 * n)
            for i in range(n):
                nm = raw[i * 64:(i + 1) * 64].split("\0", 1)[0]
                res.append((int(ids[i]), nm))
    except Exception:
        res = []
    _cache[printer] = res
    return res


def match_media(printer, media):
    """id типа бумаги драйвера для нашего названия бумаги или None."""
    keys = MEDIA_KEYS.get(media)
    if not keys:
        return None
    want, avoid = keys
    best = None
    for mid, name in media_types(printer):
        n = name.lower()
        if not any(w in n for w in want):
            continue
        score = 10 - len(n) / 20
        if any(a in n for a in avoid):
            score -= 20
        if best is None or score > best[0]:
            best = (score, mid, name)
    return (best[1], best[2]) if best and best[0] > -5 else None


def _get_devmode(ws, h):
    for level in (9, 8, 2):
        need = ctypes.c_uint32(0)
        ws.GetPrinterW(h, level, None, 0, ctypes.byref(need))
        if not need.value:
            continue
        buf = ctypes.create_string_buffer(need.value)
        if not ws.GetPrinterW(h, level, buf, need.value, ctypes.byref(need)):
            continue
        if level == 2:
            ptr = ctypes.cast(ctypes.addressof(buf) + 7 * ctypes.sizeof(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p))[0]
        else:
            ptr = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        if not ptr:
            continue
        size = ctypes.c_uint16.from_address(ptr + 68).value
        extra = ctypes.c_uint16.from_address(ptr + 70).value
        return bytearray(ctypes.string_at(ptr, size + extra)), level
    return None, None


def _set_devmode(ws, h, dm):
    if dm is None:          # убрать личные настройки — драйвер вернётся к общим
        info = (ctypes.c_void_p * 1)(None)
        return bool(ws.SetPrinterW(h, 9, info, 0))
    buf = ctypes.create_string_buffer(bytes(dm), len(dm))
    info = (ctypes.c_void_p * 1)(ctypes.addressof(buf))
    return bool(ws.SetPrinterW(h, 9, info, 0))


@contextlib.contextmanager
def driver_settings(printer, media=None, draft=False):
    """Временно выставляет тип бумаги и черновое качество в настройках драйвера.
    Возвращает строку-описание того, что удалось выставить (или "")."""
    state = {"note": ""}
    if not available() or not printer or (not media and not draft):
        yield state
        return
    ws = h = old = None
    restore = False
    try:
        ws = _ws()
        h = ctypes.c_void_p()

        class PD(ctypes.Structure):
            _fields_ = [("pDatatype", ctypes.c_wchar_p), ("pDevMode", ctypes.c_void_p),
                        ("DesiredAccess", ctypes.c_uint32)]
        pd = PD(None, None, PRINTER_ACCESS_USE)
        if not ws.OpenPrinterW(ctypes.c_wchar_p(printer), ctypes.byref(h), ctypes.byref(pd)):
            h = None
        else:
            dm, level = _get_devmode(ws, h)
            if dm and len(dm) > OFF_MEDIA + 4:
                old = bytes(dm) if level == 9 else None
                fields = int.from_bytes(dm[OFF_FIELDS:OFF_FIELDS + 4], "little")
                notes = []
                if media:
                    m = match_media(printer, media)
                    if m:
                        dm[OFF_MEDIA:OFF_MEDIA + 4] = int(m[0]).to_bytes(4, "little")
                        fields |= DM_MEDIATYPE
                        notes.append(m[1])
                if draft:
                    dm[OFF_QUALITY:OFF_QUALITY + 2] = DMRES_DRAFT.to_bytes(2, "little", signed=True)
                    fields |= DM_PRINTQUALITY
                    notes.append("черновик")
                dm[OFF_FIELDS:OFF_FIELDS + 4] = fields.to_bytes(4, "little")
                if notes and _set_devmode(ws, h, dm):
                    state["note"] = ", ".join(notes)
                    restore = True
    except Exception:
        restore = False
    try:
        yield state
    finally:
        try:
            if ws and h:
                if restore:
                    _set_devmode(ws, h, old)
                ws.ClosePrinter(h)
        except Exception:
            pass
