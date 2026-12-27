"""Offline large-bank verifier and reversible switch for OGE FIPI Defense.

Use an isolated workspace for all input checks. Never open SQLite, take the
site's port for mutual exclusion, and publish by atomically replacing one small
JSON pointer only after all assets and the entire catalogue are durable.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import hashlib
from html.parser import HTMLParser
import base64
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import uuid
from zipfile import ZipFile, ZIP_STORED

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0,str(BACKEND))
import bank_layers as layers
import demo_state as state
import bank_catalog
import ai_service
import import_originals as storage
from task_markup import _prepare_html

MAX_CARDS = 10000
MAX_ZIPS = 128
MAX_ENTRIES = 60000
MAX_UNPACKED = 1_000_000_000
MAX_COMPRESSED = 500_000_000
MAX_JSONL = 96_000_000
IMAGE_KEYS = ("local_images","solution_local_images")
POS = set(range(1,26))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(message):
    print(message, flush=True)


@contextmanager
def while_stopped():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        else:
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:
            listener.bind((state.HOST,state.PORT))
            listener.listen(1)
        except OSError:
            raise ValueError("Остановите сайт (Ctrl+C) и другие операции банка: порт 8000 занят.") from None
        yield


def check_directory():
    for path in (BACKEND / "students.db",BACKEND / "admin_secret.json",BACKEND / ".env"):
        if path.exists() or path.is_symlink():
            raise ValueError("Обрабатывается только локальная сборка для защиты без рабочей базы.")
    layers.direct(state.HOME)
    layers.direct(state.ASSETS)


def sources(inputs):
    result=[]
    for path in inputs or [state.ROOT / "BANK_IN"]:
        if path.is_symlink():
            raise ValueError("Используйте обычный ZIP или папку, не ссылку.")
        if path.is_dir():
            result.extend(sorted(p for p in path.iterdir() if p.suffix.lower()==".zip"))
        else:
            result.append(path)
    if not result:
        raise ValueError("В BANK_IN нет ZIP с tasks.jsonl. Поместите в неё только части одного банка.")
    if len(result)>MAX_ZIPS or len({p.resolve() for p in result})!=len(result):
        raise ValueError("Нужно от 1 до 128 различных ZIP.")
    for path in result:
        if path.suffix.lower()!=".zip" or not path.is_file() or path.is_symlink():
            raise ValueError(f"{path.name}: нужен обычный ZIP с tasks.jsonl.")
    if sum(f.stat().st_size for f in result)>MAX_COMPRESSED:
        raise ValueError("Все ZIP вместе должны занимать до 500 МБ.")
    return result


def check_row(t, line):
    if not isinstance(t,dict) or not isinstance(t.get("qid"),(str,int)):
        raise ValueError(f"Строка {line}: нужен объект с qid.")
    q=str(t["qid"])
    n=bank_catalog.position(t.get("number"))
    t["number"]=n
    if n<=5 and (not isinstance(t.get("block_id"),str) or not storage.BLOCK_ID.fullmatch(t["block_id"])
               or t.get("common_condition_verified") is not True
               or not isinstance(t.get("common_condition_digest"),str)
               or not bank_catalog.DIGEST.fullmatch(t["common_condition_digest"].lower())):
        raise ValueError(q+": требуется ID и подтверждённое общее условие №1–5 с SHA-256.")
    for k in ("text","html","url"):
        if not isinstance(t.get(k),str) or not t[k].strip():
            raise ValueError(f"{q}: отсутствует {k}.")
    for k in ("explanation","solution_html"):
        if t.get(k) is not None and not isinstance(t[k],str):
            raise ValueError(f"{q}: {k} должно быть текстом.")
    if t.get("answer") is not None and type(t["answer"]) not in (str,int,float):
        raise ValueError(f"{q}: неверный тип ответа.")
    if n<=19 and str(t.get("answer") or "").strip().casefold() in {"?", "—", "...", "нет ответа", "none", "null"}:
        raise ValueError(f"{q}: вместо ответа заглушка.")
    assets=set()
    for k in IMAGE_KEYS:
        entries=t.get(k,[])
        if not isinstance(entries,list) or len(entries)>60:
            raise ValueError(f"{q}: неверный список {k}.")
        for path in entries:
            if not isinstance(path,str) or not path or storage.safe_name(path)!=path:
                raise ValueError(f"{q}: неверный путь к рисунку.")
            assets.add(path)
    return assets


def no_nan(value):
    raise ValueError("Значение вне стандарта JSON: "+value)


def grouped(z, workspace):
    """Treat all five linked cards as a single unit even for interleaved rows."""
    entries=z.infolist()
    workspace.entries+=len(entries)
    workspace.bytes+=sum(entry.file_size for entry in entries)
    if workspace.entries>MAX_ENTRIES or workspace.bytes>MAX_UNPACKED:
        raise ValueError("В сумме допустимо 60 000 файлов и 1 ГБ после распаковки.")
    paths=set()
    for f in entries:
        name=storage.safe_name(f.filename)
        if name in paths or f.flag_bits&1:
            raise ValueError("Повторяющееся имя или зашифрованный файл: "+name)
        paths.add(name)
    if "tasks.jsonl" not in paths:
        raise ValueError("В корне ZIP нужен tasks.jsonl; архив самого сайта или PDF не подходит.")
    info=z.getinfo("tasks.jsonl")
    if info.file_size>MAX_JSONL:
        raise ValueError("Список tasks.jsonl больше 96 МБ.")
    groups={}
    with z.open(info) as handle:
        for i,line in enumerate(handle,1):
            if not line.strip():
                continue
            if len(line)>1_000_000:
                raise ValueError(f"Слишком длинная строка {i} в tasks.jsonl.")
            t=json.loads(line.decode('utf-8-sig'),parse_constant=no_nan)
            assets=check_row(t,i)
            workspace.total+=1
            if workspace.total>MAX_CARDS:
                raise ValueError("Одна операция поддерживает до 10 000 карточек.")
            identifier=("block",t["block_id"]) if t["number"]<=5 else ("single",i)
            group,refs=groups.setdefault(identifier,([],set()))
            group.append(t)
            refs.update(assets)
    if not groups:
        raise ValueError("Пустой tasks.jsonl.")
    for identifier,(group,refs) in groups.items():
        if identifier[0]=="block" and sorted(t["number"] for t in group)!=[1,2,3,4,5]:
            raise ValueError("Все пять связанных заданий должны быть в одном ZIP: "+str(identifier[1]))
        for ref in refs:
            if ref not in paths:
                raise ValueError(f"Нет файла {ref} для {group[0]['qid']}.")
            if ref=="tasks.jsonl" or z.getinfo(ref).file_size>storage.MAX_BYTES:
                raise ValueError(f"Недопустимый размер или имя рисунка: {ref}.")
        yield group, refs


def batches(z, workspace):
    """Bound decompression per batch; the regular site importer checks the content."""
    rows=[]; assets=set(); size=0
    for group,refs in grouped(z,workspace):
        body=[(json.dumps(t,ensure_ascii=False,allow_nan=False)+"\n").encode() for t in group]
        body_size=sum(map(len,body))
        measure=body_size+sum(z.getinfo(n).file_size for n in refs-assets)
        if rows and (len(rows)+len(group)>300 or len(assets|refs)>1500 or size+measure>40_000_000):
            yield rows, assets
            rows=[]; assets=set(); size=0
            measure=body_size+sum(z.getinfo(n).file_size for n in refs)
        if measure>40_000_000:
            raise ValueError("У одного блока более 40 МБ материалов: "+str(group[0]['qid']))
        size+=measure
        rows.extend(body); assets.update(refs)
    if rows:
        yield rows, assets


class Workspace:
    def __init__(self, path, *, quiet=False):
        self.path=path
        self.quiet=quiet
        self.entries=self.bytes=self.total=0
        self.rows=[]
        self.originals=[]  # Original identity collisions are checked per mode after staging.
        self.processed=0

    def asset_path(self, rel):
        state.asset_path(rel)  # applies the site's exact path and digest restrictions
        return self.path/Path(rel).name

    def model_image(self, rel):
        path=self.asset_path(rel)
        raw=path.read_bytes()
        png=(storage.prepare_svg(raw,use_cache=False)[0] if path.suffix==".svg"
             else storage.raster_png(raw))
        return base64.b64encode(png).decode("ascii")

    def check_model(self):
        images=0
        for row in self.rows:
            try:
                text,files=ai_service.context(row,load_image=self.model_image,strict=True)
                expected=sum(len(storage.Images(row.get(field)).src)
                             for field in ("html","solution_html"))
                if not text.strip() or len(files)!=expected:
                    raise ValueError("В запрос попали не все изображения или отсутствует текст.")
                images+=len(files)
            except ValueError as exc:
                raise ValueError(f"{row['qid']}: не удалось собрать запрос для ИИ: {exc}") from None
        emit(f"Локально подготовлен контекст ИИ для {len(self.rows)} карточек, вложений: {images}.")

    def load(self, path):
        with ZipFile(path) as src:
            for rows, refs in batches(src,self):
                with tempfile.TemporaryFile(dir=self.path.parent) as batch:
                    with ZipFile(batch,"w",compression=ZIP_STORED) as out:
                        out.writestr("tasks.jsonl",b"".join(rows))
                        for name in sorted(refs):
                            out.writestr(name,src.read(name))
                    batch.seek(0)
                    self.processed+=storage.process_bundle(batch,commit=True,workspace=self)
                    if not self.quiet:emit(f"  Проверено карточек: {self.processed}.")


class Display(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images=[]
        self.words=[]
    def handle_starttag(self,tag,attrs):
        if tag=="img":
            self.images.append(dict(attrs).get("src",""))
    def handle_data(self,value):
        self.words.append(value)


def visible(t):
    return not any(t.get(k) for k in ("import_archived","incomplete","legacy_demo"))


def inspect_cards(rows, *, quiet=False):
    """Use exactly the same renderer as the student and preserve image order."""
    seen={}; counts=Counter(); unmapped=0
    for t in rows:
        if not visible(t):
            continue
        q=t["qid"]
        n=t["official_position"]
        counts[n]+=1
        unmapped+=int(t["classification_status"]=="unmapped")
        for prefix,kind in [("","html"),("solution_","solution_html")]:
            raw=t.get(kind) or ""
            if not raw:
                continue
            refs=t[prefix+"image_refs"]
            paths=t[prefix+"local_images"]
            display=_prepare_html({"html":raw,"image_refs":refs,"local_images":paths})
            mapping={ref:"/files/"+path for ref,path in zip(refs,paths)}
            rendered=Display(); rendered.feed(display);rendered.close()
            if [mapping[x] for x in storage.Images(raw).src]!=rendered.images:
                raise ValueError(f"{q}: в представлении сайта потерян рисунок или нарушен порядок.")
            words=" ".join(" ".join(rendered.words).split())
            if not rendered.images and not words:
                raise ValueError(f"{q}: после отображения {kind} пусто.")
            if not prefix:
                # Include formula/table markup to avoid collapsing visually different maths.
                key=digest(json.dumps([" ".join(display.split()),t.get("options",[])],
                                      ensure_ascii=False,sort_keys=True).encode())
                if key in seen:
                    raise ValueError(f"Повтор условия с теми же рисунками: {seen[key]}, {q}.")
                seen[key]=q
    if not quiet:
        emit(f"Всего: {sum(counts.values())}. Позиций: {len(counts)}/25. "
             f"Полных блоков №1–5: {counts[1]}. Без подтемы: {unmapped}.")
        if set(counts)!=POS:
            emit("Нет позиций: "+", ".join(map(str,sorted(POS-set(counts))))+".")
    return counts


def identity(row):
    """A reused QID must refer to the same statement, marking key and assets."""
    keys=("html","text","answer","explanation","solution_html","url","options","official_position",
          "official_block","common_condition_digest","local_images","image_refs",
          "solution_local_images","solution_image_refs","response_kind","answer_only")
    return digest(json.dumps([row.get(k) for k in keys],sort_keys=True,ensure_ascii=False).encode())


def check_history(conf, incoming):
    current=layers.read_rows(state.HOME,conf["active"])
    ids={str(r["qid"]):identity(r) for r in incoming}
    for path in state.BUILTIN:
        with path.open(encoding="utf-8") as file:
            for line in file:
                if not line.strip():continue
                q=str(json.loads(line)["qid"])
                if q in ids:
                    raise ValueError("Новое задание затрагивает исторический ID: "+q)
    for key in conf["editions"]:
        for row in current if key==conf["active"] else layers.read_rows(state.HOME,key):
            q=str(row["qid"])
            if q in ids and ids[q]!=identity(row):
                raise ValueError("Изменены данные прежнего ID: "+q+". Задайте новый ID у источника.")
    return current


def metrics(rows, include_builtin):
    cards=list(rows)
    if include_builtin:
        for path in state.BUILTIN:
            with path.open(encoding="utf-8") as file:
                cards.extend(json.loads(line) for line in file if line.strip())
    from condition_audit import apply as audit_condition
    cards=[dict(t) for t in cards]
    for t in cards:audit_condition(t)
    def applied(t):
        return any(str(z).split(".")[0] in {"1","2","3","4","5"} for z in t.get("zones",[]))
    counts=Counter(t.get("text","") for t in cards if applied(t))
    rows=[t for t in cards if visible(t) and
          not (applied(t) and counts[t.get("text","")]>1 and not t.get("official_block"))]
    catalogue=bank_catalog.catalogue()
    codes={z for r in rows for z in r.get("zones",[]) if z in catalogue}
    return len(rows),len(codes),len(catalogue)


def merge(current, new, include_builtin):
    byid={r["qid"]:r for r in current}
    blocks={r.get("official_block") for r in current if r.get("official_block")}
    known=set()
    def remember(row):
        try:known.add(storage.canonical_source(row.get("url")))
        except ValueError:pass
    if include_builtin:
        for path in state.BUILTIN:
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():remember(json.loads(line))
    for row in current:remember(row)
    result=list(current); expanded = 0
    for row in new:
        if row["qid"] in byid:
            old=byid[row["qid"]]
            # Same content; never replace the teacher's primary topic with a new one.
            if row["classification_status"]=="mapped":
                before=old.get("zones") or [old.get("zone")]
                codes=list(dict.fromkeys([z for z in before if z in bank_catalog.catalogue()]+row["zones"]))
                if codes!=before:
                    bank_catalog.assign_record(old,codes[0],codes)
                    expanded+=1
            continue
        if row.get("official_block") in blocks:
            raise ValueError("ID блока уже занят в текущем банке: "+row["official_block"])
        if storage.canonical_source(row["url"]) in known:
            raise ValueError("Повтор ссылки из рабочего каталога: "+row["qid"])
        result.append(row)
    if expanded:
        emit(f"Расширены подтемы без замены основного кода: {expanded}.")
    return result


def verify_assets(rows, workspace=None):
    seen=set()
    for row in rows:
        for key in IMAGE_KEYS:
            for ref in row.get(key,[]):
                if ref in seen:
                    continue
                seen.add(ref)
                if not ref.startswith("demo-imports/"):
                    raise ValueError("Некорректный путь к добавленному рисунку.")
                dest=state.asset_path(ref)
                path=dest if dest.exists() or workspace is None else workspace.asset_path(ref)
                if not path.is_file() or path.stat().st_size>storage.MAX_BYTES or digest(path.read_bytes())!=path.stem:
                    raise ValueError("Нет рисунка или он изменился: "+path.name)
    return len(seen)


def save_catalogue(config, workspace, rows, include_builtin):
    active=config["active"]
    key=datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:12]
    state.HOME.mkdir(exist_ok=True)
    state.ASSETS.mkdir(exist_ok=True)
    path=layers.rows_path(state.HOME,key)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise ValueError("Конфликт версий; повторите операцию.")
    for f in workspace.path.iterdir():
        dest=state.asset_path("demo-imports/"+f.name)
        if dest.exists():
            if dest.read_bytes()!=f.read_bytes():
                raise ValueError("Повреждён существующий рисунок: "+f.name)
            continue
        # The existing file is never overwritten, even if a run was interrupted.
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=state.ASSETS,delete=False) as handle:
                tmp=Path(handle.name)
                handle.write(f.read_bytes())
                handle.flush()
                os.fsync(handle.fileno())
            if dest.exists():
                raise ValueError("Рисунок изменился во время записи: "+f.name)
            tmp.rename(dest)
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    storage.write_jsonl(path,rows)
    if layers.read_rows(state.HOME,key)!=rows:
        raise ValueError("Контрольное чтение рабочего файла не совпало.")
    verify_assets(rows)
    conf=dict(active=key,version=1,editions={**config["editions"], key:include_builtin},
              previous=config["previous"]+[active])
    if layers.selection(state.HOME)!=config:
        raise ValueError("Каталог изменился во время записи. Повторите операцию.")
    layers.publish(state.HOME,conf)
    emit(f"Каталог активирован: {key}. Добавленных карточек в этом профиле: {len(rows)}.")
    emit("Запустите start.bat. Исходная база, статистика и учётные записи не перезаписывались.")


def change(cmd, inputs, confirm_replace=False):
    config=layers.selection(state.HOME)
    active=config["active"]
    if cmd=="status":
        for key,builtin in config["editions"].items():
            rows=layers.read_rows(state.HOME,key)
            size,topics,total=metrics(rows,builtin)
            emit(("* " if key==active else "  ")+key+(" [со встроенными]" if builtin else " [отдельный]")+
                 f": {size} видимых карточек, {topics}/{total} подтем.")
        return
    if cmd in {"restore","activate"}:
        if cmd=="restore":
            if not config["previous"]:
                raise ValueError("Нет более раннего активного каталога.")
            key=config["previous"].pop()
        else:
            if len(inputs)!=1 or str(inputs[0]) not in config["editions"]:
                raise ValueError("Укажите ID профиля из команды status.")
            key=str(inputs[0])
            if key==active:
                emit("Этот каталог уже активен.");return
            config["previous"].append(active)
        verify_assets(layers.read_rows(state.HOME,key))
        config["active"]=key
        layers.publish(state.HOME,config)
        emit("Активный каталог: "+key+". Запустите start.bat.")
        return

    files=sources(inputs)
    with tempfile.TemporaryDirectory(prefix="oge-catalogue-") as tmp:
        folder=Path(tmp)/"assets";folder.mkdir()
        stage=Workspace(folder)
        for i,path in enumerate(files,1):
            emit(f"{i}/{len(files)}: {path.name}")
            try:stage.load(path)
            except Exception as e:raise ValueError(f"{path.name}: {e}") from None
        new=stage.rows
        if not new or len(new)!=stage.total:
            raise ValueError("Число проверенных и прочитанных записей различается.")
        counts=inspect_cards(new)
        stage.check_model()
        current=check_history(config,new)
        emit(f"Проверено уникальных изображений: {verify_assets(new,stage)}.")
        if cmd=="verify":
            emit("Проверка структуры и рисунков пройдена. Подлинность и математическая верность ключей не оценивались.")
            emit("Режим «Проверить»: данные сайта не изменялись.")
            return
        if cmd=="replace" and set(counts)!=POS:
            raise ValueError("Для замены нужны все позиции №1–25. Для неполного пакета используйте добавление.")
        keep_builtin=cmd=="add" and config["editions"][active]
        rows=merge([dict(t) for t in current],new,keep_builtin) if cmd=="add" else new
        if cmd=="add" and len(rows)>len(current) and current:
            inspect_cards([r for r in rows if r.get("official_position") and r.get("classification_status")])
        verify_assets(rows,stage)
        if rows==current and keep_builtin==config["editions"][active]:
            emit("Все записи уже в рабочем каталоге. Изменений нет.");return
        prev=metrics(current,config["editions"][active])[0]
        size,covered,total=metrics(rows,keep_builtin)
        emit(f"На сайте было: {prev}. Станет: {size}. Подтемы: {covered}/{total}.")
        if cmd=="replace" and confirm_replace:
            emit("Замена скроет прежние карточки из каталога, не удаляя учётные записи и историю.")
            if size < prev:
                emit("ВНИМАНИЕ: новый каталог меньше действующего. Чтобы увеличить банк, используйте BANK_ADD.bat.")
            if input("Введите число "+str(size)+" для замены или нажмите Enter для отмены: ").strip()!=str(size):
                emit("Замена отменена. Каталог не менялся.");return
        save_catalogue(config,stage,rows,keep_builtin)


def main():
    parser=argparse.ArgumentParser(description="Смена банка OGE FIPI без удаления истории")
    parser.add_argument("command",choices=["verify","add","replace","restore","activate","status"])
    parser.add_argument("inputs",nargs="*",type=Path)
    parser.add_argument("--confirm-replace",action="store_true",help="запросить число активных задач перед заменой")
    args=parser.parse_args()
    if args.command in {"restore","status"} and args.inputs:
        parser.error("Этой команде не требуются файлы.")
    check_directory()
    with while_stopped():
        change(args.command,args.inputs,args.confirm_replace)


if __name__=="__main__":
    try:main()
    except (Exception, KeyboardInterrupt) as exc:
        print("Операция остановлена: "+str(exc or "отменена пользователем"),file=sys.stderr)
        raise SystemExit(1) from None
