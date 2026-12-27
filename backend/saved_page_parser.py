"""Parse authorized saved problem pages offline; never fetch URLs or change the bank."""
import base64
import hashlib
import io
import json
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
import zipfile

from bs4 import BeautifulSoup
import bleach

from import_originals import safe_name, validate_archive
import bank_catalog
from svg_renderer import prepare_svg, raster_png, RenderError, MAX_BYTES, ALLOWED as SVG_TAGS

from task_markup import TAGS, attributes as LABELS
EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
ANSWER = "[data-oge-answer], .answer, .prob_answer, .answer_text"
SOLUTION = "[data-oge-solution], .solution, .prob_solution, [id^='solution']"
SHARED = "[data-oge-common], [data-oge-shared], .block_condition, .prob_common, .common_condition"
OPTIONS = "[data-oge-options] > li, [data-oge-options] > [data-option], .prob_options > li, .answer_options > li"
CATEGORY = "[data-oge-category], .prob_theme, .prob_category"
SUPPORTED = set(bank_catalog.POS)
SVG_NAMES = {word.lower():word for word in SVG_TAGS}
SVG_ATTRIBUTES = {word.lower():word for word in """viewBox preserveAspectRatio gradientUnits gradientTransform
    clipPathUnits maskUnits maskContentUnits textLength lengthAdjust patternUnits patternContentUnits
    patternTransform markerUnits markerWidth markerHeight refX refY spreadMethod pathLength""".split()}
CONDITION = "[data-oge-condition], .pbody, .problem_text, .condition"


def compact_text(node):
    if node is None:
        return ""
    return " ".join(node.stripped_strings).strip()


def metadata(root, page, defaults, source_hint, *, allow_page_fallback=True):
    head=root.select_one('.prob_nums,.prob_num,[data-oge-header]')
    match=re.search(r'(?:Тип|Задание)\s*\d{1,2}\s*№\s*(\d+)',compact_text(head),re.I)
    link = (head or root).select_one("a[href*='problem?id='], a[href*='bank/index.php?']")
    canonical = page.select_one("link[rel=canonical]")
    og_url = page.select_one("meta[property='og:url']")
    page_address=(canonical or {}).get("href") or (og_url or {}).get("content") or source_hint
    block_parent = root.find_parent(attrs={"data-block-id": True})
    block = root.get("data-block-id") or defaults.get("block_id") or (block_parent or {}).get("data-block-id") or ""
    url = (root.get("data-source-url") or root.get("data-url") or (link or {}).get("href")
           or defaults.get("url") or (page_address if allow_page_fallback or block else "") or "")
    if url and not urlsplit(url).scheme and not url.startswith("//") and page_address:
        url = urljoin(page_address, url)
    query = parse_qs(urlsplit(url).query)
    qid = (root.get("data-qid") or root.get("data-id") or defaults.get("qid")
           or (match and match[1]) or (query.get("id") or query.get("qid") or [""])[0])
    if not qid:
        found = re.search(r"(?:prob(?:lem)?_?)?(\d+)$", root.get("id", ""))
        if found:
            qid = found[1]
    number = root.get("data-number") or defaults.get("number")
    if not number:
        found = re.search(r"(?:Тип|Задание)\s*№?\s*(\d{1,2})\b", compact_text(root.select_one(".prob_nums,.prob_num,[data-oge-header]")) or compact_text(root), re.I)
        number = found and found[1]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,50}", str(qid or "")) or str(number) not in {str(n) for n in SUPPORTED}:
        raise ValueError("Нет ID задания или номера ОГЭ (1–25). Уточните их в manifest.json.")
    if url and (urlsplit(url).scheme != "https" or not urlsplit(url).hostname):
        raise ValueError(f"{qid}: требуется полная HTTPS-ссылка на источник")
    if url and (len(url) > 2048 or urlsplit(url).username or urlsplit(url).password):
        raise ValueError(f"{qid}: недопустимая ссылка на источник")
    if block and not re.fullmatch(r"[a-zA-Z0-9_\-А-Яа-яЁё]{1,64}", str(block)):
        raise ValueError(f"{qid}: некорректный block_id")
    category = root.get("data-oge-category") or defaults.get("source_category") or defaults.get("category") or compact_text(root.select_one(CATEGORY))
    return {"qid": str(qid), "number": int(number), "url": url, "block_id": str(block),
            "source_category": str(category or "").strip()[:250]}


