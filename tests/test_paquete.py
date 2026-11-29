"""Pruebas del paquete de contexto sin modelo."""

from puente.paquete import seleccionar


ARCHIVOS = [
    "modulo/accion.py",
    "modulo/otro.py",
    "roto.py",
    "tests/test_accion.py",
]


def _proyecto(tmp_path):
    """Crea un proyecto pequeño con relaciones conocidas."""
    (tmp_path / "modulo").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "modulo/accion.py").write_text(
        '''def calcular_total():
    """Cálculo del importe."""
    return auxiliar()


def auxiliar():
    return 3


def invocar():
    return calcular_total()


def preparar():
    """Facturacion posterior."""
    return 1


def facturacion():
    return 2
''',
        encoding="utf-8",
    )
    (tmp_path / "modulo/otro.py").write_text(
        '''def duplicado():
    return 1


def usar_duplicado():
    return duplicado()
''',
        encoding="utf-8",
    )
    (tmp_path / "modulo/accion.py").write_text(
        (tmp_path / "modulo/accion.py").read_text(encoding="utf-8")
        + "\n\ndef duplicado():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "tests/test_accion.py").write_text(
        '''from modulo.accion import calcular_total


def test_calcular_total():
    assert calcular_total() == 3
''',
        encoding="utf-8",
    )
    (tmp_path / "roto.py").write_text("def roto(:\n", encoding="utf-8")
    return tmp_path


def test_selecciona_palabra_sin_tildes_y_prueba_relacionada(tmp_path):
    repo = _proyecto(tmp_path)

    resultado = seleccionar(repo, "calculo", ARCHIVOS)

    assert "PRINCIPAL modulo/accion.py:1 calcular_total" in resultado
    assert "PRUEBAS: tests/test_accion.py" in resultado


def test_nombre_exacto_gana(tmp_path):
    repo = _proyecto(tmp_path)

    resultado = seleccionar(repo, "facturacion", ARCHIVOS)

    principales = [linea for linea in resultado.splitlines() if linea.startswith("PRINCIPAL")]
    assert principales[0].endswith("facturacion")


def test_un_salto_de_llamadores_y_llamados(tmp_path):
    repo = _proyecto(tmp_path)

    resultado = seleccionar(repo, "calcular_total", ARCHIVOS)

    assert "LLAMAN A calcular_total: modulo/accion.py:10 invocar" in resultado
    assert "LLAMA calcular_total: modulo/accion.py:6 auxiliar" in resultado


def test_nombre_repetido_no_enlaza(tmp_path):
    repo = _proyecto(tmp_path)

    resultado = seleccionar(repo, "usar_duplicado", ARCHIVOS)

    assert "PRINCIPAL modulo/otro.py:5 usar_duplicado" in resultado
    assert "LLAMA usar_duplicado:" not in resultado
    assert "LLAMAN A duplicado:" not in resultado


def test_sintaxis_rota_y_ruta_inexistente_no_rompen(tmp_path):
    repo = _proyecto(tmp_path)

    resultado = seleccionar(repo, "calcular_total", ARCHIVOS + ["no_existe.py"])

    assert "PRINCIPAL modulo/accion.py:1 calcular_total" in resultado


def test_pedido_sin_coincidencias_devuelve_vacio(tmp_path):
    repo = _proyecto(tmp_path)

    assert seleccionar(repo, "xyzw sin relacion", ARCHIVOS) == ""


def test_nunca_supera_el_tope_y_recorta_por_prioridad(tmp_path):
    repo = _proyecto(tmp_path)
    completo = seleccionar(repo, "calcular_total", ARCHIVOS)
    tope = len(completo) - 1

    recortado = seleccionar(repo, "calcular_total", ARCHIVOS, tope_caracteres=tope)

    assert len(recortado) <= tope
    assert "LLAMA calcular_total:" not in recortado
    assert "LLAMAN A calcular_total:" in recortado
    assert "PRUEBAS: tests/test_accion.py" in recortado
    assert all(linea in completo.splitlines() for linea in recortado.splitlines())


def _escribir(repo, ruta, contenido):
    archivo = repo / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido, encoding="utf-8")


