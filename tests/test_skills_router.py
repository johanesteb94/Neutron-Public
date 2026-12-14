"""Routers de skills (2026-12-02, idea de OmniSkill): las especializadas no ocupan el listado y su router las nombra."""
import re
from pathlib import Path

from puente import skills_tarea

SKILL = Path(__file__).resolve().parent.parent / "skill"
ROUTERS = {
    "video": ("contar-historias", "direccion-de-arte", "estilos-visuales", "video-por-codigo", "control-visual"),
    "diseno": ("frontend-design", "ui-ux-pro-max", "densidad-y-profundidad"),
    "android": ("android-dev", "compose", "mobile-android-design", "android-ux", "edge-to-edge", "adaptive",
                "navigation-3", "kotlin-coroutines", "kotlin-flows", "testing-setup", "android-testing",
                "android-debugging", "anr-audit-and-fix", "jetpack-compose-performance", "agp-9-upgrade",
                "android-permissions-security", "android-intent-security", "android-cli"),
    "comunicaciones": ("product-marketing", "copywriting", "copy-editing", "content-strategy", "social", "emails",
                       "marketing-plan", "marketing-ideas", "public-relations", "events", "customer-research",
                       "marketing-psychology", "analytics", "content-calendar", "caption-writer", "instagram-growth",
                       "linkedin-post-writer", "tiktok-script", "youtube-shorts", "crisis-and-moderation",
                       "seasonal-and-moment-marketing", "humanizer"),
    "analitica": ("clean-data-xls", "audit-xls", "variance-commentary"),
}


def _cabecera(nombre: str) -> str:
    texto = (SKILL / nombre / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", texto, re.S)
    assert m, f"{nombre}: sin cabecera"
    return m.group(1)


def _desactivada(nombre: str) -> bool:
    return re.search(r"^disable-model-invocation:\s*true\s*$", _cabecera(nombre), re.M) is not None


def test_las_especializadas_no_se_cargan_solas_y_su_router_si():
    for router, hojas in ROUTERS.items():
        assert not _desactivada(router), router
        texto = (SKILL / router / "SKILL.md").read_text(encoding="utf-8")
        for hoja in hojas:
            assert _desactivada(hoja), hoja
            assert f"`{hoja}`" in texto, f"{router} no nombra a {hoja}"
            assert re.search(r"^name:\s*" + re.escape(hoja) + r"\s*$", _cabecera(hoja), re.M)


def test_una_especializada_de_router_no_queda_huerfana():
    from puente import instalar
    # usar-neutron está apagada en Claude (ya tiene la skill neutron) y viaja encendida a las otras IAs.
    nombradas = {h for hojas in ROUTERS.values() for h in hojas} | set(instalar.SKILLS_OTRAS_IAS)
    for carpeta in SKILL.iterdir():
        if (carpeta / "SKILL.md").is_file() and _desactivada(carpeta.name):
            assert carpeta.name in nombradas, f"{carpeta.name} no se carga sola y ningún router la nombra"


def test_skills_tarea_sigue_viendo_las_especializadas():
    nombres = {s["nombre"] for s in skills_tarea.catalogo(SKILL)}
    assert {"video-por-codigo", "direccion-de-arte", "control-visual", "frontend-design", "ui-ux-pro-max"} <= nombres
    for s in skills_tarea.catalogo(SKILL):
        assert s["descripcion"], s["nombre"]


def test_las_otras_ias_reciben_sus_skills_sin_el_campo_de_claude(tmp_path):
    from puente import instalar
    codex = tmp_path / ".codex"
    codex.mkdir()
    sin_instalar = tmp_path / ".gemini"          # Gemini no está: no se le crea nada
    carpetas = (codex / "skills", sin_instalar / "skills")

    hechas = instalar.instalar_skills_otras_ias(carpetas)

    texto = (codex / "skills" / "usar-neutron" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: usar-neutron" in texto and "disable-model-invocation" not in texto
    assert (codex / "skills" / "preparar-encargo" / "SKILL.md").is_file()
    assert not sin_instalar.exists()
    assert any("usar-neutron" in h for h in hechas)
    assert instalar.instalar_skills_otras_ias(carpetas) == []   # la segunda vez no hay nada que cambiar
    assert _desactivada("usar-neutron")                          # en Claude sigue apagada


def test_el_paquete_android_no_se_cuela_en_python_ni_rust():
    casos = {
        "Haz una app Android para mi proyecto": "android",
        "Una pantalla en Jetpack Compose": "android",
        "Arregla el docker compose del backend en Python": "codigo",
        "Agrega un endpoint FastAPI con pytest": "codigo",
        "Corrige el Cargo.toml de Rust": "codigo",
        "Video promo de la app Android": "video",
    }
    for texto, esperado in casos.items():
        assert skills_tarea.paquete_pedido(texto)[0] == esperado, texto
    assert "android" in skills_tarea.paquetes()["android"]


def test_el_paquete_comunicaciones_se_reconoce_sin_colarse_en_codigo():
    casos = {
        "Escribe un comunicado de prensa sobre la feria": "comunicaciones",
        "Calendario de publicaciones para Instagram en diciembre": "comunicaciones",
        "Haz un video de Adviento contando una historia": "video",
        "Agrega un endpoint FastAPI con pytest": "codigo",
        "Corrige el envío de correos del backend en Python": "codigo",
    }
    for texto, esperado in casos.items():
        assert skills_tarea.paquete_pedido(texto)[0] == esperado, texto
