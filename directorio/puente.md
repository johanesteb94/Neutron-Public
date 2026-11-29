# `puente/`: el motor de Neutron

`puente/` contiene el código que conecta al dueño, el panel, Claude y los ejecutores de IA con los proyectos. Prepara copias aisladas, reparte y vigila tareas, limita lo que puede salir del equipo, guarda el historial y lleva el trabajo revisado a producción. Este directorio explica cada pieza por su tema y señala con qué otras piezas o servicios se comunica.

## Servidor y configuración

Estas piezas reúnen el paquete, cargan la configuración local y dejan listos los proyectos, las credenciales y el registro que usa el resto del sistema.

- `puente/__init__.py` — Declara el paquete `orq-puente` y documenta su propósito; no abre conexiones, sino que da marco común a las herramientas de delegación, verificación y registro que importan el servidor MCP y los demás módulos.
- `puente/arranque.py` — Prepara y mantiene Neutron en marcha: coordina `doctor`, `instalar`, `memoria` y `opencode`, vigila el servicio de OpenCode y sirve el panel con Uvicorn en el equipo o en el navegador.
- `puente/config.py` — Resuelve `RAIZ`, `DATOS`, puertos y ejecutables, y combina `.env`, `config/orquestador.yaml` y los ajustes del equipo; entrega esa configuración y los comandos de Python y Neutron a todos los módulos que la importan.
- `puente/catalogo.py` — Da de alta, actualiza, lista y quita proyectos en `proyectos.yaml`; atiende al panel y a Claude, valida carpetas con `privacidad` y usa las rutas de `config`.
- `puente/instalar.py` — Conecta esta instalación con Claude Code y OpenCode: copia las skills y registra el servidor MCP en sus configuraciones del usuario, apoyándose en `config` para localizar Neutron.
- `puente/llaves.py` — Consulta sin revelar y guarda o elimina llaves de API en el `.env` de Neutron y en el entorno del proceso; lo usan las rutas del panel y toma las rutas y nombres configurados de `config`.
- `puente/registro.py` — Administra la base SQLite `datos/tareas.db` con tareas, corridas, eventos, artefactos, aprobaciones, consultas y costos; es la memoria operativa que comparten Laboratorio, el panel y las rutas HTTP.

## Tareas, fila y Laboratorio

Aquí se convierte un pedido en trabajo concreto: se planifica, espera su turno, se ejecuta en una copia, se comprueba y se deja listo para revisar o probar.

- `puente/laboratorio.py` — Dirige el ciclo de una tarea: prepara contexto y worktree con `aislamiento`, `directorio` y `paquete`, elige modelos, delega en `opencode`, controla `gasto` y `privacidad`, verifica con `jaula`, y registra resultados y artefactos para Claude y el panel.
- `puente/cola.py` — Mantiene una fila durable con estados, pausas, cancelaciones y leases para recuperarse de un cierre; el panel y `estudio` encolan trabajos, sus hilos `Trabajador` los ejecutan y `registro` los conserva en SQLite.
- `puente/tablero.py` — Gestiona pendientes compartidos, prioridades, dependencias, responsables y notas, y exporta `TABLERO.md`; habla con `registro` y `privacidad`, y responde a las rutas del tablero y a las herramientas que usa Claude.
- `puente/artefactos.py` — Detecta y clasifica los archivos útiles que produce una tarea, calcula su huella, resuelve rutas seguras y comprueba si siguen disponibles; los guarda mediante `registro` para que el panel, la sala y la vista previa los muestren.
- `puente/estudio.py` — Es el motor del modo simple: crea el proyecto, planifica, construye en la fila, prueba y guarda versiones; coordina `catalogo`, `planificador`, `cola`, `laboratorio`, `guardian`, `sala`, `produccion`, `versiones` y `registro` para las rutas `/api/simple`.
- `puente/plan.py` — Define el esquema JSON de un plan, extrae el objeto devuelto por un modelo y valida sin IA sus pasos, rutas, criterios y decisiones pendientes; `planificador` lo usa antes de aceptar un plan y no habla con servicios externos.
- `puente/planificador.py` — Lee `neutron.yaml` y `checks.yaml`, forma el prompt y pide un plan al broker HTTP compatible con OpenAI; comprueba archivos protegidos y usa `plan` para validar y reintentar antes de entregarlo a `estudio`.
- `puente/guardian.py` — Revisa que una tarea no altere rutas protegidas ni agregue secretos y ejecuta en orden los checks de `checks.yaml`; usa `procesos` para lanzar comandos y devuelve hallazgos y aprobación a Laboratorio, Estudio y las rutas de comprobación.
- `puente/sala.py` — Levanta la sala de «Probar» como sitio estático o comando del proyecto, espera su salud y revisa carga y consola con HTTP y Edge headless; ejecuta dentro de `jaula` mediante `procesos` y sirve el resultado a las rutas del modo experto.

