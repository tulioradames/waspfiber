# -*- coding: utf-8 -*-
"""Monta a versao web (W1.0) em build/web, pronta pra copiar pro servidor.

    python web/montar.py            -> build/web
    python web/montar.py DESTINO    -> outra pasta
    python web/montar.py --producao -> sem os arquivos de teste (o que vai pro servidor)

Junta:
  - as telas (web/index.html, web/css, web/js) e a ponte Python (web/py);
  - o nucleo do WaspFiber (waspfiber_nucleo.py, waspfiber_local.py,
    waspfiber_kml.py), o mesmo do programa de Windows, que roda no navegador;
  - Pyodide (Python em WebAssembly) e Leaflet (mapa), baixados do npm uma vez
    (ficam em build/vendor-cache) e conferidos pelo SHA-512 publicado no npm.

Arquivos de texto grandes ganham uma copia .gz ao lado: o servidor manda a
compactada quando o navegador aceita.

So biblioteca padrao.
"""

import base64
import gzip
import hashlib
import io
import os
import re
import shutil
import sys
import tarfile
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(AQUI)
CACHE = os.path.join(REPO, "build", "vendor-cache")

PYODIDE = "314.0.8"
LEAFLET = "1.9.4"
LUCIDE = "1.94.0"
# icones da interface (os mesmos do programa de Windows + os que a web usa)
ICONES = """activity arrow-left-right box building-2 cable check chevron-down chevron-right
circle-alert circle-check circle-help command copy corner-down-left download ellipsis
external-link file-down file-plus file-text folder-open folder-plus folder-search globe
house image image-plus info layers layout-grid list-tree locate-fixed map map-pin
maximize-2 menu message-square-text move network panel-top pencil plus redo-2 rotate-cw
route router save scan search server settings-2 spline split trash-2 triangle-alert
undo-2 upload x zoom-in zoom-out log-out users user-x user-check arrow-left lock mail
chevron-left refresh-cw printer file-spreadsheet unlink link zap list eye keyboard
cloud-off loader-circle grip-vertical flip-horizontal-2 crosshair satellite moon
building circle-dashed utility-pole""".split()
# icones desenhados aqui (que o Lucide nao tem), no mesmo estilo: 24x24, traco 2
ICONES_PROPRIOS = {
    # CEO: caixa de emenda optica horizontal - corpo em capsula, duas abracadeiras
    # e o cabo entrando por cada ponta
    "caixa-emenda": '<path d="M1 12h3" /><path d="M20 12h3" />'
                    '<rect x="4" y="6.5" width="16" height="11" rx="5.5" />'
                    '<path d="M9 7v10" /><path d="M15 7v10" />',
}
# nome -> (url do pacote, sha512 do npm, {arquivo no pacote: destino em vendor/})
BIBLIOTECAS = {
    "pyodide": (
        "https://registry.npmjs.org/pyodide/-/pyodide-%s.tgz" % PYODIDE,
        "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ==",
        {"package/" + n: "pyodide-%s/%s" % (PYODIDE, n)
         for n in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm",
                   "python_stdlib.zip", "pyodide-lock.json")}),
    "leaflet": (
        "https://registry.npmjs.org/leaflet/-/leaflet-%s.tgz" % LEAFLET,
        "nxS1ynzJOmOlHp+iL3FyWqK89GtNL8U8rvlMOsQdTTssxZwCXh8N2NB3GDQOL+YR3XnWyZAxwQixURb+FA74PA==",
        {"package/dist/leaflet-src.esm.js": "leaflet-%s/leaflet.mjs" % LEAFLET,
         "package/dist/leaflet.css": "leaflet-%s/leaflet.css" % LEAFLET}),
    "lucide": (
        "https://registry.npmjs.org/lucide-static/-/lucide-static-%s.tgz" % LUCIDE,
        "g/BZwgqPboPZwtf7CUJgHCK//zBBzVB4xbFRSBEgY6vad5fFY+YkgIWvRtsxQHnW8QM1WlAkrL/wD48xk8QmuQ==",
        {"package/LICENSE": "lucide-%s/LICENSE.txt" % LUCIDE}),
}
NUCLEO = ("waspfiber_nucleo.py", "waspfiber_local.py", "waspfiber_kml.py")
COMPACTAR = (".wasm", ".mjs", ".js", ".css", ".json", ".py", ".html", ".svg")


