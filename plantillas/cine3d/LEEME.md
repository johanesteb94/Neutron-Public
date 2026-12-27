# Cine 3D: el kit

Cuándo usarlo y cómo iluminar: `skill/cine-3d/SKILL.md`. Aquí, las firmas.

```powershell
uv run plantillas/cine3d/cine.py nuevo  D:\videos\mi-video
uv run plantillas/cine3d/cine.py probar D:\videos\mi-video 1,3,6
uv run plantillas/cine3d/cine.py todo   D:\videos\mi-video
```

La primera vez, `uv` descarga numpy, scipy, scikit-image, numba y pillow. Después todo es local.
Disco: ~16 MB por cuadro en `crudo/` a 1080×1920 (30 s ≈ 12 GB); se puede borrar al aprobar el video.

## Dos maneras

- **Por ficha** (`ejemplo-ficha/`): cada plano de `pelicula.json` lleva `escena`, solo datos. La revisa `ficha.py`, la arma
  `ficha.mjs` y los puntos de partida están en `decorados.json`. Es lo que usa la herramienta `cine_3d` con cualquier IA.
  Formato completo: `cine_3d("guia")`.
- **Con código** (`ejemplo/`, `cine.py nuevo <carpeta> codigo`): `escenas.mjs`, con todo el control. Es lo que sigue abajo.

## pelicula.json

`fps`, `ancho`, `alto`, `audio` (opcional, ruta dentro de la carpeta), y:

- `planos.<nombre>`: `desde`, `hasta` (segundos), `entra`, `sale` (fundidos; dos planos que se montan se cruzan),
  `exposicion` (1-1.6) y `spp` (8 basta: el acabado junta 11 cuadros vecinos; 12 si hay mucho movimiento).
- `textos[]`: `lineas`, `tipo` (`titulo`, `nombre`, `frase`), `tono` (`claro`, `oro`, `frio`), `y` (0 arriba, 1 abajo),
  `desde`, `hasta`, `escala`. Si una línea no cabe, se achica sola.

## escenas.mjs

`export const ESCENAS = { plano: (t) => escena }`, con `t` en segundos de la película. Determinista: `azar(semilla)`, nunca
`Math.random`. De `CINE_LIB`:

| Función | Qué hace |
|---|---|
| `escena(cielo, {intensidad})` | cielo: `noche`, `atardecer`, `gris`, `alba` o `[r,g,b]` |
| `s.pon(pieza, {position, rotation, scale}, material)` | material: `madera`, `tierra`, `oro`, `vidrio` |
| `palo(s, 'viga', a, b, 2.5, grosor)` | viga (2.5 m) o tabla (1.5 m) de un punto a otro |
| `pantalla(s, 'app.png', {position, rotation, brillo})` | captura encendida en la pieza `celular` (proporción 590×1252) |
| `camara(s, posicion, mira, fov, foco, ap)` | con desenfoque real |
| `esfera`, `foco`, `sol` | luz de punto, de ventana y de sol |
| `prog(t,a,b)`, `suave(x)`, `mez(a,b,k)`, `llama(t)` | tiempo; `llama` es el temblor de una vela |
| `eje('oro_colinas')`, `en(eje, z)` | para caminar sobre el camino de oro |

`s.extra` pide el acabado: `neblina [r,g,b,m]`, `estrellas 0-1`, `astro {p,brillo}`, `haz {de,a,fuerza}`, `sol {p,fuerza}`
(poner también la luz `sol()`), `luces [{p,a,nucleo,halo,fuga}]`, `polvo {centro,tam,base,escala}`.

Medidas en metros, Y arriba, las figuras miran a +Z y miden ~1.8. Piezas nuevas: `piezas.py` (ver `tallar.py`).

## Créditos

Motor de trazado: HVE, de Higgsfield AI (MIT). `motor.py` copia el instalado y le aplica arreglos de velocidad en la carpeta
del video; el original no se toca. Las figuras, los cielos y el acabado son código propio.
