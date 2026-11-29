# Contrato — obra «Directorio de Neutron»

Tercera obra (2026-11-04). Prueba de todo junto: segmentos a la vez (C4), lectura a demanda con la guía de
teléfono y verificación por segmento. Pedida por el dueño: «realizar el directorio completo de Neutron».

**Objetivo:** que cada archivo de Neutron tenga una línea que diga qué hace y con quién habla, en tres
documentos (uno por área) más un índice. Proyecto: orquestador (normal).

## Segmentos

| Segmento | Archivo propio | Archivos que describe | Su prueba (`VERIFICACIÓN:`) |
|---|---|---|---|
| **A · el motor** | `directorio/puente.md` | `puente/` (54) | `pytest -q tests/test_directorio_neutron.py -k puente` |
| **B · herramientas y pruebas** | `directorio/scripts-y-pruebas.md` | `scripts/` y `tests/` (66) | `pytest -q tests/test_directorio_neutron.py -k scripts` |
| **C · todo lo demás** | `directorio/documentos-y-configuracion.md` | el resto (83) | `pytest -q tests/test_directorio_neutron.py -k resto` |
| Contrato (Claude) | este archivo, `directorio/README.md`, `directorio/archivos.txt`, `tests/test_directorio_neutron.py` | — | — |

Cada segmento **solo escribe su documento**; los demás archivos solo se leen.

## Interfaz común

- **Qué archivos:** los de `directorio/archivos.txt` que caen en su área (la prueba los toma de ahí).
- **Formato:** un título `##` por carpeta (o grupo), una frase que diga para qué sirve la carpeta, y una línea por
  archivo: `` - `ruta/exacta` — qué hace y con quién habla ``, con la ruta entre comillas invertidas tal cual
  aparece en `archivos.txt`. Al principio del documento, un párrafo corto para quien empieza.
- **Cómo leer (lectura a demanda):** primero `grep` en `.neutron/guia/GUIA.md` por la carpeta (trae todas sus
  funciones con `archivo:línea` de una vez); abre un archivo solo si la guía no basta, y entonces solo su
  docstring o sus primeras líneas (read con offset y limit). Las líneas `[m]` de la guía las escribió un modelo
  local: confírmalas si vas a usarlas. **Escribe el documento por partes** (una carpeta o grupo a la vez): así
  no pierdes lo hecho y los turnos con cambios no gastan el tope.
- **Tono:** claro para alguien que aprende a programar; términos técnicos sí, con su porqué.

## Criterios

- `tests/test_directorio_neutron.py` completo en verde (los tres documentos cubren su lista y cada línea explica algo).
- Lo que dice cada línea es cierto (Claude lo revisa por muestreo contra el código).

## Resumen de la obra

| Segmento | Tareas | Resultado |
|---|---|---|
| A · el motor (54) | 221 → 226 → 227 | Se cortó con 39/54 (16 turnos sin escribir, en total); el reintento con la lista de lo que faltaba lo cerró. Go agotó su cupo de 5 h y pasó solo a DeepSeek V4 Pro de pago (115 s) |
| B · herramientas y pruebas (66) | 222 | A la primera, 475 s, escribiendo por partes |
| C · documentos y configuración (83) | 223 → 225 | Se cortó con 62/83; el reintento (89 s) agregó las 21 plantillas |

Los tres arrancaron a la vez (C4) y quedaron en dev en unos 15 min; suite completa 492 en verde. Revisado por
muestreo contra el código: lo que dicen es cierto. **Lo que enseñó:**
1. **El corte por segmento funciona:** al cortarse, Neutron corrió la prueba del segmento, vio cuántos faltaban y la
   nota del reintento pudo decir exactamente qué hacer.
2. **Contar turnos sin editar «en total» castiga documentar** (leer mucho es parte del trabajo): debe contar los
   turnos **seguidos** sin cambiar nada. Corregido en `opencode.contar` (racha).
3. **Error del contrato (Claude):** `git ls-files` escapa los nombres con tildes y la prueba partía por espacios; se
   corrigió la lista y la prueba (`splitlines`). Para la próxima: `git -c core.quotePath=false ls-files`.
4. **Un directorio así gasta cupo de Go:** tres segmentos de lectura pesada en paralelo, tras un día intenso,
   agotaron el cupo de 5 horas.
