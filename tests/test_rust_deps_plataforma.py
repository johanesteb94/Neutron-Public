"""Dependencias de Rust declaradas por plataforma en Cargo.toml. Sin red y sin cargo."""

import textwrap
import tomllib

from puente.ecosistemas import rust


def _doc(texto: str) -> dict:
    return tomllib.loads(textwrap.dedent(texto))


def test_deps_incluye_plataformas():
    doc = _doc(
        """
        [dependencies]
        serde = "1.0"

        [target.'cfg(windows)'.dependencies]
        winapi = { version = "0.3", features = ["winuser"] }

        [target.x86_64-unknown-linux-gnu.dev-dependencies]
        nix = "0.29"
        """
    )
    deps = rust._deps(doc)
    assert "serde" in deps
    assert "winapi" in deps
    assert "nix" in deps


def test_deps_sin_target_igual_que_antes():
    doc = _doc(
        """
        [dependencies]
        serde = "1.0"

        [dev-dependencies]
        tempfile = "3"
        """
    )
    deps = rust._deps(doc)
    assert deps == {"serde": "1.0", "tempfile": "3"}


def test_deps_target_con_valor_que_no_es_dict_no_falla():
    doc = {"dependencies": {"serde": "1.0"}, "target": {"cfg(unix)": 5}}
    deps = rust._deps(doc)
    assert deps == {"serde": "1.0"}
