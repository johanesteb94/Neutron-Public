"""HTML a video: una animación de una página se captura cuadro a cuadro y se arma como MP4 vertical.

La página cumple un contrato mínimo: define `window.neutronDuracion` (segundos, número) y
`window.neutronSeek(t)` (función síncrona que dibuja el estado exacto del instante t, sin depender
del reloj real ni de requestAnimationFrame). Opcional: `window.neutronListo` (true cuando cargaron
fuentes e imágenes).

Todo es local y determinista: cada cuadro se captura pidiéndole a la página el estado exacto del
instante t y sacando una captura. El HTML se abre como archivo local y se bloquea toda petición de
red que no sea `file:` o `data:`: la animación tiene que ser autocontenida.
"""

import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .video_local import CALIDADES, COLOR_709, argv_codec

# Un SRT se dibuja en un lienzo virtual de 384×288 que libass escala al video: los números van en esa escala,
# no en píxeles. MarginV=170 y FontSize=13 ponían el texto a media pantalla y a ~87 px en 1080×1920 (2026-11-20).
# Aquí: letra ~48 px y base a ~75 px del borde de abajo, dentro de la franja de 170 px reservada a subtítulos.
_FUERZA = ("FontName=Segoe UI,FontSize=7,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
           "BorderStyle=1,Outline=1,Shadow=0,Alignment=2,MarginV=11,MarginL=16,MarginR=16")
# Tamaños de diseño para cada destino: (ancho, alto).
FORMATOS = {"vertical": (1080, 1920), "retrato": (1080, 1350), "cuadrado": (1080, 1080), "horizontal": (1920, 1080)}
# Lo más a la derecha y abajo que ocupa la página, en px: dice para qué tamaño se diseñó.
# El alto del body también cuenta: sin alto propio es el de su contenido; con alto propio, es el lienzo del diseño.
_MIDE_DISENO = """() => {let a=0,b=document.body.getBoundingClientRect().bottom;for(const e of document.body.children){const r=e.getBoundingClientRect();
 if(r.width&&r.height){a=Math.max(a,r.right);b=Math.max(b,r.bottom)}}return [Math.round(a),Math.round(b)]}"""
_AUDIO_EXT = (".wav", ".mp3", ".m4a", ".flac")


def _lanzar_por_defecto():
    """Se pide aquí (y no arriba) para poder importar el módulo sin Playwright instalado."""
    from playwright.sync_api import sync_playwright

    return sync_playwright().start()


def abrir_navegador(p):
    """Chromium de Playwright; si no está descargado, Microsoft Edge (viene con Windows). La app instalada (.exe) no
    trae el Chromium de Playwright: sin esto, video, presentaciones y control visual fallaban fuera de la copia de
    desarrollo (2026-11-24). Edge es el mismo motor, así que los cuadros salen iguales."""
    try:
        return p.chromium.launch(headless=True)
    except Exception as e:  # noqa: BLE001 — el error de Playwright no se importa sin Playwright
        texto = str(e)
        if "Executable doesn't exist" not in texto and "playwright install" not in texto:
            raise
        return p.chromium.launch(channel="msedge", headless=True)


def _bloquear_red(route):
    """Deja pasar solo lo local (file:/data:): la animación tiene que ser autocontenida."""
    peticion = getattr(route, "request", None)
    url = getattr(peticion, "url", "") or ""
    if url.startswith("file:") or url.startswith("data:"):
        route.continue_()
    else:
        route.abort()


def _ruta_filtro(p) -> str:
    """La ruta de un archivo dentro del filtro `subtitles` de FFmpeg en Windows.

    La barra invertida pasa a «/» y los «:» a «\\:» (si no, FFmpeg los leería como separadores)."""
    return str(p).replace("\\", "/").replace(":", "\\:")


def _aviso_diseno(medida, ancho: int, alto: int) -> str:
    """Si la página se diseñó para otro tamaño, dice qué va a pasar: se corta o quedan franjas vacías. Encajar un
    video apaisado en uno vertical deja el texto a un tercio de su tamaño: eso no lo arregla ninguna compresión."""
    if not (isinstance(medida, (list, tuple)) and len(medida) == 2 and all(isinstance(m, (int, float)) for m in medida)):
        return ""
    w, h = medida
    if w <= 0 or h <= 0 or (abs(w - ancho) <= ancho * 0.1 and abs(h - alto) <= alto * 0.1):
        return ""
    if w > ancho * 1.1 or h > alto * 1.1:
        que = "se va a cortar"
    else:
        que = "van a quedar franjas vacías"
    return (f"la página ocupa {w}×{h} y se pidió {ancho}×{alto}: {que}. Para otro formato hay que acomodar el diseño "
            "(textos y composición), no solo cambiar el tamaño.")


