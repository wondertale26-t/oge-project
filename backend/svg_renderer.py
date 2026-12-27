"""Common validated image pipeline for import, HTML preview and the tutor."""
from __future__ import annotations

import base64
import hashlib
import io
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from threading import BoundedSemaphore
import xml.etree.ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MAX_SIDE, MAX_PIXELS, MAX_BYTES = 1600, 20_000_000, 8_000_000
CSS_BAD = re.compile(r"""@import|javascript:|expression\s*\(|url\s*\((?!\s*["']?#)|\\|/\*""", re.I)
ALLOWED = set("""svg g defs path rect circle ellipse line polyline polygon text tspan use
    clipPath mask linearGradient radialGradient stop title desc symbol pattern marker style""".split())
# Old matplotlib files contain an inert standard public declaration. Never fetch a DTD.
DOCTYPE = re.compile(r"""<!DOCTYPE\s+svg\s+PUBLIC\s+["']-//W3C//DTD SVG 1\.[01]//EN["']\s+["']https?://www\.w3\.org/(?:Graphics/SVG/1\.1/DTD/svg11|TR/2001/REC-SVG-20010904/DTD/svg10)\.dtd["']\s*>""", re.I)
_RENDER_SLOTS = BoundedSemaphore(2)


class RenderError(ValueError):
    pass


def _length(value, fallback):
    if not value or value.endswith("%"):
        return fallback
    match = re.fullmatch(r"\s*([0-9.]+(?:e[+-]?\d+)?)\s*(px|pt|mm|cm|in|pc|em|ex)?\s*", value, re.I)
    if not match:
        raise RenderError("Неподдерживаемый размер SVG")
    scale = {"pt": 96/72, "mm": 96/25.4, "cm": 96/2.54, "in": 96, "pc": 16, "em": 16, "ex": 8}
    return float(match[1]) * scale.get((match[2] or "").lower(), 1)


def inspect_svg(raw):
    if len(raw) > MAX_BYTES:
        raise RenderError("SVG больше 8 МБ")
    try:
        text = DOCTYPE.sub("", raw.decode("utf-8-sig"))
        if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|\x00", text, re.I):
            raise RenderError("Запрещённое содержимое SVG")
        root = ET.fromstring(text)
        if root.tag.split("}")[-1] != "svg":
            raise RenderError("Вместо SVG получен другой файл")
        # Strip non-rendered RDF metadata before any converter sees it.
        stripped = False
        for parent in root.iter():
            for child in list(parent):
                if child.tag.split("}")[-1] == "metadata":
                    parent.remove(child)
                    stripped = True
        uses = 0
        for n, element in enumerate(root.iter()):
            tag = element.tag.split("}")[-1]
            if n > 20_000 or tag not in ALLOWED:
                raise RenderError("Слишком сложный или недопустимый SVG: " + tag)
            if tag == "use":
                uses += 1
                if uses > 4000:
                    raise RenderError("Слишком много повторов SVG")
            if tag == "style" and CSS_BAD.search(element.text or ""):
                raise RenderError("Внешние ссылки в стилях SVG запрещены")
            for attr, value in element.attrib.items():
                key = attr.split("}")[-1].lower()
                if (key.startswith("on") or key == "base"
                        or (key in {"href", "src"} and not value.strip().startswith("#"))
                        or CSS_BAD.search(value)):
                    raise RenderError("Внешний или активный ресурс в SVG")
        box = list(map(float, re.split(r"[\s,]+", root.get("viewBox", "0 0 300 150").strip())))
        if len(box) != 4 or any(not math.isfinite(x) for x in box) or min(box[2:]) <= 0:
            raise RenderError("Неверная область viewBox")
        width = _length(root.get("width"), box[2])
        height = _length(root.get("height"), box[3])
        if not (0 < width <= 32768 and 0 < height <= 32768):
            raise RenderError("Неверный размер SVG")
        scale = min(3.0, MAX_SIDE / max(width, height))
        size = tuple(max(1, round(d * scale)) for d in (width, height))
        # resvg_py 0.5.0 rejects e.g. width="31.2pt" before usvg can process its viewBox.
        # Convert the viewport alone to CSS pixels; do not alter any paths or units within it.
        if stripped or any(not re.fullmatch(r"[0-9.]+(?:px)?", root.get(k, "")) for k in ("width", "height")):
            root.set("width", str(width))
            root.set("height", str(height))
            if "viewBox" not in root.attrib:
                root.set("viewBox", f"0 0 {width} {height}")
            ET.register_namespace("", "http://www.w3.org/2000/svg")
            ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
            text = ET.tostring(root, encoding="unicode")
        return text, size
    except RenderError:
        raise
    except (ET.ParseError, UnicodeError, ValueError, OverflowError, RecursionError):
        raise RenderError("Повреждён SVG: проверьте XML и размеры.") from None


