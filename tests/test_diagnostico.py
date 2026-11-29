"""diagnostico.py: de una traza a una prueba que reproduce el error (tablero #136). El modelo local se reemplaza por
respuestas guionadas; la prueba sí se corre de verdad (en la jaula, con el Python de esta suite)."""

import json
import sys
import textwrap

import pytest

from puente import diagnostico as dg

CALC = textwrap.dedent("""\
    def promedio(numeros):
        total = sum(numeros)
        return total / len(numeros)


    def informe(datos):
        return f"Promedio: {promedio(datos)}"
""")


def _repo(tmp_path):
    repo = tmp_path / "proyecto"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "app" / "calc.py").write_text(CALC, encoding="utf-8")
    return repo


def _traza(repo):
    calc = repo / "app" / "calc.py"
    return textwrap.dedent(f"""\
        Traceback (most recent call last):
          File "{repo / 'main.py'}", line 3, in <module>
            print(informe([]))
          File "{calc}", line 7, in informe
            return f"Promedio: {{promedio(datos)}}"
          File "{calc}", line 3, in promedio
            return total / len(numeros)
                   ~~~~~~^~~~~~~~~~~~~~
        ZeroDivisionError: division by zero
    """)


PRUEBA_BUENA = "from app.calc import promedio\n\n\ndef test_reproduce_error():\n    promedio([])\n"
PRUEBA_MALA = "from app.calc import promedio\n\n\ndef test_reproduce_error():\n    assert promedio([2, 4]) == 9\n"


