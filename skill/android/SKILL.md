---
name: android
description: Apps de Android (APK) con Neutron, para personas que no programan. Usar al crear, cambiar, compilar o probar una app Android (Kotlin, Jetpack Compose, Gradle) o llevar un proyecto web a Android; cuando digan «hazlo app», «quiero un APK», «pruébalo en mi celular», «instálalo en el teléfono», «no compila», «se ve mal en el celular», «Material», «Compose»; y antes de delegar un encargo Android. Dice el circuito de Neutron (ecosistema, Laboratorio, teléfono) y qué skill especializada leer.
---

# Android con Neutron: el router

Una sola skill visible para toda la familia Android. Las especializadas llevan `disable-model-invocation: true`: no
ocupan el listado; se **leen** desde aquí (`<carpeta de esta skill>/../<nombre>/SKILL.md`) o con `/nombre`.

## El circuito (lo que Neutron ya hace)

1. **El entorno** vive en `<unidad>:\Neutron-paquetes\android` (Android CLI, Java 21, SDK, caché de Gradle). No lo
   reinstales ni corras `android init` / `android skills add --all`: instalan skills para todas las IAs del equipo.
   Revisa con `android(accion="estado")` (MCP) o la pestaña **Android** del panel.
2. **El proyecto** es un ecosistema más: Neutron lo reconoce (settings.gradle + gradlew + plugin de Android), prepara
   las dependencias una vez con red y SIN llaves, y la verificación del Laboratorio compila y prueba **sin red**
   (`gradlew --offline testDebugUnitTest assembleDebug`) con más memoria solo para Android.
3. **El teléfono** del dueño, por USB con depuración: `android(accion="instalar", tarea=N)` → probar →
   `android(accion="captura")` (devuelve solo la ruta) → `android(accion="layout", paquete="com.x.y")` para el árbol
   de la interfaz de ESA app.
4. **Traer** al proyecto, como siempre, con el veredicto y el sí del dueño.

## Reglas que salieron de medir (2026-12-08)

- **Plataforma:** la plantilla oficial (`android create empty-activity`) pide compileSdk 37, pero el paquete se llama
  `platforms/android-37.0` y Gradle no lo encuentra; AGP 9.0.1 está probado hasta 36.1 → usar **compileSdk/targetSdk 36**.
- **`android build`** con selector de tareas falla (busca la tarea en la raíz): compilar con `.\gradlew.bat`.
- **Wrapper fijado:** `gradle-wrapper.properties` debe tener `distributionSha256Sum` (si no, Neutron no prepara).
- **Versiones en un solo lugar:** dependencias y plugins en `gradle/libs.versions.toml`; cada dependencia nueva se
  aprueba antes de integrar (instalar ejecuta código de terceros).
- **Llave de depuración:** lo compilado en la jaula se firma con la llave compartida de Neutron
  (`...\android\usuario\debug.keystore`); lo compilado a mano, con `~/.android`. Una no actualiza a la otra
  (INSTALL_FAILED_UPDATE_INCOMPATIBLE). **Nunca desinstales sin el sí del dueño:** borra los datos de la app.
- **Llave de publicación (keystore de release):** es un secreto. Nunca en un encargo ni en git; firmar y publicar en
  Play es del dueño.
- **Privacidad:** la pantalla completa trae notificaciones personales. `layout` siempre con `paquete`; una captura
  no se manda a ningún modelo sin que el dueño lo pida.
- **Teléfono bloqueado** = solo se ve la barra del sistema: pide desbloquearlo y dejar la app abierta.
- `~/.android` queda en C: (la CLI se desempaca ahí, ~335 MB): no lo muevas.

## Qué especializada leer

| Tarea | Lee | Fuente |
|---|---|---|
| Empezar un proyecto o una pantalla, decisiones por defecto (MVVM, estado, DI, red, imágenes) | `android-dev` | rcosteira79 (MIT) |
| UI con Jetpack Compose: estado, listas, animación, navegación, rendimiento | `compose` | rcosteira79 (MIT) |
| Diseño Material 3: tema, color dinámico, componentes, accesibilidad (48 dp) | `mobile-android-design` y `android-ux` | wshobson (MIT) · rcosteira79 (MIT) |
| Que no quede tapado por las barras del sistema o el teclado | `edge-to-edge` | Google (Apache 2.0) |
| Que se adapte a teléfono, tablet, plegable, escritorio | `adaptive` | Google |
| Navegación con Navigation 3 | `navigation-3` | Google |
| Corrutinas y Flows (hilos, cancelación, eventos de una vez) | `kotlin-coroutines`, `kotlin-flows` | rcosteira79 (MIT) |
| Pruebas: armar las pruebas del proyecto | `testing-setup` | Google |
| Pruebas: disciplina y trampas (Compose, reloj de prueba) | `android-testing` | rcosteira79 (MIT) |
| Algo falla en el teléfono, depurar | `android-debugging` | rcosteira79 (MIT) |
| La app se congela (ANR) | `anr-audit-and-fix` | Google |
| Va lenta, recomposiciones de más | `jetpack-compose-performance` | Google |
| Subir el plugin de Android a AGP 9 | `agp-9-upgrade` | Google |
| Permisos, servicios y receptores seguros | `android-permissions-security` | Google |
| Intents y componentes expuestos | `android-intent-security` | Google |
| Comandos de la Android CLI | `android-cli` | Google |

Siempre, además: `desarrollo-seguro` (las 13 reglas) y, para la interfaz, el router `diseno`.

Fuera a propósito: `r8-analyzer` (trae scripts que la IA correría), las de IA en el teléfono (ML Kit GenAI, LiteRT)
y las de autos, relojes y gafas: se traen cuando un proyecto las pida (`android skills list` las muestra todas).

## Al delegar a OpenCode

Un encargo Android (o `paquete="android"` en encolar_tarea / opencode_ejecutar) recibe este router, `android-dev`,
`compose`, `mobile-android-design`, `edge-to-edge`, `testing-setup` y `desarrollo-seguro` en `.neutron/skills/`; las
demás las lee del router si las necesita. En el encargo: archivos permitidos, compileSdk 36, la VERIFICACIÓN con
`.\gradlew.bat --offline --no-daemon --max-workers=2 testDebugUnitTest assembleDebug` y qué debe verse en el teléfono.
