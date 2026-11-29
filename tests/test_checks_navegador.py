"""Pruebas de los checks de navegador de la sala (puente/sala.py).

Comprueban que la salida de Edge/Chromium se filtra bien (errores_de_consola), que
un check de navegador contra una página real distingue «paso» de «fallo», y que sin
Edge el resultado es ok=False/«no_comprobado» y nunca una excepción.
"""

import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from puente import sala


class _Manejador(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = b'<html><body><div id="juego">hola</div></body></html>'
            self.send_response(200)
        else:
            body = b"no existe"
            self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


def _servidor():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def test_errores_de_consola_saca_solo_las_lineas_de_error():
    salida = (
        '[1001/123456.789:INFO:CONSOLE(1)] "Uncaught TypeError: no es una función", '
        "source: http://127.0.0.1:1234/juego.js (1)\n"
        '[1001/123456.789:INFO:CONSOLE(0)] "Juego iniciado", source: juego.js (0)\n'
    )
    errores = sala.errores_de_consola(salida)
    assert len(errores) == 1
    assert "Uncaught" in errores[0]


def test_errores_de_consola_vacio_da_lista_vacia():
    assert sala.errores_de_consola("") == []


def test_errores_de_consola_entiende_el_formato_real_de_edge():
    """El Edge de este equipo escribe «INFO:CONSOLE:2]», no «CONSOLE(2)]» (medido
    2026-10-28 con una página que lanzaba una excepción y salía como «limpia»)."""
    salida = (
        '[7768:42172:1028/153102.966:INFO:CONSOLE:2] "arranque", source: \n'
        '[7768:42172:1028/153102.974:INFO:CONSOLE:2] "Uncaught Error: fallo tonto", source: \n'
        '[7768:42172:1028/153103.532:ERROR:content\\browser\\edge_pooling_utility_process_host.cc:72] 14344 \n'
    )
    errores = sala.errores_de_consola(salida)
    assert len(errores) == 1
    assert "Uncaught Error" in errores[0]


def test_comprobar_navegador_carga_bien_y_pide_no_existe():
    srv, url = _servidor()
    try:
        assert sala.comprobar_navegador(url)["estado"] == "paso"
        assert sala.comprobar_navegador(url, espera="#noexiste")["estado"] == "fallo"
    finally:
        srv.shutdown()
        srv.server_close()


def test_comprobar_consola_sin_edge_da_no_comprobado_sin_excepcion(monkeypatch):
    monkeypatch.setattr(sala, "_encontrar_edge", lambda: None)
    r = sala.comprobar_consola("http://127.0.0.1:1/")
    assert r["ok"] is False
    assert r["motivo"] == "no se pudo abrir un navegador para mirar la consola"
    assert r["errores"] == []


@pytest.mark.skipif(sala._encontrar_edge() is None, reason="este equipo no tiene Edge")
@pytest.mark.skipif(bool(os.environ.get("NEUTRON_EJECUTOR")),
                    reason="dentro de la jaula de una tarea el Edge real no corre (sin red, proxy muerto): "
                           "pintaba FALLO en la verificación de toda tarea (2026-10-29)")
def test_comprobar_consola_de_verdad_ve_una_excepcion(tmp_path):
    """De punta a punta con el Edge del equipo: una página que lanza una excepción no
    puede salir como «consola limpia» (era el fallo que se midió el 2026-10-28)."""
    rota = tmp_path / "rota.html"
    rota.write_text('<html><body><div id="juego">x</div><script>'
                    'setTimeout(function(){ throw new Error("fallo tonto"); }, 100);'
                    '</script></body></html>', encoding="utf-8")
    r = sala.comprobar_consola(rota.as_uri(), tiempo_s=30)
    if not r["errores"] and "no se pudo abrir" in r["motivo"]:
        pytest.skip("el Edge de este equipo no corre en modo headless")
    assert r["ok"] is False
    assert r["errores"] and "Uncaught" in r["errores"][0]


def test_si_edge_sale_sin_abrir_nada_no_es_una_consola_limpia(monkeypatch):
    """Medido el 2026-10-30: Edge salía con código 0 en 0,2 s y sin salida, y se reportaba «cargó sin errores»."""
    monkeypatch.setattr(sala, "_encontrar_edge", lambda: "msedge.exe")
    monkeypatch.setattr(sala.procesos, "correr",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    r = sala.comprobar_consola("http://127.0.0.1:1/")
    assert r["ok"] is False and r["errores"] == []
