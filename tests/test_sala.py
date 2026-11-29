"""Pruebas del motor de «Probar» (puente/sala.py): levantar, comprobar y detener.

Copian las plantillas a tmp_path y comprueban los criterios de la sección 5.6 del
diseño: el juego se sirve con su <canvas id="juego">, nada de fuera de la carpeta se
puede pedir, detener() apaga el servidor, dos juegos usan puertos distintos, y el
programa de archivos termina bien y trae la vista con los archivos de ejemplo.
"""

import shutil
import socket
from pathlib import Path

import httpx
import pytest

from puente import sala

RAIZ = Path(__file__).resolve().parent.parent
JUEGO = RAIZ / "plantillas" / "juego-web"
ARCHIVOS = RAIZ / "plantillas" / "programa-archivos"


def _copiar(plantilla: Path, tmp_path: Path) -> Path:
    destino = tmp_path / plantilla.name
    shutil.copytree(plantilla, destino)
    return destino


def test_levantar_el_juego_sirve_el_canvas_y_comprueba_carga(tmp_path):
    copia = _copiar(JUEGO, tmp_path)
    r = sala.levantar(copia)
    try:
        assert r["tipo"] == "estatico"
        assert r["estado"] == "corriendo"
        resp = httpx.get(r["url"], timeout=5)
        assert resp.status_code == 200
        assert '<canvas id="juego"' in resp.text
        assert sala.comprobar_carga(r["url"], "#juego", tiempo_s=5)["ok"] is True
    finally:
        sala.detener(r["id"])


def test_no_sirve_archivos_fuera_de_la_carpeta(tmp_path):
    copia = _copiar(JUEGO, tmp_path)
    fuera = tmp_path / "secreto.txt"
    fuera.write_text("NO DEBE SALIR", encoding="utf-8")
    r = sala.levantar(copia)
    try:
        resp = httpx.get(f"http://127.0.0.1:{r['puerto']}/../secreto.txt", timeout=5)
        assert resp.status_code != 200
        assert "NO DEBE SALIR" not in resp.text
        # También con los puntos codificados, por si el cliente normaliza la ruta.
        resp2 = httpx.get(f"http://127.0.0.1:{r['puerto']}/%2e%2e/secreto.txt", timeout=5)
        assert "NO DEBE SALIR" not in resp2.text
    finally:
        sala.detener(r["id"])


def test_detener_apaga_el_servidor(tmp_path):
    copia = _copiar(JUEGO, tmp_path)
    r = sala.levantar(copia)
    assert httpx.get(r["url"], timeout=5).status_code == 200
    assert sala.detener(r["id"]) is True
    with pytest.raises(httpx.HTTPError):
        httpx.get(r["url"], timeout=2)


def test_dos_juegos_usan_puertos_distintos(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    shutil.copytree(JUEGO, a)
    shutil.copytree(JUEGO, b)
    ra = sala.levantar(a)
    rb = sala.levantar(b)
    try:
        assert ra["puerto"] != rb["puerto"]
        assert ra["url"] != rb["url"]
        assert httpx.get(ra["url"], timeout=5).status_code == 200
        assert httpx.get(rb["url"], timeout=5).status_code == 200
    finally:
        sala.detener(ra["id"])
        sala.detener(rb["id"])


def test_programa_de_archivos_termina_y_trae_la_vista(tmp_path):
    copia = _copiar(ARCHIVOS, tmp_path)
    r = sala.levantar(copia)
    assert r["tipo"] == "comando"
    assert r["estado"] == "terminado"
    assert r["codigo"] == 0
    assert r["archivo_salida"]
    vista = r["vista"]
    assert isinstance(vista, list)
    # El resumen trae la cabecera y una fila por cada archivo de ejemplo (.txt y .csv).
    archivos = [fila[0] for fila in vista[1:]]
    assert "datos.csv" in archivos
    assert "notas.txt" in archivos


def test_sin_nada_da_sin_arranque(tmp_path):
    vacio = tmp_path / "vacio"
    vacio.mkdir()
    r = sala.levantar(vacio)
    assert r["tipo"] == "sin_arranque"
    assert r["estado"] == "sin_arranque"
    assert "arrancar" in r["motivo"]


def test_perfil_probar_y_salud_levanta_y_detener_apaga(tmp_path):
    carpeta = tmp_path / "web"
    carpeta.mkdir()
    (carpeta / "index.html").write_text("<h1>hola</h1>", encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    url = f"http://127.0.0.1:{puerto}/"
    r = sala.levantar(carpeta, perfil={"probar": f"python -m http.server {puerto}", "salud": url})
    try:
        assert r["tipo"] == "perfil"
        assert r["url"] == url
        resp = httpx.get(r["url"], timeout=5)
        assert resp.status_code == 200
        assert "hola" in resp.text
    finally:
        sala.detener(r["id"])
    with pytest.raises(httpx.HTTPError):
        httpx.get(url, timeout=2)


def test_artefacto_html_se_sirve_estatico(tmp_path):
    carpeta = tmp_path / "obra"
    (carpeta / "pagina").mkdir(parents=True)
    html = carpeta / "pagina" / "index.html"
    html.write_text("<h1>mockup</h1>", encoding="utf-8")
    r = sala.levantar(carpeta, artefactos=[{"tipo": "html", "archivo": str(html)}])
    try:
        assert r["tipo"] == "estatico"
        resp = httpx.get(r["url"], timeout=5)
        assert resp.status_code == 200
        assert "mockup" in resp.text
    finally:
        sala.detener(r["id"])


def test_tipo_desconocido_levanta_valueerror(tmp_path):
    copia = _copiar(JUEGO, tmp_path)
    yaml_path = copia / "neutron.yaml"
    yaml_path.write_text("tipo: juego-web\narranque:\n  tipo: desconocido\n", encoding="utf-8")
    with pytest.raises(ValueError):
        sala.levantar(copia)
