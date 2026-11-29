# Scripts y pruebas de Neutron

Un **script** es un programa auxiliar que automatiza una tarea, como instalar, empaquetar o medir; algunos se ejecutan a mano y otros los llama Neutron. Una **prueba** es código que comprueba automáticamente que una parte sigue funcionando y avisa si un cambio la rompe. Desde la carpeta raíz, todas las pruebas se corren con `.venv\Scripts\python.exe -m pytest -q`; para correr solo un archivo, se agrega su ruta, por ejemplo `.venv\Scripts\python.exe -m pytest -q tests\test_cola.py`.

## Scripts: herramientas de instalación, construcción y mantenimiento

Esta carpeta reúne los comandos que preparan Neutron, conectan sus procesos, generan entregables y hacen comprobaciones puntuales. Cada línea indica también cuándo se usa.

- `scripts/app_neutron.py` — Arranca `puente.escritorio`, muestra los errores en una ventana y deja registro en `datos`; es la entrada de `Neutron.exe` al empaquetar con PyInstaller y también se puede lanzar a mano con Python.
- `scripts/armar_guia.py` — Genera la guía de teléfono de un repositorio llamando a `puente.guia`; se corre a mano con la ruta del repositorio, con `--sin-modelo` si solo se quiere usar código y caché.
- `scripts/armar_panel.py` — Combina los estilos de `borradores/panel.html` con `puente/panel/plantilla.html` para generar `puente/panel/index.html`; se corre a mano tras editar esos archivos y también lo llama `construir_app.ps1` antes de empaquetar.
- `scripts/construir_app.ps1` — Construye y prueba `Neutron.exe` y `neutron-mcp.exe` mediante `armar_panel.py`, PyInstaller y `neutron.spec`; se corre a mano para actualizar `app\` de uso diario o, con `-Repartir`, para preparar `dist\Neutron`.
- `scripts/consumo_opencode.py` — Lee en modo de solo lectura la base local de OpenCode y resume respuestas, tokens, costo y límite gratuito por fecha, modelo y origen; se corre a mano, por defecto para el día actual.
- `scripts/empaquetar.py` — Crea en `dist\` un ZIP personal para llevar Neutron a otro equipo y otro para compartir sin datos privados, y revisa este último; se corre a mano cuando se quiere empaquetar la carpeta.
- `scripts/entorno.ps1` — Carga las variables de `.env` en el proceso actual y apunta `OPENCODE_CONFIG` a la configuración del repositorio; lo importan otros scripts de PowerShell, como `opencode-serve.ps1`, y también se puede cargar a mano con `. .\scripts\entorno.ps1`.
- `scripts/instalar_claude.py` — Usa `puente.instalar` para conectar Neutron con Claude Code y OpenCode y avisa con código de salida 1 si Claude no queda conectado; lo ejecutan `setup.ps1`, `Neutron.bat` y la app al arrancar, además de poder correrse a mano.
- `scripts/llevar_a_productivo.py` — Ofrece la línea de comandos de `puente.publicar_carpeta` para previsualizar, publicar o deshacer la versión productiva de un proyecto; se corre a mano, sin `--aplicar` para solo ver los cambios y con las opciones correspondientes para aplicarlos o revertirlos.
- `scripts/mcp_neutron.py` — Es la entrada de `neutron-mcp.exe`: sirve `servidor_mcp` por stdio a Claude Code u OpenCode, o arranca como proceso separado el broker, la instalación o el doctor; esos programas lo invocan al trabajar con la app empaquetada y su modo `--doctor` también sirve a mano.
- `scripts/medir_directorio.py` — Evalúa modelos pequeños de Ollama sobre archivos reales para medir nombres inventados, lectura completa y tiempo, y guarda resultados en `datos\medicion_directorio.jsonl`; se corre a mano con modelos o con `--resumen` al comparar candidatos para el directorio.
- `scripts/medir_mapa.py` — Compara lecturas y aciertos de tareas con y sin mapa usando `puente.laboratorio`, `puente.registro` y la base de OpenCode, y guarda mediciones en `datos\medicion_mapa.jsonl`; se corre a mano con `correr`, `vagas` o `resumen`, teniendo en cuenta que las pasadas consumen cupo de Go.
- `scripts/neutron.spec` — Define para PyInstaller los dos ejecutables, los recursos del panel, metadatos e importaciones ocultas y la carpeta común `_neutron`; no se ejecuta solo: lo usa `construir_app.ps1` al empaquetar.
- `scripts/opencode-serve.ps1` — Levanta `opencode serve` únicamente en `127.0.0.1`, con la contraseña y configuración cargadas por `entorno.ps1`; se corre a mano cuando se necesita el servidor local, por defecto en el puerto 4096.
- `scripts/probar_mcp.py` — Abre un cliente MCP por stdio hacia `servidor_mcp.py` para listar herramientas o llamar una con argumentos JSON; se corre a mano para diagnosticar el mismo canal que usa Claude Code.
- `scripts/publicar.py` — Reúne en `publicacion\neutron` solo archivos versionados y documentación pública, crea un `proyectos.yaml` de ejemplo y bloquea la copia si detecta datos personales; se corre a mano antes de publicar en GitHub.
- `scripts/revisar_pagina.py` — Usa `puente.revisor_web` y el Edge local para comprobar errores de una página y guardar capturas, con opciones de temas, móvil y descripción visual; se corre a mano antes de integrar un diseño.
- `scripts/setup.ps1` — Prepara y repara Python, el entorno, dependencias, conexiones y modelos de Neutron en el equipo actual; `Neutron.bat` lo ejecuta en cada arranque con `-Silencioso` y también se corre a mano, con `-DescargarModelos` cuando hagan falta los modelos.

## Base común, configuración y núcleo del puente

Estas pruebas preparan un entorno seguro para toda la suite y comprueban las piezas compartidas que usa el resto de Neutron.

- `tests/conftest.py` — Define accesorios automáticos de pytest que redirigen la configuración y las cachés a carpetas temporales, ocultan las llaves reales, desactivan Ollama y simulan OpenCode 2; así las pruebas de `instalar`, `broker`, `guia`, `semantica` y la escalera no dependen del equipo ni lo modifican.
- `tests/test_config_equipo.py` — Comprueba que `equipo.yaml` se superpone por secciones a `config/orquestador.yaml`, de modo que cada equipo pueda ajustar la configuración sin sustituirla entera.
- `tests/test_puente.py` — Reúne las pruebas centrales de `modelos`, `privacidad`, `registro`, `memoria`, `catalogo`, `opencode` y `laboratorio`: texto, aprobaciones, proyectos `solo_local`, contexto, worktrees, reintentos, costos, broker, doctor, jaula y paso a productivo, entre otros recorridos del puente.

## Fila, Laboratorio y delegación de tareas

Este grupo sigue el recorrido del trabajo: planificarlo, ponerlo en la fila durable, delegarlo en una copia aislada, conservar sus artefactos y reintentarlo sin perder las indicaciones humanas.

- `tests/test_artefactos_auditoria.py` — Comprueba la fase 1 del Laboratorio, la generación y conservación de artefactos y la auditoría local de lo ejecutado, sin necesitar red ni Ollama.
- `tests/test_cola.py` — Prueba `puente.cola`, la fila durable de tareas de Neutron v2: cómo se guardan, ordenan y cambian de estado los trabajos para poder continuarlos.
- `tests/test_cola_conectada.py` — Verifica que la cola de `puente.cola` queda conectada con las rutas del panel y las herramientas MCP, de modo que ambos vean y operen las mismas tareas.
- `tests/test_estudio.py` — Recorre `puente.estudio` desde la creación de un proyecto por plantilla hasta planificar, construir, probar en la sala y aceptar una versión; también comprueba los bloqueos por comprobaciones críticas y la seguridad de sus rutas HTTP.
- `tests/test_plan.py` — Comprueba el esquema, la carga y la verificación determinista de los planes de `puente.plan`, para detectar planes incompletos o incumplidos sin depender de la opinión de un modelo.
- `tests/test_planificador.py` — Prueba `puente.planificador`, que prepara los planes de Neutron v2 sin Claude, y valida las decisiones y salidas con las que luego trabaja el Laboratorio.
- `tests/test_reintento_nota.py` — Verifica que `laboratorio.preparar_reintento` conserva una sola vez la indicación humana a través de reintentos automáticos, reemplaza una corrección humana anterior y no duplica el pedido original.
- `tests/test_relevo_opencode.py` — Comprueba la autonomía sin Claude: el relevo hacia OpenCode, Neutron ejecutándose dentro de OpenCode y el manejo de las carpetas de trabajo que permite continuar las tareas.
- `tests/test_segmento.py` — Prueba la verificación acotada de cada segmento de obra en `puente.laboratorio`, el rechazo de comandos ajenos o encadenados y el traslado de `.neutron/guia/GUIA.md` a la carpeta de la tarea.

## Aislamiento, privacidad y límites

Estas pruebas protegen al dueño y a su equipo: comprueban que una tarea no se salga de lo permitido, no exponga secretos ni consuma recursos sin tope.

- `tests/test_guardian.py` — Prueba el guardián determinista de Neutron v2, la pieza que aplica reglas comprobables a la ejecución en vez de confiar únicamente en el criterio de una IA.
- `tests/test_presupuesto.py` — Comprueba los presupuestos de tokens, turnos y archivos por tarea y que el Laboratorio detecte y frene los excesos previstos.
- `tests/test_procesos.py` — Verifica que los procesos hijos de Neutron se lancen sin ventanas de consola, para que el panel y los ejecutores no interrumpan al dueño con consolas emergentes.
- `tests/test_secretos_opencode.py` — Comprueba que las reglas de cada sesión de OpenCode 2 impidan a los agentes leer llaves y que las rutas de acceso a secretos sean rechazadas antes de llegar al modelo.

## Modelos, OpenCode y asesores

Aquí se comprueba cómo Neutron elige y releva modelos, controla sus llamadas y organiza las respuestas de los asesores sin necesidad de consumir las APIs reales.

- `tests/test_asesores_api.py` — Prueba los asesores Gemini y Mistral por API junto con el broker, la lectura protegida de llaves y el control de gasto, usando respuestas simuladas en lugar de la red.
- `tests/test_asesores_web.py` — Comprueba `puente.asesores_web`, el navegador de asesores integrado en la app, incluida su interacción con las sesiones web y el panel.
- `tests/test_consejo.py` — Prueba `puente.consejo`, que reúne un consejo de IAs por API, y sus reglas para pedir y combinar respuestas de varios asesores.
- `tests/test_consultas.py` — Verifica `registrar_consulta` en `servidor_mcp.py`, especialmente el registro y tratamiento de consultas en las que participan dos asesores bajo un mismo pedido.
- `tests/test_medir_directorio.py` — Comprueba las partes de `scripts/medir_directorio.py` que no requieren llamar a Ollama: extracción de nombres, trampas, interpretación de respuestas y resumen de las mediciones de modelos.
- `tests/test_opencode_go_api.py` — Prueba la integración con OpenCode Go en el broker, las llaves, el gasto y el Consejo, con llamadas simuladas y sin red.
- `tests/test_opencode_go_escalera.py` — Verifica que la escalera de ejecutores prefiera el plan OpenCode Go y sus modelos con proveedor `go` antes de recurrir a las alternativas.
- `tests/test_opencode_silencio.py` — Prueba `_motivo_silencio` de `puente.opencode`: distingue un paso que aún razona o tiene una herramienta en marcha de uno vacío, cerrado o excedido que sí debe cortarse.
- `tests/test_pedidos.py` — Comprueba con qué modelo debe empezar cada pedido del dueño, de acuerdo con el tipo de trabajo y las preferencias configuradas para la escalera.

## Panel, escritorio y ayuda visual

Este grupo prueba lo que ve y usa el dueño: las pantallas simple y experta, la ventana de escritorio, el tablero, los temas y el revisor de páginas.

- `tests/test_donde.py` — Comprueba la vista «Dónde está el trabajo», que muestra en el panel la etapa y ubicación de cada tarea entre la copia aislada, la revisión y producción.
- `tests/test_escritorio.py` — Prueba `puente.escritorio`: el panel corre en un hilo, la ventana nativa se abre encima y ambos coordinan el arranque y cierre de la app.
- `tests/test_experto.py` — Verifica las rutas del «modo experto» de `puente.rutas.experto`, sus respuestas y los controles de seguridad que protegen las acciones del panel.
- `tests/test_obra_ayuda.py` — Comprueba que el modo simple incluya la ayuda de tres pasos y enlace a la ayuda completa, y que la plantilla de contratos y la guía de `obras/` conserven sus secciones comunes.
- `tests/test_revisor_web.py` — Prueba `puente.revisor_web` con Edge o simulaciones: errores de consola y JavaScript, red bloqueada, capturas de escritorio y móvil, temas claro y oscuro, descripción con Ollama e informes de las páginas de una tarea.
- `tests/test_rutas_conocidos.py` — Comprueba que `puente.rutas.CONOCIDOS` nombre todos los módulos de rutas del panel, para que ninguno falte cuando PyInstaller arma el ejecutable.
- `tests/test_simple_pagina.py` — Verifica que la página del modo simple sirva sus tres pantallas y mantenga el recorrido básico del dueño sin depender de la interfaz experta.
- `tests/test_tablero.py` — Prueba `puente.tablero` y sus rutas: el tablero compartido donde se listan pendientes, se consulta cada trabajo y se dejan notas para coordinar a las personas y los agentes.
- `tests/test_tema.py` — Comprueba la obra «modo día»: un solo juego de variables de tema mantiene coherentes los colores claros y oscuros de las páginas del panel.

## Directorio, memoria, guía y paquetes de contexto

Estas pruebas comprueban cómo Neutron encuentra código y decisiones previas y entrega a cada tarea un contexto útil, sin filtrar llaves ni contenido de proyectos `solo_local`.

- `tests/test_directorio.py` — Prueba `puente.directorio` y las búsquedas asociadas: crea y limpia el mapa `.neutron`, omite secretos, encuentra archivos sin distinguir tildes y filtra la memoria y las notas del tablero según proyecto y privacidad.
- `tests/test_guia.py` — Comprueba `puente.guia`: genera descripciones con docstrings y modelos, descarta nombres inventados o repetidos, reintenta lotes, reutiliza la caché por contenido, protege llaves y busca combinando significado y palabras.
- `tests/test_paquete.py` — Prueba el paquete de contexto de `puente.paquete` sin modelo: selecciona y presenta el código pertinente para un pedido usando referencias concretas del proyecto.
- `tests/test_paquete_tarea.py` — Verifica que el Laboratorio arme el paquete cuando el pedido cita símbolos reales con guion bajo, mayúsculas internas o comillas, y que lo omita ante palabras comunes, referencias inexistentes, intentos anteriores o la opción desactivada.
- `tests/test_semantica.py` — Prueba `puente.semantica` con vectores y Ollama simulados: indexación incremental, caché, ranking por significado y palabras, selección del lector, descarte de inventados, lotes y comportamiento cuando el servicio falla o la opción está apagada.

## Sala, plantillas, versiones y paso a producción

El último grupo comprueba el camino desde una plantilla o una tarea terminada hasta una aplicación que se puede probar, aceptar, publicar, mover y recuperar.

- `tests/test_checks_navegador.py` — Prueba los chequeos de navegador de `puente.sala`, que abren la aplicación en prueba y detectan si carga y responde antes de darla por buena.
- `tests/test_lanzador.py` — Verifica que `Neutron-app.bat` compare la versión del código y la del ejecutable para abrir la más reciente, en vez de lanzar un `Neutron.exe` viejo.
- `tests/test_mudanza.py` — Comprueba `puente.mudanza` y sus rutas al trasladar Neutron de carpeta o equipo, conservando la configuración necesaria y evitando que queden rutas viejas en el panel.
- `tests/test_plantilla_juego_web.py` — Copia la plantilla `juego-web` a una carpeta limpia y comprueba que su estructura y sus pruebas funcionen fuera del repositorio, como lo haría una tarea real.
- `tests/test_plantilla_programa_archivos.py` — Prueba de principio a fin la plantilla «programa que procesa archivos»: Neutron la instancia, ejecuta su procesamiento y verifica los resultados esperados.
- `tests/test_publicar.py` — Comprueba `scripts/publicar.py`: la copia pública usa solo archivos versionados, incorpora la documentación correcta y bloquea llaves, datos personales y rutas internas antes de publicar en GitHub.
- `tests/test_publicar_carpeta.py` — Prueba `puente.publicar_carpeta` sin red y dentro de carpetas temporales: vista previa, publicación desde el commit, conflictos, respaldo y vuelta atrás de una app en producción.
- `tests/test_sala.py` — Comprueba el motor de «Probar» de `puente.sala`: levantar la aplicación en un entorno controlado, ejecutar comprobaciones y detener sus procesos al terminar.
- `tests/test_versiones.py` — Prueba `puente.versiones` sobre repositorios Git temporales: aceptar versiones, ordenar el historial, volver a una anterior, conservar lo descartado y los archivos ignorados como `.venv`, y explicar los errores.

## Agregado el 2026-11-23

Lo escribió un modelo local con los hechos del código (las líneas con [m]; son una pista, confírmalas). Las demás salen del propio archivo.

- `scripts/Guardar en mi memoria.bat` — Este script guarda datos en memoria y comunica con otras piezas para gestionar el estado de la aplicación. [m]
- `scripts/LEEME-desarrollo.txt` — (documento o dato del proyecto)
- `scripts/LEEME-otro-equipo.txt` — (documento o dato del proyecto)
- `scripts/armar_usb.ps1` — Este script PowerShell ejecuta comandos en línea de consola para configurar dispositivos USB usando parámetros específicos. [m]
- `scripts/instalador.ps1` — Este script PowerShell instala componentes y gestiona dependencias en el entorno de ejecución. [m]
- `scripts/neutron.iss` — (documento o dato del proyecto)
- `tests/test_agentes.py` — Gestiona un directorio de agentes definiendo roles y modelos, validando rutas y fechas mientras comunica con módulos de puente para encargos, investigación y registros. [m]
- `tests/test_aislamiento_dev_compartido.py` — Coordina la instalación compartida de la aplicación y gestiona pruebas de rutas y congelamiento de paquetes en el repositorio Neutron. [m]
- `tests/test_asesores_panel.py` — Ejecuta pruebas de integración con módulos web y paneles para validar rutas y operaciones de gestión de IAs. [m]
- `tests/test_asesores_usuario.py` — Verifica datos temporales de asesores desde un archivo JSON y limpia información agregada antes de actualizar el sistema web. [m]
- `tests/test_audio_local.py` — Ejecuta pruebas de audio locales y runner ACE-Step usando paquetes JSON locales y instalaciones virtuales. [m]
- `tests/test_buscar_codigo.py` — Busca información exacta combinando resultados de búsqueda, índices y guías en un entorno controlado. [m]
- `tests/test_colaboracion.py` — Coordina tareas entre obras en marcha y pizarras de colaboración, verificando que los segmentos descubiertos se transmitan correctamente. [m]
- `tests/test_colibri_chat.py` — Conecta a la API de Colibri para obtener respuestas y validar que el modelo funcione correctamente. [m]
- `tests/test_colibri_motor.py` — Ejecuta pruebas de adaptabilidad de hardware, validando que cada equipo cargue su motor correcto y busque Python automáticamente. [m]
- `tests/test_colibri_traer.py` — Copia un disco portátil a un equipo usando una carpeta de prueba con funciones de instalación y copias. [m]
- `tests/test_criterios_en_fondo.py` — Verifica que los criterios se cumplan en eventos específicos y maneje alertas de dependencias locales. [m]
- `tests/test_cupos.py` — Conecta con dos módulos de puente para gestionar pruebas de raciones y avisos de proveedor en el mes de noviembre. [m]
- `tests/test_datos_abiertos.py` — Conecta con un puente de datos abiertos para gestionar catálogos y consultas SQL. [m]
- `tests/test_decisiones.py` — Ejecuta pruebas de puente que validan decisiones de memoria ADR y interactúan con módulos de registro y búsqueda. [m]
- `tests/test_dependencias_seguras.py` — Define una clase de respuesta falsa y un cliente falso para simular peticiones HTTP sin red. [m]
- `tests/test_deshacer.py` — Coordina la regla 12 de desarrollo seguro para revertir cambios en un proyecto git registrado como 'p'. [m]
- `tests/test_directorio_doc.py` — Actualiza un directorio con un modelo local usando una pieza externa y verifica pruebas de inventario. [m]
- `tests/test_directorio_neutron.py` — Verifica que cada archivo esté en su documento y que las líneas indiquen correctamente qué hacen. [m]
- `tests/test_doctor_modelos.py` — Define modelos locales de Neutron y verifica funciones como Respuesta, config y tests de ausencia de Ollama. [m]
- `tests/test_ejecutor_web.py` — Ejecuta pruebas de una IA web que actúa como peldaño de escalera, interactuando con componentes de navegación y tareas de gestión de archivos. [m]
- `tests/test_encargos.py` — Coordina con puentes para gestionar encargos locales, validando modelos y pruebas de integración antes de redactar plantillas. [m]
- `tests/test_encuentro.py` — Coordina un encuentro entre equipos mediante funciones de clonación, escritura y commits, interactuando con módulos de configuración y tablero. [m]
- `tests/test_explicar.py` — Simula el registro de pruebas sin tocar la base real y valida dependencias de modelos sin usar Ollama. [m]
- `tests/test_grafo.py` — Prueba validaciones de un grafo usando una pieza externa que define su estructura. [m]
- `tests/test_html_a_video.py` — Simula Playwright y FFmpeg para probar una página falsa que registra capturas y devuelve duraciones. [m]
- `tests/test_impacto.py` — Ejecuta pruebas de impacto que simulan cambios en el sistema sin usar modelos ni reemplazar dependencias. [m]
- `tests/test_integrar_espera.py` — Integra pruebas de espera y correcciones de tareas utilizando módulos de aislamiento, laboratorio, privacidad y producción. [m]
- `tests/test_integrar_secretos.py` — Valida que ningún secreto como llaves o tokens se integre en proyectos git registrados. [m]
- `tests/test_investigar.py` — Investiga dinámicamente puertos y destinos reales, conectándose a módulos de privacidad y servidores MCP para validar datos sin anuncios. [m]
- `tests/test_lecciones.py` — Conecta con dos módulos de puente para gestionar las lecciones y sus pruebas de validación. [m]
- `tests/test_lecciones_ciclo.py` — Coordina la gestión de ciclos de lecciones mediante funciones de estado y pruebas que interactúan con módulos de configuración y lógica de lecciones. [m]
- `tests/test_leer_web.py` — Lee una página web pública resolviendo direcciones falsas mediante un puente de privacidad y web. [m]
- `tests/test_limites.py` — Define pruebas de límites para proveedores usando puentes de aislamiento y laboratorios. [m]
- `tests/test_llamados.py` — Coordina pruebas de llamadas a IA, validando flujos de apertura, cierre y errores mediante módulos de configuración y laboratorios. [m]
- `tests/test_mcp_revisar_pagina.py` — Conecta el revisor web y el servidor MCP para revisar archivos HTML dentro de un proyecto simulado. [m]
- `tests/test_modelos_locales.py` — Verifica que los modelos locales estén instalados y consulta la configuración para determinar qué se usa o falta. [m]
- `tests/test_nube.py` — Conecta las memorias de OneDrive con las funciones de encuentro, lecciones y tablero en el puente. [m]
- `tests/test_obra.py` — Prueba de puentes verifica dependencias y archivos temporales sin usar datos reales. [m]
- `tests/test_oficina.py` — Conecta con el puente panel para gestionar el estado activo del tablero #109 y procesa llamadas reales. [m]
- `tests/test_panel_encuentro.py` — Ejecuta pruebas de rutas de encuentro entre equipos usando módulos puente y panel. [m]
- `tests/test_pizarra.py` — Conecta con una carpeta temporal para guardar notas de obras y gestionar pruebas de lectura, publicación y dependencias. [m]
- `tests/test_plantilla_movimiento.py` — Ejecuta pruebas deterministas de movimiento usando JavaScript y Playwright para validar comportamientos específicos sin dependencias externas. [m]
- `tests/test_portero.py` — Ejecuta pruebas de funciones como escritura JSON y validación de casillas vacías usando componentes del puente portero. [m]
- `tests/test_preguntas.py` — Ejecuta pruebas de reglas y modelos para validar que una IA atascada responde preguntas mediante consultas externas en lugar de adivinar. [m]
- `tests/test_presentaciones.py` — Simula Playwright y FFmpeg para crear un PDF mínimo válido con objetos específicos. [m]
- `tests/test_proveedores_nuevos.py` — Ejecuta pruebas de integración con módulos del puente para validar conectividad y costos de servicios en el broker. [m]
- `tests/test_radar.py` — Define funciones falsas para simular respuestas HTTP y clientes guionados que registran peticiones sin red. [m]
- `tests/test_recursos.py` — Define un proceso que consume recursos de Neutron y el equipo, calculando gastos y cuotas sin Ollama. [m]
- `tests/test_repos_ajenos.py` — Clona repositorios ajenos, crea índices y gestiona gráficos de dependencias usando librerías externas. [m]
- `tests/test_reposo.py` — Ejecuta pruebas de estado y puertos en reposo, interactuando con módulos de puente como arranque, broker y modelos. [m]
- `tests/test_rutas_estudio.py` — Conecta con el módulo de rutas del estudio y usa el tablero para gestionar las pruebas. [m]
- `tests/test_rutas_mapa.py` — Define pruebas para rutas de un mapa usando componentes del puente como catálogo y grafo. [m]
- `tests/test_rutas_voz.py` — Ejecuta pruebas de rutas de voz locales, validando comportamientos como instalación con confirmación y manejo de estados en hilos. [m]
- `tests/test_salud.py` — Conecta con tres módulos en el puente para gestionar tableros de salud y registrar tareas. [m]
- `tests/test_skills_tarea.py` — Define funciones para gestionar habilidades de OpenCode, como vectores y copias, usando un puente con otro módulo. [m]
- `tests/test_terminado.py` — Define criterios de terminación para modelos chat, citando evidencias y evaluando fallos mediante diff recortado entre marcas. [m]
- `tests/test_version.py` — Conecta dos módulos de puente para permitir que la aplicación mantenga procesos antiguos sin interrupciones. [m]
- `tests/test_viaje.py` — Coordina movimientos de datos entre unidades mediante puentes en puertos aislados y doctor para validar integridad. [m]
- `tests/test_viaje_listo.py` — Verifica que el disco esté conectado y limpio antes de ejecutar pruebas de commits y registros en el proyecto puente. [m]
- `tests/test_video_local.py` — Verifica que una carpeta específica contenga los datos mínimos necesarios para confirmar que HVE está instalado correctamente. [m]
- `tests/test_vigilantes.py` — Define agentes de vigilancia con IA local que interactúan con módulos de paneles y tableros en la carpeta puente. [m]
- `tests/test_voz_local.py` — Ejecuta pruebas de integración para la voz local, interactuando con módulos de audio y gestión de archivos WAV dentro de un entorno de puente. [m]