def test_receptor_ajeno_no_enlaza(tmp_path):
    _escribir(tmp_path, "modulo/respuesta.py", '''class Respuesta:
    def json(self):
        return {}
''')
    _escribir(tmp_path, "modulo/uso.py", '''def usar():
    return r.json()
''')

    resultado = seleccionar(tmp_path, "usar", ["modulo/respuesta.py", "modulo/uso.py"])

    assert "PRINCIPAL modulo/uso.py:1 usar" in resultado
    assert "LLAMA usar:" not in resultado
    assert "LLAMAN A Respuesta.json:" not in resultado


def test_atributo_de_modulo_enlaza(tmp_path):
    _escribir(tmp_path, "puente/gasto.py", '''def exigir():
    return 1
''')
    _escribir(tmp_path, "modulo/uso.py", '''def ejecutar():
    return gasto.exigir()
''')

    resultado = seleccionar(tmp_path, "ejecutar", ["puente/gasto.py", "modulo/uso.py"])

    assert "LLAMA ejecutar: puente/gasto.py:1 exigir" in resultado


def test_self_enlaza_solo_con_metodo_de_su_clase(tmp_path):
    _escribir(tmp_path, "modulo/servicio.py", '''class Servicio:
    def metodo(self):
        return 1

    def ejecutar(self):
        return self.metodo()


class Otro:
    def metodo(self):
        return 2
''')

    resultado = seleccionar(tmp_path, "ejecutar", ["modulo/servicio.py"])

    assert "LLAMA Servicio.ejecutar: modulo/servicio.py:2 Servicio.metodo" in resultado
    assert "Otro.metodo" not in resultado


def test_prueba_con_modulo_funcion_solo_aparece_en_pruebas(tmp_path):
    _escribir(tmp_path, "modulo/accion.py", '''def calcular_total():
    return 3
''')
    _escribir(tmp_path, "tests/test_accion.py", '''import modulo.accion as accion


def test_calcular_total():
    assert accion.calcular_total() == 3
''')
    archivos = ["modulo/accion.py", "tests/test_accion.py"]

    resultado = seleccionar(tmp_path, "calcular_total", archivos)

    assert "LLAMAN A calcular_total:" not in resultado
    assert "tests/test_accion.py" not in "\n".join(
        linea for linea in resultado.splitlines() if linea.startswith(("LLAMA", "LLAMAN A"))
    )
    assert "PRUEBAS: tests/test_accion.py" in resultado


def test_palabra_ignorada_no_puntua(tmp_path):
    _escribir(tmp_path, "modulo/accion.py", '''def ejecutar():
    """hacer esto."""
    return 1
''')

    assert seleccionar(tmp_path, "hacer", ["modulo/accion.py"]) == ""


def test_descarta_menos_de_cuarenta_por_ciento_del_mayor(tmp_path):
    _escribir(tmp_path, "modulo/accion.py", '''def objetivo():
    return 1


def secundario():
    """objetivo"""
    return 2
''')

    resultado = seleccionar(tmp_path, "objetivo", ["modulo/accion.py"])

    assert "PRINCIPAL modulo/accion.py:1 objetivo" in resultado
    assert "secundario" not in resultado


def test_nombre_exacto_admite_como_maximo_dos_mas_de_su_archivo(tmp_path):
    _escribir(tmp_path, "modulo/principal.py", '''def objetivo():
    return 1


def alfa_beta():
    return 2


def alfa_gamma():
    return 3


def beta_gamma():
    return 4
''')
    _escribir(tmp_path, "modulo/otro.py", '''def alfa_delta():
    return 5
''')
    archivos = ["modulo/principal.py", "modulo/otro.py"]

    resultado = seleccionar(tmp_path, "objetivo alfa beta gamma delta", archivos)

    principales = [linea for linea in resultado.splitlines() if linea.startswith("PRINCIPAL")]
    assert principales[0].endswith("objetivo")
    assert sum("modulo/principal.py" in linea for linea in principales) == 3
    assert "beta_gamma" not in principales
    assert any(linea.endswith("alfa_delta") for linea in principales)
