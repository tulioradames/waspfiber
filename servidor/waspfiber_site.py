# -*- coding: utf-8 -*-
"""Site de download e versoes publicadas do WaspFiber (B0.84).

O servidor guarda a ultima versao do programa de PC (.exe) e do app de
celular (.apk) numa pasta propria (padrao ~/waspfiber-versoes):

    waspfiber-versoes/
        versoes.json        {"desktop": {...}, "android": {...}}
        WaspFiber-B0.84.exe
        WaspFiber-M0.33.apk

Os programas perguntam GET /api/versao e, se houver versao nova, baixam
de /baixar/<arquivo>. A pagina / (ou /baixar) e o site de download.
So biblioteca padrao do Python 3.8+.
"""

import hashlib
import html
import json
import os
import re
import shutil
import threading
import time

PLATAFORMAS = ("desktop", "android")
EXTENSOES = {"desktop": ".exe", "android": ".apk"}
TIPOS = {".exe": "application/vnd.microsoft.portable-executable",
         ".apk": "application/vnd.android.package-archive",
         ".png": "image/png"}
GUARDAR_ANTIGAS = 2          # arquivos antigos de cada plataforma que ficam na pasta
NOME_SEGURO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
PASTA_SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")


def numero_versao(texto):
    """'B0.84' / 'M0.33' -> (0, 84). Texto sem numero -> (0, 0)."""
    m = re.search(r"(\d+)\.(\d+)", str(texto or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as arq:
        for bloco in iter(lambda: arq.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


class Versoes:
    def __init__(self, pasta=None):
        pasta = pasta or os.environ.get("WASPFIBER_VERSOES") or "~/waspfiber-versoes"
        self.pasta = os.path.abspath(os.path.expanduser(pasta))
        self._trava = threading.Lock()

    def _json(self):
        return os.path.join(self.pasta, "versoes.json")

    def ler(self):
        try:
            with open(self._json(), encoding="utf-8") as fp:
                dados = json.load(fp)
            return {p: dados[p] for p in PLATAFORMAS if isinstance(dados.get(p), dict)}
        except (OSError, ValueError):
            return {}

    def para_api(self):
        """O que vai em GET /api/versao (com o caminho do download)."""
        saida = {}
        for plataforma, info in self.ler().items():
            if os.path.isfile(os.path.join(self.pasta, info.get("arquivo", ""))):
                saida[plataforma] = dict(info, url="/baixar/" + info["arquivo"])
        return saida

    def caminho(self, arquivo):
        """Caminho de um arquivo publicado (None se o nome nao serve ou nao existe)."""
        if not NOME_SEGURO.match(arquivo or "") or os.path.splitext(arquivo)[1].lower() \
                not in (".exe", ".apk"):
            return None
        caminho = os.path.join(self.pasta, arquivo)
        return caminho if os.path.isfile(caminho) else None

    def publicar(self, plataforma, versao, origem, notas="", codigo=None):
        """Copia o arquivo pra pasta e passa a anunciar essa versao."""
        if plataforma not in PLATAFORMAS:
            raise ValueError("Plataforma deve ser 'desktop' ou 'android'.")
        if numero_versao(versao) == (0, 0):
            raise ValueError("Versao invalida: %r (use B0.84 ou M0.33)." % versao)
        if plataforma == "android" and not codigo:
            raise ValueError("No Android informe o versionCode (--codigo).")
        if not os.path.isfile(origem):
            raise ValueError("Arquivo nao encontrado: %s" % origem)
        ext = EXTENSOES[plataforma]
        if not origem.lower().endswith(ext):
            raise ValueError("O arquivo do %s tem que ser %s." % (plataforma, ext))
        arquivo = "WaspFiber-%s%s" % (versao, ext)
        with self._trava:
            os.makedirs(self.pasta, exist_ok=True)
            destino = os.path.join(self.pasta, arquivo)
            if os.path.abspath(origem) != destino:
                shutil.copyfile(origem, destino + ".novo")
                os.replace(destino + ".novo", destino)
            info = {"versao": versao, "arquivo": arquivo, "tamanho": os.path.getsize(destino),
                    "sha256": _sha256(destino), "data": time.strftime("%Y-%m-%d"),
                    "notas": (notas or "").strip()}
            if codigo:
                info["version_code"] = int(codigo)
            dados = self.ler()
            dados[plataforma] = info
            tmp = self._json() + ".novo"
            with open(tmp, "w", encoding="utf-8") as fp:
                json.dump(dados, fp, ensure_ascii=False, indent=1)
            os.replace(tmp, self._json())
            self._limpar(plataforma, arquivo)
        return info

    def _limpar(self, plataforma, atual):
        ext = EXTENSOES[plataforma]
        antigos = sorted((n for n in os.listdir(self.pasta)
                          if n.lower().endswith(ext) and n != atual),
                         key=numero_versao, reverse=True)
        for nome in antigos[GUARDAR_ANTIGAS:]:
            try:
                os.remove(os.path.join(self.pasta, nome))
            except OSError:
                pass


# ============================================================================
#  PAGINA
# ============================================================================

def _tamanho(n):
    return "%.1f MB" % (n / 1048576.0) if n >= 1048576 else "%d KB" % max(1, n // 1024)


def _data(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else ""


def _notas(texto):
    linhas = [l.strip(" -*\t") for l in (texto or "").splitlines() if l.strip(" -*\t")]
    if not linhas:
        return ""
    return "<ul class=\"notas\">%s</ul>" % "".join("<li>%s</li>" % html.escape(l) for l in linhas)


def _cartao(plataforma, info):
    desktop = plataforma == "desktop"
    titulo = "Windows" if desktop else "Android"
    sub = "Programa de PC: Windows 10 e 11" if desktop else "App de celular: Android 7 ou mais novo"
    icone = ICONE_PC if desktop else ICONE_CEL
    if not info:
        return ('<article class="cartao"><div class="cab">%s<div><h2>%s</h2><p class="fraco">%s'
                '</p></div></div><p class="breve">Em breve.</p></article>' % (icone, titulo, sub))
    botao = "Baixar para Windows" if desktop else "Baixar o APK"
    dica = ("Abra o arquivo baixado. Se o Windows avisar, clique em <b>Mais informações</b> "
            "e depois em <b>Executar assim mesmo</b>." if desktop else
            "Abra o APK pelo celular. Na primeira vez o Android pede para <b>permitir "
            "instalar apps desta fonte</b>; permita e toque em Instalar.")
    return """<article class="cartao">
  <div class="cab">%(icone)s<div><h2>%(titulo)s</h2><p class="fraco">%(sub)s</p></div></div>
  <div class="versao"><span class="selo">%(versao)s</span>
    <span class="fraco">%(data)s &middot; %(tam)s</span></div>
  <a class="botao" href="/baixar/%(arq)s" download>%(seta)s %(botao)s</a>
  <p class="dica">%(dica)s</p>
  %(notas)s
  <details><summary>Conferir o arquivo (SHA-256)</summary><code>%(sha)s</code></details>
</article>""" % {"icone": icone, "titulo": titulo, "sub": sub, "botao": botao, "dica": dica,
                 "versao": html.escape(info["versao"]), "data": _data(info.get("data")),
                 "tam": _tamanho(info.get("tamanho", 0)), "arq": html.escape(info["arquivo"]),
                 "notas": _notas(info.get("notas")), "sha": html.escape(info.get("sha256", "")),
                 "seta": ICONE_BAIXAR}


def pagina(versoes):
    dados = versoes.ler()
    return (PAGINA.replace("{{DESKTOP}}", _cartao("desktop", dados.get("desktop")))
            .replace("{{ANDROID}}", _cartao("android", dados.get("android")))
            .replace("{{ANO}}", time.strftime("%Y"))).encode("utf-8")


def arquivo_do_site(nome):
    """logo.png / icone.png da pasta site/ (None se nao existir)."""
    if nome not in ("logo.png", "icone.png"):
        return None
    caminho = os.path.join(PASTA_SITE, nome)
    return caminho if os.path.isfile(caminho) else None


_SVG = ('<svg viewBox="0 0 24 24" width="%d" height="%d" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>')
ICONE_PC = '<span class="ic">%s</span>' % (_SVG % (26, 26, '<rect x="2" y="3" width="20" height="14" rx="2"/>'
                                                   '<path d="M8 21h8M12 17v4"/>'))
ICONE_CEL = '<span class="ic">%s</span>' % (_SVG % (26, 26, '<rect x="6" y="2" width="12" height="20" rx="2"/>'
                                                    '<path d="M11 18h2"/>'))
ICONE_BAIXAR = _SVG % (18, 18, '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>')

PAGINA = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WaspFiber: baixar</title>
<meta name="description" content="Baixe o WaspFiber para Windows e Android: diagramas de fusão e documentação de redes de fibra óptica.">
<link rel="icon" href="/site/icone.png">
<style>
:root{--fundo:#f8faf9;--painel:#fff;--borda:#dfe6e3;--texto:#202b2a;--fraco:#526562;
--acento:#087f75;--acento-forte:#066a62;--suave:#e6f2ef;--sombra:0 1px 2px rgba(20,40,36,.06),0 8px 24px rgba(20,40,36,.06)}
@media (prefers-color-scheme:dark){:root{--fundo:#0f1413;--painel:#161d1c;--borda:#26302e;--texto:#e7eeec;
--fraco:#9bb0ac;--acento:#2bb3a5;--acento-forte:#3cc6b8;--suave:#16302c;--sombra:none}}
*{box-sizing:border-box}
body{margin:0;background:var(--fundo);color:var(--texto);
font:16px/1.55 "Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif}
.topo{background:var(--painel);border-bottom:1px solid var(--borda)}
.topo .in{display:flex;align-items:center;gap:12px;max-width:980px;margin:0 auto;padding:14px 16px}
.topo img{height:40px;width:auto}
.topo b{font-size:20px;letter-spacing:.2px}
main{max-width:980px;margin:0 auto;padding:0 16px 48px}
.hero{padding:48px 0 28px}
.hero h1{font-size:clamp(26px,4.4vw,38px);line-height:1.2;margin:0 0 10px;font-weight:650}
.hero p{margin:0;color:var(--fraco);max-width:640px;font-size:17px}
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:18px}
.cartao{background:var(--painel);border:1px solid var(--borda);border-radius:10px;padding:22px;
box-shadow:var(--sombra);display:flex;flex-direction:column;gap:14px}
.cab{display:flex;gap:14px;align-items:center}
.cab h2{margin:0;font-size:20px}
.ic{display:grid;place-items:center;width:46px;height:46px;border-radius:10px;background:var(--suave);color:var(--acento);flex:none}
.fraco{color:var(--fraco);margin:0;font-size:14px}
.versao{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.selo{background:var(--suave);color:var(--acento);font-weight:650;border-radius:999px;padding:2px 10px;font-size:14px}
.botao{display:flex;gap:8px;align-items:center;justify-content:center;background:var(--acento);color:#fff;
text-decoration:none;font-weight:600;border-radius:8px;padding:12px 16px;min-height:46px}
.botao:hover{background:var(--acento-forte)}
.botao:focus-visible{outline:3px solid var(--acento);outline-offset:3px}
.dica{margin:0;font-size:14px;color:var(--fraco)}
.notas{margin:0;padding-left:20px;font-size:14px}
.notas li{margin:2px 0}
details{font-size:13px;color:var(--fraco)}
summary{cursor:pointer}
code{display:block;word-break:break-all;margin-top:6px;font-size:12px;color:var(--texto)}
.breve{margin:0;color:var(--fraco)}
.auto{margin-top:28px;display:flex;gap:14px;align-items:flex-start;background:var(--suave);
border-radius:10px;padding:18px 20px}
.auto h3{margin:0 0 4px;font-size:17px}
.auto p{margin:0;color:var(--fraco);font-size:15px}
footer{max-width:980px;margin:0 auto;padding:0 16px 32px;color:var(--fraco);font-size:13px}
</style>
</head>
<body>
<header class="topo"><div class="in"><img src="/site/logo.png" alt=""><b>WaspFiber</b></div></header>
<main>
<section class="hero">
<h1>Documente sua rede de fibra, no escritório e em campo.</h1>
<p>Diagramas de fusão, mapa da cidade e caminho do sinal no computador e no celular, tudo salvo no servidor da sua empresa.</p>
</section>
<section class="grade">
{{DESKTOP}}
{{ANDROID}}
</section>
<section class="auto">
<span class="ic"><svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg></span>
<div><h3>Atualiza sozinho</h3>
<p>Instale uma vez. Quando sair uma versão nova, o programa e o app avisam e se atualizam com um toque.</p></div>
</section>
</main>
<footer>WaspFiber &middot; {{ANO}}</footer>
<script>
// no celular Android, o cartao do app vem primeiro
if (/Android/i.test(navigator.userAgent)) {
  var g = document.querySelector(".grade");
  if (g && g.children.length > 1) g.insertBefore(g.children[1], g.children[0]);
}
</script>
</body>
</html>
"""


# B1.3: paginas curtas do servidor (o link de confirmacao do "Criar conta")
PAGINA_AVISO = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>WaspFiber: %(titulo)s</title>
<link rel="icon" href="/site/icone.png">
<style>
:root{--fundo:#f8faf9;--painel:#fff;--borda:#dfe6e3;--texto:#202b2a;--fraco:#526562;
--acento:#087f75;--acento-forte:#066a62}
@media (prefers-color-scheme:dark){:root{--fundo:#0f1413;--painel:#161d1c;--borda:#26302e;--texto:#e7eeec;
--fraco:#9bb0ac;--acento:#2bb3a5;--acento-forte:#3cc6b8}}
*{box-sizing:border-box}
body{margin:0;background:var(--fundo);color:var(--texto);
font:16px/1.55 "Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif}
main{max-width:460px;margin:12vh auto 0;padding:28px 24px;background:var(--painel);
border:1px solid var(--borda);border-radius:10px}
.marca{display:flex;align-items:center;gap:10px;margin-bottom:18px;font-weight:650;font-size:18px}
.marca img{width:32px;height:32px}
h1{font-size:22px;margin:0 0 8px;font-weight:650}
p{margin:0 0 18px;color:var(--fraco)}
label{display:block;font-weight:600;margin-bottom:6px}
input[type=password]{font:inherit;width:100%%;padding:10px 12px;margin-bottom:14px;color:var(--texto);
background:var(--fundo);border:1px solid var(--borda);border-radius:8px}
button{font:inherit;font-weight:600;border:0;border-radius:8px;padding:11px 22px;cursor:pointer;
background:var(--acento);color:#fff;width:100%%}
button:hover{background:var(--acento-forte)}
button:focus-visible{outline:3px solid var(--acento);outline-offset:3px}
</style>
</head>
<body>
<main>
<div class="marca"><img src="/site/icone.png" alt="">WaspFiber</div>
<h1>%(titulo)s</h1>
<p>%(texto)s</p>
%(form)s
</main>
</body>
</html>
"""


def pagina_aviso(titulo, texto, botao=None):
    """Pagina simples com um aviso; botao=(rotulo, token) poe o formulario
    que confirma o e-mail (POST /confirmar)."""
    form = ""
    if botao:
        form = ('<form method="post" action="/confirmar">'
                '<input type="hidden" name="t" value="%s">'
                '<label for="senha">Senha</label><input id="senha" type="password" name="senha" '
                'autocomplete="current-password" required autofocus><button type="submit">%s</button></form>'
                % (html.escape(botao[1]), html.escape(botao[0])))
    return (PAGINA_AVISO % {"titulo": html.escape(titulo), "texto": html.escape(texto),
                            "form": form}).encode("utf-8")
