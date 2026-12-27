"""Import an authorized original bank bundle, without guessing missing questions.
The ZIP contains tasks.jsonl and its local image paths. See IMPORT_ORIGINALS_RU.md.
"""
import base64, io, json, re, zipfile, hashlib, os, tempfile, logging, threading
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from collections import defaultdict, Counter
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from bs4 import BeautifulSoup
import bleach
from svg_renderer import prepare_svg, raster_png, RenderError, MAX_BYTES
import demo_state as state
import bank_catalog
OUT=state.ROWS
LOG_LOCK=threading.Lock()
BLOCK_ID = re.compile(r'[a-zA-Z0-9_\-А-Яа-яЁё]{1,64}')
class Images(HTMLParser):
    def __init__(self,s):super().__init__();self.src=[];self.feed(s or '')
    def handle_starttag(self,t,attrs):
        if t=='img':self.src.append(dict(attrs).get('src',''))

def safe_name(p):
    a=PurePosixPath(p)
    if a.is_absolute() or '..' in a.parts or '\\' in p or ':' in p or not p:raise ValueError('Недопустимый путь: '+str(p))
    return str(a)

def validate_archive(z):
    infos=z.infolist()
    if len(infos)>5000 or sum(x.file_size for x in infos)>150_000_000:
        raise ValueError('Слишком большой архив')
    names=set()
    for item in infos:
        name=safe_name(item.filename)
        if name in names or item.flag_bits&1:
            raise ValueError('Повторяющееся имя или зашифрованный файл: '+name)
        names.add(name)


def read_records():
    if OUT.is_symlink():raise RuntimeError("Файл импортированного банка не должен быть ссылкой.")
    return [json.loads(l) for l in OUT.read_text(encoding="utf-8").splitlines() if l.strip()] if OUT.exists() else []


def write_records(records):
    if OUT.is_symlink():raise RuntimeError("Файл импортированного банка не должен быть ссылкой.")
    write_jsonl(OUT, records)


def write_jsonl(path, records):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def event_history():
    path = state.HOME / "bank-events.jsonl"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 1_000_000:
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
            if isinstance(event,dict):
                out.append(event)
        except ValueError:
            continue
    return list(reversed(out[-100:]))


def report_event(action, status, *, count=0, detail=""):
    try:
        with LOG_LOCK:
            path = state.HOME / "bank-events.jsonl"
            if path.is_symlink():
                raise RuntimeError("Журнал банка не должен быть ссылкой")
            events = list(reversed(event_history()))
            event = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "action": action,
                     "status": status, "count": count, "detail": str(detail)[:350]}
            write_jsonl(path, (events + [event])[-100:])
    except (OSError, RuntimeError):
        logging.getLogger(__name__).exception("Не удалось записать журнал банка")


def archive_block(block_id, archived):
    state.require_start()
    if not BLOCK_ID.fullmatch(block_id):
        raise ValueError("Недопустимый ID блока")
    records = read_records()
    block = [row for row in records if row.get("official_block") == block_id]
    if not block:
        raise LookupError("Импортированный блок не найден")
    for row in block:
        if archived:
            row.update(import_archived=True, legacy_demo=True)
        elif row.get("import_archived"):
            row.pop("import_archived")
            row.pop("legacy_demo", None)
            row.pop("incomplete", None)
    write_records(records)
    return len(block)


def assign_topic(qid, zone, zones):
    """Atomic, teacher-approved classification of a staged import, never of bundled records."""
    state.require_start()
    if not re.fullmatch(r"source-[A-Za-z0-9_-]{1,50}",qid):
        raise LookupError("Можно размечать только добавленные через импорт задания.")
    records = read_records()
    entry = next((r for r in records if r.get("qid")==qid),None)
    if entry is None:
        raise LookupError("Импортированное задание не найдено.")
    if entry.get("import_archived"):
        raise ValueError("Сначала восстановите архивный блок.")
    bank_catalog.assign_record(entry,zone,zones)
    write_records(records)
    return entry


