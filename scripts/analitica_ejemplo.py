"""Genera los datos de EJEMPLO del centro de analítica (plantillas/analitica/ejemplo/): sintéticos, genéricos y
deterministas (misma semilla, mismos archivos). Sirven para probar todo el flujo sin datos reales de nadie.

Traen a propósito datos personales FALSOS (correos, celulares, cédulas y nombres inventados) para probar la
anonimización, y un sesgo de no respuesta (la jornada nocturna responde menos) para probar la ponderación.

Uso: .venv\\Scripts\\python.exe scripts\\analitica_ejemplo.py
"""

import csv
import random
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "plantillas" / "analitica" / "ejemplo"
SEMILLA = 2026

UNIDADES = ("Atención al usuario", "Biblioteca", "Soporte técnico")
SEDES = ("Norte", "Centro", "Sur")
JORNADAS = ("Diurna", "Nocturna")
LIKERT = ("Muy en desacuerdo", "En desacuerdo", "Ni de acuerdo ni en desacuerdo", "De acuerdo", "Muy de acuerdo")
NOMBRES = ("Laura Gómez", "Andrés Pérez", "Camila Rodríguez", "Julián Martínez", "Sofía Herrera")

# Respuestas abiertas por tema (el libro de códigos de ejemplo tiene estas categorías + otro + ambiguo).
ABIERTAS = {
    "conexion": ["El wifi se cae todo el tiempo y no puedo trabajar.", "La conexión a internet es muy lenta en la sede.",
                 "Mejoren la red, se desconecta en las tardes.", "No hay señal en el segundo piso."],
    "tiempos": ["La fila para ser atendido es muy larga.", "Demoran mucho en responder los correos.",
                "Tuve que esperar más de una hora.", "Los trámites tardan semanas."],
    "trato": ["La persona que me atendió fue muy amable.", "Me trataron con mucha paciencia, gracias.",
              "El personal es grosero a veces.", "Buena atención, resolvieron mi duda."],
    "horarios": ["Deberían abrir más tarde para los de la noche.", "El horario no sirve para quien trabaja.",
                 "Cierran muy temprano los sábados.", "Amplíen el horario en época de exámenes."],
    "instalaciones": ["Faltan sillas y enchufes.", "Los baños están en mal estado.",
                      "Hace mucho calor en la sala de espera.", "Las instalaciones son cómodas y limpias."],
    "otro": ["Todo bien.", "Nada que agregar.", "Que sigan así."],
}


def _abierta(r: random.Random) -> str:
    tema = r.choices(list(ABIERTAS), weights=(5, 4, 3, 3, 3, 2))[0]
    texto = r.choice(ABIERTAS[tema])
    sorteo = r.random()
    if sorteo < 0.06:   # datos personales falsos, para probar la anonimización
        texto += f" Llámenme al 3{r.randint(0, 2)}{r.randint(10000000, 99999999)}."
    elif sorteo < 0.10:
        texto += f" Mi cédula es {r.randint(10, 99)}.{r.randint(100, 999)}.{r.randint(100, 999)}."
    elif sorteo < 0.13:
        texto = f"Soy {r.choice(NOMBRES)}. " + texto
    elif sorteo < 0.18:
        texto = ""      # no responde
    return texto


def generar() -> None:
    r = random.Random(SEMILLA)
    DESTINO.mkdir(parents=True, exist_ok=True)
    poblacion = {}
    for u in UNIDADES:
        for s in SEDES:
            for j in JORNADAS:
                poblacion[(u, s, j)] = r.randint(80, 220) if j == "Diurna" else r.randint(90, 260)
    filas = []
    for (u, s, j), total in poblacion.items():
        tasa = 0.30 if j == "Diurna" else 0.12            # sesgo de no respuesta: la noche responde menos
        for _ in range(round(total * tasa)):
            base = 3.6 if u != "Soporte técnico" else 2.9
            def likert():
                if r.random() < 0.05:
                    return "No aplica"
                if r.random() < 0.04:
                    return ""
                return LIKERT[max(0, min(4, round(r.gauss(base, 1.0)) - 1))]
            filas.append({
                "marca_temporal": f"2026-05-{r.randint(2, 28):02d} {r.randint(7, 21):02d}:{r.randint(0, 59):02d}",
                "correo": f"usuario{r.randint(1000, 9999)}@correo-ejemplo.co",
                "unidad": u, "sede": s, "jornada": j,
                "p1_claridad": likert(), "p2_tiempo_respuesta": likert(),
                "p3_recomendaria_0a10": str(max(0, min(10, round(r.gauss(7 if u != "Soporte técnico" else 5.5, 2))))),
                "p4_que_mejorar": _abierta(r),
            })
    r.shuffle(filas)
    with open(DESTINO / "encuesta_servicio.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    with open(DESTINO / "poblacion.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["unidad", "sede", "jornada", "total"])
        for (u, s, j), total in poblacion.items():
            w.writerow([u, s, j, total])
    print(f"{len(filas)} respuestas de {sum(poblacion.values())} personas en {DESTINO}")


if __name__ == "__main__":
    generar()
