"""Tablero #4: la escalera se detiene tras dos fallos DEL ENCARGO y deja la evidencia; los del proveedor no cuentan."""

import json

import pytest

from puente import evidencia, laboratorio, registro, salud


@pytest.mark.parametrize("motivo, esperado", [
    ("la verificación terminó «fallo»", True),
    ("no cambió ningún archivo", True),
    ("se pasó del tiempo máximo de 1500 s", True),
    ('no terminó: "la IA web no devolvió ningún archivo en el formato pedido"', True),
    ("el modelo no dio ninguna señal en 60 s", False),
    ("no cambió ningún archivo (el proveedor dijo: Sorry, to prevent abuse of free resources)", False),
    ('no terminó: "{\\"type\\": \\"provider.free-limit\\"}"', False),
    ("el modelo gratis falló: [WinError 4392] La ruta no se puede recorrer", False),
    ("", False),
])
def test_que_fallo_es_del_encargo(motivo, esperado):
    assert salud.del_encargo(motivo) is esperado


@pytest.fixture
def cadena(tmp_path, monkeypatch):
    """Dos intentos: el primero bajó de escalón por `motivo1`; devuelve (primero, segundo)."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "parar_tras_fallos", 2)

    def armar(motivo1):
        con = registro.conectar()
        a = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="opencode",
                                 modelo="opencode/gratis-free", estado="fallida")
        b = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="opencode",
                                 modelo="go/deepseek-v4-pro", estado="por_revisar")
        registro.actualizar_tarea(con, a, archivos=json.dumps(["app.py"]))
        registro.evento(con, a, f"↪ paso automático a go/deepseek-v4-pro: {motivo1}")
        registro.evento(con, a, f"reintentada en la tarea {b} con go/deepseek-v4-pro")
        cid = registro.nueva_corrida(con, b, "pytest -q")
        con.execute("UPDATE corridas SET estado='fallo' WHERE id=?", (cid,))
        con.commit()
        return a, b
    return armar


def test_dos_fallos_del_encargo_detienen_con_evidencia(cadena):
    a, b = cadena("la verificación terminó «fallo»")
    evidencia_ = laboratorio.detener_por_fallos(b, "la verificación terminó «fallo»")
    assert len(evidencia_) == 2
    assert evidencia_[0].startswith(f"#{a} opencode/gratis-free: la verificación") and "1 archivo(s)" in evidencia_[0]
    assert evidencia_[1].startswith(f"#{b} go/deepseek-v4-pro") and "pruebas «fallo» (`pytest -q`)" in evidencia_[1]


def test_los_fallos_del_proveedor_no_cuentan(cadena):
    a, b = cadena("el modelo no dio ninguna señal en 60 s")
    assert laboratorio.detener_por_fallos(b, "la verificación terminó «fallo»") == []  # solo uno del encargo
    a, b = cadena("la verificación terminó «fallo»")
    assert laboratorio.detener_por_fallos(b, "el modelo no dio ninguna señal en 60 s") == []  # el de ahora: proveedor


def test_se_puede_apagar(cadena, monkeypatch):
    a, b = cadena("la verificación terminó «fallo»")
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "parar_tras_fallos", 0)
    assert laboratorio.detener_por_fallos(b, "la verificación terminó «fallo»") == []


def test_la_escalera_no_llama_a_otro_modelo_y_lo_dice(cadena, monkeypatch):
    a, b = cadena("no cambió ningún archivo")
    llamados = []
    monkeypatch.setattr(laboratorio, "delegar_correr", lambda *x, **k: llamados.append(x) or {})
    monkeypatch.setattr(laboratorio, "preparar_reintento", lambda *x, **k: 99)
    assert laboratorio._pasar_a_respaldo(b, "la verificación terminó «fallo»", 10) is None
    assert llamados == []
    eventos = [e["texto"] for e in registro.eventos(registro.conectar(), b)]
    assert any(e.startswith("⏹ La escalera se detuvo") and f"#{a}" in e for e in eventos)
    assert "La escalera se detuvo" in (registro.tarea(registro.conectar(), b)["notas"] or "")


def test_evidencia_separa_fallos_del_proveedor_y_del_encargo():
    base = {"archivos_permitidos": False, "origen": "claude", "modelo": "m"}
    lista = ([base | {"id": i, "sirvio": False, "motivo": "el modelo no respondió"} for i in range(1, 6)]
             + [base | {"id": i, "sirvio": False, "motivo": "no pasó las pruebas"} for i in range(6, 8)]
             + [base | {"id": 8, "sirvio": True, "motivo": ""}])
    textos = [c["texto"] for c in evidencia.conclusiones(lista)]
    assert any("De 7 intentos fallidos, 5 fueron del proveedor" in t and "2 del encargo" in t for t in textos)
