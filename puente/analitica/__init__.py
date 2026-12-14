"""Centro de analítica de Neutron (tablero #175, DISENO_ANALITICA.md): de encuestas y documentos dispersos a datos
que se puedan defender ante un comité. Sirve para cualquier organización (universidad, empresa, fundación).

Este archivo es el CONTRATO COMÚN: el esquema de la base analítica que comparten todas las piezas (cada una en su
propio archivo de esta carpeta). Reglas, de lo que coincidieron los asesores (bandeja del 2026-12-13):

1. Las cifras las calcula código determinista (DuckDB y Python). Un modelo NUNCA escribe ni completa un número.
2. Un modelo local (Ollama, sin «pensar») solo CODIFICA texto con un libro de códigos y deja una cita; la cita ayuda a
   auditar pero no valida la etiqueta: eso lo hace la muestra revisada por personas (kappa, F1).
3. Anonimizar es determinista; la tabla de seudónimos vive FUERA del proyecto (en la bóveda de Neutron).
4. Nada de esto usa la nube: los datos de analítica son personales y sensibles (Ley 1581 en Colombia).
5. Las cifras salen del archivo de origen (CSV/Excel), nunca de un PDF ni de un OCR (medido: las tablas se rompen).

La base es un archivo DuckDB por proyecto (`<proyecto>/.analitica/analitica.duckdb`); `estrella.py` la exporta a
Parquet/CSV y a SQLite para Power BI.
"""

from __future__ import annotations

from pathlib import Path

CARPETA = ".analitica"
ARCHIVO = "analitica.duckdb"

