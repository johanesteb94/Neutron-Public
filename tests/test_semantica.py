from pathlib import Path

import httpx
import pytest

from puente import modelos, paquete, semantica


ARCHIVOS = ["modulo.py", "otro.py", "tests/test_modulo.py"]


@pytest.fixture(autouse=True)
def cache_temporal(tmp_path, monkeypatch):
    monkeypatch.setattr(semantica, "CACHE", tmp_path / "vectores")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "tests").mkdir()
    (tmp_path / "modulo.py").write_text(
        "def pintar_boton():\n    \"\"\"Pinta el botón principal.\"\"\"\n    return cambiar_color()\n\n\n"
        "def cambiar_color():\n    \"\"\"Cambia el color.\"\"\"\n    return 1\n\n\n"
        "def registrar():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "otro.py").write_text("def auxiliar():\n    return 3\n", encoding="utf-8")
    (tmp_path / "tests/test_modulo.py").write_text(
        "from modulo import cambiar_color\n\n\ndef test_cambiar_color():\n    assert cambiar_color() == 1\n",
        encoding="utf-8",
    )
    return tmp_path


def _vectores_falsos(llamadas=None):
    def vectores(textos, **kwargs):
        if llamadas is not None:
            llamadas.append(list(textos))
        return [[1.0, 0.0] for _ in textos]
    return vectores


def _candidatos():
    return [{"ruta": "modulo.py", "nombre": nombre, "resumen": f"Resumen de {nombre}"}
            for nombre in ("alfa", "beta", "gamma", "delta")]


def test_pedido_vago_arma_paquete_con_los_elegidos(repo, monkeypatch):
    llamadas = []
    lectura = {}
    monkeypatch.setitem(paquete.CONFIG["ollama"], "paquete_semantico", True)
    monkeypatch.setattr(modelos, "ollama_vectores", _vectores_falsos(llamadas))

    def chat(prompt, **kwargs):
        lectura.update(kwargs)
        return '{"elegidos": [2]}'

    monkeypatch.setattr(modelos, "ollama_chat", chat)

    resultado = paquete.para_tarea(repo, "Cambiar el color del botón de la pestaña Tablero", ARCHIVOS)

    assert semantica.ENCABEZADO in resultado
    assert "PRINCIPAL modulo.py:6 cambiar_color · Cambia el color." in resultado
    assert "LLAMAN A cambiar_color: modulo.py:1 pintar_boton" in resultado
    assert "PRUEBAS: tests/test_modulo.py" in resultado
    assert lectura["pensar"] is False
    assert lectura["formato_json"] is True
    assert llamadas[0] == ["task: code retrieval | query: Cambiar el color del botón de la pestaña Tablero"]


@pytest.mark.parametrize("respuesta, esperado", [
    ('{"elegidos": [2]}', "beta"),
    ('{"elegidos": ["3"]}', "gamma"),
    ('{"elegidos": ["modulo.py:beta"]}', "beta"),
    ('{"elegidos": ["modulo.py:beta — texto adicional"]}', "beta"),
    ('{"elegidos": ["modulo.py"]}', "alfa"),
])
def test_lector_acepta_numeros_y_nombres(monkeypatch, respuesta, esperado):
    monkeypatch.setattr(modelos, "ollama_chat", lambda *args, **kwargs: respuesta)

    elegidos = semantica.elegir("pedido", _candidatos())

    assert [c["nombre"] for c in elegidos] == [esperado]


def test_lector_descarta_inventados_y_usa_ranking_si_no_queda_ninguno(monkeypatch):
    monkeypatch.setattr(modelos, "ollama_chat",
                        lambda *args, **kwargs: '{"elegidos": ["inventado.py:no_existe", 2]}')
    assert [c["nombre"] for c in semantica.elegir("pedido", _candidatos())] == ["beta"]

    monkeypatch.setattr(modelos, "ollama_chat",
                        lambda *args, **kwargs: '{"elegidos": ["inventado.py:no_existe"]}')
    assert [c["nombre"] for c in semantica.elegir("pedido", _candidatos())] == ["alfa", "beta", "gamma"]


def test_ollama_caido_devuelve_vacio(repo, monkeypatch):
    def caido(*args, **kwargs):
        raise httpx.ConnectError("Ollama no está disponible")

    monkeypatch.setattr(modelos, "ollama_vectores", caido)

    assert semantica.para_pedido(repo, "pedido vago", ARCHIVOS) == ""


def test_cache_reutiliza_documentos_y_solo_reindexa_el_archivo_cambiado(repo, monkeypatch):
    llamadas = []
    monkeypatch.setattr(modelos, "ollama_vectores", _vectores_falsos(llamadas))

    semantica.candidatos(repo, "pedido", ARCHIVOS)
    assert any(texto.startswith("title: modulo.py") for lote in llamadas for texto in lote)

    llamadas.clear()
    semantica.candidatos(repo, "pedido", ARCHIVOS)
    assert not any(texto.startswith("title:") for lote in llamadas for texto in lote)
    assert len(llamadas) == 1  # solo la consulta

    llamadas.clear()
    (repo / "modulo.py").write_text(
        (repo / "modulo.py").read_text(encoding="utf-8") + "\n\ndef nuevo():\n    return 4\n",
        encoding="utf-8",
    )
    semantica.candidatos(repo, "pedido", ARCHIVOS)
    documentos = [texto for lote in llamadas for texto in lote if texto.startswith("title:")]
    assert documentos
    assert all(texto.startswith("title: modulo.py") for texto in documentos)


def test_con_vectores_empatados_gana_el_que_tiene_las_palabras_del_pedido(repo, monkeypatch):
    monkeypatch.setattr(modelos, "ollama_vectores", _vectores_falsos())

    encontrados = semantica.candidatos(repo, "la función auxiliar", ARCHIVOS)

    assert encontrados[0]["nombre"] == "auxiliar"  # sin el bono iría de último: empate y otro.py va después


def test_cache_danada_se_rehace(repo, monkeypatch):
    llamadas = []
    monkeypatch.setattr(modelos, "ollama_vectores", _vectores_falsos(llamadas))
    semantica.CACHE.mkdir(parents=True)
    semantica._archivo_cache(semantica.config.CONFIG["ollama"]["modelo_vectores"]).write_text("{roto", encoding="utf-8")

    assert semantica.candidatos(repo, "pedido", ARCHIVOS)
    assert any(texto.startswith("title:") for lote in llamadas for texto in lote)


@pytest.mark.parametrize("pedido", ["Revisa pintar_boton", "Revisa `registrar`"])
def test_simbolo_citado_conserva_salida_y_no_llama_a_ollama(repo, monkeypatch, pedido):
    def prohibido(*args, **kwargs):
        pytest.fail("un símbolo citado no debe usar Ollama")

    monkeypatch.setitem(paquete.CONFIG["ollama"], "paquete_semantico", True)
    monkeypatch.setattr(modelos, "ollama_vectores", prohibido)
    monkeypatch.setattr(modelos, "ollama_chat", prohibido)

    assert paquete.para_tarea(repo, pedido, ARCHIVOS) == paquete.seleccionar(repo, pedido, ARCHIVOS)


def test_opcion_apagada_no_llama_a_ollama(repo, monkeypatch):
    def prohibido(*args, **kwargs):
        pytest.fail("la opción apagada no debe usar Ollama")

    monkeypatch.setitem(paquete.CONFIG["ollama"], "paquete_semantico", False)
    monkeypatch.setattr(modelos, "ollama_vectores", prohibido)
    monkeypatch.setattr(modelos, "ollama_chat", prohibido)

    assert paquete.para_tarea(repo, "pedido vago", ARCHIVOS) == ""


def test_trozo_html_usa_el_formato_del_paquete(tmp_path, monkeypatch):
    (tmp_path / "vista.html").write_text("\n".join(f"<p>{i}</p>" for i in range(45)), encoding="utf-8")
    monkeypatch.setattr(modelos, "ollama_vectores", _vectores_falsos())
    monkeypatch.setattr(modelos, "ollama_chat", lambda *args, **kwargs: '{"elegidos": [1]}')

    resultado = semantica.para_pedido(tmp_path, "cambiar el panel", ["vista.html"])

    assert "PRINCIPAL vista.html:1 trozo HTML (líneas 1-40)" in resultado


def test_pensar_se_envia_solo_cuando_se_pide(monkeypatch):
    cuerpos = []

    class Respuesta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "respuesta"}}

    def post(url, json, timeout):
        cuerpos.append(json)
        return Respuesta()

    monkeypatch.setattr(modelos.httpx, "post", post)

    modelos.ollama_chat("pedido", pensar=False)
    modelos.ollama_chat("pedido")

    assert cuerpos[0]["think"] is False
    assert "think" not in cuerpos[1]


def test_vectores_usa_lotes_de_32_y_conserva_el_orden(monkeypatch):
    cuerpos = []

    class Respuesta:
        def __init__(self, cantidad):
            self.cantidad = cantidad

        def raise_for_status(self):
            pass

        def json(self):
            return {"embeddings": [[float(i)] for i in range(self.cantidad)]}

    def post(url, json, timeout):
        cuerpos.append(json)
        return Respuesta(len(json["input"]))

    monkeypatch.setattr(modelos.httpx, "post", post)

    vectores = modelos.ollama_vectores([str(i) for i in range(33)])

    assert [len(c["input"]) for c in cuerpos] == [32, 1]
    assert all(c["truncate"] is True for c in cuerpos)
    assert all(c["model"] == modelos.CONFIG["ollama"]["modelo_vectores"] for c in cuerpos)
    assert len(vectores) == 33
    assert vectores[-1] == [0.0]
