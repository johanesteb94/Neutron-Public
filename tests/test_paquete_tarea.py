from pathlib import Path

import pytest

from puente import laboratorio, paquete


ARCHIVOS = ["modulo.py"]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "modulo.py").write_text(
        "def exigir_nube():\n    pass\n\n"
        "class NavegadorAsesores:\n    pass\n\n"
        "def registrar():\n    pass\n",
        encoding="utf-8",
    )
    return tmp_path


def test_cita_con_guion_bajo_da_paquete(repo):
    assert "exigir_nube" in paquete.para_tarea(repo, "Revisa exigir_nube", ARCHIVOS)


def test_cita_con_mayuscula_interna_da_paquete(repo):
    assert "NavegadorAsesores" in paquete.para_tarea(repo, "Revisa NavegadorAsesores", ARCHIVOS)


def test_palabra_comun_sin_comillas_da_vacio(repo):
    assert paquete.para_tarea(repo, "para registrar quién", ARCHIVOS) == ""


def test_palabra_comun_entre_comillas_da_paquete(repo):
    assert "registrar" in paquete.para_tarea(repo, "Revisa `registrar`", ARCHIVOS)


def test_nombre_inexistente_da_vacio(repo):
    assert paquete.para_tarea(repo, "Revisa funcion_inexistente", ARCHIVOS) == ""


def test_pedido_sin_cita_da_vacio(repo):
    assert paquete.para_tarea(repo, "Explica el flujo general", ARCHIVOS) == ""


def test_opcion_apagada_no_arma_paquete(repo, monkeypatch):
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "paquete", False)
    monkeypatch.setattr(laboratorio.directorio, "archivos",
                        lambda _: pytest.fail("no debe listar archivos con la opción apagada"))
    t = {"directorio": str(repo), "especificacion": "Revisa `registrar`"}
    assert laboratorio._paquete(object(), 1, t) == ""


def test_error_al_armar_paquete_no_rompe_y_deja_evento(repo, monkeypatch):
    eventos = []
    monkeypatch.setattr(laboratorio.directorio, "archivos", lambda _: (_ for _ in ()).throw(OSError("sin acceso")))
    monkeypatch.setattr(laboratorio.registro, "evento", lambda con, tid, texto: eventos.append(texto))
    t = {"directorio": str(repo), "especificacion": "Revisa `registrar`"}
    assert laboratorio._paquete(object(), 1, t) == ""
    assert eventos == ["ojo: no se pudo armar el paquete (sin acceso)"]


def test_intento_anterior_no_cuenta_como_cita(repo, monkeypatch):
    monkeypatch.setattr(laboratorio.directorio, "archivos", lambda _: ARCHIVOS)
    monkeypatch.setattr(laboratorio.directorio, "_sin_secretos", lambda texto, archivo: texto)
    t = {"directorio": str(repo),
         "especificacion": "Explica el flujo general" + laboratorio.MARCA_INTENTO + "\nRevisa `registrar`"}
    assert laboratorio._paquete(object(), 1, t) == ""