# Tipo de cada columna de una fuente (lo infiere ingesta.py; la persona lo puede corregir en el diccionario).
# «numero_abierto»: pregunta abierta cuyo dato es una cantidad escrita a mano («unas 3 horas», «entre 2 y 4»).
TIPOS = ("numero", "numero_abierto", "fecha", "categoria", "likert", "texto_abierto", "identificador", "vacio")
# Para qué sirve la columna en el análisis.
ROLES = ("dimension", "pregunta_cerrada", "pregunta_abierta", "medida", "identificador", "ignorar")
# Respuestas que NO son una opinión: no aplica ≠ no responde, y ninguna de las dos se promedia.
NO_APLICA = ("no aplica", "n/a", "na", "no aplica.")
NO_RESPONDE = ("", "no responde", "ns/nr", "no sabe", "no sabe / no responde", "prefiero no responder")
# Códigos fijos de todo libro de códigos, además de sus categorías.
OTRO = "otro"
AMBIGUO = "ambiguo"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS fuentes (
    fuente_id   VARCHAR PRIMARY KEY,   -- p. ej. «encuesta_servicio_2026_1»
    archivo     VARCHAR NOT NULL,      -- ruta del archivo de origen
    hoja        VARCHAR,               -- hoja de Excel, si aplica
    sha256      VARCHAR NOT NULL,      -- del archivo de origen: si cambia, es otra fuente
    filas       INTEGER NOT NULL,
    periodo     VARCHAR,               -- p. ej. «2026-1»: la deriva se mide entre periodos
    cargado     TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS celdas (    -- formato largo: una fila por respuesta y columna (procedencia exacta)
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,      -- número de fila en el archivo de origen (1 = primera fila de datos)
    columna     VARCHAR NOT NULL,
    valor       VARCHAR,
    anonimizado BOOLEAN DEFAULT FALSE,
    PRIMARY KEY (fuente_id, fila, columna)
);
CREATE TABLE IF NOT EXISTS diccionario (
    fuente_id   VARCHAR NOT NULL,
    columna     VARCHAR NOT NULL,
    tipo        VARCHAR NOT NULL,      -- uno de TIPOS
    rol         VARCHAR NOT NULL,      -- uno de ROLES
    n_vacios    INTEGER,
    n_distintos INTEGER,
    ejemplos    VARCHAR,               -- hasta 3 valores, ya anonimizados si la columna lo fue
    descripcion VARCHAR,               -- para directivos: qué significa, en palabras
    PRIMARY KEY (fuente_id, columna)
);
CREATE TABLE IF NOT EXISTS anonimizacion (  -- qué se reemplazó y dónde, SIN el valor original
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    columna     VARCHAR NOT NULL,
    tipo_dato   VARCHAR NOT NULL,      -- cedula, celular, correo, codigo, nombre…
    cantidad    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS codificacion (
    fuente_id     VARCHAR NOT NULL,
    fila          INTEGER NOT NULL,
    columna       VARCHAR NOT NULL,
    categoria     VARCHAR NOT NULL,    -- id de una categoría del libro, OTRO o AMBIGUO
    cita          VARCHAR,
    comprobada    BOOLEAN NOT NULL,    -- la cita sale del texto
    libro         VARCHAR NOT NULL,
    libro_version VARCHAR NOT NULL,
    modelo        VARCHAR NOT NULL,    -- «humano» si lo codificó una persona
    origen        VARCHAR NOT NULL,    -- 'modelo' | 'humano'
    fecha         TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS revision (  -- la muestra que codifican personas, a ciegas
    muestra     VARCHAR NOT NULL,
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    columna     VARCHAR NOT NULL,
    codificador VARCHAR NOT NULL,
    categoria   VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS pesos (
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    estrato     VARCHAR NOT NULL,
    peso        DOUBLE NOT NULL,
    PRIMARY KEY (fuente_id, fila)
);

-- PREGUNTAS ABIERTAS (2026-12-13). Dos clases, con tratamiento distinto:
-- 1) Abiertas CUANTITATIVAS (tipo numero_abierto): la persona escribe una cantidad a su manera. El número lo saca
--    una REGLA (código); el modelo solo propone cuando la regla no alcanza, y eso queda marcado para revisión.
CREATE TABLE IF NOT EXISTS numeros_abiertos (
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    columna     VARCHAR NOT NULL,
    valor_num   DOUBLE,                -- el número usado en las cifras (en un rango: el punto medio)
    minimo      DOUBLE,                -- «entre 2 y 4» → 2 y 4; «más de 10» → 10 y NULL
    maximo      DOUBLE,
    unidad      VARCHAR,               -- horas, días, veces, pesos… (normalizada)
    forma       VARCHAR NOT NULL,      -- exacto | aproximado | rango | cota | no_numero
    metodo      VARCHAR NOT NULL,      -- regla | modelo | humano
    revisar     BOOLEAN NOT NULL,      -- TRUE si lo propuso un modelo o la regla dudó
    PRIMARY KEY (fuente_id, fila, columna)
);
-- 2) Abiertas de PERCEPCIÓN: además del libro de códigos (categorías definidas antes), los temas que EMERGEN de las
--    respuestas como grupos (clusters) que crecen a medida que llega información nueva. Un grupo se PROPONE; solo una
--    persona lo aprueba y lo vuelve categoría del libro (sube la versión). Vectores y grupos son LOCALES.
CREATE TABLE IF NOT EXISTS vectores (
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    columna     VARCHAR NOT NULL,
    modelo      VARCHAR NOT NULL,      -- p. ej. embeddinggemma (local); cambiar de modelo = otros vectores
    vector      FLOAT[] NOT NULL,
    PRIMARY KEY (fuente_id, fila, columna, modelo)
);
CREATE TABLE IF NOT EXISTS grupos (
    grupo_id     VARCHAR PRIMARY KEY,
    pregunta     VARCHAR NOT NULL,     -- la pregunta (columna) de la que salen, a través de fuentes y periodos
    etiqueta     VARCHAR,              -- nombre sugerido (modelo local) hasta que una persona lo apruebe
    descripcion  VARCHAR,
    ejemplos     VARCHAR,              -- 3 respuestas típicas, ya anonimizadas
    tamano       INTEGER NOT NULL,
    estado       VARCHAR NOT NULL,     -- propuesto | aprobado | fusionado | descartado
    categoria    VARCHAR,              -- id de la categoría del libro si se aprobó como tal
    fusionado_en VARCHAR,              -- grupo_id que lo absorbió
    modelo       VARCHAR NOT NULL,     -- modelo de vectores
    version      INTEGER NOT NULL,     -- sube cada vez que se reagrupa
    creado       TIMESTAMP NOT NULL,
    actualizado  TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS agrupacion (
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    columna     VARCHAR NOT NULL,
    grupo_id    VARCHAR NOT NULL,
    similitud   DOUBLE NOT NULL,       -- al centro del grupo; baja = la respuesta encaja mal (posible tema nuevo)
    version     INTEGER NOT NULL,
    fecha       TIMESTAMP NOT NULL,
    PRIMARY KEY (fuente_id, fila, columna, version)
);

-- VALIDAR ANTES DE ANALIZAR (etapa 2, DISENO_ANALITICA_INFERENCIA.md). Una fuente cargada NO sirve para cifras hasta
-- que está «verificada»: validar.py deja los hallazgos, Claude (la IA principal) los revisa y propone por escrito, y
-- el dueño aprueba. Ninguno de los dos basta solo. Nada se borra: lo excluido queda marcado con su motivo.
CREATE TABLE IF NOT EXISTS validacion (
    fuente_id   VARCHAR NOT NULL,
    version     INTEGER NOT NULL,      -- sube cada vez que se valida de nuevo la fuente
    hallazgo    INTEGER NOT NULL,      -- 1, 2, 3… dentro de la versión
    revision    VARCHAR NOT NULL,      -- uno de REVISIONES
    fila        INTEGER,               -- NULL si el hallazgo es de una columna o de la fuente entera
    columna     VARCHAR,               -- NULL si es de una fila entera o de la fuente
    detalle     VARCHAR NOT NULL,      -- en palabras, sin respuestas abiertas de personas
    propuesta   VARCHAR NOT NULL,      -- uno de PROPUESTAS
    PRIMARY KEY (fuente_id, version, hallazgo)
);
CREATE TABLE IF NOT EXISTS verificacion (
    fuente_id     VARCHAR PRIMARY KEY,
    estado        VARCHAR NOT NULL,    -- uno de ESTADOS (sin fila aquí = «cargada»)
    version       INTEGER NOT NULL,    -- la versión de la validación a la que se refiere el estado
    validado      TIMESTAMP,
    revisado_por  VARCHAR,             -- la IA que revisó (p. ej. «claude»)
    revision_nota VARCHAR,             -- su revisión escrita: qué propone y por qué
    revisado      TIMESTAMP,
    aprobado_por  VARCHAR,             -- la persona que aprobó
    aprobado      TIMESTAMP
);
CREATE TABLE IF NOT EXISTS exclusiones (
    fuente_id   VARCHAR NOT NULL,
    fila        INTEGER NOT NULL,
    motivo      VARCHAR NOT NULL,      -- la revisión y el detalle del hallazgo que la excluyó
    version     INTEGER NOT NULL,
    PRIMARY KEY (fuente_id, fila)
);
"""

# Las revisiones de validar.py y lo que puede proponer cada hallazgo.
REVISIONES = ("roles", "escala", "vacios", "duplicados", "poblacion", "en_linea", "coherencia")
PROPUESTAS = ("corregir_rol", "marcar", "excluir", "revisar")
# cargada (sin fila en `verificacion`) → validada (hay informe) → revisada (la IA propuso) → verificada (aprobada).
ESTADOS = ("cargada", "validada", "revisada", "verificada")


def ruta_base(proyecto) -> Path:
    """La base analítica de un proyecto (la carpeta se crea; git no la ve si el proyecto la ignora)."""
    carpeta = Path(proyecto) / CARPETA
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / ARCHIVO


def conectar(base):
    """Conexión DuckDB con el esquema creado. `base` es la ruta del .duckdb o ':memory:' (pruebas)."""
    import duckdb

    con = duckdb.connect(str(base))
    con.execute(ESQUEMA)
    return con


def fuente_id(texto: str) -> str:
    """Un identificador estable y legible a partir de un nombre: minúsculas, letras, números y guion bajo."""
    import re
    import unicodedata

    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", plano).strip("_")[:60] or "fuente"


# Escalas Likert conocidas (de menor a mayor). Una escala propia se pasa como lista en el mismo orden.
ESCALAS = {
    "acuerdo": ("muy en desacuerdo", "en desacuerdo", "ni de acuerdo ni en desacuerdo", "de acuerdo", "muy de acuerdo"),
    "satisfaccion": ("muy insatisfecho", "insatisfecho", "ni satisfecho ni insatisfecho", "satisfecho",
                     "muy satisfecho"),
    "frecuencia": ("nunca", "casi nunca", "a veces", "casi siempre", "siempre"),
}


def likert_a_numero(valor, escala=None) -> tuple[int | None, str]:
    """(número 1..k, estado). Estado: «valor», «no_aplica», «no_responde» o «desconocido» (no está en la escala:
    se reporta, nunca se adivina). Sin `escala`, prueba las de ESCALAS. No aplica y no responde dan None: no se
    promedian, y se cuentan aparte."""
    texto = " ".join(str(valor or "").strip().lower().split())
    if texto in NO_APLICA:
        return None, "no_aplica"
    if texto in NO_RESPONDE:
        return None, "no_responde"
    escalas = [tuple(e.lower() for e in escala)] if escala else list(ESCALAS.values())
    for e in escalas:
        if texto in e:
            return e.index(texto) + 1, "valor"
    return None, "desconocido"
