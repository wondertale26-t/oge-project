import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, File, UploadFile
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse

BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT / "data"))

import demo_state as state
state.require_start()
from database import get_db, ERROR_CAUSES
from kes_table import KES_SECTIONS, KES_SUBSECTIONS, zone_of, section_of
import platform_v2 as v2
import bank_catalog
from task_markup import _rel_url, _prepare_html

app = FastAPI(title="OGE FIPI", docs_url=None, redoc_url=None, openapi_url=None)

# ---------------- кэш задач ----------------
TASKS = []

def load_tasks():
    global TASKS
    TASKS = []
    import bank_layers
    from condition_audit import apply as audit_condition
    from source_solutions import apply as attach_source_solution
    for r in bank_layers.all_records(state.HOME, state.BUILTIN):
        audit_condition(r)
        attach_source_solution(r)
        r["local_images_url"] = [_rel_url(i) for i in (r.get("local_images") or [])]
        r["html_display"] = _prepare_html(r)
        r["zone"] = r.get("zone") or zone_of(r.get("kes") or [])
        r["zones"] = r.get("zones") or ([r["zone"]] if r.get("zone") else [])
        bank_catalog.legacy_display(r)
        r["solution_display"] = _prepare_html({"html": r.get("solution_html") or "", "image_refs": r.get("solution_image_refs") or [], "local_images": r.get("solution_local_images") or []})
        TASKS.append(r)

load_tasks()

def require_admin(request: Request):
    v2.require_admin(request)

# ---------------- статистика ----------------
def _streak(rows):
    days = sorted({a["created_at"][:10] for a in rows}, reverse=True)
    if not days:
        return 0
    today = date.today().isoformat(); yest = (date.today() - timedelta(days=1)).isoformat()
    if days[0] not in (today, yest):
        return 0
    setd = set(days); cur = date.fromisoformat(days[0]); n = 0
    while cur.isoformat() in setd:
        n += 1; cur -= timedelta(days=1)
    return n

def _zones(rows):
    z = {}
    for a in rows:
        code = a["kes_code"] or "?"
        d = z.setdefault(code, {"attempts": 0, "correct": 0, "guessed": 0})
        if a["is_guessed"]:
            d["guessed"] += 1
        d["attempts"] += 1; d["correct"] += int(a["is_correct"] and not a["is_guessed"])
    return z


INF_TOPICS=json.loads((ROOT/'data/inf_topics.json').read_text(encoding="utf-8"))
INF_SECTIONS={'И1':'Кодирование текста','И2':'Расшифровка сообщений','И3':'Логика','И4':'Дороги и графы','И5':'Алгоритмы','И8':'Поисковые запросы'}
def _catalog_subsections():
    """Категории текущего банка заданий; fallback на встроенный кодификатор."""
    tree_file = ROOT / "data" / "catalog_tree.json"
    if tree_file.exists():
        try:
            unresolved={z for r in TASKS if not (r.get("incomplete") or r.get("legacy_demo"))
                        for z in r.get("zones",[]) if re.fullmatch(r"(?:[1-9]|1\d|2[0-5])\.source",z)}
            return {k:dict(v) for k,v in bank_catalog.catalogue().items()} | INF_TOPICS | {
                k:{"name":bank_catalog.UNMAPPED_LABEL,"grades":"9","tasks":0,"unmapped":True}
                for k in sorted(unresolved,key=lambda k:int(k.split(".")[0]))}
        except Exception:
            pass
    return {k: {"name": v[0], "grades": v[1], "tasks": 0} for k, v in KES_SUBSECTIONS.items()}

