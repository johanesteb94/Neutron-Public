import subprocess

from puente import directorio, opencode, privacidad, registro, tablero


def _repo(tmp_path, archivos=20):
    tmp_path.mkdir(exist_ok=True)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for i in range(archivos):
        (tmp_path / f"modulo_{i}.py").write_text(f'"""Módulo {i}."""\n', encoding="utf-8")
    largo = '"""Cuenta el gasto."""\n\n\ndef tope_diario():\n    """Frena al llegar al tope."""\n' + "    pass\n" * 90
    (tmp_path / "gasto.py").write_text(largo, encoding="utf-8")
    (tmp_path / ".env").write_text("LLAVE=secreta\n", encoding="utf-8")
    (tmp_path / "guia.md").write_text("# Cómo instalar\n\n## Paso uno\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A", "-f"], check=True)
    return tmp_path


def test_preparar_deja_indice_y_nota_sin_llaves_y_git_no_lo_ve(tmp_path):
    repo = _repo(tmp_path)
    assert directorio.preparar(repo)["notas"] == 1
    indice = (repo / directorio.CARPETA / "INDICE.md").read_text(encoding="utf-8")
    assert "gasto.py (" in indice and "Cuenta el gasto." in indice and "guia.md" in indice
    assert ".env" not in indice
    nota = (repo / directorio.CARPETA / "gasto.py.md").read_text(encoding="utf-8")
    assert "- 4: tope_diario · Frena al llegar al tope." in nota
    estado = subprocess.run(["git", "-C", str(repo), "status", "--short"], capture_output=True, text=True).stdout
    assert ".neutron" not in estado


def test_preparar_quita_la_nota_de_un_archivo_que_ya_no_existe(tmp_path):
    repo = _repo(tmp_path)
    directorio.preparar(repo)
    subprocess.run(["git", "-C", str(repo), "rm", "-q", "-f", "gasto.py"], check=True)
    directorio.preparar(repo)
    assert not (repo / directorio.CARPETA / "gasto.py.md").exists()


def test_proyecto_chico_no_lleva_mapa_ni_instruccion(tmp_path):
    repo = _repo(tmp_path, archivos=3)
    assert directorio.preparar(repo) is None
    assert directorio.nota(repo) == ""


def test_una_llave_en_un_comentario_no_llega_al_mapa(tmp_path):
    repo = _repo(tmp_path)
    (repo / "pegada.py").write_text('"""Usa sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789."""\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    directorio.preparar(repo)
    assert "abcdefghijklmnop" not in (repo / directorio.CARPETA / "INDICE.md").read_text(encoding="utf-8")


def test_archivo_roto_sale_sin_detalle_y_no_frena(tmp_path):
    repo = _repo(tmp_path)
    (repo / "roto.py").write_text("def (:\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    assert directorio.preparar(repo)
    assert "roto.py (" in (repo / directorio.CARPETA / "INDICE.md").read_text(encoding="utf-8")


def test_buscar_ignora_tildes_y_dice_la_linea(tmp_path):
    repo = _repo(tmp_path)
    assert "gasto.py - 4: tope_diario" in directorio.buscar(repo, "FRENA tope")
    assert "guia.md" in directorio.buscar(repo, "como instalar")
    assert "Nada con" in directorio.buscar(repo, "xyzzy")


def test_abrir_el_mapa_no_gasta_el_tope_de_archivos():
    def leer(ruta):
        return {"type": "tool", "state": {"input": {"filePath": ruta}}}
    c = opencode.contar([{"type": "assistant", "tokens": {}, "content": [leer("C:\\w\\.neutron\\mapa\\INDICE.md"), leer("a.py")]}], True)
    assert c["archivos"] == ["a.py"]


def test_memoria_lleva_decisiones_y_tareas_del_proyecto_pero_no_a_la_persona(monkeypatch, tmp_path):
    repo = _repo(tmp_path / "repo")
    carpeta = tmp_path / "llevar" / "demo"
    carpeta.mkdir(parents=True)
    (carpeta / "decision.md").write_text("---\nname: d\nmetadata:\n  type: project\n---\nNVIDIA salió de la escalera.\n", encoding="utf-8")
    (carpeta / "perfil.md").write_text("---\nname: p\nmetadata:\n  type: user\n---\nVive en Bogotá.\n", encoding="utf-8")
    monkeypatch.setattr(directorio.memoria, "LLEVAR", tmp_path / "llevar")
    con = _base(monkeypatch, tmp_path)
    registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo="Escalera sin NVIDIA", ejecutor="x", modelo="x",
                         especificacion="quitar nvidia", directorio=str(repo))
    registro.nueva_tarea(con, proyecto="otro", tipo="codigo", titulo="Escalera de otro", ejecutor="x", modelo="x",
                         especificacion="escalera ajena", directorio=str(repo))
    directorio.preparar(repo, "demo", "escalera")
    texto = (repo / directorio.CARPETA / "MEMORIA.md").read_text(encoding="utf-8")
    assert "NVIDIA salió" in texto and "Escalera sin NVIDIA" in texto
    assert "Bogotá" not in texto and "Escalera de otro" not in texto
    assert "MEMORIA.md" in directorio.nota(repo)


def _base(monkeypatch, tmp_path):
    monkeypatch.setattr(registro, "DATOS", tmp_path)  # sin esto escribe en la base real (pasó el 2026-11-02)
    monkeypatch.setattr(tablero, "exportar_md", lambda *a, **k: None)
    return tablero.conectar()


def test_tablero_buscar_sin_tildes_en_notas_y_con_estado(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path)
    uno = tablero.agregar("Búsqueda rápida", "detalle")
    dos = tablero.agregar("Otra cosa", "nada")
    tablero.nota(dos, "claude", "aquí se habló de la mudanza")
    assert tablero.buscar("busqueda")[0]["clave"] == f"#{uno}"
    assert tablero.buscar("mudanza")[0]["clave"] == f"#{dos}"
    assert tablero.buscar("mudanza", "hecha") == []
    assert tablero.buscar("()*\"") == []


def test_tablero_buscar_cae_a_cualquier_palabra_si_no_estan_todas(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path)
    uno = tablero.agregar("Instalador de Windows", "")
    assert [h["clave"] for h in tablero.buscar("instalador linux")] == [f"#{uno}"]


def test_tablero_buscar_no_le_muestra_solo_local_a_un_cliente_de_nube(monkeypatch, tmp_path):
    con = _base(monkeypatch, tmp_path)
    registro.nueva_tarea(con, proyecto="privado", tipo="codigo", titulo="vault secreto", ejecutor="x", modelo="x",
                         especificacion="tema vault", directorio=str(tmp_path))
    monkeypatch.setattr(privacidad, "proyectos", lambda: {"privado": {"privacidad": "solo_local"}})
    assert tablero.buscar("vault")
    monkeypatch.setenv("NEUTRON_CLIENTE", "opencode")
    assert tablero.buscar("vault") == []


def test_en_una_copia_de_trabajo_git_no_lo_ve_y_se_puede_quitar(tmp_path):
    repo = _repo(tmp_path / "repo")
    identidad = ["-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.test"]
    subprocess.run(["git", "-C", str(repo), *identidad, "commit", "-q", "-m", "base"], check=True)
    copia = tmp_path / "copia"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "tarea", str(copia)], check=True)
    assert directorio.preparar(copia)
    estado = subprocess.run(["git", "-C", str(copia), "status", "--short"], capture_output=True, text=True).stdout
    assert estado == ""
    subprocess.run(["git", "-C", str(repo), "worktree", "remove", str(copia)], check=True)
    assert not copia.exists()
