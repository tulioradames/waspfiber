# -*- coding: utf-8 -*-
"""Testes da versao web (W1.0), no navegador de verdade.

Monta build/web (web/montar.py), sobe o servidor do WaspFiber aqui mesmo numa
porta livre (com uma empresa, um usuario e uma cidade de teste), abre o Chrome
ou o Edge sem janela em /app/teste.html e le o resultado pelo console do
navegador. Sai com 1 se alguma checagem falhar.

    python teste_web.py               (monta e testa)
    python teste_web.py --sem-montar  (usa o build/web que ja existe)
    python teste_web.py --so inicio   (so um arquivo de js/testes; pra rodar varios ao
                                      mesmo tempo, uma copia do build pra cada um em
                                      WASPFIBER_TESTE_BUILD, com --sem-montar)
    python teste_web.py --print "#/cidade/<cid>" tela.png [1400x900] [--js "codigo"]
                                      (entra com o usuario de teste, espera a tela
                                      carregar, roda o JS e tira um print; no Git
                                      Bash use MSYS_NO_PATHCONV=1 por causa da rota)
    python teste_web.py --servir      (deixa o servidor de teste no ar; Ctrl+C sai)

Usuario de teste: gestor@testeweb.com.br / senha-forte-123 (gestor da empresa).
"""

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.environ.get("WASPFIBER_TESTE_BUILD") or os.path.join(AQUI, "build", "web")
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="waspfiber_appdata_")
os.environ["WASPFIBER_WEB"] = WEB
sys.path.insert(0, os.path.join(AQUI, "servidor"))
sys.path.insert(0, os.path.join(AQUI, "web"))

NAVEGADORES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
               r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
               "/usr/bin/google-chrome", "/usr/bin/chromium"]
TEMPO_MAX = int(os.environ.get("WASPFIBER_TEMPO_TESTE_WEB", "240"))


def navegador():
    for c in NAVEGADORES:
        if os.path.isfile(c):
            return c
    raise SystemExit("Nao achei Chrome nem Edge instalados.")


EMAIL, SENHA = "gestor@testeweb.com.br", "senha-forte-123"


def semear(arm, emp):
    """Cidade de exemplo (Campina Grande - PB) com um item de cada tipo, um
    backbone, um tecnico e um pedido de acesso pendente. Devolve os ids."""
    import waspfiber_nucleo as N
    arm.definir_usuario(emp, "tecnico@testeweb.com.br", "Tecnico Web", "senha-tecnico-123", "tecnico")
    cid = arm.criar_cidade(emp, "Campina Grande", "PB", "Gestora Web")["id"]
    bb = arm.criar_cidade(emp, "CG - Queimadas", "", "Gestora Web", categoria="backbone")["id"]
    base_lat, base_lon = -7.2307, -35.8811
    ids = {}

    def criar(tipo, nome, dlat, dlon, rede=None, **local):
        r = rede or N.Rede()
        r.definir_local(dict({"tipo": tipo, "nome": nome, "cidade": "Campina Grande",
                              "lat": base_lat + dlat, "lon": base_lon + dlon}, **local))
        d = arm.criar_diagrama(emp, cid, nome, r.to_dict(), "Gestora Web")
        ids[nome] = d["id"]
        return d["id"]

    criar("POP", "POP Centro", 0, 0, N.rede_exemplo(), endereco="Rua Maciel Pinheiro, 100")
    criar("CEO", "CEO-01", 0.0021, 0.0034)
    poste = criar("POSTE", "Poste 12", -0.0018, 0.0027)
    criar("CTO", "CTO-01", -0.0018, 0.0027, poste=poste)
    criar("CTO", "CTO-02", 0.0035, -0.0022)
    criar("RESERVA", "Reserva Técnica 1", 0.0009, -0.0041)
    criar("FALHA", "Rompimento Av. Floriano", -0.0031, -0.0016)
    return {"cidade": cid, "backbone": bb, "diagramas": ids, "email": EMAIL, "senha": SENHA}


def subir_servidor():
    import waspfiber_servidor as ws
    dados = tempfile.mkdtemp(prefix="waspfiber_dados_web_")
    srv = ws.criar_servidor(dados, "127.0.0.1", 0)
    srv.handle_error = lambda *a: None       # navegador fechado no meio: nao suja a saida
    srv.RequestHandlerClass.log_message = lambda *a: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    arm = srv.RequestHandlerClass.armazem
    arm.criar_empresa("Teste Web", "Teste Web LTDA")
    arm.definir_dominio("teste-web", "testeweb.com.br")
    arm.definir_usuario("teste-web", EMAIL, "Gestora Web", SENHA, "admin")
    semente = semear(arm, "teste-web")
    try:
        arm.criar_conta("Pessoa Nova", "nova@testeweb.com.br", "senha-nova-1234")
    except Exception:
        pass
    with open(os.path.join(WEB, "teste-dados.json"), "w", encoding="utf-8") as f:
        json.dump(semente, f, ensure_ascii=False)
    return srv, arm, semente


