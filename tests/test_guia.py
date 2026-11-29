import json
import shutil
import subprocess

import httpx
import pytest

from puente import guia


def _git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "pruebas@example.invalid")
    _git(repo, "config", "user.name", "Pruebas")
    return repo


def _archivo(repo, ruta, contenido):
    archivo = repo / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido, encoding="utf-8")


def _commit(repo):
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "prueba")


def _chat_registrado(llamadas, respuesta):
    def chat(prompt, modelo="", sistema="", formato_json=False, tiempo_max=600, pensar=None):
        llamadas.append(
            {
                "prompt": prompt,
                "modelo": modelo,
                "formato_json": formato_json,
                "tiempo_max": tiempo_max,
                "pensar": pensar,
            }
        )
        return respuesta

    return chat


def test_docstrings_y_modelo_una_llamada_y_nombres_inventados(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(
        repo,
        "documentado.py",
        '"""Archivo documentado."""\n\ndef documentada():\n    """Desde el código."""\n',
    )
    _archivo(
        repo,
        "faltante.py",
        'def con_doc():\n    """Conserva su docstring."""\n\ndef sin_doc():\n    pass\n',
    )
    _commit(repo)
    llamadas = []
    respuesta = (
        '{"archivo": "Resume el faltante", "simbolos": {'
        '"sin_doc": "Completa la función", "con_doc": "No debe pisarlo", '
        '"inventada": "No debe aparecer"}}'
    )
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))

    resultado = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert len(llamadas) == 1
    prefijo = (
        "Rellena esta plantilla JSON: para cada nombre, una línea en español (máximo 15 palabras) "
        "que diga qué hace, según el código de abajo. No cambies las claves ni agregues otras.\n"
        + json.dumps({"archivo": "", "simbolos": {"sin_doc": ""}}, ensure_ascii=False)
        + "\n\nRuta: faltante.py\nCódigo:\n"
    )
    assert llamadas[0]["prompt"].startswith(prefijo)
    assert llamadas[0]["pensar"] is False
    assert llamadas[0]["formato_json"] is True
    assert llamadas[0]["tiempo_max"] == 120
    assert "- documentada — Desde el código. — documentado.py:" in texto
    assert "- con_doc — Conserva su docstring. — faltante.py:" in texto
    assert "- sin_doc — Completa la función — faltante.py:" in texto
    assert " [m]" in texto
    assert "inventada" not in texto
    assert "No debe pisarlo" not in texto
    assert resultado["nuevas_del_modelo"] == 2


@pytest.mark.parametrize("respuesta", ["{json roto", ""])
def test_respuesta_rota_o_vacia_queda_sin_linea_y_cuenta_fallo(tmp_path, monkeypatch, respuesta):
    repo = _repo(tmp_path)
    _archivo(repo, "roto.py", "def sin_doc():\n    pass\n")
    _commit(repo)
    llamadas = []
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))

    resultado = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert len(llamadas) == 1
    assert resultado["fallos"] == 1
    assert "- roto.py — ? — roto.py" in texto
    assert "- sin_doc — ? — roto.py:" in texto


def test_cache_segunda_corrida_y_solo_archivo_cambiado(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", "def alfa():\n    pass\n")
    _archivo(repo, "b.py", "def beta():\n    pass\n")
    _commit(repo)
    llamadas = []

    def chat(prompt, **kwargs):
        llamadas.append(prompt)
        return (
            '{"archivo": "Descripción del modelo", "simbolos": {'
            '"alfa": "Hace alfa", "beta": "Hace beta"}}'
        )

    monkeypatch.setattr(guia.modelos, "ollama_chat", chat)
    guia.armar(repo)
    assert len(llamadas) == 2
    guia.armar(repo)
    assert len(llamadas) == 2

    _archivo(repo, "a.py", "def alfa():\n    return 1\n")
    guia.armar(repo)
    assert len(llamadas) == 3
    assert "Ruta: a.py" in llamadas[-1]


def test_cache_por_contenido_funciona_en_una_copia(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", "def alfa():\n    pass\n")
    _commit(repo)
    llamadas = []
    respuesta = '{"archivo": "Archivo alfa", "simbolos": {"alfa": "Hace alfa"}}'
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))
    primero = guia.armar(repo)

    copia = tmp_path / "copia"
    shutil.copytree(repo, copia)
    segundo = guia.armar(copia)

    assert len(llamadas) == 1
    assert segundo["entradas"] == primero["entradas"]
    assert segundo["del_modelo"] == primero["del_modelo"]
    assert (copia / ".neutron/guia/GUIA.md").read_text(encoding="utf-8") == (
        repo / ".neutron/guia/GUIA.md"
    ).read_text(encoding="utf-8")


