"""Pruebas de puente/impacto_rust.py: quién usa un archivo o función de Rust.

Cada prueba arma un crate pequeño en tmp_path, sin git y sin cargo: solo se
leen los .rs como texto.
"""

import textwrap

from puente import impacto_rust


def _poner(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(textwrap.dedent(texto).strip("\n"), encoding="utf-8")


def _armar(base, archivos):
    repo = base / "repo"
    _poner(repo / "Cargo.toml", '[package]\nname = "mi-crate"\nversion = "0.1.0"\n')
    for rel, texto in archivos.items():
        _poner(repo / rel, texto)
    return repo


def test_a_importa_y_llama(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod calc;\n",
        "src/calc.rs": """
            pub fn sumar(a: i32, b: i32) -> i32 { a + b }
        """,
        "src/app.rs": """
            use crate::calc::sumar;

            pub fn usa() -> i32 {
                let x = sumar(1, 2);
                x
            }
        """,
    })
    r = impacto_rust.analizar(repo, "src/calc.rs", "sumar",
                              impacto_rust.archivos(repo))
    assert r["importan"] == [{"archivo": "src/app.rs", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/app.rs", "linea": 4,
                            "codigo": "let x = sumar(1, 2);"}]
    assert r["pruebas"] == []


def test_b_use_del_modulo_y_llamada_calificada(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod calc;\n",
        "src/calc.rs": """
            pub fn sumar(a: i32, b: i32) -> i32 { a + b }
        """,
        "src/otro.rs": """
            use crate::calc;

            pub fn usa() -> i32 {
                calc::sumar(4, 5)
            }
        """,
    })
    r = impacto_rust.analizar(repo, "src/calc.rs", "sumar",
                              impacto_rust.archivos(repo))
    assert r["importan"] == [{"archivo": "src/otro.rs", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/otro.rs", "linea": 4,
                            "codigo": "calc::sumar(4, 5)"}]


def test_c_prueba_de_integracion_por_nombre_de_paquete(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod calc;\n",
        "src/calc.rs": """
            pub fn sumar(a: i32, b: i32) -> i32 { a + b }
        """,
        "tests/integra.rs": """
            use mi_crate::calc::sumar;

            #[test]
            fn prueba() {
                assert_eq!(sumar(1, 1), 2);
            }
        """,
    })
    r = impacto_rust.analizar(repo, "src/calc.rs", "sumar",
                              impacto_rust.archivos(repo))
    assert r["importan"] == [{"archivo": "tests/integra.rs", "linea": 1}]
    assert r["llaman"] == [{"archivo": "tests/integra.rs", "linea": 5,
                            "codigo": "assert_eq!(sumar(1, 1), 2);"}]
    assert r["pruebas"] == ["tests/integra.rs"]


def test_d_llamada_en_mod_tests_del_mismo_archivo(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod calc;\n",
        "src/calc.rs": """
            pub fn sumar(a: i32, b: i32) -> i32 {
                a + b
            }

            #[cfg(test)]
            mod tests {
                use super::*;

                #[test]
                fn t() {
                    assert_eq!(sumar(2, 2), 4);
                }
            }
        """,
    })
    r = impacto_rust.analizar(repo, "src/calc.rs", "sumar",
                              impacto_rust.archivos(repo))
    assert r["importan"] == []
    assert r["llaman"] == [{"archivo": "src/calc.rs", "linea": 11,
                            "codigo": "assert_eq!(sumar(2, 2), 4);"}]
    assert r["pruebas"] == ["src/calc.rs"]


def test_e_use_multilinea_y_comentado(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod calc;\n",
        "src/calc.rs": """
            pub fn sumar(a: i32, b: i32) -> i32 { a + b }
            pub fn restar(a: i32, b: i32) -> i32 { a - b }
        """,
        "src/app.rs": """
            use crate::calc::{
                sumar,
                restar,
            };
            // use crate::calc::sumar;
        """,
    })
    r = impacto_rust.analizar(repo, "src/calc.rs", "sumar",
                              impacto_rust.archivos(repo))
    assert r["importan"] == [{"archivo": "src/app.rs", "linea": 1}]


def test_f_super_resuelve_contra_el_modulo_que_importa(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub mod red;\n",
        "src/red/mod.rs": "pub mod cliente;\npub mod conexion;\n",
        "src/red/conexion.rs": "pub fn abrir() {}\n",
        "src/red/cliente.rs": """
            use super::conexion;

            pub fn usa() {
                conexion::abrir();
            }
        """,
    })
    r = impacto_rust.analizar(repo, "src/red/conexion.rs", "abrir",
                              impacto_rust.archivos(repo))
    assert r["importan"] == [{"archivo": "src/red/cliente.rs", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/red/cliente.rs", "linea": 4,
                            "codigo": "conexion::abrir();"}]


def test_g_firmas_normalizadas():
    assert impacto_rust.firmas(
        "pub fn sumar(a: i32,  b: i32) -> i32 {"
    ) == {"sumar": "pub fn sumar(a: i32, b: i32) -> i32"}
    assert impacto_rust.firmas(
        "pub(crate) async fn bajar<T: Clone>(x: T) -> Result<T, E> where T: Send {"
    ) == {"bajar": "pub(crate) async fn bajar<T: Clone>(x: T) -> Result<T, E>"}
    assert impacto_rust.firmas("pub struct Caja {") == {"Caja": "struct Caja"}


def test_h_archivos_salta_target(tmp_path):
    repo = _armar(tmp_path, {
        "src/lib.rs": "pub fn x() {}\n",
        "target/debug/x.rs": "pub fn y() {}\n",
    })
    assert impacto_rust.archivos(repo) == ["src/lib.rs"]
