"""Pruebas de puente/analitica/acciones.py: validar, revisar, aprobar y relacionar, sin red.

Base en memoria y una carpeta temporal: los datos se siembran con INSERT, y las funciones que piden
y consultan la aprobación son falsas (el panel no entra en una prueba).
"""

import importlib
import json

import pytest

import puente.analitica as an
from puente.analitica import acciones
from puente.analitica import validar as val

FUENTE = "encuesta_servicio_2026_1"
ESCALA = ("muy insatisfecho", "insatisfecho", "neutral", "satisfecho", "muy satisfecho")
PERSONA = "la dueña"


# ---------------------------------------------------------------------------
# Ayudas para sembrar la base en memoria
# ---------------------------------------------------------------------------


def _con():
    return an.conectar(":memory:")


def _dic(con, columna, tipo, rol, fuente=FUENTE):
    con.execute(
        "INSERT INTO diccionario (fuente_id, columna, tipo, rol, n_vacios, n_distintos) "
        "VALUES (?, ?, ?, ?, 0, 0)",
        [fuente, columna, tipo, rol],
    )


def _celda(con, fila, columna, valor, fuente=FUENTE):
    con.execute(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
        [fuente, fila, columna, valor],
    )


def _sembrar(con, fuente=FUENTE):
    """40 filas: «sede» norte/sur y «satisfaccion» en los cinco escalones."""
    for i in range(40):
        fila = i + 1
        _celda(con, fila, "sede", "norte" if i % 2 == 0 else "sur", fuente)
        _celda(con, fila, "satisfaccion", ESCALA[i % 5], fuente)
    _dic(con, "sede", "categoria", "dimension", fuente)
    _dic(con, "satisfaccion", "likert", "pregunta_cerrada", fuente)


def _verificar_directo(con, fuente=FUENTE):
    con.execute(
        "INSERT INTO verificacion (fuente_id, estado, version) VALUES (?, 'verificada', 1)",
        [fuente],
    )


def _pedir_falso(registro):
    """Un `pedir` falso que cuenta las veces y devuelve números de aprobación seguidos."""

    def pedir(titulo, detalle, opciones):
        assert "Aprobar" in opciones
        registro.append((titulo, detalle))
        return len(registro)

    return pedir


# ---------------------------------------------------------------------------
# a) Validar escribe el informe
# ---------------------------------------------------------------------------


def test_validar_escribe_el_informe(tmp_path):
    con = _con()
    _sembrar(con)

    texto = acciones.validar_fuente(con, tmp_path, FUENTE)

    ruta = tmp_path / an.CARPETA / "validacion" / f"{FUENTE}.md"
    assert ruta.is_file()
    assert str(ruta) in texto
    assert "versión 1" in texto
    assert val.estado(con, FUENTE)["estado"] == "validada"


# ---------------------------------------------------------------------------
# b) Revisar deja «revisada» con su autor
# ---------------------------------------------------------------------------


def test_revisar_deja_estado_revisada(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)

    texto = acciones.revisar_fuente(con, FUENTE, "claude", "Revisé roles y escala; propongo corregirlos.")

    assert "claude" in texto
    datos = val.estado(con, FUENTE)
    assert datos["estado"] == "revisada"
    assert datos["revisado_por"] == "claude"


# ---------------------------------------------------------------------------
# c) Antes de revisar no se pide aprobación
# ---------------------------------------------------------------------------


def test_aprobar_antes_de_revisar_no_pide(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)
    pedidas = []

    texto = acciones.aprobar_fuente(con, tmp_path, FUENTE, PERSONA, pedir=_pedir_falso(pedidas))

    assert "falta" in texto
    assert pedidas == []
    assert val.estado(con, FUENTE)["estado"] == "validada"


# ---------------------------------------------------------------------------
# d) Flujo completo: pedir, seguir pendiente, aprobar
# ---------------------------------------------------------------------------


def test_flujo_completo_de_aprobacion(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)
    acciones.revisar_fuente(con, FUENTE, "claude", "Propongo corregir los roles de dos columnas.")
    pedidas = []
    pedir = _pedir_falso(pedidas)

    primera = acciones.aprobar_fuente(con, tmp_path, FUENTE, PERSONA, pedir=pedir)
    ruta = tmp_path / an.CARPETA / "validacion" / f"{FUENTE}.aprobacion.json"
    assert ruta.is_file()
    assert "Pedí tu aprobación" in primera
    assert len(pedidas) == 1
    espera = json.loads(ruta.read_text(encoding="utf-8"))
    assert espera["version"] == 1
    assert espera["excluir"] == []

    segunda = acciones.aprobar_fuente(
        con, tmp_path, FUENTE, PERSONA, pedir=pedir,
        consultar=lambda aid: {"estado": "pendiente", "decision": None},
    )
    assert "pendiente" in segunda
    assert len(pedidas) == 1

    tercera = acciones.aprobar_fuente(
        con, tmp_path, FUENTE, PERSONA, pedir=pedir,
        consultar=lambda aid: {"estado": "resuelta", "decision": "Aprobar"},
    )
    assert "Datos verificados" in tercera
    datos = val.estado(con, FUENTE)
    assert datos["estado"] == "verificada"
    assert datos["aprobado_por"] == PERSONA
    assert not ruta.exists()
    assert len(pedidas) == 1


# ---------------------------------------------------------------------------
# e) «No aprobar» deja la fuente revisada y borra la espera
# ---------------------------------------------------------------------------


