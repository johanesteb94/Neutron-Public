"""`neutron analitica`: el centro de analítica desde la terminal, para analistas (2026-12-15).

Fachada como `puente/cli.py`: NO hay reglas propias. Cada acción llama a `acciones.ejecutar`, la MISMA función
que usa la herramienta MCP `analitica` (cifras con código, «verificada» antes de relacionar, anonimización con la
bóveda fuera del proyecto, privacidad del cliente). Lo único distinto es la comodidad y aprobar:

- la carpeta actual es el proyecto (`--proyecto` para otra o un nombre registrado);
- si el proyecto tiene una sola fuente, no hay que nombrarla;
- `--json` en `estado` y `resumen` (para encadenar con scripts, notebooks o Power BI);
- solo carga la analítica (no el servidor MCP): arranca en menos de un segundo;
- `aprobar` es de una PERSONA: solo corre en una terminal interactiva (con alguien en el teclado), nunca si quien
  llama se declaró una IA (`--como codex`) o corre dentro de una tarea, y pide escribir el nombre de la fuente.
  Una IA que corre comandos no tiene consola interactiva; no es infalible, pero no se salta por accidente y queda
  registrado quién aprobó. La otra vía sigue igual: el panel, pestaña «Por aprobar».

  neutron-mcp.exe analitica cargar encuesta.csv --periodo 2026-1
  neutron-mcp.exe analitica anonimizar [--nombres nombres.txt]
  neutron-mcp.exe analitica validar [--poblacion poblacion.csv --estratos sede,jornada]
  neutron-mcp.exe analitica revisar --nota @revision.md            (lo escribe una IA)
  neutron-mcp.exe analitica aprobar [--excluir 12,40]              (lo decide una persona, en su consola)
  neutron-mcp.exe analitica relacionar grupos --x sede --y p3
  neutron-mcp.exe analitica resumen p1_claridad --json
  neutron-mcp.exe analitica exportar                               (modelo estrella para Power BI)
  neutron-mcp.exe analitica estado [--json]

Sin empaquetar: `.venv\\Scripts\\python.exe scripts\\mcp_neutron.py analitica ...`
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

USO = __doc__.split("\n\n", 2)[2].split("Sin empaquetar")[0].strip()

# Las acciones que trabajan sobre una fuente (las demás no la necesitan).
_CON_FUENTE = {"anonimizar", "codificar", "muestra", "ponderar", "validar", "revisar", "aprobar", "relacionar",
               "resumen", "exportar"}
# Quien se declara así es una persona en su terminal; cualquier otro nombre es una IA o un programa.
_PERSONAS = {"", "terminal"}


class ErrorCli(ValueError):
    """Un comando mal escrito o que no puede correr así: se explica y sale con código 2."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ErrorCli(message)


def _valor(texto: str) -> str:
    """`@archivo` lee el valor de un archivo (notas largas), como en la CLI general."""
    if texto and texto.startswith("@") and len(texto) > 1:
        ruta = Path(texto[1:])
        if not ruta.is_file():
            raise ErrorCli(f"No encuentro el archivo {ruta}.")
        return ruta.read_text(encoding="utf-8", errors="replace")
    return texto


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="neutron analitica", add_help=False,
                description="Centro de analítica local: de encuestas a datos que se pueden defender.")
    comun = _Parser(add_help=False)
    comun.add_argument("--proyecto", default="", help="carpeta o nombre registrado (por omisión, la carpeta actual)")
    comun.add_argument("--fuente", default="", help="fuente a usar (si el proyecto tiene una sola, no hace falta)")
    comun.add_argument("--json", action="store_true", help="salida en JSON (estado y resumen)")
    sub = p.add_subparsers(dest="accion", parser_class=_Parser)

    def accion(nombre, ayuda):
        return sub.add_parser(nombre, parents=[comun], help=ayuda, add_help=False)

    accion("estado", "fuentes, avance y el siguiente paso de cada una")
    a = accion("cargar", "CSV o Excel de origen (nunca un PDF)")
    a.add_argument("archivo")
    a.add_argument("--periodo", default="")
    a = accion("anonimizar", "quita correos, celulares, cédulas y nombres; seudónimos en la bóveda")
    a.add_argument("--nombres", default="", help="archivo .txt con un nombre por línea")
    a = accion("codificar", "respuestas abiertas con el libro de códigos y un modelo local")
    a.add_argument("columna")
    a.add_argument("--libro", required=True)
    a.add_argument("--modelo", default="")
    a.add_argument("--tope", type=int, default=0)
    a = accion("muestra", "CSV a ciegas para que dos personas codifiquen")
    a.add_argument("columna")
    a.add_argument("--n", type=int, default=200)
    a = accion("revision", "carga la muestra revisada: kappa y F1")
    a.add_argument("muestra")
    a.add_argument("archivo")
    a.add_argument("--libro", required=True)
    a = accion("ponderar", "pesos N_h/n_h contra la población")
    a.add_argument("--estratos", required=True)
    a.add_argument("--poblacion", required=True)
    a = accion("validar", "las revisiones automáticas; deja el informe")
    a.add_argument("--poblacion", default="")
    a.add_argument("--estratos", default="")
    a = accion("revisar", "la revisión escrita de una IA")
    a.add_argument("--nota", required=True, help="texto o @archivo")
    a = accion("aprobar", "lo decide una persona, en su consola")
    a.add_argument("--excluir", default="", help="filas separadas por coma")
    a = accion("relacionar", "depende | juntas | grupos | cuanto | tema")
    a.add_argument("pregunta")
    a.add_argument("--x", default="")
    a.add_argument("--y", default="")
    a.add_argument("--tema", default="")
    a.add_argument("--aun-asi", dest="aun_asi", action="store_true",
                   help="usar datos sin verificar (solo si la persona lo acepta)")
    a = accion("resumen", "media simple y ponderada; no aplica y no responde aparte")
    a.add_argument("columna")
    accion("exportar", "modelo estrella en Parquet, CSV y SQLite para Power BI")
    return p


