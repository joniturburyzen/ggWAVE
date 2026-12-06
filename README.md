# Susurro

Dos herramientas independientes en una app:

1. **Control por pitidos** — controla tu ordenador desde el móvil con audio cifrado (ggwave). Sin Wi-Fi, sin Bluetooth, sin emparejar dispositivos: solo sonido.
2. **Mensajes ocultos en imágenes** — esconde texto cifrado dentro de fotos de aspecto completamente normal. La imagen se envía por cualquier canal y solo quien tenga la clave puede leerla.

---

## Mensajes ocultos en imágenes

La pestaña **Foto** es un canal de comunicación encubierto: el mensaje viaja dentro de una imagen corriente, incrustado como variaciones de brillo imperceptibles en píxeles concretos. Para quien lo vea sin la clave no hay nada que descifrar, ni siquiera nada que sospechar — es una foto normal.

### Cómo funciona

```
Emisor (tú)                              Receptor
──────────────────────                   ──────────────────────
Escribe el mensaje                       Recibe la foto
       │                                        │
       ▼                                        ▼
Se cifra con tu clave              Abre la foto en Susurro
       │                                        │
       ▼                                        ▼
Se incrusta en los píxeles         La app extrae y descifra
de la imagen de fondo                   el mensaje
       │
       ▼
Compartes la foto por
WhatsApp, Telegram, email…
parece una foto normal
```

### Usar la pestaña Foto

**Ocultar un mensaje:**
1. Pestaña **Foto** → escribe el texto (hasta 300 caracteres).
2. Pulsa **★ Generar imagen** → obtienes una foto con el mensaje incrustado.
3. Descárgala (⬇) o compártela directamente desde el botón Compartir.

**Leer un mensaje recibido:**
1. Pestaña **Foto** → pulsa **Abrir imagen…** y selecciona la foto recibida.
2. Si tienes la misma clave de fotos, el mensaje aparece descifrado. Si no: nada.

### Por qué es seguro

- **Sin la clave no hay mensaje.** No solo es ilegible; es indetectable. Los píxeles modificados son indistinguibles del ruido natural de la imagen.
- **La clave nunca viaja.** Se queda en cada dispositivo. La foto que mandas no lleva rastro de ella.
- **Canal agnóstico.** La foto funciona igual enviada por WhatsApp, Telegram, email, AirDrop o subida a cualquier red social que no recomprima agresivamente la imagen.
- **Clave independiente.** La clave de fotos es distinta del código de emparejamiento con el PC. Puedes compartirla con quien quieras sin darle control sobre tu ordenador.

### Configurar la clave de fotos

Ajustes → **Clave fotos** → escribe una frase o contraseña → Guardar. Quien quiera leer tus imágenes necesita escribir exactamente la misma clave en su app. La imagen de fondo viene cifrada dentro del propio HTML; no hace falta ningún archivo extra.

---

## Control del PC por pitidos

Escribe, dicta o pulsas un botón → el móvil lo convierte en pitidos cifrados → el ordenador los oye y ejecuta la acción, o escribe el texto donde tengas el cursor.

### El conjunto: tres piezas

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

| Archivo | Qué hace |
|---------|---------|
| `index.html` + iconos + `manifest.webmanifest` | La PWA del móvil: Comandos, Escribir, Foto, Ajustes |
| `ggwave.js` | Biblioteca de codificación/decodificación de audio (usada por móvil y PC) |
| `oido.html` | Ventana de escucha del PC. La abre `susurro.py` automáticamente |
| `susurro.py` | Servidor local del PC. Punto de entrada |

### Instalación rápida

**PC (una sola vez):**
```bash
python susurro.py   # Python 3.8+, sin paquetes externos
```
Se abre «Oído del PC» en Chrome/Edge/Brave con el micrófono activo. Minimízala, no la cierres.

**Móvil:**
1. Abre `https://joniturburyzen.github.io/ggWAVE/` en Chrome (Android) o Safari (iPhone) → añade a inicio como app.
2. Ajustes → introduce el código (`python susurro.py codigo`).
3. Pulsa **Probar enlace** → el PC responde «pong».

### Pestaña Escribir

Escribe o dicta (🎙) → **Sonar**. El PC lo escribe donde tengas el cursor. Textos largos se envían en trozos (~27 caracteres/segundo en «Audible rapidísimo»).

### Pestaña Comandos

Botones con tus acciones. Desde «Oído del PC» pulsa «Copiar lista» → pégala en Ajustes → Importar lista.

### Comandos de serie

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

### Comandos con AutoHotkey (Windows)

Cada `.ahk` en la carpeta `ahk/` es un comando automático. El nombre del archivo es el identificador:

```autohotkey
; Susurro: Música play/pausa
; codigo: 555
; frases: musica, pausa, play
#Requires AutoHotkey v2.0
Send "{Media_Play_Pause}"
```

`Susurro:` → etiqueta · `codigo:` → número para la calculadora · `frases:` → sinónimos. Se detectan en caliente, sin reiniciar.

### Integración con Claude Code

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "python3 /ruta/a/susurro.py decir \"Claude terminó\"" }] }]
  }
}
```

---

## Seguridad

**Canal de audio:**
- Contenido cifrado con HMAC-SHA256; los pitidos grabados son inútiles sin la clave.
- Los mensajes caducan en 90 segundos y no se aceptan dos veces (anti-replay).
- El servidor escucha solo en `127.0.0.1`; no es accesible desde la red.

**Canal de imágenes:**
- El mensaje es indetectable sin la clave: no hay cabecera, firma ni metadato que delate que la imagen lleva algo.
- La clave nunca sale del dispositivo; la foto que compartes no la contiene.

**Límites de ambos canales:**
- No protegen frente a quien tenga acceso físico al móvil o al PC.
- El cifrado es una construcción propia sobre HMAC-SHA256, no auditada por terceros.

---

## Requisitos

- **PC:** Python 3.8+ · Chrome, Edge o Brave
- **Móvil:** Chrome (Android) o Safari (iOS)
- **Comandos AHK (Windows):** AutoHotkey v2
- **Escribir en cursor (Linux):** `xdotool`
