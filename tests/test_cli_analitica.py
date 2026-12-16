"""Pruebas de `neutron analitica` (puente/cli_analitica.py): la CLI para analistas.

Usa la encuesta sintética de plantillas/analitica/ejemplo en una carpeta temporal. La bitácora de llamados y la
bóveda de seudónimos van a carpetas temporales: nada toca datos/ del equipo.
"""

import io
import json
import shutil
from pathlib import Path

import pytest

import puente.analitica as an
from puente import cli, cli_analitica, config, llamados
from puente.analitica import validar as val

EJEMPLO = Path(__file__).resolve().parent.parent / "plantillas" / "analitica" / "ejemplo"


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    carpeta = tmp_path / "proyecto"
    carpeta.mkdir()
    shutil.copy(EJEMPLO / "encuesta_servicio.csv", carpeta / "encuesta.csv")
    shutil.copy(EJEMPLO / "poblacion.csv", carpeta / "poblacion.csv")
    monkeypatch.chdir(carpeta)
    monkeypatch.setattr(config, "RAIZ", tmp_path / "neutron")
    monkeypatch.setattr(llamados, "RUTA", tmp_path / "tareas.db")
    monkeypatch.delenv("NEUTRON_CLIENTE", raising=False)
    monkeypatch.delenv("NEUTRON_EJECUTOR", raising=False)
    return carpeta


