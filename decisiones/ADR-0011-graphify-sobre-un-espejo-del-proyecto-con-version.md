# ADR-0011: Graphify sobre un espejo del proyecto, con versión fija y sin instalarlo en Claude Code

- Estado: aceptada
- Fecha: 2026-11-18
- Autor: claude
- Archivos: puente/grafo.py, puente/repos_ajenos.py, puente/encargos.py

## Contexto
Hacía falta un mapa de símbolos y de «quién llama a quién» en cualquier lenguaje, para repos ajenos y para los esquemas de los encargos; el directorio propio solo entiende Python. Graphify (MIT) lo arma con tree-sitter, sin modelo, pero escribe graphify-out/ dentro de la carpeta que analiza y su instalación para Claude Code agrega un hook PreToolUse.

## Decisión
Se corre como herramienta externa con versión fija (uvx --from graphifyy==0.9.112 graphify update . --no-cluster) sobre una copia espejo en datos/grafos (solo archivos versionados, actualización incremental), nunca dentro del proyecto y nunca con `graphify install`. En repos ajenos corre dentro del clon de datos/repos.

## Alternativas descartadas
- Gitingest (descartado: concatena todo el repo, 1,5 MB con el lockfile, y tiktoken descarga al primer uso)
- GitDiagram (descartado: API de pago y diagramas que pueden ser inventados)
- instalar graphifyy en el .venv de Neutron (descartado: ~30 gramáticas pesan en el instalador)

## Consecuencias
Medido: Neutron entero en 26 s la primera vez y 3 s después; 5 379 nodos. Necesita uv/uvx en el equipo; si falta, el índice y los encargos siguen sin grafo. JS dentro de HTML no entra al grafo.
