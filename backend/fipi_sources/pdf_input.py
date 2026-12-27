"""Create reviewed JSONL ZIP from explicit PDF regions. No network access."""
import hashlib
from html import escape
import json
import re
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

def score_key(doc,spec):
    if not spec:return {}
    p=doc[spec["page"]-1]
    result={}
    for table in p.find_tables().tables:
        data=table.extract()
        if not data or data[0] != ["Номер задания","Правильный ответ"]:continue
        for row in data[1:]:
            if len(row)!=2 or not row[0] or not re.fullmatch(r"[1-9]|1[0-9]",row[0].strip()):continue
            n=int(row[0]); val=(row[1] or "").strip().replace("–","−")
            if n in result or not re.fullmatch(r"[−+]?\d+(?:[,.]\d+)?",val):
                raise ValueError(f"Некорректная строка официального ключа №{n}.")
            result[n]=val
    if set(result)!=set(range(1,20)):raise ValueError("Официальный ключ №1–19 неполный.")
    return result

SYMBOLS=str.maketrans({chr(0xF000+ord(k)):v for k,v in {
"£":"≤","³":"≥","-":"−","+":"+","=":"=","´":"×","×":"·","°":"°","¥":"∞","<":"<",">":">","(":"(",")":")","[":"[","]":"]"}.items()})

def make(args,official,position):
    try:import pymupdf as fitz
    except ImportError:raise ValueError("Для PDF нужен PyMuPDF.") from None
    data=json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    pdf=args.input.read_bytes()
    if data["pdf_sha256"]!=hashlib.sha256(pdf).hexdigest():
        raise ValueError("Хеш PDF отличается от проверенного манифеста.")
    url=official(data["source"])
    if not isinstance(data["tasks"],list) or not 1<=len(data["tasks"])<=100:
        raise ValueError("В манифесте нужно 1–100 задач.")
    shared=data.get("blocks",{})
    rows=[];images={}
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        keys=score_key(doc,data.get("answer_key"))
        def section(rects):
            if not isinstance(rects,list) or not 1<=len(rects)<=12:
                raise ValueError("Не обозначены страницы/области условия или решения.")
            texts=[];html=[];refs=[];paths=[]
            for spec in rects:
                i=int(spec["page"])-1
                if i<0 or i>=len(doc):raise ValueError("Номер страницы отсутствует в PDF.")
                page=doc[i]
                rect=fitz.Rect(spec["box"])
                if rect.is_empty or rect.is_infinite or rect.width>1200 or rect.height>1600 or not page.rect.contains(rect):
                    raise ValueError("Область за пределами страницы.")
                txt=page.get_textbox(rect * page.derotation_matrix).strip().translate(SYMBOLS)
                if not txt: txt="[Область PDF: см. изображение]"
                if spec.get("mode")=="text":
                    texts.append(txt)
                    html.append("".join("<p>"+escape(line)+"</p>" for line in txt.splitlines() if line.strip()))
                    continue
                img=page.get_pixmap(matrix=fitz.Matrix(1.7,1.7),clip=rect,alpha=False).tobytes("png")
                dest="images/"+hashlib.sha256(img).hexdigest()+".png"
                images[dest]=img
                name=f"img-{len(refs)+1}"
                refs.append(name);paths.append(dest);texts.append(txt)
                html.append(f'<p><img src="{name}" alt="{escape(txt,quote=True)}"></p>')
            return "\n".join(texts),"".join(html),refs,paths
        for item in data["tasks"]:
            n=position(item["number"])
            if n is None:raise ValueError("Нужна подтверждённая позиция №1–25.")
            block=item.get("block_id")
            intro=shared.get(block,[]) if n<=5 else []
            if n<=5 and not intro:raise ValueError("У №1–5 нужна отдельно размеченная общая часть.")
            text,html,refs,paths=section(intro+item["condition"])
            sol,sol_html,sol_refs,sol_paths=section(item["solution"]) if item.get("solution") else ("","",[],[])
            answer=keys.get(n,item.get("answer"))
            if n<=19 and not answer:raise ValueError(f"Нет официального ключа №{n}.")
            if n>=20 and not sol:raise ValueError(f"Нет официального решения/критериев №{n}.")
            base=official(item.get("url") or url).split("#",1)[0]
            source=base+"#page="+str(item["condition"][0]["page"])+"&position="+str(n)
            rows.append(dict(qid=item["qid"],number=n,url=source,text=text,html=html,answer=answer,explanation=sol,solution_html=sol_html,image_refs=refs,local_images=paths,
                              solution_image_refs=sol_refs,solution_local_images=sol_paths,block_id=block, common_condition_verified=bool(intro),
                              common_condition_digest=hashlib.sha256(json.dumps({"pdf_sha256":data["pdf_sha256"],"regions":intro},sort_keys=True,separators=(",",":")).encode()).hexdigest() if intro else None,
                              zone=item.get("zone"),zones=item.get("zones", [item["zone"]] if item.get("zone") else []),
                              source_id=item["qid"], source_category=item.get("source_category",""),
                              answer_only=n<=19 and not sol,
                              max_points=1 if n<=19 else 2,
                              source_provenance={"document":data.get("document","ОГЭ 2027, математика, официальная демоверсия"),
                              "year":data.get("year",2027),"sha256":data["pdf_sha256"],"classification":"reviewed_local_catalog",
                              "condition_pages":sorted({x["page"] for x in intro+item["condition"]}),
                              "solution_pages":sorted({x["page"] for x in item.get("solution",[])}),
                              "answer_key_page":item.get("answer_key_page", data.get("answer_key",{}).get("page")) if n<=19 else None}))
    return rows,images
