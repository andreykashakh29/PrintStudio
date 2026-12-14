"""Нейросети: Gemini (основная), GPT, DeepSeek, Claude, Kimi. Простые HTTP-запросы без лишних библиотек."""
import json, base64, ssl, time, socket, re, urllib.request, urllib.error

from . import core

PROVIDERS = {
    "gemini": {"name": "Google Gemini", "vision": True, "site": "https://aistudio.google.com/apikey"},
    "openai": {"name": "OpenAI GPT", "vision": True, "site": "https://platform.openai.com/api-keys"},
    "deepseek": {"name": "DeepSeek", "vision": False, "site": "https://platform.deepseek.com/api_keys"},
    "claude": {"name": "Anthropic Claude", "vision": True, "site": "https://console.anthropic.com/settings/keys"},
    "kimi": {"name": "Moonshot Kimi", "vision": True, "site": "https://platform.moonshot.ai/console/api-keys"},
}

SYSTEM = ("Ты помощник в программе для печати документов. Отвечай только готовым результатом, "
          "без пояснений, без кавычек и без markdown-разметки.")


def task_prompt(task, text, extra="", table=False):
    tbl = (" Сохрани формат таблицы: строки с новой строки, ячейки разделены символом |." if table else "")
    t = {
        "Исправить ошибки": "Исправь орфографические, пунктуационные и грамматические ошибки, не меняя смысл и стиль.",
        "Переписать проще": "Перепиши текст проще и понятнее, сохрани смысл и примерно ту же длину.",
        "Деловой стиль": "Перепиши текст в официально-деловом стиле.",
        "Сократить": "Сократи текст примерно вдвое, сохранив главное.",
        "Перевести": f"Переведи текст на {extra} язык.",
        "Резюме": "Сделай краткое резюме текста в 3–6 пунктах.",
        "custom": extra,
    }.get(task, task)
    return f"{t}{tbl}\n\nТекст:\n{text}"


def _post(url, body, headers, timeout=90, tries=3):
    """POST с автоповтором: при перегрузке сервиса (500/502/503/504) и обрывах связи — до 3 попыток."""
    data = json.dumps(body).encode("utf-8")
    ctx = ssl.create_default_context()
    last = None
    for attempt in range(tries):
        if attempt:
            time.sleep(2 * attempt + 1)
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8"))
                msg = msg.get("error", msg)
                if isinstance(msg, dict):
                    msg = msg.get("message", str(msg))
            except Exception:
                msg = str(e)
            msg = str(msg)[:400]
            if e.code in (500, 502, 503, 504):
                last = RuntimeError(f"сервис перегружен ({e.code}), повторил {tries} раза. Попробуйте через минуту "
                                    f"или выберите другую нейросеть. Для распознавания и перевода можно использовать "
                                    f"кнопки «Без интернета».")
                continue
            if e.code in (401, 403):
                raise RuntimeError(f"ключ API не подходит ({e.code}). Проверьте его в Настройках.\n{msg}")
            if e.code == 404:
                raise RuntimeError(f"модель не найдена (404). Проверьте название модели в Настройках.\n{msg}")
            if e.code == 429:
                raise RuntimeError("лимит запросов исчерпан (429): у бесплатного ключа ограничение в минуту/день, "
                                   f"либо на счёте нет средств.\n{msg}")
            raise RuntimeError(f"ошибка сервиса {e.code}: {msg}")
        except (socket.timeout, TimeoutError):
            last = RuntimeError("сервис долго не отвечает. Проверьте интернет или попробуйте ещё раз.")
            continue
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                last = RuntimeError("сервис долго не отвечает. Проверьте интернет или попробуйте ещё раз.")
                continue
            raise RuntimeError(f"нет связи с интернетом или сервис недоступен ({e.reason}). "
                               "Распознавание, орфография и перевод работают и без интернета.")
    raise last


def clean_model(prov, model):
    m = (model or "").strip()
    if not m or re.search(r"\s", m) or not re.fullmatch(r"[A-Za-z0-9._:/-]+", m):
        return core.DEFAULTS["ai_models"][prov]
    return m


def ask_ai(prompt, image_jpeg=None, provider=None):
    s = core.settings()
    prov = provider or s["ai_provider"]
    key = (s["ai_keys"] or {}).get(prov, "").strip()
    model = clean_model(prov, (s["ai_models"] or {}).get(prov))
    if not key:
        raise RuntimeError(f"не задан ключ API для {PROVIDERS[prov]['name']}. Откройте «Настройки» → «Нейросети».")
    if image_jpeg is not None and not PROVIDERS[prov]["vision"]:
        raise RuntimeError(f"{PROVIDERS[prov]['name']} не умеет читать изображения. Выберите Gemini в настройках.")
    b64 = base64.b64encode(image_jpeg).decode() if image_jpeg is not None else None

    if prov == "gemini":
        parts = [{"text": SYSTEM + "\n\n" + prompt}]
        if b64:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        r = _post(url, {"contents": [{"role": "user", "parts": parts}]}, {"x-goog-api-key": key})
        try:
            return "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"]).strip()
        except Exception:
            raise RuntimeError("Gemini не вернул ответ (возможно, сработал фильтр безопасности).")

    if prov == "claude":
        content = [{"type": "text", "text": prompt}]
        if b64:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}})
        r = _post("https://api.anthropic.com/v1/messages",
                  {"model": model, "max_tokens": 4096, "system": SYSTEM, "messages": [{"role": "user", "content": content}]},
                  {"x-api-key": key, "anthropic-version": "2023-06-01"})
        return "".join(c.get("text", "") for c in r.get("content", [])).strip()

    # OpenAI-совместимые: GPT, DeepSeek, Kimi
    base = {"openai": "https://api.openai.com/v1", "deepseek": "https://api.deepseek.com",
            "kimi": "https://api.moonshot.ai/v1"}[prov]
    if b64:
        user = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]
    else:
        user = prompt
    r = _post(base + "/chat/completions",
              {"model": model, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]},
              {"Authorization": f"Bearer {key}"})
    return r["choices"][0]["message"]["content"].strip()


