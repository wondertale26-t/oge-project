"""The same conservative, structure-preserving allow-list runs in preview and cabinet."""
import re

TAGS=frozenset({"br","p","div","span","b","strong","i","em","u","sub","sup","table","caption",
   "colgroup","col","thead","tbody","tfoot","tr","td","th","ul","ol","li","img","center","figure","figcaption"})

def attributes(tag,name,value,*,display=False):
    if tag=="img":
        return name=="alt" or (name=="src" and (not display or value.startswith("/files/"))) or (
            name in {"width","height"} and bool(re.fullmatch(r"\d{1,4}(?:%)?",value))
        )
    if tag in {"th","td"} and name in {"colspan","rowspan"}:
        return bool(re.fullmatch(r"[1-9]\d?",value))
    if tag=="th" and name=="scope":
        return value in {"row","col","rowgroup","colgroup"}
    if tag in {"col","colgroup"} and name=="span":
        return bool(re.fullmatch(r"[1-9]\d?",value))
    if tag in {"ol","ul"} and name=="class":
        return value=="oge-answer-options"
    if (tag=="ol" and name=="start") or (tag=="li" and name=="value"):
        return bool(re.fullmatch(r"-?\d{1,4}",value))
    return False

import bleach
from html import unescape

def _rel_url(p: str) -> str:
    """Любой путь к картинке -> URL под mount /files=ROOT (не зависит от cwd)."""
    if not p:
        return ""
    s = str(p).replace("\\", "/")
    marker = "data/images/"
    idx = s.lower().find(marker)
    if idx >= 0:
        s = s[idx:]
    s = s.lstrip("/")
    if s.startswith("files/"):
        return "/" + s
    return "/files/" + s

def _prepare_html(task: dict) -> str:
    """HTML задачи с локальными картинками + грубая санитизация."""
    html = task.get("html") or ""
    if not html:
        return ""
    mapping = {unescape(str(ref)): _rel_url(lp) for ref, lp in zip(task.get("image_refs") or [], task.get("local_images") or []) if ref and lp}
    html = re.sub(r'(?i)(<img\b[^>]*?\bsrc\s*=\s*)(["\'])(.*?)\2', lambda m: m[1]+m[2]+mapping.get(unescape(m[3]),m[3])+m[2], html)
    html = re.sub(r"<script[\s\S]*?</script>", "", html, flags=re.I)
    html = re.sub(r"<style[\s\S]*?</style>", "", html, flags=re.I)
    html = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", html, flags=re.I)
    html = re.sub(r"javascript\s*:", "", html, flags=re.I)
    return bleach.clean(html,tags=TAGS,attributes=lambda t,a,x:attributes(t,a,x,display=True),
                        protocols={"http","https"},strip=True)

