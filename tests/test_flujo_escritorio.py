"""Nivel 2 (puente/flujo/escritorio.py) SIN la distro: un controlador de NOCA falso (httpx.MockTransport) con una
ventana de formulario. Prueba el mapeo accesibilidad → elementos, las acciones semánticas y que el mismo motor del
nivel 1 juzgue igual. La distro real se prueba aparte, cuando una persona la prepara."""

import base64
import os
import json

import httpx
import pytest

from puente import flujo
from puente.flujo import correr, escritorio


def _campo(valor):
    return {"status": "present", "value": valor} if valor else {"status": "not_collected"}


class Controlador:
    """Una ventana con «Nombre», «Sede» (lista), «Guardar» y una etiqueta de estado."""

    def __init__(self):
        self.nombre, self.sede, self.aviso, self.abierta, self.acciones = "", "", "", False, []

    def nodos(self):
        n = [{"ref": "r-nombre", "role": "text_field", "name": _campo("Nombre"), "text": _campo(self.nombre),
              "value": _campo(""), "actions": ["set_text", "focus"], "enabled": True, "protected": False},
             {"ref": "r-sede", "role": "combobox", "name": _campo("Sede"), "text": _campo(self.sede),
              "value": _campo(""), "actions": ["press"], "enabled": True, "protected": False},
             {"ref": "r-guardar", "role": "button", "name": _campo("Guardar"), "text": _campo(""),
              "value": _campo(""), "actions": ["press"], "enabled": True, "protected": False},
             {"ref": "r-aviso", "role": "label", "name": _campo(self.aviso), "text": _campo(""),
              "value": _campo(""), "actions": [], "enabled": True, "protected": False}]
        # Como GTK (medido el 2026-12-23): las opciones están SIEMPRE en el árbol, bajo el menú de la lista.
        n += [{"ref": "r-menu", "parent_ref": "r-sede", "role": "menu", "name": _campo(""), "text": _campo(""),
               "value": _campo(""), "actions": [], "enabled": True, "protected": False}]
        n += [{"ref": f"r-op-{o}", "parent_ref": "r-menu", "role": "menu_item", "name": _campo(o), "text": _campo(""),
               "value": _campo(""), "actions": ["press"], "enabled": True, "protected": False} for o in ("Norte", "Sur")]
        return n

    def __call__(self, request: httpx.Request) -> httpx.Response:
        ok = lambda data: httpx.Response(200, json={"ok": True, "data": data})  # noqa: E731
        assert request.headers["authorization"] == "Bearer prueba"
        ruta = request.url.path
        if ruta == "/health/ready":
            return ok({"ready": True})
        if ruta == "/accessibility/windows":
            return ok({"roots": [{"root_id": "w1", "focused": True,
                                  "capabilities": ["semantic_observe", "semantic_action"]}]})
        if ruta == "/accessibility/snapshot":
            return ok({"state": {"header": {"state_id": f"s{len(self.acciones)}"}, "outline": self.nodos()}})
        if ruta == "/actions":
            a = json.loads(request.content)["actions"][0]
            self.acciones.append(a)
            ref = a["target"]["ref"]
            if a["action"] == "set_text" and ref == "r-nombre":
                self.nombre = a["text"]
            elif a["action"] == "press" and ref == "r-sede":
                self.abierta = True
            elif a["action"] in ("select", "press") and ref.startswith("r-op-"):
                self.sede, self.abierta = ref[5:], False
            elif a["action"] == "press" and ref == "r-guardar":
                self.aviso = "Guardado" if self.nombre and self.sede else "Falta algo"
            return ok({"results": [{"execution": {"status": "dispatched"}, "cleanup": {"status": "not_needed"}}]})
        if ruta == "/keyboard/keyPress":
            return ok({})
        if ruta == "/screenshot/":
            png = base64.b64encode(b"\x89PNG\r\n\x1a\nfalso").decode()
            return ok({"state": {"header": {}, "image": {"disposition": "inline", "base64": png}}})
        return httpx.Response(404, json={"ok": False})


def _por_nombre(plan):
    vuelta = iter(plan + [("fin", "", "")])

    def proponer(objetivo, criterios, obs, historial):
        accion, nombre, texto = next(vuelta)
        if accion == "fin":
            return {"accion": "fin"}
        e = flujo.buscar(obs["elementos"], nombre, accion)
        return {"accion": accion, "ref": e["ref"], "texto": texto}
    return proponer


