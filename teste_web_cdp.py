"""W1.0: prints da versao web pelo protocolo DevTools do Chrome (so biblioteca padrao).

O --screenshot do Chrome headless tira a foto no "load" da pagina, antes do
Pyodide terminar de carregar. Aqui o Chrome fica aberto, o script espera uma
condicao em JavaScript ficar verdadeira, roda o JS pedido (abrir um dialogo,
clicar numa porta...) e so entao tira o print.
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request

# a tela terminou de carregar: sem "Carregando..." na barra de status nem tela de espera
PRONTO_PADRAO = ("document.querySelector('#app') && !document.querySelector('.carregando, .tela-espera')"
                 " && !/Carregando/.test((document.querySelector('.status') || {}).textContent || '')"
                 " && !/rodando/.test(document.body.textContent.slice(0, 40))")


class Cdp:
    """Conexao websocket minima (RFC 6455, cliente) com um alvo do DevTools."""

    def __init__(self, url_ws):
        host, resto = url_ws[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=60)
        chave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (resto, host, chave)).encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.s.recv(4096)
        if b" 101 " not in resp.split(b"\r\n", 1)[0]:
            raise RuntimeError("DevTools recusou o websocket: %r" % resp[:200])
        self.sobra = resp.split(b"\r\n\r\n", 1)[1]
        self.n = 0

    def _ler(self, n):
        while len(self.sobra) < n:
            parte = self.s.recv(1 << 20)
            if not parte:
                raise RuntimeError("DevTools fechou a conexao")
            self.sobra += parte
        dados, self.sobra = self.sobra[:n], self.sobra[n:]
        return dados

    def _quadro(self):
        msg = b""
        while True:
            b1, b2 = self._ler(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._ler(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._ler(8))[0]
            msg += self._ler(n)
            if b1 & 0x80:
                return msg

    def enviar(self, metodo, **params):
        self.n += 1
        dados = json.dumps({"id": self.n, "method": metodo, "params": params}).encode()
        mascara = os.urandom(4)
        cab = bytes([0x81])
        if len(dados) < 126:
            cab += bytes([0x80 | len(dados)])
        elif len(dados) < 65536:
            cab += bytes([0x80 | 126]) + struct.pack(">H", len(dados))
        else:
            cab += bytes([0x80 | 127]) + struct.pack(">Q", len(dados))
        self.s.sendall(cab + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(dados)))
        while True:
            r = json.loads(self._quadro())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError("%s: %s" % (metodo, r["error"]))
                return r.get("result", {})

    def js(self, expressao):
        r = self.enviar("Runtime.evaluate", expression=expressao, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError("erro no JS: %s" % json.dumps(r["exceptionDetails"])[:600])
        return r.get("result", {}).get("value")


def tirar_print(navegador, url, arquivo, tamanho="1400x900", pronto=PRONTO_PADRAO, antes=None,
                espera_max=90, depois_ms=800):
    """Abre url, espera `pronto` (JS) ficar verdadeiro, roda `antes` (JS, pode ser async) e salva o PNG."""
    largura, altura = [int(v) for v in tamanho.lower().split("x")]
    perfil = tempfile.mkdtemp(prefix="waspfiber_chrome_")
    proc = subprocess.Popen([navegador, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                             "--no-default-browser-check", "--disable-extensions", "--user-data-dir=" + perfil,
                             "--remote-debugging-port=0", "--window-size=%d,%d" % (largura, altura), "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        arq_porta = os.path.join(perfil, "DevToolsActivePort")
        limite = time.time() + 30
        while not os.path.exists(arq_porta) or not open(arq_porta).read().strip():
            if time.time() > limite:
                raise RuntimeError("o Chrome nao abriu o DevTools")
            time.sleep(0.1)
        porta = open(arq_porta).read().split()[0]
        alvos = json.loads(urllib.request.urlopen("http://127.0.0.1:%s/json/list" % porta, timeout=10).read())
        pagina = next(a for a in alvos if a.get("type") == "page")
        cdp = Cdp(pagina["webSocketDebuggerUrl"])
        cdp.enviar("Emulation.setDeviceMetricsOverride", width=largura, height=altura, deviceScaleFactor=1, mobile=False)
        cdp.enviar("Page.navigate", url=url)
        limite = time.time() + espera_max
        time.sleep(1)
        while True:
            try:
                if cdp.js("!!(%s)" % pronto):
                    break
            except RuntimeError:
                pass  # pagina trocando (login -> app)
            if time.time() > limite:
                print("  (aviso: a tela nao ficou pronta em %d s; print assim mesmo)" % espera_max)
                break
            time.sleep(0.3)
        time.sleep(depois_ms / 1000)
        if antes:
            cdp.js("(async () => { %s })()" % antes)
            time.sleep(depois_ms / 1000)
        png = base64.b64decode(cdp.enviar("Page.captureScreenshot", format="png")["data"])
        with open(arquivo, "wb") as f:
            f.write(png)
        return True
    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            proc.kill()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            pass
        shutil.rmtree(perfil, ignore_errors=True)