## Aislamiento y jaula

Estas piezas separan el código generado por IA del proyecto y del perfil del dueño, y hacen cumplir límites de ejecución, privacidad y seguridad antes de confiar en él.

- `puente/aislamiento.py` — Crea por tarea un worktree Git con rama y `.venv` propios, mantiene el worktree de integración `neutron/dev` y descarta o fusiona ramas sin trabajar directo en el proyecto real; Laboratorio y Producción lo usan, y Git y uv se lanzan mediante `procesos` con rutas de `config`.
- `puente/jaula.py` — Encierra comandos de IA en un Job Object de Windows con límites de memoria, procesos y tiempo, sin llaves en el entorno, con red frenada y escrituras temporales desviadas; Laboratorio y Sala lo invocan, mientras `procesos` y `config` ayudan a lanzar y ubicar cada ejecución.
- `puente/privacidad.py` — Decide qué proyecto y nivel de privacidad corresponden a una ruta o cliente y bloquea contenido `solo_local` antes de usar la nube; lee la configuración YAML y es el control que invocan Laboratorio, Tablero, Consejo y las herramientas MCP.
- `puente/auditoria.py` — Audita código sin ejecutarlo ni sacarlo del equipo: combina un buscador fijo de secretos con modelos locales de Ollama y confirma cada cita contra el archivo real; habla con `modelos` y entrega un informe local al panel o a quien la invoque.
- `puente/procesos.py` — Envuelve `subprocess.run` y `subprocess.Popen` para lanzar procesos hijos sin abrir consolas emergentes en Windows; es la capa común que usan Aislamiento, Jaula, Laboratorio, Sala, Guardián y Estudio.

## Modelos y proveedores

Este grupo conecta con OpenCode, Ollama y proveedores remotos, documenta su protocolo y añade controles de gasto, privacidad y revisión para que las respuestas se puedan usar con seguridad.

- `puente/OPENCODE2_openapi.json` — Es la especificación OpenAPI 3.1 de la API HTTP experimental de OpenCode 2, con rutas y esquemas de sesiones, mensajes y permisos; no ejecuta nada: sirve como contrato de referencia para el adaptador de `opencode.py`.
- `puente/OPENCODE_API.md` — Documenta la API real comprobada de `opencode serve` 1.19.3 y los cambios de OpenCode 2: autenticación, carpetas, sesiones, prompts, mensajes, interrupciones y permisos; es la guía con la que se implementa y revisa `opencode.py`.
- `puente/opencode.py` — Arranca, vigila, reinicia y diagnostica `opencode serve`, crea sesiones con la API v1 o v2, envía especificaciones, responde permisos y sigue tokens, costos, herramientas y cambios; habla por HTTP con OpenCode y es el ejecutor que usan Laboratorio, Arranque y el panel.
- `puente/broker.py` — Es el intermediario FastAPI local que conserva las llaves reales y reenvía peticiones y streams a las APIs de pago sin entregárselas a OpenCode; recibe llamadas de OpenCode, Planificador y Consejo, consulta `gasto` y relee las credenciales configuradas en cada petición.
- `puente/modelos.py` — Hace llamadas HTTP directas a Ollama y NVIDIA, genera embeddings y resume textos largos por partes; da una interfaz común a Consejo, Semántica, Guía, Auditoría y Revisor web, tomando modelos y direcciones de `config`.
- `puente/consejo.py` — Pide críticas en paralelo a varios asesores locales o de nube y reúne respuestas, errores y tiempos; aplica `privacidad`, usa `modelos` y la sesión de `broker`, y guarda las consultas con `registro` para las rutas del consejo.
- `puente/gasto.py` — Lleva los topes diario y mensual y bloquea modelos de pago cuando se agotan; calcula lo gastado a partir de `registro`, guarda límites en `DATOS` y sirve de cortacircuitos a Broker, Laboratorio y el panel.
- `puente/revisor_web.py` — Revisa hasta tres artefactos HTML con Edge sin red, captura temas claro y oscuro y pide una descripción visual a Ollama como pista, no como veredicto; trabaja con `artefactos`, `modelos` y `registro` para dejar capturas e informes locales.

