"""Pruebas de scripts/publicar.py: la copia limpia para GitHub.

Usan tmp_path como destino (nunca tocan publicacion/neutron real) y una fuente
sintética, para no depender de lo que haya en el repo real.
"""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

import empaquetar
import publicar

DOCS = ("ALCANCE.md", "INSTALAR.md", "USO.md", "SEGURIDAD.md", "CONTRIBUIR.md", "LICENSE")


def _montar(tmp_path, monkeypatch):
    """Fuente sintética + plantilla mínima, y apunta publicar/empaquetar a ellas."""
    src = tmp_path / "src"
    (src / "puente").mkdir(parents=True)
    (src / "puente" / "hola.py").write_text("print('hola')\n", encoding="utf-8")
    internos = ("README.md", "CLAUDE.md", "PLAN.md", "PROGRESO.md", "PLAN_LABORATORIO.md")
    for interno in internos:
        (src / interno).write_text(f"# {interno} interno\n", encoding="utf-8")
    (src / "proyectos.yaml").write_text("privado: true\n", encoding="utf-8")
    plantilla = src / "publicacion" / "plantilla"
    plantilla.mkdir(parents=True)
    (plantilla / "README.md").write_text("# README público\n", encoding="utf-8")
    for nombre in DOCS:
        (plantilla / nombre).write_text(f"# {nombre}\n", encoding="utf-8")
    (plantilla / "gitignore.txt").write_text(".env\n.venv/\n", encoding="utf-8")
    palabras = src / "publicacion" / "palabras-personales.txt"
    palabras.write_text("", encoding="utf-8")

    versionados = {"puente/hola.py", "proyectos.yaml", *internos}
    monkeypatch.setattr(empaquetar, "RAIZ", src)
    monkeypatch.setattr(publicar, "RAIZ", src)
    monkeypatch.setattr(publicar, "PLANTILLA", plantilla)
    monkeypatch.setattr(publicar, "PALABRAS_PERSONALES", palabras)
    monkeypatch.setattr(
        publicar, "_git_ls_files", lambda: [Path(nombre) for nombre in sorted(versionados)])
    return src, plantilla, palabras, versionados


def test_copia_limpia(tmp_path, monkeypatch):
    _montar(tmp_path, monkeypatch)
    destino = tmp_path / "neutron"
    r = publicar.publicar(destino)

    assert r["destino"] == destino.resolve()
    assert r["archivos"] > 0
    assert r["bloqueantes"] == []
    # El README de la plantilla reemplaza al interno.
    assert (destino / "README.md").read_text(encoding="utf-8") == "# README público\n"
    assert not (destino / "proyectos.yaml").exists()  # Neutron lo crea desde proyectos.ejemplo.yaml
    assert (destino / ".gitignore").read_text(encoding="utf-8") == ".env\n.venv/\n"
    assert (destino / "puente" / "hola.py").exists()
    # Lo que NO debe quedar.
    for ausente in (".env", "datos", "worktrees", "memorias-claude", "contexto",
                    "publicacion", "PROGRESO.md", "PLAN.md", "PLAN_LABORATORIO.md", "CLAUDE.md"):
        assert not (destino / ausente).exists(), ausente


def test_llave_falsa_es_bloqueante(tmp_path, monkeypatch):
    src, _, _, versionados = _montar(tmp_path, monkeypatch)
    (src / "puente" / "codigo.py").write_text("LLAVE = 'sk-secreto-123456789'\n", encoding="utf-8")
    versionados.add("puente/codigo.py")
    monkeypatch.setattr(publicar, "_llaves", lambda: ["sk-secreto-123456789"])
    destino = tmp_path / "neutron"
    r = publicar.publicar(destino)
    assert any("contiene una llave" in b for b in r["bloqueantes"])
    assert not destino.exists()  # se borra al haber bloqueantes


def test_correo_y_ruta_son_avisos(tmp_path, monkeypatch):
    src, _, _, versionados = _montar(tmp_path, monkeypatch)
    # El correo se arma con concatenación: así este archivo no contiene un correo
    # literal que la propia revisión de publicar() marcaría como aviso.
    correo = "alguien" + "@" + "example.com"
    ruta = "C:" + "\\" + "Users" + "\\" + "alguien" + "\\" + "proyecto"
    (src / "puente" / "notas.py").write_text(
        f"contacto: {correo}\nruta: {ruta}\n", encoding="utf-8")
    versionados.add("puente/notas.py")
    r = publicar.publicar(tmp_path / "neutron")
    assert r["bloqueantes"] == []
    assert any("correo" in a for a in r["avisos"])
    assert any("ruta" in a for a in r["avisos"])


