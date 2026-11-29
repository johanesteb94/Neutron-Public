# Documentos y configuración de Neutron

Si empiezas de cero, lee primero `README.md` para entender qué hace Neutron, después `OBJETIVO.md` para conocer su propósito y `PROGRESO.md` para ver en qué punto está. Este directorio explica el resto de los documentos, las plantillas y la configuración; cada línea indica también con qué persona, programa o parte de Neutron se relaciona el archivo.

## Raíz

Reúne la puerta de entrada al proyecto, sus decisiones y planes principales, el arranque en Windows y la configuración compartida por el motor y las pruebas.

- `.env.ejemplo` — Muestra las llaves que necesita Neutron sin contener secretos reales; `Neutron.bat` lo copia a `.env` en el primer arranque.
- `.gitignore` — Impide que Git publique secretos, entornos y resultados locales; protege archivos usados por Python, Neutron y las herramientas de desarrollo.
- `AGENTS.md` — Da a OpenCode las reglas de lectura, privacidad, trabajo y verificación para ejecutar tareas sin excederse ni gastar contexto de más.
- `CLAUDE.md` — Explica a Claude Code su papel de orquestador y revisor, y cómo debe coordinarse con el dueño, OpenCode, las demás IAs y el panel.
- `COLABORAR.md` — Define el relevo entre el dueño y las IAs mediante el tablero, los worktrees y las notas, para que nadie pise el trabajo de otro.
- `DISENO_COLABORATIVO.md` — Diseña las obras divididas en segmentos paralelos; orienta a Claude y al motor cuando varias IAs construyen partes que deben encajar.
- `DISENO_MEMORIA_CONTEXTO.md` — Explica cómo ahorrar lecturas y conservar decisiones; sirve de guía para las herramientas de directorio, memoria y contexto que consultan las IAs.
- `DISENO_NEUTRON_V2.md` — Describe el recorrido completo desde una idea hasta un resultado probado y aceptado; orienta el Laboratorio, el modo simple, el panel y la revisión de Claude.
- `DISENO_VISUAL.md` — Propone el modo día y la ayuda del modo simple; conecta las decisiones de interfaz con sus bocetos HTML y las plantillas del panel.
- `LICENSE` — Publica Neutron bajo licencia MIT, de modo que otras personas puedan usarlo, modificarlo y compartirlo conservando la atribución indicada en `README.md`.
- `Neutron-app.bat` — Lanza la aplicación de escritorio eligiendo entre el código actual y el ejecutable empaquetado, para no abrir por error una versión vieja.
- `Neutron.bat` — Es el arranque completo en Windows: prepara lo que falta y pone en marcha la conexión con Claude Code, OpenCode y el panel mediante los scripts y `puente/arranque.py`.
- `OBJETIVO.md` — Fija a quién ayuda Neutron y qué promesa debe cumplir; es la referencia que Claude y las demás IAs usan para decidir qué conviene construir o simplificar.
- `Orquestador multiagente local — Plan por fases.docx` — El plan original por fases en Word, para leerlo fuera del editor; `PLAN.md` es su versión en Markdown y la que se mantiene.
- `PLAN.md` — Es la versión Markdown del plan original por fases: asigna decisiones a Claude, ejecución a modelos delegados y aprobación irreversible a el dueño.
- `PLAN_LABORATORIO.md` — Propone cómo producir y probar artefactos reales aun sin Claude Code disponible; orienta el Laboratorio y mantiene a Claude como revisor.
- `PROGRESO.md` — Resume la fase actual, lo hecho, lo pendiente y las decisiones recientes; lo consultan las IAs al empezar y su historial antiguo se archiva en `historial/`.
- `README.md` — Presenta Neutron a quien llega por primera vez y explica el Laboratorio, el panel y el control del usuario; enlaza con la licencia y la documentación de uso.
- `pytest.ini` — Configura Pytest para importar desde la raíz y descubrir las pruebas en `tests/`, tanto al verificar Neutron como al invocarlo desde sus herramientas.
- `requirements.txt` — Fija las versiones probadas de las dependencias de Python que se instalan en `.venv` y comparten el servidor, el puente, los scripts y las pruebas.
- `servidor_mcp.py` — Expone por MCP las herramientas que Claude Code y OpenCode usan para pedir tareas, consultar estados y gobernar proyectos; delega el trabajo en los módulos de `puente/`.

## config/

Guarda la configuración base del orquestador, separada de las llaves secretas y de los ajustes particulares de cada equipo.