def raster_png(data, *, svg=False, cached=False):
    if len(data) > (16_000_000 if svg else MAX_BYTES):
        raise RenderError("Слишком большой файл изображения")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ({"PNG"} if svg else {"PNG", "JPEG", "WEBP", "GIF"}):
                raise RenderError("Неподдерживаемый формат изображения")
            if im.width * im.height > MAX_PIXELS or max(im.size) > 32768:
                raise RenderError("Слишком большое разрешение изображения")
            original_size = im.size
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            rgba = im.convert("RGBA")
            white = Image.new("RGB", im.size, "white")
            white.paste(rgba, mask=rgba.getchannel("A"))
            if svg and white.getextrema() == ((255, 255),) * 3:
                raise RenderError("После преобразования SVG получился пустой рисунок")
            if cached and im.mode == "RGB" and im.size == original_size:
                return data
            buf = io.BytesIO()
            white.save(buf, format="PNG")
            return buf.getvalue()
    except RenderError:
        raise
    except (ValueError, SyntaxError, OSError, Image.DecompressionBombError):
        raise RenderError("Повреждено изображение или превышен лимит размеров") from None


def _browser_executable():
    candidate = os.environ.get("OGE_BROWSER_PATH")
    if candidate and Path(candidate).is_file():
        return candidate
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                path = Path(os.environ[key]) / rel
                if path.is_file():
                    return str(path)


def _browser(text, size):
    from playwright.sync_api import sync_playwright
    src = "data:image/svg+xml;base64," + base64.b64encode(text.encode()).decode()
    w, h = size
    with sync_playwright() as pw:
        chosen = _browser_executable()
        try:
            browser = pw.chromium.launch(headless=True, executable_path=chosen, timeout=12_000)
        except Exception:
            # A broken system browser should not shadow a working Playwright installation.
            if not chosen or not Path(pw.chromium.executable_path).is_file():
                raise
            browser = pw.chromium.launch(headless=True, timeout=12_000)
        try:
            page = browser.new_page(viewport={"width": w, "height": h}, offline=True)
            page.set_default_timeout(8_000)
            page.route("**/*", lambda route: route.abort())
            page.set_content("""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:">
                <body style="margin:0"><img id="image"></body>""")
            value = page.evaluate("""async ({src,w,h})=>{
                const img=document.getElementById('image'); img.src=src;
                await Promise.race([img.decode(),new Promise((_,fail)=>setTimeout(()=>fail(Error('decode timeout')),7000))]);
                const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
                const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);
                ctx.drawImage(img,0,0,w,h);return canvas.toDataURL('image/png').split(',')[1];
            }""", {"src": src, "w": w, "h": h})
            return base64.b64decode(value)
        finally:
            browser.close()


def _render(name, text, size):
    width, height = size
    if name == "resvg_py":
        import resvg_py
        return bytes(resvg_py.svg_to_bytes(svg_string=text, width=width, height=height, background="#ffffff"))
    if name == "CairoSVG":
        import cairosvg
        return cairosvg.svg2png(bytestring=text.encode(), output_width=width, output_height=height,
                               background_color="white")
    if name == "browser":
        return _browser(text, size)
    raise RenderError("Неизвестный конвертер")


def cache_file(raw, root=None):
    from demo_state import CACHE
    return CACHE / (hashlib.sha256(raw).hexdigest()+".png")


def write_png(path, data):
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".png.tmp") as f:
            tmp = Path(f.name)
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        # A read-only cache must not break tutoring; the PNG is still returned.
        import logging
        logging.getLogger(__name__).warning("Нет записи в кеш изображений: %s", path.name)
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def prepare_svg(raw, root=None, use_cache=True, engines=None):
    """Return PNG bytes and engine. use_cache=False neither reads nor writes the cache."""
    text, size = inspect_svg(raw)
    path = cache_file(raw, root)
    errors = []
    with _RENDER_SLOTS:
        if use_cache and path.is_file():
            try:
                return raster_png(path.read_bytes(), svg=True, cached=True), "cache"
            except (OSError, RenderError):
                pass
        for name in (("resvg_py", "CairoSVG", "browser") if engines is None else engines):
            name = {"resvg": "resvg_py", "cairosvg": "CairoSVG", "playwright": "browser"}.get(name, name)
            try:
                png = raster_png(_render(name, text, size), svg=True)
                if use_cache:
                    write_png(path, png)
                return png, name
            except Exception as exc:
                errors.append(f"{name}: {exc if isinstance(exc, RenderError) else type(exc).__name__}")
    raise RenderError("Не удалось преобразовать SVG (" + "; ".join(errors)
                      + "). Проверьте файл; для резервного рендера нужен Chrome или Edge.")
