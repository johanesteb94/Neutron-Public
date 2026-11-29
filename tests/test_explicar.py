"""Pruebas de puente/explicar.py sin Ollama ni red: el modelo y el registro se simulan."""

from puente import explicar, modelos, registro

DIFF_COMPLETO = """\
diff --git a/nuevo.py b/nuevo.py
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/nuevo.py
@@ -0,0 +1,3 @@
+import os
+OPENAI_API_KEY = "sk-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
+print(OPENAI_API_KEY)
diff --git a/viejo.py b/viejo.py
deleted file mode 100644
index 2222222..0000000
--- a/viejo.py
+++ /dev/null
@@ -1,2 +0,0 @@
-print("adiós")
-print("fin")
diff --git a/requirements.txt b/requirements.txt
index 3333333..4444444
--- a/requirements.txt
+++ b/requirements.txt
@@ -1,2 +1,3 @@
 flask==2.0
+requests==2.31.0
 numpy==1.26
"""


def _parchear(monkeypatch, diff):
    """Simula el registro (sin tocar la base real) y deja el modelo sin configurar."""
    monkeypatch.setattr(registro, "conectar", lambda: object())
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {
        "diff": diff, "directorio": "", "base": "", "rama": "rama", "titulo": "prueba"})


def test_las_senales_dicen_nuevo_borrado_dependencia_y_secreto_sin_mostrar_la_llave(monkeypatch):
    _parchear(monkeypatch, DIFF_COMPLETO)
    monkeypatch.setattr(modelos, "ollama_chat", lambda prompt, **kw: "resumen simulado")
    salida = explicar.explicar(1)
    assert "nuevo.py" in salida and "Archivos nuevos" in salida
    assert "viejo.py" in salida and "Archivos borrados" in salida
    assert "requests==2.31.0" in salida and "Dependencias nuevas" in salida
    assert "Posibles secretos" in salida and "nuevo.py:2" in salida
    assert "sk-" not in salida and "aaaaaaaa" not in salida


def test_con_modelo_simulado_sale_el_resumen(monkeypatch):
    _parchear(monkeypatch, DIFF_COMPLETO)
    monkeypatch.setattr(modelos, "ollama_chat", lambda prompt, **kw: "Esto cambia X para lograr Y.")
    salida = explicar.explicar(1)
    assert "Esto cambia X para lograr Y." in salida
    assert salida.startswith("Resumen (modelo local, pista):")


def test_modelo_que_falla_o_vacio_da_senales_y_aviso_sin_error(monkeypatch):
    _parchear(monkeypatch, DIFF_COMPLETO)

    def _falla(*a, **kw):
        raise RuntimeError("sin Ollama")
    monkeypatch.setattr(modelos, "ollama_chat", _falla)
    salida = explicar.explicar(1)
    assert "(sin resumen del modelo local:" in salida
    assert "Señales comprobadas:" in salida
    assert "nuevo.py" in salida

    monkeypatch.setattr(modelos, "ollama_chat", lambda *a, **kw: "   ")
    salida = explicar.explicar(1)
    assert "(sin resumen del modelo local:" in salida
    assert "Señales comprobadas:" in salida


def test_un_diff_enorme_no_rompe_nada(monkeypatch):
    linea = "+" + "a" * 60 + "\n"
    cabecera = ("diff --git a/grande.txt b/grande.txt\nnew file mode 100644\n"
                "--- /dev/null\n+++ b/grande.txt\n@@ -0,0 +1,99999 @@\n")
    diff = cabecera + linea * (100_000 // len(linea))
    assert len(diff) >= 100_000
    _parchear(monkeypatch, diff)
    monkeypatch.setattr(modelos, "ollama_chat", lambda prompt, **kw: "resumen")
    salida = explicar.explicar(1)
    assert "Señales comprobadas:" in salida
    assert "grande.txt" in salida