def test_ruta_escapada_en_codigo_tambien_es_aviso(tmp_path, monkeypatch):
    """Dentro de un .py las rutas van con barras dobles: con una sola barra en la expresión,
    la revisión del repo real daba «0 avisos» habiendo una ruta personal (revisión de Claude)."""
    src, _, _, versionados = _montar(tmp_path, monkeypatch)
    ruta = "C:" + "\\\\" + "Users" + "\\\\" + "alguien" + "\\\\" + "anaconda3"
    (src / "puente" / "doc.py").write_text(f'"""No Python at {ruta}"""\n', encoding="utf-8")
    versionados.add("puente/doc.py")
    r = publicar.publicar(tmp_path / "neutron")
    assert any("ruta" in a for a in r["avisos"])


def test_palabra_personal_bloquea(tmp_path, monkeypatch):
    """Una palabra personal fuera de LICENSE/README no se publica: bloquea y borra la copia."""
    src, _, palabras, versionados = _montar(tmp_path, monkeypatch)
    palabras.write_text("SecretoInterno\n", encoding="utf-8")
    (src / "puente" / "texto.py").write_text("# menciono secretointerno aquí\n", encoding="utf-8")
    versionados.add("puente/texto.py")
    destino = tmp_path / "neutron"
    r = publicar.publicar(destino)
    assert any("palabra personal" in b for b in r["bloqueantes"])
    assert not destino.exists()


def test_palabra_pegada_con_guion_bajo_tambien_bloquea():
    """«nombre_config» cuenta (así se coló un nombre de proyecto en un comentario); dentro
    de otra palabra («nombreteca») no."""
    patron = publicar._patron("Proyectox")
    assert patron.search("'proyectox_config' y paquete")
    assert patron.search("__proyectox__")
    assert not patron.search("proyectoxteca")


def test_el_nombre_del_autor_solo_vale_en_la_licencia(tmp_path, monkeypatch):
    """La firma se permite solo en LICENSE; en README o en código bloquea la copia."""
    src, plantilla, palabras, versionados = _montar(tmp_path, monkeypatch)
    palabras.write_text("=Firma\n=Famosa\n", encoding="utf-8")
    (plantilla / "LICENSE").write_text("Copyright (c) 2026 Firma Famosa\n", encoding="utf-8")
    r = publicar.publicar(tmp_path / "neutron")
    assert r["bloqueantes"] == []

    (plantilla / "README.md").write_text("# Neutron\n\nAutor: Firma Famosa\n", encoding="utf-8")
    r = publicar.publicar(tmp_path / "neutron")
    assert any("palabra personal" in b for b in r["bloqueantes"])

    (plantilla / "README.md").write_text("# Neutron\n", encoding="utf-8")
    (src / "puente" / "otro.py").write_text("# parche de Firma\n", encoding="utf-8")
    versionados.add("puente/otro.py")
    r = publicar.publicar(tmp_path / "neutron")
    assert any("palabra personal" in b for b in r["bloqueantes"])


def test_la_copia_lleva_la_licencia(tmp_path, monkeypatch):
    _montar(tmp_path, monkeypatch)
    destino = tmp_path / "neutron"
    publicar.publicar(destino)
    assert (destino / "LICENSE").exists()
    assert not (destino / "LICENCIA-PENDIENTE.md").exists()


def test_solo_sale_lo_versionado_y_permitido(tmp_path, monkeypatch):
    src, _, _, versionados = _montar(tmp_path, monkeypatch)
    (src / "sin_versionar.py").write_text("x = 1\n", encoding="utf-8")
    (src / "mis-proyectos" / "juego").mkdir(parents=True)
    (src / "borradores").mkdir()
    for d in ("decisiones", "obras", "directorio", "plantillas/encuentro"):
        (src / d).mkdir(parents=True)
    for nombre in ("borradores/panel.html", "borradores/idea.html", "TABLERO.md", "COLABORAR.md", "OBJETIVO.md",
                   "DISENO_NEUTRON_V2.md", "DISENO_OTRO.md", "plan.docx", "mis-proyectos/juego/a.py",
                   "decisiones/ADR-0001.md", "obras/README.md", "directorio/PROYECTO.md",
                   "plantillas/encuentro/a.bat", "Sincronizar.bat", ".env.ejemplo"):
        (src / nombre).write_text("x\n", encoding="utf-8")
        versionados.add(nombre)
    destino = tmp_path / "neutron"
    publicar.publicar(destino)
    for ausente in ("sin_versionar.py", "mis-proyectos", "borradores", "TABLERO.md", "COLABORAR.md",
                    "OBJETIVO.md", "DISENO_NEUTRON_V2.md", "DISENO_OTRO.md", "plan.docx", "decisiones", "obras",
                    "directorio", "plantillas/encuentro", "Sincronizar.bat", ".env.ejemplo"):
        assert not (destino / ausente).exists(), ausente