def test_ollama_caido_escribe_docstrings_y_deja_de_llamar(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", '"""Módulo A."""\n\ndef alfa():\n    pass\n')
    _archivo(repo, "b.py", '"""Módulo B."""\n\ndef beta():\n    """Documentada."""\n')
    _commit(repo)
    llamadas = []

    def caido(*args, **kwargs):
        llamadas.append(args)
        raise httpx.ConnectError("Ollama caído")

    monkeypatch.setattr(guia.modelos, "ollama_chat", caido)
    resultado = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert len(llamadas) == 1
    assert resultado["fallos"] == 1
    assert "- a.py — Módulo A. — a.py" in texto
    assert "- beta — Documentada. — b.py:" in texto
    assert "- alfa — ? — a.py:" in texto


def test_orden_alfabetico_secciones_y_marca_modelo():
    entradas = [
        {"nombre": "zeta.py", "que": "Archivo", "donde": "zeta.py", "modelo": False},
        {"nombre": "Clase.Ábaco", "que": "Modelo", "donde": "z.py:2", "modelo": True},
        {"nombre": "beta", "que": "Código", "donde": "b.py:1", "modelo": False},
        {"nombre": "42cosa", "que": "", "donde": "x.html:4", "modelo": False},
    ]

    texto = guia._formatear(entradas, "abc123")

    assert texto.index("## #") < texto.index("## A") < texto.index("## B") < texto.index("## Z")
    assert texto.index("42cosa") < texto.index("Clase.Ábaco") < texto.index("beta") < texto.index("zeta.py")
    assert "- Clase.Ábaco — Modelo — z.py:2 [m]" in texto
    assert "- 42cosa — ? — x.html:4" in texto


def test_una_llave_en_docstring_no_llega_a_la_guia(tmp_path):
    repo = _repo(tmp_path)
    llave = "sk-" + "x" * 40
    _archivo(repo, "secreto.py", f'"""Módulo público."""\n\ndef oculta():\n    """{llave}"""\n')
    _commit(repo)

    guia.armar(repo, escribir=False)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert llave not in texto
    assert "sk-" not in texto
    assert "- secreto.py — Módulo público. — secreto.py" in texto


def test_buscar_combina_coseno_y_palabras_y_tiene_fallback(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "alfa.py", '"""Módulo alfa."""\n\ndef alfa():\n    """Hace alfa."""\n')
    _archivo(repo, "beta.py", '"""Módulo beta."""\n\ndef beta():\n    """Hace beta."""\n')
    _commit(repo)
    consultas = []

    def vectores_documentos(unidades, vencimiento):
        return [[1.0, 0.0] if "beta" not in u["documento"] else [0.9, 0.1] for u in unidades]

    def vectores(textos, modelo="", tiempo_max=300):
        consultas.extend(textos)
        return [[1.0, 0.0]]

    monkeypatch.setattr(guia.semantica, "_vectores_documentos", vectores_documentos)
    monkeypatch.setattr(guia.modelos, "ollama_vectores", vectores)
    monkeypatch.setitem(guia.CONFIG["ollama"], "peso_palabras", 0.03)
    resultado = guia.buscar(repo, "beta")

    assert consultas == ["task: code retrieval | query: beta"]
    assert resultado.splitlines()[0].startswith("- beta —")
    assert not (repo / ".neutron/guia/GUIA.md").exists()

    def caido(*args, **kwargs):
        raise httpx.ConnectError("Ollama caído")

    monkeypatch.setattr(guia.semantica, "_vectores_documentos", caido)
    monkeypatch.setattr(guia.modelos, "ollama_vectores", caido)
    solo_palabras = guia.buscar(repo, "beta")
    assert all("beta" in linea.casefold() for linea in solo_palabras.splitlines())
    assert guia.buscar(repo, "inexistente") == "Nada con «inexistente» en la guía: prueba con grep."


def test_sin_modelo_no_llama_aunque_falten_descripciones(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", "def alfa():\n    pass\n")
    _commit(repo)

    def prohibido(*args, **kwargs):
        raise AssertionError("No debía llamar al modelo")

    monkeypatch.setattr(guia.modelos, "ollama_chat", prohibido)
    resultado = guia.armar(repo, escribir=False)

    assert resultado["del_modelo"] == 0
    assert resultado["nuevas_del_modelo"] == 0
    assert "?" in (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")


def test_simbolos_en_lotes_de_seis_con_el_codigo_de_cada_lote(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    lineas = []
    for indice in range(30):
        if indice == 20:
            lineas.extend([""] * (399 - len(lineas)))
        lineas.extend([f"def funcion_{indice:02d}():", "    pass", ""])
    _archivo(repo, "muchas.py", "\n".join(lineas) + "\n")
    _commit(repo)
    llamadas = []

    def chat(prompt, **kwargs):
        plantilla = json.loads(prompt.splitlines()[1])
        nombres = list(plantilla["simbolos"])
        llamadas.append({"prompt": prompt, "nombres": nombres})
        return json.dumps({
            "archivo": "Archivo con muchas funciones",
            "simbolos": {nombre: f"Hace {nombre}" for nombre in nombres},
        })

    monkeypatch.setattr(guia.modelos, "ollama_chat", chat)
    resultado = guia.armar(repo)

    assert [len(llamada["nombres"]) for llamada in llamadas] == [6, 6, 6, 6, 6]
    primera = json.loads(llamadas[0]["prompt"].splitlines()[1])
    assert list(primera) == ["archivo", "simbolos"]
    assert all(list(json.loads(llamada["prompt"].splitlines()[1])) == ["simbolos"] for llamada in llamadas[1:])
    for llamada in llamadas:
        for nombre in llamada["nombres"]:
            assert f"# {nombre} (línea " in llamada["prompt"]
            assert f"def {nombre}():" in llamada["prompt"]
    especial = next(
        llamada for llamada in llamadas if "funcion_20" in llamada["nombres"]
    )
    assert "# funcion_20 (línea 400)" in especial["prompt"]
    assert "def funcion_20():" in especial["prompt"]
    assert resultado["nuevas_del_modelo"] == 31


def test_respuesta_escasa_reintenta_y_combina_sin_perder_lo_aceptado(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", "def alfa():\n    pass\n\ndef beta():\n    pass\n")
    _commit(repo)
    llamadas = []
    respuestas = iter([
        '{"archivo": "Primera descripción", "simbolos": {"alfa": "", "beta": ""}}',
        '{"archivo": "No debe reemplazar", "simbolos": {'
        '"alfa": "Hace alfa", "beta": "Hace beta"}}',
    ])

    def chat(prompt, **kwargs):
        llamadas.append(prompt)
        return next(respuestas)

    monkeypatch.setattr(guia.modelos, "ollama_chat", chat)
    resultado = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert len(llamadas) == 2
    assert llamadas[1].startswith("Describe en español…") or llamadas[1].startswith("Describe en español,")
    assert "Primera descripción" in texto
    assert "No debe reemplazar" not in texto
    assert "- alfa — Hace alfa — a.py:" in texto
    assert "- beta — Hace beta — a.py:" in texto
    assert resultado["nuevas_del_modelo"] == 3


def test_intentados_vacios_no_se_vuelven_a_pedir(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, "a.py", "def sin_doc():\n    pass\n")
    _commit(repo)
    llamadas = []
    respuesta = '{"archivo": "", "simbolos": {"sin_doc": ""}}'
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))

    primero = guia.armar(repo)
    assert len(llamadas) == 2
    segundo = guia.armar(repo)

    assert len(llamadas) == 2
    assert primero["nuevas_del_modelo"] == segundo["nuevas_del_modelo"] == 0
    assert "- sin_doc — ? — a.py:" in (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")


def test_lote_con_excepcion_se_reintenta_y_conserva_lotes_anteriores(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    lineas = ['"""Muchas funciones."""', ""]
    for indice in range(7):
        lineas.extend([f"def funcion_{indice:02d}():", "    pass", ""])
    _archivo(repo, "muchas.py", "\n".join(lineas))
    _commit(repo)
    llamadas = []

    def chat(prompt, **kwargs):
        nombres = list(json.loads(prompt.splitlines()[1])["simbolos"])
        llamadas.append(nombres)
        if len(llamadas) == 2:
            raise httpx.ConnectError("Ollama caído")
        return json.dumps({"simbolos": {nombre: f"Hace {nombre}" for nombre in nombres}})

    monkeypatch.setattr(guia.modelos, "ollama_chat", chat)
    primero = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert llamadas == [
        [f"funcion_{indice:02d}" for indice in range(6)],
        ["funcion_06"],
    ]
    assert primero["fallos"] == 1
    assert "- funcion_00 — Hace funcion_00 — muchas.py:" in texto
    assert "- funcion_06 — ? — muchas.py:" in texto

    guia.armar(repo)
    assert llamadas[-1] == ["funcion_06"]
    assert len(llamadas) == 3
    guia.armar(repo)
    assert len(llamadas) == 3
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")
    assert "- funcion_06 — Hace funcion_06 — muchas.py:" in texto


def test_archivo_vacio_no_pide_descripcion_al_modelo(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(repo, ".gitkeep", "")
    _commit(repo)
    llamadas = []
    respuesta = '{"archivo": "No debe pedirse", "simbolos": {}}'
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))

    guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert llamadas == []
    assert "- .gitkeep — ? — .gitkeep" in texto


def test_respuestas_que_repiten_nombre_se_descartan(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _archivo(
        repo,
        "vacio.py",
        'def sin_doc():\n    pass\n\ndef con_doc():\n    """Documentada."""\n',
    )
    _commit(repo)
    llamadas = []
    respuesta = '{"archivo": "VACÍO.PY", "simbolos": {"sin_doc": "SIN-DOC"}}'
    monkeypatch.setattr(guia.modelos, "ollama_chat", _chat_registrado(llamadas, respuesta))

    resultado = guia.armar(repo)
    texto = (repo / ".neutron/guia/GUIA.md").read_text(encoding="utf-8")

    assert len(llamadas) == 2
    assert llamadas[1]["prompt"].startswith("Describe en español,")
    assert resultado["nuevas_del_modelo"] == 0
    assert resultado["fallos"] == 0
    assert "- vacio.py — ? — vacio.py" in texto
    assert "- sin_doc — ? — vacio.py:" in texto
