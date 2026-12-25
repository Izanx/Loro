# Capturas del README

Las 15 imágenes de esta carpeta las genera `scripts/readme_demo/`: un servidor de demostración aislado (puerto 8799) con
un Claude de guion, un proyecto neutro («taskly»), conversaciones, memorias y límites de uso inventados. Ninguna toca tus
datos, tus motores ni tus cuentas, y no sale ningún nombre, correo, ruta ni dirección tuyos.

| Archivo | Qué es | De dónde sale |
|---|---|---|
| `loro.gif` | paseo general por Loro, al principio de los README | escenas del vídeo de presentación, hechas con estas mismas capturas |
| `01-hero.png` | la web en escritorio y el móvil con la misma conversación | `shots_web.py chat` + captura del emulador + `compose.py` |
| `02-live.png` | el modo Live escuchando | emulador (`ui.py`) |
| `03-working.png` | una tarea a medias: pasos en directo y archivos cambiados | emulador |
| `04-diff.png` | el diff de una conversación, con «Approve» | emulador |
| `05-terminal.png` | el terminal del proyecto con las pruebas en verde | emulador |
| `06-handoff.png` | «Continuar con otro agente» con el resumen para revisar | emulador |
| `07-usage.png` | límites de uso de los cuatro motores | emulador |
| `08-orchestrator.png` | el orquestador con dos ejecutores y su diagrama | `shots_web.py orchestrator` + `compose.py` |
| `09-knowledge.png` | memorias y una propuesta pendiente | `shots_web.py knowledge` + `compose.py` |
| `10-themes.png` | la misma pantalla en tres temas | `shots_web.py themes` + `compose.py` |
| `12-installer.png` | el instalador en una terminal de macOS, hasta el enlace de bienvenida | `scripts/capturas_instalador.py` |
| `11-pairing.png` | emparejar el móvil con un QR (de un servidor de pruebas) | `shots_web.py pairing` + `compose.py` |
| `13-team.png` | Autómatas, un equipo de bots: cifras, tarjetas con su cara y su estado, plantillas | `seed.py` (puestos con su pasado) + `shots_web.py team`, recortado al diálogo |
| `14-proof.png` | el libro de pruebas de un turno | `shots_web.py proof`, recortado a la tarjeta |
| `15-bot.png` | la ficha de un bot: parte, consumo, historial y contrato | `shots_web.py team` (`web-bot.png`), recortado al diálogo |

La subcarpeta `guia/` tiene las capturas que usa `docs/user-guide.md` además de estas: Ajustes en la web, ajustes del
orquestador, Git, archivos, comandos con `/`, cuatro pantallas de Android (nodos, ajustes, cajón y orquestador) y el instalador
en una terminal de macOS. Salen de `shots_guide.py`, del emulador (`ui.py`) y de `scripts/capturas_instalador.py`.

Para repetirlas, `scripts/readme_demo/README.md` explica el procedimiento paso a paso.

## Barra de estado limpia en Android

```sh
adb shell settings put global sysui_demo_allowed 1
adb shell am broadcast -a com.android.systemui.demo -e command enter
adb shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm 0941
adb shell am broadcast -a com.android.systemui.demo -e command battery -e level 100 -e plugged false
adb shell am broadcast -a com.android.systemui.demo -e command network -e wifi show -e level 4 -e fully true
adb shell am broadcast -a com.android.systemui.demo -e command network -e mobile hide
adb shell am broadcast -a com.android.systemui.demo -e command notifications -e visible false
# al terminar
adb shell am broadcast -a com.android.systemui.demo -e command exit
```
