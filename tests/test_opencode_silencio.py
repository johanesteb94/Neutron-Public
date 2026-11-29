from puente.opencode import _motivo_silencio


AHORA = 2_000_000.0


def asistente(edad_s=10, completado=False, contenido=None):
    tiempo = {"created": (AHORA - edad_s) * 1000}
    if completado:
        tiempo["completed"] = (AHORA - 1) * 1000
    if contenido is None:
        contenido = [] if completado else [{"type": "reasoning", "text": ""}]
    return {"type": "assistant", "time": tiempo, "content": contenido}


def decidir(mensajes, sin_avance_s=60, paso_max_s=900, ultimo_avance=AHORA - 61):
    return _motivo_silencio(mensajes, sin_avance_s, paso_max_s, ultimo_avance, AHORA)


def test_paso_abierto_con_silencio_vencido_no_corta():
    assert decidir([asistente()]) is None


def test_paso_abierto_vacio_con_silencio_vencido_corta():
    assert decidir([asistente(contenido=[])]) == "el modelo no dio ninguna señal en 60 s"


def test_paso_cerrado_con_silencio_vencido_corta():
    assert decidir([asistente(completado=True)]) == "el modelo no dio ninguna señal en 60 s"


def test_paso_abierto_mas_alla_del_techo_corta():
    assert decidir([asistente(edad_s=901)], ultimo_avance=AHORA) == "un solo paso lleva 901 s abierto"


def test_paso_abierto_con_herramienta_corriendo_no_corta():
    herramienta = {"type": "tool", "state": {"status": "running"}}
    assert decidir([asistente(contenido=[herramienta])]) is None


def test_sin_asistente_y_silencio_vencido_corta_como_antes():
    assert decidir([]) == "el modelo no dio ninguna señal en 60 s"


def test_techo_cero_deja_el_paso_abierto_sin_limite():
    assert decidir([asistente(edad_s=10_000)], paso_max_s=0) is None


def test_mensaje_sin_time_conserva_la_regla_de_silencio():
    assert decidir([{"type": "assistant"}]) == "el modelo no dio ninguna señal en 60 s"
