"""puente/cine3d.py: fichas de cualquier IA, sin tarjeta de video, sin red y sin lanzar nada de verdad."""
import copy
import json
import os
from types import SimpleNamespace

import pytest

from puente import cine3d

EJEMPLO = json.loads((cine3d.KIT / "ejemplo-ficha" / "pelicula.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def aparte(tmp_path, monkeypatch):
    monkeypatch.setattr(cine3d, "base", lambda: tmp_path / "cine3d")
    monkeypatch.setattr(cine3d.shutil, "which", lambda n: "uv")


def sin_imagen():
    p = copy.deepcopy(EJEMPLO)
    p["planos"]["app"]["escena"]["piezas"][-1].pop("imagen")
    return p


def test_el_ejemplo_por_ficha_vale_y_es_solo_datos():
    c = cine3d.KIT / "ejemplo-ficha"
    assert cine3d.errores(EJEMPLO, c) == []
    assert sorted(f.name for f in c.iterdir()) == ["app.png", "pelicula.json"]


@pytest.mark.parametrize("decorado", ["taller", "valle", "monte", "pueblo"])
def test_cada_decorado_vale_solo(decorado):
    peli = {"fps": 24, "planos": {"a": {"desde": 0, "hasta": 6, "escena": {"decorado": decorado}}}}
    assert cine3d.errores(peli) == []
    d = cine3d._kit("ficha")
    assert d.revisar_escena(d.DECORADOS[decorado], decorado) == []


def _piezas(p):
    return p["planos"]["farol"]["escena"]["piezas"]


@pytest.mark.parametrize("cambio, dice", [
    (lambda p: _piezas(p)[0].update(pieza="dragon"), "no existe la pieza"),
    (lambda p: _piezas(p)[0].update(codigo="import fs"), "no conozco codigo"),
    (lambda p: _piezas(p)[0].update(en=[0, "1", 0]), "3 números"),
    (lambda p: _piezas(p)[0].update(veces=100000), "de 1 a 60"),
    (lambda p: _piezas(p).append({"pieza": "celular", "imagen": "../../.env"}), "sin carpetas"),
    (lambda p: _piezas(p).append({"pieza": "celular", "imagen": "C:/secreto.png"}), "sin carpetas"),
    (lambda p: p.update(audio="../voz.wav"), "audio"),
    (lambda p: p.update(ancho=40000), "240 a 1920"),
    (lambda p: p["planos"]["app"].update(spp=5000), "spp"),
    (lambda p: p["planos"]["app"].update(desde="cuatro"), "tipo equivocado"),
    (lambda p: p["planos"]["app"].pop("escena"), "escena"),
    (lambda p: p["planos"]["app"]["escena"].update(decorado="castillo"), "decorado"),
    (lambda p: p["textos"].append({"lineas": "hola"}), "textos"),
])
def test_una_ficha_mala_se_rechaza_con_palabras(cambio, dice):
    p = sin_imagen()
    cambio(p)
    assert any(dice in e for e in cine3d.errores(p)), cine3d.errores(p)


@pytest.mark.parametrize("raro", [None, [], "x", {}, {"planos": []}, {"planos": {"a": None}}, {"fps": 24, "planos": {"a": {"escena": {"piezas": [None]}}}}])
def test_basura_nunca_revienta(raro):
    assert cine3d.errores(raro)


@pytest.mark.parametrize("nombre", ["", "../fuera", "C:\\x", "a/b", "Mayus", "-x", "a" * 60])
def test_el_nombre_no_sale_de_la_carpeta(nombre):
    with pytest.raises(ValueError):
        cine3d.carpeta(nombre)


def test_planear_devuelve_los_errores_al_modelo_hasta_que_acierta():
    pedidos, malo = [], sin_imagen()
    malo["planos"]["farol"]["escena"]["decorado"] = "castillo"
    respuestas = ["no sé", "```json\n" + json.dumps(malo) + "\n```", "Aquí va:\n" + json.dumps(sin_imagen()) + "\nListo."]

    def modelo(p):
        pedidos.append(p)
        return respuestas[len(pedidos) - 1]
    r = cine3d.planear("mi-video", "un farol", preguntar=modelo)
    assert r["ok"] and r["intentos"] == 3 and cine3d.listar() == ["mi-video"]
    assert "un farol" in pedidos[0] and "no trae un objeto JSON" in pedidos[1] and "vale taller" in pedidos[2]


def test_planear_se_rinde_sin_dejar_nada_a_medias():
    r = cine3d.planear("nada", "x", preguntar=lambda p: "{}")
    assert not r["ok"] and r["errores"] and cine3d.listar() == []


def test_lanzar_usa_un_comando_fijo_en_modo_seguro_y_sin_llaves(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "secreta")
    cine3d.guardar("uno", sin_imagen())
    visto = {}

    def falso(argv, **kw):
        visto.update(argv=argv, **kw)
        (cine3d.carpeta("uno") / "pid.txt").write_text(str(os.getpid()))
        return SimpleNamespace(stderr=b"")
    cine3d.lanzar("uno", "probar", "1, 3.5", lanzador=falso)
    assert visto["argv"][1:5] == ["run", str(cine3d.KIT / "cine.py"), "soltar", "probar"] and visto["argv"][-1] == "1,3.5"
    assert visto["env"]["CINE_SEGURO"] == "1" and "NVIDIA_API_KEY" not in visto["env"]
    assert cine3d.estado("uno")["corriendo"] == "probar"
    with pytest.raises(ValueError, match="no da para dos"):
        cine3d.lanzar("uno", "todo", lanzador=falso)
    assert not cine3d.guardar("uno", sin_imagen())["ok"]


def test_instantes_solo_admite_numeros():
    cine3d.guardar("uno", sin_imagen())
    for malo in ("1;calc", "--spp", "999", "1," * 9 + "1"):
        with pytest.raises(ValueError):
            cine3d.lanzar("uno", "probar", malo, lanzador=lambda *a, **k: pytest.fail("no debía lanzar"))


def test_si_no_arranca_se_dice_por_que():
    cine3d.guardar("uno", sin_imagen())
    with pytest.raises(ValueError, match="sin red"):
        cine3d.lanzar("uno", "probar", "1", lanzador=lambda *a, **k: SimpleNamespace(stderr=b"uv: sin red"))
    assert cine3d.en_curso() is None


def test_un_pid_reciclado_no_cuenta_como_render():
    cine3d.base().mkdir()
    (cine3d.base() / "en-curso.json").write_text(json.dumps({"nombre": "x", "orden": "todo", "pid": os.getpid(), "creado": 1}))
    assert cine3d.en_curso() is None and cine3d.detener() is None


def test_medio_mira_por_dentro_y_limpia_el_nombre(tmp_path):
    bueno, malo = tmp_path / "Mi captura (1).png", tmp_path / "x.png"
    bueno.write_bytes(b"\x89PNG....")
    malo.write_bytes(b"LLAVE=123")
    assert cine3d.agregar_medio("uno", bueno) == "Mi-captura-1.png"
    with pytest.raises(ValueError):
        cine3d.agregar_medio("uno", malo)


def test_limpiar_solo_borra_intermedios_y_solo_si_hay_video():
    cine3d.guardar("uno", sin_imagen())
    c = cine3d.carpeta("uno")
    (c / "crudo").mkdir()
    (c / "crudo" / "a.hf").write_bytes(b"x")
    with pytest.raises(ValueError):
        cine3d.limpiar("uno")
    (c / "videos").mkdir()
    (c / "videos" / "video-original.mp4").write_bytes(b"v")
    cine3d.limpiar("uno")
    assert not (c / "crudo").exists() and (c / "pelicula.json").is_file() and (c / "videos" / "video-original.mp4").is_file()


def test_si_un_plano_cambia_solo_se_rehace_ese(tmp_path):
    cine, p = cine3d._kit("cine"), sin_imagen()
    for d in ("crudo/farol", "crudo/app", "cuadros"):
        (tmp_path / d).mkdir(parents=True)
    cine.al_dia(tmp_path, p)
    for d in ("crudo/farol", "crudo/app", "cuadros"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    cine.al_dia(tmp_path, p)
    assert (tmp_path / "crudo/app").is_dir() and (tmp_path / "cuadros").is_dir()
    p["textos"][0]["tono"] = "frio"
    cine.al_dia(tmp_path, p)
    assert (tmp_path / "crudo/app").is_dir() and not (tmp_path / "cuadros").exists()
    p["planos"]["app"]["escena"]["decorado"] = "pueblo"
    cine.al_dia(tmp_path, p)
    assert (tmp_path / "crudo/farol").is_dir() and not (tmp_path / "crudo/app").exists()


def test_la_herramienta_no_manda_a_la_nube_un_proyecto_local(monkeypatch):
    import anyio
    import servidor_mcp

    def negar(p=""):
        raise servidor_mcp.ErrorPrivacidad("solo_local")
    monkeypatch.setattr(servidor_mcp, "exigir_nube", negar)
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    usados = []
    monkeypatch.setattr(servidor_mcp, "_consulta", lambda motor, *a: usados.append(motor) or json.dumps(sin_imagen()))
    r = anyio.run(lambda: servidor_mcp.cine_3d("planear", nombre="uno", idea="algo", proyecto="privado"))
    assert usados == ["ollama"] and "Ficha lista" in r


def _gente(**escena):
    return {"fps": 24, "planos": {"a": {"desde": 0, "hasta": 6, "escena": {"decorado": "pueblo", **escena}}}}


@pytest.mark.parametrize("peli, dice", [
    (_gente(camara={"en": [0.2, 1.0, 1.5]}), "no cabría"),
    (_gente(piezas=[{"pieza": "portador", "en": [1, 0, 0]}]), "ya trae"),
    (_gente(piezas=[{"pieza": "mujer", "en": [0.1, 0, 0]}]), "mismo sitio"),
    ({"fps": 24, "planos": {**_gente()["planos"], "b": {"desde": 6, "hasta": 12, "escena": {"decorado": "valle"}}}}, "hueco negro"),
    ({**_gente(), "textos": [{"lineas": ["UNO"], "y": .1, "desde": 0, "hasta": 4}, {"lineas": ["DOS"], "y": .12, "desde": 2, "hasta": 6}]}, "encimar"),
])
def test_la_puesta_en_escena_se_revisa_y_al_modelo_se_le_exige(peli, dice):
    assert cine3d.errores(peli) == []
    r = cine3d.guardar("uno", peli)
    assert r["ok"] and any(dice in x for x in r["avisos"])
    assert not cine3d.guardar("dos", peli, exigente=True)["ok"]


def test_los_ejemplos_de_la_guia_no_tienen_avisos():
    con_gente = {**cine3d.CON_GENTE, "desde": 0, "hasta": 8}
    for p in (EJEMPLO, {"fps": 24, "planos": {"a": con_gente}}):
        assert cine3d._kit("ficha").avisos(p) == []
    assert cine3d.errores({"fps": 24, "planos": {"a": con_gente}}) == []


def test_arreglar_corrige_las_cuentas_y_no_la_historia():
    f = cine3d._kit("ficha")
    p = {"planos": {"ida": {"desde": 0, "hasta": 5, "escena": {"decorado": "valle", "piezas": [{"pieza": "portador", "en": [0, 0, 0]}]}},
                    "llegada": {"desde": 5, "hasta": 10, "escena": {"decorado": "pueblo", "camara": {"en": [0, 1, 1]}, "luces": [{"tipo": "vela"}], "piezas": [{"pieza": "mujer", "en": [1.4, 0, 0]}]}}},
         "textos": [{"lineas": ["NADIE CAMINA SOLO"], "tipo": "nombre", "y": .1, "desde": 9.5, "hasta": 12}]}
    p["planos"]["ida"]["escena"]["camara"] = {"en": [.4, 1.1, 1.5], "mira": [0, 1, 0]}     # la de la mesa, copiada al valle
    assert f.arreglar(p) and not any("camara" in x["escena"] for x in p["planos"].values())
    assert cine3d.errores(p) == [] and f.avisos(p) == []
    assert p["planos"]["llegada"]["escena"]["piezas"][0]["pieza"] == "mujer" and p["textos"][0]["lineas"] == ["NADIE CAMINA SOLO"]
    antes = copy.deepcopy(EJEMPLO)
    f.arreglar(antes)
    assert antes == EJEMPLO


@pytest.mark.parametrize("raro", [{}, {"planos": None}, {"planos": {"a": 3}}, {"planos": {"a": {"desde": "x"}}}, [], None])
def test_arreglar_aguanta_basura(raro):
    cine3d._kit("ficha").arreglar(raro)
