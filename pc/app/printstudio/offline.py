"""Офлайн-библиотека языков (русский + английский): распознавание текста, орфография, перевод."""
import os, re, io, zipfile, shutil, urllib.request, ssl

from . import core

HERE = os.path.dirname(os.path.abspath(__file__))
TESSDATA = os.path.normpath(os.path.join(HERE, "..", "data", "tessdata"))


# ----------------------------------------------------------------- распознавание текста (Tesseract внутри MuPDF)
def ocr_available():
    return os.path.exists(os.path.join(TESSDATA, "rus.traineddata"))


def ocr_pil(im, lang="rus+eng"):
    """Распознаёт текст на изображении PIL. Возвращает строку."""
    import fitz
    if not ocr_available():
        raise RuntimeError("не найдены языковые файлы распознавания (переустановите программу)")
    im = im.convert("RGB")
    # для качества распознавания: текст должен быть ~300 dpi, слишком большие картинки уменьшаем
    if max(im.size) > 4200:
        k = 4200 / max(im.size)
        im = im.resize((int(im.width * k), int(im.height * k)))
    if max(im.size) < 1200:
        k = 1600 / max(im.size)
        im = im.resize((int(im.width * k), int(im.height * k)))
    b = io.BytesIO()
    im.save(b, "PNG")
    pix = fitz.Pixmap(b.getvalue())
    pdf = fitz.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=TESSDATA))
    return clean_ocr(pdf[0].get_text())


def ocr_pdf_bytes(im, dpi=300, lang="rus+eng"):
    """Страница PDF: картинка + невидимый слой текста точно поверх слов (поиск и копирование)."""
    import fitz
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=88)
    pix = fitz.Pixmap(b.getvalue())
    pix.set_dpi(int(dpi), int(dpi))
    return pix.pdfocr_tobytes(compress=True, language=lang, tessdata=TESSDATA)


def ocr_pdf_text(path, dpi=200, max_pages=40, lang="rus+eng"):
    """Текст сканированного PDF: каждая страница рендерится в картинку и распознаётся."""
    import fitz
    from PIL import Image
    out = []
    with fitz.open(path) as doc:
        for pg in list(doc)[:max_pages]:
            pix = pg.get_pixmap(dpi=dpi)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples) if pix.n < 4 else \
                Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
            out.append(ocr_pil(im, lang))
    return "\n\n".join(t for t in out if t.strip())


def ocr_qimage(q):
    return ocr_pil(core.qimage_to_pil(q))


def clean_ocr(t):
    t = t.replace("­", "")
    t = re.sub(r"-\n(\w)", r"\1", t)          # перенос слов
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


