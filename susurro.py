#!/usr/bin/env python3
"""Susurro: controla tu ordenador desde el móvil con pitidos cifrados.

Uso:
  python susurro.py                 arranca el servidor local y abre la página de escucha
  python susurro.py codigo          muestra el código de emparejamiento
  python susurro.py decir "texto"   el PC emite un mensaje cifrado por pitidos (para el móvil)
  python susurro.py nueva-clave     genera otra clave (tendrás que emparejar de nuevo)

Solo usa la biblioteca estándar de Python 3.8+.
"""
import base64
import re
import hashlib
import hmac
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import threading
import unicodedata
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIR = Path(__file__).resolve().parent
CONF_PATH = DIR / "susurro.json"
LOG_PATH = DIR / "susurro.log"
OS = {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")
PS = ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command"]

# Cada acción: "cmd" por sistema (lista de argumentos, sin shell), o un "tipo" interno.
# {arg} se sustituye dentro de la lista; el argumento también llega en la variable SUSURRO_ARG.
DEFAULT_ACTIONS = {
    "ping": {"etiqueta": "Probar enlace", "codigo": "123", "desc": "Probar el enlace (responde «pong»)", "tipo": "ping"},
    "bloquear": {"etiqueta": "Bloquear", "frases": ["bloquea", "bloquear pantalla"], "codigo": "111", "desc": "Bloquear la pantalla", "cmd": {
        "windows": ["rundll32.exe", "user32.dll,LockWorkStation"],
        "mac": ["pmset", "displaysleepnow"],
        "linux": ["loginctl", "lock-session"]}},
    "silenciar": {"etiqueta": "Silenciar", "codigo": "222", "desc": "Silenciar el sonido", "cmd": {
        "windows": PS + ["(New-Object -ComObject WScript.Shell).SendKeys([char]173)"],
        "mac": ["osascript", "-e", "set volume output muted true"],
        "linux": ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"]}},
    "escritorio": {"etiqueta": "Ocultar ventanas", "codigo": "333", "desc": "Minimizar todas las ventanas", "cmd": {
        "windows": PS + ["(New-Object -ComObject Shell.Application).MinimizeAll()"],
        "mac": ["osascript", "-e", 'tell application "System Events" to set visible of every process whose visible is true and name is not "Finder" to false'],
        "linux": ["xdotool", "key", "super+d"]}},
    "suspender": {"etiqueta": "Suspender", "codigo": "444", "desc": "Suspender el equipo", "cmd": {
        "windows": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
        "mac": ["pmset", "sleepnow"],
        "linux": ["systemctl", "suspend"]}},
    "aviso": {"etiqueta": "Aviso", "texto": True, "desc": "Mostrar un aviso en pantalla con el texto", "cmd": {
        "windows": PS + ["Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show($env:SUSURRO_ARG, 'Susurro')"],
        "mac": ["osascript", "-e", 'display notification (system attribute "SUSURRO_ARG") with title "Susurro"'],
        "linux": ["notify-send", "Susurro", "{arg}"]}},
    "abrir": {"etiqueta": "Abrir web", "texto": True, "desc": "Abrir una dirección web en el navegador", "tipo": "abrir"},
    "escribir": {"etiqueta": "Escribir en el PC", "texto": True, "tipo": "escribir",
                 "desc": "Escribe el texto donde esté el cursor"},
    "emergencia": {"etiqueta": "Emergencia", "codigo": "999", "desc": "Silenciar, ocultar ventanas y bloquear", "tipo": "secuencia",
                   "pasos": ["silenciar", "escritorio", "bloquear"]},
    "claude": {"etiqueta": "Preguntar a Claude", "texto": True, "desc": "Preguntar a Claude Code (claude -p) y responder por pitidos", "tipo": "claude"},
}

DEFAULT_CONF = {
    "puerto": 8765,
    "ventana_segundos": 90,
    "protocolo_salida": "AUDIBLE_FASTEST",
    "confirmar_con_pitidos": False,
    "claude_directorio": str(Path.home()),
    "claude_limite_segundos": 300,
    "carpeta_ahk": "ahk",
    "navegador": "",
    "autohotkey": "",
}
NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")


# ---------------------------------------------------------------- configuración
def b32(raw):
    return base64.b32encode(raw).decode().rstrip("=")


def pretty(code):
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def load_conf():
    if CONF_PATH.exists():
        conf = json.loads(CONF_PATH.read_text(encoding="utf-8"))
    else:
        conf = dict(DEFAULT_CONF, clave=b32(secrets.token_bytes(16)), acciones=DEFAULT_ACTIONS)
        save_conf(conf)
        print(f"Creado {CONF_PATH.name} con una clave nueva.")
    for k, v in DEFAULT_CONF.items():
        conf.setdefault(k, v)
    conf.setdefault("acciones", DEFAULT_ACTIONS)
    return conf


def save_conf(conf):
    CONF_PATH.write_text(json.dumps(conf, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(CONF_PATH, 0o600)
    except OSError:
        pass


def log(line):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{stamp}] {line}", flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {line}\n")


# ---------------------------------------------------------------- cifrado
# Mensaje: "~" + base64url( ts(4) | nonce(2) | cifrado | etiqueta(8) )
# keystream = HMAC(Ke, dir|ts|nonce|i), etiqueta = HMAC(Km, dir|ts|nonce|cifrado)[:8]
# dir = b"P" del móvil al PC, b"C" del PC al móvil (un mensaje no sirve en sentido contrario).
def derive(code):
    raw = base64.b32decode(code.upper().replace("-", "") + "=" * (-len(code.replace("-", "")) % 8))
    if len(raw) != 16:
        raise ValueError("clave con longitud incorrecta")
    ke = hmac.new(raw, b"susurro-enc", hashlib.sha256).digest()
    km = hmac.new(raw, b"susurro-mac", hashlib.sha256).digest()
    return ke, km


def _stream(ke, iv, n):
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(ke, iv + bytes([i]), hashlib.sha256).digest()
        i += 1
    return out[:n]


def seal(code, text, direction=b"C", now=None):
    ke, km = derive(code)
    ts = int(now if now is not None else time.time()).to_bytes(4, "big")
    nonce = secrets.token_bytes(2)
    pt = text.encode("utf-8")[:88]
    iv = direction + ts + nonce
    ct = bytes(a ^ b for a, b in zip(pt, _stream(ke, iv, len(pt))))
    tag = hmac.new(km, iv + ct, hashlib.sha256).digest()[:8]
    return "~" + base64.urlsafe_b64encode(ts + nonce + ct + tag).decode().rstrip("=")


class Rejected(Exception):
    pass


def open_sealed(code, wire, seen, window, direction=b"P", now=None):
    wire = wire.strip()
    if not wire.startswith("~"):
        raise Rejected("no es un mensaje de Susurro")
    try:
        raw = base64.urlsafe_b64decode(wire[1:] + "=" * (-len(wire[1:]) % 4))
    except Exception:
        raise Rejected("formato dañado")
    if len(raw) < 15:
        raise Rejected("demasiado corto")
    ts, nonce, ct, tag = raw[:4], raw[4:6], raw[6:-8], raw[-8:]
    ke, km = derive(code)
    iv = direction + ts + nonce
    if not hmac.compare_digest(tag, hmac.new(km, iv + ct, hashlib.sha256).digest()[:8]):
        raise Rejected("firma no válida (otra clave o mensaje alterado)")
    t = int.from_bytes(ts, "big")
    now = now if now is not None else time.time()
    if abs(now - t) > window:
        raise Rejected(f"caducado: {int(now - t)} s de diferencia de reloj")
    key = ts + nonce
    for k, exp in list(seen.items()):
        if exp < now:
            del seen[k]
    if key in seen:
        raise Rejected("repetido (posible grabación reproducida)")
    seen[key] = now + 2 * window
    return bytes(a ^ b for a, b in zip(ct, _stream(ke, iv, len(ct)))).decode("utf-8", "replace")


# ---------------------------------------------------------------- acciones
class Susurro:
    def __init__(self, conf):
        self.conf = conf
        self.seen = {}
        self.queue = []
        self.lock = threading.Lock()

    def say(self, text):
        """Encola un mensaje cifrado para que la página de escucha lo emita por pitidos."""
        with self.lock:
            for i in range(0, len(text), 55) or [0]:
                self.queue.append(seal(self.conf["clave"], text[i:i + 55]))
                if len(self.queue) > 20:
                    self.queue.pop(0)

    def receive(self, wire):
        with self.lock:
            text = open_sealed(self.conf["clave"], wire, self.seen, self.conf["ventana_segundos"])
        if text.startswith(">"):
            # texto libre: si coincide con un comando se ejecuta; si no, se escribe en el cursor
            raw = text[1:]
            hit = self.match(raw)
            if hit:
                log(f"recibido «{raw.strip()[:40]}» → comando {hit}")
                name, arg = hit, ""
            else:
                log(f"recibido texto libre ({len(raw)} caracteres) → escribir")
                name, arg = "escribir", raw
            result = self.run(name, arg)
        else:
            name, _, arg = text.partition(":")
            log(f"recibido: {name}" + (f" ({arg[:40]})" if arg else ""))
            result = self.run(name.strip(), arg if name.strip() == "escribir" else arg.strip())
        if self.conf.get("confirmar_con_pitidos") and name != "ping":
            self.say(f"ok {name}")
        return result

    # ---------- AutoHotkey: cada ahk/<nombre>.ahk es un comando ----------
    def ahk_dir(self):
        return (DIR / self.conf.get("carpeta_ahk", "ahk")).resolve()

    def ahk_scripts(self):
        d = self.ahk_dir()
        if not d.is_dir():
            return {}
        out = {}
        for f in sorted(d.glob("*.ahk")):
            name = f.stem.lower()
            if not NAME_RE.match(name):
                continue
            head = f.read_text(encoding="utf-8", errors="replace")[:2000]
            label = re.search(r"^;\s*Susurro:\s*(.+)$", head, re.M | re.I)
            code = re.search(r"^;\s*c[oó]digo:\s*(\d+)", head, re.M | re.I)
            phrases = re.search(r"^;\s*frases:\s*(.+)$", head, re.M | re.I)
            out[name] = {"tipo": "ahk", "script": str(f), "desc": label.group(1).strip() if label else name,
                         "codigo": code.group(1) if code else "", "texto": "A_Args" in head or "%1%" in head,
                         "frases": [x.strip() for x in phrases.group(1).split(",")] if phrases else []}
        return out

    def ahk_exe(self):
        cands = [self.conf.get("autohotkey") or ""]
        cands += [shutil.which(n) or "" for n in ("AutoHotkey64.exe", "AutoHotkey.exe", "AutoHotkey32.exe", "AutoHotkeyU64.exe")]
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.path.expandvars(r"%LOCALAPPDATA%\Programs")):
            cands += [os.path.join(base, "AutoHotkey", "v2", "AutoHotkey64.exe"), os.path.join(base, "AutoHotkey", "v2", "AutoHotkey.exe"),
                      os.path.join(base, "AutoHotkey", "AutoHotkey.exe"), os.path.join(base, "AutoHotkey", "AutoHotkeyU64.exe")]
        return next((c for c in cands if c and os.path.isfile(c)), None)

    def all_actions(self):
        acts = {k: v for k, v in self.conf["acciones"].items() if v.get("activo", True)}
        for k, v in self.ahk_scripts().items():
            acts.setdefault(k, v)
        return acts

    def phone_list(self):
        """Lista para pegar en el móvil: id|etiqueta|código|1 si lleva texto."""
        lines = []
        for k, v in self.all_actions().items():
            label = (v.get("etiqueta") or v.get("desc") or k).replace("|", "/")[:40]
            lines.append(f"{k}|{label}|{v.get('codigo', '')}|{1 if v.get('texto') else 0}")
        return "\n".join(lines)

    def _ahk(self, script, arg):
        exe = self.ahk_exe()
        if exe:
            argv = [exe, script] + ([arg] if arg else [])
            subprocess.Popen(argv, cwd=str(Path(script).parent), env=dict(os.environ, SUSURRO_ARG=arg))
        elif OS == "windows":
            os.startfile(script)  # sin AutoHotkey localizado: abre con la asociación .ahk (sin texto)
        else:
            raise Rejected("AutoHotkey solo funciona en Windows")
        return f"AutoHotkey: {Path(script).name}"

    @staticmethod
    def norm(t):
        t = unicodedata.normalize("NFD", t.lower())
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        return " ".join(re.sub(r"[^\w\s-]", " ", t).split())

    def match(self, raw):
        """Coincidencia exacta (sin mayúsculas, tildes ni signos) con id, etiqueta o frases de un comando."""
        n = self.norm(raw)
        if not n or len(n) > 60:
            return None
        for k, v in self.all_actions().items():
            if v.get("texto") or v.get("tipo") in ("escribir", "claude"):
                continue
            names = [k, k.replace("_", " ").replace("-", " "), v.get("etiqueta", "")] + list(v.get("frases", []))
            if n in {self.norm(x) for x in names if x}:
                return k
        return None

    def type_text(self, text):
        """Escribe el texto donde esté el cursor (vía portapapeles + pegar; en Linux, xdotool)."""
        if not text:
            raise Rejected("no hay texto que escribir")
        env = dict(os.environ, SUSURRO_ARG=text)
        if OS == "windows":
            script = ("$o = Get-Clipboard -Raw; Set-Clipboard -Value $env:SUSURRO_ARG; "
                      "(New-Object -ComObject WScript.Shell).SendKeys('^v'); Start-Sleep -Milliseconds 400; "
                      "if ($o -ne $null) { Set-Clipboard -Value $o }")
            subprocess.Popen(PS + [script], env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif OS == "mac":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)
            subprocess.Popen(["osascript", "-e", 'tell application "System Events" to keystroke "v" using command down'])
        else:
            if not shutil.which("xdotool"):
                raise Rejected("instala xdotool para escribir en el cursor")
            subprocess.Popen(["xdotool", "type", "--clearmodifiers", "--delay", "8", "--", text], env=env)
        return f"escrito ({len(text)} caracteres)"

    def run(self, name, arg, depth=0):
        name = name.lower()
        action = self.conf["acciones"].get(name)
        if action is None and NAME_RE.match(name):
            action = self.ahk_scripts().get(name)
        if not action or action.get("activo") is False:
            raise Rejected(f"acción desconocida o desactivada: {name}")
        kind = action.get("tipo", "cmd")
        if kind == "ping":
            self.say("pong")
            return "pong"
        if kind == "secuencia":
            if depth > 3:
                raise Rejected("secuencia demasiado anidada")
            return "; ".join(self.run(step, arg, depth + 1) for step in action.get("pasos", []))
        if kind == "abrir":
            if not arg.startswith(("https://", "http://")):
                raise Rejected("abrir necesita una dirección http(s)")
            webbrowser.open(arg)
            return "abierto"
        if kind == "escribir":
            return self.type_text(arg)
        if kind == "http":
            return self._http(action, arg)
        if kind == "ahk":
            script = Path(action["script"])
            if not script.is_absolute():
                script = self.ahk_dir() / script
            if not script.is_file():
                raise Rejected(f"no existe el script {script.name}")
            return self._ahk(str(script), arg)
        if kind == "claude":
            if not arg:
                raise Rejected("claude necesita una pregunta")
            threading.Thread(target=self._claude, args=(arg,), daemon=True).start()
            return "preguntando a Claude…"
        cmd = action.get("cmd")
        if isinstance(cmd, dict):
            cmd = cmd.get(OS)
        if not cmd:
            raise Rejected(f"{name} no tiene comando para {OS}")
        argv = [part.replace("{arg}", arg) for part in cmd]
        env = dict(os.environ, SUSURRO_ARG=arg)
        try:
            subprocess.Popen(argv, env=env, cwd=str(DIR), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            raise Rejected(f"no se encontró el programa {argv[0]}")
        return f"ejecutado {name}"

    def _http(self, action, arg):
        """Reenvía la orden a otro servidor (p. ej. tu API en la LAN): {arg} se sustituye en url y json."""
        def fill(v):
            if isinstance(v, str):
                return v.replace("{arg}", arg)
            if isinstance(v, dict):
                return {k: fill(x) for k, x in v.items()}
            if isinstance(v, list):
                return [fill(x) for x in v]
            return v
        url = fill(action.get("url", ""))
        if not url.startswith(("http://", "https://")):
            raise Rejected("la acción http necesita una url http(s)")
        method = action.get("metodo", "POST").upper()
        data = json.dumps(fill(action["json"])).encode() if "json" in action else None
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=action.get("limite_segundos", 5)) as r:
                return f"reenviado ({r.status})"
        except OSError as e:
            raise Rejected(f"no se pudo reenviar a {url}: {e}")

    def _claude(self, question):
        try:
            exe = shutil.which("claude")
            if not exe:
                raise FileNotFoundError
            out = subprocess.run(
                [exe, "-p", question + "\n\nResponde en menos de 160 caracteres."],
                cwd=self.conf["claude_directorio"], capture_output=True, text=True,
                timeout=self.conf["claude_limite_segundos"])
            answer = " ".join((out.stdout or out.stderr or "sin respuesta").split())[:165]
        except FileNotFoundError:
            answer = "claude no está instalado en este PC"
        except subprocess.TimeoutExpired:
            answer = "Claude tardó demasiado"
        log(f"claude respondió: {answer[:80]}")
        self.say(answer)


# ---------------------------------------------------------------- servidor local
def make_handler(app):
    port = app.conf["puerto"]
    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _origin_ok(self):
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def do_GET(self):
            if not self._origin_ok():
                return self._send(403, {"error": "origen no permitido"})
            path = self.path.split("?")[0]
            if path in ("/", "/oido.html"):
                return self._send(200, (DIR / "oido.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/ggwave.js":
                return self._send(200, (DIR / "ggwave.js").read_bytes(), "text/javascript")
            if path == "/estado":
                acts = {k: v.get("desc", "") for k, v in app.all_actions().items()}
                return self._send(200, {"protocolo": app.conf["protocolo_salida"], "acciones": acts, "so": OS})
            if path == "/lista":
                return self._send(200, {"lista": app.phone_list()})
            if path == "/codigo":
                return self._send(200, {"codigo": pretty(app.conf["clave"])})
            if path == "/cola":
                with app.lock:
                    items, app.queue[:] = list(app.queue), []
                return self._send(200, {"mensajes": items})
            self._send(404, {"error": "no existe"})

        def do_POST(self):
            if not self._origin_ok():
                return self._send(403, {"error": "origen no permitido"})
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)) or b"{}")
            except ValueError:
                return self._send(400, {"error": "json no válido"})
            if self.path == "/oido":
                try:
                    return self._send(200, {"ok": True, "resultado": app.receive(str(body.get("texto", "")))})
                except Rejected as e:
                    log(f"rechazado: {e}")
                    return self._send(200, {"ok": False, "error": str(e)})
            if self.path == "/decir" and self.headers.get("Origin") is None:
                app.say(str(body.get("texto", ""))[:165])
                return self._send(200, {"ok": True})
            self._send(404, {"error": "no existe"})

    return Handler


AHK_EXAMPLES = {
    "musica.ahk": "; Susurro: Música play/pausa\n; codigo: 555\n; frases: musica, pausa, play\n#Requires AutoHotkey v2.0\nSend \"{Media_Play_Pause}\"\n",
    "siguiente.ahk": "; Susurro: Siguiente\n; codigo: 556\n; frases: next, siguiente cancion\n#Requires AutoHotkey v2.0\nSend \"{Media_Next}\"\n",
    "panico.ahk": "; Susurro: Pánico\n; codigo: 911\n; frases: panico, socorro\n#Requires AutoHotkey v2.0\nSoundSetMute true\nWinMinimizeAll\nDllCall(\"LockWorkStation\")\n",
    "mensaje.ahk": "; Susurro: Mensaje en pantalla\n#Requires AutoHotkey v2.0\nMsgBox A_Args.Length ? A_Args[1] : \"Hola\", \"Susurro\", \"T5\"\n",
}


def ensure_ahk_examples(conf):
    d = DIR / conf.get("carpeta_ahk", "ahk")
    if not d.exists():
        d.mkdir(parents=True)
        for fname, body in AHK_EXAMPLES.items():
            (d / fname).write_text(body, encoding="utf-8")
        print(f"Creada la carpeta {d.name}/ con scripts de ejemplo de AutoHotkey v2.")


def find_browser(conf):
    if conf.get("navegador") and os.path.isfile(conf["navegador"]):
        return conf["navegador"]
    if OS == "windows":
        bases = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        rels = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        cands = [os.path.join(b, r) for b in bases if b for r in rels]
    elif OS == "mac":
        cands = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                 "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
    else:
        cands = [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")]
    return next((c for c in cands if c and os.path.isfile(c)), None)


def launch_listener(conf, url):
    """Abre «Oído del PC» en una ventana propia que empieza a escuchar sola (perfil aparte)."""
    exe = None if "--navegador-normal" in sys.argv else find_browser(conf)
    if not exe:
        print("No encontré Chrome/Edge/Brave: se abre tu navegador normal (pulsa «Empezar a escuchar»).")
        webbrowser.open(url)
        return
    profile = DIR / ".perfil-oido"
    flags = [f"--app={url}", f"--user-data-dir={profile}", "--window-size=440,720",
             "--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream",
             "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
             "--disable-backgrounding-occluded-windows", "--no-first-run", "--no-default-browser-check"]
    subprocess.Popen([exe] + flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def serve(conf):
    ensure_ahk_examples(conf)
    app = Susurro(conf)
    port = conf["puerto"]
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    url = f"http://127.0.0.1:{port}/"
    print(f"\nSusurro escuchando en {url}")
    print(f"Código de emparejamiento: {pretty(conf['clave'])}")
    print("Se abre la ventana «Oído del PC», que escucha sola. Minimízala, no la cierres.\nCtrl+C para salir.\n")
    if "--sin-navegador" not in sys.argv:
        threading.Timer(0.8, lambda: launch_listener(conf, url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nHasta luego.")


def main():
    conf = load_conf()
    cmd = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else ""
    if cmd == "codigo":
        print(pretty(conf["clave"]))
    elif cmd == "nueva-clave":
        conf["clave"] = b32(secrets.token_bytes(16))
        save_conf(conf)
        print("Clave nueva:", pretty(conf["clave"]))
    elif cmd == "decir":
        text = " ".join(sys.argv[2:]).strip() or "hola"
        req = urllib.request.Request(f"http://127.0.0.1:{conf['puerto']}/decir",
                                     data=json.dumps({"texto": text}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=3).read()
        except OSError:
            sys.exit("Susurro no está en marcha (ejecuta primero: python susurro.py)")
    elif cmd == "":
        serve(conf)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
