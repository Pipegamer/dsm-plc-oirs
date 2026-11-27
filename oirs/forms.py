from django import forms
from .models import CategoriaCausal, Establecimiento, SolicitudOIRS
from .services import normalizar_rut, validar_rut


class SolicitudOIRSForm(forms.Form):
    tipo_solicitud = forms.ChoiceField(
        label="Tipo de requerimiento",
        choices=SolicitudOIRS.TIPOS,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    establecimiento = forms.ModelChoiceField(
        label="Establecimiento involucrado",
        queryset=Establecimiento.objects.filter(activo=True),
        empty_label="Seleccione un centro de salud...",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    categoria = forms.ModelChoiceField(
        label="Motivo / Causal principal",
        queryset=CategoriaCausal.objects.filter(activa=True),
        empty_label="Seleccione una categoría...",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    canal_ingreso = forms.ChoiceField(
        label="Canal de ingreso",
        choices=[("WEB", "Web Ciudadano"), ("PRESENCIAL_PAPEL", "Presencial / Formulario Papel")],
        initial="WEB",
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    rut = forms.CharField(
        label="RUT del solicitante",
        max_length=15,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: 16420891-3"}),
    )
    nombres = forms.CharField(
        label="Nombres",
        max_length=100,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    apellidos = forms.CharField(
        label="Apellidos",
        max_length=100,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Correo electrónico",
        required=False,
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "nombre@correo.cl"}),
    )
    telefono = forms.CharField(
        label="Teléfono de contacto",
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "+56 9 1234 5678"}),
    )
    direccion = forms.CharField(
        label="Dirección",
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    pueblo_originario = forms.BooleanField(
        label="Pertenece a pueblo originario",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    es_prais = forms.BooleanField(
        label="Beneficiario PRAIS",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    autoriza_notificacion_email = forms.BooleanField(
        label="Autorizo recibir la respuesta oficial por correo electrónico (Ley N° 20.584)",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    descripcion_hechos = forms.CharField(
        label="Descripción de los hechos",
        min_length=10,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4, "placeholder": "Describa lo ocurrido con el mayor detalle posible..."}),
    )
    peticion_concreta = forms.CharField(
        label="Petición concreta (opcional)",
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def clean_rut(self):
        rut = self.cleaned_data.get("rut", "")
        if not validar_rut(rut):
            raise forms.ValidationError("RUT inválido: verifique el dígito verificador (regla Módulo 11).")
        return normalizar_rut(rut)

    def clean(self):
        cleaned = super().clean()
        canal = cleaned.get("canal_ingreso") or "WEB"
        email = cleaned.get("email")
        autoriza = cleaned.get("autoriza_notificacion_email")
        if canal == "WEB" and autoriza and not email:
            self.add_error("email", "Debe ingresar un correo electrónico si autoriza notificación digital.")
        return cleaned


class ActualizarExpedienteForm(forms.Form):
    estado_nuevo = forms.ChoiceField(
        label="Estado del expediente",
        choices=[("INGRESADO", "Ingresado"), ("EN_PROCESO", "En Proceso")],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    categoria = forms.ModelChoiceField(
        label="Causal",
        queryset=CategoriaCausal.objects.filter(activa=True),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    establecimiento = forms.ModelChoiceField(
        label="Establecimiento asignado",
        queryset=Establecimiento.objects.filter(activo=True),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    observaciones = forms.CharField(
        label="Observación de trazabilidad (obligatoria)",
        min_length=5,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Motivo del cambio de estado o derivación..."}),
    )


class RespuestaOficialForm(forms.Form):
    texto_respuesta = forms.CharField(
        label="Resolución / Respuesta oficial",
        min_length=15,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 5, "placeholder": "Redacte la respuesta formal para el ciudadano..."}),
    )
    cerrar_caso = forms.BooleanField(
        label="Marcar expediente inmediatamente como CERRADO tras emitir respuesta",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )