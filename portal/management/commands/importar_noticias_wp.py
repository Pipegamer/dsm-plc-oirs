import html
import json
import re
import ssl
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from cuentas.models import Usuario
from portal.models import AvisoSalud

WP_API_URL = "https://salud.padrelascasas.cl/wp-json/wp/v2/posts?_embed&per_page={limit}"
WP_RSS_URL = "https://salud.padrelascasas.cl/feed/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DSM-PLC-Portal/1.0"}


def _limpiar_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    txt = re.sub(r"(?i)</(p|div|li|h[1-6])>", "\n\n", raw_html)
    txt = re.sub(r"(?i)<br\s*/?>", "\n", txt)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html.unescape(txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def _clasificar_categoria(texto: str) -> str:
    t = texto.lower()
    if any(k in t for k in ("mapuche", "intercultural", "pespi", "lawen", "we tripantu", "invernadero", "comunidad indígena")):
        return "INTERCULTURALIDAD"
    if any(k in t for k in ("vacun", "campaña", "preventiv", "examen", "mamograf", "papanicolaou", "influenza")):
        return "CAMPANA"
    if any(k in t for k in ("concurso", "postulaci", "bases", "cargo", "llamado", "convocatoria")):
        return "CONCURSOS"
    if any(k in t for k in ("horario", "sar ", "urgencia", "turno", "feriado")):
        return "HORARIOS"
    return "COMUNIDAD"


def _fetch_bytes(url: str, timeout: int = 15) -> bytes:
    req = Request(url, headers=HEADERS)
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        ctx = ssl._create_unverified_context()
        with urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()


def _descargar_imagen(img_url: str, nombre_base: str) -> str:
    if not img_url:
        return ""
    try:
        parsed = urlparse(img_url)
        ext = Path(parsed.path).suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        data = _fetch_bytes(img_url, timeout=15)
        if len(data) < 500:
            return ""
        destino_dir = Path(settings.BASE_DIR) / "static" / "img" / "noticias"
        destino_dir.mkdir(parents=True, exist_ok=True)
        archivo = f"{nombre_base}{ext}"
        (destino_dir / archivo).write_bytes(data)
        return f"img/noticias/{archivo}"
    except Exception:
        return ""


class Command(BaseCommand):
    help = "Importa noticias reales (fecha, texto e imágenes locales) desde https://salud.padrelascasas.cl/"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=6, help="Cantidad de noticias a importar (default: 6)")

    def handle(self, *args, **options):
        limit = options["limit"]
        autor = Usuario.objects.filter(rol="COMUNICACIONES").first() or Usuario.objects.first()
        if not autor:
            self.stderr.write("Primero ejecuta 'python manage.py seed_dsm' para crear los usuarios base.")
            return

        importadas = []
        # Intento 1: API REST nativa de WordPress
        try:
            raw = _fetch_bytes(WP_API_URL.format(limit=limit))
            posts = json.loads(raw.decode("utf-8"))
            for post in posts:
                post_id = post.get("id")
                titulo = _limpiar_html(post.get("title", {}).get("rendered", ""))[:250]
                contenido = _limpiar_html(post.get("content", {}).get("rendered", ""))
                resumen_raw = _limpiar_html(post.get("excerpt", {}).get("rendered", ""))
                resumen = (resumen_raw or contenido).replace("\n", " ").strip()[:380]
                url_orig = post.get("link", "")

                # Fecha real de publicación
                fecha_str = post.get("date")
                try:
                    dt = datetime.fromisoformat(fecha_str)
                    if timezone.is_naive(dt):
                        dt = timezone.make_aware(dt, timezone.get_current_timezone())
                except Exception:
                    dt = timezone.now()

                # Imagen destacada o primera imagen dentro del cuerpo
                img_url = ""
                embedded = post.get("_embedded") or {}
                media_list = embedded.get("wp:featuredmedia") or []
                if media_list and isinstance(media_list[0], dict):
                    sizes = (media_list[0].get("media_details") or {}).get("sizes") or {}
                    img_url = (
                        (sizes.get("medium_large") or {}).get("source_url")
                        or (sizes.get("large") or {}).get("source_url")
                        or media_list[0].get("source_url", "")
                    )
                if not img_url:
                    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', post.get("content", {}).get("rendered", ""))
                    if m:
                        img_url = m.group(1)

                imagen_local = _descargar_imagen(img_url, f"wp_{post_id}")
                categoria = _clasificar_categoria(f"{titulo} {resumen}")
                importadas.append((titulo, categoria, resumen, contenido or resumen, imagen_local, url_orig, dt))
        except Exception as exc_api:
            self.stdout.write(self.style.WARNING(f"WP REST API no disponible ({exc_api}). Probando feed RSS..."))
            try:
                raw_rss = _fetch_bytes(WP_RSS_URL)
                root = ET.fromstring(raw_rss)
                ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
                for idx, item in enumerate(root.findall(".//item")[:limit], start=1):
                    titulo = _limpiar_html(item.findtext("title", ""))[:250]
                    url_orig = (item.findtext("link", "") or "").strip()
                    desc_html = item.findtext("description", "") or ""
                    cont_el = item.find("content:encoded", ns)
                    cont_html = cont_el.text if (cont_el is not None and cont_el.text) else desc_html
                    contenido = _limpiar_html(cont_html)
                    resumen = (_limpiar_html(desc_html) or contenido).replace("\n", " ").strip()[:380]

                    try:
                        dt = parsedate_to_datetime(item.findtext("pubDate", ""))
                        if timezone.is_naive(dt):
                            dt = timezone.make_aware(dt, timezone.get_current_timezone())
                    except Exception:
                        dt = timezone.now()

                    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', cont_html)
                    imagen_local = _descargar_imagen(m.group(1), f"rss_{idx}") if m else ""
                    categoria = _clasificar_categoria(f"{titulo} {resumen}")
                    importadas.append((titulo, categoria, resumen, contenido or resumen, imagen_local, url_orig, dt))
            except Exception as exc_rss:
                self.stderr.write(f"No se pudo conectar a salud.padrelascasas.cl ({exc_rss}). Se mantienen las noticias locales.")
                return

        if not importadas:
            self.stderr.write("No se encontraron artículos en salud.padrelascasas.cl.")
            return

        # Ocultar las noticias sintéticas anteriores para priorizar las reales del DSM
        AvisoSalud.objects.filter(url_original="").update(activo=False)

        for titulo, cat, resumen, contenido, img_loc, url_orig, dt in importadas:
            AvisoSalud.objects.update_or_create(
                url_original=url_orig,
                defaults={
                    "titulo": titulo,
                    "categoria": cat,
                    "resumen": resumen,
                    "contenido": contenido,
                    "imagen_local": img_loc,
                    "destacado": True,
                    "activo": True,
                    "publicado_por": autor,
                    "fecha_publicacion": dt,
                },
            )
            estado_img = img_loc if img_loc else "sin imagen (usa portada SVG)"
            self.stdout.write(f"  + [{dt.strftime('%d/%m/%Y')}] {titulo[:65]} -> {estado_img}")

        self.stdout.write(self.style.SUCCESS(f"Sincronización completada: {len(importadas)} noticias reales importadas desde salud.padrelascasas.cl."))