#!/usr/bin/env python3
"""Pagina web + API: tastiera Bluetooth della PS5 (BTstack, ps5kbd) e accensione (pswake.py).

La chiavetta CSR la usa un solo stack alla volta:
- tastiera: ps5kbd (BTstack via libusb) la prende al primo tasto;
- accensione: pswake.py usa hci0 del kernel; la chiavetta torna al kernel
  dopo IDLE_S secondi senza tasti, o subito con "Accendi".
"""
import glob, json, os, shutil, socket, subprocess, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIR = os.path.dirname(os.path.abspath(__file__))
PORT = 80
CFG = json.load(open(f"{DIR}/config.json"))  # vedi config.example.json
KBD_BIN = f"{DIR}/btstack/port/libusb/ps5kbd"
TLV_LINK = "/tmp/btstack_00-1A-7D-DA-71-13.tlv"  # path fisso di BTstack (port/libusb/main.c)
IDLE_S = 120

# usage HID pagina 0x07; a ps5kbd arrivano come byte 0x80 + usage
KEYS = {"su": 0x52, "giu": 0x51, "sx": 0x50, "dx": 0x4F, "ok": 0x28, "indietro": 0x29,
        "canc": 0x2A, "tab": 0x2B, "spazio": 0x2C}

lock = threading.Lock()
proc, state, last, pending = None, "spenta", 0.0, []


# Layout italiano (quello impostato sulla PS5): carattere -> (Shift, AltGr, usage HID)
IT = {" ": (0, 0, 0x2C), "\n": (0, 0, 0x28), "\t": (0, 0, 0x2B), "€": (0, 1, 0x08)}
for i, c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    IT[c], IT[c.upper()] = (0, 0, 0x04 + i), (1, 0, 0x04 + i)
for i, (c, sh) in enumerate(zip("1234567890", '!"£$%&/()=')):
    IT[c], IT[sh] = (0, 0, 0x1E + i), (1, 0, 0x1E + i)
# per tasto: normale, Shift, AltGr, Shift+AltGr
for usage, row in ((0x2D, "'?"), (0x2E, "ì^"), (0x2F, "èé[{"), (0x30, "+*]}"), (0x31, "ù§"),
                   (0x33, "òç@"), (0x34, "à°#"), (0x35, "\\|"), (0x36, ",;"), (0x37, ".:"),
                   (0x38, "-_"), (0x64, "<>")):
    for (sh, ag), c in zip(((0, 0), (1, 0), (0, 1), (1, 1)), row):
        IT[c] = (sh, ag, usage)


def text_bytes(s):
    """Testo -> byte per ps5kbd: 0x01 Shift, 0x02 AltGr, poi 0x80+usage. Caratteri senza tasto: saltati."""
    out = bytearray()
    for c in s.replace("\r", ""):
        if c in IT:
            sh, ag, usage = IT[c]
            out += b"\x01" * sh + b"\x02" * ag + bytes([0x80 + usage])
    return bytes(out)


def _write(data):
    proc.stdin.write(data)
    proc.stdin.flush()


def _reader(p):
    global state
    for line in p.stdout:
        line = line.decode(errors="replace").strip()
        print("ps5kbd:", line, flush=True)
        with lock:
            if p is not proc:
                return
            if "HID Connected" in line:
                state = "collegata"
                for d in pending:
                    _write(d)
                pending.clear()
            elif "HID Disconnected" in line or "Connection failed" in line:
                state = "non collegata"
                pending.clear()  # tasti vecchi: non inviarli a una riconnessione futura
    with lock:
        if p is proc:  # uscito da solo
            _release()


