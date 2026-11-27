import argparse
import json
import re
import ssl
from pathlib import Path
from urllib.request import Request, urlopen

BASE = "https://salud.padrelascasas.cl"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DSM-PLC/1.0"}
IMG_DIR = Path("static/img")


def fetch(url: str, timeout: int = 15) -> bytes:
    req = Request(url, headers=HEADERS)
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        ctx = ssl._create_unverified_context()
        with urlopen(req, timeout=timeout, context=ctx) as r:
            return r.read()


def buscar_logo() -> str:
    # 1. Intentar desde /wp-json/ (site_logo o site_icon_url)
    try:
        info = json.loads(fetch(f"{BASE}/wp-json/").decode("utf-8", errors="ignore"))
        logo_id = info.get("site_logo")
        if logo_id:
            media = json.loads(fetch(f"{BASE}/wp-json/wp/v2/media/{logo_id}").decode("utf-8", errors="ignore"))
            if media.get("source_url"):
                return media["source_url"]
        if info.get("site_icon_url"):
            return info["site_icon_url"]
    except Exception:
        pass

    # 2. Respaldo: leer HTML de la portada buscando custom-logo
    try:
        html = fetch(f"{BASE}/").decode("utf-8", errors="ignore")
        for pat in (
            r'<img[^>]+class="[^"]*custom-logo[^"]*"[^>]+src="([^"]+)"',
            r'<img[^>]+src="([^"]+)"[^>]+class="[^"]*custom-logo[^"]*"',
            r'<link[^>]+rel="icon"[^>]+href="([^"]+)"',
        ):
            m = re.search(pat, html, re.IGNORECASE)
            if m:
                return m.group(1)
    except Exception:
        pass
    return ""


def listar_candidatas_portada(logo_url: str) -> list[dict]:
    candidatas = []
    vistas = set()

    # 1. Buscar fotos en la pagina de CESFAM Padre Las Casas y portada
    for ruta in ("/establecimientos/cesfam-padre-las-casas/", "/establecimientos/", "/"):
        try:
            html = fetch(f"{BASE}{ruta}").decode("utf-8", errors="ignore")
            for url in re.findall(r'https://salud\.padrelascasas\.cl/wp-content/uploads/[^\s"\'<>]+\.(?:jpg|jpeg|png|webp)', html, re.IGNORECASE):
                limpia = re.sub(r'-\d+x\d+(?=\.[a-z]+$)', '', url, flags=re.IGNORECASE)
                if limpia != logo_url and limpia not in vistas and "logo" not in limpia.lower():
                    vistas.add(limpia)
                    candidatas.append({"titulo": f"Detectada en {ruta}", "url": limpia, "w": 1200, "h": 800, "prio": 1})
        except Exception:
            pass

    # 2. Listar biblioteca de medios de WordPress (fotos horizontales >= 700px)
    try:
        medios = json.loads(fetch(f"{BASE}/wp-json/wp/v2/media?per_page=30&media_type=image").decode("utf-8", errors="ignore"))
        for m in medios:
            src = m.get("source_url", "")
            det = m.get("media_details") or {}
            w, h = int(det.get("width") or 0), int(det.get("height") or 0)
            titulo = (m.get("title") or {}).get("rendered", "Sin titulo")
            if not src or src == logo_url or src in vistas:
                continue
            if w >= 700 and w >= h and "logo" not in src.lower():
                vistas.add(src)
                prio = 0 if any(k in (titulo + src).lower() for k in ("cesfam", "sar", "salud", "fachada", "banner", "padre")) else 2
                candidatas.append({"titulo": titulo, "url": src, "w": w, "h": h, "prio": prio})
    except Exception as exc:
        print(f"Aviso al consultar biblioteca WP: {exc}")

    candidatas.sort(key=lambda x: (x["prio"], -x["w"]))
    return candidatas[:12]


def main():
    parser = argparse.ArgumentParser(description="Descarga logo y foto de portada reales desde salud.padrelascasas.cl")
    parser.add_argument("--foto", type=int, default=1, help="Numero de foto de portada a elegir (default: 1)")
    args = parser.parse_args()

    IMG_DIR.mkdir(parents=True, exist_ok=True)

    # Descargar logo oficial
    logo_url = buscar_logo()
    if logo_url:
        try:
            data = fetch(logo_url)
            (IMG_DIR / "logo-dsm.png").write_bytes(data)
            print(f"[OK] Logo oficial guardado en static/img/logo-dsm.png\n     Origen: {logo_url}")
        except Exception as exc:
            print(f"[ERROR] No se pudo descargar el logo ({logo_url}): {exc}")
    else:
        print("[AVISO] No se encontro logo automatico en la portada de salud.padrelascasas.cl.")

    # Listar y descargar foto de portada
    fotos = listar_candidatas_portada(logo_url)
    if not fotos:
        print("[AVISO] No se encontraron fotos horizontales en salud.padrelascasas.cl.")
        return

    print("\nFotos reales encontradas en salud.padrelascasas.cl:")
    for i, f in enumerate(fotos, start=1):
        print(f"  [{i}] ({f['w']}x{f['h']}) {f['titulo'][:55]} -> {f['url']}")

    idx = max(1, min(args.foto, len(fotos))) - 1
    elegida = fotos[idx]
    try:
        data_hero = fetch(elegida["url"])
        (IMG_DIR / "hero-dsm.jpg").write_bytes(data_hero)
        print(f"\n[OK] Portada #{idx + 1} guardada en static/img/hero-dsm.jpg")
        print("     Si prefieres otra foto de la lista, ejecuta: python scripts\\descargar_media_dsm.py --foto N")
    except Exception as exc:
        print(f"[ERROR] No se pudo descargar la foto elegida: {exc}")


if __name__ == "__main__":
    main()