"""Tests para puente/plan.py: esquema, carga y verificación determinista del plan
de Neutron v2 (DISENO_NEUTRON_V2.md, sección 5.2)."""

import json

import pytest

from puente import plan


def _paso(id=1, **cambios):
    """Un paso válido, con los cambios que pida el test."""
    paso = {
        "id": id,
        "objetivo": "Crear el archivo principal.",
        "archivos": ["src/main.py"],
        "criterios": ["el archivo existe", "compila sin errores"],
        "comprobacion": "python -m pytest",
    }
    paso.update(cambios)
    return paso


def _plan(**cambios):
    """Un plan válido de un paso, con los cambios que pida el test."""
    p = {"objetivo": "Crear la página de inicio.", "pasos": [_paso()]}
    p.update(cambios)
    return p


def _unir(errores):
    """Los errores en un solo texto, para buscar una frase con `in`."""
    return "\n".join(errores)


# ---- Planes válidos -------------------------------------------------------------

def test_plan_minimo_es_valido(tmp_path):
    assert plan.validar(_plan(), str(tmp_path)) == []


def test_plan_varios_pasos_es_valido(tmp_path):
    p = _plan(pasos=[_paso(1), _paso(2, objetivo="Probar la página.")])
    assert plan.validar(p, str(tmp_path)) == []


def test_plan_con_buscar_es_valido(tmp_path):
    (tmp_path / "nota.txt").write_text("hola mundo", encoding="utf-8")
    p = _plan(pasos=[_paso(archivos=["nota.txt"], buscar="hola", reemplazar="chau")])
    assert plan.validar(p, str(tmp_path)) == []


def test_plan_con_obligatorios_es_valido(tmp_path):
    p = _plan(pasos=[_paso(criterios=["el juego abre sin errores al cargar"])])
    assert plan.validar(p, str(tmp_path), obligatorios=("el juego abre sin errores",)) == []


def test_plan_varios_archivos_es_valido(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x", encoding="utf-8")
    (tmp_path / "src" / "utils.py").write_text("y", encoding="utf-8")
    p = _plan(pasos=[_paso(archivos=["src/main.py", "src/utils.py"])])
    assert plan.validar(p, str(tmp_path)) == []


# ---- Estructura (regla 1) -------------------------------------------------------

def test_rechaza_plan_que_no_es_dict(tmp_path):
    assert any("objeto" in e for e in plan.validar(["no", "es", "dict"], str(tmp_path)))


def test_rechaza_objetivo_vacio(tmp_path):
    assert any("objetivo del plan" in e for e in plan.validar(_plan(objetivo="   "), str(tmp_path)))


def test_rechaza_plan_sin_pasos(tmp_path):
    assert any("entre 1 y" in e for e in plan.validar(_plan(pasos=[]), str(tmp_path)))


def test_rechaza_demasiados_pasos(tmp_path):
    p = _plan(pasos=[_paso(i) for i in range(1, 10)])
    assert any("entre 1 y 8" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_ids_desordenados(tmp_path):
    p = _plan(pasos=[_paso(1), _paso(3), _paso(2)])
    assert any("orden" in e for e in plan.validar(p, str(tmp_path)))


# ---- Archivos (regla 2) ---------------------------------------------------------

def test_rechaza_ruta_con_puntos(tmp_path):
    p = _plan(pasos=[_paso(archivos=["../fuera.py"])])
    assert any("se sale de la carpeta" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_ruta_absoluta(tmp_path):
    p = _plan(pasos=[_paso(archivos=["C:\\cosas\\x.py"])])
    assert any("absoluta" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_archivo_env(tmp_path):
    p = _plan(pasos=[_paso(archivos=[".env"])])
    assert any(".env" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_dentro_de_venv(tmp_path):
    p = _plan(pasos=[_paso(archivos=[".venv/scripts/x.py"])])
    assert any(".venv" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_demasiados_archivos(tmp_path):
    p = _plan(pasos=[_paso(archivos=[f"a{i}.py" for i in range(6)])])
    assert any("demasiados archivos" in e for e in plan.validar(p, str(tmp_path)))


# ---- Pasos compuestos y pendientes (regla 3) ------------------------------------

def test_rechaza_paso_compuesto(tmp_path):
    p = _plan(pasos=[_paso(objetivo="Crear la página y luego el menú.")])
    assert any("compuesto" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_tbd(tmp_path):
    p = _plan(pasos=[_paso(criterios=["TBD: decidir los colores"])])
    assert any("pendiente" in e and "TBD" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_por_definir(tmp_path):
    p = _plan(objetivo="Hacer la página, aún por definir.")
    assert any("pendiente" in e for e in plan.validar(p, str(tmp_path)))


# ---- Criterios y comprobación (regla 4) -----------------------------------------

def test_rechaza_paso_sin_criterios(tmp_path):
    p = _plan(pasos=[_paso(criterios=[])])
    assert any("al menos un criterio" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_paso_sin_comprobacion(tmp_path):
    p = _plan(pasos=[_paso(comprobacion="  ")])
    assert any("comprobación" in e for e in plan.validar(p, str(tmp_path)))


# ---- Criterios obligatorios (regla 5) -------------------------------------------

def test_rechaza_criterio_obligatorio_quitado(tmp_path):
    errores = plan.validar(_plan(), str(tmp_path), obligatorios=("que el juego abra",))
    assert any("falta el criterio obligatorio" in e for e in errores)


# ---- Texto a buscar (regla 6) ---------------------------------------------------

def test_rechaza_buscar_que_no_aparece(tmp_path):
    (tmp_path / "nota.txt").write_text("hola mundo", encoding="utf-8")
    p = _plan(pasos=[_paso(archivos=["nota.txt"], buscar="adios", reemplazar="chau")])
    assert any("0 veces" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_buscar_que_aparece_dos_veces(tmp_path):
    (tmp_path / "nota.txt").write_text("hola mundo hola", encoding="utf-8")
    p = _plan(pasos=[_paso(archivos=["nota.txt"], buscar="hola", reemplazar="chau")])
    assert any("2 veces" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_buscar_sin_reemplazar(tmp_path):
    p = _plan(pasos=[_paso(buscar="hola")])
    assert any("reemplazar" in e for e in plan.validar(p, str(tmp_path)))


def test_rechaza_buscar_con_varios_archivos(tmp_path):
    (tmp_path / "a.txt").write_text("hola", encoding="utf-8")
    (tmp_path / "b.txt").write_text("hola", encoding="utf-8")
    p = _plan(pasos=[_paso(archivos=["a.txt", "b.txt"], buscar="hola", reemplazar="chau")])
    assert any("único archivo" in e for e in plan.validar(p, str(tmp_path)))


# ---- cargar y esquema -----------------------------------------------------------

def test_cargar_bloque_json():
    texto = 'Aquí va el plan:\n```json\n{"objetivo": "X", "pasos": []}\n```'
    assert plan.cargar(texto) == {"objetivo": "X", "pasos": []}


def test_cargar_con_texto_alrededor():
    texto = 'Perfecto, aquí tienes el plan {"objetivo": "X", "pasos": [{"id": 1}]}. Saludos.'
    assert plan.cargar(texto)["objetivo"] == "X"


def test_cargar_sin_json_lanza_error():
    with pytest.raises(ValueError, match="No se encontró"):
        plan.cargar("Aquí no hay ningún objeto JSON.")


def test_esquema_es_json_serializable():
    datos = json.loads(json.dumps(plan.esquema()))
    assert datos["type"] == "object"
    assert datos["$schema"].endswith("draft/2020-12/schema")
