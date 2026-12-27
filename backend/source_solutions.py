"""Editorial worked solutions bound to a verified official PDF and its original key."""
from functools import lru_cache
from html import escape
from pathlib import Path
import json

@lru_cache(maxsize=1)
def _load():
    path=Path(__file__).resolve().parents[1]/"data"/"official_editorial_solutions.json"
    if not path.is_file():
        return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data,dict) else {}

def apply(row):
    rec=_load().get(row.get("qid"))
    if not isinstance(rec,dict) or not row.get("answer_only"):
        return
    if row.get("explanation") or row.get("solution_html"):
        return
    prov=row.get("source_provenance") or {}
    if prov.get("sha256")!=rec.get("pdf_sha256") or str(row.get("answer") or "").strip()!=str(rec.get("key") or "").strip():
        return
    value=rec.get("solution")
    if not isinstance(value,str) or not value.strip() or len(value)>1800:
        return
    value=value.strip()
    row.update(answer_only=False,editorial_solution=True,
               explanation="Разбор подготовлен для платформы. "+value,
               solution_html="<p><small>Разбор подготовлен для платформы. Ключ сохранён из ФИПИ.</small></p><p>"+escape(value)+"</p>")