def capturar(html, carpeta_cuadros, fps=30, ancho=1080, alto=1920, desde=0.0, hasta=None,
             avance=None, lanzar=None) -> dict:
    """Captura los cuadros de una animación HTML con Playwright y los deja como f_0001.png, f_0002.png...

    `lanzar` es inyectable (en las pruebas, un falso): una función que devuelve un objeto con el
    mismo uso que `sync_playwright().start()`. Por defecto usa Playwright real con Chromium headless.
    Devuelve {"ok", "cuadros": N, "duracion", "segundos"} (duración = la que declara la página)."""
    html = Path(html)
    if not html.is_file():
        raise ValueError(f"no existe el html: {html}")
    if html.suffix.lower() != ".html":
        raise ValueError(f"el html tiene que terminar en .html: {html}")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 60:
        raise ValueError(f"fps tiene que ser un entero entre 1 y 60: {fps!r}")
    for nombre, valor in (("ancho", ancho), ("alto", alto)):
        if isinstance(valor, bool) or not isinstance(valor, int) or not 240 <= valor <= 2160:
            raise ValueError(f"{nombre} tiene que ser un entero entre 240 y 2160: {valor!r}")

    carpeta = Path(carpeta_cuadros)
    carpeta.mkdir(parents=True, exist_ok=True)
    uri = html.resolve().as_uri()

    inicio = time.monotonic()
    if lanzar is None:
        lanzar = _lanzar_por_defecto

    p = lanzar()
    try:
        navegador = abrir_navegador(p)
        try:
            contexto = navegador.new_context(viewport={"width": ancho, "height": alto},
                                             device_scale_factor=1)
            pagina = contexto.new_page()
            pagina.route("**/*", _bloquear_red)
            pagina.goto(uri, wait_until="load")

            if pagina.evaluate("() => typeof window.neutronListo !== 'undefined'"):
                tope = time.monotonic() + 15
                while not pagina.evaluate("() => window.neutronListo === true"):
                    if time.monotonic() >= tope:
                        break
                    time.sleep(0.05)

            duracion = pagina.evaluate("window.neutronDuracion")
            if duracion is None or isinstance(duracion, bool) or not isinstance(duracion, (int, float)):
                raise ValueError("La página no cumple el contrato: falta neutronDuracion/neutronSeek")
            duracion = float(duracion)

            desde = float(desde)
            if desde < 0:
                raise ValueError(f"desde no puede ser negativo: {desde}")
            tope_t = duracion if hasta is None else min(float(hasta), duracion)
            if tope_t <= desde:
                raise ValueError(f"no hay nada que renderizar entre desde={desde} y hasta={tope_t}")

            aviso = ""
            N = int(math.ceil((tope_t - desde) * fps - 1e-9))
            for i in range(N):
                t = desde + i / fps
                pagina.evaluate("t => window.neutronSeek(t)", t)
                if i == 0:
                    aviso = _aviso_diseno(pagina.evaluate(_MIDE_DISENO), ancho, alto)
                pagina.screenshot(path=str(carpeta / f"f_{i + 1:04d}.png"))
                if avance is not None and i % 30 == 0:
                    avance(i, N)
        finally:
            navegador.close()
    finally:
        p.stop()

    return {"ok": True, "cuadros": N, "duracion": duracion, "aviso": aviso,
            "segundos": round(time.monotonic() - inicio, 3)}


