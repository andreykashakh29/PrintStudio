"""Почему телефон не находит компьютер: проверка сети Windows и исправление в один клик
(разрешение в брандмауэре + сеть «Частная»). Нужны права администратора — Windows спросит."""
import os, sys, json, socket, subprocess, tempfile

from . import core

RULE = "PrintStudio (телефон)"
NO_WINDOW = 0x08000000


def _run(args, timeout=15):
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW if os.name == "nt" else 0)
        for enc in ("utf-8", "cp866", "cp1251"):
            try:
                return r.returncode, r.stdout.decode(enc)
            except UnicodeDecodeError:
                continue
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except Exception as ex:
        return -1, str(ex)


def ps(cmd, timeout=20):
    return _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd], timeout)


def exe_path():
    """Программа, которая слушает сеть: pythonw.exe из папки PrintStudio."""
    return os.path.abspath(sys.executable)


def local_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        from .phone import lan_ip
        ips.add(lan_ip())
    except Exception:
        pass
    return sorted(i for i in ips if not i.startswith(("127.", "169.254.")))


def profiles():
    """[(имя сети, 'Public'/'Private'/'DomainAuthenticated', адаптер)]"""
    if os.name != "nt":
        return []
    code, out = ps("Get-NetConnectionProfile | Select-Object Name,InterfaceAlias,"
                   "@{n='Cat';e={[string]$_.NetworkCategory}} | ConvertTo-Json -Compress")
    try:
        d = json.loads(out.strip() or "[]")
        if isinstance(d, dict):
            d = [d]
        return [(x.get("Name") or "", x.get("Cat") or "", x.get("InterfaceAlias") or "") for x in d]
    except Exception:
        return []


def rule_ok():
    if os.name != "nt":
        return True
    code, out = _run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE}"])
    return code == 0 and RULE in out


def blocked_rules():
    """Сколько запрещающих правил брандмауэра стоит на нашу программу (бывает, если в окне Windows нажали «Отмена»)."""
    if os.name != "nt":
        return 0
    exe = exe_path().replace("'", "''")
    code, out = ps("@(Get-NetFirewallApplicationFilter | Where-Object { $_.Program -eq '" + exe + "' } | "
                   "Get-NetFirewallRule | Where-Object { $_.Action -eq 'Block' -and $_.Enabled -eq 'True' }).Count", 40)
    try:
        return int(out.strip().splitlines()[-1])
    except Exception:
        return 0


def diagnose(server=None):
    """Список проверок: [(ok: bool|None, текст)]. None — просто сведения."""
    res = []
    ips = local_ips()
    port = getattr(server, "port", None)
    if server is not None and getattr(server, "httpd", None):
        res.append((True, f"Связь с телефоном включена, порт {port}"))
    else:
        res.append((False, "Связь с телефоном выключена — включите «Держать страницу всегда включённой»"))
    if ips:
        res.append((None, "Адрес компьютера: " + ", ".join(ips)))
    else:
        res.append((False, "Компьютер не подключён к сети"))
    if os.name == "nt":
        pr = profiles()
        pub = [p for p in pr if p[1] == "Public"]
        for name, cat, alias in pr:
            ok = cat != "Public"
            res.append((ok, f"Сеть «{name}» ({alias}): " + ("частная" if cat == "Private" else "домен" if cat.startswith("Domain")
                                                          else "общедоступная — Windows закрывает вход для телефона")))
        if not pr:
            res.append((None, "Тип сети узнать не удалось"))
        r = rule_ok()
        res.append((r, "Разрешение в брандмауэре Windows: " + ("есть" if r else "нет")))
        b = blocked_rules()
        if b:
            res.append((False, f"В брандмауэре есть запрет для PrintStudio ({b} шт.)"))
        if pub or not r or b:
            res.append((None, "Нажмите «Исправить автоматически» — Windows попросит разрешение администратора."))
    return res


FIX_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$exe = '__EXE__'
# 1) убрать запреты на нашу программу (появляются, если в окне брандмауэра нажали «Отмена»)
Get-NetFirewallApplicationFilter | Where-Object { $_.Program -eq $exe } | Get-NetFirewallRule |
  Where-Object { $_.Action -eq 'Block' } | Remove-NetFirewallRule
# 2) разрешить программе и портам приём в любых сетях
Remove-NetFirewallRule -DisplayName '__RULE__'
Remove-NetFirewallRule -DisplayName '__RULE__ порты'
New-NetFirewallRule -DisplayName '__RULE__' -Direction Inbound -Program $exe -Action Allow -Profile Any | Out-Null
New-NetFirewallRule -DisplayName '__RULE__ порты' -Direction Inbound -Protocol TCP -LocalPort 8765,8766,8767,8768 -Action Allow -Profile Any | Out-Null
New-NetFirewallRule -DisplayName '__RULE__ поиск' -Direction Inbound -Protocol UDP -LocalPort 48765 -Action Allow -Profile Any | Out-Null
# 3) домашняя сеть — «частная»
Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | Set-NetConnectionProfile -NetworkCategory Private
"""


def fix():
    """Запустить исправление с правами администратора. True — выполнено (окно UAC подтвердили)."""
    if os.name != "nt":
        return False
    script = FIX_PS.replace("__EXE__", exe_path().replace("'", "''")).replace("__RULE__", RULE)
    path = os.path.join(tempfile.gettempdir(), "printstudio_netfix.ps1")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(script)
    inner = f"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{path}\""
    code, out = ps(f"try {{ Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList '{inner}'; 'OK' }} "
                   "catch { 'CANCEL' }", timeout=180)
    core.settings()["netfix_done"] = "OK" in out
    return "OK" in out