def pacote(nome):
    url, sha512, _ = BIBLIOTECAS[nome]
    os.makedirs(CACHE, exist_ok=True)
    caminho = os.path.join(CACHE, url.rsplit("/", 1)[1])
    if not os.path.isfile(caminho):
        print("baixando", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            dados = r.read()
        with open(caminho + ".novo", "wb") as f:
            f.write(dados)
        os.replace(caminho + ".novo", caminho)
    with open(caminho, "rb") as f:
        dados = f.read()
    if base64.b64encode(hashlib.sha512(dados).digest()).decode() != sha512:
        os.remove(caminho)
        raise SystemExit("%s: o arquivo baixado nao confere com o SHA-512 do npm" % nome)
    return dados


def copiar_arvore(origem, destino):
    for raiz, pastas, arquivos in os.walk(origem):
        pastas[:] = [p for p in pastas if p not in ("__pycache__",)]
        rel = os.path.relpath(raiz, origem)
        for n in arquivos:
            if n == "montar.py" and rel == "." or n.endswith((".pyc", ".gz")):
                continue
            alvo = os.path.normpath(os.path.join(destino, rel, n))
            os.makedirs(os.path.dirname(alvo), exist_ok=True)
            shutil.copy2(os.path.join(raiz, n), alvo)


def sprite_de_icones(tar, destino):
    """Um SVG so com um <symbol id="nome"> por icone (usado com <use href>)."""
    simbolos = []
    for nome in ICONES:
        try:
            info = tar.getmember("package/icons/%s.svg" % nome)
        except KeyError:
            raise SystemExit("icone %s nao existe no lucide-static %s" % (nome, LUCIDE))
        with tar.extractfile(info) as f:
            svg = f.read().decode("utf-8")
        m = re.search(r"<svg\b[^>]*>(.*)</svg>", svg, re.S)
        corpo = re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S)).strip()
        simbolos.append('<symbol id="%s" viewBox="0 0 24 24">%s</symbol>' % (nome, corpo))
    for nome, corpo in ICONES_PROPRIOS.items():
        simbolos.append('<symbol id="%s" viewBox="0 0 24 24">%s</symbol>' % (nome, corpo))
    # fora de vendor/: o servidor da cache de 1 ano (immutable) pra vendor/, e este
    # arquivo muda quando um icone entra ou e redesenhado (ex.: caixa-emenda da CEO)
    caminho = os.path.join(destino, "icones.svg")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" '
                'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                + "".join(simbolos) + "</svg>")


def compactar(pasta):
    for raiz, _, arquivos in os.walk(pasta):
        for n in arquivos:
            c = os.path.join(raiz, n)
            if n.endswith(COMPACTAR) and os.path.getsize(c) >= 1024:
                with open(c, "rb") as f:
                    dados = f.read()
                with open(c + ".gz", "wb") as f:
                    f.write(gzip.compress(dados, 9, mtime=0))
                st = os.stat(c)
                os.utime(c + ".gz", ns=(st.st_atime_ns, st.st_mtime_ns + 1))


TESTES = ("teste.html", os.path.join("js", "teste.mjs"), os.path.join("js", "testes"))


def montar(destino, producao=False):
    if os.path.isdir(destino):
        shutil.rmtree(destino)
    copiar_arvore(AQUI, destino)
    if producao:                       # o servidor de verdade nao leva os testes
        for t in TESTES:
            c = os.path.join(destino, t)
            if os.path.isdir(c):
                shutil.rmtree(c)
            elif os.path.isfile(c):
                os.remove(c)
    for n in NUCLEO:
        shutil.copy2(os.path.join(REPO, n), os.path.join(destino, "py", n))
    for nome, (_, _, arquivos) in BIBLIOTECAS.items():
        with tarfile.open(fileobj=io.BytesIO(pacote(nome)), mode="r:gz") as tar:
            for membro, alvo in arquivos.items():
                info = tar.getmember(membro)
                if not info.isfile():
                    raise SystemExit("%s: %s nao e arquivo" % (nome, membro))
                caminho = os.path.join(destino, "vendor", *alvo.split("/"))
                os.makedirs(os.path.dirname(caminho), exist_ok=True)
                with tar.extractfile(info) as f, open(caminho, "wb") as g:
                    shutil.copyfileobj(f, g)
            if nome == "lucide":
                sprite_de_icones(tar, destino)
    compactar(destino)
    total = sum(os.path.getsize(os.path.join(r, n)) for r, _, a in os.walk(destino) for n in a)
    print("versao web montada em %s (%.1f MB)" % (destino, total / 1e6))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    montar(os.path.abspath(args[0]) if args else os.path.join(REPO, "build", "web"),
           producao="--producao" in sys.argv)