def _a_terminal(texto: str) -> str:
    """Los mensajes de `acciones` nombran los parámetros del MCP; en la terminal se dicen como opciones."""
    return (texto.replace("(aun_asi=True)", "(--aun-asi)").replace("aun_asi=True", "--aun-asi")
            .replace("accion=aprobar", "«aprobar»").replace("accion=revisar, nota=…", "«revisar --nota …»")
            .replace("accion=validar", "«validar»").replace("accion=«cargar»", "«cargar archivo.csv»"))


def _cliente() -> str:
    return (os.environ.get("NEUTRON_CLIENTE") or "terminal").strip().lower()


def _fuente(con, pedida: str, accion: str) -> str:
    """La fuente pedida o, si no se nombró, la única del proyecto."""
    import puente.analitica as an
    from puente.analitica import acciones
    if pedida:
        return an.fuente_id(pedida)
    if accion not in _CON_FUENTE:
        return ""
    fuentes = [f["fuente"] for f in acciones.estado_fuentes(con)]
    if len(fuentes) == 1:
        return fuentes[0]
    if not fuentes:
        raise ErrorCli("El proyecto no tiene fuentes todavía: empieza con «cargar archivo.csv».")
    raise ErrorCli(f"Hay {len(fuentes)} fuentes ({', '.join(fuentes)}): di cuál con --fuente.")


def puede_aprobar(entrada=None, salida=None) -> str:
    """"" si aquí puede aprobar una persona; si no, el motivo. Se separa para probarlo."""
    from puente import config
    entrada = sys.stdin if entrada is None else entrada
    salida = sys.stdout if salida is None else salida
    if _cliente() not in _PERSONAS:
        return (f"quien llama se declaró «{_cliente()}»: aprobar es de una persona, nunca de una IA. "
                "Que la persona lo haga en su consola o en el panel (pestaña «Por aprobar»).")
    if config.dentro_de_tarea():
        return "esto corre dentro de una tarea de Neutron: desde ahí nadie puede aprobar."
    if not (getattr(entrada, "isatty", lambda: False)() and getattr(salida, "isatty", lambda: False)()):
        return ("aprobar necesita una persona en la consola (una terminal interactiva, no un programa que lo "
                "llama). Corre el comando tú misma(o) en tu terminal, o aprueba en el panel (pestaña «Por aprobar»).")
    return ""