def _correr(capsys, *argv):
    codigo = cli_analitica.correr(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def test_cargar_y_estado_en_la_carpeta_actual(proyecto, capsys):
    codigo, out, _ = _correr(capsys, "cargar", "encuesta.csv", "--periodo", "2026-1")
    assert codigo == 0 and "603 filas" in out
    codigo, out, _ = _correr(capsys, "estado", "--json")
    datos = json.loads(out)
    assert codigo == 0
    assert datos[0]["fuente"] == "encuesta" and datos[0]["etapa"] == "cargada"
    assert (proyecto / an.CARPETA / "analitica.duckdb").is_file()


def test_la_unica_fuente_no_hay_que_nombrarla(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    codigo, out, _ = _correr(capsys, "resumen", "p1_claridad", "--json")
    assert codigo == 0 and json.loads(out)["n"] == 603


def test_con_dos_fuentes_pide_cual(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    _correr(capsys, "cargar", "encuesta.csv", "--fuente", "otra")
    codigo, _, err = _correr(capsys, "resumen", "p1_claridad")
    assert codigo == 2 and "--fuente" in err


def test_relacionar_sin_verificar_se_niega_y_habla_de_la_opcion(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    codigo, out, err = _correr(capsys, "relacionar", "grupos", "--x", "sede", "--y", "p3_recomendaria_0a10")
    assert codigo == 1
    assert "--aun-asi" in out + err and "aun_asi=True" not in out + err


def test_mal_escrito_sale_con_2(proyecto, capsys):
    codigo, _, err = _correr(capsys, "codificar", "p4_que_mejorar")   # falta --libro
    assert codigo == 2 and "libro" in err


def test_la_forma_de_siempre_sigue_yendo_al_mcp(monkeypatch):
    # cli.correr escribe NEUTRON_CLIENTE en os.environ: con monkeypatch se deshace al terminar (si no, se filtraba
    # a las pruebas siguientes y una de privacidad fallaba).
    monkeypatch.setenv("NEUTRON_CLIENTE", "terminal")
    llamado = []
    monkeypatch.setattr(cli_analitica, "correr", lambda argv: llamado.append(argv) or 0)
    assert cli.correr(["analitica", "cargar", "x.csv"]) == 0
    assert llamado == [["cargar", "x.csv"]]
    llamado.clear()
    monkeypatch.setattr(cli, "_herramientas", lambda todas: {})
    assert cli.correr(["analitica", "accion=estado"]) == 2   # va por la herramienta MCP, no por la CLI nueva
    assert llamado == []


# --- aprobar: de una persona, en su consola -------------------------------------------------------------------


class _Tty(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty


def test_aprobar_sin_consola_interactiva_se_niega(proyecto):
    assert "consola" in cli_analitica.puede_aprobar(_Tty(False), _Tty(True))
    assert "consola" in cli_analitica.puede_aprobar(_Tty(True), _Tty(False))


def test_aprobar_si_quien_llama_es_una_ia_se_niega(proyecto, monkeypatch):
    monkeypatch.setenv("NEUTRON_CLIENTE", "codex")
    assert "nunca de una IA" in cli_analitica.puede_aprobar(_Tty(True), _Tty(True))


def test_aprobar_dentro_de_una_tarea_se_niega(proyecto, monkeypatch):
    monkeypatch.setenv("NEUTRON_EJECUTOR", "1")
    assert "tarea" in cli_analitica.puede_aprobar(_Tty(True), _Tty(True))


def test_aprobar_con_persona_en_consola_puede(proyecto):
    assert cli_analitica.puede_aprobar(_Tty(True), _Tty(True)) == ""


def test_aprobar_desde_la_cli_no_interactiva_no_aprueba(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    codigo, _, err = _correr(capsys, "aprobar")      # en pytest no hay consola interactiva
    assert codigo == 1 and "no apruebo" in err


def _hasta_revisada(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    _correr(capsys, "validar")
    (proyecto / "nota.md").write_text("Revisé los 3 vacíos: no cambian las cifras.", encoding="utf-8")
    codigo, out, _ = _correr(capsys, "revisar", "--nota", "@nota.md")
    assert codigo == 0, out
    con = an.conectar(an.ruta_base(proyecto))
    return con


def test_revisar_guarda_la_nota_del_archivo(proyecto, capsys):
    con = _hasta_revisada(proyecto, capsys)
    try:
        datos = val.estado(con, "encuesta")
        assert datos["estado"] == "revisada"
        assert datos["revision_nota"].startswith("Revisé los 3 vacíos")
        assert datos["revisado_por"] == "terminal"
    finally:
        con.close()


def test_aprobar_en_consola_escribiendo_otro_nombre_cancela(proyecto, capsys):
    con = _hasta_revisada(proyecto, capsys)
    try:
        respuestas = iter(["otra cosa"])
        texto = cli_analitica.aprobar_en_consola(con, proyecto, "encuesta", "", preguntar=lambda _: next(respuestas))
        assert texto.startswith("Cancelado")
        assert val.estado(con, "encuesta")["estado"] == "revisada"
    finally:
        con.close()


def test_aprobar_en_consola_con_el_nombre_verifica(proyecto, capsys):
    con = _hasta_revisada(proyecto, capsys)
    try:
        respuestas = iter(["encuesta", ""])      # el nombre de la fuente y, vacío, la persona sugerida
        texto = cli_analitica.aprobar_en_consola(con, proyecto, "encuesta", "", preguntar=lambda _: next(respuestas),
                                                 persona="La dueña")
        assert "Datos verificados" in texto
        datos = val.estado(con, "encuesta")
        assert datos["estado"] == "verificada" and datos["aprobado_por"] == "La dueña (terminal)"
    finally:
        con.close()


def test_aprobar_antes_de_revisar_no_pregunta(proyecto, capsys):
    _correr(capsys, "cargar", "encuesta.csv")
    con = an.conectar(an.ruta_base(proyecto))
    try:
        def no_preguntes(_):
            raise AssertionError("no debía preguntar")
        texto = cli_analitica.aprobar_en_consola(con, proyecto, "encuesta", "", preguntar=no_preguntes)
        assert texto.startswith("No se puede aprobar")
    finally:
        con.close()


def test_mcp_revisar_guarda_la_nota_y_no_la_bitacora(proyecto, monkeypatch):
    """Antes `with llamados.llamado(...) as nota` pisaba el parámetro `nota`: se guardaba el dict de la bitácora."""
    import anyio

    import servidor_mcp
    monkeypatch.setattr(servidor_mcp, "RAIZ", config.RAIZ)
    texto = anyio.run(lambda: servidor_mcp.analitica(accion="cargar", proyecto=str(proyecto), archivo="encuesta.csv"))
    assert "603 filas" in texto
    anyio.run(lambda: servidor_mcp.analitica(accion="validar", proyecto=str(proyecto), fuente="encuesta"))
    texto = anyio.run(lambda: servidor_mcp.analitica(accion="revisar", proyecto=str(proyecto), fuente="encuesta",
                                                     nota="La nota de verdad."))
    con = an.conectar(an.ruta_base(proyecto))
    try:
        assert val.estado(con, "encuesta")["revision_nota"] == "La nota de verdad."
    finally:
        con.close()
