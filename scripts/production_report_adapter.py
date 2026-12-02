"""Offline full-document adapter. No model downloads or persistent report cache."""
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def isolated_reader():
    from app import config
    previous_dir=config.UPLOAD_DIR
    names=("MEDTWIN_SCISPACY","MEDTWIN_CLINICAL_NLP","MEDTWIN_RADGRAPH")
    previous={name:os.environ.get(name) for name in names}
    with TemporaryDirectory(prefix="medtwin-document-evaluation-") as work:
        try:
            config.UPLOAD_DIR=Path(work)
            for name in names: os.environ[name]="off"
            yield
        finally:
            config.UPLOAD_DIR=previous_dir
            for name,value in previous.items():
                if value is None: os.environ.pop(name,None)
                else: os.environ[name]=value


def embedded_box(pdf_page, span, width, height):
    """Only a unique exact source quote gets a box. Ambiguous text stays unlocalized."""
    if not span or pdf_page.get_rotation()!=0: return None
    text=pdf_page.get_textpage()
    search=text.search(span,match_case=True)
    try:
        occurrence=search.get_next()
        if occurrence is None or search.get_next() is not None: return None
        start,count=occurrence
        if count>4096: return None
        boxes=[text.get_charbox(i) for i in range(start,start+count)]
        boxes=[b for b in boxes if b[0]<b[2] and b[1]<b[3]]
        if not boxes: return None
        w,h=pdf_page.get_size()
        return [max(0,min(b[0] for b in boxes)/w*width),max(0,(h-max(b[3] for b in boxes))/h*height),
                min(width,max(b[2] for b in boxes)/w*width),min(height,(h-min(b[1] for b in boxes))/h*height)]
    finally:
        search.close(); text.close()


def predict_full_report(path, source_sha256, pages):
    """pages maps page numbers to independently verified raster dimensions."""
    from app.services import derived_text,nlp_processor
    import pypdfium2
    with isolated_reader():
        result=nlp_processor.analyze_clinical_report(Path(path),source_sha256)
        text,starts,metadata=derived_text.prepared(Path(path),source_sha256)
        pdf=pypdfium2.PdfDocument(path)
        predictions={}
        try:
            for number,dimensions in pages.items():
                width,height=dimensions; meta=metadata[number-1]
                start=starts[number-1]; end=starts[number] if number<len(starts) else len(text)
                fields=[dict(r) for r in result["measurements"] if (r.get("source_page") or 1)==number]
                entities=[dict(r) for r in result["statements"] if (r.get("source_page") or 1)==number]
                pdf_page=pdf[number-1]
                try:
                    for row in fields+entities:
                        if meta.get("method")=="EMBEDDED_TEXT":
                            row["source_bbox"]=embedded_box(pdf_page,row.get("source_span"),width,height)
                        elif row.get("source_bbox") and not meta.get("rotation_degrees"):
                            x0,y0,x1,y1=row["source_bbox"]
                            sx=width/(meta.get("image_width") or width); sy=height/(meta.get("image_height") or height)
                            row["source_bbox"]=[x0*sx,y0*sy,x1*sx,y1*sy]
                        else:
                            # Line boxes localize rule entities without re-running entity extraction.
                            a=(row.get("source_span_start") or 0)-start; b=(row.get("source_span_end") or 0)-start
                            lines=[l for l in meta.get("lines",[]) if a<l["text_end"] and b>l["text_start"] and l.get("bbox_xyxy")]
                            boxes=[l["bbox_xyxy"] for l in lines]
                            if boxes and not meta.get("rotation_degrees"):
                                sx=width/(meta.get("image_width") or width); sy=height/(meta.get("image_height") or height)
                                row["source_bbox"]=[min(b[0] for b in boxes)*sx,min(b[1] for b in boxes)*sy,max(b[2] for b in boxes)*sx,max(b[3] for b in boxes)*sy]
                            else: row["source_bbox"]=None
                    for row in fields: row["collection_date"]=row.get("documented_date")
                    predictions[number]={"text":text[start:end].strip(),"fields":fields,"entities":entities,
                        "engine":meta.get("engine") or meta.get("method"),"rotation_degrees":meta.get("rotation_degrees",0),
                        "production_entrypoint":"analyze_clinical_report","unlocalized_fields":sum(not r.get("source_bbox") for r in fields)}
                finally: pdf_page.close()
        finally: pdf.close()
    return predictions
