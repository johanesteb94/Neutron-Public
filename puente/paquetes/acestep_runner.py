"""Runner de ACE-Step: corre DENTRO del .venv de ACE-Step, no con el Python de Neutron.

Neutron no gana dependencias (torch no entra en su .venv): este archivo es de datos, lo lanza el Python
de la instalación de ACE-Step con un argv fijo que arma puente/audio_local.py. Importa `torch` y
`acestep` dentro de main() para que las pruebas puedan leerlo sin tener ACE-Step.

Sin LM (llm_handler None): con 4 GB de VRAM (RTX 3050) va solo el modelo de música, hasta 3 minutos de
audio. Todo local: los pesos ya están en disco.

Al final imprime `NEUTRON_RESULTADO {json}` (última línea) y sale 0 si salió bien, 1 si no.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CONFIG_MODELO = "acestep-v15-turbo"
INSTRUMENTAL = "[Instrumental]"


def leer_args(argv) -> argparse.Namespace:
    """Lee los argumentos del runner. Función pura: no toca disco ni ACE-Step."""
    parser = argparse.ArgumentParser(description="Genera música local con ACE-Step (sin nube).")
    parser.add_argument("--carpeta", required=True, help="carpeta donde está instalado ACE-Step")
    parser.add_argument("--descripcion", required=True, help="cómo tiene que sonar, en palabras")
    parser.add_argument("--duracion", type=int, default=30, help="segundos de música (5 a 180)")
    parser.add_argument("--salida", required=True, help="archivo .wav o .mp3 a escribir")
    parser.add_argument("--semilla", type=int, default=-1, help="-1 para que sea al azar")
    parser.add_argument("--bpm", type=int, default=0, help="0 para que lo elija el modelo")
    parser.add_argument("--letra-archivo", default=None, help="archivo de texto con la letra (opcional)")
    return parser.parse_args([str(a) for a in argv])


def _convertir(origen: Path, salida: Path) -> None:
    """Deja el resultado con el nombre pedido. Si pide .mp3 y salió .wav, pasa por FFmpeg (argv fijo)."""
    if salida.parent and not salida.parent.is_dir():
        salida.parent.mkdir(parents=True, exist_ok=True)
    if origen.suffix.lower() == salida.suffix.lower():
        shutil.copy2(origen, salida)
        return
    if salida.suffix.lower() == ".mp3":
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(origen), "-c:a", "libmp3lame", "-b:a", "192k", str(salida)],
            check=True,
            capture_output=True,
        )
        return
    shutil.copy2(origen, salida)


def _avisar(ok: bool, salida: Path | None, error: str = "") -> None:
    print("NEUTRON_RESULTADO " + json.dumps(
        {"ok": bool(ok), "salida": str(salida) if salida else "", "error": str(error or "")},
        ensure_ascii=False,
    ), flush=True)


def main(argv=None) -> int:
    args = leer_args(sys.argv[1:] if argv is None else argv)
    salida = Path(args.salida)
    temporal = None
    try:
        import torch
        from acestep.handler import AceStepHandler
        from acestep.inference import GenerationConfig, GenerationParams, generate_music

        letra = INSTRUMENTAL
        if args.letra_archivo:
            texto = Path(args.letra_archivo).read_text(encoding="utf-8").strip()
            if texto:
                letra = texto

        dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
        gestor = AceStepHandler()
        gestor.initialize_service(
            project_root=str(args.carpeta),
            config_path=CONFIG_MODELO,
            device=dispositivo,
        )

        parametros = GenerationParams(
            caption=str(args.descripcion),
            lyrics=letra,
            duration=int(args.duracion),
            bpm=None if int(args.bpm) <= 0 else int(args.bpm),
            seed=int(args.semilla),
        )
        configuracion = GenerationConfig(batch_size=1, audio_format="wav")

        # Se genera en una carpeta temporal junto a la salida: así el nombre final se controla aquí.
        salida.parent.mkdir(parents=True, exist_ok=True)
        temporal = Path(tempfile.mkdtemp(prefix=".neutron-musica-", dir=str(salida.parent)))
        resultado = generate_music(gestor, None, parametros, configuracion, save_dir=str(temporal))

        if not getattr(resultado, "success", False):
            error = getattr(resultado, "error", None) or "ACE-Step no dijo por qué falló"
            _avisar(False, salida, error)
            return 1
        audios = getattr(resultado, "audios", None) or []
        if not audios or not audios[0].get("path"):
            _avisar(False, salida, "ACE-Step no devolvió ningún archivo")
            return 1

        _convertir(Path(str(audios[0]["path"])), salida)
        _avisar(salida.is_file() and salida.stat().st_size > 0, salida)
        return 0 if salida.is_file() and salida.stat().st_size > 0 else 1
    except Exception as error:  # cualquier fallo de ACE-Step o de torch termina con el aviso, no con una traza
        _avisar(False, salida, f"{type(error).__name__}: {error}")
        return 1
    finally:
        if temporal is not None:
            shutil.rmtree(temporal, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