def argv_final(video, salida, voz=None, musica=None, srt=None, volumen_musica=0.25, ducking=True,
               quemar_subtitulos=True, fundido_s=1.5, duracion=None, tamano_subtitulos=7, cuadros=None, fps=30,
               calidad="redes") -> list[str]:
    """El comando fijo que arma el MP4 final: video + voz + música (con ducking) + subtítulos.

    La entrada 0 son los PNG de `cuadros` a `fps` (así se comprime una sola vez) o, sin ellos, `video`, un MP4 mudo.
    `calidad` es una de video_local.CALIDADES. La voz y la música son opcionales; si hay las dos y `ducking`,
    la música baja sola cuando habla la voz (sidechaincompress + amix). Los subtítulos se queman en el
    video o se agregan como pista mov_text. No se valida que `video` exista: en `armar` lo crea el paso
    anterior y aquí solo interesa armar el comando."""
    codec = argv_codec(calidad, fps)
    video = "cuadros.mp4" if cuadros is not None else str(video)
    if not video.lower().endswith(".mp4"):
        raise ValueError(f"el video tiene que terminar en .mp4: {video}")
    if not str(salida).lower().endswith(".mp4"):
        raise ValueError(f"el video final tiene que terminar en .mp4: {salida}")
    if isinstance(volumen_musica, bool) or not isinstance(volumen_musica, (int, float)) \
            or not 0 <= volumen_musica <= 1:
        raise ValueError(f"volumen_musica tiene que ser un número entre 0 y 1: {volumen_musica!r}")
    if isinstance(fundido_s, bool) or not isinstance(fundido_s, (int, float)) or fundido_s < 0:
        raise ValueError(f"fundido_s tiene que ser un número mayor o igual que 0: {fundido_s!r}")
    if duracion is not None:
        if isinstance(duracion, bool) or not isinstance(duracion, (int, float)) or duracion <= 0:
            raise ValueError(f"duracion tiene que ser un número mayor que 0: {duracion!r}")
        duracion = float(duracion)
    for nombre, ruta in (("voz", voz), ("música", musica)):
        if ruta is None:
            continue
        archivo = Path(ruta)
        if not archivo.is_file():
            raise ValueError(f"no existe la {nombre}: {ruta}")
        if archivo.suffix.lower() not in _AUDIO_EXT:
            raise ValueError(f"la {nombre} tiene que terminar en .wav, .mp3, .m4a o .flac: {ruta}")
    if srt is not None:
        archivo = Path(srt)
        if not archivo.is_file():
            raise ValueError(f"no existe el subtítulo: {srt}")
        if archivo.suffix.lower() != ".srt":
            raise ValueError(f"el subtítulo tiene que terminar en .srt: {srt}")

    entradas = (["-framerate", str(fps), "-i", str(Path(cuadros) / "f_%04d.png")] if cuadros is not None
                else ["-i", video])
    indice = 1
    voz_idx = musica_idx = srt_idx = None
    if voz is not None:
        voz_idx = indice
        entradas += ["-i", str(voz)]
        indice += 1
    if musica is not None:
        musica_idx = indice
        entradas += ["-i", str(musica)]
        indice += 1
    if srt is not None and not quemar_subtitulos:
        srt_idx = indice
        entradas += ["-i", str(srt)]
        indice += 1

    grafos = []
    mapeos = []
    # Video: quema los subtítulos si hace falta; si no, el video va tal cual.
    if srt is not None and quemar_subtitulos:
        ruta = _ruta_filtro(Path(srt).resolve())
        # El tamaño va en la escala de libass (288 de alto): 7 sirve al vertical; un video apaisado pide más.
        estilo = _FUERZA.replace("FontSize=7", f"FontSize={int(tamano_subtitulos)}")
        grafos.append(f"[0:v]subtitles='{ruta}':force_style='{estilo}'" + (f",{COLOR_709}" if cuadros is not None else "")
                      + "[v]")
        mapeos += ["-map", "[v]"]
    elif cuadros is not None:
        grafos.append(f"[0:v]{COLOR_709}[v]")
        mapeos += ["-map", "[v]"]
    else:
        mapeos += ["-map", "0:v"]

    # Música: volumen fijo y, si se da la duración, fundido de salida.
    def cadena_musica() -> str:
        cadena = f"[{musica_idx}:a]volume={volumen_musica:g}"
        if duracion is not None:
            desde_fade = max(0.0, duracion - float(fundido_s))
            cadena += f",afade=t=out:st={desde_fade:g}:d={float(fundido_s):g}"
        return cadena

    if voz_idx is not None and musica_idx is not None:
        if ducking:
            grafos.append(
                # apad: sidechaincompress termina con la más corta de sus entradas; sin él, la mezcla (y el
                # video, por -shortest) se cortaba donde acaba la voz (110 de 116 s, 2026-11-20).
                cadena_musica() + f"[mus];[{voz_idx}:a]apad,asplit[vsc][vsig];"
                f"[mus][vsc]sidechaincompress=threshold=0.05:ratio=8:attack=20:release=400[mduck];"
                f"[mduck][vsig]amix=inputs=2:duration=first:normalize=0[a]")
        else:
            grafos.append(
                cadena_musica() + f"[mus];[mus][{voz_idx}:a]amix=inputs=2:duration=first:normalize=0[a]")
        mapeos += ["-map", "[a]"]
    elif musica_idx is not None:
        grafos.append(cadena_musica() + "[a]")
        mapeos += ["-map", "[a]"]
    elif voz_idx is not None:
        mapeos += ["-map", f"{voz_idx}:a"]

    if srt_idx is not None:
        mapeos += ["-map", f"{srt_idx}:s"]

    hay_audio = voz_idx is not None or musica_idx is not None
    from . import ffmpeg as _ffmpeg
    argv = [_ffmpeg.exe(), "-y"] + entradas
    if grafos:
        argv += ["-filter_complex", ";".join(grafos)]
    argv += mapeos
    argv += codec
    if hay_audio:
        argv += ["-c:a", "aac", "-b:a", CALIDADES[calidad]["audio"], "-ar", "48000"]
    if srt_idx is not None:
        argv += ["-c:s", "mov_text"]
    argv += ["-movflags", "+faststart"]
    if hay_audio:
        argv += ["-shortest"]
    argv += [str(salida)]
    return argv


