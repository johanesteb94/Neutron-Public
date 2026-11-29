"""Pruebas de puente/decisiones.py: la memoria de decisiones (ADR) de un proyecto."""

from pathlib import Path

import pytest

from puente import decisiones


def _archivos(repo: Path) -> list[Path]:
    return sorted((repo / decisiones.CARPETA).glob("ADR-*.md"))


def test_dos_registrar_seguidas(tmp_path):
    primera = decisiones.registrar(
        tmp_path,
        "Usar SQLite para el registro",
        "La cola necesita transacciones y no queremos un servidor.",
        "Usamos SQLite como base de datos del registro.",
        alternativas=["PostgreSQL: necesita servidor.", "JSON plano: sin transacciones."],
        archivos=["puente/registro.py"],
        autor="claude",
    )
    segunda = decisiones.registrar(tmp_path, "Separar la cola", "La cola crece.", "Va en su módulo.")

    assert primera["id"] == "ADR-0001"
    assert segunda["id"] == "ADR-0002"
    assert Path(segunda["ruta"]).name.startswith("ADR-0002-")

    escrito = Path(segunda["ruta"]).read_text(encoding="utf-8")
    assert "# ADR-0002: " in escrito
    assert "- Estado: aceptada" in escrito
    assert "## Decisión" in escrito

    leido = decisiones.leer(segunda["ruta"])
    assert leido["numero"] == 2
    assert leido["titulo"] == "Separar la cola"
    assert leido["estado"] == "aceptada"
    assert leido["decision"] == "Va en su módulo."
    assert leido["alternativas"] == []
    assert leido["consecuencias"] == ""
    assert primera["alternativas"] == [
        "PostgreSQL: necesita servidor.",
        "JSON plano: sin transacciones.",
    ]
    assert primera["archivos"] == ["puente/registro.py"]


def test_slug_sin_tildes_ni_enes(tmp_path):
    con_coma = decisiones.registrar(tmp_path, "Usar SQLite, no PostgreSQL", "Contexto.", "Decisión.")
    con_ene = decisiones.registrar(tmp_path, "Decisión de diseño ñ", "Contexto.", "Decisión.")

    assert Path(con_coma["ruta"]).name == "ADR-0001-usar-sqlite-no-postgresql.md"
    assert Path(con_ene["ruta"]).stem.startswith("ADR-0002-decision-de-diseno-n")
    assert not any(c in Path(con_ene["ruta"]).stem for c in "áéíóúñ")


def test_registrar_valida_y_no_escribe(tmp_path):
    with pytest.raises(ValueError):
        decisiones.registrar(tmp_path, "Sin decisión", "Contexto.", "")
    with pytest.raises(ValueError):
        decisiones.registrar(tmp_path, "Estado raro", "Contexto.", "Decisión.", estado="raro")
    with pytest.raises(ValueError):
        decisiones.registrar(tmp_path, "", "Contexto.", "Decisión.")

    assert _archivos(tmp_path) == []


def test_buscar(tmp_path):
    decisiones.registrar(
        tmp_path,
        "Usar SQLite para el registro",
        "La base de datos del registro debe ser local.",
        "Usar SQLite como base de datos, con transacciones.",
    )
    decisiones.registrar(
        tmp_path,
        "Colores del panel",
        "El panel se ve apagado.",
        "Cambiar los colores del panel a tonos claros.",
    )

    halladas = decisiones.buscar(tmp_path, "base de datos sqlite")
    assert halladas
    assert halladas[0]["titulo"] == "Usar SQLite para el registro"
    assert decisiones.buscar(tmp_path, "zzzz") == []


def test_por_archivo(tmp_path):
    decisiones.registrar(
        tmp_path,
        "Usar SQLite",
        "Contexto.",
        "Decisión.",
        archivos=["puente/registro.py", "puente/cola.py"],
    )
    decisiones.registrar(tmp_path, "Otra", "Contexto.", "Decisión.", archivos=["puente/panel.py"])

    halladas = decisiones.por_archivo(tmp_path, "Puente\\Registro.py")
    assert [adr["numero"] for adr in halladas] == [1]


def test_reemplazar(tmp_path):
    decisiones.registrar(tmp_path, "Vieja", "Contexto.", "Decisión vieja.")
    decisiones.registrar(tmp_path, "Nueva", "Contexto.", "Decisión nueva.")

    cambiada = decisiones.reemplazar(tmp_path, 1, 2)
    assert cambiada["estado"] == "reemplazada por ADR-0002"
    assert decisiones.leer(tmp_path / decisiones.CARPETA / "ADR-0001-vieja.md")["estado"] == (
        "reemplazada por ADR-0002"
    )

    with pytest.raises(ValueError):
        decisiones.reemplazar(tmp_path, 9, 2)


def test_listar_vacio_y_texto(tmp_path):
    assert decisiones.listar(tmp_path) == []
    assert decisiones.listar(tmp_path / "no-existe") == []

    adr = decisiones.registrar(tmp_path, "Usar SQLite", "Contexto.", "Usar SQLite. Y nada más.")
    assert len(decisiones.listar(tmp_path)) == 1
    linea = decisiones.texto(adr)
    assert linea.startswith("ADR-0001 [aceptada] ")
    assert linea.endswith(" — Usar SQLite.")
