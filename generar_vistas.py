#!/usr/bin/env python3
"""KIM'S ROPA: generate static social preview documents from PUBLIC catalog only.
Usage: python generar_vistas.py --site _site [--csv sample.csv] [--no-download]
--no-download is for offline tests only; it does not publish manifest entries with remote photos.
"""
import argparse
import csv
import hashlib
import html
import io
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from PIL import Image, ImageOps

BASE = "https://kim0alberca.github.io/kimsropa/"
CATALOG_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vRJ4V7z9AOOD8KRGuq0mknmuq96D_oDmGpO1ZtS5qscd6moZKQQbasjpVSJ3EElnKU1bzdDmWGobOlx/pub?output=csv"
AUD = ["HOMBRE", "MUJER", "NIÑO", "NIÑA"]
SIZES = ["XS", "S", "M", "L", "XL", "XXL", "2", "4", "6", "8", "10", "12", "14", "16"]
MAX_IMAGE = 10 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 36_000_000

def ascii_text(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not "\u0300" <= c <= "\u036f")

def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", ascii_text(s).lower()).strip("-")

def cuts(s):
    s = ascii_text(s).upper().strip()
    if s in {"TODOS","TODAS","AMBOS","AMBAS","ADULTO E INFANTIL"}:
        return AUD[:]
    out = set()
    for t in re.split(r"[,;|/+\s]+", s):
        if t in {"HOMBRE","HOMBRES"}: out.add("HOMBRE")
        if t in {"MUJER","MUJERES"}: out.add("MUJER")
        if t in {"NINO","NINOS"}: out.add("NIÑO")
        if t in {"NINA","NINAS"}: out.add("NIÑA")
        if t in {"ADULTO","ADULTOS","UNISEX"}: out.update(AUD[:2])
        if t in {"INFANTIL","INFANTILES"}: out.update(AUD[2:])
    return [a for a in AUD if a in out]

def number(s):
    try:
        v=float(s.replace(",","."))
        return v if 0 < v < 10**7 else 0
    except ValueError:
        return 0

def allowed_image(url):
    p=urlparse(url)
    host=(p.hostname or "").lower()
    return p.scheme=="https" and (host=="drive.google.com" or host=="drive.usercontent.google.com" or host.endswith(".googleusercontent.com")) and not p.username and not p.password and p.port in (None,443)

def image_url(raw):
    raw=raw.strip()
    try:
        if not allowed_image(raw): return None
    except ValueError:
        return None
    if urlparse(raw).hostname=="drive.google.com":
        m=re.search(r"/d/([A-Za-z0-9_-]+)(?:/|$|\?)|[?&]id=([A-Za-z0-9_-]+)(?:&|$)",raw)
        if not m: return None
        return "https://lh3.googleusercontent.com/d/"+(m.group(1) or m.group(2))+"=w1000"
    return raw

def parse_catalog(content):
    rows=list(csv.reader(io.StringIO(content.lstrip("\ufeff")),strict=True))
    if not rows or len(rows[0])<20:
        raise ValueError("Descarga inválida: se esperaba Hoja 1 pública con 20 columnas.")
    products=[]
    for values in rows[1:]:
        if len(values)<20: continue
        c=[v.strip() for v in values]
        if not c[0] or c[19].upper()!="ACTIVO":continue
        category=(c[2] or "VARIOS").upper()
        sizes={t:number(c[i+3 if i<6 else i+5]) for i,t in enumerate(SIZES)}
        if category!="SCRUNCHIES" and not any(sizes[t]>0 for a in cuts(c[10]) for t in (SIZES[6:] if a in AUD[2:] else SIZES[:6])):
            continue
        variants={}
        for part in c[9].split(","):
            part=part.strip()
            if not part: continue
            if re.match(r"^https?://",part,re.I):
                if category=="SCRUNCHIES": continue
                label,raw="ÚNICO",part
            elif ":" in part:
                label,raw=part.split(":",1)
                label=label.strip().upper()
            else: continue
            if not label or label in {"HTTP","HTTPS"}:continue
            cs=slug(label)
            url=image_url(raw)
            if cs and url and cs not in variants:
                variants[cs]=(label,url)
        key=slug(category)+"--"+slug(c[0])
        if not slug(c[0]) or not slug(category) or not variants: continue
        products.append({"key":key,"name":c[0],"category":category,"description":c[1],"variants":variants})
    keys=Counter(p["key"] for p in products)
    duplicate=[k for k,n in keys.items() if n>1]
    if duplicate: print(f"AVISO: {len(duplicate)} claves duplicadas; no se generarán enlaces ambiguos.")
    products=[p for p in products if keys[p["key"]]==1]
    if not products:raise ValueError("El catálogo no tiene productos activos con imágenes compatibles. Se cancela la publicación.")
    return products

