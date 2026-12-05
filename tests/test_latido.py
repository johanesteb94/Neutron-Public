"""Pruebas de ``puente/latido.py``: tiempo límite, corte por silencio y señales de vida."""

import pytest

from puente.latido import (
    MOTIVO_SILENCIO,
    MOTIVO_TIEMPO,
    Latido,
    activos,
    vigilar,
)


def nuevo(para="ChatGPT", limite=10.0, silencio=3.0):
    """Un Latido con ``inicio`` fijo para poder pasar ``ahora`` a mano sin esperar."""
    return Latido(para=para, limite_s=limite, silencio_s=silencio, inicio=1000.0)


def test_sin_pulsos_corta_por_silencio():
    latido = nuevo()
    assert latido.revisar(latido.inicio + 2) == ""
    assert latido.revisar(latido.inicio + 4) == MOTIVO_SILENCIO
    assert latido.cortado.is_set()


def test_pulso_reciente_evita_el_silencio():
    latido = nuevo()
    latido.ultimo = latido.inicio + 2.5
    assert latido.revisar(latido.inicio + 4) == ""
    assert not latido.cortado.is_set()


def test_limite_duro_gana_con_pulsos_recientes():
    latido = nuevo()
    latido.ultimo = latido.inicio + 10
    assert latido.revisar(latido.inicio + 11) == MOTIVO_TIEMPO
    assert latido.cortado.is_set()


def test_una_vez_cortado_el_pulso_no_lo_revive():
    latido = nuevo()
    assert latido.revisar(latido.inicio + 4) == MOTIVO_SILENCIO
    latido.pulso("progreso tardío")
    assert latido.revisar(latido.inicio + 4) == MOTIVO_SILENCIO
    assert latido.revisar(latido.inicio + 100) == MOTIVO_SILENCIO


def test_vigilar_corta_por_silencio_y_llama_al_cortar_una_vez():
    llamadas = []

    def al_cortar(lat):
        llamadas.append(lat.para)

    with vigilar("ChatGPT", limite_s=10.0, silencio_s=0.1, al_cortar=al_cortar, cada_s=0.02) as latido:
        assert latido.cortado.wait(2) is True
        assert latido.motivo == MOTIVO_SILENCIO
    assert llamadas == ["ChatGPT"]


def test_vigilar_registra_y_desregistra_en_activos():
    assert activos() == []
    with vigilar("ChatGPT", limite_s=10.0, silencio_s=10.0, cada_s=0.02):
        lista = activos()
        assert len(lista) == 1
        assert lista[0]["para"] == "ChatGPT"
        assert lista[0]["vivo"] is True
    assert activos() == []


def test_vigilar_no_propaga_errores_de_al_cortar():
    def al_cortar(lat):
        raise RuntimeError("falla a propósito")

    with vigilar("ChatGPT", limite_s=10.0, silencio_s=0.1, al_cortar=al_cortar, cada_s=0.02) as latido:
        assert latido.cortado.wait(2) is True
        assert latido.motivo == MOTIVO_SILENCIO


def test_limite_o_silencio_no_positivo_lanza_valueerror():
    with pytest.raises(ValueError):
        Latido(para="x", limite_s=0, silencio_s=1.0)
    with pytest.raises(ValueError):
        Latido(para="x", limite_s=1.0, silencio_s=0)


def test_texto_de_uno_vivo_y_de_uno_cortado():
    latido = nuevo()
    assert latido.texto(ahora=latido.inicio).startswith("esperando a ")
    latido.revisar(latido.inicio + 4)
    assert MOTIVO_SILENCIO in latido.texto(ahora=latido.inicio + 4)
