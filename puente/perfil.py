"""Perfiles del MCP (2026-12-03): cuántas herramientas ve cada IA.

El servidor tiene ~100 herramientas (~24 mil tokens de esquemas). Claude las aprovecha; Codex, la app de ChatGPT y
OpenCode se pierden entre tantas (medido el 2026-12-03 en usos_mcp: Codex buscó seis veces y nunca encoló). El
perfil «corto» deja solo el circuito de la skill usar-neutron: ubicarse, encontrar, preparar el encargo, delegar,
seguir, ver si sirve y entregar.

Se elige con NEUTRON_PERFIL (corto | completo). instalar.py lo pone en «corto» al registrar Neutron en OpenCode y
Codex; Claude Code queda en «completo». La CLI (puente/cli.py) usa el mismo listado para su ayuda.
"""

import os

CORTO = (
    # 1. Ubicarse
    "continuar", "proyectos_listar", "proyecto_resumen", "memoria_contexto", "skill_leer",
    # 2. Encontrar
    "guia_buscar", "buscar_codigo", "directorio_buscar",
    # 3. Preparar el encargo
    "armar_encargos", "lanzar_encargos",
    # 4. Delegar
    "encolar_tarea", "opencode_ejecutar", "proponer_varias",
    # 5. Seguir
    "esperar_tarea", "estado_tarea", "recursos",
    # 6. Ver si sirve
    "probar_tarea", "explicar_cambios", "revisar_pagina", "comparar_propuestas", "veredicto", "diagnosticar",
    "prueba_seguridad", "probar_flujo", "linea_tiempo",
    # 7. Entregar y dejar visible
    "entregar_a_claude", "artefacto_registrar", "artefactos_listar", "deshacer_tarea",
    # Lo pequeño, local y gratis
    "ollama_resumir", "ollama_consultar",
    # Video con calidad de cine sin Claude (2026-12-23, lo pidió el dueño): fichas de datos, nunca código
    "cine_3d",
    # El tablero: OpenCode de escritorio empieza y termina por él (AGENTS.md)
    "tablero_listar", "tablero_ver", "tablero_buscar", "tablero_nota",
)

PERFILES = ("corto", "completo")


def actual() -> str:
    """El perfil de este proceso: NEUTRON_PERFIL, o «completo» si no dice nada (o dice algo que no existe)."""
    valor = (os.environ.get("NEUTRON_PERFIL") or "").strip().lower()
    return valor if valor in PERFILES else "completo"


def incluye(nombre: str, perfil: str | None = None) -> bool:
    """¿La herramienta se expone en ese perfil?"""
    return (perfil or actual()) == "completo" or nombre in CORTO
