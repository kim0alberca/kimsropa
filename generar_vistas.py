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
