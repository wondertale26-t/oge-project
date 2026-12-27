"""Offline-only exporter of authorized FIPI mathematics sources."""
import argparse, base64, csv, io, json, os, re, sys, tempfile, zipfile
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PROJECT = 'DE0E276E497AB3784C3FC4CC20248DC0'
OFFICIAL = {'fipi.ru','doc.fipi.ru','oge.fipi.ru'}
POSITIONS = set(range(1,26))


def official(url):
    p=urlsplit(str(url or ''))
    if p.scheme!='https' or p.hostname not in OFFICIAL or p.username or p.password or p.port not in (None,443):
        raise ValueError('Нужна ссылка HTTPS на официальный домен ФИПИ.')
    if p.hostname=='oge.fipi.ru':
        proj=parse_qs(p.query).get('proj',[])
        if proj and proj!=[PROJECT]:
            raise ValueError('Другая предметная область ФИПИ.')
    return str(url)


def position(value):
    if re.fullmatch(r'\d{1,2}',str(value or '')) and int(value) in POSITIONS:
        return int(value)
    return None


def load_map(path):
    if not path:return {}
    found=defaultdict(set)
    with path.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            q=str(row.get('qid') or '').strip().upper()
            n=position(row.get('number'))
            if not re.fullmatch(r'[A-Z0-9_-]{1,50}',q) or n is None:
                raise ValueError('Некорректная запись в CSV ID → позиция.')
            official(row.get('source'))
            if not re.fullmatch(r'20\d\d',row.get('year') or ''):
                raise ValueError('Для соответствия укажите год.')
            found[q].add(n)
    return dict(found)


def navigator(path):
    if path.suffix.lower()!=".pdf":
        raise ValueError("Для Навигатора нужен PDF: в плоском тексте теряются границы строк таблицы.")
    try:import pymupdf as fitz
    except ImportError:raise ValueError("Для Навигатора установите PyMuPDF.") from None
    with fitz.open(path) as doc:
        full="\n".join(p.get_text() for p in doc)
        year=re.search(r"ОГЭ[\s\-–—]*(20\d\d)",full,re.I)
        if not year or PROJECT not in full:raise ValueError("Не подтверждён год или проект математики в PDF.")
        rows=set()
        for page in doc:
            for table in page.find_tables().tables:
                values=table.extract()
                if not values:continue
                head=" ".join(c or "" for c in values[0])
                if not re.search(r"Задание\s+Номера\s+заданий\s+из\s+открытого\s+банка",head,re.I):continue
                for row in values[1:]:
                    cells=[str(c or "").strip() for c in row if str(c or "").strip()]
                    n=position(cells[0]) if cells else None
                    if not n or len(cells)<2:continue
                    ids=" ".join(cells[1:])
                    if not re.fullmatch(r"[A-F0-9]{6}(?:[\s,;]+[A-F0-9]{6})*[\s,;]*",ids):continue
                    rows.update((q,n,year[1]) for q in re.findall(r"\b[A-F0-9]{6}\b",ids))
        if not rows:raise ValueError("Не удалось однозначно считать строки таблицы Навигатора.")
        return sorted(rows)


def validate_groups(rows, errors):
    groups=defaultdict(list)
    for r in rows:
        if r['number']<=5:groups[r.get('block_id')].append(r)
    denied=set()
    for block,items in groups.items():
        valid=isinstance(block,str) and re.fullmatch(r'[\w-]{1,64}',block)
        if not valid or sorted(t['number'] for t in items)!=[1,2,3,4,5]:
            for t in items:
                denied.add(t['qid']);errors.append({'qid':t['qid'],'error':'Нужен подтверждённый полный блок №1–5 с общим условием.'})
    return [t for t in rows if t['qid'] not in denied]


def make_rows(raw,mapping,errors):
    rows=[]; seen=set()
    for i,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
        if not line.strip():continue
        qid=None
        try:
            r=json.loads(line)
            if not isinstance(r,dict):raise ValueError('Ожидается объект JSON.')
            qid=str(r.get('qid') or '').strip()
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,50}',qid) or qid.upper() in seen:
                raise ValueError('Некорректный или дублирующийся ID.')
            r['url']=official(r.get('url') or r.get('source_url'))
            explicit=position(r.get('number') or r.get('official_position'))
            matches=mapping.get(qid.upper(),set())
            if len(matches)>1 or (explicit and matches and explicit not in matches):
                raise ValueError('Противоречивое соответствие номера.')
            n=explicit or next(iter(matches),None)
            if n is None:raise ValueError('Неизвестный номер; ID, тема и порядок выдачи не определяют позицию.')
            if not str(r.get('text') or '').strip() or not str(r.get('html') or '').strip():
                raise ValueError('Нет полного условия/HTML.')
            if n<=19 and not str(r.get('answer') if r.get('answer') is not None else '').strip():
                raise ValueError('Нет проверенного краткого ответа.')
            if not str(r.get('solution_html') or r.get('explanation') or '').strip() and not (n<=19 and r.get('answer_only') is True):
                raise ValueError('Нет решения или критериев оценивания.')
            row=dict(r,qid=qid,number=n)
            if n<=5 and isinstance(row.get('block_id'),str) and not row.get('common_condition_verified'):
                raise ValueError('Подтвердите общее условие: common_condition_verified=true для каждой строки блока.')
            for rk,pk in (('image_refs','local_images'),('solution_image_refs','solution_local_images')):
                refs,paths=row.get(rk,[]),row.get(pk,[])
                if not isinstance(refs,list) or not isinstance(paths,list) or len(refs)!=len(paths):
                    raise ValueError('Неполное соответствие ссылок рисункам.')
                for name in paths:
                    if not isinstance(name,str) or not name or ':' in name or '\\' in name or name.startswith('/') or '..' in name.split('/'):
                        raise ValueError('Рисунок должен лежать в архиве по относительному пути.')
            seen.add(qid.upper()); rows.append(row)
        except (ValueError,TypeError,AttributeError) as e:
            errors.append({'line':i,'qid':qid,'error':str(e)})
    return rows