def _correr_ffmpeg(argv, correr) -> bool:
    """Corre un comando de ffmpeg con tiempo límite (1800 s) y dice si terminó bien (código 0)."""
    opciones = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace",
                "timeout": 1800}
    if sys.platform == "win32":
        opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proceso = correr(argv, **opciones)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return getattr(proceso, "returncode", None) == 0


def exportar(cuadros, salida, fps=30, calidades=tuple(CALIDADES), correr=subprocess.run, **sonido) -> dict:
    """Un MP4 por calidad, cada uno comprimido una sola vez desde los PNG. «redes» queda en `salida`; las otras, al
    lado: `<nombre>-original.mp4` y `<nombre>-ligera.mp4`. Si solo se pide una, queda en `salida`.
    {"ok", "versiones": {calidad: ruta}, "error"}. `sonido`: voz, musica, srt, duracion… de argv_final."""
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    versiones = {}
    for calidad in calidades:
        destino = (salida if calidad == "redes" or len(calidades) == 1
                   else salida.with_name(f"{salida.stem}-{calidad}{salida.suffix}"))
        argv = argv_final(None, destino, cuadros=cuadros, fps=fps, calidad=calidad, **sonido)
        if not _correr_ffmpeg(argv, correr):
            return {"ok": False, "versiones": versiones, "error": f"no se pudo armar el video ({calidad})"}
        versiones[calidad] = str(destino)
    return {"ok": True, "versiones": versiones, "error": ""}


def armar(html, salida, fps=30, voz=None, musica=None, srt=None, carpeta_trabajo=None,
          correr=subprocess.run, lanzar=None, avance=None, ancho=1080, alto=1920,
          calidades=tuple(CALIDADES)) -> dict:
    """De la animación HTML a los MP4 finales: captura los cuadros y los comprime una vez por calidad, con sonido.

    Devuelve {"ok", "salida", "versiones", "aviso", "duracion", "segundos", "error"}. `correr` y `lanzar` son inyectables
    para las pruebas. La duración para el fundido de la música es la que declara la página."""
    salida = Path(salida)
    resultado = {"ok": False, "salida": str(salida), "versiones": {}, "aviso": "", "duracion": None, "segundos": 0.0,
                 "error": ""}
    inicio = time.monotonic()
    temporal = None
    try:
        if carpeta_trabajo is None:
            temporal = tempfile.TemporaryDirectory(prefix="neutron_html_a_video_")
            carpeta = Path(temporal.name)
        else:
            carpeta = Path(carpeta_trabajo)
        carpeta.mkdir(parents=True, exist_ok=True)

        cuadros = carpeta / "cuadros"
        capturado = capturar(html, cuadros, fps=fps, ancho=ancho, alto=alto, lanzar=lanzar, avance=avance)
        resultado.update(duracion=capturado["duracion"], aviso=capturado["aviso"])
        resultado.update(exportar(cuadros, salida, fps, calidades, correr, voz=voz, musica=musica, srt=srt,
                                  duracion=capturado["duracion"], tamano_subtitulos=7 if alto > ancho else 11))
    except ValueError as error:
        resultado["error"] = str(error)
    except Exception as error:
        resultado["error"] = f"{type(error).__name__}: {error}"
    finally:
        if temporal is not None:
            temporal.cleanup()
    resultado["segundos"] = round(time.monotonic() - inicio, 3)
    return resultado