## Memoria, directorio y guía

Estas piezas encuentran el contexto útil sin cargar el proyecto entero, conservan documentos del dueño y permiten llevar esa memoria a otra instalación sin incluir secretos.

- `puente/memoria.py` — Lista, lee, guarda y archiva documentos de contexto, y sincroniza las memorias de Claude Code con las copias de Neutron; usa las rutas de `config` y los proyectos de `privacidad`, y abastece al panel, al arranque, a Laboratorio y a Mudanza.
- `puente/directorio.py` — Construye `.neutron/mapa/` con un índice y notas de símbolos obtenidas del código real, incorpora memoria del proyecto y permite búsquedas a demanda; Laboratorio lo prepara por tarea y se apoya en `aislamiento`, `memoria`, `tablero` y otras herramientas para mantenerlo al día.
- `puente/guia.py` — Genera y cachea la guía alfabética de archivos y funciones, completando descripciones con un modelo local y enlazando búsquedas con el mapa; usa `directorio`, `modelos`, `paquete` y `semantica`, y Laboratorio la copia a cada worktree.
- `puente/paquete.py` — Selecciona un paquete breve de código por símbolos citados, llamadas y palabras del pedido, con referencias de archivo y línea; lo consumen Laboratorio, Guía y Semántica, y no llama a proveedores externos.
- `puente/semantica.py` — Busca contexto por significado con embeddings de Ollama, cachea vectores y reordena candidatos con ayuda local antes de formatear el paquete; habla con `modelos` y `paquete`, guarda su caché bajo `DATOS` y abastece la lectura a demanda de las tareas.
- `puente/mudanza.py` — Exporta e importa memorias, contexto, bandeja, catálogo, tablero y base de tareas en un ZIP validado, excluyendo llaves y rutas peligrosas y sin pisar datos vivos; coordina `config`, `memoria`, `registro` y `tablero`, y responde a las rutas de mudanza del panel.

## Producción y publicación

Cuando el trabajo ya fue revisado, estas piezas lo trasladan al proyecto real, crean puntos de retorno y preparan versiones productivas sin perder la posibilidad de volver atrás.

- `puente/produccion.py` — Lleva el trabajo de dev al proyecto, prueba esa zona y migra desde una copia limpia del commit elegido a releases con entorno, manifiesto y huellas propios; coordina `aislamiento`, `jaula`, `registro` y `privacidad`, y atiende las acciones del panel y de Estudio.
- `puente/publicar_carpeta.py` — Publica aplicaciones que ya corren desde una carpeta: copia solo el último commit sin secretos, muestra una vista previa, respalda, reinicia, comprueba salud y deshace si falla; colabora con `produccion`, `privacidad` y `procesos`, y la invocan el panel y los scripts de publicación.
- `puente/versiones.py` — Convierte «Aceptar» en un commit y una etiqueta `neutron/funciona`, lista esos puntos y restaura uno guardando antes lo descartado en otra rama; habla con Git mediante `procesos` y da a Estudio y al modo simple una vuelta atrás comprensible sin usar Git directamente.
- `puente/doctor.py` — Diagnostica Python, herramientas, OpenCode, llaves, Ollama, catálogo, worktrees, base de datos y gasto, con arreglos opcionales e informe sin secretos; consulta los módulos correspondientes y HTTP solo al probar llaves, y entrega resultados a Arranque y al panel.

## Panel, escritorio y asesores

La cara visible de Neutron: el panel web que ve el dueño (y lee Claude), la página simple para quien recién empieza, las rutas HTTP que atienden cada pantalla, la app de escritorio con ventana nativa, la vista previa segura de los HTML generados y el navegador que conversa con las IAs externas.

