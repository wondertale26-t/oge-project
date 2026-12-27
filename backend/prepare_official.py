"""Populate the local official-reference layer on demand. No Sdamgia networking."""
import concurrent.futures
import json
import os
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import sys
from urllib.request import build_opener

import demo_state as state

TOOLS = Path(__file__).resolve().with_name("fipi_sources")
DATA = state.ROOT / "data"
ROWS = DATA / "official_defense.jsonl"
MARKER = DATA / "official_sources_done.json"
ASSETS = DATA / "official_assets"
SOURCES = {"demo2027":25,"manual2026":17,"editions":11,"borisovo":5,"applied2025":5,"proofs2024":2,"guide24flat":5}

def make_batch(name,work):
    # Imports are done before threads start, because fipi_bank imports from backend.
    from fipi_sources import build_fipi_num8 as nums, applied_and_proofs as appl
    from fipi_sources import build_supplement as supplement, borisovo as bor
    from fipi_sources import fipi_bank, targeted
    out=work/(name+".zip")
    if name=="guide24flat":
        from fipi_sources import guide24_flat
        guide24_flat.build(out)
        return [out]
    if name in {"applied2025","proofs2024"}:
        targeted.apply(work,out,group="applied" if name=="applied2025" else "proofs")
        return [out]
    if name=="demo2027":
        url="https://doc.fipi.ru/oge/demoversii-specifikacii-kodifikatory/2027/ma_9_2027.zip"
        raw=nums.package(2027,url,None)
        input=work/"ma_9_2027.zip"
        input.write_bytes(raw)
        args=SimpleNamespace(input=input,platform=state.ROOT,output=out,report=work/"report.json")
        if fipi_bank.build_pdf(args,official_demo=True):raise ValueError("Формат демоверсии не совпал.")
        return [out]
    if name=="manual2026":
        supplement.run(out)
        return [out]
    if name=="borisovo":
        bor.build(out)
        return [out]
    archives=work/"input";archives.mkdir()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        running={}
        for year,data in nums.EDITIONS.items():
            running[year]=pool.submit(nums.package,year,f"{nums.ROOT}/{year}/{data[0]}",None)
        for year,future in running.items():(archives/f"{year}.zip").write_bytes(future.result())
    second=work/"proofs_and_applied.zip"
    nums.build(out,archives);appl.build(second,archives)
    return [out,second]

def atomic(path, data):
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            temporary=Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)

def checkpoint(content, done):
    return {"done":sorted(done),"sha256":hashlib.sha256(content).hexdigest()}


def known_sources():
    if not MARKER.is_file() or not ROWS.is_file():
        return set()
    marker=json.loads(MARKER.read_text(encoding="utf-8"))
    actual=hashlib.sha256(ROWS.read_bytes()).hexdigest()
    for entry in (marker,marker.get("pending")):
        if isinstance(entry,dict) and entry.get("sha256")==actual:
            return set(entry.get("done",[]))&set(SOURCES)
    raise ValueError("Встроенный каталог ФИПИ был изменён. Автообновление остановлено.")


def publish(rows, prior_sources, finished_sources):
    """Allow restart on either side of the atomic catalogue replacement."""
    old=ROWS.read_bytes() if ROWS.is_file() else b""
    before=checkpoint(old,prior_sources)
    after=checkpoint(rows,finished_sources)
    # First publish a checkpoint accepting both valid generations. If launch
    # stops between writes, the hash of ROWS still resolves exactly one generation.
    atomic(MARKER,json.dumps({**before,"pending":after},ensure_ascii=False).encode())
    atomic(ROWS,rows)
    atomic(MARKER,json.dumps(after,ensure_ascii=False).encode())


def prepare(offline=False):
    if offline:return
    # Distinct local state; never overwrite existing task banks or old accounts.
    if any(p.is_symlink() for p in (ROWS,MARKER,ASSETS)):
        raise ValueError("Дополнительный слой не должен быть ссылкой.")
    done=known_sources()
    if done==set(SOURCES):
        return
    print("Подготовка материалов ФИПИ. Дождитесь завершения загрузки.",flush=True)
    prior_sources=done.copy()
    sys.path.insert(0,str(TOOLS))
    import bank_switch
    successful=[]
    errors=[]
    with tempfile.TemporaryDirectory(prefix="oge-fipi-sources-",dir=state.HOME) as d:
        temp=Path(d)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            jobs={}
            for name in SOURCES:
                if name in done:continue
                work=temp/name;work.mkdir()
                jobs[pool.submit(make_batch,name,work)]=name
            for future in concurrent.futures.as_completed(jobs):
                name=jobs[future]
                try:
                    outputs=future.result()
                    staged=temp/("assets_"+name);staged.mkdir()
                    pack=bank_switch.Workspace(staged,quiet=True)
                    for path in outputs:pack.load(path)
                    bank_switch.inspect_cards(pack.rows,quiet=True)
                    if len(pack.rows)!=SOURCES[name]:raise ValueError("Неполный комплект.")
                    successful.append((name,pack.rows,staged))
                except Exception as exc:
                    errors.append(name+": "+str(exc))
        if successful:
            previous={} if not ROWS.is_file() else {r["qid"]:r for r in map(json.loads,filter(str.strip,ROWS.read_text(encoding="utf-8").splitlines()))}
            ASSETS.mkdir(exist_ok=True)
            for name,new,staged in successful:
                for f in staged.iterdir():
                    data=f.read_bytes()
                    if hashlib.sha256(data).hexdigest()!=f.stem:raise ValueError("Неверный отпечаток изображения.")
                    dest=ASSETS/f.name
                    if not dest.is_file():atomic(dest,data)
                    elif dest.read_bytes()!=data:raise ValueError("Несовпадение изображения: "+f.name)
                for r in new:
                    for field in ("local_images","solution_local_images"):
                        r[field]=[p.replace("demo-imports/","data/official_assets/",1) for p in r.get(field,[])]
                    r["source_name"]="ФИПИ · официальный материал"
                    if r["qid"] in previous and previous[r["qid"]]!=r:
                        raise ValueError("Конфликт идентификаторов ФИПИ: "+r["qid"])
                    previous[r["qid"]]=r
                done.add(name)
            content="".join(json.dumps(r,ensure_ascii=False)+"\n" for r in previous.values()).encode()
            publish(content,prior_sources,done)
            print(f"Официальные материалы ФИПИ: {len(previous)} карточек, подготовленных локально.",flush=True)
    if errors:
        print("Некоторые источники не загрузились; сайт всё равно запустится. Повторите запуск с интернетом.",flush=True)
        for e in errors:print("  "+e,flush=True)