- `config/orquestador.yaml` — Define la configuración general que carga `puente/config.py`; puede combinarse con los ajustes locales de `equipo.yaml`, mientras las llaves permanecen en `.env`.

## opencode/

Configura los modelos que OpenCode puede usar, tanto los gratuitos o de nube como los modelos locales servidos por Ollama.

- `opencode/nemotron-32k.Modelfile` — Deriva de `nemotron-3-nano:4b` un modelo Ollama con contexto de 32 768 tokens; OpenCode lo usa sobre todo como modelo local pequeño.
- `opencode/opencode.json` — Declara el modelo principal, el modelo pequeño y los proveedores de OpenCode; conecta Ollama con su servicio local y NVIDIA a través del intermediario local de Neutron.
- `opencode/qwen-coder-32k.Modelfile` — Deriva de `qwen2.5-coder:7b` un modelo Ollama con contexto de 32 768 tokens para que OpenCode pueda delegar programación localmente.

## .claude/

Contiene el ajuste con el que el entorno de Claude puede lanzar una pieza de Neutron durante el desarrollo.

- `.claude/launch.json` — Define el lanzamiento llamado `panel`: ejecuta `python -m puente.panel` con el Python de `.venv` y usa el puerto 8757.

## Modelo/

Conserva una maqueta visual temprana del centro de control, útil como referencia de interfaz y no como panel operativo.

- `Modelo/mockup_centro_control_ia.html` — Presenta un prototipo navegable de «ORQ CONTROL» con vistas de estado, agentes, proyectos y tareas; sirve de referencia visual para el panel real de Neutron.

## borradores/

Guarda propuestas y maquetas que permitieron discutir el diseño antes de incorporarlo al producto; se abren en el navegador o se contrastan con los documentos de diseño.

- `borradores/DISENO_NEUTRON_V2_primera_version.md` — Conserva la primera propuesta de Neutron v2 como un estudio dirigido por el usuario; es el antecedente que Claude ajustó en `DISENO_NEUTRON_V2.md`.
- `borradores/boceto_Estudio_2.html` — Explora una presentación del estudio de Neutron para revisar visualmente cómo la persona usuaria dirige el trabajo de las IAs.
- `borradores/boceto_dev_productivo.html` — Maqueta la explicación de dónde está el trabajo y cómo publicarlo; sirve para pensar el paso de desarrollo al proyecto real con aprobación del dueño.
- `borradores/boceto_estudio.html` — Propone el modo simple del estudio, donde una persona no técnica puede seguir y decidir sobre el trabajo sin ver los detalles internos.
- `borradores/boceto_modo_dia_y_ayuda.html` — Hace tangible la propuesta de modo día y «¿Cómo usarlo?» descrita en `DISENO_VISUAL.md`, para revisarla antes de llevarla al panel.
- `borradores/navegador.html` — Es una demostración del navegador de IAs web; explora la interfaz con la que el usuario podría consultar asesores desde Neutron.
- `borradores/panel.html` — Reúne la maqueta «ORQ CONTROL» de la que proceden estilos del panel; sirve de referencia para su evolución visual y los temas de día y noche.

## obras/

Define cómo dividir trabajos grandes en segmentos simultáneos, con archivos y pruebas propios, para que varias IAs colaboren sin interferirse.

- `obras/PLANTILLA_CONTRATO.md` — Sirve para crear el contrato de una obra nueva: Claude o quien la propone reparte objetivos, archivos, interfaces y verificaciones antes de delegar a las IAs.
- `obras/README.md` — Explica a personas e IAs cómo proponer, repartir, ejecutar, revisar e integrar una obra colaborativa usando un contrato y segmentos independientes.
- `obras/ayuda-y-revisor/CONTRATO.md` — Repartió la obra «Ayuda y revisor» entre ayuda del modo simple, revisor para celular y plantilla de obras; fija qué archivos y pruebas pertenecen a cada IA.
- `obras/modo-dia/CONTRATO.md` — Repartió la obra piloto de modo día y ayuda entre estilos, modo simple y selector; conecta el diseño aprobado y su boceto con las pruebas de cada segmento.

## skill/

Enseña a Claude dos capacidades reutilizables: consultar asesores web sin exponer datos sensibles y gobernar los ejecutores y artefactos de Neutron.