def student_stats(sid):
    conn = get_db()
    rows = conn.execute("SELECT * FROM attempts WHERE student_id=? AND grading_status != 'pending' ORDER BY created_at DESC", (sid,)).fetchall()
    causes = conn.execute("""SELECT ec.type t, ec.text txt, COUNT(*) c
        FROM attempts a JOIN error_causes ec ON ec.id=a.error_cause_id
        WHERE a.student_id=? GROUP BY ec.id ORDER BY c DESC""", (sid,)).fetchall()
    day_rows = conn.execute("""SELECT DATE(created_at) d, COUNT(*) t,
        SUM(CASE WHEN is_correct=1 AND is_guessed=0 THEN 1 ELSE 0 END) c
        FROM attempts WHERE student_id=? AND grading_status != 'pending' GROUP BY d ORDER BY d DESC LIMIT 84""", (sid,)).fetchall()
    conn.close()
    counted = list(rows)
    correct = sum(a["is_correct"] and not a["is_guessed"] for a in counted)
    zones = _zones(rows)
    bad, good, none = [], [], []
    catalog=_catalog_subsections()
    for code, meta in (catalog | {code:{"name":f"Тема {code}"} for code in zones if code not in catalog}).items():
        z = zones.get(code)
        if not z or z["attempts"] == 0:
            none.append({"code": code, "name": meta.get("name", code)})
            continue
        acc = round(z["correct"] / z["attempts"] * 100)
        rec = {"code": code, "name": meta.get("name", code), "attempts": z["attempts"], "correct": z["correct"], "acc": acc}
        (bad if acc < 70 else good).append(rec)
    bad.sort(key=lambda x: x["acc"]); good.sort(key=lambda x: -x["acc"])
    times = [a["time_spent_sec"] for a in rows if a["time_spent_sec"]]
    activity = {}
    for code, z in zones.items():
        s = section_of(code) or "?"
        activity[s] = activity.get(s, 0) + z["attempts"]
    return {
        "total": len(rows),
        "guessed": sum(1 for a in rows if a["is_guessed"]),
        "counted": len(counted),
        "correct": correct,
        "accuracy": round(correct / len(counted) * 100) if counted else 0,
        "avg_time_sec": round(sum(times) / len(times)) if times else None,
        "streak": _streak(rows),
        "zones_bad": bad, "zones_good": good, "zones_none": none,
        "errors": [{"type": c["t"], "text": c["txt"], "count": c["c"]} for c in causes],
        "activity_sections": activity,
        "days": [{"date": r["d"], "total": r["t"], "correct": r["c"]} for r in day_rows],
        "recent": [dict(a) for a in rows[:20]],
        **v2.school_stats(sid),
        **v2.study_history(sid),
    }

# ---------------- публичные API ----------------
@app.get("/api/tasks")
def api_tasks():
    return [v2.public_task(t) for t in TASKS if not t.get("incomplete") and not t.get("legacy_demo")]

@app.get("/api/kes")
def api_kes():
    tree_file = ROOT / "data" / "catalog_tree.json"
    if tree_file.exists():
        tree = json.loads(tree_file.read_text(encoding="utf-8"))
        tree["sections"] = {k:v for k,v in tree["sections"].items() if k.isdigit() and 1 <= int(k) <= 25}
        tree["sections"].update(INF_SECTIONS)
        tree["subsections"] = _catalog_subsections()
        for k,v in tree["subsections"].items(): v["tasks"] = sum(k in t.get("zones",[]) and not t.get("incomplete") and not t.get("legacy_demo") for t in TASKS)
        return tree
    counts = {}
    for t in TASKS:
        counts[t["zone"]] = counts.get(t["zone"], 0) + 1
    return {"sections": KES_SECTIONS,
            "subsections": {k: {"name": v[0], "grades": v[1], "tasks": counts.get(k, 0)} for k, v in KES_SUBSECTIONS.items()}}

@app.get("/api/causes")
def api_causes():
    return [{"id": i, "text": t, "type": ty} for i, t, ty in ERROR_CAUSES]

@app.get("/api/students/{sid}/stats")
def api_student_stats(sid: int):
    return student_stats(sid) | v2.study_history(sid)

# ---------------- админ API ----------------
@app.get("/api/admin/students")
def admin_students(request: Request):
    require_admin(request)
    conn = get_db()
    rows = conn.execute("""SELECT s.id, s.cls, s.last_name, s.first_name,
        COUNT(a.id) total,
        SUM(CASE WHEN a.is_correct=1 AND a.is_guessed=0 THEN 1 ELSE 0 END) correct,
        SUM(CASE WHEN a.id IS NOT NULL AND a.grading_status != 'pending' THEN 1 ELSE 0 END) counted,
        MAX(a.created_at) last_act
        FROM students s LEFT JOIN attempts a ON a.student_id=s.id
        GROUP BY s.id ORDER BY s.cls, s.last_name""").fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["name"] = f"{r['last_name']} {r['first_name']}"
        d["accuracy"] = round(r["correct"] / r["counted"] * 100) if r["counted"] else 0
        out.append(d)
    return out

@app.delete("/api/admin/students/{sid}")
def delete_practice_account(sid: int, request: Request):
    require_admin(request)
    with v2.db() as c:
        if c.execute("SELECT 1 FROM demo_students WHERE student_id=?", (sid,)).fetchone():
            raise HTTPException(409, "Профили тренировочных классов защищены от удаления.")
        v2.clear_sessions(c, "student_id=?", (sid,))
        c.execute("DELETE FROM students WHERE id=?", (sid,))
    return {"ok": True}

@app.get("/api/admin/passport")
def admin_passport(request: Request):
    require_admin(request)
    conn = get_db()
    ans = {f"{r['source']}|{r['status']}": r["c"] for r in
           conn.execute("SELECT source, status, COUNT(*) c FROM task_answers GROUP BY source, status").fetchall()}
    conn.close()
    visible = [t for t in TASKS if not t.get("incomplete") and not t.get("legacy_demo")]
    per = {}
    for t in visible:
        s = section_of(t["zone"]) or "?"
        d = per.setdefault(s, {"tasks": 0, "with_images": 0, "ai": 0, "verified": 0})
        d["tasks"] += 1
        if t.get("local_images_url"):
            d["with_images"] += 1
    qid_zone = {t["qid"]: (section_of(t["zone"]) or "?") for t in visible}
    conn = get_db()
    for r in conn.execute("SELECT qid, status FROM task_answers").fetchall():
        s = qid_zone.get(r["qid"])
        if not s or s not in per:
            continue
        if r["status"] == "verified":
            per[s]["verified"] += 1
        elif r["status"] == "draft":
            per[s]["ai"] += 1
    conn.close()
    tree_file = ROOT / "data" / "catalog_tree.json"
    section_names = {}
    if tree_file.exists():
        try:
            section_names = json.loads(tree_file.read_text(encoding="utf-8")).get("sections", {})
        except Exception:
            section_names = {}
    return {
        "total": len(visible),
        "section_names": section_names | {n:"Информатика · "+title for n,title in INF_SECTIONS.items()},
        "with_images": sum(1 for t in visible if t.get("local_images_url")),
        "ai_drafts": ans.get("ai|draft", 0),
        "verified": ans.get("ai|verified", 0) + ans.get("teacher|verified", 0),
        "queue": ans.get("ai|draft", 0),
        "per_section": per,
    }

@app.get("/api/admin/analytics")
def admin_analytics(request: Request):
    """Сравнительная аналитика по всем ученикам для панели учителя."""
    require_admin(request)
    conn = get_db()
    include_demo = request.query_params.get("scope") != "practice"
    if not include_demo:
        # Temporary views apply the SAME population to every aggregate, even when class names overlap.
        conn.execute("CREATE TEMP VIEW report_students AS SELECT * FROM main.students WHERE id NOT IN (SELECT student_id FROM main.demo_students)")
        conn.execute("CREATE TEMP VIEW report_attempts AS SELECT * FROM main.attempts WHERE student_id IN (SELECT id FROM report_students)")
    else:
        conn.execute("CREATE TEMP VIEW report_students AS SELECT * FROM main.students WHERE id IN (SELECT student_id FROM main.demo_students)")
        conn.execute("CREATE TEMP VIEW report_attempts AS SELECT * FROM main.attempts WHERE student_id IN (SELECT id FROM report_students)")
    stu = conn.execute("SELECT id, cls, last_name, first_name, EXISTS(SELECT 1 FROM demo_students d WHERE d.student_id=s.id) demo FROM report_students s").fetchall()
    students = []
    for s in stu:
        st = student_stats(s["id"])
        students.append({"id": s["id"], "cls": s["cls"], "demo":bool(s["demo"]),
                         "name": f"{s['last_name']} {s['first_name']}",
                         "total": st["total"], "counted": st["counted"], "correct": st["correct"],
                         "accuracy": st["accuracy"], "avg_time_sec": st["avg_time_sec"],
                         "streak": st["streak"], "guessed": st["guessed"]})
    task_rows = conn.execute("""SELECT qid, kes_code, COUNT(*) att,
        SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END) cor
        FROM report_attempts WHERE grading_status != 'pending' GROUP BY qid HAVING att>=3""").fetchall()
    used_zones = {r["kes_code"] for r in conn.execute(
        "SELECT DISTINCT kes_code FROM report_attempts WHERE kes_code IS NOT NULL").fetchall()}
    err_rows = conn.execute("""SELECT ec.text t, ec.type ty, COUNT(*) c FROM report_attempts a
        JOIN error_causes ec ON ec.id=a.error_cause_id GROUP BY ec.id ORDER BY c DESC""").fetchall()
    tempo = conn.execute("""SELECT COUNT(*) total, COUNT(DISTINCT DATE(created_at)) days,
        AVG(time_spent_sec) avg_t FROM report_attempts""").fetchone()
    guessed_total = conn.execute("SELECT COUNT(*) c FROM report_attempts WHERE is_guessed=1").fetchone()["c"]
    conn.close()

    rated = [s for s in students if s["counted"] > 0]
    by_acc = sorted(rated, key=lambda x: -x["accuracy"])
    by_cnt = sorted(students, key=lambda x: -x["total"])
    hard = [{"qid": r["qid"], "kes": r["kes_code"], "att": r["att"],
             "acc": round(r["cor"] / r["att"] * 100)} for r in sorted(task_rows, key=lambda r: r["cor"] / r["att"])[:3]]
    easy = [{"qid": r["qid"], "kes": r["kes_code"], "att": r["att"],
             "acc": round(r["cor"] / r["att"] * 100)} for r in
            sorted([r for r in task_rows if r["cor"] / r["att"] >= 0.7], key=lambda r: -r["att"])[:3]]
    catalog_subsections = _catalog_subsections()
    untouched = [{"code": c, "name": meta.get("name", c)} for c, meta in catalog_subsections.items() if c not in used_zones]
    classes = {}
    for s in students:
        d = classes.setdefault(s["cls"], {"n": 0, "correct": 0, "counted": 0, "k": 0})
        d["n"] += 1
        if s["counted"]:
            d["correct"] += s["correct"]; d["counted"] += s["counted"]; d["k"] += 1
    days = tempo["days"] or 1
    return {
        "students": students, "include_demo":include_demo,
        "top_acc": by_acc[:3],
        "low_acc": sorted(rated, key=lambda x: x["accuracy"])[:3],
        "top_cnt": by_cnt[:3],
        "low_cnt": list(reversed(by_cnt[-3:])),
        "hard_tasks": hard, "easy_tasks": easy,
        "untouched": untouched,
        "errors": [{"text": r["t"], "type": r["ty"], "count": r["c"]} for r in err_rows],
        "guessed_total": guessed_total,
        "tempo": {"total": tempo["total"], "active_days": tempo["days"],
                  "per_day": round(tempo["total"] / days, 1),
                  "per_student_day": round(tempo["total"] / max(1, len(students) * days), 1),
                  "avg_time_sec": round(tempo["avg_t"] or 0)},
        "class_summary": [{"cls": k, "n": v["n"],
                           "active":v["k"],"correct":v["correct"],"counted":v["counted"],
                           "accuracy": round(100*v["correct"]/v["counted"]) if v["counted"] else None}
                          for k, v in sorted(classes.items())],
    }

# Teacher-only import. The live task indices are rebuilt on restart.
import tempfile, threading, time, zipfile
from import_originals import archive_block, assign_topic, event_history, import_bundle, preview_prepared, read_records, report_event
IMPORT_LOCK = threading.Lock()
BANK_PROGRESS = {}
BANK_PROGRESS_LOCK = threading.Lock()
BANK_PROGRESS_ID = re.compile(r"[a-zA-Z0-9_-]{16,80}")
BANK_PROGRESS_TTL = 900


def bank_progress_key(request, progress_id):
    if not BANK_PROGRESS_ID.fullmatch(progress_id):
        raise HTTPException(422,"Недопустимый ID операции")
    return (v2.digest(request.cookies.get(v2.COOKIE,'')),progress_id)


def prune_bank_progress(now):
    for item in list(BANK_PROGRESS):
        if now-BANK_PROGRESS[item]["updated"] > BANK_PROGRESS_TTL:
            del BANK_PROGRESS[item]


