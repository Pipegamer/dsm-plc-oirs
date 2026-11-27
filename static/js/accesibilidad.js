(function () {
    const STORAGE_FONT = "dsm_plc_font_scale";
    const STORAGE_CONTRAST = "dsm_plc_high_contrast";
    const STORAGE_LANG = "dsm_plc_lang";

    const I18N = {
        es: {
            nav_inicio: "Inicio",
            nav_establecimientos: "Establecimientos",
            nav_programas: "Programas",
            nav_tramites: "Trámites y OIRS",
            nav_noticias: "Noticias",
            nav_contacto: "Contacto",
            nav_acceso: "Acceso Funcionarios",
            hero_eyebrow: "Departamento de Salud Municipal · Padre Las Casas",
            hero_titulo: "Salud primaria cercana, digna y conectada con tu comunidad",
            hero_sub: "Ubica tu CESFAM según tu sector, consulta urgencias SAR 24/7, registra requerimientos OIRS (plazo legal 15 días hábiles) o evalúa tu atención de forma 100% anónima.",
            btn_oirs: "Ingresar Solicitud OIRS",
            btn_evaluar: "Evaluar Atención",
            btn_folio: "Consultar Folio",
            sec_buscador: "¿Qué CESFAM me corresponde?",
            sec_avisos: "Avisos Urgentes y Campañas",
            sec_red: "Red Asistencial Comunal",
            sec_contacto: "Emergencias, Contacto y Ubicación",
            lang_notice: "",
        },
        arn: {
            nav_inicio: "Wüñoltu (Inicio)",
            nav_establecimientos: "Ruka Lawen",
            nav_programas: "Kümelen",
            nav_tramites: "OIRS / Dungu",
            nav_noticias: "Dungu (Noticias)",
            nav_contacto: "Kintun / Contacto",
            nav_acceso: "Küdawfe (Funcionarios)",
            hero_eyebrow: "Kümelen Ruka · Padre Las Casas",
            hero_titulo: "Mari mari · Kümelen ka küme llowün kom pu che mew",
            hero_sub: "Kintuge tami Ruka Lawen (CESFAM), inaduamge SAR 24/7, tukuge tami OIRS dungu (15 antü Ley 20.584) kam feypige chumngechi tami llowngen.",
            btn_oirs: "Tukun OIRS Dungu",
            btn_evaluar: "Evaluación Anónima",
            btn_folio: "Kintun Folio",
            sec_buscador: "¿Chem Ruka Lawen (CESFAM) konün?",
            sec_avisos: "Wünen Dungu ka Campañas",
            sec_red: "Kom Ruka Lawen (Red Asistencial)",
            sec_contacto: "Urgencias, Contacto ka Mapu",
            lang_notice: "Modo Intercultural (Mapudungun / Español): terminología base de navegación y bienvenida, sujeta a validación con facilitadores interculturales PESPI del DSM.",
        },
    };

    function setFont(s) {
        const val = Math.round(Math.min(1.3, Math.max(0.9, s)) * 10) / 10;
        document.documentElement.style.setProperty("--font-scale", String(val));
        localStorage.setItem(STORAGE_FONT, String(val));
    }
    function setContrast(on) {
        document.body.classList.toggle("alto-contraste", on);
        const b = document.getElementById("btn-alto-contraste");
        if (b) b.setAttribute("aria-pressed", on ? "true" : "false");
        localStorage.setItem(STORAGE_CONTRAST, on ? "1" : "0");
    }
    function setLang(lang) {
        const cur = lang === "arn" ? "arn" : "es";
        const dict = I18N[cur];
        document.querySelectorAll("[data-i18n]").forEach((el) => {
            const k = el.getAttribute("data-i18n");
            if (dict[k]) el.textContent = dict[k];
        });
        const b = document.getElementById("btn-lang-toggle");
        if (b) {
            b.setAttribute("aria-pressed", cur === "arn" ? "true" : "false");
            b.innerHTML = cur === "arn" ? '<i class="bi bi-translate me-1"></i>Mapudungun' : '<i class="bi bi-translate me-1"></i>ES / Mapudungun';
        }
        const notice = document.getElementById("intercultural-banner");
        if (notice) {
            notice.textContent = dict.lang_notice;
            notice.classList.toggle("d-none", cur !== "arn");
        }
        localStorage.setItem(STORAGE_LANG, cur);
    }
    function updateStatus() {
        const now = new Date(), d = now.getDay(), h = now.getHours();
        const open = (d >= 1 && d <= 4 && h >= 8 && h < 17) || (d === 5 && h >= 8 && h < 16);
        document.querySelectorAll("[data-live-status]").forEach((el) => {
            if (el.getAttribute("data-live-status") === "24h") {
                el.innerHTML = '<i class="bi bi-activity me-1"></i>Urgencia 24/7';
                el.className = "badge rounded-pill text-bg-danger px-3 py-2";
            } else if (open) {
                el.innerHTML = '<i class="bi bi-check-circle-fill me-1"></i>Abierto ahora';
                el.className = "badge rounded-pill text-bg-success px-3 py-2";
            } else {
                el.innerHTML = '<i class="bi bi-clock me-1"></i>Horario L–V';
                el.className = "badge rounded-pill text-bg-secondary px-3 py-2";
            }
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        const sf = parseFloat(localStorage.getItem(STORAGE_FONT) || "1");
        if (!Number.isNaN(sf)) setFont(sf);
        setContrast(localStorage.getItem(STORAGE_CONTRAST) === "1");
        setLang(localStorage.getItem(STORAGE_LANG) || "es");
        updateStatus();

        const bind = (id, fn) => { const el = document.getElementById(id); if (el) el.addEventListener("click", fn); };
        bind("btn-font-inc", () => setFont(parseFloat(localStorage.getItem(STORAGE_FONT) || "1") + 0.1));
        bind("btn-font-dec", () => setFont(parseFloat(localStorage.getItem(STORAGE_FONT) || "1") - 0.1));
        bind("btn-font-reset", () => setFont(1));
        bind("btn-alto-contraste", () => setContrast(!document.body.classList.contains("alto-contraste")));
        bind("btn-lang-toggle", () => setLang((localStorage.getItem(STORAGE_LANG) || "es") === "es" ? "arn" : "es"));
    });
})();