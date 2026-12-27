"""Small, hash-bound corrections; an unavailable drawing is not a placeholder."""
from pathlib import Path
from functools import lru_cache
from hashlib import sha256
from html import escape
import json
import re

@lru_cache(maxsize=1)
def catalogue():
    path=Path(__file__).resolve().parents[1]/"data/condition_audit.json"
    if not path.is_file():
        return {"repairs":{},"review":{}}
    data=json.loads(path.read_text(encoding="utf-8"))
    return data

def apply(row):
    qid=str(row.get("qid",""))
    if qid.startswith(("source-practice-cc-","source-im-adapt-")) and re.search(
            r"(?:запиши(?:те)?|укажи(?:те)?) номер",str(row.get("text") or ""),re.I):
        row["ordered_answer"]=True
    if (qid in {"source-fipi-demo-2027-07","source-fipi-demo-2027-13"} and
            (row.get("source_provenance") or {}).get("sha256")=="f3cebf96e7cb4e7936a50b5d49075438c72ad200c146a6d465860ef74a691ec7"):
        row["ordered_answer"]=True
    table=catalogue()
    item=table["repairs"].get(qid)
    pending=table["review"].get(qid)
    if not (item or pending):
        return
    original=str(row.get("text") or "")
    saved=(item or pending)["text_sha256"]
    if sha256(original.encode()).hexdigest()!=saved:
        return
    if (row.get("local_images") or []) != (item or pending).get("image_paths", []):
        # A later reviewed import/recovery cannot be overridden by an old finding.
        return
    if pending:
        row.update(incomplete=True, condition_issue=pending["reason"])
        return
    html="<p>"+escape(item["text"])+"</p>"
    if item["formula"]:
        html=r"<p>Решите уравнение.</p><p>\("+escape(item["formula"])+r"\).</p>"
    if item.get("diagram"):
        desc="Восстановленная схема: прямоугольник ABCD, диагонали AC и BD пересекаются в точке O"
        html+='<p><img src="checked-diagram" alt="'+desc+'"></p>'
        row.update(image_refs=["checked-diagram"],local_images=[item["diagram"]])
    row.update(text=item["text"],html=html,answer=item["answer"],explanation=item["solution"],
               solution_html="",solution_display="",solution_image_refs=[],solution_local_images=[],
               reconstructed=True, condition_repair=item["kind"],
               _condition_audited={"mode":"number","answer":item["answer"],"solution":item["solution"]})
