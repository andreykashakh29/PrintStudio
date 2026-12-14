"""Пакетная подача файлов: папка целиком или ZIP-архив → список файлов для печати (как в Print Conductor)."""
import os, re, zipfile, tempfile, shutil

from . import core

LIMIT = 500


def _exts():
    from . import remote
    ex = set(e.lower() for e in tuple(remote.DOC_EXT) + tuple(core.IMAGE_EXT) + tuple(core.PDF_EXT))
    return tuple(ex)


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _tmp_root():
    d = os.path.join(core.data_dir(), "zip_tmp")
    os.makedirs(d, exist_ok=True)
    return d


def cleanup_old(days=2):
    """Убрать распакованные архивы старше нескольких дней."""
    import time
    root = _tmp_root()
    for n in os.listdir(root):
        p = os.path.join(root, n)
        try:
            if time.time() - os.path.getmtime(p) > days * 86400:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


def unzip(path):
    """Распаковать ZIP во временную папку (защита от путей вне папки). Возвращает путь или ''."""
    cleanup_old()
    dest = tempfile.mkdtemp(prefix="z_", dir=_tmp_root())
    root = os.path.realpath(dest)
    try:
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                target = os.path.realpath(os.path.join(dest, info.filename))
                if not (target == root or target.startswith(root + os.sep)):
                    continue
                if info.file_size > 300 * 1024 * 1024:
                    continue
                z.extract(info, dest)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        return ""
    return dest


def expand(paths):
    """Файлы остаются, папки и ZIP раскрываются (по алфавиту с учётом чисел: 2.pdf раньше 10.pdf)."""
    ok = _exts()
    out = []

    def walk(folder):
        found = []
        for base, dirs, files in os.walk(folder):
            dirs[:] = sorted([d for d in dirs if not d.startswith((".", "__MACOSX"))], key=_natural)
            for f in sorted(files, key=_natural):
                if f.startswith((".", "~$")) or not f.lower().endswith(ok):
                    continue
                found.append(os.path.join(base, f))
        return found

    for p in paths:
        if os.path.isdir(p):
            out += walk(p)
        elif p.lower().endswith(".zip") and zipfile.is_zipfile(p):
            d = unzip(p)
            if d:
                out += walk(d)
        else:
            out.append(p)
    return out[:LIMIT]