def aprobar_en_consola(con, carpeta: Path, fid: str, excluir: str, preguntar=input, persona: str = "") -> str:
    """Muestra qué se aprueba, pide escribir el nombre de la fuente y quién aprueba, y aprueba con
    `validar.aprobar` (que exige estar «revisada» y que quien aprueba no sea quien revisó)."""
    import puente.analitica as an
    from puente.analitica import validar as val
    datos = val.estado(con, fid)
    actual = datos.get("estado", "cargada")
    if actual != "revisada":
        from puente.analitica.acciones import _QUE_FALTA
        return f"No se puede aprobar «{fid}»: está «{actual}» y {_QUE_FALTA.get(actual, 'falta completar la verificación')}."
    version = int(datos.get("version") or 0)
    hallazgos = con.execute("SELECT count(*) FROM validacion WHERE fuente_id = ? AND version = ?",
                            [fid, version]).fetchone()[0]
    informe = Path(carpeta) / an.CARPETA / "validacion" / f"{fid}.md"
    print(f"\nVas a aprobar los datos de «{fid}» (versión {version}).\n"
          f"  Hallazgos de la validación: {hallazgos} · informe: {informe}\n"
          f"  Revisó: {datos.get('revisado_por') or '—'}\n"
          f"  Su nota: {(datos.get('revision_nota') or '—').strip()[:600]}\n"
          f"  Filas a excluir: {excluir or 'ninguna'}\n"
          "Desde aquí las cifras de esta fuente se consideran verificadas (relacionar, exportar sin aviso).")
    escrito = preguntar(f"Para aprobar, escribe el nombre de la fuente ({fid}); cualquier otra cosa cancela: ")
    if escrito.strip() != fid:
        return "Cancelado: no se aprobó nada."
    sugerido = persona.strip()
    nombre = preguntar(f"¿Quién aprueba?{f' [{sugerido}]' if sugerido else ''}: ").strip() or sugerido
    if not nombre:
        return "Cancelado: la aprobación necesita el nombre de quien aprueba."
    filas = [int(t) for t in excluir.replace(";", ",").split(",") if t.strip()] if excluir.strip() else []
    r = val.aprobar(con, fid, por=f"{nombre} (terminal)", excluir=filas)
    # Una aprobación pedida antes por el panel ya no aplica: se decidió aquí.
    (Path(carpeta) / an.CARPETA / "validacion" / f"{fid}.aprobacion.json").unlink(missing_ok=True)
    return f"Datos verificados: aprobó «{nombre}» en la terminal; {len(r['excluidas'])} fila(s) excluida(s)."


def correr(argv: list[str]) -> int:
    """0 bien, 1 no se pudo, 2 mal escrito."""
    if not argv or argv[0] in ("-h", "--help", "ayuda"):
        print(USO)
        return 0
    try:
        args = parser().parse_args(argv)
    except ErrorCli as e:
        print(f"neutron analitica: {e}\n\n{USO}", file=sys.stderr)
        return 2
    import puente.analitica as an
    from puente import config, llamados, privacidad
    from puente.analitica import acciones
    try:
        carpeta = acciones.carpeta_proyecto(args.proyecto or os.getcwd())
        privacidad.exigir_para_cliente("", str(carpeta))
    except (ValueError, privacidad.ErrorPrivacidad) as e:
        print(f"neutron analitica: {e}", file=sys.stderr)
        return 1
    accion = args.accion
    if accion == "aprobar":
        motivo = puede_aprobar()
        if motivo:
            print(f"neutron analitica: no apruebo: {motivo}", file=sys.stderr)
            return 1
    con = an.conectar(an.ruta_base(carpeta))
    try:
        try:
            fid = _fuente(con, args.fuente, accion)
        except ErrorCli as e:
            print(f"neutron analitica: {e}", file=sys.stderr)
            return 2
        if accion == "estado" and args.json:
            print(json.dumps(acciones.estado_fuentes(con), ensure_ascii=False, indent=1))
            return 0
        with llamados.llamado("Analítica", f"{accion} {fid or carpeta.name} (terminal)"[:90]) as bitacora:
            try:
                if accion == "aprobar":
                    texto = aprobar_en_consola(con, carpeta, fid, args.excluir,
                                               persona=str(config.CONFIG.get("persona") or ""))
                else:
                    g = vars(args)
                    texto = acciones.ejecutar(
                        con, carpeta, accion, fuente_id=fid, fuente=args.fuente,
                        archivo=g.get("archivo") or g.get("poblacion") or "", columna=g.get("columna", ""),
                        periodo=g.get("periodo", ""), libro=g.get("libro", ""), estratos=g.get("estratos", ""),
                        nombres=g.get("nombres", ""), n=g.get("n", 200), tope=g.get("tope", 0),
                        modelo=g.get("modelo", ""), muestra=g.get("muestra", ""), x=g.get("x", ""),
                        y=g.get("y", ""), tema=g.get("tema", ""), pregunta=g.get("pregunta", ""),
                        nota=_valor(g.get("nota", "")), aun_asi=g.get("aun_asi", False), quien=_cliente(),
                        boveda=config.RAIZ / "datos" / "analitica" / "seudonimos")
            except (ValueError, OSError, KeyError) as e:
                bitacora["estado"] = "fallo"
                bitacora["resultado"] = str(e)[:120]
                print(_a_terminal(f"No se pudo ({accion}): {e}"), file=sys.stderr)
                return 1
            bitacora["resultado"] = texto[:120]
    finally:
        con.close()
    texto = _a_terminal(texto)
    if args.json and accion != "resumen":
        texto = json.dumps({"accion": accion, "fuente": fid, "texto": texto}, ensure_ascii=False)
    print(texto)
    return 1 if texto.startswith(("No se pudo", "No se puede", "Cancelado")) else 0