- `skill/ias-web/LEEME.md` — Explica para qué sirve la skill `ias-web`, sus requisitos y su instalación; la persona inicia sesión en cada plataforma y Claude usa ese navegador sin manejar contraseñas.
- `skill/ias-web/SKILL.md` — Da a Claude el procedimiento para pedir segundas opiniones a IAs web, retomar conversaciones y validar sus propuestas antes de aplicarlas al proyecto.
- `skill/ias-web/mis-plataformas.ejemplo.md` — Es la plantilla para crear el archivo personal `mis-plataformas.md`; informa a Claude qué cuentas, modelos y restricciones tiene la persona sin compartir esa copia privada.
- `skill/ias-web/plataformas.md` — Registra direcciones y detalles comprobados de las interfaces de ChatGPT, DeepSeek y Open WebUI para que Claude pueda operarlas y actualizarlos cuando cambien.
- `skill/neutron/SKILL.md` — Indica a Claude cuándo y cómo delegar en OpenCode, NVIDIA u Ollama mediante el MCP, revisar resultados y artefactos, cargar contexto y mostrar el panel al dueño.

## publicacion/

Prepara la documentación y las comprobaciones de la copia limpia que `scripts/publicar.py` genera para compartir Neutron sin datos personales ni secretos.

- `publicacion/LEEME.md` — Orienta al dueño sobre la creación de la copia pública en `publicacion/neutron/`, las decisiones previas y el uso de la plantilla y de `scripts/publicar.py`.
- `publicacion/PENDIENTE-ANTES-DE-PUBLICAR.md` — Es un informe generado por `scripts/publicar.py` con bloqueantes, decisiones y menciones personales detectadas; ayuda al dueño a limpiar el origen y repetir la revisión.
- `publicacion/palabras-personales.txt` — Lista los rastros personales que el proceso de publicación debe buscar para impedir que lleguen a la copia destinada a GitHub.
- `publicacion/plantilla/ALCANCE.md` — Explica al futuro usuario qué hace Neutron, qué necesita, cuánto pueden costar los proveedores y qué límites tiene la versión preliminar.
- `publicacion/plantilla/CONTRIBUIR.md` — Indica a quien quiera aportar código cómo preparar el entorno, usar el Laboratorio y ejecutar las pruebas antes de pedir la integración.
- `publicacion/plantilla/INSTALAR.md` — Guía a una persona no técnica por la instalación en Windows de Python, Git, Node.js y los demás requisitos hasta dejar Neutron funcionando.
- `publicacion/plantilla/LICENCIA-PENDIENTE.md` — Compara MIT, Apache-2.0 y AGPL-3.0 para apoyar la decisión del dueño; es una nota de preparación, distinta del texto de licencia incluido en la plantilla.
- `publicacion/plantilla/LICENSE` — Lleva a la copia pública el texto MIT con el aviso de autoría, permitiendo usar, modificar y redistribuir Neutron bajo esas condiciones.
- `publicacion/plantilla/README.md` — Es la portada de la copia pública: presenta el propósito, el panel y la aprobación del usuario, y remite a alcance, instalación, uso y licencia.
- `publicacion/plantilla/SEGURIDAD.md` — Explica a usuarios y colaboradores las privacidades `solo_local` y `permite_nube`, y cómo Neutron impide enviar contenido local a servicios externos.
- `publicacion/plantilla/USO.md` — Describe el recorrido diario por el panel o por una IA conectada por MCP, desde crear un proyecto hasta probar, aceptar o revertir el resultado.
- `publicacion/plantilla/gitignore.txt` — Es la plantilla del `.gitignore` de la copia pública; evita que quien la use acabe publicando llaves, entornos u otros archivos locales.

## historial/

Archiva las etapas anteriores de `PROGRESO.md` para mantener corto el documento de arranque; las IAs lo consultan con búsquedas puntuales cuando necesitan una decisión o medición antigua.

- `historial/PROGRESO-2026-10-28.md` — Conserva el progreso trasladado del 2026-10-28, para recuperar hechos y decisiones de esa fecha sin cargarlos en cada sesión.
- `historial/PROGRESO-2026-10-29-30.md` — Conserva el avance de Neutron del 29 y 30 de octubre de 2026 como contexto histórico para búsquedas de las IAs.
- `historial/PROGRESO-2026-11-01.md` — Archiva el progreso del 2026-11-01 y permite consultar bajo demanda lo hecho y decidido ese día.
- `historial/PROGRESO-2026-11-02.md` — Guarda el progreso del 2026-11-02 retirado de `PROGRESO.md` el 2026-11-04, disponible para rastrear decisiones sin leerlo completo.
- `historial/PROGRESO-hasta-2026-10-27.md` — Reúne el historial hasta el 2026-10-27, incluidas mediciones y aprendizajes antiguos que las IAs localizan con `grep` cuando hacen falta.

