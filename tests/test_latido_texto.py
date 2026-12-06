"""Pruebas de ``texto_activos`` en ``puente/latido.py``."""

from puente.latido import texto_activos


def test_latido_vivo_sin_ultimo_texto():
    lista = [
        {
            "para": "ChatGPT",
            "segundos": 40.2,
            "desde_ultimo": 12.0,
            "ultimo_texto": "",
            "motivo": "",
            "vivo": True,
        }
    ]
    assert texto_activos(lista) == "⏳ ChatGPT · 40 s · último cambio hace 12 s"


def test_latido_vivo_con_ultimo_texto():
    lista = [
        {
            "para": "ChatGPT",
            "segundos": 40.2,
            "desde_ultimo": 12.0,
            "ultimo_texto": "escribiendo: 300 caracteres",
            "motivo": "",
            "vivo": True,
        }
    ]
    assert (
        texto_activos(lista)
        == "⏳ ChatGPT · 40 s · último cambio hace 12 s (escribiendo: 300 caracteres)"
    )


def test_latido_cortado():
    lista = [
        {
            "para": "ChatGPT",
            "segundos": 95.0,
            "desde_ultimo": 95.0,
            "ultimo_texto": "",
            "motivo": "la IA no respondió",
            "vivo": False,
        }
    ]
    assert texto_activos(lista) == "✗ ChatGPT: la IA no respondió (95 s)"


def test_lista_vacia_y_sin_argumentos():
    assert texto_activos([]) == "Nadie esperando a una IA ahora."
    assert texto_activos() == "Nadie esperando a una IA ahora."


def test_dos_latidos_conserva_el_orden():
    lista = [
        {
            "para": "ChatGPT",
            "segundos": 40.2,
            "desde_ultimo": 12.0,
            "ultimo_texto": "escribiendo: 300 caracteres",
            "motivo": "",
            "vivo": True,
        },
        {
            "para": "Ollama",
            "segundos": 95.0,
            "desde_ultimo": 95.0,
            "ultimo_texto": "",
            "motivo": "la IA no respondió",
            "vivo": False,
        },
    ]
    esperado = "\n".join(
        [
            "⏳ ChatGPT · 40 s · último cambio hace 12 s (escribiendo: 300 caracteres)",
            "✗ Ollama: la IA no respondió (95 s)",
        ]
    )
    assert texto_activos(lista) == esperado
