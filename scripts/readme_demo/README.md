# Capturas del README con datos de demostración

Genera las imágenes de `docs/screenshots/` sin tocar nada real. Necesita el venv del servidor y el de compilación
(`~/.cache/loro-server-venv`, `~/.cache/loro-build-venv`), Chrome y, para las del móvil, el emulador de Android.

1. **Servidor de demostración:** `scripts/readme_demo/reset.sh` borra y rehace `/tmp/lo-demo`, crea el proyecto «taskly» en
   `/Users/Shared/projects/taskly`, arranca el servidor en el 8799 (token `demo-token-0123456789abcdef`, `HOME` falso) y lo
   llena: tres conversaciones, cuatro memorias, una propuesta pendiente y una orquestación con dos ejecutores.
   `restart.sh` reinicia solo el servidor (para cambios en `demo_server.py`) y `seed.py week` lanza la conversación lenta.
2. **Qué hay dentro:** `fake_claude.py` es un Claude de guion (stream-json) que lee y edita los archivos reales del proyecto;
   `demo_server.py` inventa los límites de uso de los cuatro motores y pone un `npm` de mentira (`bin/npm`);
   `make_project.py` crea el repositorio.
3. **Web:** `~/.cache/loro-server-venv/bin/python scripts/readme_demo/shots_web.py /tmp/lo-shots/web [chat orchestrator knowledge themes pairing team proof]`.
   Chrome sin ventana por el 9229, en inglés, con la zona horaria de Madrid. Cambia el nombre del equipo por uno neutro.
4. **Móvil:** arranca el emulador (`scripts/android_emulator.sh start`), instala el APK, `adb reverse tcp:8799 tcp:8799`, apunta
   un nodo a `http://127.0.0.1:8799` con el token de arriba, idioma inglés, y la barra de estado limpia (`sysui_demo`, ver
   `docs/screenshots/README.md` en git). `ui.py` toca y fotografía (`ui.py tap "texto"`, `ui.py shot ruta.png`).
4b. **Manual de usuario:** `shots_guide.py OUT_DIR [settings team files git slash]` saca las capturas web de `docs/screenshots/guia/`.
5. **Composición:** `compose.py RAW_DIR OUT_DIR` (con Pillow) hace el héroe, el orquestador, las memorias, los temas y el emparejamiento.

Antes de publicar cada imagen, mírala: no debe verse ninguna ruta `/Users/<tú>`, ni el nombre del equipo, ni correos, ni IPs.
