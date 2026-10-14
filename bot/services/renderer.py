"""Markdown + LaTeX -> PNG-плитки под экран Apple Watch 46 mm (416x496)."""

import html
import io
import re
import tempfile
from pathlib import Path

import markdown
import numpy as np
from PIL import Image
from playwright.async_api import Browser, Playwright, async_playwright

W, H = 416, 496
SCALE = 2
KATEX_DIR = Path(__file__).resolve().parent.parent.parent / "katex"  # <repo>/katex (dist KaTeX)
FONTS_DIR = Path(__file__).resolve().parent / "fonts"  # Vollkorn / Fira Code / Roboto Mono

MATH = re.compile(
    r"\$\$.+?\$\$|\\\[.+?\\\]|\\\(.+?\\\)|(?<![\\$])\$(?!\s)[^$\n]+?(?<!\s)\$",
    re.S,
)

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="file://{katex}/katex.min.css">
<script src="file://{katex}/katex.min.js"></script>
<script src="file://{katex}/contrib/auto-render.min.js"></script>
<style>
 @font-face{{font-family:"Vollkorn";src:url("file://{vollkorn}") format("truetype");font-weight:400 900;font-style:normal}}
 @font-face{{font-family:"Vollkorn";src:url("file://{vollkorn_italic}") format("truetype");font-weight:400 900;font-style:italic}}
 @font-face{{font-family:"Fira Code";src:url("file://{firacode}") format("truetype");font-weight:300 700}}
 @font-face{{font-family:"Roboto Mono";src:url("file://{roboto_mono}") format("truetype");font-weight:100 700;font-style:normal}}
 @font-face{{font-family:"Roboto Mono";src:url("file://{roboto_mono_italic}") format("truetype");font-weight:100 700;font-style:italic}}
 html,body{{margin:0;background:#000}}
 body{{padding:8px;width:{inner}px;color:#fff;
      font:26px/1.3 "Vollkorn","Noto Sans","DejaVu Sans",sans-serif}}
 #c>*{{margin:0 0 10px}}
 h1,h2,h3{{font-size:1.15em}}
 pre{{background:#1c1c1e;padding:8px;border-radius:6px;white-space:pre-wrap;word-break:break-all;
      font-family:"Fira Code","Roboto Mono",monospace}}
 code{{font-size:21px;background:#1c1c1e;border-radius:3px;
      font-family:"Fira Code","Roboto Mono",monospace}}
 ul,ol{{padding-left:24px}}
 /* таблицы -> карточки: каждая строка блоком, заголовок колонки как подпись */
 table,tbody,tr,td{{display:block;width:auto}}
 thead{{display:none}}
 tr{{border:1px solid #555;border-radius:8px;padding:6px 8px;margin:0 0 10px}}
 td{{padding:3px 0;border:0}}
 .lbl{{color:#8e8e93;font-size:.82em;font-family:"Roboto Mono",monospace}}
 body{{overflow-wrap:anywhere}}
 /* формулы переносятся по операторам/отношениям, а не вылезают за край */
 .katex{{font-size:1.05em;white-space:normal}}
 .katex-display{{margin:6px 0;overflow:visible}}
 .katex-display>.katex{{white-space:normal;text-align:left}}
 .katex-display>.katex>.katex-html{{display:block;text-align:left}}
 .katex .base{{margin:2px 0}}
</style></head><body><div id="c">{body}</div>
<script>
document.querySelectorAll("table").forEach(t=>{{
  const hs=[...t.querySelectorAll("th")].map(h=>h.innerHTML);
  t.querySelectorAll("tbody tr").forEach(tr=>[...tr.children].forEach((td,i)=>{{
    if(hs[i]) td.insertAdjacentHTML("afterbegin",'<div class="lbl">'+hs[i]+'</div>');
  }}));
}});
renderMathInElement(document.getElementById("c"),{{delimiters:[
 {{left:"$$",right:"$$",display:true}},{{left:"\\\\[",right:"\\\\]",display:true}},
 {{left:"\\\\(",right:"\\\\)",display:false}},{{left:"$",right:"$",display:false}}],
 throwOnError:false}});
// формулы шире экрана: ужать (после загрузки шрифтов KaTeX, иначе замер неверен)
document.fonts.ready.then(()=>{{
  document.querySelectorAll(".katex").forEach(k=>{{
    const max=k.closest("tr")?{inner}-18:{inner};
    const w=k.scrollWidth;
    // сжимаем только то, что не удалось перенести (неразрывный фрагмент шире экрана)
    if(w>max) k.style.fontSize=Math.max(0.75,1.05*max/w)+"em";
  }});
  document.title="done";
}});
</script></body></html>"""


LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")


def fix_lists(text: str) -> str:
    """python-markdown требует пустую строку перед списком, модели её часто не ставят."""
    out: list[str] = []
    for line in text.split("\n"):
        if LIST_ITEM.match(line) and out and out[-1].strip() and not LIST_ITEM.match(out[-1]):
            out.append("")
        out.append(line)
    return "\n".join(out)


def to_html(text: str) -> str:
    """Markdown -> HTML; формулы прячем до обработки, иначе ломаются _ * \\."""
    store: list[str] = []

    def keep(m: re.Match) -> str:
        store.append(m.group(0))
        return f"MATHTOKEN{len(store) - 1}END"

    h = markdown.markdown(
        fix_lists(MATH.sub(keep, text)),
        extensions=["fenced_code", "tables", "sane_lists"],
    )
    for i, s in enumerate(store):
        h = h.replace(f"MATHTOKEN{i}END", html.escape(s, quote=False))
    return h


class MarkdownRenderer:
    def __init__(self) -> None:
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    async def start(self) -> None:
        if self._browser is None:
            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.launch(args=["--no-sandbox"])

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = self._pw = None

    async def render(self, text: str) -> list[bytes]:
        await self.start()
        page = await self._browser.new_page(
            viewport={"width": W, "height": H}, device_scale_factor=SCALE
        )
        try:
            # file:// ресурсы недоступны из about:blank -> пишем страницу во временный файл
            with tempfile.NamedTemporaryFile(
                "w", suffix=".html", encoding="utf-8", delete=False
            ) as f:
                f.write(PAGE.format(
                    katex=KATEX_DIR, inner=W - 20, body=to_html(text),
                    vollkorn=FONTS_DIR / "Vollkorn[wght].ttf",
                    vollkorn_italic=FONTS_DIR / "Vollkorn-Italic[wght].ttf",
                    firacode=FONTS_DIR / "FiraCode[wght].ttf",
                    roboto_mono=FONTS_DIR / "RobotoMono[wght].ttf",
                    roboto_mono_italic=FONTS_DIR / "RobotoMono-Italic[wght].ttf",
                ))
            try:
                await page.goto(Path(f.name).as_uri(), wait_until="load")
            finally:
                Path(f.name).unlink(missing_ok=True)
            await page.wait_for_function("document.title==='done'", timeout=10_000)
            await page.evaluate("document.fonts.ready")
            # нижние границы блоков (CSS px) — для чистых разрезов
            ends = await page.evaluate(
                """() => [...document.getElementById('c').children]
                    .map(e => Math.ceil(e.getBoundingClientRect().bottom + scrollY) + 6)"""
            )
            png = await page.screenshot(full_page=True)
        finally:
            await page.close()
        return self._split(png, ends)

    @staticmethod
    def _split(png: bytes, ends: list[int]) -> list[bytes]:
        img = Image.open(io.BytesIO(png)).convert("RGB")
        gray = np.asarray(img.convert("L"))
        # «пустая» строка: в средней части (без рамок карточек) нет текста
        x0, x1 = 16 * SCALE, (W - 16) * SCALE
        blank = gray[:, x0:x1].max(axis=1) <= 24
        total = img.height // SCALE

        def pick(start: int) -> int:
            lo, hi = start + int(H * 0.5), start + H
            for y in range(hi, lo, -1):          # ближайшая к низу пустая строка
                if blank[y * SCALE] and blank[min(y * SCALE + 4, len(blank) - 1)]:
                    return y
            fit = [e for e in ends if lo < e <= hi]
            return max(fit) if fit else hi        # иначе по границе блока / жёстко

        cuts, start = [], 0
        while total - start > H:
            cut = pick(start)
            cuts.append((start, cut))
            start = cut
        cuts.append((start, total))

        tiles = []
        for top, bottom in cuts:
            tile = Image.new("RGB", (W * SCALE, H * SCALE), (0, 0, 0))  # все плитки одного размера
            tile.paste(img.crop((0, top * SCALE, W * SCALE, bottom * SCALE)), (0, 0))
            buf = io.BytesIO()
            tile.save(buf, "PNG", optimize=True)
            tiles.append(buf.getvalue())
        return tiles
