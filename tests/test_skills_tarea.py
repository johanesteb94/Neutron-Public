"""Skills a demanda para OpenCode: solo las que pide la tarea, con un índice corto y la skill copiada a su carpeta."""

from pathlib import Path

from puente import skills_tarea as st


def _skills(tmp_path: Path) -> list[dict]:
    salida = []
    for nombre, desc in (("video-por-codigo", "videos y animaciones por código"),
                         ("diseno", "diseño visual de páginas"),
                         ("desarrollo-seguro", "seguridad, contraseñas y llaves")):
        carpeta = tmp_path / "skill" / nombre
        carpeta.mkdir(parents=True)
        (carpeta / "SKILL.md").write_text(f"---\nname: {nombre}\ndescription: {desc}\n---\n# {nombre}\n", encoding="utf-8")
        (carpeta / "extra.md").write_text("detalle", encoding="utf-8")
        salida.append({"nombre": nombre, "descripcion": desc, "carpeta": carpeta})
    return salida


# Vectores de juguete: una dimensión por tema. El pedido apunta al tema que nombra.
TEMAS = ("video", "diseño", "seguridad")


def _vectores(textos, modelo):
    return [[1.0 if tema in t.lower() else 0.05 for tema in TEMAS] for t in textos]


def test_elige_la_que_se_parece_y_ninguna_si_no_hace_falta(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "CACHE", tmp_path / "cache.json")
    skills = _skills(tmp_path)
    [e] = st.elegir("haz un video del logo", skills, _vectores)
    assert e["nombre"] == "video-por-codigo" and e["motivo"] == "se parece al encargo"
    assert st.elegir("arregla el cálculo de la tasa", skills, _vectores) == []


def test_la_nombrada_entra_siempre_aunque_no_haya_ollama(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "CACHE", tmp_path / "cache.json")

    def sin_ollama(textos, modelo):
        raise ConnectionError("apagado")
    [e] = st.elegir("Usa la skill diseno para el boceto", _skills(tmp_path), sin_ollama)
    assert e == {"nombre": "diseno", "motivo": "la nombra el encargo", "puntaje": 1.0}


def test_preparar_copia_la_skill_y_devuelve_un_indice_corto(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "CACHE", tmp_path / "cache.json")
    copia = tmp_path / "copia"
    copia.mkdir()
    indice, elegidas = st.preparar(copia, "un video corto", _skills(tmp_path), _vectores)
    assert [e["nombre"] for e in elegidas] == ["video-por-codigo"]
    assert (copia / ".neutron" / "skills" / "video-por-codigo" / "SKILL.md").is_file()
    assert (copia / ".neutron" / "skills" / "video-por-codigo" / "extra.md").is_file()
    assert ".neutron/skills/video-por-codigo/SKILL.md" in indice and "diseno" not in indice
    assert len(indice) < 600


def test_las_descripciones_se_guardan_y_no_se_piden_dos_veces(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "CACHE", tmp_path / "cache.json")
    pedidos = []

    def contar(textos, modelo):
        pedidos.append(len(textos))
        return _vectores(textos, modelo)
    skills = _skills(tmp_path)
    st.elegir("un video", skills, contar)
    st.elegir("otro video", skills, contar)
    assert pedidos == [1, 3, 1]   # consulta, las 3 descripciones (una vez) y la segunda consulta


def test_apagado_por_config(tmp_path, monkeypatch):
    monkeypatch.setitem(st.CONFIG, "skills_tarea", {"activo": False})
    assert st.preparar(tmp_path, "un video", _skills(tmp_path), _vectores) == ("", [])


def test_catalogo_real_trae_solo_las_candidatas():
    nombres = {s["nombre"] for s in st.catalogo()}
    assert nombres <= set(st.CANDIDATAS) and "video-por-codigo" in nombres and "neutron" not in nombres


def _con_estilos(tmp_path: Path, monkeypatch) -> list[dict]:
    """Las skills de juguete más las de diseño de video y un catálogo de dos estilos."""
    monkeypatch.setattr(st, "CACHE", tmp_path / "cache.json")
    skills = _skills(tmp_path)
    for nombre in ("direccion-de-arte", "estilos-visuales", "control-visual"):
        carpeta = tmp_path / "skill" / nombre
        carpeta.mkdir(parents=True)
        (carpeta / "SKILL.md").write_text(f"---\nname: {nombre}\ndescription: {nombre}\n---\n", encoding="utf-8")
        skills.append({"nombre": nombre, "descripcion": nombre, "carpeta": carpeta})
    estilos = tmp_path / "skill" / "estilos-visuales" / "estilos"
    estilos.mkdir()
    for e in ("plano-tecnico", "papel-tactil", "_plantilla"):
        (estilos / f"{e}.md").write_text(f"# {e}", encoding="utf-8")
    monkeypatch.setattr(st, "ESTILOS", estilos)
    return skills


def test_video_trae_direccion_de_arte_y_control_visual(tmp_path, monkeypatch):
    skills = _con_estilos(tmp_path, monkeypatch)
    nombres = [e["nombre"] for e in st.elegir("usa video-por-codigo para el promo", skills, lambda t, m: 1 / 0)]
    assert nombres[0] == "video-por-codigo"
    assert {"direccion-de-arte", "control-visual", "estilos-visuales"} <= set(nombres)


def test_las_nombradas_entran_todas_aunque_pasen_del_maximo(tmp_path, monkeypatch):
    skills = _con_estilos(tmp_path, monkeypatch)
    texto = "skills: diseno, desarrollo-seguro, video-por-codigo"
    nombres = {e["nombre"] for e in st.elegir(texto, skills, lambda t, m: 1 / 0)}
    assert {"diseno", "desarrollo-seguro", "video-por-codigo"} <= nombres


def test_estilo_pedido_se_reconoce_con_o_sin_guion_y_tilde(tmp_path, monkeypatch):
    _con_estilos(tmp_path, monkeypatch)
    assert st.estilos_disponibles() == ["papel-tactil", "plano-tecnico"]
    assert st.estilo_pedido("estilo: plano-tecnico") == "plano-tecnico"
    assert st.estilo_pedido("hazlo en Papel Táctil, por favor") == "papel-tactil"
    assert st.estilo_pedido("con nuestro estilo propio") == "propio"
    assert st.estilo_pedido("un video bonito") == ""


def test_con_un_estilo_pedido_se_copia_solo_ese_archivo(tmp_path, monkeypatch):
    skills = _con_estilos(tmp_path, monkeypatch)
    copia = tmp_path / "copia"
    indice, elegidas = st.preparar(copia, "video del logo, estilo: plano-tecnico", skills, lambda t, m: 1 / 0)
    assert "estilos-visuales" in {e["nombre"] for e in elegidas}
    copiados = sorted(p.name for p in (copia / ".neutron/skills/estilos-visuales/estilos").iterdir())
    assert copiados == ["plano-tecnico.md"]
    assert "estilos/plano-tecnico.md (EL estilo de esta pieza)" in indice
    # Estilo propio: va la plantilla para llenarla con la identidad del proyecto.
    indice, _ = st.preparar(copia, "estilo propio del proyecto", skills, lambda t, m: 1 / 0)
    assert sorted(p.name for p in (copia / ".neutron/skills/estilos-visuales/estilos").iterdir()) == ["_plantilla.md"]
    assert "_plantilla.md" in indice
