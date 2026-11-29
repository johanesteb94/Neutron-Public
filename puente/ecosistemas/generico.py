"""Cualquier otra tecnología (COBOL, C++, Java, PHP…): el proyecto declara en su perfil (proyectos.yaml) cómo se
prepara (`entorno`), cómo se prueba (`verificacion`) y qué archivos de dependencias vigilar (`dependencias`, p. ej.
[pom.xml, CMakeLists.txt]). Neutron no sabe nada del lenguaje: corre lo declarado en la copia de la tarea y en la
jaula, con las mismas reglas que los demás. No detecta: solo actúa cuando hay perfil."""

from __future__ import annotations

from pathlib import Path

NOMBRE = "generico"


def detectar(carpeta: Path):
    return None


def faltantes(carpeta: Path) -> list[str]:
    return []


def preparar(repo: Path, destino: Path, comando: str = "") -> dict:
    """El comando de preparación del perfil, tal cual, en la copia de la tarea (lo de siempre: el perfil manda)."""
    from .. import aislamiento
    return aislamiento.preparar_entorno(repo, destino, comando)


def comando_pruebas(carpeta: Path) -> list[str] | None:
    return None  # lo da el perfil (`verificacion`), que ecosistemas.comando_pruebas mira primero


def dependencias_nuevas(directorio: Path, base: str, archivos: list[str] | tuple = ()) -> list[str]:
    """Las líneas que la tarea agregó a los archivos de dependencias que el perfil manda vigilar."""
    from .. import aislamiento
    archivos = [str(a) for a in archivos if str(a).strip() and ".." not in str(a)]
    if not base or not archivos:
        return []
    texto = aislamiento._git(directorio, "diff", base, "--", *archivos, revisar=False)
    return [l[1:].strip() for l in texto.splitlines()
            if l.startswith("+") and not l.startswith("+++") and l[1:].strip()]
