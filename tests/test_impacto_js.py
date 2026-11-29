"""Pruebas de puente/impacto_js.py (sin git: cada repo se arma en tmp_path)."""

import textwrap

from puente import impacto_js


def _repo(base, archivos):
    for rel, contenido in archivos.items():
        ruta = base / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(textwrap.dedent(contenido), encoding="utf-8")
    return base


def test_import_renombrado_y_llamada(tmp_path):
    _repo(tmp_path, {
        "src/util.ts": """\
            export function sumar(a: number, b: number) {}
        """,
        "src/app.ts": """\
            import { sumar as add } from './util'
            add(1, 2)
        """,
    })
    r = impacto_js.analizar(tmp_path, "src/util.ts", "sumar", impacto_js.archivos(tmp_path))
    assert r["importan"] == [{"archivo": "src/app.ts", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/app.ts", "linea": 2, "codigo": "add(1, 2)"}]


def test_require_y_metodo(tmp_path):
    _repo(tmp_path, {
        "lib/util.js": """\
            function sumar(a, b) { return a + b }
            module.exports = { sumar }
        """,
        "lib/a.js": """\
            const u = require('./util.js')
            u.sumar(3)
        """,
    })
    r = impacto_js.analizar(tmp_path, "lib/util.js", "sumar", impacto_js.archivos(tmp_path))
    assert r["importan"] == [{"archivo": "lib/a.js", "linea": 1}]
    assert r["llaman"] == [{"archivo": "lib/a.js", "linea": 2, "codigo": "u.sumar(3)"}]


def test_js_resuelve_a_ts_y_es_prueba(tmp_path):
    _repo(tmp_path, {
        "src/util.ts": """\
            export function sumar(a, b) { return a + b }
        """,
        "tests/util.test.ts": """\
            import * as m from '../src/util.js'
            m.sumar(1)
        """,
    })
    r = impacto_js.analizar(tmp_path, "src/util.ts", "sumar", impacto_js.archivos(tmp_path))
    assert r["importan"] == [{"archivo": "tests/util.test.ts", "linea": 1}]
    assert r["pruebas"] == ["tests/util.test.ts"]
    assert r["llaman"] == [{"archivo": "tests/util.test.ts", "linea": 2, "codigo": "m.sumar(1)"}]


def test_default_resuelve_index(tmp_path):
    _repo(tmp_path, {
        "src/util/index.js": """\
            export default function util() {}
        """,
        "src/app.js": """\
            import x from './util'
            x()
        """,
    })
    r = impacto_js.analizar(tmp_path, "src/util/index.js", "util", impacto_js.archivos(tmp_path))
    assert r["importan"] == [{"archivo": "src/app.js", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/app.js", "linea": 2, "codigo": "x()"}]


def test_import_dinamico_sin_verificar(tmp_path):
    _repo(tmp_path, {
        "lib/util.js": """\
            export function sumar(a, b) { return a + b }
        """,
        "lib/a.js": """\
            const nombre = './util'
            const u = require(nombre)
        """,
    })
    r = impacto_js.analizar(tmp_path, "lib/util.js", "sumar", impacto_js.archivos(tmp_path))
    assert r["sin_verificar"] == [
        "import dinámico que no se puede seguir sin correr el código (lib/a.js:2)"
    ]


def test_multilinea_y_comentado(tmp_path):
    _repo(tmp_path, {
        "src/util.js": """\
            export function sumar(a, b) { return a + b }
        """,
        "src/app.js": """\
            import {
              sumar,
            } from './util'
            sumar(1)
        """,
        "src/viejo.js": """\
            // import { sumar } from './util'
            const x = 1
        """,
    })
    r = impacto_js.analizar(tmp_path, "src/util.js", "sumar", impacto_js.archivos(tmp_path))
    assert r["importan"] == [{"archivo": "src/app.js", "linea": 1}]
    assert r["llaman"] == [{"archivo": "src/app.js", "linea": 4, "codigo": "sumar(1)"}]


def test_firmas():
    fuente = textwrap.dedent("""\
        export function sumar(a,  b) {
          return a + b
        }
        export const resta = async (x) => x
        export class Caja {
        }
    """)
    assert impacto_js.firmas(fuente) == {
        "sumar": "export function sumar(a, b)",
        "resta": "export const resta = async (x) =>",
        "Caja": "class Caja",
    }


def test_es_prueba():
    assert impacto_js.es_prueba("src/__tests__/a.js")
    assert impacto_js.es_prueba("a.spec.ts")
    assert impacto_js.es_prueba("tests/b.js")
    assert not impacto_js.es_prueba("src/a.js")


def test_archivos_salta_carpetas(tmp_path):
    _repo(tmp_path, {
        "node_modules/x.js": "const a = 1\n",
        "dist/y.js": "const b = 2\n",
        "src/a.js": "const c = 3\n",
    })
    assert impacto_js.archivos(tmp_path) == ["src/a.js"]
