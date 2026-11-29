"""Tablero #94, etapa 2: al quedar por revisar con la verificación en «paso», los criterios se revisan solos."""

from puente import laboratorio, registro, terminado
from puente.config import CONFIG


def test_los_criterios_quedan_en_un_evento(tmp_path, monkeypatch):
    monkeypatch.setitem(CONFIG["terminado"], "activo", True)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="x", modelo="x/y",
                               directorio=str(tmp_path))
    vistos = {}

    def evaluar(espec, diff, salida):
        vistos.update(espec=espec, diff=diff, salida=salida)
        return {"criterios": [{"criterio": "a", "veredicto": "cumple", "cita": "return 1"}],
                "cumplidos": 1, "total": 1, "resumen": "1 de 1 criterios con evidencia"}

    monkeypatch.setattr(terminado, "evaluar", evaluar)
    t = {"especificacion": "CRITERIOS\na\n" + laboratorio.MARCA_INTENTO + "\nCRITERIOS\nviejo\n"}
    hilo = laboratorio._criterios_en_fondo(tid, t, "+return 1", "1 passed")
    hilo.join(5)
    assert "viejo" not in vistos["espec"]                    # solo el encargo, no el intento anterior
    textos = [e["texto"] for e in registro.eventos(con, tid)]
    assert any(x.startswith("📋 criterios: 1 de 1") and "✓ a — return 1" in x for x in textos)


def test_sin_criterios_o_apagado_no_hay_hilo(monkeypatch):
    monkeypatch.setitem(CONFIG["terminado"], "activo", True)
    assert laboratorio._criterios_en_fondo(1, {"especificacion": "arregla esto"}, "", "") is None
    monkeypatch.setitem(CONFIG["terminado"], "activo", False)
    assert laboratorio._criterios_en_fondo(1, {"especificacion": "CRITERIOS\na\n"}, "", "") is None


def test_alertas_de_dependencias_respetan_solo_local(monkeypatch):
    from puente import dependencias_seguras
    llamadas = []
    monkeypatch.setattr(dependencias_seguras, "consultar_osv", lambda p, c=None: llamadas.append(p) or [[] for _ in p])
    monkeypatch.setattr(laboratorio, "privacidad", lambda ruta="": ("secreto", "solo_local"))
    alertas = laboratorio.alertas_dependencias({"repo": "x"}, ["numpy==1.0"])
    assert llamadas == [] and any("no se consultó OSV" in a for a in alertas)
    monkeypatch.setattr(laboratorio, "privacidad", lambda ruta="": ("tienda", "permite_nube"))
    assert laboratorio.alertas_dependencias({"repo": "x"}, ["numpy==1.0"]) == [] and llamadas