def project_modules(platform):
    sys.path.insert(0,str(platform.resolve()/'backend'))
    import saved_page_parser as saved
    import import_originals as storage
    saved.SUPPORTED.update(POSITIONS)
    return saved,storage


def build(args):
    saved,storage=project_modules(args.platform)
    mapping=load_map(args.map)
    catalog_file=args.platform/'data'/'catalog_tree.json'
    catalog=json.loads(catalog_file.read_text(encoding="utf-8-sig"))["subsections"]
    topics={code: meta["name"] for code,meta in catalog.items() if position(code.split('.')[0])}
    errors=[]
    with zipfile.ZipFile(args.input) as original:
        storage.validate_archive(original)
        if 'tasks.jsonl' in original.namelist():
            origin=original
            rows=make_rows(origin.read('tasks.jsonl'),mapping,errors)
        else:
            converted=html_bundle(args,original,saved,storage,mapping)
            origin=zipfile.ZipFile(io.BytesIO(base64.b64decode(converted['bundle'])))
            rows=make_rows(origin.read('tasks.jsonl'),mapping,errors)
        assets={}
        valid=[]
        for row in rows:
            try:
                n=row["number"]
                primary=row.get("zone")
                given=row.get("zones")
                if given is not None and not isinstance(given,list):
                    raise ValueError(f"Недопустимый список подтем для позиции №{n}")
                zones=given or ([primary] if primary else [])
                fallback=f"{n}.source"
                if zones==[fallback] and primary in (None,"",fallback):
                    row["zone"],row["zones"]=fallback,[fallback]
                elif zones:
                    if any(not isinstance(z,str) or z not in topics or int(z.split('.')[0])!=n for z in zones):
                        raise ValueError(f"Недопустимая подтема для позиции №{n}")
                    if primary and primary not in zones:
                        raise ValueError("Основная подтема отсутствует в zones")
                    row["zone"],row["zones"]=primary or zones[0],list(dict.fromkeys(zones))
                for key in ('local_images','solution_local_images'):
                    for name in row.get(key,[]):
                        if name in assets:continue
                        if origin.getinfo(name).file_size>storage.MAX_BYTES:
                            raise ValueError('Слишком большой рисунок')
                        raw=origin.read(name)
                        if Path(name).suffix.lower()=='.svg':storage.prepare_svg(raw,use_cache=False)
                        elif Path(name).suffix.lower() in {'.png','.jpg','.jpeg','.gif','.webp'}:storage.raster_png(raw)
                        else:raise ValueError('Неизвестный тип рисунка')
                        assets[name]=raw
                valid.append(row)
            except (ValueError,KeyError,OSError) as exc:errors.append({'qid':row['qid'],'error':str(exc)})
        rows=validate_groups(valid,errors)
        totals=Counter(r['number'] for r in rows)
        by_topic=Counter(z for r in rows for z in (r.get("zones") or []) if z in topics)
        report={'input':getattr(args,'original_name',args.input.name),'rows':len(rows),
                'coverage':{str(n):totals[n] for n in sorted(POSITIONS)},
                'catalog_subtopics_total':len(topics),'catalog_subtopics_covered':len(by_topic),
                'catalog_coverage':{z:{'label':label,'count':by_topic[z]} for z,label in topics.items()},
                'unclassified_subtopics':[r["qid"] for r in rows if not any(z in topics for z in (r.get("zones") or []))],
                'answer_only':sum(r.get("answer_only") is True for r in rows),
                'complete_blocks':len({r['block_id'] for r in rows if r['number']<=5}),'excluded':errors}
        args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        if not rows:return 2
        if args.output.exists():raise ValueError('Выходной ZIP уже существует: укажите другое имя.')
        try:
            with zipfile.ZipFile(args.output,'x',compression=zipfile.ZIP_DEFLATED) as out:
                out.writestr('tasks.jsonl',''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
                for name in sorted({p for r in rows for k in ('local_images','solution_local_images') for p in r.get(k,[])}):
                    out.writestr(name,assets[name])
            if args.output.stat().st_size>30_000_000:raise ValueError('ZIP превышает лимит платформы 30 МБ; разделите выгрузку.')
        except Exception:
            args.output.unlink(missing_ok=True)
            raise
        return 0


def html_bundle(args,archive,saved,storage,mapping):
    # Saved public pages with explicit fields or caller-supplied manifest; no URL fetching.
    names=archive.namelist()
    manifest=json.loads(archive.read('manifest.json').decode('utf-8-sig')) if 'manifest.json' in names else {}
    pages=manifest.get('pages',[])
    if not isinstance(pages,list):raise ValueError('В manifest.json ожидается список pages.')
    shared_ids=set()
    for page in pages:
        entries=page.get('problems',[page])
        for item in entries:
            qid=str(item.get('qid') or '').upper()
            found=mapping.get(qid,set())
            if not item.get('number') and qid and len(found)==1:item['number']=next(iter(found))
            if item.get('block_id') and item.get('shared_selector'):shared_ids.add(str(item['block_id']))
            if item.get('block_id') and item.get('common_condition_verified') is True:shared_ids.add(str(item['block_id']))
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as staging:
        for member in archive.infolist():
            if not member.is_dir() and member.filename!='manifest.json':staging.writestr(member.filename,archive.read(member))
        staging.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False))
    result=saved.parse_bundle(buf,args.source or '')
    # The existing HTML importer retains the shared text in all five cards.
    src=io.BytesIO(base64.b64decode(result['bundle']))
    buf=io.BytesIO()
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as stage:
        rows=[json.loads(line) for line in z.read('tasks.jsonl').decode().splitlines()]
        for row in rows:
            if row.get('block_id') in shared_ids or '<strong>Общее условие</strong>' in row.get('html',''):
                row['common_condition_verified']=True
        stage.writestr('tasks.jsonl',''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
        for n in z.namelist():
            if n!='tasks.jsonl':stage.writestr(n,z.read(n))
    result['bundle']=base64.b64encode(buf.getvalue()).decode()
    return result


def build_pdf(args, *, official_demo=False):
    from pdf_input import make
    args.map=None
    args.original_name=args.input.name
    if args.input.stat().st_size>60_000_000:raise ValueError("PDF/ZIP больше 60 МБ.")
    with tempfile.TemporaryDirectory() as dest:
        dest=Path(dest)
        if official_demo:
            args.manifest=Path(__file__).with_name("DEMO_2027_MANIFEST.json")
            meta=json.loads(args.manifest.read_text(encoding="utf-8"))
            if zipfile.is_zipfile(args.input):
                import hashlib
                with zipfile.ZipFile(args.input) as z:
                    candidates=[item for item in z.infolist() if item.filename.lower().endswith(".pdf") and 0<item.file_size<=16_000_000 and not item.flag_bits&1]
                    if not candidates or len(candidates)>10:raise ValueError("Не найден официальный PDF внутри допустимого ZIP.")
                    match=next((raw for item in candidates if hashlib.sha256(raw:=z.read(item)).hexdigest()==meta["pdf_sha256"]),None)
                if match is None:raise ValueError("Официальный ZIP не соответствует проверенной демоверсии‑2027.")
                args.input=dest/"demo.pdf"
                args.input.write_bytes(match)
        rows,images=make(args,official,position)
        archive=dest/"verified-pdf.zip"
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('tasks.jsonl',''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows))
            for key,data in images.items():z.writestr(key,data)
        args.input=archive
        return build(args)


