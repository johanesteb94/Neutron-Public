"""impacto.de_cambio: qué firmas cambió un diff y a quién puede romper (tablero #133). Repos de git en tmp_path."""

import shutil
import subprocess
import textwrap

import pytest

from puente import impacto

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="sin git")


def _poner(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(textwrap.dedent(texto), encoding="utf-8")


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _repo(tmp_path):
    repo = tmp_path / "p"
    _poner(repo / "app" / "__init__.py", "")
    _poner(repo / "app" / "base.py", """
        def hacer(a, b):
            return a + b

        def otra():
            return 2
    """)
    _poner(repo / "app" / "usa.py", """
        from app.base import hacer

        def usar():
            return hacer(1, 2)
    """)
    _poner(repo / "tests" / "test_base.py", """
        from app import base

        def test_hacer():
            assert base.hacer(1, 1) == 2
    """)
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base")
    return repo


def test_firmas_python():
    f = impacto.firmas_python("def f(a, b=1) -> int:\n    pass\nasync def g(*x):\n    pass\nclass C(B):\n    pass\n")
    assert f == {"f": "def f(a, b=1) -> int", "g": "async def g(*x)", "C": "class C(B)"}
    assert impacto.firmas_python("def (:") == {}


def test_sin_cambios_de_firma_es_bien(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "base.py", """
        def hacer(a, b):
            return b + a

        def otra():
            return 3
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "bien" and r["archivos"] == 1
    assert impacto.texto_cambio(r).startswith("Puedes traerlo")


def test_quitar_una_funcion_que_otro_usa_rompe(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "base.py", """
        def otra():
            return 2
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "rompe"
    h = r["hallazgos"][0]
    assert h["simbolo"] == "hacer" and h["tipo"] == "quitada"
    assert {u["archivo"] for u in h["usan"]} >= {"app/usa.py"}
    assert impacto.texto_cambio(r).startswith("No lo traigas: «hacer» de app/base.py se quita")


def test_cambiar_la_firma_pide_revisar_y_nombra_las_pruebas(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "base.py", """
        def hacer(a, b, c):
            return a + b + c

        def otra():
            return 2
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "revisar"
    h = r["hallazgos"][0]
    assert h["antes"] == "def hacer(a, b)" and h["despues"] == "def hacer(a, b, c)"
    assert [u["archivo"] for u in h["usan"]] == ["app/usa.py", "tests/test_base.py"]
    assert h["pruebas"] == ["tests/test_base.py"]
    assert "Revisa esto antes" in impacto.texto_cambio(r)


def test_si_el_diff_arregla_a_quien_llama_no_hay_hallazgo(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "base.py", """
        def hacer(a, b, c=0):
            return a + b + c

        def otra():
            return 2
    """)
    _poner(repo / "app" / "usa.py", """
        from app.base import hacer

        def usar():
            return hacer(1, 2, 3)
    """)
    _poner(repo / "tests" / "test_base.py", """
        from app import base

        def test_hacer():
            assert base.hacer(1, 1, 0) == 2
    """)
    assert impacto.de_cambio(repo)["nivel"] == "bien"


def test_borrar_un_archivo_que_se_importa_rompe(tmp_path):
    repo = _repo(tmp_path)
    (repo / "app" / "base.py").unlink()
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "rompe" and r["hallazgos"][0]["tipo"] == "borrado"
    assert "se borra" in impacto.texto_cambio(r)


def test_archivos_nuevos_y_que_no_son_codigo_no_cuentan(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "nuevo.py", "def x():\n    pass\n")
    _poner(repo / "LEEME.md", "hola\n")
    r = impacto.de_cambio(repo)
    assert r == {"nivel": "bien", "hallazgos": [], "sin_verificar": [], "archivos": 0}


def test_compatible_python():
    c = impacto._compatible_python
    assert c("def f(a, b)", "def f(a, b, c=None)")
    assert c("def f(a, *, x=1)", "def f(a, *, x=1, y=2) -> int")
    assert not c("def f(a, b)", "def f(a, c=1, b=2)")      # se mete en medio: rompe a quien llama por posición
    assert not c("def f(a, b=1)", "def f(a, b)")            # pierde el valor por omisión
    assert not c("def f(a)", "def f(a, b)")                 # uno nuevo obligatorio
    assert not c("def f(a, **kw)", "def f(a)")


def test_agregar_un_parametro_opcional_es_bien(tmp_path):
    repo = _repo(tmp_path)
    _poner(repo / "app" / "base.py", """
        def hacer(a, b, c=0):
            return a + b + c

        def otra():
            return 2
    """)
    assert impacto.de_cambio(repo)["nivel"] == "bien"


def test_una_base_que_no_existe_se_dice(tmp_path):
    repo = _repo(tmp_path)
    with pytest.raises(ValueError, match="No pude comparar"):
        impacto.de_cambio(repo, "HEAD~99")


def _repo_js(tmp_path):
    repo = tmp_path / "web"
    _poner(repo / "src" / "util.ts", """
        export function sumar(a: number, b: number) {
          return a + b;
        }
        export function restar(a: number, b: number) {
          return a - b;
        }
    """)
    _poner(repo / "src" / "app.ts", """
        import { sumar } from './util';

        console.log(sumar(1, 2));
    """)
    _poner(repo / "src" / "__tests__" / "util.test.ts", """
        import * as u from '../util';

        test('suma', () => expect(u.sumar(1, 1)).toBe(2));
    """)
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base")
    return repo


def test_js_quitar_una_funcion_que_otro_archivo_usa_rompe(tmp_path):
    repo = _repo_js(tmp_path)
    _poner(repo / "src" / "util.ts", """
        export function restar(a: number, b: number) {
          return a - b;
        }
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "rompe"
    h = r["hallazgos"][0]
    assert h["simbolo"] == "sumar" and [u["archivo"] for u in h["usan"]][0] == "src/__tests__/util.test.ts"
    assert "src/app.ts" in {u["archivo"] for u in h["usan"]}
    assert h["pruebas"] == ["src/__tests__/util.test.ts"]


def test_js_cambiar_la_firma_pide_revisar(tmp_path):
    repo = _repo_js(tmp_path)
    _poner(repo / "src" / "util.ts", """
        export function sumar(a: number, b: number, c: number) {
          return a + b + c;
        }
        export function restar(a: number, b: number) {
          return a - b;
        }
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "revisar" and r["hallazgos"][0]["despues"].endswith("c: number)")


def test_rust_quitar_una_funcion_con_pruebas_en_el_mismo_archivo(tmp_path):
    repo = tmp_path / "crate"
    _poner(repo / "Cargo.toml", '[package]\nname = "mi-crate"\nversion = "0.1.0"\n')
    _poner(repo / "src" / "lib.rs", "pub mod calc;\npub mod app;\n")
    _poner(repo / "src" / "calc.rs", """
        pub fn sumar(a: i32, b: i32) -> i32 { a + b }

        #[cfg(test)]
        mod tests {
            use super::*;
            #[test]
            fn t() { assert_eq!(sumar(2, 2), 4); }
        }
    """)
    _poner(repo / "src" / "app.rs", """
        use crate::calc::sumar;

        pub fn correr() -> i32 { sumar(1, 2) }
    """)
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base")
    _poner(repo / "src" / "calc.rs", """
        pub fn sumar(a: i64, b: i64) -> i64 { a + b }
    """)
    r = impacto.de_cambio(repo)
    assert r["nivel"] == "revisar" and r["archivos"] == 1
    h = r["hallazgos"][0]
    assert h["despues"] == "pub fn sumar(a: i64, b: i64) -> i64"
    assert [u["archivo"] for u in h["usan"]] == ["src/app.rs"]


def test_analizar_usa_el_analizador_del_lenguaje(tmp_path):
    repo = _repo_js(tmp_path)
    r = impacto.analizar(repo, "src/util.ts:sumar", lecciones_por_proyecto={})
    assert [x["archivo"] for x in r["importan"]] == ["src/__tests__/util.test.ts", "src/app.ts"]
    assert r["pruebas"] == ["src/__tests__/util.test.ts"] and r["modulo"] == ""
    assert "Pruebas:" in impacto.texto(r)