def bank_progress_callback(request, progress_id):
    if not progress_id:
        return lambda *args: None
    key=bank_progress_key(request,progress_id)
    with BANK_PROGRESS_LOCK:
        now=time.monotonic()
        prune_bank_progress(now)
        if key in BANK_PROGRESS:
            raise HTTPException(409,"Эта операция уже запущена; начните с новым ID")
        if len(BANK_PROGRESS)>=128:
            finished=[k for k in BANK_PROGRESS if BANK_PROGRESS[k]["phase"] in {"done","error"}]
            if not finished:
                raise HTTPException(429,"Слишком много операций импорта")
            del BANK_PROGRESS[min(finished,key=lambda k:BANK_PROGRESS[k]["updated"])]
        BANK_PROGRESS[key]={"phase":"queued","done":0,"total":None,"updated":now}
    def update(phase,done=0,total=None):
        with BANK_PROGRESS_LOCK:
            if key in BANK_PROGRESS:
                BANK_PROGRESS[key]={"phase":phase,"done":done,"total":total,"updated":time.monotonic()}
    return update


@app.get('/api/v2/teacher/bank/progress/{progress_id}')
def get_bank_progress(request:Request, progress_id:str):
    require_admin(request)
    key=bank_progress_key(request,progress_id)
    with BANK_PROGRESS_LOCK:
        prune_bank_progress(time.monotonic())
        record=BANK_PROGRESS.get(key)
        return {k:record[k] for k in ("phase","done","total")} if record else {"phase":"queued","done":0,"total":None}


BANK_ROUTE_ERRORS = (ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError, OSError, zipfile.BadZipFile)


@app.get('/api/v2/teacher/bank/import-status')
def bank_import_status(request: Request):
    require_admin(request)
    categories=range(1,26)
    available=[t for t in TASKS if not t.get('incomplete') and not t.get('legacy_demo')]
    counts={str(n):sum(any(str(z).split('.')[0]==str(n) for z in t.get('zones',[])) for t in available) for n in categories}
    active_live={t['qid'] for t in available}
    loaded={t['qid'] for t in TASKS}
    staged=read_records()
    groups={}
    for task in staged:
        if task.get('official_block'):
            groups.setdefault(task['official_block'],[]).append(task)
    live_groups={}
    for task in available:
        if task.get('official_block'):
            live_groups.setdefault(task['official_block'],[]).append(task)
    complete_groups={key:rows for key,rows in live_groups.items()
        if len(rows)==5 and {t.get('official_position') for t in rows}=={1,2,3,4,5}}
    built_in=complete_groups.keys()-groups.keys()
    blocks=[]
    for block in sorted(built_in):
        rows=complete_groups[block]
        first=min(rows,key=lambda t:t.get("official_position",99))
        label=(first.get("source_code") or (first.get("source_provenance") or {}).get("document") or block).split(" · вопрос")[0]
        if len(label)>108:label=label[:105]+"…"
        blocks.append({'id':block,'label':label,'count':5,'archived':False,'waiting_restart':False,'editable':False,
                       'practice':any(t.get("authored") for t in rows),
                       'source_urls':sorted({t["url"] for t in rows if t.get("url")})})
    for block, rows in groups.items():
        archived=all(row.get('import_archived') for row in rows)
        blocks.append({'id':block,'count':len(rows),'archived':archived,'editable':True,
                       'waiting_restart':any(((row['qid'] in active_live) == archived) or row['qid'] not in loaded for row in rows),
                       'source_urls':sorted({row['url'] for row in rows if row.get('url')})})
    by_qid={t['qid']:t for t in TASKS}
    topic_changes=sum(t['qid'] in by_qid and (t.get('zone'),t.get('zones'))!=
                      (by_qid[t['qid']].get('zone'),by_qid[t['qid']].get('zones')) for t in staged)
    return {'counts':counts,'waiting_restart':sum(t['qid'] not in loaded and not t.get('import_archived') for t in staged),
            'topic_changes':topic_changes,'complete_blocks':len(complete_groups),
            'official_blocks':sum(not any(t.get('authored') for t in rows) for rows in complete_groups.values()),
            'practice_blocks':sum(any(t.get('authored') for t in rows) for rows in complete_groups.values()),'blocks':blocks}


