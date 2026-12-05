"""Pruebas de puente/evidencia.py: fichas de tareas de código y conclusiones que citan sus ids."""

from puente import evidencia, registro

ENCARGO_CON_ARCHIVOS = "ARCHIVOS PERMITIDOS: a.py, b.py\nVERIFICACIÓN: x"


def _tarea(con, *, tipo="codigo", estado="correcta", especificacion="", origen=None,
           modelo="modelo-a", eventos=()):
    tid = registro.nueva_tarea(con, proyecto="proyecto", tipo=tipo, titulo="t", ejecutor="e",
                               modelo=modelo, especificacion=especificacion, estado="en_curso")
    if origen:
        registro.actualizar_tarea(con, tid, origen=origen)
    for texto_evento in eventos:
        registro.evento(con, tid, texto_evento)
    registro.actualizar_tarea(con, tid, estado=estado)
    return tid


def _con(tmp_path):
    return registro.conectar(tmp_path / "t.db")


def test_ficha_de_una_tarea_correcta(tmp_path):
    con = _con(tmp_path)
    tid = _tarea(con, estado="correcta", especificacion=ENCARGO_CON_ARCHIVOS,
                 eventos=["terminó en 90.5 s"])

    f = evidencia.ficha(con, tid)

    assert f["sirvio"] is True
    assert f["archivos_permitidos"] == 2
    assert f["con_verificacion"] is True
    assert f["segundos"] == 90.5
    assert f["motivo"] == ""
    assert f["encargo_chars"] == len(ENCARGO_CON_ARCHIVOS)


def test_ficha_de_una_tarea_fallida_dice_por_que(tmp_path):
    con = _con(tmp_path)
    tid = _tarea(con, estado="fallida", eventos=["falló: 6 turnos seguidos sin cambios"])

    f = evidencia.ficha(con, tid)

    assert f["sirvio"] is False
    assert f["motivo"] == "cortada por leer sin avanzar"


def test_ficha_inexistente_devuelve_none(tmp_path):
    assert evidencia.ficha(_con(tmp_path), 999) is None


def test_fichas_ignora_descartadas_y_otros_tipos(tmp_path):
    con = _con(tmp_path)
    _tarea(con, estado="descartada", especificacion=ENCARGO_CON_ARCHIVOS)
    _tarea(con, tipo="informacion", estado="correcta")
    buena = _tarea(con, estado="correcta", especificacion=ENCARGO_CON_ARCHIVOS)

    lista = evidencia.fichas(con)

    assert [f["id"] for f in lista] == [buena]


def test_conclusion_por_tamano_del_encargo_cita_los_8_ids(tmp_path):
    con = _con(tmp_path)
    con_archivos = [_tarea(con, estado="correcta", especificacion=ENCARGO_CON_ARCHIVOS)
                    for _ in range(3)]
    con_archivos.append(_tarea(con, estado="fallida", especificacion=ENCARGO_CON_ARCHIVOS))
    sin_archivos = [_tarea(con, estado="correcta")]
    sin_archivos += [_tarea(con, estado="fallida") for _ in range(3)]
    todas = set(con_archivos + sin_archivos)

    lista = evidencia.fichas(con)
    conclusion = next(c for c in evidencia.conclusiones(lista)
                      if "3 de 4" in c["texto"] and "1 de 4" in c["texto"])

    assert len(conclusion["tareas"]) == 8
    assert set(conclusion["tareas"]) == todas


def test_sin_datos_suficientes_no_concluye(tmp_path):
    con = _con(tmp_path)
    # 3 con archivos y 3 sin: ningún grupo llega al mínimo de 4. Origen y modelo distintos para que
    # tampoco formen grupos por su cuenta.
    for i in range(3):
        _tarea(con, estado="correcta" if i < 2 else "fallida",
               especificacion=ENCARGO_CON_ARCHIVOS, origen=f"origen-{i}", modelo=f"modelo-{i}")
    for i in range(3):
        _tarea(con, estado="correcta" if i < 1 else "fallida",
               origen=f"otro-{i}", modelo=f"otro-modelo-{i}")

    lista = evidencia.fichas(con)

    assert evidencia.conclusiones(lista) == []
    assert evidencia.texto(lista) == "Aún no hay suficientes tareas para concluir (mínimo 4 por grupo)."


def test_toda_conclusion_cita_ids_que_existen(tmp_path):
    con = _con(tmp_path)
    for i in range(8):
        _tarea(con, estado="correcta" if i % 2 == 0 else "fallida",
               especificacion=ENCARGO_CON_ARCHIVOS if i < 4 else "",
               origen="claude" if i < 6 else "opencode",
               modelo="modelo-a" if i < 4 else "modelo-b",
               eventos=["falló: 6 turnos seguidos sin cambios"] if i % 2 else ())

    lista = evidencia.fichas(con)
    ids = {f["id"] for f in lista}
    conclusiones = evidencia.conclusiones(lista)

    assert conclusiones
    for c in conclusiones:
        assert c["tareas"]
        assert set(c["tareas"]) <= ids


def test_texto_corta_a_8_ids_y_suma_el_resto(tmp_path):
    con = _con(tmp_path)
    for _ in range(10):
        _tarea(con, estado="correcta", especificacion=ENCARGO_CON_ARCHIVOS, origen="claude")

    salida = evidencia.texto(evidencia.fichas(con))

    assert "+2]" in salida
    assert salida.count("#") == 8


def test_un_pedido_que_fallo_gratis_y_salio_con_go_cuenta_como_uno_que_sirvio(tmp_path):
    """2026-12-04: contado por intento, el escalón gratis que falla hacía ver los pedidos peor de lo que eran."""
    con = _con(tmp_path)
    hijo_previsto = 2
    a = _tarea(con, estado="fallida", eventos=[f"reintentada en la tarea {hijo_previsto} con go/x"])
    b = _tarea(con, estado="correcta", modelo="go/x")
    assert b == hijo_previsto
    lista = evidencia.fichas(con)
    assert [f["pedido"] for f in lista] == [a, a]
    pedidos = evidencia.por_pedido(lista)
    assert len(pedidos) == 1 and pedidos[0]["sirvio"] and pedidos[0]["intentos"] == 2 and pedidos[0]["ids"] == [a, b]


def test_pausadas_y_retomadas_no_cuentan(tmp_path):
    con = _con(tmp_path)
    _tarea(con, estado="pausada")
    _tarea(con, estado="retomada")
    assert evidencia.fichas(con) == []


def test_la_conclusion_por_pedido_dice_cuanto_rescatan_los_reintentos(tmp_path):
    con = _con(tmp_path)
    for _ in range(4):
        siguiente = con.execute("SELECT COALESCE(MAX(id), 0) + 2 FROM tareas").fetchone()[0]
        _tarea(con, estado="fallida", eventos=[f"reintentada en la tarea {siguiente} con go/x"])
        _tarea(con, estado="correcta", modelo="go/x")
    texto = evidencia.conclusiones(evidencia.fichas(con))[0]["texto"]
    assert "Por pedido sirvieron 4 de 4 (100 %)" in texto and "4 de 8 (50 %)" in texto
