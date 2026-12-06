# Susurro

Controla tu ordenador desde el móvil con pitidos cifrados. No necesita red Wi-Fi, Bluetooth ni emparejar dispositivos: solo sonido.

Escribes, dictas o pulsas un botón guardado en el móvil → el móvil lo convierte en pitidos cifrados (protocolo [ggwave](https://github.com/ggerganov/ggwave)) → el ordenador los oye y ejecuta la acción, o escribe el texto donde tengas el cursor.

---

## El conjunto: tres piezas

```
   MÓVIL                          ORDENADOR
┌──────────────┐                ┌─────────────────────────────────┐
│  index.html  │  ─── audio ──► │  oido.html  (pestaña del        │
│  (esta PWA)  │                │  navegador, escucha el micro)    │
│              │◄── audio ───   │        │                         │
└──────────────┘                │        ▼                         │
                                │  susurro.py  (servidor local     │
                                │  127.0.0.1:8765)                 │
                                │   • descifra el mensaje          │
                                │   • ejecuta comandos / AHK       │
                                │   • escribe en el cursor         │
                                └─────────────────────────────────┘
```

| Archivo | Dónde vive | Qué hace |
|---------|-----------|---------|
| `index.html` + iconos + `manifest.webmanifest` | **Este repo** — instala en el móvil como PWA | El mando: 4 pestañas (Comandos, Escribir, Foto, Ajustes) |
| `ggwave.js` | **Este repo** — lo usan ambas páginas | Biblioteca de codificación/decodificación de audio |
| `oido.html` | **Este repo** | La ventana de escucha del PC. La abre `susurro.py` |
| `susurro.py` | **Este repo** | El servidor local del PC. Punto de entrada |

---

## Instalación rápida

### PC (una sola vez)

```bash
# Solo necesitas Python 3.8+, sin paquetes externos
python susurro.py
```

Se abre automáticamente «Oído del PC» en una ventana de Chrome/Edge/Brave con el micrófono ya activo. Minimízala; no la cierres. Si no tiene Chrome/Edge/Brave, se abre tu navegador normal y tendrás que pulsar «Empezar a escuchar» tú.

La primera vez crea `susurro.json` con una clave aleatoria y la carpeta `ahk/` con ejemplos de AutoHotkey.

### Móvil

1. Abre `https://joniturburyzen.github.io/ggWAVE/` en Chrome (Android) o Safari (iPhone) y añade a la pantalla de inicio como app.  
2. Ve a **Ajustes** e introduce el código que muestra el programa (`python susurro.py codigo`).  
3. Pulsa **Probar enlace** → el PC responde «pong».

---

## Uso

### Pestaña Escribir

Escribe o dicta (🎙) un texto → **Sonar**. El PC lo escribe donde tengas el cursor, en cualquier programa. Los textos largos se envían en trozos y se reensamblan en orden (~27 caracteres por segundo en «Audible rapidísimo»).

### Pestaña Comandos

Botones con tus acciones. Se importan desde el PC: en «Oído del PC» pulsa «Copiar lista» → pégala en Ajustes → Importar lista.

### Pestaña Foto

Canal de esteganografía: oculta mensajes dentro de imágenes sin que se note a simple vista.

**Ocultar un mensaje:**
1. Escribe el texto (hasta 300 caracteres) en el campo de la pestaña Foto.
2. Pulsa **★ Generar imagen** → el mensaje se cifra con tu clave de fotos y se incrusta como variaciones de brillo en píxeles concretos de la imagen de fondo. Sin la clave no se puede leer ni saber dónde mirar.
3. Descarga la imagen (⬇) o compártela directamente.

**Leer un mensaje recibido:**
1. Pulsa **Abrir imagen…** y selecciona la foto recibida.
2. Si tienes la misma clave de fotos, el mensaje aparece descifrado. Si no, nada.

**Clave de fotos:** se configura en Ajustes → Clave fotos, independiente del código de emparejamiento. Cámbiala cuando quieras sin volver a emparejar el PC.

La imagen de fondo viene cifrada dentro del propio HTML; no hace falta ningún archivo extra.

### Pestaña Ajustes

Código de emparejamiento, protocolo de audio (audible / ultrasonido) y gestión de la lista de comandos.

---

## Comandos de serie

| Identificador | Qué hace | Código calculadora |
|---|---|---|
| `ping` | Responde «pong» | 123 |
| `bloquear` | Bloquea la pantalla | 111 |
| `silenciar` | Silencia el sonido | 222 |
| `escritorio` | Minimiza todas las ventanas | 333 |
| `suspender` | Suspende el equipo | 444 |
| `emergencia` | Silencia + minimiza + bloquea | 999 |
| `aviso` | Muestra un aviso con el texto | — |
| `abrir` | Abre una URL en el navegador | — |
| `escribir` | Escribe el texto en el cursor | — |
| `claude` | Pregunta a Claude Code y responde por pitidos | — |

---

## Comandos con AutoHotkey (Windows)

Cada `.ahk` en la carpeta `ahk/` es un comando. El nombre del archivo es el identificador:

```autohotkey
; Susurro: Música play/pausa
; codigo: 555
; frases: musica, pausa, play
#Requires AutoHotkey v2.0
Send "{Media_Play_Pause}"
```

`Susurro:` → etiqueta del botón · `codigo:` → número para la calculadora · `frases:` → palabras alternativas que lo activan. No hace falta reiniciar nada; `susurro.py` los detecta en caliente.

---

## Integración con Claude Code

Para que el PC te avise al móvil cuando Claude termina una tarea, añade en `~/.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "python3 /ruta/a/susurro.py decir \"Claude terminó\"" }] }]
  }
}
```

---

## Seguridad

**Protege:**
- El contenido va cifrado con HMAC-SHA256; quien grabe los pitidos no entiende nada.
- Los mensajes caducan en 90 segundos y no se aceptan dos veces (anti-replay).
- El PC solo ejecuta comandos de tu lista; cualquier otro texto lo escribe, nunca lo ejecuta como código.

**No protege:**
- Que se note que suenan pitidos (el ultrasonido reduce esto).
- Que alguien con acceso físico al móvil o al PC lea la clave.
- Una repetición justo al reiniciar el programa (ventana pequeña).

La clave se genera localmente y nunca sale del PC. Guárdala como una contraseña.

---

## Requisitos

- **PC:** Python 3.8+ (sin dependencias externas) · Chrome, Edge o Brave para la ventana de escucha
- **Móvil:** Chrome (Android) o Safari (iOS) para instalar la PWA
- **Windows (comandos AHK):** AutoHotkey v2
- **Linux (escribir en cursor):** `xdotool`
