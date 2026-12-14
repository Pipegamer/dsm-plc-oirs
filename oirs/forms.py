from django import forms
from .models import CategoriaCausal, Establecimiento, SolicitudOIRS
from .services import normalizar_rut, validar_rut, validar_telefono_chile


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
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: 12.345.678-5"}),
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

    # Paciente afectado distinto al solicitante (Ley 20.584 / Formulario RSC)
    es_otro_afectado = forms.BooleanField(
        label="El paciente afectado es una persona distinta al solicitante",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input", "id": "chk-otro-afectado"}),
    )
    afectado_rut = forms.CharField(
        label="RUT del paciente afectado",
        max_length=15,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: 15.345.678-K"}),
    )
    afectado_nombres = forms.CharField(
        label="Nombres del afectado",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    afectado_apellidos = forms.CharField(
        label="Apellidos del afectado",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    afectado_prevision = forms.ChoiceField(
        label="Previsión de salud",
        required=False,
        choices=[("", "Seleccione..."), ("FONASA", "FONASA"), ("ISAPRE", "ISAPRE"), ("PRAIS", "PRAIS"), ("OTRA", "Otra")],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    afectado_relacion = forms.CharField(
        label="Relación con el solicitante",
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: Madre, Hijo/a, Tutor legal"}),
    )

    autoriza_notificacion_email = forms.BooleanField(
        label="Autorizo recibir la respuesta oficial por correo electrónico",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    descripcion_hechos = forms.CharField(
        label="Descripción de los hechos",
        min_length=10,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}),
    )
    peticion_concreta = forms.CharField(
        label="Petición concreta (opcional)",
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def clean_rut(self):
        rut = self.cleaned_data.get("rut", "")
        if not validar_rut(rut):
            raise forms.ValidationError("Ingrese un RUT chileno válido (ej: 12.345.678-5).")
        return normalizar_rut(rut)

    def clean_telefono(self):
        tel = (self.cleaned_data.get("telefono") or "").strip()
        if not tel:
            return ""
        normalizado = validar_telefono_chile(tel)
        if normalizado is None:
            raise forms.ValidationError("Ingrese un teléfono chileno válido de 9 dígitos (ej: +56 9 8412 3456).")
        return normalizado

    def clean(self):
        cleaned = super().clean()
        canal = cleaned.get("canal_ingreso") or "WEB"
        email = cleaned.get("email")
        autoriza = cleaned.get("autoriza_notificacion_email")
        if canal == "WEB" and autoriza and not email:
            self.add_error("email", "Debe ingresar un correo electrónico si autoriza notificación digital.")

        if cleaned.get("es_otro_afectado"):
            rut_af = cleaned.get("afectado_rut", "")
            if not validar_rut(rut_af):
                self.add_error("afectado_rut", "Ingrese un RUT válido para el paciente afectado.")
            else:
                cleaned["afectado_rut"] = normalizar_rut(rut_af)
            if not cleaned.get("afectado_nombres"):
                self.add_error("afectado_nombres", "Ingrese los nombres del paciente afectado.")
            if not cleaned.get("afectado_apellidos"):
                self.add_error("afectado_apellidos", "Ingrese los apellidos del paciente afectado.")
            if not cleaned.get("afectado_relacion"):
                self.add_error("afectado_relacion", "Indique la relación entre solicitante y afectado.")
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
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class RespuestaOficialForm(forms.Form):
    texto_respuesta = forms.CharField(
        label="Propuesta / Resolución oficial",
        min_length=15,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 5}),
    )
    cerrar_caso = forms.BooleanField(
        label="Al aprobar, cerrar definitivamente el expediente (estado CERRADO)",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )