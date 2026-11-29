"""dependencias_seguras con npm y crates.io (tablero #135): lockfile, OSV por ecosistema, nombres parecidos y
paquetes recién publicados. Sin red: clientes guionados."""

import json
from datetime import datetime, timedelta, timezone

from puente import dependencias_seguras as ds


class _Resp:
    def __init__(self, datos):
        self._datos = datos

    def raise_for_status(self):
        return None

    def json(self):
        return self._datos


class _Cliente:
    """OSV por post; los registros por get (creado hace `dias`)."""

    def __init__(self, vulns=None, dias=400):
        self.vulns = vulns or {}
        self.dias = dias
        self.consultas = []
        self.gets = []

    def post(self, url, json=None, timeout=None):
        self.consultas = json["queries"]
        return _Resp({"results": [{"vulns": [{"id": i} for i in self.vulns.get(q["package"]["name"], [])]}
                                  for q in json["queries"]]})

    def get(self, url, timeout=None, headers=None):
        self.gets.append(url)
        fecha = (datetime.now(timezone.utc) - timedelta(days=self.dias)).isoformat()
        return _Resp({"time": {"created": fecha}, "crate": {"created_at": fecha}})


def _lock_npm(carpeta, versiones):
    paquetes = {"": {"name": "web"}}
    paquetes.update({f"node_modules/{n}": {"version": v} for n, v in versiones.items()})
    (carpeta / "package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": paquetes}),
                                               encoding="utf-8")


def test_npm_toma_la_version_del_lockfile_y_consulta_osv_npm(tmp_path):
    _lock_npm(tmp_path, {"express": "4.21.0", "@types/node": "20.1.0"})
    cliente = _Cliente(vulns={"express": ["GHSA-xxxx"]})
    r = ds.revisar(["npm: express@^4.21.0", "npm: @types/node@^20"], cliente=cliente, directorio=tmp_path)
    assert {(q["package"]["name"], q["package"]["ecosystem"], q["version"]) for q in cliente.consultas} == {
        ("express", "npm", "4.21.0"), ("@types/node", "npm", "20.1.0")}
    assert any("express 4.21.0: 1 vulnerabilidad conocida (GHSA-xxxx)" in a for a in r["alertas"])
    assert not any("lockfile" in a or "no hay" in a for a in r["alertas"])


def test_cargo_lee_cargo_lock(tmp_path):
    (tmp_path / "Cargo.lock").write_text('version = 3\n\n[[package]]\nname = "serde"\nversion = "1.0.210"\n',
                                         encoding="utf-8")
    cliente = _Cliente()
    r = ds.revisar(["cargo: serde 1.0"], cliente=cliente, directorio=tmp_path)
    assert cliente.consultas == [{"package": {"name": "serde", "ecosystem": "crates.io"}, "version": "1.0.210"}]
    assert r["alertas"] == [] and r["paquetes"][0]["ecosistema"] == "crates.io"


def test_sin_lockfile_se_pide_uno_y_no_se_consulta_osv(tmp_path):
    cliente = _Cliente()
    r = ds.revisar(["npm: express@^4.21.0", "npm: chalk@^5"], cliente=cliente, directorio=tmp_path)
    avisos = [a for a in r["alertas"] if "no hay package-lock.json" in a]
    assert len(avisos) == 1 and cliente.consultas == []
    # Una versión exacta en el manifiesto sí se puede revisar sin lockfile.
    ds.revisar(["npm: express@4.21.0"], cliente=cliente, directorio=tmp_path)
    assert cliente.consultas[0]["version"] == "4.21.0"


def test_paquete_que_no_esta_en_el_lockfile(tmp_path):
    _lock_npm(tmp_path, {"express": "4.21.0"})
    r = ds.revisar(["npm: lodash@^4"], cliente=_Cliente(), directorio=tmp_path)
    assert any("lodash (npm) no aparece en el lockfile" in a for a in r["alertas"])


def test_nombres_parecidos_por_ecosistema(tmp_path):
    _lock_npm(tmp_path, {"expres": "1.0.0", "react": "18.3.1"})
    r = ds.revisar(["npm: expres@1.0.0", "npm: react@18.3.1"], cliente=_Cliente(), directorio=tmp_path)
    assert any("expres se parece a express" in a for a in r["alertas"])
    assert not any(a.startswith("react se parece") for a in r["alertas"])
    r = ds.revisar(["cargo: serde_jsn =1.0.1"], cliente=_Cliente(), directorio=tmp_path)
    assert any("serde_jsn se parece a serde_json" in a for a in r["alertas"])


def test_paquete_recien_publicado(tmp_path):
    _lock_npm(tmp_path, {"utilito": "0.0.1"})
    cliente = _Cliente(dias=3)
    r = ds.revisar(["npm: utilito@^0.0.1"], cliente=cliente, directorio=tmp_path)
    assert any("utilito se publicó hace 3 día(s)" in a for a in r["alertas"])
    assert cliente.gets == ["https://registry.npmjs.org/utilito"]
    viejo = ds.revisar(["npm: utilito@^0.0.1"], cliente=_Cliente(dias=900), directorio=tmp_path)
    assert not any("se publicó hace" in a for a in viejo["alertas"])


def test_solo_local_no_sale_a_la_red(tmp_path):
    _lock_npm(tmp_path, {"express": "4.21.0"})
    cliente = _Cliente(dias=1)
    r = ds.revisar(["npm: express@^4"], cliente=cliente, consultar_red=False, directorio=tmp_path)
    assert cliente.consultas == [] and cliente.gets == []
    assert any("solo_local" in a for a in r["alertas"])


def test_versiones_bloqueadas_en_subcarpeta_y_lockfile_v1(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "package-lock.json").write_text(json.dumps({"dependencies": {"vue": {"version": "3.4.0"}}}),
                                           encoding="utf-8")
    assert ds.versiones_bloqueadas(tmp_path)["npm"] == {"vue": "3.4.0"}
    assert ds.versiones_bloqueadas(None) == {"npm": {}, "cargo": {}}
