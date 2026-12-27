"""Independent check of six exact conditions; conservative duplicate screening.

Do not rewrite source records or inherit a prototype's answer. Attach a verified
reference only when the complete text and all original picture hashes match.
"""
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import re
import unicodedata

NUM = r"[+-]?\d+(?:[.,]\d+)?"
# Coordinate components accept the same integer fractions as canonical_number().
COORD = r"(?:[+-]?\d+/[+-]?\d+|"+NUM+r")"
PAIR = re.compile(r"\(\s*("+COORD+r")\s*;\s*("+COORD+r")\s*\)")
RECORDS = (
    (("355378","355404","355430"),"Найдите значение выражения 9,3 + 7,8.",(),"number","17,1",
     "9,3 + 7,8 = 17,1: складываем десятые (3 + 8 = 11), переносим единицу в целую часть."),
    (("338529","369810"),"Решите уравнение",
     ("776bc97f560ac6836798c70ea995f9b3ab9c5008100f3c58cb539bb900cf8bc7",),"roots","-3; -1; 2",
     "Переносим правую часть: (x+1)(x²+x−6) = (x+1)(x+3)(x−2) = 0. Корни: −3; −1; 2."),
    (("338539","384414"),"Решите уравнение",
     ("7347335243f40aa672dacb1d4a55818801fcf028874bef8241181c929a28fb04",),"roots","-2; -1; 1",
     "Переносим правую часть: (x+1)(x²+x−2) = (x+1)(x+2)(x−1) = 0. Корни: −2; −1; 1."),
    (("355389","355441"),"На клетчатой бумаге с размером клетки 1х1 отмечены три точки A, B и C. Найдите расстояние от точки A до середины отрезка BC.",
     ("8996d84d04bacc29d18752291eaa574abea68dcc301a1afaca82d87b1789a745",),"number","6",
     "B и C лежат на одной линии сетки. Середина BC находится прямо под A, на шесть клеток ниже. Расстояние: 6."),
    (("338594","424946"),"Решите систему уравнений",
     ("66ebcd8e7e620f7cf62c81884cb4dbf47dd713ff0cff9b505811915e49531547",),"pairs","(-1; 2); (1; 2)",
     "Складываем уравнения: 6x² = 6, значит x = ±1. В первом уравнении y = 4 − 2x² = 2. Решения: (−1; 2) и (1; 2)."),
    (("341282","424980"),"Решите систему уравнений",
     ("e63052f7df882ed3879d384546b1dc61ad805beeb0cfa3d558150e53c01fa9a2",),"pairs","(-1; 3); (1; 3)",
     "Складываем уравнения: 6x² = 6, значит x = ±1. Из первого уравнения y = 6 − 3x² = 3. Решения: (−1; 3) и (1; 3)."),
)
REFS={qid:(text,figures,mode,value,proof) for ids,text,figures,mode,value,proof in RECORDS for qid in ids}


def clean(value):
    return " ".join(unicodedata.normalize("NFC",str(value or "")).split())


def canonical_number(value):
    value=str(value).strip().replace("−","-").replace("–","-").replace(",",".")
    if len(value)>120:
        raise ValueError()
    if re.fullmatch(r"[+-]?\d+/[+-]?\d+",value):
        a,b=value.split("/")
        return Fraction(int(a),int(b))
    if not re.fullmatch(NUM,value):
        raise ValueError()
    return Fraction(Decimal(value))


def parse_roots(value, count=None):
    value=value.replace("−","-").replace("–","-")
    if any(s in value for s in (";","\n")):
        fields=re.split(r";|\r?\n",value)
    elif count is not None and value.count(",")==count-1:
        fields=value.split(",")
    else:
        fields=value.split()
    return tuple(sorted(canonical_number(x) for x in fields))


def parse_pairs(value):
    value=value.replace("−","-").replace("–","-")
    out=[];end=0
    for m in PAIR.finditer(value):
        if not re.fullmatch(r"[\s;,]*",value[end:m.start()]):
            raise ValueError()
        end=m.end()
        out.append(tuple(canonical_number(m[i]) for i in (1,2)))
    if not out or not re.fullmatch(r"[\s;,]*",value[end:]):
        raise ValueError()
    return tuple(sorted(out))


def matches(mode, attempt, expected):
    try:
        if mode=="number":
            return canonical_number(attempt)==canonical_number(expected)
        if mode=="roots":
            target=parse_roots(expected)
            return parse_roots(attempt,len(target))==target
        if mode=="pairs":
            return parse_pairs(attempt)==parse_pairs(expected)
    except (ValueError,ArithmeticError):
        return False
    return False


def key(task):
    """Fingerprint exactly the rendered condition, options and sequence of original files."""
    # Do not discard formula markup, tables, signs, numbers or repeated pictures.
    rendered=clean(task.get("html_display") or task.get("text"))
    payload=(rendered,tuple(task.get("local_images") or []),task.get("options") or [])
    return sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def mark(task_list, read_figure):
    groups=defaultdict(list)
    for task in task_list:
        task["_condition_fp"]=key(task)
        if task.get("incomplete") or task.get("legacy_demo") or task.get("authored"):
            continue
        base_n=str(task.get("official_position") or task.get("zone","")).split(".")[0]
        groups[base_n,task["_condition_fp"]].append(task)
        if task.get("_condition_audited"):
            task["_verified_ref"]=task["_condition_audited"]
        ref=REFS.get(task["qid"])
        if ref:
            expected,figures,mode,value,proof=ref
            if clean(task.get("text"))!=expected:
                continue
            try:
                actual=tuple(sha256(read_figure(p)).hexdigest() for p in (task.get("local_images") or []))
            except (OSError,ValueError,RuntimeError):
                continue
            if actual==figures:
                task["_verified_ref"]={"mode":mode,"answer":value,"solution":proof}
    for task_set in groups.values():
        if len(task_set)>1 and len({clean(t.get("answer")) for t in task_set})>1:
            for task in task_set:
                if "_verified_ref" not in task:
                    task["_answer_conflict"]=True


def recheck_snapshot(task, original):
    """Promote a checked reference only for identical old and current conditions."""
    if original is None:
        return
    if key(task)==original.get("_condition_fp"):
        for k in ("_verified_ref","_answer_conflict","_condition_fp"):
            task.pop(k,None)
            if k in original:
                task[k]=original[k]