def foto(html, salida, t=0.0, ancho=1080, alto=1920, lanzar=None) -> dict:
    """Un PNG del instante `t` de la animación: miniatura, portada o afiche. {"ok", "salida", "t", "duracion"}."""
    salida = Path(salida)
    if salida.suffix.lower() != ".png":
        raise ValueError(f"la imagen tiene que terminar en .png: {salida}")
    t = float(t)
    if t < 0:
        raise ValueError(f"t no puede ser negativo: {t}")
    with tempfile.TemporaryDirectory(prefix="neutron_foto_") as carpeta:
        # Con fps=1 y hasta=t+1 sale exactamente un cuadro, el de t (si t pasa del final, lo dice capturar).
        r = capturar(html, carpeta, fps=1, ancho=ancho, alto=alto, desde=t, hasta=t + 1, lanzar=lanzar)
        cuadro = Path(carpeta) / "f_0001.png"
        if not cuadro.is_file():
            raise ValueError("no salió la captura")
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_bytes(cuadro.read_bytes())
    return {"ok": True, "salida": str(salida), "t": t, "duracion": r["duracion"]}


def argv_gif(cuadros, salida, fps=12, ancho_final=540, pixelado=False) -> list[str]:
    """El comando fijo que une los cuadros en un GIF que se repite: paleta propia del clip (palettegen) y, si no es
    pixelado, tramado Bayer suave; si es pixelado, escala con vecino más cercano y sin tramado (los píxeles quedan
    nítidos)."""
    from . import ffmpeg as _ffmpeg
    salida = str(salida)
    if not salida.lower().endswith(".gif"):
        raise ValueError(f"el GIF tiene que terminar en .gif: {salida}")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 30:
        raise ValueError(f"fps de un GIF: entero entre 1 y 30: {fps!r}")
    if isinstance(ancho_final, bool) or not isinstance(ancho_final, int) or not 120 <= ancho_final <= 1080:
        raise ValueError(f"ancho del GIF: entero entre 120 y 1080: {ancho_final!r}")
    escala = f"scale={ancho_final}:-2:flags={'neighbor' if pixelado else 'lanczos'}"
    tramado = "dither=none" if pixelado else "dither=bayer:bayer_scale=4"
    filtro = f"{escala},split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse={tramado}"
    return [_ffmpeg.exe(), "-y", "-framerate", str(fps), "-i", str(Path(cuadros) / "f_%04d.png"),
            "-vf", filtro, "-loop", "0", salida]


def gif(html, salida, fps=12, ancho=1080, alto=1920, ancho_final=540, desde=0.0, hasta=None, pixelado=False,
        correr=subprocess.run, lanzar=None, avance=None) -> dict:
    """De la animación HTML a un GIF corto que se repite (para un chat o un correo). La página se captura a su
    tamaño de diseño (`ancho`×`alto`) y se reduce al final, así no cambia la composición. Tope: 20 s.
    {"ok", "salida", "cuadros", "segundos", "tamano_kb", "error"}."""
    salida = Path(salida)
    resultado = {"ok": False, "salida": str(salida), "cuadros": 0, "segundos": 0.0, "tamano_kb": 0, "error": ""}
    inicio = time.monotonic()
    try:
        argv_gif(Path("."), salida, fps, ancho_final, pixelado)  # valida antes de capturar
        with tempfile.TemporaryDirectory(prefix="neutron_gif_") as carpeta:
            tope = float(desde) + 20.0
            capturado = capturar(html, carpeta, fps=fps, ancho=ancho, alto=alto, desde=desde,
                                 hasta=tope if hasta is None else min(float(hasta), tope), lanzar=lanzar,
                                 avance=avance)
            resultado["cuadros"] = capturado["cuadros"]
            salida.parent.mkdir(parents=True, exist_ok=True)
            if not _correr_ffmpeg(argv_gif(carpeta, salida, fps, ancho_final, pixelado), correr):
                resultado["error"] = "FFmpeg no pudo armar el GIF"
                return resultado
        resultado["ok"] = True
        if salida.is_file():
            resultado["tamano_kb"] = round(salida.stat().st_size / 1024)
    except ValueError as error:
        resultado["error"] = str(error)
    except Exception as error:
        resultado["error"] = f"{type(error).__name__}: {error}"
    finally:
        resultado["segundos"] = round(time.monotonic() - inicio, 3)
    return resultado