def test_el_mismo_motor_maneja_una_app_de_escritorio_por_accesibilidad(tmp_path):
    ctl = Controlador()
    with escritorio.ManosEscritorio("https://127.0.0.1:1", transporte=httpx.MockTransport(ctl), espera_s=2) as manos:
        obs = manos.observar()
        assert [(e["rol"], e["nombre"]) for e in obs["elementos"]] == \
            [("textbox", "Nombre"), ("combobox", "Sede"), ("button", "Guardar")]  # la etiqueta no es un control
        assert obs["elementos"][1]["opciones"] == ["Norte", "Sur"]                 # las opciones, dentro de la lista
        refs = [e["ref"] for e in obs["elementos"]]
        assert [e["ref"] for e in manos.observar()["elementos"]] == refs           # y las referencias no cambian
        r = flujo.recorrer(manos, "crear un cliente", "texto: Guardado",
                           proponer=_por_nombre([("escribir", "Nombre", "Ana Prueba"), ("elegir", "Sede", "Norte"),
                                                 ("clic", "Guardar", "")]),
                           carpeta=tmp_path / "ev")
    assert r.veredicto == "pasó", r.dict()
    assert [a["action"] for a in ctl.acciones] == ["set_text", "press", "press"]   # la opción se pulsa directa
    assert ctl.nombre == "Ana Prueba" and ctl.sede == "Norte"
    assert (tmp_path / "ev" / "paso-01.png").read_bytes().startswith(b"\x89PNG")


def test_sin_juez_de_codigo_no_pasa_aunque_el_controlador_diga_dispatched(tmp_path):
    ctl = Controlador()
    with escritorio.ManosEscritorio("https://127.0.0.1:1", transporte=httpx.MockTransport(ctl), espera_s=2) as manos:
        r = flujo.recorrer(manos, "guardar sin llenar", "texto: Guardado",
                           proponer=_por_nombre([("clic", "Guardar", "")]))
    assert r.veredicto == "falló" and ctl.aviso == "Falta algo"


def test_ruta_linux_y_la_carpeta_no_es_c(monkeypatch, tmp_path):
    from pathlib import Path
    assert escritorio.ruta_linux(Path("E:/Orquestador/x y/app")) == "/mnt/e/Orquestador/x y/app"
    import puente.ffmpeg as ff
    monkeypatch.setattr(ff, "_unidades", lambda: [Path("C:/"), Path("E:/")])
    monkeypatch.setattr(Path, "is_dir", lambda self: self.name == "Neutron-paquetes")
    assert escritorio.carpeta() == Path("E:/Neutron-paquetes/wsl")


def test_sin_preparar_no_arranca_y_dice_como(monkeypatch):
    monkeypatch.setattr(escritorio, "lista", lambda: False)
    with pytest.raises(ValueError, match="preparar_escritorio"):
        escritorio.Sesion("x", "python3 app.py")
    monkeypatch.setattr(escritorio, "lista", lambda: True)
    with pytest.raises(ValueError, match="probar_linux"):
        escritorio.Sesion("x", "")


def test_el_plan_dice_que_no_va_a_c_ni_toca_la_ubuntu_de_la_persona():
    assert "no en C:" in escritorio.PLAN and "no se toca" in escritorio.PLAN
    assert "--unregister" in escritorio.PLAN and escritorio.NOCA_COMMIT in escritorio.PLAN
    assert "useradd -m -s /bin/bash neutron" in escritorio._script_preparar()
    assert "COMPUTER_INTERACTION_HOST=127.0.0.1" in escritorio.SESION


def test_nivel_2_por_el_despachador_avisa_si_falta_prepararlo(tmp_path, monkeypatch):
    monkeypatch.setattr(flujo, "CARPETA", tmp_path / "flujos")
    monkeypatch.setattr(correr, "destino", lambda tarea, proyecto: (tmp_path, {}, "demo", "tarea-1"))
    monkeypatch.setattr(escritorio, "lista", lambda: False)
    from puente import jaula
    monkeypatch.setattr(jaula, "carpeta", lambda tid: tmp_path / "lab" / str(tid))
    with pytest.raises(ValueError, match="no está preparado"):
        correr.probar(tarea=1, objetivo="x", criterios="texto: y", nivel=2)
    assert not list((tmp_path / "lab").glob("*"))  # la copia se borró igual


@pytest.mark.skipif(os.environ.get("NEUTRON_PRUEBA_ESCRITORIO") != "1",
                    reason="con la distro real (scripts/preparar_escritorio.py): a pedido, NEUTRON_PRUEBA_ESCRITORIO=1")
def test_nivel_2_de_verdad_con_la_app_gtk(tmp_path, monkeypatch):
    """La distro neutron-pruebas, la pantalla virtual, el controlador de NOCA y la app GTK de ejemplo, con la receta
    fija (sin modelo). Medido el 2026-12-23: 3 pasos en ~8 s; en la captura se ve la app con «Guardado»."""
    from pathlib import Path
    from puente import jaula
    monkeypatch.setattr(jaula, "carpeta", lambda tid: tmp_path / "lab" / str(tid))
    app = Path(__file__).resolve().parent.parent / "plantillas" / "flujo" / "escritorio-gtk"
    r = escritorio.probar(app, {"probar_linux": "python3 app.py"}, objetivo="crear un cliente",
                          criterios="texto: Guardado\nelemento: Ana Prueba (Norte)\nsin errores",
                          pasos="escribir: Nombre = Ana Prueba\nelegir: Sede = Norte\nclic: Guardar",
                          carpeta_informe=tmp_path / "ev")
    assert r.veredicto == "pasó", flujo.informe(r, "gtk")
    assert (tmp_path / "ev" / "paso-99.png").stat().st_size > 1000