def test_borra_una_copia_con_archivos_de_solo_lectura(tmp_path):
    copia = tmp_path / "copia" / ".git"
    copia.mkdir(parents=True)
    objeto = copia / "objeto"
    objeto.write_text("x", encoding="utf-8")
    objeto.chmod(0o444)
    publicar._borrar(tmp_path / "copia")
    assert not (tmp_path / "copia").exists()


def test_un_argumento_no_borra_nada(monkeypatch, capsys):
    llamadas = []
    monkeypatch.setattr(publicar, "publicar", lambda *a: llamadas.append(a))
    monkeypatch.setattr(sys, "argv", ["publicar.py", "--help"])
    with pytest.raises(SystemExit):
        publicar._main()
    assert llamadas == [] and "Uso" in capsys.readouterr().out


def test_sin_git_no_publica(monkeypatch):
    def falla(*a, **k):
        raise OSError("sin git")
    monkeypatch.setattr(publicar.subprocess, "run", falla)
    with pytest.raises(RuntimeError):
        publicar._git_ls_files()


def test_llevar_al_repo_publico_sin_historial_del_privado(tmp_path, monkeypatch):
    import subprocess
    import publicar
    equipo = tmp_path / "equipo.yaml"
    equipo.write_text("publicar:\n  nombre: Ana\n  correo: 123+ana@users.noreply.github.com\n", encoding="utf-8")
    monkeypatch.setattr(publicar, "EQUIPO_YAML", equipo)
    copia, repo = tmp_path / "copia", tmp_path / "Neutron-publico"
    (copia / "puente").mkdir(parents=True)
    (copia / "README.md").write_text("hola", encoding="utf-8")
    (copia / "puente" / "a.py").write_text("x = 1\n", encoding="utf-8")
    r = publicar.llevar_al_repo(copia, repo)
    assert r["commit"] and r["cambios"] == 2
    autor = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%an <%ae>"], capture_output=True,
                           text=True).stdout.strip()
    assert autor == "Ana <123+ana@users.noreply.github.com>"
    assert publicar.llevar_al_repo(copia, repo)["commit"] == ""  # sin cambios, sin commit
    (copia / "puente" / "a.py").unlink()
    (copia / "b.md").write_text("nuevo", encoding="utf-8")
    r = publicar.llevar_al_repo(copia, repo)
    assert r["commit"] and not (repo / "puente" / "a.py").exists() and (repo / "b.md").exists()
    assert subprocess.run(["git", "-C", str(repo), "rev-list", "--count", "HEAD"], capture_output=True,
                          text=True).stdout.strip() == "2"


def test_sin_firma_propia_no_se_firma_nada(tmp_path):
    import publicar
    vacio = tmp_path / "equipo.yaml"
    vacio.write_text("persona: Ana\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="noreply"):
        publicar.autor_publico(vacio)
    vacio.write_text("publicar:\n  nombre: Ana\n  correo: neutron@users.noreply.github.com\n", encoding="utf-8")
    with pytest.raises(RuntimeError):  # sin el id: GitHub lo daría a la cuenta «neutron», que es de otra persona
        publicar.autor_publico(vacio)


def test_en_un_wav_se_revisa_lo_que_no_son_muestras():
    def bloque(tipo, datos):
        return tipo + len(datos).to_bytes(4, "little") + datos + b"\0" * (len(datos) % 2)

    def wav(*bloques):
        cuerpo = b"WAVE" + b"".join(bloques)
        return b"RIFF" + len(cuerpo).to_bytes(4, "little") + cuerpo
    muestras, nota = bloque(b"data", b"xAnaPerez"), bloque(b"LIST", b"INFOICMTAnaPerez")
    assert "AnaPerez" not in publicar._texto_wav(wav(muestras))
    assert "AnaPerez" in publicar._texto_wav(wav(muestras, nota))
    assert "AnaPerez" in publicar._texto_wav(wav(muestras) + b"AnaPerez")
    assert "AnaPerez" in publicar._texto_wav(b"no es un wav AnaPerez")


def test_lo_solo_privado_no_sale_en_la_copia():
    m = publicar.MARCA
    texto = f"a\n# {m}inicio\nsecreto\n# {m}fin\nb\nc  # {m}linea\nd\n"
    assert publicar.sin_lo_privado(texto) == "a\nb\nd\n"
    for malo in (f"# {m}inicio\n", f"# {m}fin\n", f"# {m}inicio\n# {m}inicio\n# {m}fin\n"):
        with pytest.raises(ValueError):
            publicar.sin_lo_privado(malo)


