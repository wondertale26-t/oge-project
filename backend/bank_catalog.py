"""Project-local catalogue mapping and bounded import metadata.

An OGE position, a source code and this application's topic codes are unrelated
identifiers. The importer never infers a local topic from an ID or a topic name.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
POS=set(range(1,26))
TOPIC=re.compile(r"(?:[1-9]|1\d|2[0-5])\.[1-9]\d{0,3}")
SRC_ID=re.compile(r"[A-Za-z0-9_-]{1,100}")
DIGEST=re.compile(r"[0-9a-f]{64}")
UNMAPPED_LABEL="Импорт · подтема не назначена"


@lru_cache(maxsize=1)
def catalogue():
    raw=json.loads((ROOT/"data/catalog_tree.json").read_text(encoding="utf-8"))
    sections=raw["sections"]
    return {k:v for k,v in raw["subsections"].items() if TOPIC.fullmatch(k) and
            k.split(".",1)[0] in sections and isinstance(v,dict) and isinstance(v.get("name"),str)}


def position(raw):
    if type(raw) not in (int,str) or not re.fullmatch(r"[1-9]\d?",str(raw)) or int(raw) not in POS:
        raise ValueError("Позиция ОГЭ должна быть целым числом от 1 до 25.")
    return int(raw)


def local_topics(n, zone=None, zones=None):
    """Return canonical primary/list/status. None or explicit N.source means unresolved."""
    n=position(n)
    if zone is not None and not isinstance(zone,str):
        raise ValueError("zone должен быть строкой с кодом локальной подтемы.")
    if zones is None:
        zones=[]
    if not isinstance(zones,(list,tuple)) or len(zones)>8 or any(not isinstance(x,str) or not x.strip() for x in zones):
        raise ValueError("zones должен быть списком из 0–8 кодов локальных подтем.")
    primary=(zone or "").strip()
    values=[x.strip() for x in zones]
    if primary and values and primary not in values:
        raise ValueError("Первичный код zone должен входить в список zones.")
    values=list(dict.fromkeys(([primary] if primary else [])+values))
    fallback=f"{n}.source"
    if not values or values==[fallback]:
        return fallback,[fallback],"unmapped"
    local=catalogue()
    for code in values:
        if not TOPIC.fullmatch(code) or code not in local:
            raise ValueError(f"{code!r}: такого кода подтемы нет в справочнике сайта.")
        if not code.startswith(f"{n}."):
            raise ValueError(f"Подтема {code} принадлежит №{code.split('.',1)[0]}, а не №{n}.")
    return values[0],values,"mapped"


def _note(value, field, limit):
    if value is None:
        return ""
    if not isinstance(value,str):
        raise ValueError(field+" должен быть строкой.")
    value=value.strip()
    if len(value)>limit or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError(field+" слишком длинный или содержит управляющие символы.")
    return value


def _bool(data,key):
    val=data.get(key,False)
    if type(val) is not bool:
        raise ValueError(key+" должен быть true или false.")
    return val


def provenance(raw):
    if raw is None:
        return {}
    if not isinstance(raw,dict) or len(raw)>12 or len(json.dumps(raw,ensure_ascii=False))>3600:
        raise ValueError("Ожидается небольшой объект source_provenance.")
    out={}
    for key,value in raw.items():
        if key in {"document","classification","format"}:
            out[key]=_note(value,key,380)
        elif key=="sha256":
            if not isinstance(value,str) or not DIGEST.fullmatch(value.lower()):
                raise ValueError("source_provenance.sha256 должен быть SHA-256.")
            out[key]=value.lower()
        elif key=="year":
            if type(value) is not int or not 2000<=value<=2099:
                raise ValueError("source_provenance.year: укажите год 2000–2099.")
            out[key]=value
        elif key in {"condition_pages","solution_pages"}:
            if not isinstance(value,list) or len(value)>40 or any(type(p) is not int or not 1<=p<=1000 for p in value):
                raise ValueError(key+": укажите номера страниц 1–1000.")
            out[key]=list(dict.fromkeys(value))
        elif key=="answer_key_page":
            if value is not None and (type(value) is not int or not 1<=value<=1000):
                raise ValueError("answer_key_page должен быть номером страницы или null.")
            out[key]=value
        else:
            raise ValueError(f"Неизвестное поле source_provenance: {key!s}"[:120])
    return out


def import_metadata(row, n, qid):
    n=position(n)
    if row.get("official_position") is not None and position(row["official_position"])!=n:
        raise ValueError(f"Заявленные позиции number и official_position различаются у {qid}.")
    zone,zones,status=local_topics(n,row.get("zone"),row.get("zones"))
    source_id=_note(row.get("source_id"),"source_id",100) or qid
    if not SRC_ID.fullmatch(source_id):
        raise ValueError("source_id содержит недопустимые символы.")
    prov=provenance(row.get("source_provenance"))
    answer_only=_bool(row,"answer_only")
    if answer_only and (n>19 or str(row.get("explanation") or "").strip() or str(row.get("solution_html") or "").strip()):
        raise ValueError("answer_only=true допустимо только для №1–19 без опубликованного решения.")
    score=row.get("max_points")
    if score is not None and (type(score) is not int or score!=(1 if n<=19 else 2)):
        raise ValueError("max_points: 1 для №1–19, 2 для №20–25.")
    common=_bool(row,"common_condition_verified")
    digest=_note(row.get("common_condition_digest"),"common_condition_digest",64).lower()
    if digest and (n>5 or not common or not DIGEST.fullmatch(digest)):
        raise ValueError("Некорректное подтверждение общего условия №1–5.")
    if n<=5 and prov and (not common or not digest):
        raise ValueError("Для связанного источника №1–5 нужен одинаковый хеш подтверждённого общего условия.")
    return {"official_position":n,"zone":zone,"zones":zones,"classification_status":status,
            "source_id":source_id,"source_code":_note(row.get("source_code"),"source_code",150),
            "source_category":_note(row.get("source_category"),"source_category",250),
            "source_provenance":prov,"answer_only":answer_only,"max_points":1 if n<=19 else 2,
            "response_kind":"short" if n<=19 else "extended",
            "common_condition_verified":common,"common_condition_digest":digest}


def assign_record(row, zone, zones):
    # Legacy parser v1 stored N.source, itself generated from the confirmed position.
    n=position(row.get("official_position") or str(row.get("zone","")).split(".",1)[0])
    z,zs,status=local_topics(n,zone,zones)
    row.update(zone=z,zones=zs,classification_status=status,official_position=n)
    return row


def legacy_display(record):
    """Enrich imported records from v1 in memory without modifying their on-disk fields."""
    source=record.get("source_id") or str(record.get("qid","")).startswith(("source-","fipi-"))
    z=str(record.get("zone",""))
    if source and re.fullmatch(r"(?:[1-9]|1\d|2[0-5])\.source",z):
        n=int(z.split(".",1)[0])
        record.setdefault("official_position",n)
        record.setdefault("classification_status","unmapped")


def is_pdf_record(row):
    prov=row.get("source_provenance") or {}
    return bool(isinstance(prov,dict) and prov.get("sha256") and prov.get("condition_pages"))