def select_tasks(tasks, number=None, limit=None):
    if number is not None and number not in SUPPORTED:
        raise ValueError("Поддерживаются позиции №1–25.")
    if limit is not None and not 1 <= limit <= 100:
        raise ValueError("Лимит: 1–100 комплектов.")
    # Treat a linked block as one selection unit. Validate each selected unit whole.
    units = {}
    seen = set()
    for row in tasks:
        qid = row["qid"]
        if qid in seen:
            raise ValueError(f"Повтор ID {qid}")
        seen.add(qid)
        n = row["number"]
        if number is not None and (n > 5 if number <= 5 else n != number):
            continue
        block = row.get("block_id") or ""
        if n <= 5 and not block:
            raise ValueError(f"{qid}: заданиям №1–5 нужен общий block_id")
        key = ("block", block) if n <= 5 else ("task", qid)
        units.setdefault(key, []).append(row)
    if not units:
        raise ValueError("В архиве нет заданий выбранного номера.")
    selected = []
    for key, rows in list(units.items())[:limit]:
        if key[0] == "block":
            rows.sort(key=lambda t: t["number"])
            if [r["number"] for r in rows] != [1, 2, 3, 4, 5]:
                raise ValueError(f"Для {key[1]} нужны все пять разных заданий №1–5.")
        selected.extend(rows)
    return selected


def make_summary(tasks, number=None, limit=None):
    numbers = {str(n): sum(row["number"] == n for row in tasks) for n in sorted(SUPPORTED)}
    return {"count": len(tasks), "complete_blocks": len({row.get("block_id") for row in tasks if row["number"] <= 5}),
            "numbers": numbers, "selected_number": number, "limit": limit}