## plantillas/

Reúne proyectos de ejemplo pequeños que Neutron copia en el modo simple para crear un proyecto nuevo con código, datos y comprobaciones ya preparados.

- `plantillas/juego-web/README.md` — Explica el juego de esquivar objetos, sus controles y cómo abrirlo directamente en el navegador sin conexión.
- `plantillas/juego-web/checks.yaml` — Declara las comprobaciones automáticas que Neutron puede ejecutar para validar el proyecto creado desde esta plantilla.
- `plantillas/juego-web/index.html` — Es la página de entrada del juego: presenta su interfaz en el navegador y carga `juego.js`.
- `plantillas/juego-web/juego.js` — Implementa en JavaScript la nave, los objetos que caen, los controles, las colisiones y la puntuación que usa `index.html`.
- `plantillas/juego-web/neutron.yaml` — Describe esta plantilla a Neutron para incorporarla al modo simple y orientar la creación del proyecto.
- `plantillas/juego-web/requirements-dev.txt` — Reúne las dependencias de desarrollo necesarias para trabajar con la plantilla y ejecutar sus comprobaciones.
- `plantillas/juego-web/tests/test_juego.py` — Comprueba automáticamente la plantilla del juego para detectar errores antes de entregar o modificar el proyecto.
- `plantillas/programa-archivos/.gitignore` — Evita que los archivos locales y resultados generados al usar esta plantilla terminen en el control de versiones.
- `plantillas/programa-archivos/README.md` — Explica cómo procesar los `.txt` y `.csv` de una carpeta para obtener `salida/resumen.csv` con líneas, palabras y caracteres.
- `plantillas/programa-archivos/checks.yaml` — Define las comprobaciones que Neutron puede ejecutar sobre el programa procesador creado desde la plantilla.
- `plantillas/programa-archivos/ejemplo/entrada/datos.csv` — Aporta datos CSV de muestra para que `procesar.py` tenga una entrada lista con la que demostrar su funcionamiento.
- `plantillas/programa-archivos/ejemplo/entrada/notas.txt` — Aporta texto de muestra que `procesar.py` incluye al generar el resumen de la carpeta de entrada.
- `plantillas/programa-archivos/neutron.yaml` — Describe esta plantilla a Neutron para ofrecerla en el modo simple y guiar la creación del procesador de archivos.
- `plantillas/programa-archivos/procesar.py` — Lee los archivos `.txt` y `.csv` de la entrada y escribe un CSV con el recuento de líneas, palabras y caracteres de cada uno.
- `plantillas/programa-archivos/pytest.ini` — Configura cómo `pytest` encuentra y ejecuta las pruebas de esta plantilla.
- `plantillas/programa-archivos/requirements-dev.txt` — Lista las dependencias de desarrollo que necesitan quienes modifiquen o prueben el procesador.
- `plantillas/programa-archivos/tests/test_procesar.py` — Verifica automáticamente el comportamiento de `procesar.py` y sirve de red de seguridad al cambiarlo.
- `plantillas/sandbox/.gitignore` — Mantiene fuera del control de versiones los archivos locales y generados dentro del espacio de experimentación.
- `plantillas/sandbox/calculos.py` — Ofrece cálculos de ejemplo en Python para experimentar con cambios pequeños y comprobarlos mediante pruebas.
- `plantillas/sandbox/pytest.ini` — Configura la ejecución de `pytest` en esta plantilla mínima de experimentación.
- `plantillas/sandbox/tests/test_calculos.py` — Prueba los cálculos de `calculos.py` y muestra cómo validar automáticamente los experimentos.

## Agregado el 2026-11-23

Lo escribió un modelo local con los hechos del código (las líneas con [m]; son una pista, confírmalas). Las demás salen del propio archivo.