def test_no_aprobar_deja_revisada(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)
    acciones.revisar_fuente(con, FUENTE, "claude", "Propongo corregir los roles.")
    pedidas = []
    acciones.aprobar_fuente(con, tmp_path, FUENTE, PERSONA, pedir=_pedir_falso(pedidas))
    ruta = tmp_path / an.CARPETA / "validacion" / f"{FUENTE}.aprobacion.json"
    assert ruta.is_file()

    texto = acciones.aprobar_fuente(
        con, tmp_path, FUENTE, PERSONA,
        consultar=lambda aid: {"estado": "resuelta", "decision": "No aprobar"},
    )

    assert "No se aprobó" in texto
    assert val.estado(con, FUENTE)["estado"] == "revisada"
    assert not ruta.exists()


# ---------------------------------------------------------------------------
# f) Una validación nueva (versión 2) obliga a pedir otra vez
# ---------------------------------------------------------------------------


def test_version_nueva_vuelve_a_pedir(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)
    acciones.revisar_fuente(con, FUENTE, "claude", "Primera revisión.")
    pedidas = []
    pedir = _pedir_falso(pedidas)
    acciones.aprobar_fuente(con, tmp_path, FUENTE, PERSONA, pedir=pedir)
    assert len(pedidas) == 1

    acciones.validar_fuente(con, tmp_path, FUENTE)
    acciones.revisar_fuente(con, FUENTE, "claude", "Segunda revisión.")
    texto = acciones.aprobar_fuente(con, tmp_path, FUENTE, PERSONA, pedir=pedir)

    assert len(pedidas) == 2
    assert "Pedí tu aprobación" in texto
    ruta = tmp_path / an.CARPETA / "validacion" / f"{FUENTE}.aprobacion.json"
    assert json.loads(ruta.read_text(encoding="utf-8"))["version"] == 2


# ---------------------------------------------------------------------------
# g) La misma IA no puede aprobar lo que revisó
# ---------------------------------------------------------------------------


def test_la_misma_ia_no_aprueba(tmp_path):
    con = _con()
    _sembrar(con)
    acciones.validar_fuente(con, tmp_path, FUENTE)
    acciones.revisar_fuente(con, FUENTE, "claude", "Revisión de claude.")
    acciones.aprobar_fuente(con, tmp_path, FUENTE, "claude", pedir=lambda t, d, o: 1)

    with pytest.raises(ValueError):
        acciones.aprobar_fuente(
            con, tmp_path, FUENTE, "claude",
            consultar=lambda aid: {"estado": "resuelta", "decision": "Aprobar"},
        )

    assert val.estado(con, FUENTE)["estado"] == "revisada"


# ---------------------------------------------------------------------------
# h) Relacionar: grupos, fuente sin verificar y pregunta desconocida
# ---------------------------------------------------------------------------


def test_relacionar_grupos_y_errores():
    con = _con()
    _sembrar(con)
    _verificar_directo(con)

    texto = acciones.relacionar(con, FUENTE, "grupos", x="satisfaccion", y="sede")
    assert "n = " in texto
    assert "p" in texto
    assert "Avisos:" in texto
    assert "None" not in texto

    con_sin = _con()
    _sembrar(con_sin)
    with pytest.raises(ValueError):
        acciones.relacionar(con_sin, FUENTE, "grupos", x="satisfaccion", y="sede")

    with pytest.raises(ValueError) as error:
        acciones.relacionar(con, FUENTE, "causa", x="satisfaccion", y="sede")
    assert "depende" in str(error.value)

    with pytest.raises(ValueError):
        acciones.relacionar(con, FUENTE, "grupos", x="satisfaccion")


# ---------------------------------------------------------------------------
# i) Texto sin conclusión: ni «None» ni inventos
# ---------------------------------------------------------------------------


def test_texto_resultado_sin_conclusion():
    res = {
        "pregunta": "¿Los grupos califican distinto?",
        "prueba": "",
        "variables": ["satisfaccion", "sede"],
        "n": 0,
        "no_aplica": 0,
        "no_responde": 0,
        "desconocido": 0,
        "excluidas": 0,
        "estadistico": None,
        "p": None,
        "efecto": {"medida": None, "valor": None, "inferior": None, "superior": None, "palabra": None},
        "alcanza": False,
        "avisos": ["No alcanza para concluir: faltan datos."],
        "detalle": {},
    }

    texto = acciones.texto_resultado(res)

    assert "No alcanza para concluir" in texto
    assert "None" not in texto


# ---------------------------------------------------------------------------
# j) El servidor sigue importando
# ---------------------------------------------------------------------------


def test_servidor_mcp_importa():
    modulo = importlib.import_module("servidor_mcp")
    assert callable(modulo.analitica)


def test_texto_dice_que_grupo_se_compara_y_los_de_por_tema():
    res = {"pregunta": "¿Los grupos califican distinto?", "variables": ["satisfaccion", "sede"], "n": 40,
           "alcanza": True, "prueba": "mann_whitney", "p": 0.03,
           "efecto": {"medida": "prob_superioridad", "valor": 0.62, "inferior": 0.5, "superior": 0.74,
                      "palabra": "pequeño"},
           "avisos": [], "detalle": {"primero": "norte", "segundo": "sur",
                                     "mencionan": {"n": 12, "mediana": 2.0},
                                     "no_mencionan": {"n": 28, "mediana": 4.0}}}
    texto = acciones.texto_resultado(res)
    assert "«norte» contra «sur»" in texto
    assert "Mencionan el tema: n = 12, mediana = 2,00" in texto
    assert "None" not in texto
