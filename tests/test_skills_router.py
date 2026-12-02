"""Routers de skills (2026-12-02, idea de OmniSkill): las especializadas no ocupan el listado y su router las nombra."""
import re
from pathlib import Path

from puente import skills_tarea

SKILL = Path(__file__).resolve().parent.parent / "skill"
ROUTERS = {
    "video": ("contar-historias", "direccion-de-arte", "estilos-visuales", "video-por-codigo", "control-visual"),
    "diseno": ("frontend-design", "ui-ux-pro-max"),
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
    nombradas = {h for hojas in ROUTERS.values() for h in hojas}
    for carpeta in SKILL.iterdir():
        if (carpeta / "SKILL.md").is_file() and _desactivada(carpeta.name):
            assert carpeta.name in nombradas, f"{carpeta.name} no se carga sola y ningún router la nombra"


def test_skills_tarea_sigue_viendo_las_especializadas():
    nombres = {s["nombre"] for s in skills_tarea.catalogo(SKILL)}
    assert {"video-por-codigo", "direccion-de-arte", "control-visual", "frontend-design", "ui-ux-pro-max"} <= nombres
    for s in skills_tarea.catalogo(SKILL):
        assert s["descripcion"], s["nombre"]
