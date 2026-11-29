"""La «definición de terminado»: cada criterio contra el diff, con la cita comprobada (2026-11-12)."""

import json

from puente import terminado

ESPECIFICACION = """\
CRITERIOS (pruebas en tests/test_x.py, sin red ni datos reales)
a) parsear("x==1") → ("x", "1")
b) Un archivo vacío → lista vacía
VERIFICACIÓN: .venv\\Scripts\\python.exe -m pytest -q tests/test_x.py
"""

DIFF = """diff --git a/puente/x.py b/puente/x.py
+def sumar(a, b):
+    return a + b
+print(sumar(1, 2))
"""


def _falso(por_criterio):
    """Un modelo_chat de mentira: responde según el criterio que viene en el prompt."""
    llamadas = []

    def chat(prompt):
        llamadas.append(prompt)
        for clave, respuesta in por_criterio.items():
            if clave in prompt:
                if isinstance(respuesta, BaseException):
                    raise respuesta
                return respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False)
        return '{"cumple": "no_se", "cita": "", "por_que": "no lo sé"}'

    chat.llamadas = llamadas
    return chat


def test_a_criterios_del_ejemplo_vinetas_y_sin_seccion():
    assert terminado.criterios(ESPECIFICACION) == ['parsear("x==1") → ("x", "1")', "Un archivo vacío → lista vacía"]
    assert terminado.criterios("CRITERIOS\n- uno\n1. dos\n2) tres\n* cuatro\n") == ["uno", "dos", "tres", "cuatro"]
    assert terminado.criterios("esto no trae la sección") == []


def test_b_si_con_cita_real_cumple_inventada_sin_evidencia_y_no_no_cumple():
    espec = "CRITERIOS\nleer el archivo\narchivo vacío\nsin red\n"
    chat = _falso({
        "leer el archivo": {"cumple": "si", "cita": "return a + b", "por_que": "está en el diff"},
        "archivo vacío": {"cumple": "si", "cita": "resta los dos valores y devuelve el total", "por_que": "según el diff"},
        # Un «no» con cita que sí sale del diff es «no cumple»; el «no» sin cita (que es una duda) va en test_j.
        "sin red": {"cumple": "no", "cita": "return a + b", "por_que": "eso no es lo que pide el criterio"},
    })
    r = terminado.evaluar(espec, DIFF, modelo_chat=chat)
    assert [f["veredicto"] for f in r["criterios"]] == ["cumple", "sin_evidencia", "no_cumple"]
    assert r["cumplidos"] == 1 and r["total"] == 3


def test_c_modelo_que_falla_o_no_da_json_es_sin_evaluar():
    espec = "CRITERIOS\nleer el archivo\narchivo vacío\n"
    chat = _falso({"leer el archivo": RuntimeError("sin Ollama"), "archivo vacío": "no es json"})
    r = terminado.evaluar(espec, DIFF, modelo_chat=chat)
    assert [f["veredicto"] for f in r["criterios"]] == ["sin_evaluar", "sin_evaluar"]
    assert "RuntimeError" in r["criterios"][0]["por_que"]     # dice por qué, sin inventar un veredicto


def test_d_una_llamada_por_criterio_y_el_diff_llega_recortado_entre_marcas():
    espec = "CRITERIOS\nprimero\n- segundo\n"
    largo = "principio-del-diff\n" + "x" * 20000 + "\nFINAL_QUE_NO_CABE"
    chat = _falso({"primero": {"cumple": "no_se", "cita": "", "por_que": "?"},
                   "segundo": {"cumple": "no_se", "cita": "", "por_que": "?"}})
    terminado.evaluar(espec, largo, "salida de pruebas", modelo_chat=chat)
    assert len(chat.llamadas) == 2                          # una pregunta por criterio
    for prompt in chat.llamadas:
        assert len(prompt) <= 12000
        assert "<<<" in prompt and ">>>" in prompt
        assert "principio-del-diff" in prompt
        assert "FINAL_QUE_NO_CABE" not in prompt            # el diff de 20000 se recortó
    assert "segundo" in chat.llamadas[1]


def test_e_resumen_y_texto():
    espec = "CRITERIOS\nprimero\nsegundo\nVERIFICACIÓN: pytest -q\n"
    chat = _falso({
        "primero": {"cumple": "si", "cita": "return a + b", "por_que": "está en el diff"},
        "segundo": {"cumple": "si", "cita": "inventado y falsísimo", "por_que": "me lo inventé"},
    })
    r = terminado.evaluar(espec, DIFF, modelo_chat=chat)
    assert "1 de 2" in r["resumen"]
    lineas = terminado.texto(r).splitlines()
    assert len(lineas) == 2
    assert lineas[0].startswith("✓") and lineas[1].startswith("?")