- `puente/panel.py` — Es la app web local (FastAPI) que el dueño ve y que Claude lee en `/api/estado`: sirve `panel/index.html` y expone las rutas `/api/*` de tareas, fila, aprobaciones, gasto, llaves, memoria, doctor y catálogo; exige la cabecera `X-Orq` y un origen local para las acciones, y coordina `catalogo`, `cola`, `gasto`, `memoria`, `doctor`, `opencode`, `produccion`, `registro` y `vista`.
- `puente/panel/plantilla.html` — La plantilla fuente del panel: una sola página con todo el HTML, CSS y JavaScript de la interfaz; no se sirve tal cual, sino que `scripts/armar_panel.py` la combina con el boceto aprobado para generar `index.html`.
- `puente/panel/index.html` — El panel terminado que abre el dueño (se genera a partir de `plantilla.html`): pinta tareas, laboratorio, producción, asesores y gasto, y habla por `fetch` con las rutas de `panel.py` y de `puente/rutas/`.
- `puente/panel/simple.html` — La página del «modo simple» (Crear, Construyendo y Probar): una interfaz guiada de pocos pasos para personas que empiezan, que llama a las rutas de `puente/rutas/simple.py` y `puente/rutas/simple_pagina.py`.
- `puente/escritorio.py` — Convierte Neutron en app de escritorio: arranca lo mismo que `arranque` y abre la página del panel en una ventana nativa con pywebview (Edge WebView2), con el servidor en un hilo que se apaga al cerrar; registra el navegador de asesores y cae al navegador si la ventana no está disponible.
- `puente/vista.py` — Sirve la vista previa segura de los HTML que genera la IA: un servidor aparte en 127.0.0.1 con token por arranque, iframe con sandbox y CSP estricta, leyendo solo la carpeta de la tarea; consulta `registro` y lo usa `panel.py`.
- `puente/pestanas.py` — Mantiene las pestañas WebView2 de los asesores dentro de la app de escritorio: crea la ventana nativa con una pestaña por plataforma, ejecuta JavaScript y escribe preguntas como teclado; lo usa `asesores_web.py` y se apoya en pywebview.
- `puente/asesores_web.py` — Conduce el navegador de asesores (ChatGPT, DeepSeek, Gemini y Mistral): abre cada plataforma en su pestaña, escribe la pregunta, espera la respuesta y la guarda en la bandeja; aplica `privacidad` (nunca `solo_local`), respeta el ritmo entre consultas y usa `pestanas` y `registro`.
- `puente/rutas/__init__.py` — Declara el grupo de rutas del panel que viven en su propio archivo (Neutron v2) y expone `incluir`, que suma el `router` de cada módulo de la carpeta a la app al final de `panel.py`.
- `puente/rutas/simple.py` — Las rutas `/api/simple` del modo simple: crear proyecto, construir desde un plan, consultar estado, detener y aceptar cambios; exige `_origen_local` y delega en `estudio`.
- `puente/rutas/simple_pagina.py` — Sirve la página de inicio del modo simple (las pantallas Crear, Construyendo y Probar) sin lógica propia; contesta al navegador con `panel/simple.html`.
- `puente/rutas/experto.py` — Las rutas del panel «modo experto»: la sala de pruebas con sus comprobaciones, el Consejo («Pregunta a varias IAs») y «⏸ Parar todo»; habla con `sala`, `artefactos`, `consejo`, `cola`, `gasto` y `registro`.
- `puente/rutas/asesores_web.py` — Las rutas `/api/asesores_web` del navegador de asesores (abrir pestaña y estado por pasos); devuelve 409 si el panel no corre dentro de la app y delega en `asesores_web.py`.
- `puente/rutas/mudanza.py` — Las rutas `/api/mudanza`: exportar todo a un `.zip` y restaurarlo desde otro equipo; valida rutas, evita pisar datos vivos y llama a `mudanza`.
- `puente/rutas/tablero.py` — Las rutas `/api/tablero` del tablero compartido: listar, tomar, agregar, anotar, cerrar, liberar y buscar pendientes; habla con `tablero` y pinta la pestaña Tablero del panel.

## Agregado el 2026-11-23

Lo escribió un modelo local con los hechos del código (las líneas con [m]; son una pista, confírmalas). Las demás salen del propio archivo.