@app.get('/api/v2/teacher/bank/quality')
def bank_quality(request: Request):
    require_admin(request)
    def view(t,reason):
        return {'qid':t['qid'],'zone':t.get('zone',''),'source':t.get('url',''),'reason':reason}
    missing=[view(t,t['condition_issue']) for t in TASKS if t.get('condition_issue')]
    labels={'answer':'Ответ пересчитан по точному исходному условию.',
            'diagram':'Схема восстановлена по обозначениям на сохранённых оригинальных фрагментах. Не в масштабе.'}
    repaired=[view(t,labels.get(t['condition_repair'],'Формула или условие восстановлены по сохранённому тексту.'))
              for t in TASKS if t.get('condition_repair')]
    return {'held':missing,'repaired':repaired}


@app.get('/api/v2/teacher/bank/topics')
def bank_topics(request:Request, number:int|None=None, unmapped:bool=True, page:int=1):
    require_admin(request)
    if number is not None and not 1<=number<=25 or page<1:
        raise HTTPException(422,'Выберите позицию 1–25 и известную страницу.')
    records=read_records()
    loaded={t["qid"]:t for t in TASKS}
    subset=[]
    for r in records:
        if r.get('import_archived'):continue
        try:n=bank_catalog.position(r.get("official_position") or str(r.get("zone","")).split(".",1)[0])
        except ValueError:continue # unreadable older row; do not edit it here
        if number is not None and n!=number:continue
        z=r.get("zone") or f"{n}.source"
        pending=z==f"{n}.source"
        if unmapped and not pending:continue
        qid=r["qid"]
        current=loaded.get(qid)
        waiting=(not current or (z,r.get("zones"))!=(current.get("zone"),current.get("zones")))
        subset.append({"qid":qid,"number":n,"zone":z,"zones":r.get("zones") or [z],
                       "classification_status":"unmapped" if pending else "mapped",
                       "source_id":r.get("source_id",""),"url":r.get("url",""),
                       "text":str(r.get("text") or "")[:240],"waiting_restart":waiting})
    subset.sort(key=lambda t:(t["number"],t["qid"]))
    size=12
    return {"tasks":subset[(page-1)*size:page*size],"total":len(subset),"page":page,"size":size,
            "topics":{key:obj["name"] for key,obj in bank_catalog.catalogue().items()}}


@app.patch('/api/v2/teacher/bank/topics/{qid}')
def change_bank_topic(request:Request, qid:str, data:dict):
    require_admin(request)
    if not data or not set(data)<={"zone","zones"}:
        raise HTTPException(422,'Разрешены только локальные поля zone и zones.')
    if not IMPORT_LOCK.acquire(blocking=False):
        raise HTTPException(409,'Банк уже обрабатывается.')
    try:
        row=assign_topic(qid,data.get('zone'),data.get('zones'))
        report_event('classify','ok',count=1,detail=f"{qid} → {row['zone']}")
        return {k:row[k] for k in ('zone','zones','classification_status')} | {'restart_required':True}
    except LookupError as exc:
        raise HTTPException(404,str(exc)) from None
    except BANK_ROUTE_ERRORS as exc:
        raise HTTPException(422,str(exc)[:300]) from None
    finally:
        IMPORT_LOCK.release()


@app.get('/api/v2/teacher/bank/history')
def bank_history(request: Request):
    require_admin(request)
    return {'events':event_history()}


@app.post('/api/v2/teacher/bank/preview-html')
def preview_html(request:Request, archive: UploadFile=File(...), source_url:str="", number:int|None=None, limit:int|None=None, progress_id:str=""):
    require_admin(request)
    from saved_page_parser import parse_bundle
    emit=bank_progress_callback(request,progress_id)
    try:
        emit("reading")
        if len(source_url)>2048:
            raise HTTPException(422,'Слишком длинная ссылка на источник')
        if archive.file.seek(0,2)>30_000_000:
            raise HTTPException(413,'ZIP должен быть меньше 30 МБ')
        archive.file.seek(0)
        with zipfile.ZipFile(archive.file) as z:
            prepared='tasks.jsonl' in z.namelist()
        archive.file.seek(0)
        result=preview_prepared(archive.file,number=number,limit=limit,progress=emit) if prepared else parse_bundle(archive.file,source_url,number=number,limit=limit,progress=emit)
        count=len(result['tasks'])
        report_event('preview','ok',count=count,detail='Нужна ссылка на источник' if result.get('missing_url') else '')
        emit("done",count,count)
        return result
    except HTTPException as exc:
        emit("error")
        report_event('preview','error',detail=exc.detail)
        raise
    except BANK_ROUTE_ERRORS as exc:
        emit("error")
        report_event('preview','error',detail=exc)
        raise HTTPException(422,str(exc)[:350]) from None
    finally:
        archive.file.close()


