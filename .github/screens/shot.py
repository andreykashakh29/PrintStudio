# Снимки экрана Android-интерфейса PrintStudio (www) в браузере с заглушкой Native. Только для дизайн-веток.
import sys, pathlib
from playwright.sync_api import sync_playwright

www = pathlib.Path(sys.argv[1]).resolve()
out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
stub = (pathlib.Path(__file__).parent / 'stub.js').read_text(encoding='utf-8')
errors = []

def shoot(b, theme, video=False):
    kw = dict(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale='ru-RU')
    if video: kw['record_video_dir'] = str(out / 'vid'); kw['record_video_size'] = {'width': 390, 'height': 844}
    ctx = b.new_context(**kw)
    ctx.add_init_script(f'window.__theme={theme!r};' + stub)
    p = ctx.new_page()
    p.on('pageerror', lambda e: errors.append(f'{theme}: {e}'))
    p.goto((www / 'index.html').as_uri()); p.wait_for_timeout(1500)
    if video:
        for t in ['base', 'queue', 'set', 'home']:
            p.click(f'.tabs button[data-tab="{t}"]'); p.wait_for_timeout(1300)
        p.click('.tile[data-act="files"]'); p.wait_for_timeout(1500)
        p.click('#send .sheet-top [data-close="send"]'); p.wait_for_timeout(1200)
        ctx.close(); return
    p.screenshot(path=str(out / f'{theme}-1-home.png'))
    for i, t in enumerate(['base', 'queue', 'set'], 2):
        p.click(f'.tabs button[data-tab="{t}"]'); p.wait_for_timeout(1200)
        p.screenshot(path=str(out / f'{theme}-{i}-{t}.png'))
    p.click('.tabs button[data-tab="home"]'); p.wait_for_timeout(900)
    p.click('.tile[data-act="files"]'); p.wait_for_timeout(1200)
    p.screenshot(path=str(out / f'{theme}-5-send.png'))
    ctx.close()

with sync_playwright() as pw:
    b = pw.chromium.launch()
    shoot(b, 'light'); shoot(b, 'dark'); shoot(b, 'light', video=True)
    b.close()
(out / 'errors.txt').write_text('\n'.join(errors) or 'нет ошибок', encoding='utf-8')
vids = list((out / 'vid').glob('*.webm'))
if vids: vids[0].rename(out / 'demo.webm')