class _Modelo:
    """Responde en orden: pruebas y después la causa."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return json.dumps(self.respuestas.pop(0))


def test_leer_traza_python_node_y_rust(tmp_path):
    t = dg.leer_traza(_traza(_repo(tmp_path)))
    assert t["lenguaje"] == "python" and t["excepcion"] == "ZeroDivisionError" and t["mensaje"] == "division by zero"
    assert [m["linea"] for m in t["marcos"]] == [3, 7, 3] and t["marcos"][-1]["funcion"] == "promedio"
    js = dg.leer_traza("TypeError: Cannot read properties of undefined (reading 'x')\n"
                       "    at sumar (C:\\web\\src\\util.js:4:10)\n    at Object.<anonymous> (C:\\web\\main.js:2:1)\n")
    assert js["lenguaje"] == "node" and js["excepcion"] == "TypeError"
    assert js["marcos"][-1] == {"archivo": "C:\\web\\src\\util.js", "linea": 4, "funcion": "sumar", "codigo": ""}
    rs = dg.leer_traza("thread 'main' panicked at src/calc.rs:3:5:\nattempt to divide by zero\n")
    assert rs["lenguaje"] == "rust" and rs["marcos"][0]["archivo"] == "src/calc.rs"
    assert rs["mensaje"] == "attempt to divide by zero"
    assert dg.leer_traza("algo no funciona")["marcos"] == []


def test_ubicar_toma_el_marco_mas_profundo_del_proyecto(tmp_path):
    repo = _repo(tmp_path)
    traza = dg.leer_traza(_traza(repo) .replace(
        "ZeroDivisionError", '  File "C:\\Python312\\Lib\\site-packages\\x.py", line 1, in f\nZeroDivisionError', 1))
    u = dg.ubicar(repo, traza)
    assert u["archivo"] == "app/calc.py" and u["linea"] == 3 and u["funcion"]["nombre"] == "promedio"
    assert u["modulo"] == "app.calc" and ">     return total / len(numeros)" in u["fragmento"].replace("3>", ">")
    assert dg.ubicar(repo, dg.leer_traza('Traceback (most recent call last):\n  File "C:\\otro\\x.py", line 1, '
                                          'in f\nValueError: x\n')) is None


@pytest.mark.skipif(sys.platform != "win32", reason="la jaula es de Windows")
def test_reproduce_con_la_misma_excepcion_en_la_misma_linea(tmp_path):
    """El criterio del tablero: deja una prueba que falla por la misma excepción en la misma línea. El primer intento
    del «modelo» no reproduce (falla por otra cosa) y el segundo sí."""
    repo = _repo(tmp_path)
    modelo = _Modelo({"prueba": PRUEBA_MALA}, {"prueba": PRUEBA_BUENA},
                     {"causa": "Divide entre la cantidad de números y la lista llega vacía.",
                      "cita": "return total / len(numeros)"})
    d = dg.diagnosticar(repo, _traza(repo), modelo_chat=modelo, python=sys.executable)
    rep = d["reproduccion"]
    assert rep["reproducido"] and rep["intentos"] == 2, rep["salida"][-800:]
    assert "assert 3.0 == 9" in modelo.prompts[1] or "AssertionError" in modelo.prompts[1]  # supo qué salió mal
    assert d["causa"]["comprobada"] and d["causa"]["cita"] == "return total / len(numeros)"
    texto = dg.texto(d)
    assert texto.startswith("El error es ZeroDivisionError («division by zero») y salta en app/calc.py:3")
    assert "Lo reproduje" in texto
    encargo = dg.encargo_de_arreglo(d)
    assert "tests/test_reproduce_calc.py (nuevo)" in encargo and "promedio([])" in encargo


def test_no_reproducido_si_falla_en_otra_linea_o_al_recoger():
    traza = {"excepcion": "ZeroDivisionError"}
    ubic = {"archivo": "app/calc.py", "linea": 3}
    bien = "app\\calc.py:3: in promedio\n    return total / len(numeros)\nE   ZeroDivisionError: division by zero\n"
    assert dg.reproducido(bien, 1, traza, ubic)
    assert not dg.reproducido(bien.replace(":3:", ":7:"), 1, traza, ubic)
    assert not dg.reproducido(bien.replace("ZeroDivisionError", "TypeError"), 1, traza, ubic)
    assert not dg.reproducido(bien, 0, traza, ubic)
    assert not dg.reproducido("ERROR collecting test_x.py\n" + bien, 2, traza, ubic)


def test_causa_sin_cita_en_el_codigo_se_descarta(tmp_path):
    repo = _repo(tmp_path)
    traza = dg.leer_traza(_traza(repo))
    ubic = dg.ubicar(repo, traza)
    c = dg.causa(traza, ubic, modelo_chat=_Modelo({"causa": "La base de datos está caída.",
                                                   "cita": "db.conectar(servidor)"}))
    assert not c["comprobada"] and c["causa"] == "" and "no está en el código" in c["motivo"]


def test_sin_venv_lo_dice_y_otros_lenguajes_no_se_reproducen(tmp_path):
    repo = _repo(tmp_path)
    modelo = _Modelo({"causa": "x", "cita": "return total / len(numeros)"})
    d = dg.diagnosticar(repo, _traza(repo), modelo_chat=modelo)
    assert not d["reproduccion"]["reproducido"] and ".venv" in d["reproduccion"]["motivo"]
    assert dg.encargo_de_arreglo(d) == ""
    (repo / "src").mkdir()
    (repo / "src" / "util.js").write_text("function sumar(a) {\n  return a.x + 1;\n}\n", encoding="utf-8")
    js = f"TypeError: Cannot read properties of undefined\n    at sumar ({repo / 'src' / 'util.js'}:2:12)\n"
    d = dg.diagnosticar(repo, js, modelo_chat=_Modelo({"causa": "a llega sin valor.", "cita": "return a.x + 1;"}))
    assert d["ubicacion"]["archivo"] == "src/util.js" and d["reproduccion"] is None
    assert "solo lo hago en Python" in dg.texto(d) and d["causa"]["comprobada"]


def test_sin_raises_deja_el_cuerpo():
    codigo = ("import pytest\nfrom app.calc import promedio\n\n\ndef test_reproduce_error():\n"
              "    with pytest.raises(ZeroDivisionError):\n        promedio([])\n")
    limpio = dg.sin_raises(codigo)
    assert "raises" not in limpio and "    promedio([])" in limpio
    assert dg.sin_raises("def test_x():\n    assert 1\n") == "def test_x():\n    assert 1\n"
