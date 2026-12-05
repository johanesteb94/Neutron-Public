"""Pruebas de puente/rumbo.py."""

from puente import rumbo


def _buscar(n: int, sesion: str = "s") -> list:
    """Hace ``n`` búsquedas seguidas y devuelve los avisos obtenidos."""
    return [rumbo.aviso(sesion, "directorio_buscar") for _ in range(n)]


def test_tres_busquedas_sin_aviso_y_la_cuarta_avisa():
    rumbo.reiniciar()
    tres = _buscar(3)
    assert tres == [None, None, None]
    cuarta = rumbo.aviso("s", "directorio_buscar")
    assert cuarta is not None
    assert "4 búsquedas seguidas" in cuarta


def test_repite_cada_tres_despues_del_umbral():
    rumbo.reiniciar()
    _buscar(4)  # la 4.ª ya avisó
    assert rumbo.aviso("s", "directorio_buscar") is None  # 5.ª
    assert rumbo.aviso("s", "directorio_buscar") is None  # 6.ª
    septima = rumbo.aviso("s", "directorio_buscar")  # 7.ª
    assert septima is not None
    assert "7 búsquedas" in septima


def test_la_accion_reinicia_la_cuenta():
    rumbo.reiniciar()
    _buscar(3)
    assert rumbo.aviso("s", "encolar_tarea") is None
    assert _buscar(3) == [None, None, None]


def test_las_neutras_no_suman_ni_reinician():
    rumbo.reiniciar()
    assert rumbo.aviso("s", "directorio_buscar") is None  # 1
    assert rumbo.aviso("s", "tablero_listar") is None  # neutra
    assert rumbo.aviso("s", "directorio_buscar") is None  # 2
    assert rumbo.aviso("s", "version") is None  # neutra
    assert rumbo.aviso("s", "directorio_buscar") is None  # 3
    ultima = rumbo.aviso("s", "directorio_buscar")  # 4
    assert ultima is not None
    assert "4 búsquedas seguidas" in ultima


def test_las_sesiones_cuentan_por_separado():
    rumbo.reiniciar()
    assert _buscar(3, "a") == [None, None, None]
    assert _buscar(3, "b") == [None, None, None]


def test_maximo_de_sesiones_guardadas():
    rumbo.reiniciar()
    for i in range(201):
        rumbo.aviso(f"sesion-{i}", "directorio_buscar")
    assert len(rumbo._sesiones) == 200


def test_sesion_vacia_o_none_usa_la_misma_clave():
    rumbo.reiniciar()
    _buscar(3, "")
    cuarta = rumbo.aviso(None, "directorio_buscar")
    assert cuarta is not None
    assert "4 búsquedas seguidas" in cuarta


def test_la_cli_cuenta_desde_usos_mcp():
    """Codex usa la CLI: un proceso por llamada. La secuencia sale de usos_mcp, que queda en disco."""
    from puente import llamados
    for h in ("repo_buscar", "tablero_listar", "guia_buscar", "skill_leer"):
        llamados.anotar_uso(h, "codex", "codex-cli", 0.1, "ok")
    llamados.anotar_uso("repo_buscar", "claude", "claude-code", 0.1, "ok")   # otro cliente: no cuenta
    previas = llamados.ultimas_herramientas("codex")
    assert previas == ["repo_buscar", "tablero_listar", "guia_buscar", "skill_leer"]
    assert "4 búsquedas seguidas" in rumbo.de_secuencia(previas + ["directorio_buscar"])
    assert rumbo.de_secuencia(previas + ["encolar_tarea"]) is None