- `puente/agentes.py` — Gestiona los agentes y sus roles, interactúa con módulos de rutas, servidores MCP y pruebas para coordinar tareas. [m]
- `puente/audio_local.py` — Gestionar música local y paquetes de ACE-Step en carpeta del usuario, leyendo/escritiendo datos atómicos y verificando instalaciones de VLC, FFmpeg y uv. [m]
- `puente/buscar.py` — Busca código específico en archivos de texto y fusiona hallazgos con definiciones existentes, guiándose por rutas y tiempos de ejecución. [m]
- `puente/colaboracion.py` — Gestiona obras en progreso y sus segmentos colaborativos, interactuando con módulos de cola, laboratorio, pizarra y privacidad. [m]
- `puente/colibri.py` — Valida carpetas de Colibri, busca su ubicación en equipo.yaml o disco portátil y copia la carpeta a un destino propuesto junto a Neutron. [m]
- `puente/cupos.py` — Calcula las raciones de tokens para cada familia basándose en configuraciones globales y consulta datos históricos compartidos. [m]
- `puente/datos_abiertos.py` — Conecta con APIs públicas de datos gubernamentales usando un cliente inyectado para obtener respuestas JSON válidas. [m]
- `puente/decisiones.py` — Guarda decisiones de arquitectura en formato estandarizado y se consulta por funciones de slug, fechas y carpetas. [m]
- `puente/dependencias_seguras.py` — Normaliza nombres de paquetes según PEP 503 y consulta vulnerabilidades en OSV para validar nuevas dependencias. [m]
- `puente/deshacer.py` — Gestiona la reversión de commits mediante funciones internas y coordina con módulos de procesos y registro. [m]
- `puente/directorio_doc.py` — Verifica qué archivos están versionados pero no en el directorio y lista los nombres válidos para su actualización. [m]
- `puente/ejecutor_web.py` — Ejecuta una IA web para procesar comandos de plataformas disponibles y leer archivos del encargo. [m]
- `puente/encargos.py` — Encarga pedidos en palabras usando funciones locales y consultando otros módulos del puente para buscar rutas y configurar instrucciones. [m]
- `puente/encuentro.py` — Conecta equipos a través de Neutron y sus proyectos, compartiendo rutas de encuentro y configuraciones en tiempo real. [m]
- `puente/explicar.py` — Compara cambios en el código contra un commit base para generar un resumen de tareas sin usar modelos. [m]
- `puente/grafo.py` — Conecta un grafo de símbolos con carpetas de espejo y rutas relativas, interactuando con configuraciones, procesos y tests específicos. [m]
- `puente/html_a_video.py` — Captura cuadros de animaciones HTML con Playwright y los procesa mediante FFmpeg para generar un video final. [m]
- `puente/impacto.py` — Compara cambios en módulos de impacto y gestiona rutas para importar paquetes, saltando archivos ignorados por git. [m]
- `puente/investigar.py` — Investiga en la web a demanda leyendo datos de configuración y consultando sitios permitidos para buscar preguntas de StackExchange. [m]
- `puente/lecciones.py` — Gestiona las lecciones guardadas en base de datos, interactuando con módulos de configuración, llamadas, modelos y privacidad para gestionar vistas y fechas. [m]
- `puente/llamados.py` — Registra quién llama a una IA y guarda el origen de la tarea en un tablero de bitácora. [m]
- `puente/local.py` — Conecta a servicios internos como Colibri o Ollama para gestionar clientes compartidos y realizar GETs a puertos locales. [m]
- `puente/modelos_locales.py` — Define qué modelos locales sirven a Neutron, dónde corren y cuáles sobran, cruzando catálogos con configuraciones instaladas. [m]
- `puente/nube.py` — Sincroniza memorias de Neutron entre equipos, fusionando proyectos y gestionando rutas locales sin rutas. [m]
- `puente/obra.py` — Normaliza rutas, verifica ciclos y valida obras sin modelos, coordinándose con configuración y colaboración. [m]
- `puente/panel/estudio.html` — Estudia Neutron y coordina música, voz, rejilla, enlaces, fechas, tamaño y otros elementos. [m]
- `puente/panel/oficina.html` — Muestra fichas y permite igualar esquemas, ver estados de perfiles, variar temas y mostrar el tema actual. [m]
- `puente/paquetes/acestep_runner.py` — El script lee argumentos y convierte formatos de audio antes de iniciar el runner de ACE-Step dentro del entorno virtual. [m]
- `puente/pizarra.py` — Conecta pizarras de obras mediante dependencias y notas, interactuando con configuraciones y pruebas de colaboración. [m]
- `puente/portero.py` — Verifica la configuración de los agentes sin modelo y extrae rutas con texto de cadenas del JSON. [m]
- `puente/preguntas.py` — Consulta preguntas atascadas de una IA, interactuando con configuraciones, guías y modelos para leer entradas y responder ubicaciones. [m]
- `puente/presentaciones.py` — Convierte diapositivas a PDF y video, usando módulos de presentación locales y pruebas para validar las exportaciones. [m]
- `puente/radar.py` — Procesa tuplas de versiones y calcula retrasos, usando dependencias seguras para consultar fuentes y agregar elementos únicos. [m]
- `puente/recursos.py` — Monitorea el consumo de memoria y recursos locales, interactuando con módulos de rutas, servidores MCP y tests para gestionar costos. [m]
- `puente/repos_ajenos.py` — Lee repositorios públicos de GitHub externos, usando funciones de clonamiento local y gestión de licencias con otros módulos de configuración y procesos. [m]
- `puente/rutas/agentes.py` — Conecta el directorio de agentes a su panel visual para gestionar rutas y roles. [m]
- `puente/rutas/colibri.py` — Controla el encendido y apagado de Colibri desde el panel, usando funciones para arrancar, traer datos y parar el servicio. [m]
- `puente/rutas/encargos.py` — Conecta el módulo de encargos con el panel y los encargos previos para gestionar rutas de aprobación locales. [m]
- `puente/rutas/encuentro.py` — Verifica la conexión del disco y sincroniza los datos entre equipos usando archivos de panel y encuentro. [m]
- `puente/rutas/estudio.py` — Crea una carpeta de videos y música, gestiona fichas JSON y abre archivos o el explorador de Windows. [m]
- `puente/rutas/llamados.py` — Gestiona la bitácora de llamados consultando el panel y el archivo de llamadas para registrar quién convoca. [m]
- `puente/rutas/mapa.py` — Genera un mapa visual de rutas usando Graphify y consulta información de carpeta y estado para decidir su visualización. [m]
- `puente/rutas/oficina.py` — Define una función que asigna el valor 'oficina' a un índice 18, gestionando la lógica del tablero de oficina. [m]
- `puente/rutas/recursos.py` — Calcula el consumo de recursos de Neutron y tu equipo para generar reportes de gasto y cuotas. [m]
- `puente/rutas/salud.py` — Define la lógica de la ruta de salud, interactuando con el panel para gestionar registros y métricas de rendimiento. [m]
- `puente/rutas/vigilantes.py` — Coordina la ejecución de rutas para vigilantes, interactuando con el panel de control y gestionando listas de datos. [m]
- `puente/rutas/voz.py` — Configura la instalación de la voz local en el estudio, interactuando con módulos de sugerencias y estados de configuración. [m]
- `puente/salud.py` — Conecta con el registro de salud para medir métricas y dar consejos basados en los datos del ejecutor. [m]
- `puente/skills_tarea.py` — Define las habilidades disponibles para tareas de OpenCode y gestiona sus vectores de descripción, interactuando con configuraciones y modelos. [m]
- `puente/terminado.py` — Define criterios de encargo para Neutron, consultando funciones como _sin_marcas y _claves, junto con modelos y vigilantes. [m]
- `puente/version.py` — Verifica el estado de los commits y anota la versión actual en el archivo de datos. [m]
- `puente/viaje.py` — Verifica que todos los commits estén en el disco, revisa tareas pendientes y confirma que los worktrees viajan correctamente antes de desconectar. [m]
- `puente/video_local.py` — Busca la carpeta de HVE por defecto, consulta su motor y ejecuta comandos fijos para leer tiempos, renderizar cuadros y procesar secuencias. [m]
- `puente/vigilantes.py` — Define agentes locales que consultan modelos y usan módulos de configuración, llamadas y privacidad para gestionar tareas. [m]
- `puente/voz_local.py` — Gestiona la voz local para narrar videos de Neutron, descargando y validando archivos con SHA-256 antes de extraerlos. [m]
- `puente/web.py` — Lee páginas públicas y coordina con módulos de vigilancia e investigación para filtrar contenido no público. [m]