def canonical_source(value):
    value = str(value or "").strip()
    url = urlsplit(value)
    if len(value)>2048 or url.scheme!="https" or not url.hostname or url.username or url.password:
        raise ValueError("Нужна полная HTTPS-ссылка на источник без учётных данных")
    query = [(k,v) for k,v in parse_qsl(url.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunsplit((url.scheme, url.netloc.lower(), url.path.rstrip("/") or "/", urlencode(sorted(query)), url.fragment))


def process_bundle(bundle, *, commit, number=None, limit=None, progress=None, workspace=None):
    emit = progress or (lambda *args: None)
    if workspace is None:
        state.require_start()
        import bank_layers
        existing = read_records()
        retired = list(bank_layers.inactive(state.HOME,bank_layers.selection(state.HOME),
                                            (t["qid"] for t in existing)))
        originals=[json.loads(l) for path in state.BUILTIN if path.is_file() for l in path.read_text(encoding='utf8').splitlines() if l.strip()]
    else:
        if not commit:
            raise ValueError("Проверка рабочей копии не поддерживает карточки предпросмотра.")
        # Offline, isolated staging; no SQLite connection and no production writes.
        existing, originals, retired = workspace.rows, workspace.originals, []
    seen={str(r['qid']) for r in existing+retired}
    def sections(t):return {str(z).split('.')[0] for z in (t.get('zones') or [t.get('zone','')])}
    applied=[t for t in originals if sections(t)&{'1','2','3','4','5'}]
    repeated=Counter(t.get('text','') for t in applied)
    recoverable={str(t['qid']):t for t in applied if repeated[t.get('text','')]>1 or t.get('incomplete')}
    source_ids={str(r['qid']) for r in originals}
    def usable_url(row):
        try:return canonical_source(row.get("url"))
        except (ValueError,TypeError):return None
    known_urls = {value for r in originals if (value:=usable_url(r))}
    imported_urls = {value for r in existing+retired if (value:=usable_url(r))}
    batch_urls = {}
    staged={};new=[];groups=defaultdict(list);assets={};cards=[]; source_rows=[]
    preview_bytes=0
    preview_assets=0
    def clean_options(value):
        if not isinstance(value,list) or len(value)>30:
            raise ValueError("Не более 30 вариантов ответа")
        result=[]
        for item in value:
            text=item.get("text") if isinstance(item,dict) else item
            if not isinstance(text,str) or not text.strip():
                raise ValueError("Неверный формат варианта ответа")
            result.append({"text":text.strip()[:750]})
        return result
    with zipfile.ZipFile(bundle) as z:
        validate_archive(z)
        if z.getinfo('tasks.jsonl').file_size > 20_000_000:
            raise ValueError('Слишком большой список задач')
        rows=[json.loads(l) for l in z.read('tasks.jsonl').decode('utf-8-sig').splitlines() if l.strip()]
        if not rows or len(rows)>1000:raise ValueError('Ожидаются 1–1000 заданий')
        for t in rows:
            if not isinstance(t,dict) or t.get("qid") is None or t.get("number") is None:
                raise ValueError("Неверный формат записи в tasks.jsonl")
            t["qid"], t["number"] = str(t["qid"]), bank_catalog.position(t["number"])
        if not commit:
            from saved_page_parser import select_tasks
            rows = select_tasks(rows, number, limit)
            if len(rows)>100:
                raise ValueError("Для предпросмотра выберите до 100 заданий за раз.")
        for index,t in enumerate(rows):
            emit("checking",index,len(rows))
            if not isinstance(t,dict) or not isinstance(t.get('html'),str) or not isinstance(t.get('text'),str) or t.get('qid') is None or t.get('number') is None:
                raise ValueError("Неверный формат записи в tasks.jsonl")
            q=t['qid'];n=t['number'];source_url=canonical_source(t.get('url'))
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}',q):raise ValueError('Проверьте исходный ID задания')
            try:meta=bank_catalog.import_metadata(t,n,q)
            except ValueError as exc:raise ValueError(f"{q}: {exc}") from None
            if not str(t.get('text','')).strip() or not str(t.get('html','')).strip():raise ValueError(q+': отсутствует условие')
            if n<=19 and (t.get('answer') is None or not str(t.get('answer','')).strip()):raise ValueError(q+': нет проверенного краткого ответа')
            if not meta['answer_only'] and not str(t.get('explanation') or '').strip() and not str(t.get('solution_html') or '').strip():raise ValueError(q+': нет решения или критериев оценивания')
            new_id='source-'+q
            # The missing original can be recovered as a new record; never mutate historical IDs.
            restore=n<=5 and q in recoverable and str(n) in sections(recoverable[q]) and source_url==usable_url(recoverable[q])
            block=str(t.get("block_id") or "")
            if n<=5 and not BLOCK_ID.fullmatch(block):
                raise ValueError(q+": у №1–5 нужен block_id")
            repeated_within_block = n<=5 and batch_urls.get(source_url)==block
            if (new_id in seen or new_id in source_ids or q in seen or source_url in imported_urls
                or (source_url in batch_urls and not repeated_within_block)
                or ((q in source_ids or source_url in known_urls) and not restore)):
                raise ValueError("Повтор задания или ссылки: "+q)
            seen.add(new_id)
            batch_urls[source_url]=block if n<=5 else None
            rec={k:t.get(k) for k in ('text','html','answer','explanation','solution_html','url')}
            rec.update(meta)
            rec.update(qid=new_id,kes=[f'№{n}'],options=clean_options(t.get("options",[])),source_name='Импортированный оригинал')
            if n<=5:
                rec.update(official_block=block)
                groups[block].append(rec)
            previews={}
            for kind,refs_key,paths_key in [('html','image_refs','local_images'),('solution_html','solution_image_refs','solution_local_images')]:
                refs=t.get(refs_key,[]);paths=t.get(paths_key,[])
                if not isinstance(refs,list) or not isinstance(paths,list) or not all(isinstance(x,str) and x for x in refs+paths):
                    raise ValueError(q+': некорректный список изображений '+kind)
                occurrences=Images(rec.get(kind)).src
                if len(occurrences)>60 or len(refs)>60 or len(refs)!=len(paths) or set(occurrences)!=set(refs) or len(set(refs))!=len(refs):raise ValueError(q+': неполное соответствие картинок '+kind)
                mapped=[]
                for path in paths:
                    path=safe_name(path)
                    try:info=z.getinfo(path)
                    except KeyError:raise ValueError(f"{q}: не найдено изображение {path}") from None
                    if info.file_size>MAX_BYTES:raise ValueError('Изображение больше 8 МБ: '+path)
                    data=z.read(info);suffix=Path(path).suffix.lower()
                    dest='demo-imports/'+hashlib.sha256(data).hexdigest()+suffix
                    if dest not in staged:
                        try:
                            if suffix=='.svg':
                                png=prepare_svg(data, use_cache=commit and workspace is None)[0]
                            elif suffix in {'.png','.jpg','.jpeg','.webp','.gif'}:
                                png=raster_png(data)
                            else:
                                raise ValueError('Неизвестный формат: '+path)
                        except RenderError as exc:
                            raise ValueError(f'{q}, {path}: {exc}') from None
                        staged[dest]=data
                        if not commit:
                            assets[dest]="data:image/png;base64,"+base64.b64encode(png).decode()
                            preview_assets+=len(assets[dest])
                            if preview_assets>36_000_000:
                                raise ValueError("Слишком большой предпросмотр. Разделите архив на части.")
                    mapped.append(dest)
                rec[refs_key]=refs;rec[paths_key]=mapped
                if not commit:
                    # Use an independently cleaned HTML tree; never render remote URLs.
                    from saved_page_parser import TAGS,LABELS
                    preview = BeautifulSoup(bleach.clean(rec.get(kind) or "", tags=TAGS, attributes=LABELS,strip=True),"html.parser")
                    temp_urls=dict(zip(refs,mapped))
                    for img in preview.find_all("img"):
                        if img.get("src") not in temp_urls:
                            img.decompose()
                        else:
                            img["src"]=assets[temp_urls[img["src"]]]
                            preview_bytes+=len(img["src"])
                            if preview_bytes>36_000_000:
                                raise ValueError("Слишком большой предпросмотр. Разделите архив на части.")
                    previews[kind]=str(preview)
            if not commit:
                cards.append({"qid":q,"number":n,"url":rec["url"],"answer":rec["answer"],
                              "block_id":block,"options":rec["options"],**meta,
                              "preview_html":previews["html"],"preview_solution":previews["solution_html"],"solution_preview_html":previews["solution_html"]})
                source_rows.append(t)
            new.append(rec)
    emit("checking",len(rows),len(rows))
    for block,rs in groups.items():
        if any(t.get('official_block')==block for t in existing) or sorted(t['official_position'] for t in rs)!=[1,2,3,4,5] or len({(t['text'],t['html']) for t in rs})!=5:raise ValueError('Нужен новый полный блок №1–5: '+block)
        hashes={t['common_condition_digest'] for t in rs}
        if len(hashes)!=1:
            raise ValueError('Разные отпечатки общего условия в блоке '+block)
        pdf_rows=[t for t in rs if bank_catalog.is_pdf_record(t)]
        if pdf_rows and (len(pdf_rows)!=5 or len({t['source_provenance']['sha256'] for t in rs})!=1
                        or not set.intersection(*(set(t["local_images"]) for t in rs))):
            raise ValueError("В пяти заданиях блока из PDF должен присутствовать один и тот же оригинал общего условия: "+block)
    if not commit:
        emit("packaging",0,None)
        from saved_page_parser import make_summary
        if sum(len(c["preview_html"])+len(c["preview_solution"]) for c in cards)>36_000_000:
            raise ValueError("Слишком большой предпросмотр. Разделите архив на части.")
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as d, zipfile.ZipFile(bundle) as src:
            d.writestr("tasks.jsonl", "\n".join(json.dumps(t,ensure_ascii=False) for t in source_rows)+"\n")
            files={p for t in source_rows for key in ("local_images","solution_local_images") for p in t.get(key,[])}
            for path in sorted(files):
                d.writestr(path,src.read(path))
        if out.tell()>30_000_000:
            raise ValueError("Слишком большой архив. Разделите материалы.")
        return {"tasks":cards,"bundle":base64.b64encode(out.getvalue()).decode(),"missing_url":False,
                "summary":make_summary(source_rows,number,limit)}
    # Stage only new content-addressed files. Never overwrite an existing original.
    created=[]
    try:
        for index,(dest,data) in enumerate(staged.items()):
            emit("saving",index,len(staged)+1)
            f=state.asset_path(dest) if workspace is None else workspace.asset_path(dest)
            if f.exists():
                if f.read_bytes()!=data:raise ValueError('Конфликт существующего файла: '+f.name)
                continue
            with f.open('xb') as handle:
                created.append(f)
                handle.write(data)
        emit("saving",len(staged),len(staged)+1)
        if workspace is None:
            write_records(existing+new)
        else:
            workspace.rows.extend(new)
        emit("saving",len(staged)+1,len(staged)+1)
    except Exception:
        for f in created:f.unlink(missing_ok=True)
        raise
    if workspace is None:
        print('Импортировано:',len(new),'полных блоков №1–5:',len(groups),'файлов:',len(staged))
    return len(new)



def import_bundle(bundle, *, progress=None):
    return process_bundle(bundle, commit=True, progress=progress)


def preview_prepared(bundle, *, number=None, limit=None, progress=None):
    return process_bundle(bundle, commit=False, number=number, limit=limit, progress=progress)