# ----------------------------------------------------------------- орфография
_spell = {}
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+(?:[-'][A-Za-zА-Яа-яЁё]+)*")


def _checker(lang):
    if lang not in _spell:
        from spellchecker import SpellChecker
        _spell[lang] = SpellChecker(language=lang, distance=2 if lang == "en" else 1)
        if lang == "ru":
            # частые слова, которых нет в словаре
            _spell[lang].word_frequency.load_words(["экг", "pdf", "принтер", "сканер", "смартфон", "онлайн",
                                                     "офлайн", "email", "wi-fi"])
        try:
            words = [w for w in core.settings().get("user_words", []) if word_lang(w) == lang]
            if words:
                _spell[lang].word_frequency.load_words(words)
        except Exception:
            pass
    return _spell[lang]


def word_lang(w):
    return "ru" if re.search("[А-Яа-яЁё]", w) else "en"


def is_misspelled(w):
    if len(w) < 3 or w.isupper() or any(ch.isdigit() for ch in w):
        return False
    lang = word_lang(w)
    c = _checker(lang)
    lw = w.lower().replace("ё", "е") if lang == "ru" else w.lower()
    if lw in c or w.lower() in c:
        return False
    if lang == "ru" and len(lw) >= 6:
        # русские окончания: «принтера», «сканером» — если основа есть в словаре, слово считаем верным
        for cut in (1, 2, 3):
            if lw[:-cut] in c:
                return False
    if lang == "en" and lw.endswith(("s", "ed", "ing")) and (lw.rstrip("s") in c or lw[:-2] in c or lw[:-3] in c):
        return False
    return True


def suggestions(w, n=6):
    c = _checker(word_lang(w))
    cand = c.candidates(w.lower()) or []
    freq = sorted(cand, key=lambda x: -c.word_usage_frequency(x))[:n]
    return [match_case(w, s) for s in freq if s != w.lower()]


def match_case(src, w):
    if src.isupper():
        return w.upper()
    if src[:1].isupper():
        return w[:1].upper() + w[1:]
    return w


def misspelled_spans(text):
    out = []
    for m in WORD_RE.finditer(text):
        if is_misspelled(m.group()):
            out.append((m.start(), m.end(), m.group()))
    return out


VOWELS = set("аеёиоуыэюяaeiouy")


def _is_transpose(a, b):
    if len(a) != len(b):
        return False
    d = [i for i in range(len(a)) if a[i] != b[i]]
    return len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]


def best_fix(w):
    """Уверенное исправление или None, если вариантов несколько похожих."""
    lang = word_lang(w)
    c = _checker(lang)
    lw = w.lower()
    if len(lw) < 4:
        return None
    cands = [x for x in (c.candidates(lw) or []) if x != lw and abs(len(x) - len(lw)) <= 1]
    if lang == "ru":   # не трогаем окончания
        cands = [x for x in cands if not (x.startswith(lw) or lw.startswith(x))]
    if not cands:
        return None

    def score(x):
        f = c.word_usage_frequency(x) or 1e-12
        if _is_transpose(lw, x):
            f *= 50
        elif len(x) == len(lw):
            f *= 2
            d = [i for i in range(len(x)) if x[i] != lw[i]]
            if len(d) == 1 and x[d[0]] in VOWELS and lw[d[0]] in VOWELS:
                f *= 20      # частая ошибка: перепутана гласная (карова → корова)
        return f
    ranked = sorted(cands, key=score, reverse=True)
    if len(ranked) > 1 and score(ranked[1]) * 4 > score(ranked[0]):
        return None
    return ranked[0]


def autocorrect(text):
    """Исправляет только уверенные опечатки, спорные оставляет подчёркнутыми. Возвращает (текст, число)."""
    fixes = 0
    parts = []
    last = 0
    for s, e, w in misspelled_spans(text):
        best = best_fix(w)
        if best:
            parts.append(text[last:s])
            parts.append(match_case(w, best))
            last = e
            fixes += 1
    parts.append(text[last:])
    return "".join(parts), fixes


# ----------------------------------------------------------------- перевод RU ↔ EN (модели Argos / CTranslate2)
MODEL_URLS = {
    "ru_en": ["https://argos-net.com/v1/translate-ru_en-1_9.argosmodel",
              "https://argosopentech.nyc3.digitaloceanspaces.com/argospm/translate-ru_en-1_9.argosmodel"],
    "en_ru": ["https://argos-net.com/v1/translate-en_ru-1_9.argosmodel",
              "https://argosopentech.nyc3.digitaloceanspaces.com/argospm/translate-en_ru-1_9.argosmodel"],
}
_tr = {}


def models_dir():
    d = os.path.join(core.data_dir(), "models")
    os.makedirs(d, exist_ok=True)
    return d


def model_path(pair):
    """Папка с моделью (внутри неё model/ и sentencepiece.model)."""
    base = os.path.join(models_dir(), pair)
    if not os.path.isdir(base):
        return None
    for root, dirs, files in os.walk(base):
        if "sentencepiece.model" in files and os.path.isdir(os.path.join(root, "model")):
            return root
    return None


def translator_ready(pair=None):
    pairs = [pair] if pair else ["ru_en", "en_ru"]
    return all(model_path(p) for p in pairs)


def install_model(pair, progress=None, src_file=None):
    """Скачивает и распаковывает модель (один раз). progress(доля 0..1)."""
    dest = os.path.join(models_dir(), pair)
    tmp = dest + ".download"
    if src_file:
        shutil.copy(src_file, tmp)
    else:
        last_err = None
        for url in MODEL_URLS[pair]:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "PrintStudio"})
                with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r, \
                        open(tmp, "wb") as f:
                    total = int(r.headers.get("Content-Length") or 0)
                    got = 0
                    while True:
                        chunk = r.read(1 << 16)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if progress and total:
                            progress(got / total)
                last_err = None
                break
            except Exception as ex:
                last_err = ex
        if last_err:
            raise RuntimeError(f"не удалось скачать модель перевода: {last_err}")
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(dest)
    os.remove(tmp)
    if not model_path(pair):
        raise RuntimeError("файл модели повреждён")
    _tr.pop(pair, None)
    return True


def _load(pair):
    if pair not in _tr:
        import ctranslate2, sentencepiece
        p = model_path(pair)
        if not p:
            raise RuntimeError("офлайн-переводчик не установлен (Настройки → Офлайн-библиотека)")
        sp = sentencepiece.SentencePieceProcessor(model_file=os.path.join(p, "sentencepiece.model"))
        tr = ctranslate2.Translator(os.path.join(p, "model"), device="cpu", inter_threads=1,
                                    intra_threads=max(1, (os.cpu_count() or 2) - 1))
        _tr[pair] = (sp, tr)
    return _tr[pair]


SENT_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁ0-9«\"(])")


def translate(text, to_lang):
    """to_lang: 'en' или 'ru'. Направление определяется по языку исходного текста."""
    src = "ru" if len(re.findall("[А-Яа-яЁё]", text)) >= len(re.findall("[A-Za-z]", text)) else "en"
    if src == to_lang:
        return text
    sp, tr = _load(f"{src}_{to_lang}")
    out_lines = []
    for line in text.split("\n"):
        if not line.strip():
            out_lines.append(line)
            continue
        sents = [s for s in SENT_RE.split(line.strip()) if s]
        toks = [sp.encode(s, out_type=str) for s in sents]
        res = tr.translate_batch(toks, beam_size=2, max_decoding_length=512)
        out_lines.append(" ".join(sp.decode(r.hypotheses[0]) for r in res))
    return "\n".join(out_lines)


LANG_CODES = {"английский": "en", "русский": "ru"}
