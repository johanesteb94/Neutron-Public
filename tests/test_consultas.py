"""Tests para registrar_consulta (servidor_mcp.py): dos asesores con el mismo tema
y fecha no se pisan entre sí.""" 

import anyio

from puente import registro
import servidor_mcp


def _registrar(proyecto, asesor, tema, respuesta):
    return anyio.run(servidor_mcp.registrar_consulta,
                     proyecto, asesor, tema, "pregunta", respuesta, "decision")


def test_dos_consultas_del_mismo_tema_no_se_pisan(tmp_path, monkeypatch):
    """Dos consultas con el mismo proyecto, tema y fecha crean dos archivos distintos
    y cada uno conserva su asesor."""
    monkeypatch.setattr(servidor_mcp, "BANDEJA", tmp_path / "bandeja")
    monkeypatch.setattr(servidor_mcp, "RAIZ", tmp_path)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "exigir_nube", lambda proyecto="": proyecto)
    monkeypatch.setattr(registro, "DATOS", tmp_path)

    _registrar("proyecto", "ChatGPT", "tema", "respuesta de ChatGPT")
    _registrar("proyecto", "DeepSeek", "tema", "respuesta de DeepSeek")

    bandeja = tmp_path / "bandeja"
    archivos = sorted(bandeja.glob("*.md"))
    assert len(archivos) == 2
    nombres = [a.name for a in archivos]
    assert nombres[0] != nombres[1]
    assert any(n.endswith("-2.md") for n in nombres)

    contenidos = "".join(a.read_text(encoding="utf-8") for a in archivos)
    assert "Asesor: ChatGPT" in contenidos
    assert "Asesor: DeepSeek" in contenidos

    # La fila de la tabla consultas guarda el nombre real usado.
    con = registro.conectar()
    filas = registro.consultas(con)
    assert len(filas) == 2
    por_asesor = {f["asesor"]: f for f in filas}
    assert set(por_asesor) == {"ChatGPT", "DeepSeek"}
    assert por_asesor["DeepSeek"]["archivo"].endswith("-2.md")
