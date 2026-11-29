# ADR-0014: Ollama recibe solo el contexto que necesita, por escalones

- Estado: aceptada
- Fecha: 2026-11-18
- Autor: claude
- Archivos: puente/modelos.py

## Contexto
Todas las llamadas a Ollama pedían num_ctx 32768 aunque el prompt fuera corto, y Ollama reserva memoria para todo ese contexto: bonsai-2:4b ocupaba 2,6 GB de GPU. El dueño vio la VRAM ocupada y los ventiladores sin saber por qué.

## Decisión
modelos.contexto_para elige 4k, 8k, 16k o 32k según el largo (2,5 caracteres por token + 2 048 de salida, holgado para que Ollama no recorte el prompt sin avisar); con imágenes, el tope. Los escalones evitan recargar el modelo en cada llamada.

## Alternativas descartadas
- Un num_ctx fijo más bajo (recortaría prompts largos sin aviso)
- calcular el exacto en cada llamada (recargaría el modelo seguido)

## Consecuencias
Medido con bonsai-2:4b: 2,6 GB en la GPU con 32k y 1,6 GB con 4k, igual de rápido.