def _start():
    global proc, state
    subprocess.run(["systemctl", "stop", "bluetooth"])
    if os.path.islink(TLV_LINK):
        os.unlink(TLV_LINK)
    elif os.path.exists(TLV_LINK):  # file vero lasciato da BTstack: tienilo
        shutil.move(TLV_LINK, f"{DIR}/pairing.tlv")  # /tmp è tmpfs: niente rename
    os.symlink(f"{DIR}/pairing.tlv", TLV_LINK)  # associazione fuori da /tmp
    proc = subprocess.Popen(["stdbuf", "-oL", KBD_BIN], cwd=os.path.dirname(KBD_BIN),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    state = "connessione"
    threading.Thread(target=_reader, args=(proc,), daemon=True).start()


def _release():
    """Chiude BTstack e ridà la chiavetta al kernel (hci0) per pswake."""
    global proc, state
    if proc:
        p, proc = proc, None
        p.terminate()
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
    state = "spenta"
    pending.clear()
    for dev in glob.glob("/sys/bus/usb/devices/*/idVendor"):
        if open(dev).read().strip() == "0a12":
            for itf in glob.glob(os.path.dirname(dev) + ":1.*"):
                if not os.path.exists(itf + "/driver"):
                    try:
                        with open("/sys/bus/usb/drivers/btusb/bind", "w") as f:
                            f.write(os.path.basename(itf))
                    except OSError:
                        pass  # btusb prende anche l'altra interfaccia da solo
    subprocess.run(["systemctl", "start", "bluetooth"])
    for _ in range(20):
        if os.path.exists("/sys/class/bluetooth/hci0"):
            break
        time.sleep(0.25)


def send(data):
    global last, state
    with lock:
        last = time.monotonic()
        if proc is None:
            _start()  # ps5kbd si ricollega da solo alla PS5 associata
        if state == "collegata":
            _write(data)
            return
        if len(pending) < 64:
            pending.append(data)
        if state == "non collegata":
            _write(b"\x80")  # nella demo un tasto da scollegati = ricollegati
            state = "connessione"


def pair():
    """Dimentica l'associazione e riparte visibile: sul dispositivo si sceglie "PS5 Web Keyboard"."""
    global last
    with lock:
        _release()
        if os.path.exists(f"{DIR}/pairing.tlv"):
            os.remove(f"{DIR}/pairing.tlv")
        _start()
        last = time.monotonic() + 180  # 5 minuti per associare prima del rilascio


def wake():
    with lock:
        _release()
        r = subprocess.run(["python3", f"{DIR}/pswake.py", "wake", CFG["controller"], CFG["console_bt"]],
                           env={**os.environ, "HCI": "hci0"}, capture_output=True, text=True, timeout=60)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def ps5_state():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(1)
    try:
        s.sendto(b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n", (CFG["console_ip"], 9302))
        r = s.recv(1024)
        return "accesa" if b" 200 " in r else "riposo" if b" 620 " in r else "sconosciuto"
    except OSError:
        return "spenta"
    finally:
        s.close()


def idle_loop():
    while True:
        time.sleep(5)
        with lock:
            if proc and time.monotonic() - last > IDLE_S:
                _release()


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self._reply(200, open(f"{DIR}/index.html", "rb").read(), "text/html; charset=utf-8")
        elif self.path == "/api/stato":
            self._reply(200, {"ps5": ps5_state(), "tastiera": state})
        else:
            self._reply(404, {"errore": "non trovato"})

    def do_POST(self):
        try:
            self._post()
        except Exception as e:  # la pagina mostra l'errore invece di un 502 HTML di nginx
            traceback.print_exc()
            self._reply(500, {"errore": f"{type(e).__name__}: {e}", "tastiera": state})

    def _post(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/api/tasto/") and self.path[11:] in KEYS:
            send(bytes([0x80 + KEYS[self.path[11:]]]))
            self._reply(200, {"tastiera": state})
        elif self.path == "/api/testo":
            data = text_bytes(body.decode("utf-8", "ignore"))
            if data:
                send(data)
            self._reply(200, {"inviati": len(data), "tastiera": state})
        elif self.path == "/api/associa":
            pair()
            self._reply(200, {"tastiera": state})
        elif self.path == "/api/accendi":
            ok, out = wake()
            self._reply(200 if ok else 500, {"ok": ok, "output": out})
        else:
            self._reply(404, {"errore": "non trovato"})

    def log_message(self, *a):
        pass  # niente log per ogni tasto


if __name__ == "__main__":
    assert text_bytes("a?") == b"\x84\x01\xad"  # ? = Shift + tasto dell'apostrofo
    assert text_bytes("@{~") == b"\x02\xb3\x01\x02\xaf"  # ~ non c'è: saltato
    assert all(0x80 + u < 0x100 for u in KEYS.values())
    _release()  # dopo un riavvio del servizio la chiavetta può essere rimasta senza driver
    threading.Thread(target=idle_loop, daemon=True).start()
    print(f"ps5-keyboard su :{PORT}", flush=True)
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
