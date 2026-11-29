# Contribuir

¿Quieres aportar código a Neutron? Bienvenido. Todo cambio pasa por el
**Laboratorio**: se hace en una copia aparte, se prueba y se revisa antes de
integrar.

## Preparar el entorno

La primera vez, crea el entorno de Python. `Neutron.bat` (o `scripts\setup.ps1`)
lo deja listo. Si prefieres hacerlo a mano: `py -3.12 -m venv .venv` y luego
`.venv\Scripts\python.exe -m pip install -r requirements.txt`.

## Correr las pruebas

Desde la carpeta de Neutron:

```
.venv\Scripts\python.exe -m pytest -q
```

Y para revisar que no queden imports ni nombres sin usar (pyflakes):

```
.venv\Scripts\python.exe -m pyflakes servidor_mcp.py puente scripts tests
```

Ambas tienen que quedar **en verde** (sin errores) antes de integrar nada.

## Estilo

- El **código y los comentarios se escriben en español**.
- Sigue el estilo de lo que ya hay: nombres claros, comentarios que explican el
  porqué, sin imports ni variables sin usar.

## Cómo se trabaja

1. Haz el cambio en una tarea del **Laboratorio** (una copia aparte de Neutron).
2. Corre las pruebas y pyflakes: todo en verde.
3. Revisa el diff. Si agregas dependencias, revísalas antes de integrar.
4. Integra solo lo que esté revisado y aprobado.
