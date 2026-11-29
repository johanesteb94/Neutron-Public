# Neutron: resumen del proyecto

> Neutron es un orquestador de IAs que permite a usuarios no técnicos desarrollar software funcional, gestionando la delegación, pruebas y aprobación de código de forma segura y económica.

Lo escribió un modelo local (gemma4:e4b, 2026-11-23) con los documentos (README.md, OBJETIVO.md, CLAUDE.md, AGENTS.md, PROGRESO.md), el mapa del código y los últimos commits. Es la memoria compartida: toda IA lo lee antes de trabajar, junto con el directorio. Si algo está mal, se corrige aquí.

## Qué se quiere lograr

El objetivo principal de Neutron es permitir que personas sin conocimientos técnicos logren resultados funcionales utilizando Inteligencias Artificiales (IAs) de forma económica. Busca superar los problemas de agotamiento de recursos gratuitos, la pérdida de contexto entre sesiones y la incapacidad de un usuario no técnico para juzgar la calidad del código. La meta es que el usuario pueda obtener un resultado funcional sin necesidad de saber sobre APIs o modelos.

## Para quién

Está dirigido principalmente a personas con una idea pero con pocos recursos y escaso conocimiento técnico. También sirve a desarrolladores que buscan reducir los costos de uso de sus IAs principales. No está diseñado para equipos de desarrollo con flujos de trabajo establecidos ni para reemplazar a profesionales de software que requieren garantías formales.

## Qué hace hoy

Actualmente, Neutron funciona como un centro de control donde Claude coordina el proceso, planeando y delegando tareas a IAs más económicas como DeepSeek o NVIDIA. El sistema opera en un 'Laboratorio' aislado, permitiendo al usuario probar cambios en una copia de su proyecto sin afectar el original. El usuario revisa el trabajo en un panel y decide si 'Integrar', 'Reintentar' o 'Descartar' el código propuesto.

## Cómo está armado

El sistema se estructura con un motor local y un MCP (`orq-puente`) que permite la interacción con IAs como Claude Code y OpenCode. Existen componentes clave como el aislamiento de tareas mediante 'git worktree' y un sistema de escalada de modelos (de gratis a pago con topes). La interfaz se puede acceder vía navegador o mediante una aplicación de escritorio construida con 'pywebview'.

## Estilo e identidad

El proyecto se presenta con una identidad inspirada en 'Jimmy Neutron', enfocándose en la accesibilidad y la capacidad de orquestación inteligente. Su filosofía es que el usuario no debe tener que entender la complejidad técnica de los modelos o APIs. Se enfatiza la transparencia, mostrando en un panel qué pidió Claude y qué respondió cada IA.

## Estado y lo que sigue

La fase actual es la 'Fase 3', donde el motor y el tablero de control ya están implementados, y se está puliendo la funcionalidad con usuarios reales. Se han integrado 'Skills a demanda' para consultar cualquier IA web y se han añadido funcionalidades como 'Voz natural' y 'Estudio' local. El desarrollo continúa enfocándose en refinar la experiencia para el usuario no técnico.

## Reglas que no se rompen

Una regla fundamental es que nada se integra al proyecto principal sin la aprobación explícita del dueño a través del panel. El trabajo se realiza siempre en copias aisladas ('git worktree') para garantizar la seguridad del código base. Además, existe un control estricto de privacidad, permitiendo marcar proyectos como 'solo_local' para que no salgan a internet.