def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]

def read_public(url, max_bytes, image=False):
    req=Request(url,headers={"User-Agent":"KIMSROPA-Static-Preview/1.0","Accept":"image/*" if image else "text/csv,*/*;q=0.5"})
    with urlopen(req,timeout=20) as response:
        if image and not allowed_image(response.geturl()):raise ValueError("Redirección fuera de Google.")
        data=response.read(max_bytes+1)
        if len(data)>max_bytes:raise ValueError("Archivo excede el límite.")
        return data

def normalized_photo(raw, target):
    # Preserve the real print and colour; no crop or generated artwork.
    with Image.open(io.BytesIO(raw)) as src:
        im=ImageOps.exif_transpose(src).convert("RGBA")
        im.thumbnail((800,800),Image.Resampling.LANCZOS)
        bg=Image.new("RGB",(800,800),"#e6e6e6")
        bg.paste(im,((800-im.width)//2,(800-im.height)//2),im)
        bg.save(target,"JPEG",quality=88,optimize=True)

def photo_task(task):
    photo,folder=task
    target=folder/(sha(photo)+".jpg")
    for attempt in range(2):
        try:
            normalized_photo(read_public(photo,MAX_IMAGE,image=True),target)
            return photo,target.name
        except Exception:
            if target.exists():target.unlink()
            if attempt==0:time.sleep(1.5)
    return photo,None

def set_meta(source,kind,key,value):
    pattern=rf'(<meta\s+{kind}="{re.escape(key)}"\s+content=")[^"]*(")'
    source,n=re.subn(pattern,lambda m:m.group(1)+html.escape(value,quote=True)+m.group(2),source,count=1)
    if n!=1:raise ValueError("Metadato no encontrado: "+key)
    return source

def preview_html(index,p,color,label,photo,filename,local):
    public_url=BASE+filename
    title=f'{p["name"]}'+(f" · {label.title()}" if label not in ("","ÚNICO") else "")+" | KIM’S ROPA"
    desc=f'{p["category"].title()} · '+(p["description"]+" · " if p["description"] else "")+"Elige talla y color en KIM’S ROPA."
    out=re.sub(r"<title>.*?</title>",lambda _: "<title>"+html.escape(title)+"</title>",index,count=1,flags=re.S)
    for kind,key,val in [
        ("property","og:url",public_url),("property","og:title",title),("property","og:description",desc),
        ("property","og:image",photo),("name","description",desc),("name","twitter:title",title),
        ("name","twitter:description",desc),("name","twitter:image",photo),
        ("name","twitter:card","summary_large_image"),("name","robots","noindex, follow")]:
        out=set_meta(out,kind,key,val)
    out,n=re.subn(r'(<link rel="canonical" href=")[^"]*(">)',lambda m:m.group(1)+public_url+m.group(2),out,count=1)
    if n!=1:raise ValueError("Canonical no encontrada")
    # Single page uses the complete current storefront; inject only a safe ASCII key and color.
    # No HTTP/meta redirect, so the crawler receives static per-product metadata.
    # Before normal app JS, the browser receives the original deep-link state.
    key_json=json.dumps(p["key"],ensure_ascii=True)
    color_json=json.dumps(color,ensure_ascii=True)
    bootstrap=f'''<script id="kims-view-bootstrap">
(function(){{
  var u=new URL({json.dumps(BASE)}),q=new URLSearchParams(location.search);
  u.searchParams.set("producto",{key_json});
  if({color_json})u.searchParams.set("color",{color_json});
  for(var field of ["publico","corte","talla","pack"]){{var value=q.get(field);if(value&&value.length<=30)u.searchParams.set(field,value);}}
  history.replaceState(null,"",u.href);
}})();
</script>'''
    extra=f'<meta property="og:image:alt" content="{html.escape(p["name"],quote=True)}">'
    if local:
        extra+='\n<meta property="og:image:type" content="image/jpeg">\n<meta property="og:image:width" content="800">\n<meta property="og:image:height" content="800">'
    # Insert bootstrap after initial UTF-8 declaration and before app executes. Flat route retains all relative assets.
    out=out.replace('<meta charset="UTF-8">','<meta charset="UTF-8">\n'+bootstrap+'\n'+extra,1)
    return out

def build(site,content,no_download=False):
    site=Path(site)
    index=(site/"index.html").read_text(encoding="utf-8")
    if "kimsPreviewShareURL" not in index:raise ValueError("Falta instalar la nueva versión de index.html.")
    products=parse_catalog(content)
    folder=site/"vistas-img"
    if folder.exists() or (site/"kims-vistas.json").exists() or any(site.glob("v-*.html")):
        raise ValueError("Ya existen archivos v-*.html, vistas-img o kims-vistas.json en el origen; no se sobrescribirá contenido.")
    folder.mkdir()
    urls=sorted({url for p in products for _,url in p["variants"].values()})
    downloaded={}
    if not no_download:
        with ThreadPoolExecutor(max_workers=4) as executor:
            downloaded=dict(executor.map(photo_task,[(u,folder) for u in urls]))
    manifest={}
    routes=set()
    count=0
    local_count=0
    for p in products:
        variants=p["variants"]
        color,label,url=next((c,l,u) for c,(l,u) in variants.items())
        entries=[("",label,url)]+[(c,l,u) for c,(l,u) in variants.items()]
        record={"default":None,"colors":{}}
        for c,l,u in entries:
            name="v-"+sha(p["key"]+"\0"+c)+".html"
            if name in routes:raise ValueError("Colisión de rutas.")
            routes.add(name)
            local=downloaded.get(u)
            photo=BASE+"vistas-img/"+local if local else u
            (site/name).write_text(preview_html(index,p,c,l,photo,name,bool(local)),encoding="utf-8")
            count+=1
            if local:
                local_count+=1
                if c:record["colors"][c]=name
                else:record["default"]=name
        if record["default"] or record["colors"]:manifest[p["key"]]=record
    (site/"kims-vistas.json").write_text(json.dumps({"version":1,"products":manifest},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    total_downloads=sum(bool(v) for v in downloaded.values())
    print(f"Productos compatibles: {len(products)} | Vistas HTML: {count} | Fotos alojadas: {total_downloads}/{len(urls)} | Vistas activas para compartir: {local_count}")
    if not no_download and not local_count:
        raise ValueError("No se pudo descargar ninguna foto pública. Se cancela el despliegue; no se modifica el sitio publicado.")
    return {"products":len(products),"pages":count,"photos":total_downloads,"active":local_count}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--site",required=True)
    ap.add_argument("--csv",help="Archivo de pruebas; en producción usa únicamente el CSV público.")
    ap.add_argument("--no-download",action="store_true",help="Solo validación sin red.")
    args=ap.parse_args()
    content=Path(args.csv).read_text(encoding="utf-8-sig") if args.csv else read_public(CATALOG_URL,12*1024*1024).decode("utf-8-sig")
    result=build(args.site,content,args.no_download)
    import os
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f:
            f.write("## KIM’S ROPA – vistas de WhatsApp\n\n")
            for k,v in result.items():f.write(f"- {k}: {v}\n")
            f.write("\nSolo se activan enlaces con fotos alojadas correctamente. Los demás conservan el enlace anterior.\n")
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("ERROR:",type(e).__name__,str(e),file=sys.stderr)
        sys.exit(1)