def main():
    parser=argparse.ArgumentParser(description='Локальный конвертер банка математики ФИПИ')
    sub=parser.add_subparsers(dest='command',required=True)
    b=sub.add_parser('build')
    for key in ('platform','input','output','report'):b.add_argument('--'+key,type=Path,required=True)
    b.add_argument('--map',type=Path); b.add_argument('--source')
    n=sub.add_parser('navigator')
    n.add_argument('--input',type=Path,required=True); n.add_argument('--output',type=Path,required=True); n.add_argument('--source',required=True)
    p=sub.add_parser('pdf')
    for key in ('platform','input','manifest','output','report'):p.add_argument('--'+key,type=Path,required=True)
    d=sub.add_parser('demo2027')
    for key in ('platform','input','output','report'):d.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.command=='build':return build(args)
        if args.command in {'pdf','demo2027'}:return build_pdf(args,official_demo=args.command=='demo2027')
        source=official(args.source)
        tuples=navigator(args.input)
        with args.output.open('x',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(['qid','number','year','source'])
            writer.writerows((qid,num,year,source) for qid,num,year in tuples)
        return 0
    except (ValueError,OSError,zipfile.BadZipFile,ImportError,KeyError,TypeError) as exc:
        print(f'Ошибка: {exc}',file=sys.stderr)
        if args.command in {'build','pdf','demo2027'} and not args.report.exists():
            args.report.write_text(json.dumps({'fatal':str(exc)},ensure_ascii=False),encoding='utf-8')
        return 2

if __name__=='__main__':raise SystemExit(main())