def encerrar(proc):
    """Fecha o navegador e os processos filhos dele (no Windows o kill() so
    fecha o primeiro e os outros seguram o perfil e o pipe)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc.kill()
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        pass


def rodar_no_navegador(url, tempo_max=TEMPO_MAX):
    """Abre url sem janela e devolve (linhas WASPTESTE, falhas ou None se nao terminou)."""
    perfil = tempfile.mkdtemp(prefix="waspfiber_chrome_")
    cmd = [navegador(), "--headless=new", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", "--disable-extensions", "--user-data-dir=" + perfil,
           "--enable-logging=stderr", "--v=0", "--remote-debugging-port=0",
           "--window-size=1400,900", url]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    fila = queue.Queue()
    threading.Thread(target=lambda: [fila.put(l) for l in proc.stderr], daemon=True).start()
    linhas, falhas, limite = [], None, time.time() + tempo_max
    padrao = re.compile(r'CONSOLE\(\d+\)\] "(WASPTESTE[^"]*)"|"(WASPTESTE.*)", source:')
    try:
        while time.time() < limite and falhas is None:
            try:
                l = fila.get(timeout=1)
            except queue.Empty:
                continue
            if "WASPTESTE" not in l:
                continue
            m = re.search(r'"(WASPTESTE.*?)", source:', l) or re.search(r'(WASPTESTE.*)$', l)
            texto = m.group(1).encode().decode("unicode_escape").encode("latin-1", "replace") \
                .decode("utf-8", "replace") if m else l
            if texto.startswith("WASPTESTE-FIM"):
                falhas = int(texto.split()[1])
            else:
                linhas.append(texto[len("WASPTESTE "):])
                print("  " + linhas[-1])
    finally:
        encerrar(proc)
        shutil.rmtree(perfil, ignore_errors=True)
    return linhas, falhas


def tirar_print(url, arquivo, tamanho="1400x900", antes=None):
    """Print depois que a tela termina de carregar (pelo DevTools: teste_web_cdp.py)."""
    import teste_web_cdp
    return teste_web_cdp.tirar_print(navegador(), url, os.path.abspath(arquivo), tamanho, antes=antes)


def main():
    for saida in (sys.stdout, sys.stderr):    # com a saida num arquivo o Windows usa cp1252
        saida.reconfigure(encoding="utf-8", errors="replace")
    if "--sem-montar" not in sys.argv:
        import montar
        montar.montar(WEB)
    srv, arm, semente = subir_servidor()
    url = "http://127.0.0.1:%d" % srv.server_address[1]
    if "--print" in sys.argv:
        i = sys.argv.index("--print")
        rota, arquivo = sys.argv[i + 1], sys.argv[i + 2]
        tamanho = sys.argv[i + 3] if len(sys.argv) > i + 3 and "x" in sys.argv[i + 3] else "1400x900"
        for k, v in [("<cid>", semente["cidade"]), ("<bb>", semente["backbone"]),
                     ("<pop>", semente["diagramas"]["POP Centro"])]:
            rota = rota.replace(k, v)
        antes = None
        if "--js" in sys.argv:  # JS que roda antes do print (abrir um dialogo, clicar numa porta...)
            antes = sys.argv[sys.argv.index("--js") + 1]
        ok = tirar_print(url + "/app/teste.html#ir=" + rota.lstrip("#"), arquivo, tamanho, antes)
        print("print salvo em %s" % arquivo if ok else "o navegador nao gerou o print")
        return
    if "--servir" in sys.argv:
        print("servidor de teste: %s/app/  (%s / %s)" % (url, EMAIL, SENHA))
        print("dados:", json.dumps(semente, ensure_ascii=False))
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
    print("== versao web no navegador (%s) ==" % os.path.basename(navegador()))
    t0 = time.time()
    so = "#so=" + sys.argv[sys.argv.index("--so") + 1] if "--so" in sys.argv else ""
    linhas, falhas = rodar_no_navegador(url + "/app/teste.html" + so)
    if falhas is None:
        print("  [FALHA] o navegador nao terminou os testes em %d s" % TEMPO_MAX)
        sys.exit(1)
    print("  (%.0f s)" % (time.time() - t0))
    if falhas:
        print("%d TESTE(S) DA VERSAO WEB FALHARAM" % falhas)
        sys.exit(1)
    print("TODOS OS TESTES DA VERSAO WEB PASSARAM")


if __name__ == "__main__":
    main()