- `DISENO_OBRA_EN_VIVO.md` — Obra en vivo, relevo y esquemas previos (borrador, 2026-11-18)
- `Sincronizar.bat` — El script sincroniza datos entre equipos, fusionando información de uno con la local para actualizar el disco de encuentro. [m]
- `borradores/boceto_revision_de_paginas.html` — Contiene un boceto de revisión de páginas en Neutron que incluye una función para cambiar el tema. [m]
- `borradores/diseno/evaluacion_skills_visuales.md` — Evaluación de Skills para proyectos visuales y desarrollo de Neutron
- `borradores/diseno/fuentes/PROCEDENCIA.md` — Fuentes de diseño (material de lectura, no se ejecuta)
- `borradores/isla_notch_v2.html` — Maneja interacciones visuales como asentar y calcular modos, además de aplicar estilos a capas y texto detallado. [m]
- `borradores/oficinita.html` — Define la interfaz visual de la oficina de Neutron mediante coordenadas y nombres como ficha, estadoDe, tema, fondo, escritorio y persona. [m]
- `borradores/panel_gemini.html` — Panel_gemini.html define el menú Neutron con una función de inicio a la posición 95. [m]
- `borradores/video-neutron/guion.json` — (documento o dato del proyecto)
- `borradores/video-neutron/promo-v2.html` — Define elementos visuales como iconos, átomos y líneas sobre un fondo para crear una interfaz de usuario. [m]
- `borradores/video-neutron/promo.html` — Promociona a Neutron presentando su equipo, laboratorio, privacidad y habilidades en un contexto de borradores. [m]
- `decisiones/ADR-0001-una-copia-de-trabajo-git-worktree-por-tarea.md` — ADR-0001: Una copia de trabajo (git worktree) por tarea
- `decisiones/ADR-0002-los-proyectos-solo-local-nunca-salen-a-la-nube.md` — ADR-0002: Los proyectos solo_local nunca salen a la nube
- `decisiones/ADR-0003-escalera-de-modelos-lo-gratis-primero-y-el-pago-al.md` — ADR-0003: Escalera de modelos: lo gratis primero y el pago al final
- `decisiones/ADR-0004-pruebas-en-dos-velocidades.md` — ADR-0004: Pruebas en dos velocidades
- `decisiones/ADR-0005-memorias-y-llaves-por-onedrive-el-disco-portatil-s.md` — ADR-0005: Memorias y llaves por OneDrive; el disco portátil solo lleva …
- `decisiones/ADR-0006-en-el-equipo-personal-solo-produccion.md` — ADR-0006: En el equipo personal solo Producción
- `decisiones/ADR-0007-colaboracion-por-notas-compartidas-y-dag-sin-adopt.md` — ADR-0007: Colaboración por notas compartidas y DAG, sin adoptar CAMEL n…
- `decisiones/ADR-0008-lo-que-dice-un-modelo-pequeno-se-comprueba-en-los.md` — ADR-0008: Lo que dice un modelo pequeño se comprueba en los datos
- `decisiones/ADR-0009-el-nombre-de-la-persona-va-en-equipo-yaml-nunca-en.md` — ADR-0009: El nombre de la persona va en equipo.yaml, nunca en el código
- `decisiones/ADR-0010-la-memoria-usb-lleva-el-programa-y-tambien-el-codi.md` — ADR-0010: La memoria USB lleva el programa y también el código de Neutr…
- `decisiones/ADR-0011-graphify-sobre-un-espejo-del-proyecto-con-version.md` — ADR-0011: Graphify sobre un espejo del proyecto, con versión fija y sin…
- `decisiones/ADR-0012-no-cortar-una-tarea-por-no-cambia-nada-el-relevo-s.md` — ADR-0012: No cortar una tarea por «no cambia nada»: el relevo sigue sie…
- `decisiones/ADR-0013-al-cerrar-la-app-se-apagan-opencode-serve-y-el-bro.md` — ADR-0013: Al cerrar la app se apagan OpenCode serve y el broker si no h…
- `decisiones/ADR-0014-ollama-recibe-solo-el-contexto-que-necesita-por-es.md` — ADR-0014: Ollama recibe solo el contexto que necesita, por escalones
- `docs/Guia de Neutron.html` — Contiene una guía con funciones para puntos, laminas, inicio, instalar, primer y conectar. [m]
- `equipo.yaml.antes-2026-11-10` — Lo de este equipo, encima de config/orquestador.yaml. No viaja por git …
- `historial/PROGRESO-2026-11-06-07.md` — Progreso de Neutron, 2026-11-06 y 07 (pasado de PROGRESO.md)
- `historial/PROGRESO-2026-11-10-11.md` — Progreso de Neutron, 2026-11-10 y 11 (sacado de PROGRESO.md)
- `historial/PROGRESO-2026-11-12-14.md` — Progreso de Neutron — 2026-11-12 a 2026-11-14 (pasado de PROGRESO.md)
- `historial/PROGRESO-2026-11-15-17.md` — Progreso de Neutron — 2026-11-15 a 2026-11-17 (pasado de PROGRESO.md)
- `historial/PROGRESO-2026-11-18-19.md` — Progreso de Neutron — 2026-11-18 y 19 (pasado de PROGRESO.md)
- `obras/directorio-neutron/CONTRATO.md` — Contrato — obra «Directorio de Neutron»
- `plantillas/encuentro/LEEME.txt` — (documento o dato del proyecto)
- `plantillas/encuentro/Poner al dia este equipo.bat` — Sincroniza equipos para recuperar una copia de Neutron que aún no se encuentra en el sistema. [m]
- `plantillas/movimiento/LEEME.md` — Mov — Librería de Movimiento Determinista para Neutron
- `plantillas/movimiento/demo.html` — Renderiza elementos visuales como tipografía, curvas de transición y camaras para simular un movimiento determinista. [m]
- `plantillas/movimiento/movimiento.js` — Define funciones para limitar valores, mezclar datos, redondear números y manejar escapes CSS. [m]
- `plantillas/presentacion/LEEME.md` — Presentaciones HTML
- `plantillas/presentacion/presentacion.html` — Genera una presentación visual utilizando coordenadas de posición y marcadores para construir elementos específicos. [m]
- `proyectos.ejemplo.yaml` — Proyectos que conoce Neutron (ejemplo). El de cada equipo es proyectos.…
- `skill/codex/SKILL.md` — Codex local (codex exec)
- `skill/desarrollo-seguro/SKILL.md` — Desarrollo seguro para quien no programa
- `skill/diseno/NOTICE.md` — Atribución de fuentes de diseño
- `skill/diseno/SKILL.md` — Diseño en Neutron
- `skill/diseno/criterio-visual.md` — Criterio visual medible
- `skill/frontend-design/LICENSE.txt` — (documento o dato del proyecto)
- `skill/frontend-design/NOTICE.md` — Origen de esta skill
- `skill/frontend-design/SKILL.md` — Frontend Design
- `skill/investigar-mercados/SKILL.md` — Investigar mercados
- `skill/leer-repos/SKILL.md` — Leer repositorios sin instalarlos
- `skill/preparar-encargo/SKILL.md` — Preparar un encargo
- `skill/ui-ux-pro-max/LICENSE` — (documento o dato del proyecto)
- `skill/ui-ux-pro-max/NOTICE.md` — Origen de esta skill
- `skill/ui-ux-pro-max/SKILL.md` — UI/UX Pro Max - Design Intelligence
- `skill/ui-ux-pro-max/scripts/core.py` — Este script implementa un algoritmo BM25 para indexar y buscar documentos de estilo visual dentro del sistema de diseño. [m]
- `skill/ui-ux-pro-max/scripts/design_system.py` — Genera configuraciones de diseño aplicando reglas de accesibilidad y temas a resultados de búsqueda en scripts centrales. [m]
- `skill/ui-ux-pro-max/scripts/preview.py` — Este script genera un HTML autocontenido que muestra una vista previa de un sistema de diseño usando el módulo design_system.py. [m]
- `skill/ui-ux-pro-max/scripts/reasoning_contract.py` — Este script define reglas de decisión no ejecutables para el diseño, validando acciones y generando mutaciones determinísticas sin ejecutar datos reales. [m]
- `skill/ui-ux-pro-max/scripts/search.py` — Este script genera resultados optimizados para Claude usando BM25 y coordina con módulos de diseño y núcleo del sistema. [m]
- `skill/ui-ux-pro-max/scripts/validate_data.py` — Valida integridad de datos para la interfaz UX usando librerías estándar y funciones de luminancia, contraste y validación de fechas. [m]
- `skill/video-por-codigo/SKILL.md` — Video por código
- `borradores/diseno/fuentes/impeccable/` — 12 archivos de datos de esta carpeta (tablas, listas o fuentes que lee su skill o su boceto).
- `borradores/diseno/fuentes/taste-skill/` — 10 archivos de datos de esta carpeta (tablas, listas o fuentes que lee su skill o su boceto).
- `skill/ui-ux-pro-max/data/` — 39 archivos de datos de esta carpeta (tablas, listas o fuentes que lee su skill o su boceto).
- `skill/ui-ux-pro-max/references/` — 2 archivos de datos de esta carpeta (tablas, listas o fuentes que lee su skill o su boceto).
