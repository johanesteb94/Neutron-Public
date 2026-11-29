from puente import laboratorio, registro


def _preparar(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(
        con, proyecto="p", tipo="codigo", titulo="t", ejecutor="opencode",
        modelo="go/anterior", especificacion="Haz la tarea", directorio=str(tmp_path),
        estado="por_revisar")
    pedidos = []
    monkeypatch.setattr(
        laboratorio, "delegar_inicio",
        lambda ruta, especificacion, titulo, modelo, **kw: pedidos.append(especificacion) or 99)
    return con, tid, pedidos


def _reintentar(con, tid, pedidos, nota):
    if pedidos:
        registro.actualizar_tarea(con, tid, especificacion=pedidos[-1], estado="por_revisar")
    laboratorio.preparar_reintento(tid, "go/siguiente", nota)


def test_nota_humana_sobrevive_a_dos_reintentos_automaticos(tmp_path, monkeypatch):
    con, tid, pedidos = _preparar(tmp_path, monkeypatch)
    humana = "Conserva el contenido no vacío al detectar el paso."
    automatica = "Reintento automático: se agotó el silencio."

    _reintentar(con, tid, pedidos, humana)
    _reintentar(con, tid, pedidos, automatica)
    _reintentar(con, tid, pedidos, automatica)

    assert pedidos[-1].count(f"Indicación de quien revisó: {humana}") == 1
    assert humana in pedidos[-1]
    assert pedidos[-1].count("Haz la tarea") == 1


def test_nota_humana_nueva_reemplaza_la_anterior(tmp_path, monkeypatch):
    con, tid, pedidos = _preparar(tmp_path, monkeypatch)

    _reintentar(con, tid, pedidos, "Corrección vieja.")
    _reintentar(con, tid, pedidos, "Corrección nueva.")

    assert "Corrección vieja." not in pedidos[-1]
    assert pedidos[-1].count("Indicación de quien revisó: Corrección nueva.") == 1