def test_f_el_conteo_de_pruebas_no_es_evidencia_de_un_comportamiento():
    """Tablero #94 (c): en vivo aceptó «2 passed» como prueba de un criterio de comportamiento."""
    espec = "CRITERIOS\nun archivo vacío devuelve lista vacía\nlas pruebas de tests/test_x.py pasan\n"
    salida = "..\n2 passed in 0.31s\n"
    chat = _falso({
        "archivo vacío": {"cumple": "si", "cita": "2 passed in 0.31s", "por_que": "pasan"},
        "las pruebas": {"cumple": "si", "cita": "2 passed in 0.31s", "por_que": "pasan"},
    })
    r = terminado.evaluar(espec, DIFF, salida, modelo_chat=chat)
    assert [f["veredicto"] for f in r["criterios"]] == ["sin_evidencia", "cumple"]
    assert "conteo" in r["criterios"][0]["por_que"]
    assert terminado._solo_conteo("==== 3 passed, 1 skipped in 2.10s ====")
    assert not terminado._solo_conteo("2 passed porque return [] cuando no hay líneas")


def test_g_un_criterio_largo_en_varias_lineas_es_uno_solo():
    """En vivo (tarea 236): 4 criterios con líneas de continuación con sangría se contaron como 7."""
    espec = "CRITERIOS\na) recomendar(32, 4, [x,\n   y]) marca instalado\nb) texto() contiene «✓»\n   y «↓»\n"
    assert terminado.criterios(espec) == ["recomendar(32, 4, [x, y]) marca instalado", "texto() contiene «✓» y «↓»"]


def _largo() -> str:
    """Un diff de más de 8000 caracteres: ruido, y al final el hunk de tests/test_x.py que importa."""
    relleno = "".join(f"+    xxxx = 'relleno numero {n} que no tiene nada que ver'\n" for n in range(155))
    return (
        "diff --git a/puente/x.py b/puente/x.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/puente/x.py\n"
        "+++ b/puente/x.py\n"
        "@@ -1,3 +1,4 @@\n"
        " def sumar(a, b):\n"
        "-    return a - b\n"
        "+    return a + b\n"
        + relleno +
        "diff --git a/tests/test_x.py b/tests/test_x.py\n"
        "index 3333333..4444444 100644\n"
        "--- a/tests/test_x.py\n"
        "+++ b/tests/test_x.py\n"
        "@@ -20,2 +20,4 @@\n"
        " def test_otra():\n"
        "+    assert sumar(1, 2) == 3\n"
        "@@ -40,2 +44,5 @@\n"
        "+def test_hace_min():\n"
        "+    assert hace_min() == 25\n"
    )


def test_h_el_criterio_ve_el_hunk_que_le_importa_aunque_el_diff_sea_largo():
    """Tarea 237: el diff se cortaba por el principio y el hunk que probaba el criterio quedaba fuera."""
    largo = _largo()
    assert len(largo) > terminado.DIFF_MAX
    espec = "CRITERIOS\n`_hace_min` devuelve 25\n"
    chat = _falso({"hace_min": {"cumple": "no_se", "cita": "", "por_que": "?"}})
    terminado.evaluar(espec, largo, modelo_chat=chat)
    prompt = chat.llamadas[0]
    assert "def test_hace_min" in prompt            # el hunk del final del diff llega al modelo
    assert len(prompt) <= 12000


def test_i_relevante_deja_el_corto_tal_cual_y_en_el_largo_respeta_el_tope_y_el_orden():
    corto = "diff --git a/x.py b/x.py\n@@ -1 +1 @@\n-a\n+b\n"
    assert terminado._relevante(corto, "cualquier cosa") == corto
    largo = _largo()
    r = terminado._relevante(largo, "`_hace_min` devuelve 25")
    assert 0 < len(r) <= terminado.DIFF_MAX
    assert "def test_hace_min" in r
    dentro = [r.index(t) for t in terminado._trozos(largo) if len(t.strip()) > 1 and t in r]
    assert dentro == sorted(dentro)                    # los trozos salen en su orden original


def test_j_un_no_sin_cita_es_no_se_y_con_la_cita_en_el_diff_es_no_cumple():
    espec = "CRITERIOS\nsumar no resta\nsumar imprime el total\n"
    chat = _falso({
        "sumar no resta": {"cumple": "no", "cita": "", "por_que": "no aparece"},
        "sumar imprime": {"cumple": "no", "cita": "return a + b", "por_que": "no imprime nada"},
    })
    r = terminado.evaluar(espec, DIFF, modelo_chat=chat)
    assert [f["veredicto"] for f in r["criterios"]] == ["no_se", "no_cumple"]
    assert r["criterios"][0]["por_que"].endswith("(sin una cita no se puede afirmar que no cumple)")


def test_k_una_cita_al_final_de_un_diff_largo_cuenta_como_evidencia():
    largo = _largo()
    assert largo.index("assert hace_min() == 25") > terminado.DIFF_MAX
    espec = "CRITERIOS\n`_hace_min` devuelve 25\n"
    chat = _falso({"hace_min": {"cumple": "si", "cita": "assert hace_min() == 25", "por_que": "está en el diff"}})
    r = terminado.evaluar(espec, largo, modelo_chat=chat)
    assert r["criterios"][0]["veredicto"] == "cumple"
