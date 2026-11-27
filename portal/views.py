import uuid
from pathlib import Path
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from oirs.models import Establecimiento
from .models import AvisoSalud

EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".webp"}


def _buscar_centros_por_sector(query: str):
    if not query:
        return []
    return list(
        Establecimiento.objects.filter(activo=True, tipo="CESFAM").filter(
            Q(sectores_cobertura__icontains=query)
            | Q(nombre__icontains=query)
            | Q(direccion__icontains=query)
        )
    )


def home(request):
    centros = Establecimiento.objects.filter(activo=True)
    avisos = AvisoSalud.objects.filter(activo=True)[:3]
    sector_q = request.GET.get("sector", "").strip()
    resultados_sector = _buscar_centros_por_sector(sector_q) if sector_q else []
    return render(
        request,
        "portal/home.html",
        {
            "centros": centros,
            "avisos": avisos,
            "sector_q": sector_q,
            "resultados_sector": resultados_sector,
        },
    )


def noticias_lista(request):
    categoria_f = request.GET.get("categoria", "").strip()
    q = request.GET.get("q", "").strip()
    qs = AvisoSalud.objects.filter(activo=True).select_related("publicado_por")
    if categoria_f:
        qs = qs.filter(categoria=categoria_f)
    if q:
        qs = qs.filter(Q(titulo__icontains=q) | Q(resumen__icontains=q) | Q(contenido__icontains=q))
    return render(
        request,
        "portal/noticias.html",
        {"noticias": qs, "categorias": AvisoSalud.CATEGORIAS, "categoria_f": categoria_f, "q": q},
    )


def noticia_detalle(request, pk):
    noticia = get_object_or_404(AvisoSalud.objects.select_related("publicado_por"), pk=pk, activo=True)
    relacionadas = AvisoSalud.objects.filter(activo=True).exclude(pk=pk)[:3]
    return render(request, "portal/noticia_detalle.html", {"noticia": noticia, "relacionadas": relacionadas})


def programas_tramites(request):
    centros = Establecimiento.objects.filter(activo=True)
    return render(request, "portal/programas.html", {"centros": centros})


def buscar_sector(request):
    sector_q = request.GET.get("sector", "").strip()
    cesfams = Establecimiento.objects.filter(activo=True, tipo="CESFAM")
    resultados = _buscar_centros_por_sector(sector_q) if sector_q else list(cesfams)
    return render(
        request,
        "portal/sectorizacion.html",
        {"sector_q": sector_q, "resultados": resultados, "buscado": bool(sector_q)},
    )


@login_required
def gestion_avisos(request):
    if not request.user.puede_publicar_avisos:
        return render(
            request,
            "403.html",
            {"mensaje": "Acceso restringido: solo el perfil de Comunicaciones o Encargado DSM puede publicar avisos."},
            status=403,
        )

    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "crear":
            titulo = request.POST.get("titulo", "").strip()
            categoria = request.POST.get("categoria", "COMUNIDAD")
            resumen = request.POST.get("resumen", "").strip()
            contenido = request.POST.get("contenido", "").strip()
            destacado = request.POST.get("destacado") == "on"
            imagen_local = ""

            archivo = request.FILES.get("imagen")
            if archivo:
                ext = Path(archivo.name).suffix.lower()
                if ext not in EXTENSIONES_IMAGEN:
                    messages.error(request, "Formato de imagen no permitido. Usa JPG, PNG o WEBP.")
                    return redirect("portal:gestion_avisos")
                destino_dir = Path(settings.BASE_DIR) / "static" / "img" / "noticias"
                destino_dir.mkdir(parents=True, exist_ok=True)
                nombre_archivo = f"upload_{uuid.uuid4().hex[:10]}{ext}"
                with open(destino_dir / nombre_archivo, "wb") as f:
                    for chunk in archivo.chunks():
                        f.write(chunk)
                imagen_local = f"img/noticias/{nombre_archivo}"

            if len(titulo) < 5 or len(resumen) < 10 or len(contenido) < 10:
                messages.error(request, "Complete título, resumen y contenido (mínimo 10 caracteres).")
            else:
                AvisoSalud.objects.create(
                    titulo=titulo,
                    categoria=categoria,
                    resumen=resumen,
                    contenido=contenido,
                    imagen_local=imagen_local,
                    destacado=destacado,
                    publicado_por=request.user,
                )
                messages.success(request, "Noticia / aviso publicado correctamente en el portal.")
                return redirect("portal:gestion_avisos")
        elif accion == "toggle":
            aviso = get_object_or_404(AvisoSalud, pk=request.POST.get("aviso_id"))
            aviso.activo = not aviso.activo
            aviso.save(update_fields=["activo"])
            messages.info(request, f"Aviso '{aviso.titulo}' actualizado.")
            return redirect("portal:gestion_avisos")

    avisos = AvisoSalud.objects.select_related("publicado_por").all()
    return render(
        request,
        "portal/gestion_avisos.html",
        {"avisos": avisos, "categorias": AvisoSalud.CATEGORIAS},
    )