def ocr_image(jpeg_bytes):
    return ask_ai("Распознай весь текст на изображении. Сохрани абзацы и порядок строк. "
                  "Таблицы оформи строками, ячейки раздели символом |. Верни только текст.", jpeg_bytes)


IMAGE_MODELS = ["gemini-3.1-flash-image", "gemini-3.1-flash-image-preview", "gemini-3-pro-image",
                "gemini-2.5-flash-image"]
ASPECTS = {"1:1": "1024x1024", "3:4": "1024x1536", "4:3": "1536x1024", "2:3": "1024x1536", "3:2": "1536x1024",
           "9:16": "1024x1536", "16:9": "1536x1024"}


def generate_image(prompt, aspect="3:4", ref_jpeg=None, provider=None):
    """Картинка от нейросети. Возвращает bytes (PNG/JPEG). Gemini (Nano Banana) или OpenAI."""
    s = core.settings()
    prov = provider or s.get("image_provider") or ("gemini" if (s["ai_keys"] or {}).get("gemini") else "openai")
    key = (s["ai_keys"] or {}).get(prov, "").strip()
    if prov not in ("gemini", "openai"):
        raise RuntimeError("картинки умеют рисовать Gemini (Nano Banana) и OpenAI. Укажите ключ одной из них в Настройках.")
    if not key:
        raise RuntimeError(f"не задан ключ API для {PROVIDERS[prov]['name']}. Откройте «Настройки» → «Нейросети».")
    if prov == "gemini":
        own = (s.get("image_model") or "").strip()
        models = ([own] if own else []) + [m for m in IMAGE_MODELS if m != own]
        parts = [{"text": prompt}]
        if ref_jpeg:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(ref_jpeg).decode()}})
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
        last = None
        for m in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            try:
                r = _post(url, body, {"x-goog-api-key": key}, timeout=180, tries=2)
            except RuntimeError as ex:
                last = ex
                if "404" in str(ex) or "not supported" in str(ex).lower() or "imageConfig" in str(ex):
                    continue
                raise
            texts = []
            for c in r.get("candidates", []):
                for p in (c.get("content") or {}).get("parts", []):
                    d = p.get("inline_data") or p.get("inlineData")
                    if d and d.get("data"):
                        if own != m:
                            s["image_model"] = m
                        return base64.b64decode(d["data"])
                    if p.get("text"):
                        texts.append(p["text"])
            raise RuntimeError("нейросеть не вернула картинку" + (f": {' '.join(texts)[:300]}" if texts else
                                                                    " (возможно, сработал фильтр безопасности)."))
        raise last or RuntimeError("нет доступной модели для картинок")
    body = {"model": s.get("image_model_openai") or "gpt-image-1", "prompt": prompt,
            "size": ASPECTS.get(aspect, "1024x1024"), "n": 1}
    r = _post("https://api.openai.com/v1/images/generations", body, {"Authorization": f"Bearer {key}"}, timeout=180,
              tries=2)
    d = (r.get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        with urllib.request.urlopen(d["url"], timeout=60) as resp:
            return resp.read()
    raise RuntimeError("OpenAI не вернул картинку")


def transcribe(audio, mime="audio/ogg"):
    """Голосовое сообщение → текст (Gemini понимает аудио). Нужен ключ Gemini."""
    s = core.settings()
    key = (s["ai_keys"] or {}).get("gemini", "").strip()
    if not key:
        raise RuntimeError("для голосовых команд нужен ключ Gemini (Настройки → Нейросети)")
    model = clean_model("gemini", (s["ai_models"] or {}).get("gemini"))
    b64 = base64.b64encode(audio).decode()
    parts = [{"text": "Это короткая голосовая команда для домашнего принтера на русском языке. "
                      "Запиши дословно, что сказано, одной строкой, без пояснений и кавычек."},
             {"inline_data": {"mime_type": mime, "data": b64}}]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = _post(url, {"contents": [{"role": "user", "parts": parts}]}, {"x-goog-api-key": key})
    try:
        return "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"]).strip().strip('"«»')
    except Exception:
        raise RuntimeError("не удалось распознать речь")