def parse_bundle(archive, source_hint="", *, number=None, limit=None, progress=None):
    emit = progress or (lambda *args: None)
    if number is not None and number not in SUPPORTED:
        raise ValueError("Поддерживаются позиции №1–25.")
    if limit is not None and not 1 <= limit <= 100:
        raise ValueError("Лимит: 1–100 комплектов.")
    images, previews, tasks, cards = {}, {}, [], []
    chosen_units=set()
    budget = 0
    with zipfile.ZipFile(archive) as z:
        validate_archive(z)
        files = {safe_name(f.filename): f for f in z.infolist() if not f.is_dir()}
        if "manifest.json" in files and files["manifest.json"].file_size > 1_000_000:
            raise ValueError("Слишком большой manifest.json")
        manifest = json.loads(z.read("manifest.json").decode("utf-8-sig")) if "manifest.json" in files else {}
        if not isinstance(manifest, dict):
            raise ValueError("Ожидается объект manifest.json")
        pages = [name for name in files if name.lower().endswith((".html", ".htm"))]
        declared=manifest.get("pages")
        if isinstance(declared,list):
            if any(not isinstance(page,dict) or not page.get("file") for page in declared):
                raise ValueError("Для каждой страницы в manifest.json нужен file")
            names = [safe_name(page["file"]) for page in declared]
            if len(names) != len(set(names)):
                raise ValueError("Повтор имени страницы в manifest.json; используйте problems внутри записи страницы.")
            manifest = {**manifest, "pages": dict(zip(names, declared))}
            pages=list(manifest["pages"])
            if any(n not in files or not n.lower().endswith((".html",".htm")) for n in pages):
                raise ValueError("Проверьте имена страниц в manifest.json")
        if not pages or len(pages)>100:
            raise ValueError("Ожидаются 1–100 сохранённых страниц HTML")
        mapping = manifest.get("images") or {}
        if not isinstance(mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in mapping.items()):
            raise ValueError("manifest.json: images должен связывать исходную ссылку с файлом в ZIP.")
        converted = {}

        def store_image(raw, suffix, label):
            dest = "images/" + hashlib.sha256(raw).hexdigest() + suffix
            if dest not in images:
                try:
                    png = prepare_svg(raw, use_cache=False)[0] if suffix == ".svg" else raster_png(raw)
                except RenderError as exc:
                    raise ValueError(f"{label}: {exc}") from None
                images[dest] = raw
                previews[dest] = "data:image/png;base64," + base64.b64encode(png).decode()
            return dest

        def section(node, page_name, *, preview_budget=True):
            nonlocal budget
            if node is None:
                return "", "", [], [], ""
            body = BeautifulSoup(node.decode_contents(), "html.parser")
            def tex_text(tex, display=False):
                tex=str(tex).strip()
                if not tex or len(tex)>4000:
                    raise ValueError(f"{page_name}: пустая или слишком длинная исходная формула TeX.")
                return (r"\[" + tex + r"\]") if display else (r"\(" + tex + r"\)")

            # These script nodes contain inert TeX, not JavaScript. Retain the source
            # as plain text and remove the element before any HTML is delivered.
            for script in list(body.find_all("script")):
                script_type=str(script.get("type") or "").strip().lower()
                if re.fullmatch(r"math/tex(?:\s*;\s*mode\s*=\s*display)?",script_type):
                    script.replace_with(tex_text(script.string or "", "display" in script_type))

            for child in list(body.select("script, style, form, iframe, object, noscript, button, .solution_link")):
                # The SVG validator handles styles inside SVG, independently of HTML.
                if child.name is not None and not (child.name == "style" and child.find_parent("svg")):
                    child.decompose()
            # Keep each inline SVG in document order, but publish it only as an image.
            for index, svg in enumerate(body.find_all("svg"), 1):
                if svg.find_parent("svg"):
                    continue
                for element in [svg, *svg.find_all(True)]:
                    element.name = SVG_NAMES.get(element.name,element.name)
                    element.attrs = {SVG_ATTRIBUTES.get(k,k):v for k,v in element.attrs.items()}
                svg.attrs.setdefault("xmlns", "http://www.w3.org/2000/svg")
                if any("xlink:" in str(x) for x in svg.find_all(["use"])):
                    svg.attrs.setdefault("xmlns:xlink", "http://www.w3.org/1999/xlink")
                asset = store_image(svg.decode(formatter="minimal").encode(), ".svg", f"{page_name}, встроенный SVG {index}")
                img = body.new_tag("img")
                img["data-inline"] = asset
                title = svg.find("title")
                img["alt"] = svg.get("aria-label") or compact_text(title) or "Рисунок"
                svg.replace_with(img)
            # Retain saved TeX, including renderers that use a hidden annotation.
            math_nodes = body.select(".katex-display, .katex, math, [data-tex]")
            math_ids = {id(node) for node in math_nodes}
            for node in math_nodes:
                if any(id(parent) in math_ids for parent in node.parents):
                    continue
                annotation = node.find("annotation", attrs={"encoding":"application/x-tex"})
                tex = node.get("data-tex") or compact_text(annotation)
                display = "katex-display" in (node.get("class") or []) or node.get("display")=="block"
                if tex:
                    node.replace_with(tex_text(tex,display))
                elif not node.find("img"):
                    # Never silently degrade structured MathML fractions or powers to concatenated text.
                    raise ValueError(f"{page_name}: для формулы MathML нужны исходный TeX или изображение.")
            refs, paths, renderings = [], [], {}
            for img in body.find_all("img"):
                if len(refs)>=60:
                    raise ValueError(f"{page_name}: больше 60 изображений в разделе")
                inline = img.get("data-inline")
                if inline and inline in images:
                    dest = inline
                else:
                    source = img.get("src") or img.get("data-src") or ""
                    parsed = urlsplit(source)
                    path = unquote(parsed.path)
                    if source in mapping:
                        local = safe_name(mapping[source])
                    elif not parsed.scheme and not parsed.netloc and path and not path.startswith("/") and "\\" not in path:
                        local = safe_name(posixpath.normpath(posixpath.join(posixpath.dirname(page_name), path)))
                    else:
                        raise ValueError(f"{page_name}: нужна локальная копия изображения {source[:110]} (можно сопоставить через manifest.json).")
                    if local not in files:
                        raise ValueError(f"{page_name}: не найдено изображение {local}")
                    suffix = PurePosixPath(local).suffix.lower()
                    if suffix not in EXTENSIONS or files[local].file_size > MAX_BYTES:
                        raise ValueError(f"{local}: неизвестный формат или файл больше 8 МБ")
                    if local not in converted:
                        converted[local] = store_image(z.read(files[local]), suffix, local)
                    dest = converted[local]
                ref = f"img-{len(refs)+1}"
                refs.append(ref)
                paths.append(dest)
                renderings[ref] = previews[dest]
                if preview_budget:budget += len(renderings[ref])
                if budget > 36_000_000:
                    raise ValueError("Слишком большой предпросмотр. Разделите архив на части.")
                img.attrs = {"src":ref, "alt":str(img.get("alt", "Рисунок"))[:400]}
            clean = bleach.clean(str(body), tags=TAGS, attributes=LABELS, strip=True)
            preview = BeautifulSoup(clean,"html.parser")
            for img in preview.find_all("img"):
                img["src"] = renderings[img["src"]]
            for img in body.find_all("img"):
                img.replace_with(img["alt"] or "[Рисунок]")
            return clean, compact_text(body), refs, paths, str(preview)

        for page_index,page_name in enumerate(pages):
            emit("scanning",page_index,len(pages))
            if files[page_name].file_size > 5_000_000:
                raise ValueError(f"{page_name}: страница больше 5 МБ")
            data = z.read(files[page_name])
            try:
                page_text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                page_text = data.decode("cp1251")
            page = BeautifulSoup(page_text, "html.parser")
            # Chromium saves the original URL in an inert leading comment. Use it for
            # resolving source metadata only; this parser never follows network links.
            saved_from = re.search(r"<!--\s*saved from url=\(\d+\)(https://[^\s]+)\s*-->", page_text[:6000], re.I)
            base_hint = (saved_from and saved_from[1]) or source_hint.strip()
            roots = page.select("[data-oge-problem], .prob_maindiv")
            root_ids = {id(root) for root in roots}
            roots = [root for root in roots if not any(id(parent) in root_ids for parent in root.parents)]
            if not roots and page.select_one(CONDITION):
                roots = [page.body or page]
            defaults = manifest.get("pages",manifest).get(page_name,{})
            if not roots:
                raise ValueError(f"{page_name}: не найдено условие. Нужна сохранённая страница задания.")
            for i, root in enumerate(roots):
                details = defaults.get("problems") if isinstance(defaults, dict) else defaults
                info = defaults if details is None else details[i] if isinstance(details,list) and i<len(details) else None
                if isinstance(defaults, dict) and isinstance(info, dict):
                    info = {**defaults, **info}
                if not isinstance(info,dict):
                    raise ValueError(f"{page_name}: проверьте описание заданий в manifest.json")
                row = metadata(root,page,info,base_hint,allow_page_fallback=len(roots)==len(pages)==1)
                for meta_key in ("zone","zones","source_code","source_id","source_provenance","answer_only",
                                 "common_condition_verified","common_condition_digest","max_points"):
                    if meta_key in info:row[meta_key]=info[meta_key]
                if root.get("data-oge-zone") and "zone" not in row:
                    row["zone"]=root["data-oge-zone"]
                if root.get("data-oge-source-code") and "source_code" not in row:
                    row["source_code"]=root["data-oge-source-code"]
                if number is not None and (row["number"] > 5 if number <= 5 else row["number"] != number):
                    continue
                qid = row["qid"]
                unit = ("block", row["block_id"]) if row["number"] <= 5 else ("task",qid)
                if limit is not None and len(chosen_units)>=limit and unit not in chosen_units:
                    continue
                chosen_units.add(unit)
                if len(tasks) >= 100:
                    raise ValueError("За раз можно обработать до 100 заданий")
                if any(t["qid"]==qid for t in tasks):
                    raise ValueError(f"Повтор ID {qid}")
                condition = root.select_one(CONDITION)
                solution = root.select_one(SOLUTION)
                answer_node = root.select_one(ANSWER)
                if not condition:
                    raise ValueError(f"{qid}: нет условия")
                value = (answer_node or {}).get("data-oge-answer") or compact_text(answer_node) or info.get("answer","")
                row["answer"] = re.sub(r"^Ответ\s*:?\s*", "", str(value).strip(), flags=re.I).rstrip(".")
                if not row["answer"] and solution:
                    match = re.search(r"(?:^|\s)Ответ\s*:\s*([+\-−\d.,;|/ ]+?)\.?\s*$",compact_text(solution),re.I)
                    if match:
                        row["answer"] = match[1].strip()
                if solution and condition in solution.parents:
                    solution.extract()
                if answer_node and condition in answer_node.parents:
                    answer_node.extract()
                shared_selector = info.get("shared_selector")
                if shared_selector is not None:
                    if not isinstance(shared_selector, str) or not re.fullmatch(r"#[a-zA-Z0-9_-]{1,80}", shared_selector):
                        raise ValueError(f"{qid}: shared_selector должен указывать на ID общего условия.")
                    shared = page.select_one(shared_selector)
                    if shared is None:
                        raise ValueError(f"{qid}: не найдено общее условие {shared_selector}")
                else:
                    block_parent = root.find_parent(attrs={"data-block-id":True})
                    shared = (block_parent or root).select_one(SHARED) if row["block_id"] else None
                options = info.get("options")
                nodes=list(root.select(OPTIONS))
                if options is None:
                    options = [compact_text(o) for o in nodes]
                # Preserve a wholly in-condition list in its original position.
                # A manifest can supply option values for choices rendered only as drawings.
                embedded = bool(nodes and isinstance(options,list) and len(nodes)==len(options) and
                    all(o.parent is nodes[0].parent and condition in o.parents for o in nodes) and
                    nodes[0].parent.name in {"ol","ul"} and
                    list(nodes[0].parent.find_all("li",recursive=False))==nodes)
                if embedded:
                    nodes[0].parent["class"]="oge-answer-options"
                if not isinstance(options,list) or len(options)>30 or any(not isinstance(o,str) or not o.strip() for o in options):
                    raise ValueError(f"{qid}: options должен содержать не более 30 непустых вариантов ответа.")
                row["options"] = [{"text":o.strip()[:750]} for o in options]
                # Clone markup instead of moving a shared element needed by the other four cards.
                if shared and shared!=condition and condition not in shared.parents:
                    if row["number"]<=5:
                        sha_markup,sha_text,_,sha_assets,_=section(shared,page_name,preview_budget=False)
                        if not (sha_text or sha_assets):
                            raise ValueError(f"{qid}: найдено пустое общее условие")
                        calculated=hashlib.sha256(json.dumps([sha_markup,sha_assets],ensure_ascii=False).encode()).hexdigest()
                        given=row.get("common_condition_digest")
                        if given and given!=calculated:
                            raise ValueError(f"{qid}: отпечаток не совпадает с общим условием HTML")
                        row.update(common_condition_verified=True,common_condition_digest=calculated)
                if shared and shared!=condition and shared not in condition.parents and condition not in shared.parents:
                    combined = BeautifulSoup("<div></div>","html.parser").div
                    shared_inner = BeautifulSoup("<div><strong>Общее условие</strong>" + shared.decode_contents() + "</div>", "html.parser")
                    question_inner = BeautifulSoup("<div>" + condition.decode_contents() + "</div>", "html.parser")
                    combined.append(shared_inner.div)
                    combined.append(question_inner.div)
                    condition = combined
                row["html"],row["text"],row["image_refs"],row["local_images"],cond_html = section(condition,page_name)
                row["solution_html"],row["explanation"],row["solution_image_refs"],row["solution_local_images"],sol_html = section(solution,page_name)
                if not row["text"] or (row["number"]<=19 and not row["answer"]):
                    raise ValueError(f"{qid}: не хватает условия или проверенного ответа")
                try:meta=bank_catalog.import_metadata(row,row["number"],qid)
                except ValueError as exc:raise ValueError(f"{qid}: {exc}") from None
                if not meta["answer_only"] and not row["explanation"] and not row["solution_html"]:
                    raise ValueError(f"{qid}: не хватает решения или критериев")
                row.update(meta)
                if row["number"]<=5 and not row["block_id"]:
                    raise ValueError(f"{qid}: заданиям №1–5 нужен общий block_id")
                tasks.append(row)
                cards.append({k:row[k] for k in ("qid","number","url","answer","block_id","options")} |
                            meta | {"preview_html":cond_html, "solution_preview_html":sol_html,"preview_solution":sol_html})
        emit("scanning",len(pages),len(pages))
    tasks = select_tasks(tasks, number, limit)
    emit("packaging",0,None)
    by_id = {c["qid"]:c for c in cards}
    cards = [by_id[t["qid"]] for t in tasks]
    referenced = {p for task in tasks for key in ("local_images","solution_local_images") for p in task[key]}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as dest:
        dest.writestr("tasks.jsonl", "\n".join(json.dumps(t, ensure_ascii=False) for t in tasks)+"\n")
        for path in sorted(referenced):
            dest.writestr(path,images[path])
    if out.tell()>30_000_000:
        raise ValueError("Импортируемый ZIP больше 30 МБ. Разделите материалы.")
    return {"tasks":cards,"bundle":base64.b64encode(out.getvalue()).decode(),
            "missing_url":any(not row["url"] for row in tasks),"summary":make_summary(tasks, number, limit)}


def parse_saved_zip(blob):
    """Preserve the р.zip parser entry point for callers passing compressed bytes."""
    return parse_bundle(io.BytesIO(blob))