@app.post('/api/v2/teacher/bank/import')
def bank_import(request: Request, archive: UploadFile=File(...), progress_id:str=""):
    require_admin(request)
    emit=bank_progress_callback(request,progress_id)
    if not IMPORT_LOCK.acquire(blocking=False):
        emit("error")
        raise HTTPException(409,'Другой импорт уже выполняется')
    try:
        size=archive.file.seek(0,2)
        archive.file.seek(0)
        if size>30_000_000:raise HTTPException(413,'ZIP должен быть меньше 30 МБ')
        emit("reading",0,size)
        with tempfile.TemporaryDirectory(prefix='oge-import-') as d:
            target=Path(d)/'bank.zip';total=0
            with target.open('wb') as f:
                while True:
                    chunk=archive.file.read(1024*1024)
                    if not chunk:break
                    total+=len(chunk)
                    if total>30_000_000:raise HTTPException(413,'ZIP должен быть меньше 30 МБ')
                    f.write(chunk)
                    emit("reading",total,size)
            count=import_bundle(target,progress=emit)
        report_event('import','ok',count=count)
        emit("done",count,count)
        return {'imported':count,'restart_required':True}
    except HTTPException as exc:
        emit("error")
        report_event('import','error',detail=exc.detail)
        raise
    except BANK_ROUTE_ERRORS as exc:
        emit("error")
        report_event('import','error',detail=exc)
        raise HTTPException(422,str(exc)[:350]) from None
    finally:
        archive.file.close();IMPORT_LOCK.release()


def change_imported_block(request, block_id, archived):
    require_admin(request)
    if not IMPORT_LOCK.acquire(blocking=False):
        raise HTTPException(409,'Другой импорт уже выполняется')
    action='archive' if archived else 'restore'
    try:
        count=archive_block(block_id,archived)
        report_event(action,'ok',count=count,detail=block_id)
        return {'block_id':block_id,'archived':archived,'restart_required':True}
    except LookupError as exc:
        report_event(action,'error',detail=exc)
        raise HTTPException(404,str(exc)) from None
    except BANK_ROUTE_ERRORS as exc:
        report_event(action,'error',detail=exc)
        raise HTTPException(422,str(exc)[:350]) from None
    finally:
        IMPORT_LOCK.release()


@app.delete('/api/v2/teacher/bank/blocks/{block_id}')
def archive_imported_block(request: Request,block_id:str):
    return change_imported_block(request,block_id,True)


@app.post('/api/v2/teacher/bank/blocks/{block_id}/restore')
def restore_imported_block(request: Request,block_id:str):
    return change_imported_block(request,block_id,False)


# ---------------- страницы и статика ----------------
@app.get("/teacher.html")
def teacher_page(request: Request):
    if (v2.session(request) or {}).get("role")=="student": return RedirectResponse("/",status_code=303)
    f = ROOT / "frontend" / "teacher.html"
    if not f.exists():
        raise HTTPException(404, "teacher.html не найден в frontend/")
    return FileResponse(f)

v2.install(app, TASKS, student_stats, _prepare_html)
from teacher_dashboard import install_teacher
install_teacher(app, v2.db, v2.require_admin, v2.validate_class, _catalog_subsections, TASKS)

@app.get("/files/{rel:path}")
def serve_image(rel: str):
    try:
        path = state.asset_path(rel)
    except (ValueError, RuntimeError):
        raise HTTPException(404, "Изображение не найдено") from None
    if not path.is_file() or path.suffix.lower() not in {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        raise HTTPException(404, "Изображение не найдено")
    # Bundled presentation drawings keep source assets and their verification hashes intact.
    if rel.startswith(("data/figures/", "data/practice/", "data/official_assets/", "data/defense_assets/")) and path.suffix==".svg":
        view=ROOT / "views" / path.relative_to(ROOT)
        if view.is_file():path=view
    return FileResponse(path, headers={"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})
app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
