"""continuar.py: un solo punto de partida por niveles (dónde quedó, el tema y el código conectado), con tope."""

import subprocess

import pytest

from puente import continuar, registro


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "directorio").mkdir(parents=True)
    (r / "tests").mkdir()
    (r / "directorio" / "PROYECTO.md").write_text("# p\n\n> Una app de facturas para una tienda.\n", encoding="utf-8")
    (r / "facturas.py").write_text(
        'import impuestos\n\n\ndef calcular_total(items):\n    """El total de una factura con impuestos."""\n'
        "    return impuestos.sumar_iva(sum(items))\n", encoding="utf-8")
    (r / "impuestos.py").write_text('def sumar_iva(valor):\n    """Suma el IVA."""\n    return valor * 1.19\n',
                                    encoding="utf-8")
    (r / "tests" / "test_facturas.py").write_text(
        "import facturas\n\n\ndef test_total():\n    assert facturas.calcular_total([100]) == 119\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "."]):
        subprocess.run(["git", "-C", str(r), *args], check=True, capture_output=True)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(continuar, "_memorias", lambda proyecto: [])
    monkeypatch.setattr(continuar, "_tablero", lambda proyecto: "")
    monkeypatch.setattr(continuar, "_guia", lambda repo, tema: [])  # sin Ollama en las pruebas
    return r


def test_sin_tema_dice_que_es_y_donde_quedo(repo):
    con = registro.conectar()
    registro.nueva_tarea(con, proyecto="tienda", tipo="codigo", titulo="Agregar descuentos", ejecutor="opencode",
                         modelo="go/deepseek-v4-pro", estado="por_revisar")
    texto = continuar.paquete("tienda", repo)
    assert texto.startswith("CONTINUAR · tienda")
    assert "Una app de facturas para una tienda." in texto
    assert "ESPERA #1 «Agregar descuentos» · por_revisar" in texto
    assert "PARA PROFUNDIZAR" in texto and "entregar_a_claude" in texto


def test_con_tema_trae_el_codigo_conectado_y_sus_pruebas(repo):
    texto = continuar.paquete("tienda", repo, "calcular el total de la factura")
    assert "PRINCIPAL facturas.py:4 calcular_total" in texto
    assert "LLAMA calcular_total: impuestos.py:1 sumar_iva" in texto
    assert "PRUEBAS: tests/test_facturas.py" in texto


def test_una_pieza_que_falla_no_tumba_las_demas(repo, monkeypatch):
    def rota(proyecto):
        raise RuntimeError("sin registro")
    monkeypatch.setattr(continuar, "_tareas", rota)
    texto = continuar.paquete("tienda", repo, "calcular total")
    assert "(tareas: no disponible, RuntimeError)" in texto and "PRINCIPAL facturas.py:4" in texto


def test_respeta_el_tope_y_el_tema_va_primero(repo):
    con = registro.conectar()
    for i in range(30):
        registro.nueva_tarea(con, proyecto="tienda", tipo="codigo", titulo=f"Tarea larga número {i} " * 3,
                             ejecutor="opencode", estado="por_revisar")
    texto = continuar.paquete("tienda", repo, "calcular total", tope=1500)
    assert len(texto) <= 1500 + 400  # el pie siempre va
    assert texto.index("PRINCIPAL facturas.py") < texto.find("DÓNDE QUEDÓ") or "DÓNDE QUEDÓ" not in texto


def test_neutron_se_busca_con_sus_tres_nombres():
    assert continuar._nombres("neutron-dev") == ["neutron", "neutron-dev", "orquestador"]
    assert continuar._nombres("tienda") == ["tienda"]
