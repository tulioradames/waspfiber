# -*- coding: utf-8 -*-
"""Servidor WaspFiber (B1.9).

Guarda as cidades e os diagramas de cada empresa (provedor) e entrega pro
programa pela rede, com login. So biblioteca padrao do Python 3.8+.

Organizacao em disco (pasta de dados):

    dados/
        sessoes.json                     (B1.9: so o hash do token de cada sessao)
        auditoria.log                    (B1.9: uma linha JSON por exclusao, renomeacao,
                                          salvar forcado e (des)ativacao de usuario)
        dispositivos.json                aparelhos que ja entraram (so o hash do token)
        empresas/<empresa>/
            empresa.json                 nome da empresa
            usuarios.json                usuarios (senha guardada com PBKDF2)
            cidades/<cidade>/
                cidade.json
                ids_cliente.json         (B1.9: id_cliente -> diagrama, criar sem repetir)
                diagramas/<diagrama>.wasp.json
                historico/<diagrama>/<data>.wasp.json   (ultimas 30 versoes)

Uso:
    python3 waspfiber_servidor.py servir --dados ~/waspfiber-dados --porta 8765
    python3 waspfiber_servidor.py criar-empresa --dados ... <id> "<Nome da empresa>"
    python3 waspfiber_servidor.py criar-usuario --dados ... <empresa> <login> "<Nome>"
                                                 (a senha e pedida no terminal)
    python3 waspfiber_servidor.py listar --dados ...
    python3 waspfiber_servidor.py desativar-usuario --dados ... <empresa> <login>   (B1.9)
    python3 waspfiber_servidor.py ativar-usuario --dados ... <empresa> <login>      (B1.9)

API (JSON; depois do login: cabecalho  Authorization: Bearer <token>):
    GET  /api/saude
    GET  /api/mapas                    (B0.49) mapas de ruas pra usar sem internet
    GET  /api/mapas/<id>               (B0.49) o arquivo .map (aceita Range: retoma)
    GET  /api/usuarios                 (B0.50) usuarios ativos da empresa (escolher tecnicos)
    GET  /api/municipios               (B0.51) UFs com municipios cadastrados
    GET  /api/municipios/<UF>          (B0.51) [{nome, bbox}] pra escolher a cidade
    POST /api/pedidos/aprovar          (gestor) {email, papel: "gestor"|"tecnico"}
    POST /api/usuarios/desativar       (B1.9, gestor) {login} - derruba as sessoes da pessoa
    POST /api/usuarios/ativar          (B1.9, gestor) {login}
    POST /api/usuarios/papel           (B1.14, gestor) {login, papel: "gestor"|"tecnico"}
    POST /api/cidades/<c>/tecnicos     (B0.50, admin) {tecnicos: [login...]}
    GET  /api/cidades/<c>/mapa         (B0.50) mapa de ruas so da cidade (aceita Range)
    GET  /api/empresas                       (publico: nome e dominio de e-mail)
    POST /api/entrar                         {empresa, usuario, senha}
    POST /api/sair
    GET  /api/cidades
    POST /api/cidades                        {nome, uf, tecnicos?}
    GET  /api/cidades/<c>/diagramas
    POST /api/cidades/<c>/diagramas          {nome, conteudo, id_cliente?}
                                             (B1.9: id_cliente repetido -> 200 {id, versao, repetido})
    GET  /api/cidades/<c>/diagramas/<d>
    PUT  /api/cidades/<c>/diagramas/<d>      {conteudo, versao_base, forcar?}
    POST /api/cidades/<c>/renomear           {nome, uf}
    DELETE /api/cidades/<c>                  (B0.92: qualquer usuario; vai pra lixeira)
    POST /api/cidades/<c>/diagramas/<d>/renomear   {nome}
    DELETE /api/cidades/<c>/diagramas/<d>    (B0.92: qualquer usuario; vai pra lixeira)
    GET  /api/lixeira                        (B1.12: cidades e backbones excluidos)
    POST /api/lixeira/restaurar              {lixo}
    GET  /api/cidades/<c>/lixeira            (B1.12: locais e tracados excluidos da cidade)
    POST /api/cidades/<c>/lixeira/restaurar  {lixo} ou {tracados: [ids]}
                                             (B1.9: ?versao_base=N -> 409 se mudou depois)
    PUT  /api/cidades/<c>/diagramas/<d>/observacao  {texto, versao_base?} (B1.9: 409 se mudou)

Site e atualizacao automatica (B0.84, publicos):
    GET  /  ou  /baixar                      pagina de download (PC e celular)
    GET  /baixar/<arquivo>                   o .exe / .apk (aceita Range)
    GET  /api/versao                         {"desktop": {...}, "android": {...}}
    python3 waspfiber_servidor.py publicar-versao desktop B0.84 WaspFiber.exe --notas "..."
    python3 waspfiber_servidor.py publicar-versao android M0.33 app.apk --codigo 33
"""

import argparse
import email.message
import email.utils
import getpass
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import shutil
import smtplib
import ssl
import sys
import tarfile
import threading
import time
import traceback
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import waspfiber_site as site      # B0.84: site de download e versoes publicadas

VERSAO_SERVIDOR = "B1.14"

# W1.0: versao web (/app). Os arquivos ficam em ~/waspfiber-servidor/web (montados
# por web/montar.py: telas, nucleo Python e as bibliotecas Pyodide e Leaflet).
PASTA_WEB = os.environ.get("WASPFIBER_WEB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "web")
TIPOS_WEB = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
             ".py": "text/x-python; charset=utf-8", ".json": "application/json",
             ".wasm": "application/wasm", ".zip": "application/zip", ".png": "image/png",
             ".svg": "image/svg+xml", ".woff2": "font/woff2"}
SEGMENTO_WEB = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
# 'wasm-unsafe-eval': o Pyodide compila o Python (WebAssembly) no navegador
CSP_WEB = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
           "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: "
           "https://tile.openstreetmap.org https://server.arcgisonline.com; "
           "connect-src 'self' https://nominatim.openstreetmap.org; font-src 'self'; "
           "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
# W1.0: com WASPFIBER_DESKTOP_DESATIVADO=1 o programa de Windows (urllib) recebe 410
# em toda a API, com o aviso pra usar a versao web
URL_WEB = "https://servidor.taild43fdd.ts.net/app"
AVISO_DESKTOP_DESATIVADO = ("O WaspFiber para Windows foi desativado. Use a versão web no "
                            "navegador: " + URL_WEB)


def desktop_desativado():
    return os.environ.get("WASPFIBER_DESKTOP_DESATIVADO", "").strip().lower() in ("1", "sim", "true")
# B0.85: abas Cidades / Backbone - cada grupo de diagramas tem uma categoria
CATEGORIAS = ("cidade", "backbone")
EXTENSAO = ".wasp.json"
MAX_CORPO = 25 * 1024 * 1024
DIAS_SESSAO = 30
MAX_HISTORICO = 30
# bloqueio de senha errada (B0.40): 5 erros em 15 min travam aquele login por 15 min.
# Os erros contam separados por "dispositivo": quem ja entrou daquele PC/celular
# recebe um token de dispositivo e tem a sua propria conta de erros - assim um
# estranho errando a senha de proposito trava so as tentativas sem dispositivo,
# nunca o dono da conta no aparelho de sempre.
# B1.5: trava RETIRADA a pedido (senha errada nao trava mais o login; continua
# a espera de 1 s por senha errada). TRAVA_LOGIN = True volta o bloqueio abaixo.
# B1.9: trava de volta, mas curta (decisao do dono): 10 senhas erradas seguidas
# na mesma conta -> espera 1 minuto. Passado o minuto, a conta de erros recomeca.
TRAVA_LOGIN = True
MAX_ERROS_LOGIN = 10
JANELA_ERROS_S = 15 * 60
BLOQUEIO_S = 60
MAX_CHAVES_ERROS = 10000        # B1.9: logins inventados nao enchem a memoria
DIAS_DISPOSITIVO = 180          # token de dispositivo sem uso por mais que isso vence
MAX_DISPOSITIVOS_CONTA = 10     # por conta: os mais antigos saem
_SAL_FALSO = secrets.token_hex(16)   # conta que nao existe gasta o mesmo PBKDF2
# PBKDF2 custa ~0,2 s de CPU: no maximo 4 de uma vez (senao uma enxurrada de
# logins/cadastros sem conta derruba o servidor)
_VAGAS_HASH = threading.BoundedSemaphore(4)
LIMITE_DESCARTE = 64 * 1024 * 1024   # corpo nao lido: descarta ate isso antes de fechar
MAX_PROFUNDIDADE_JSON = 64
# B1.3: confirmacao do e-mail no "Criar conta"
# B1.6: DESLIGADA a pedido - o pedido vai direto para o gestor aprovar, sem
# link no e-mail. EXIGIR_CONFIRMAR_EMAIL = True volta a exigir (com o SMTP).
# B1.9: LIGADA (decisao do dono): o link do e-mail e a UNICA aprovacao - ao
# confirmar, a conta ja fica ativa (tecnico), sem o gestor. A B1.7 (conta
# liberada na hora, sem confirmar nada) foi RETIRADA. Sem o SMTP configurado
# (~/waspfiber-email.json) nao ha como confirmar: o pedido fica pendente e o
# gestor aprova no programa, como antes.
EXIGIR_CONFIRMAR_EMAIL = True
CONFIRMAR_VALIDADE_S = 48 * 3600     # o link do e-mail vale 48 h
ENVIOS_POR_EMAIL_HORA = 3            # o mesmo endereco nao recebe mais que isso
ENVIOS_POR_HORA = 30                 # nem o servidor manda mais que isso no total
CONFIG_EMAIL_PADRAO = "~/waspfiber-email.json"
# B1.9: conexoes. Sem limite de tempo uma conexao parada (slowloris) segurava
# uma thread pra sempre; sem limite de threads, muitas derrubavam o servidor.
TEMPO_CONEXAO_S = 30
# B1.13: prazo TOTAL (o de cima recomeca a cada pedacinho que chega): cabecalhos, e
# corpo = TEMPO_CORPO_S + o tamanho dele nesse ritmo (celular com sinal ruim passa)
TEMPO_CABECALHOS_S = 30
TEMPO_CORPO_S = 60
RITMO_MINIMO = 16 * 1024      # bytes por segundo
MAX_CONEXOES = 256
# B1.9: disco. Cota de imagens por empresa (empresa.json pode ter
# "cota_imagens_gb") e no maximo tantas imagens por pessoa por hora.
COTA_IMAGENS_EMPRESA = int(float(os.environ.get("WASPFIBER_COTA_IMAGENS_GB", "2")) * 1024 ** 3)
IMAGENS_POR_HORA = 600
# B1.9: o backup diario apaga da lixeira e do historico o que tem mais que isso
DIAS_GUARDAR_LIXEIRA = 180
# B1.12: nome na lixeira (o final aleatorio so existe desde a B1.9)
RE_LIXO = re.compile(r"([a-z0-9][a-z0-9-]{0,79})-(\d{8})-(\d{6})(?:-[0-9a-f]{6})?")
MAX_CORPO_SEM_LOGIN = 16 * 1024      # B1.12: entrar / criar conta (qualquer um chega aqui)
RE_ID_CLIENTE = re.compile(r"[A-Za-z0-9._-]{1,100}")
RE_LOGIN = re.compile(r"[a-z0-9._%+@-]{2,80}")
MSG_USUARIOS_DEFEITO = ("O arquivo de usuários da empresa está com defeito no servidor: nada foi "
                        "alterado. Avise o administrador do servidor.")


class Correio:
    """B1.3: os e-mails do servidor (por enquanto, so a confirmacao do 'Criar
    conta'). Configuracao num JSON fora da pasta de dados (o backup nao leva
    a senha do e-mail):

        {"host": "smtp.empresa.com.br", "porta": 587, "seguranca": "starttls",
         "usuario": "waspfiber@empresa.com.br", "senha": "...",
         "remetente": "WaspFiber <waspfiber@empresa.com.br>",
         "url_publica": "https://servidor.exemplo.ts.net"}

    seguranca: "starttls" (porta 587), "ssl" (465) ou "nenhuma" (25).
    Sem o arquivo (ou com ele incompleto) fica desligado: o "Criar conta"
    funciona como antes, sem confirmar o e-mail."""

    def __init__(self, caminho=None, enviar=None):
        self.caminho = os.path.abspath(os.path.expanduser(caminho)) if caminho else None
        self.enviar_agora = enviar or self._smtp     # os testes trocam por uma lista
        self.em_segundo_plano = True
        self._trava = threading.Lock()
        self._envios = []                # instantes dos envios (limite geral)
        self._por_email = {}             # endereco -> instantes

    def config(self):
        if not self.caminho:
            return None
        cfg = _ler_json(self.caminho, None)
        if not isinstance(cfg, dict):
            return None
        textos = ("host", "remetente", "url_publica", "usuario", "senha", "seguranca")
        if any(not isinstance(cfg.get(c, ""), str) for c in textos):
            return None
        if not cfg.get("host") or not cfg.get("remetente"):
            return None
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?", cfg.get("url_publica", "").rstrip("/")):
            return None
        if cfg.get("seguranca", "starttls") not in ("starttls", "ssl", "nenhuma"):
            return None
        return cfg

    def _cabe_no_limite(self, para):
        agora = time.time()
        with self._trava:
            self._envios = [t for t in self._envios if agora - t < 3600]
            if len(self._por_email) > 5000:
                self._por_email = {k: v for k, v in self._por_email.items()
                                   if v and agora - v[-1] < 3600}
            meus = [t for t in self._por_email.get(para, []) if agora - t < 3600]
            if len(self._envios) >= ENVIOS_POR_HORA or len(meus) >= ENVIOS_POR_EMAIL_HORA:
                return False
            self._envios.append(agora)
            self._por_email[para] = meus + [agora]
            return True

    def pode_enviar(self, para):
        """Reserva um envio pra esse endereco (False = passou do limite)."""
        return self.config() is not None and self._cabe_no_limite(para)

    def enviar(self, para, assunto, texto):
        """Manda sem segurar o pedido HTTP (e sem o tempo de resposta revelar
        nada). Chamar depois de pode_enviar()."""
        cfg = self.config()
        if cfg is None:
            return
        msg = email.message.EmailMessage()
        msg["From"] = cfg["remetente"]
        msg["To"] = para
        msg["Subject"] = assunto
        msg["Date"] = email.utils.formatdate(localtime=True)
        msg["Message-ID"] = email.utils.make_msgid(domain="waspfiber")
        msg["Auto-Submitted"] = "auto-generated"
        msg.set_content(texto)

        def _vai():
            try:
                self.enviar_agora(cfg, msg)
            except Exception as erro:            # rede, senha errada, recusa...
                print("Falha ao enviar e-mail para %s: %s" % (para, erro), flush=True)
        if self.em_segundo_plano:
            threading.Thread(target=_vai, daemon=True).start()
        else:
            _vai()

    @staticmethod
    def _smtp(cfg, msg):
        seguranca = cfg.get("seguranca", "starttls")
        porta = int(cfg.get("porta") or {"ssl": 465, "nenhuma": 25}.get(seguranca, 587))
        contexto = ssl.create_default_context()
        if seguranca == "ssl":
            conexao = smtplib.SMTP_SSL(cfg["host"], porta, timeout=30, context=contexto)
        else:
            conexao = smtplib.SMTP(cfg["host"], porta, timeout=30)
        with conexao:
            if seguranca == "starttls":
                conexao.starttls(context=contexto)
            if cfg.get("usuario"):
                conexao.login(cfg["usuario"], cfg.get("senha", ""))
            conexao.send_message(msg)


def _hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


MSG_LOGIN = ("E-mail ou senha incorretos. Se voce acabou de criar a conta, ela ainda "
             "aguarda a aprovacao do administrador.")
# B1.9: com a confirmacao por e-mail. A MESMA mensagem para senha errada e para
# conta sem confirmar (senao "criar conta + entrar" revela quem ja tinha conta)
MSG_LOGIN_CONFIRMAR = ("E-mail ou senha incorretos. Se você acabou de criar a conta, confirme o "
                       "seu e-mail pelo link que enviamos antes de entrar.")


def _texto_espera(segundos):
    """B1.9: '1 minuto' / '40 segundos' (mensagem da trava de senha errada)."""
    segundos = max(1, int(math.ceil(segundos)))
    if segundos >= 60:
        minutos = int(math.ceil(segundos / 60.0))
        return "%d minuto%s" % (minutos, "" if minutos == 1 else "s")
    return "%d segundo%s" % (segundos, "" if segundos == 1 else "s")
# backup automatico (B0.40): um .tar.gz por dia, guarda os ultimos 14
INTERVALO_BACKUP_S = 24 * 3600
MAX_BACKUPS = 14
UFS = ("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
       "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO")
# B0.86: imagens anexadas aos equipamentos. Cada arquivo e guardado uma vez por
# empresa com o nome = sha256 do conteudo (nunca muda nem e apagado), entao o
# diagrama so guarda o nome: {"imagens": [{"id", "mini", "nome", "quando", "por"}]}
MAX_IMAGEM = 15 * 1024 * 1024
ASSINATURAS_IMAGEM = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}
TIPO_DA_IMAGEM = {"jpg": "image/jpeg", "png": "image/png"}
MAX_TRACADOS = 5000                    # B0.89: tracados (linhas do KML) por cidade
MAX_PONTOS_TRACADO = 20000
TIPOS_NO_POSTE = ("CEO", "CTO", "RESERVA")  # B1.8: o que pode ficar preso num poste
MAX_OBSERVACAO = 4000                  # B0.88: letras da observacao do local
ID_IMAGEM = re.compile(r"[0-9a-f]{64}\.(jpg|png)")


def resolver_postes(itens):
    """B1.8: CEO / CTO / Reserva Tecnica presa num poste fica na coordenada do
    poste (mexeu o poste, vai junto); o poste ganha "no_poste" com o que esta
    nele. Vinculo com poste que nao existe mais (ou nao e poste) e ignorado."""
    postes = {i["id"]: i for i in itens if i.get("tipo") == "POSTE"}
    for p in postes.values():
        p["no_poste"] = []
    for i in itens:
        p = postes.get(i.get("poste") or "")
        if p is None or i.get("tipo") not in TIPOS_NO_POSTE:
            i["poste"] = ""
            continue
        p["no_poste"].append({"id": i["id"], "tipo": i["tipo"], "titulo": i["titulo"]})
        if p.get("tem_coordenada"):
            i.update(lat=p["lat"], lon=p["lon"], tem_coordenada=True)
    return itens


def tipo_da_imagem(bruto):
    """"jpg"/"png" pelos primeiros bytes (nao confia no nome nem no cabecalho)."""
    for ext, assinatura in ASSINATURAS_IMAGEM.items():
        if bruto.startswith(assinatura):
            return ext
    return None


def manter_imagens(antigo, novo):
    """Salvo por programa antigo (PC ate a B0.85, que nao conhece o campo e o
    apagaria): devolve as imagens aos equipamentos que continuam no diagrama.
    Quem conhece as imagens manda "com_imagens": true no pedido e nao passa aqui
    (o "versao" do diagrama nao serve: e de quem CRIOU, nao de quem salvou)."""
    if not isinstance(antigo, dict) or not isinstance(novo, dict):
        return novo
    imagens = {eq.get("id"): eq["imagens"] for eq in antigo.get("equipamentos") or []
               if isinstance(eq, dict) and eq.get("imagens")}
    if not imagens:
        return novo
    novo = dict(novo)
    novo["equipamentos"] = [dict(eq, imagens=imagens[eq.get("id")])
                            if isinstance(eq, dict) and eq.get("id") in imagens and not eq.get("imagens")
                            else eq for eq in novo.get("equipamentos") or []]
    return novo


class ErroApi(Exception):
    def __init__(self, status, mensagem, extra=None):
        super().__init__(mensagem)
        self.status, self.mensagem, self.extra = status, mensagem, extra or {}


# ============================================================================
#  ARMAZENAMENTO
# ============================================================================

def slug(texto):
    """'Sao Jose - SP' -> 'sao-jose-sp' (id seguro pra pasta e url)."""
    s = unicodedata.normalize("NFD", str(texto or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60]


def _ler_json(caminho, padrao=None):
    try:
        with open(caminho, encoding="utf-8") as fp:
            return json.load(fp)
    except (OSError, ValueError):
        return padrao


def _ler_obj(caminho):
    """B1.9: JSON que precisa ser um objeto: com defeito (ou lista) vira {}."""
    dados = _ler_json(caminho, None)
    return dados if isinstance(dados, dict) else {}


def _ler_pra_gravar(caminho):
    """B1.12: pra quem le, muda e grava por cima: so "nao existe" vira {}. Arquivo
    com defeito (ou erro de leitura) para tudo - gravar apagaria o que da pra salvar."""
    try:
        with open(caminho, encoding="utf-8") as fp:
            dados = json.load(fp)
        if not isinstance(dados, dict):
            raise ValueError("nao e objeto")
        return dados
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as erro:
        print("arquivo com defeito, nada foi gravado: %s (%r)" % (caminho, erro), flush=True)
        raise ErroApi(500, "Um arquivo desta cidade está com defeito no servidor e nada foi alterado. "
                           "Avise o administrador.")


def _marca_da_senha(conta):
    """B1.12: muda quando a senha muda (mesmo trocada por outro processo)."""
    return hashlib.sha256(str((conta or {}).get("hash") or "").encode("utf-8")).hexdigest()[:16]


def _fsync_pasta(pasta):
    """B1.9: grava no disco a troca de nome (os.replace) - so no Linux."""
    if os.name != "posix":
        return
    try:
        fd = os.open(pasta, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def _gravar_bytes(caminho, bruto):
    """B1.9: tmp + flush + fsync + os.replace (queda de energia nao deixa o
    arquivo vazio/pela metade)."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = "%s.%s.tmp" % (caminho, secrets.token_hex(4))
    try:
        with open(tmp, "wb") as fp:
            fp.write(bruto)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, caminho)
        _fsync_pasta(os.path.dirname(caminho))
    finally:
        if os.path.exists(tmp):          # falhou no meio: nao deixa .tmp pra tras
            os.remove(tmp)


def _gravar_json(caminho, dados):
    _gravar_bytes(caminho, json.dumps(dados, ensure_ascii=False, indent=1).encode("utf-8"))


_TEMPO_HASH = []


def hash_senha(senha, sal=None):
    sal = sal or secrets.token_hex(16)
    with _VAGAS_HASH:
        t = time.time()
        h = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(sal), 200000)
        # B1.9: media dos PBKDF2 de verdade (sem a espera na fila): a medida
        # unica de antes, se feita com a CPU ocupada, ficava errada pra sempre
        # e o tempo da resposta revelava quem tem conta
        d = time.time() - t
        if _TEMPO_HASH:
            _TEMPO_HASH[0] = 0.7 * _TEMPO_HASH[0] + 0.3 * d
        else:
            _TEMPO_HASH.append(d)
    return sal, h.hex()


def _esperar_como_hash():
    """Espera o tempo de um PBKDF2 sem gastar CPU (pra quem nao tem conta)."""
    if not _TEMPO_HASH:
        hash_senha("x" * 12, _SAL_FALSO)
    time.sleep(_TEMPO_HASH[0])


def _texto(valor, campo):
    """Campo de texto do pedido: None vira "", outro tipo e 400."""
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise ErroApi(400, "Campo '%s' invalido." % campo)
    return valor


def _textos(valor, campo):
    """Lista de textos do pedido (None vira [])."""
    if valor is None:
        return []
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise ErroApi(400, "Campo '%s' invalido." % campo)
    return valor


def _profundidade(obj):
    """Niveis de lista/objeto aninhados (sem recursao)."""
    maior, pilha = 0, [(obj, 1)]
    while pilha:
        o, n = pilha.pop()
        if isinstance(o, dict):
            o = list(o.values())
        if isinstance(o, list):
            maior = max(maior, n)
            pilha.extend((v, n + 1) for v in o if isinstance(v, (dict, list)))
    return maior


def _nome_unico(prefixo, sufixo=""):
    """Nome na lixeira/historico que nao colide nem no mesmo segundo."""
    return "%s-%s-%s%s" % (prefixo, time.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(3), sufixo)


def versao_de(conteudo_bytes):
    return hashlib.sha256(conteudo_bytes).hexdigest()[:16]


# ============================================================================
#  MAPA DE CADA CIDADE (B0.50)
#  municipios.json (ao lado deste arquivo) tem a area (bbox) de cada municipio,
#  tirada dos limites do OpenStreetMap. Ao cadastrar a cidade o servidor recorta
#  o mapa so dela (1 a 5 MB) e os celulares dos tecnicos baixam sozinhos.
# ============================================================================

_MUNICIPIOS = {}


def _carregar_municipios():
    if "uf" not in _MUNICIPIOS:
        dados = _ler_json(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "municipios.json"), {}) or {}
        _MUNICIPIOS["uf"] = dados.get("municipios", {})
        _MUNICIPIOS["id"] = {m["id"]: m for por_uf in _MUNICIPIOS["uf"].values()
                             for m in por_uf.values()}
    return _MUNICIPIOS


def municipio(nome, uf):
    """{id, nome, uf, bbox:[sul, oeste, norte, leste]} ou None."""
    uf = (uf or "").strip().upper()
    return _carregar_municipios()["uf"].get(uf, {}).get(slug(nome))


def MUNICIPIOS_POR_ID():
    return _carregar_municipios()["id"]


# B0.52: estados que a Zaaz atende (mapa "Documentacao pxx"): so eles aparecem
# na hora de criar cidade. A tabela continua com o Nordeste inteiro.
ESTADOS_ATENDIDOS = ("BA", "CE", "PB", "PE", "RN")


def municipios_da_uf(uf):
    """(B0.51) [{nome, bbox}] da UF, em ordem alfabetica (sem acento)."""
    uf = (uf or "").strip().upper()
    if uf not in ESTADOS_ATENDIDOS:
        return []
    por_uf = _carregar_municipios()["uf"].get(uf, {})
    return sorted(({"nome": m["nome"], "bbox": m["bbox"]} for m in por_uf.values()),
                  key=lambda m: slug(m["nome"]))


# B0.51: quem cuida da empresa. "admin" (dono, criado no servidor) e "gestor"
# (liberado no programa) podem o mesmo; "tecnico" (e o antigo "usuario") documenta.
PAPEIS_GESTAO = ("admin", "gestor")
PAPEIS_LIBERAR = ("gestor", "tecnico")


def eh_gestor(papel):
    return papel in PAPEIS_GESTAO


class GeradorMapas:
    """Fila de recortes: um por vez, numa thread. O recorte usa Osmosis + o
    mapsforge-map-writer (Java) sobre o .osm.pbf da regiao, tudo dentro da
    pasta de mapas:
        waspfiber-mapas/fonte/<regiao>.osm.pbf
        waspfiber-mapas/ferramentas/{jdk*/, osmosis-*/, mapsforge-map-writer-*.jar}
        waspfiber-mapas/municipios/<id>.map       (o resultado)
    `executar` pode ser trocado (testes)."""

    MARGEM = 0.01        # graus (~1 km) em volta do municipio

    def __init__(self, pasta_mapas, executar=None):
        self.pasta = pasta_mapas
        self.executar = executar or self._executar_java
        self.de_verdade = executar is None       # o recorte com Java (nao o dos testes)
        self.fila = []
        self.erros = {}
        self.trava = threading.Lock()
        self.evento = threading.Event()
        threading.Thread(target=self._laco, daemon=True).start()

    # ------- ferramentas -------
    def _achar(self, padrao):
        import glob
        achados = sorted(glob.glob(os.path.join(self.pasta, padrao)))
        return achados[-1] if achados else None

    def _ferramentas(self):
        pbf = self._achar("fonte/*.osm.pbf")
        osmosis = self._achar("ferramentas/osmosis-*/lib")
        escritor = self._achar("ferramentas/mapsforge-map-writer-*.jar")
        java = self._achar("ferramentas/jdk*/bin/java")
        if not java:
            import shutil
            java = shutil.which("java")
        return (pbf, osmosis, escritor, java) if all((pbf, osmosis, escritor, java)) else None

    def disponivel(self):
        return not self.de_verdade or self._ferramentas() is not None

    # ------- fila -------
    def pedir(self, mapa_id, bbox, destino):
        with self.trava:
            if any(i == mapa_id for i, _, _ in self.fila):
                return
            self.erros.pop(mapa_id, None)
            self.fila.append((mapa_id, bbox, destino))
        self.evento.set()

    def _laco(self):
        while True:
            self.evento.wait()
            with self.trava:
                if not self.fila:
                    self.evento.clear()
                    continue
                mapa_id, bbox, destino = self.fila[0]
            parte = destino + ".parte"
            try:
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                sul, oeste, norte, leste = bbox
                m = self.MARGEM
                t = time.time()
                self.executar((sul - m, oeste - m, norte + m, leste + m), parte)
                os.replace(parte, destino)
                print("mapa %s pronto em %ds" % (mapa_id, time.time() - t), flush=True)
            except Exception as erro:
                self.erros[mapa_id] = str(erro)[:300] or "falhou"
                print("mapa %s falhou: %s" % (mapa_id, erro), flush=True)
                try:
                    os.remove(parte)
                except OSError:
                    pass
            with self.trava:
                self.fila.pop(0)

    def _executar_java(self, bbox, saida):
        import subprocess
        ferr = self._ferramentas()
        if not ferr:
            raise RuntimeError("Gerador de mapas nao instalado no servidor.")
        pbf, osmosis, escritor, java = ferr
        tmp = os.path.join(self.pasta, "tmp")
        os.makedirs(tmp, exist_ok=True)
        sul, oeste, norte, leste = bbox
        cmd = [java, "-Xmx2g", "-Djava.io.tmpdir=" + tmp,
               "-cp", os.path.join(osmosis, "*") + os.pathsep + escritor,
               "org.openstreetmap.osmosis.core.Osmosis",
               "--read-pbf-fast", "file=" + pbf, "workers=2",
               "--bounding-box", "top=%.5f" % norte, "left=%.5f" % oeste,
               "bottom=%.5f" % sul, "right=%.5f" % leste, "completeWays=yes",
               "--mapfile-writer", "file=" + saida, "type=ram", "threads=2",
               "comment=WaspFiber - dados (c) colaboradores do OpenStreetMap (ODbL)"]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=3600, cwd=tmp)
        if r.returncode != 0 or not os.path.isfile(saida):
            raise RuntimeError("Osmosis saiu com %d: %s" % (
                r.returncode, r.stdout.decode("utf-8", "replace")[-300:]))


class Armazem:
    """Tudo o que o servidor guarda. Uma trava por armazem: as gravacoes sao
    rapidas e assim duas pessoas salvando ao mesmo tempo nunca se misturam."""

    def __init__(self, pasta, pasta_mapas=None):
        self.pasta = os.path.abspath(os.path.expanduser(pasta))
        # B0.49: mapas offline (centenas de MB) ficam fora dos dados - e dos backups
        self.pasta_mapas = os.path.abspath(os.path.expanduser(
            pasta_mapas or os.path.join(os.path.dirname(self.pasta), "waspfiber-mapas")))
        os.makedirs(os.path.join(self.pasta, "empresas"), exist_ok=True)
        # trava geral: contas, logins, sessoes e dispositivos (rapido: o PBKDF2
        # fica fora). B1.4: os dados de cada empresa (cidades, tracados,
        # diagramas, fotos) tem a trava da empresa - uma empresa salvando um
        # diagrama grande nao segura as outras.
        self.trava = threading.RLock()
        self._travas_empresa = {}
        self._trava_das_travas = threading.Lock()
        self._sha_mapas = {}         # B1.4: caminho -> (tamanho, mtime_ns, sha256)
        self._sha_calculando = set()
        self.gerador = None          # B0.50: GeradorMapas (recorta o mapa de cada cidade)
        self.sessoes = self._carregar_sessoes()
        self.erros_login = {}        # (grupo, empresa, login[, dispositivo]) -> [instantes]
        self._tentando = {}          # B1.9: mesma chave -> tentativas conferindo a senha agora
        self._podado_em = 0.0
        # sha256(token de dispositivo) -> {empresa, login, usado}
        self.dispositivos = _ler_obj(os.path.join(self.pasta, "dispositivos.json"))
        self.correio = Correio(None)     # B1.3: desligado ate criar_servidor configurar
        self._cache_usuarios = {}    # B1.9: empresa -> (mtime_ns, tamanho, usuarios) (so leitura)
        self._trava_auditoria = threading.Lock()
        self._trava_imagens = threading.Lock()
        self._uso_imagens = {}       # B1.9: empresa -> bytes das imagens (cota)
        self._envios_imagem = {}     # B1.9: (empresa, login) -> instantes dos envios

    def _carregar_sessoes(self):
        """B1.9: sessoes.json guarda so o sha256 do token (ia em texto puro, e
        no backup). Arquivo antigo: troca cada token pelo hash ao ligar - quem
        estava logado continua logado."""
        caminho = os.path.join(self.pasta, "sessoes.json")
        brutas = _ler_obj(caminho)
        sessoes, migrou = {}, False
        for chave, s in brutas.items():
            if not isinstance(s, dict):
                migrou = True
                continue
            if re.fullmatch(r"[0-9a-f]{64}", chave):
                sessoes[chave] = s
            else:                    # token em texto puro (ate a B1.8)
                sessoes[_hash_token(chave)] = s
                migrou = True
        if migrou:
            _gravar_json(caminho, sessoes)
        return sessoes

    # ---------------- auditoria (B1.9) ----------------
    def auditar(self, empresa_id, usuario, acao, alvo, **extra):
        """Uma linha JSON em <dados>/auditoria.log por acao que apaga, renomeia,
        forca ou (des)ativa. Falha ao gravar nao impede a acao."""
        linha = dict(extra, quando=time.strftime("%Y-%m-%d %H:%M:%S"), empresa=empresa_id,
                     usuario=usuario, acao=acao, alvo=alvo)
        try:
            with self._trava_auditoria:
                with open(os.path.join(self.pasta, "auditoria.log"), "a", encoding="utf-8") as fp:
                    fp.write(json.dumps(linha, ensure_ascii=True, sort_keys=True) + "\n")
        except (OSError, ValueError) as erro:
            print("auditoria falhou: %s" % erro, flush=True)

    # ---------------- mapas offline (B0.49) ----------------
    def listar_mapas(self):
        """[{id, titulo, bytes, versao}] dos .map da pasta de mapas. Titulo e
        descricao opcionais em mapas.json: {"nordeste": {"titulo": "Nordeste"}}."""
        extra = _ler_json(os.path.join(self.pasta_mapas, "mapas.json"), {}) or {}
        itens = []
        for nome in sorted(os.listdir(self.pasta_mapas)) if os.path.isdir(self.pasta_mapas) else []:
            if not nome.endswith(".map") or not re.fullmatch(r"[a-z0-9-]+\.map", nome):
                continue
            mid = nome[:-4]
            st = os.stat(os.path.join(self.pasta_mapas, nome))
            info = extra.get(mid) or {}
            item = {"id": mid, "titulo": info.get("titulo") or mid.replace("-", " ").title(),
                    "descricao": info.get("descricao", ""), "bytes": st.st_size,
                    "versao": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))}
            sha = self._sha_do_mapa(os.path.join(self.pasta_mapas, nome), st)
            if sha:
                item["sha256"] = sha     # B1.4: o celular confere o arquivo baixado
            itens.append(item)
        return itens

    def _sha_do_mapa(self, caminho, st):
        """SHA-256 do mapa (centenas de MB): calculado uma vez em segundo plano
        e guardado em <mapa>.sha256. "" enquanto nao fica pronto."""
        chave = (st.st_size, st.st_mtime_ns)
        guardado = self._sha_mapas.get(caminho)
        if guardado and guardado[:2] == chave:
            return guardado[2]
        marca = _ler_json(caminho + ".sha256", None)
        if (isinstance(marca, dict) and marca.get("tamanho") == st.st_size
                and marca.get("mtime_ns") == st.st_mtime_ns
                and re.fullmatch(r"[0-9a-f]{64}", str(marca.get("sha256", "")))):
            self._sha_mapas[caminho] = chave + (marca["sha256"],)
            return marca["sha256"]
        with self._trava_das_travas:
            if caminho in self._sha_calculando:
                return ""
            self._sha_calculando.add(caminho)

        def _calcular():
            try:
                h = hashlib.sha256()
                with open(caminho, "rb") as arq:
                    for bloco in iter(lambda: arq.read(1 << 20), b""):
                        h.update(bloco)
                depois = os.stat(caminho)
                if (depois.st_size, depois.st_mtime_ns) != chave:
                    return               # trocaram o arquivo no meio: calcula na proxima
                self._sha_mapas[caminho] = chave + (h.hexdigest(),)
                try:
                    _gravar_json(caminho + ".sha256", {"tamanho": st.st_size,
                                                       "mtime_ns": st.st_mtime_ns,
                                                       "sha256": h.hexdigest()})
                except OSError:
                    pass                 # pasta so de leitura: fica so na memoria
            except OSError:
                pass
            finally:
                with self._trava_das_travas:
                    self._sha_calculando.discard(caminho)
        threading.Thread(target=_calcular, daemon=True).start()
        return ""

    def caminho_mapa(self, mapa_id):
        if not re.fullmatch(r"[a-z0-9-]{1,60}", mapa_id or ""):
            raise ErroApi(404, "Mapa nao encontrado.")
        caminho = os.path.join(self.pasta_mapas, mapa_id + ".map")
        if not os.path.isfile(caminho):
            raise ErroApi(404, "Mapa nao encontrado.")
        return caminho

    # ---------------- mapa de cada cidade (B0.50) ----------------
    def mapa_da_cidade(self, nome, uf):
        """Id do mapa recortado do municipio ("pb-campina-grande") ou "" se o
        nome/UF nao e um municipio da tabela."""
        mun = municipio(nome, uf)
        return mun["id"] if mun else ""

    def caminho_mapa_cidade(self, mapa_id):
        return os.path.join(self.pasta_mapas, "municipios", mapa_id + ".map")

    def estado_mapa(self, mapa_id):
        """{estado: pronto|gerando|erro|sem_area|sem_gerador, bytes, versao}"""
        if not mapa_id:
            return {"estado": "sem_area"}
        caminho = self.caminho_mapa_cidade(mapa_id)
        if os.path.isfile(caminho):
            st = os.stat(caminho)
            return {"estado": "pronto", "id": mapa_id, "bytes": st.st_size,
                    "versao": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))}
        g = self.gerador
        if g and mapa_id in g.erros:
            return {"estado": "erro", "id": mapa_id, "erro": g.erros[mapa_id]}
        if g and g.disponivel():
            return {"estado": "gerando", "id": mapa_id}
        return {"estado": "sem_gerador", "id": mapa_id}

    def pedir_mapa(self, mapa_id):
        if mapa_id and self.gerador and self.gerador.disponivel() and not os.path.isfile(self.caminho_mapa_cidade(mapa_id)):
            mun = MUNICIPIOS_POR_ID().get(mapa_id)
            if mun:
                self.gerador.pedir(mapa_id, mun["bbox"], self.caminho_mapa_cidade(mapa_id))

    def pedir_mapas_faltando(self):
        """Ao ligar: toda cidade sem o mapa pronto entra na fila."""
        for eid, _ in self._empresas():
            for c in self.listar_cidades(eid):
                self.pedir_mapa(c.get("mapa_id", ""))

    # ---------------- empresas e usuarios ----------------
    def _p_empresa(self, empresa):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", empresa or ""):
            raise ErroApi(404, "Empresa nao encontrada.")
        return os.path.join(self.pasta, "empresas", empresa)

    def criar_empresa(self, empresa_id, nome):
        empresa_id = slug(empresa_id)
        if not empresa_id:
            raise ValueError("Id da empresa invalido.")
        p = self._p_empresa(empresa_id)
        if os.path.exists(os.path.join(p, "empresa.json")):
            raise ValueError("A empresa '%s' ja existe." % empresa_id)
        _gravar_json(os.path.join(p, "empresa.json"),
                     {"id": empresa_id, "nome": nome, "criada_em": time.strftime("%Y-%m-%d %H:%M:%S")})
        _gravar_json(os.path.join(p, "usuarios.json"), {})
        os.makedirs(os.path.join(p, "cidades"), exist_ok=True)
        return empresa_id

    def empresa(self, empresa_id):
        dados = _ler_json(os.path.join(self._p_empresa(empresa_id), "empresa.json"))
        if not dados or not isinstance(dados, dict):
            raise ErroApi(404, "Empresa nao encontrada.")
        return dados

    # ---------------- dominio de e-mail da empresa (B0.41) ----------------
    def _empresas(self):
        base = os.path.join(self.pasta, "empresas")
        for eid in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            dados = _ler_json(os.path.join(base, eid, "empresa.json"))
            if dados and isinstance(dados, dict):    # B1.9: com defeito fica de fora
                yield eid, dados

    def definir_dominio(self, empresa_id, dominio):
        """O e-mail @dominio identifica a empresa no login e no 'criar conta'."""
        dominio = (dominio or "").strip().lower().lstrip("@")
        if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", dominio):
            raise ValueError("Dominio invalido: %s" % dominio)
        with self.trava:
            for eid, dados in self._empresas():
                if eid != empresa_id and dominio in (dados.get("dominios") or []):
                    raise ValueError("O dominio %s ja e da empresa '%s'." % (dominio, eid))
            dados = self.empresa(empresa_id)
            dados["dominios"] = sorted(set((dados.get("dominios") or []) + [dominio]))
            _gravar_json(os.path.join(self._p_empresa(empresa_id), "empresa.json"), dados)
        return dados["dominios"]

    def empresa_do_email(self, email):
        """(empresa_id, dados) pelo dominio do e-mail, ou (None, None)."""
        email = (email or "").strip().lower()
        if "@" not in email:
            return None, None
        dominio = email.rsplit("@", 1)[1]
        for eid, dados in self._empresas():
            if dominio in (dados.get("dominios") or []):
                return eid, dados
        return None, None

    # ---------------- usuarios ----------------
    def _p_usuarios(self, empresa_id):
        return os.path.join(self._p_empresa(empresa_id), "usuarios.json")

    def _usuarios(self, empresa_id):
        """Contas da empresa. B1.9: arquivo com defeito e 500 - nunca {}: quem
        gravasse depois de ler {} apagaria todas as contas da empresa."""
        caminho = self._p_usuarios(empresa_id)
        try:
            with open(caminho, encoding="utf-8") as fp:
                dados = json.load(fp)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            dados = None
        if not isinstance(dados, dict):
            print("usuarios.json com defeito: %s" % caminho, flush=True)
            raise ErroApi(500, MSG_USUARIOS_DEFEITO)
        return dados

    def _usuarios_rapido(self, empresa_id):
        """B1.9: as contas para conferir cada pedido (sessao): le o arquivo so
        quando ele muda. SO LEITURA - quem altera usa _usuarios()."""
        caminho = self._p_usuarios(empresa_id)
        try:
            st = os.stat(caminho)
        except OSError:
            return {}
        chave = (st.st_mtime_ns, st.st_size)
        guardado = self._cache_usuarios.get(empresa_id)
        if guardado and guardado[0] == chave:
            return guardado[1]
        usuarios = self._usuarios(empresa_id)
        self._cache_usuarios[empresa_id] = (chave, usuarios)
        return usuarios

    def _gravar_usuarios(self, empresa_id, usuarios):
        """Chamar com a trava geral."""
        self._cache_usuarios.pop(empresa_id, None)
        _gravar_json(self._p_usuarios(empresa_id), usuarios)
        self._cache_usuarios.pop(empresa_id, None)

    def definir_usuario(self, empresa_id, login, nome, senha, papel="usuario", status="ativo",
                        _hash=None, _extra=None):
        self.empresa(empresa_id)
        login = (login or "").strip().lower()
        if not RE_LOGIN.fullmatch(login):
            raise ValueError("Login invalido (use o e-mail, ou letras, numeros, ponto, - ou _).")
        if len(senha or "") < 8:
            raise ValueError("A senha precisa ter pelo menos 8 caracteres.")
        sal, h = _hash or hash_senha(senha)      # PBKDF2 fora da trava (~0,2 s)
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            ja_tinha = login in usuarios
            usuarios[login] = {"nome": nome or login, "sal": sal, "hash": h, "papel": papel,
                               "status": status, "criado_em": time.strftime("%Y-%m-%d %H:%M:%S")}
            usuarios[login].update(_extra or {})
            self._gravar_usuarios(empresa_id, usuarios)
            if ja_tinha:
                self._esquecer_acessos(empresa_id, login)

    def _esquecer_acessos(self, empresa_id, login):
        """Senha nova: derruba as sessoes e os dispositivos lembrados da conta.
        Chamar com a trava."""
        sessoes = [t for t, s in self.sessoes.items()
                   if s.get("empresa") == empresa_id and s.get("usuario") == login]
        for t in sessoes:
            del self.sessoes[t]
        if sessoes:
            _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
        disp = [h for h, d in self.dispositivos.items()
                if d.get("empresa") == empresa_id and d.get("login") == login]
        for h in disp:
            del self.dispositivos[h]
        if disp:
            _gravar_json(os.path.join(self.pasta, "dispositivos.json"), self.dispositivos)

    def trava_empresa(self, empresa_id):
        """B1.4: RLock dos dados da empresa. Nunca pegar a trava geral dentro
        dela (a ordem e sempre: geral -> empresa, ou so uma das duas)."""
        with self._trava_das_travas:
            trava = self._travas_empresa.get(empresa_id)
            if trava is None:
                trava = self._travas_empresa[empresa_id] = threading.RLock()
            return trava

    def renomear_usuario(self, empresa_id, antigo, novo):
        """Troca o login (ex.: 'tulio' -> 'tulio@empresa.com.br'), mantendo a senha.
        B1.9: confere o login novo e leva junto as sessoes, os dispositivos e
        as cidades em que a pessoa e tecnica."""
        antigo, novo = (antigo or "").strip().lower(), (novo or "").strip().lower()
        if not RE_LOGIN.fullmatch(novo):
            raise ValueError("Login novo invalido (use o e-mail, ou letras, numeros, ponto, - ou _).")
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            if antigo not in usuarios:
                raise ValueError("Usuario '%s' nao existe." % antigo)
            if novo in usuarios:
                raise ValueError("Ja existe o usuario '%s'." % novo)
            usuarios[novo] = usuarios.pop(antigo)
            self._gravar_usuarios(empresa_id, usuarios)
            mudou = False
            for s in self.sessoes.values():
                if s.get("empresa") == empresa_id and s.get("usuario") == antigo:
                    s["usuario"], mudou = novo, True
            if mudou:
                _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
            mudou = False
            for d in self.dispositivos.values():
                if d.get("empresa") == empresa_id and d.get("login") == antigo:
                    d["login"], mudou = novo, True
            if mudou:
                _gravar_json(os.path.join(self.pasta, "dispositivos.json"), self.dispositivos)
            for k in [k for k in self.erros_login if k[1:3] == (empresa_id, antigo)]:
                del self.erros_login[k]
            with self.trava_empresa(empresa_id):         # ordem: geral -> empresa
                base = os.path.join(self._p_empresa(empresa_id), "cidades")
                for cid in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                    cam = os.path.join(base, cid, "cidade.json")
                    dados = _ler_obj(cam)
                    tec = dados.get("tecnicos")
                    if isinstance(tec, list) and antigo in tec:
                        dados["tecnicos"] = [novo if t == antigo else t for t in tec]
                        _gravar_json(cam, dados)
        self.auditar(empresa_id, "(linha de comando)", "renomear_usuario", antigo, novo=novo)

    def definir_status_usuario(self, empresa_id, login, ativo, quem="(linha de comando)",
                               papel_quem=None):
        """B1.9: desativar tira o acesso NA HORA (as sessoes e os dispositivos
        da conta sao apagados e sessao() confere o status a cada pedido).
        papel_quem: o papel de quem pede pela API (None = linha de comando)."""
        login = (login or "").strip().lower()
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            conta = usuarios.get(login)
            if conta is None:
                raise ErroApi(404, "Usuário não encontrado.")
            if papel_quem is not None:               # pela API (gestor)
                if login == quem:
                    raise ErroApi(400, "Você não pode desativar ou ativar a sua própria conta.")
                if conta.get("papel") == "admin" and papel_quem != "admin":
                    raise ErroApi(403, "Só o administrador mexe na conta de outro administrador.")
                if ativo and conta.get("status", "ativo") not in ("inativo", "ativo"):
                    raise ErroApi(409, "Esta conta é um pedido de acesso: aprove pelos pedidos.")
            conta["status"] = "ativo" if ativo else "inativo"
            if ativo:
                conta.pop("confirmar_hash", None)
                conta.pop("confirmar_ate", None)
            conta["status_por"] = quem
            conta["status_em"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self._gravar_usuarios(empresa_id, usuarios)
            if not ativo:
                self._esquecer_acessos(empresa_id, login)
        self.auditar(empresa_id, quem, "ativar_usuario" if ativo else "desativar_usuario", login)
        return {"ok": True, "login": login, "status": conta["status"]}

    def definir_papel_usuario(self, empresa_id, login, papel, quem):
        """B1.14: administrador ou gestor define o nivel de alguem da equipe. Vale na
        hora: sessao() usa o papel de agora. Administrador so pela linha de comando."""
        login = (login or "").strip().lower()
        if papel not in PAPEIS_LIBERAR:
            raise ErroApi(400, "Escolha gestor ou técnico.")
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            conta = usuarios.get(login)
            # quem perdeu o nivel enquanto este pedido esperava a trava nao muda mais ninguem
            if not eh_gestor((usuarios.get(quem) or {}).get("papel")):
                raise ErroApi(403, "Só administradores e gestores definem o nível das contas.")
            if conta is None:
                raise ErroApi(404, "Usuário não encontrado.")
            if login == quem:
                raise ErroApi(400, "Você não pode mudar o seu próprio nível.")
            if conta.get("papel") == "admin":
                raise ErroApi(403, "O nível do administrador não muda por aqui.")
            if conta.get("status", "ativo") != "ativo":
                raise ErroApi(409, "Esta conta não está ativa.")
            antes = conta.get("papel", "usuario")
            conta["papel"] = papel
            if papel != antes:
                self._gravar_usuarios(empresa_id, usuarios)
        if papel != antes:
            self.auditar(empresa_id, quem, "papel_" + papel, login)
        return {"ok": True, "login": login, "papel": papel}

    def _confirmar_por_email(self):
        """B1.9: o Criar conta confirma o e-mail (ligado e com SMTP configurado)."""
        return EXIGIR_CONFIRMAR_EMAIL and self.correio.config() is not None

    def _msg_login(self):
        return MSG_LOGIN_CONFIRMAR if self._confirmar_por_email() else MSG_LOGIN

    def criar_conta(self, nome, email, senha):
        """'Criar conta' do programa: so com e-mail do dominio de uma empresa.
        B1.9: com o SMTP configurado, a conta nasce PENDENTE e o link enviado
        ao e-mail e a unica aprovacao (confirmou, ja entra como tecnico). Sem o
        SMTP, fica pendente para o gestor aprovar no programa."""
        nome, email = (nome or "").strip(), (email or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+", email):
            raise ErroApi(400, "E-mail invalido.")
        if len(nome) < 2:
            raise ErroApi(400, "Informe o seu nome.")
        if len(senha or "") < 8:
            raise ErroApi(400, "A senha precisa ter pelo menos 8 caracteres.")
        empresa_id, empresa = self.empresa_do_email(email)
        if not empresa_id:
            raise ErroApi(400, "O dominio @%s nao e de nenhuma empresa cadastrada no WaspFiber. "
                               "Use o e-mail da empresa." % email.rsplit("@", 1)[1])
        # PBKDF2 sempre e sempre fora da trava: e-mail novo ou que ja tem conta
        # levam o mesmo tempo e o servidor nao para enquanto isso
        sal_hash = hash_senha(senha)
        confirmar = self._confirmar_por_email()      # B1.3/B1.6/B1.9
        aviso = None
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            agora = time.time()
            vencidos = [login for login, u in usuarios.items() if EXIGIR_CONFIRMAR_EMAIL
                        and u.get("status") == "pendente"
                        and u.get("confirmar_hash") and u.get("confirmar_ate", 0) < agora]
            if vencidos:                 # link nao confirmado em 48 h: o pedido some
                for login in vencidos:
                    del usuarios[login]
                self._gravar_usuarios(empresa_id, usuarios)
            # o limite vem ANTES de olhar se o e-mail existe: senao o 429 so
            # aparece pra e-mail novo e revela quem ja tem conta
            if len([u for u in usuarios.values() if u.get("status") == "pendente"]) >= 50:
                raise ErroApi(429, "Muitos pedidos de acesso aguardando aprovacao nessa empresa.")
            conta = usuarios.get(email)
            if not confirmar:
                if conta is None:
                    # e-mail que ja tem conta: mesma resposta de um pedido novo (nao
                    # revela quem tem conta) e a conta que existe fica como esta
                    self.definir_usuario(empresa_id, email, nome, senha, "usuario", "pendente",
                                         _hash=sal_hash)
            elif self.correio.pode_enviar(email):
                if conta is None or conta.get("confirmar_hash"):
                    # pedido novo, ou um que ainda nao foi confirmado (o link antigo
                    # deixa de valer: quem tem a caixa de e-mail decide)
                    token = secrets.token_urlsafe(32)
                    self.definir_usuario(empresa_id, email, nome, senha, "tecnico", "pendente",
                                         _hash=sal_hash, _extra={
                                             "confirmar_hash": _hash_token(token),
                                             "confirmar_ate": agora + CONFIRMAR_VALIDADE_S})
                    aviso = ("confirmar", token)
                else:
                    # ja tem conta (ou pedido confirmado): nada muda, so avisa o dono
                    aviso = ("ja_tem", conta.get("status"))
        resposta = {"empresa_nome": empresa["nome"], "status": "pendente"}
        if confirmar:
            if aviso:
                self._mandar_aviso(email, empresa["nome"], *aviso)
            resposta["confirmar_email"] = True
            resposta["mensagem"] = ("Enviamos um link para %s. Abra o e-mail e confirme com a senha que você escolheu: depois "
                                    "disso já pode entrar no WaspFiber com o seu e-mail e a senha."
                                    % email)
            # programas antigos (B1.2/M1.2) so mostram o nome da empresa na
            # mensagem "Pedido enviado para a ...": o aviso vai junto
            resposta["empresa_nome"] = ("%s (confirme o link enviado ao seu e-mail; depois já "
                                        "pode entrar)" % empresa["nome"])
        return resposta

    def _mandar_aviso(self, email_, empresa_nome, tipo, valor):
        if tipo == "confirmar":
            link = "%s/confirmar?t=%s" % (self.correio.config()["url_publica"].rstrip("/"), valor)
            self.correio.enviar(email_, "Confirme seu e-mail no WaspFiber", (
                "Olá,\n\n"
                "Recebemos um pedido de acesso ao WaspFiber da %s com este e-mail.\n"
                "Para confirmar que o e-mail é seu, abra o link abaixo e digite a "
                "senha que você escolheu ao criar a conta (vale por 48 horas):\n\n%s\n\n"
                "Confirmado, a sua conta fica liberada na hora: é só entrar no WaspFiber "
                "com o seu e-mail e a senha.\n\n"
                "Se não foi você, ignore esta mensagem: sem a confirmação o pedido não vale.\n"
                % (empresa_nome, link)))
        else:
            situacao = {"pendente": " e ela ainda aguarda a aprovação do administrador",
                        "inativo": ", que está desativada"}.get(valor, "")
            self.correio.enviar(email_, "Pedido de acesso ao WaspFiber", (
                "Olá,\n\n"
                "Alguém pediu acesso ao WaspFiber da %s com este e-mail, mas ele já tem "
                "uma conta%s. Nada foi alterado.\n\n"
                "Se foi você e esqueceu a senha, fale com o administrador da empresa. "
                "Se não foi você, pode ignorar esta mensagem.\n" % (empresa_nome, situacao)))

    def _conta_do_link(self, h):
        """(sal, hash da senha) do pedido deste link, ou None."""
        with self.trava:
            for empresa_id, _ in self._empresas():
                try:
                    usuarios = self._usuarios(empresa_id)
                except ErroApi:
                    continue
                for u in usuarios.values():
                    if u.get("confirmar_hash") and hmac.compare_digest(u["confirmar_hash"], h):
                        return None if u.get("confirmar_ate", 0) < time.time() else (u["sal"], u["hash"])
        return None

    def confirmar_email(self, token, senha):
        """B1.3: o link do e-mail. Devolve o nome da empresa, None se o link nao
        vale (errado, usado ou vencido) ou False se a senha nao e a do pedido.
        B1.9: confirmar e a aprovacao - a conta fica ativa (tecnico) na hora.
        B1.13: pede a senha: outra pessoa pode ter pedido a conta com este e-mail
        (e a senha dela), e quem abre o link nao teria como saber."""
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            return None
        h = _hash_token(token)
        pedido = self._conta_do_link(h)
        if pedido is None:
            return None
        if not hmac.compare_digest(hash_senha(senha or "", pedido[0])[1], pedido[1]):   # fora da trava
            time.sleep(1.0)
            return False
        with self.trava:
            for empresa_id, dados in self._empresas():
                try:
                    usuarios = self._usuarios(empresa_id)
                except ErroApi:          # arquivo com defeito: nao trava as outras empresas
                    continue
                for login, u in usuarios.items():
                    if u.get("confirmar_hash") and hmac.compare_digest(u["confirmar_hash"], h):
                        if u.get("confirmar_ate", 0) < time.time() or u.get("hash") != pedido[1]:
                            return None
                        del u["confirmar_hash"]
                        u.pop("confirmar_ate", None)
                        u["email_confirmado_em"] = time.strftime("%Y-%m-%d %H:%M:%S")
                        if u.get("status") == "pendente":
                            u["status"] = "ativo"
                            if u.get("papel") not in PAPEIS_LIBERAR:
                                u["papel"] = "tecnico"
                        self._gravar_usuarios(empresa_id, usuarios)
                        return dados.get("nome", empresa_id)
        return None

    def pedidos(self, empresa_id):
        return sorted(({"email": login, "nome": u.get("nome", ""), "criado_em": u.get("criado_em", "")}
                       for login, u in self._usuarios(empresa_id).items()
                       # B1.3: pedido com o e-mail ainda nao confirmado nao aparece
                       if u.get("status") == "pendente"
                       and not (EXIGIR_CONFIRMAR_EMAIL and u.get("confirmar_hash"))),
                      key=lambda p: p["criado_em"])

    def decidir_pedido(self, empresa_id, email, aprovar, papel="tecnico"):
        email = (email or "").strip().lower()
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            conta = usuarios.get(email)
            if not conta or conta.get("status") != "pendente" \
                    or (EXIGIR_CONFIRMAR_EMAIL and conta.get("confirmar_hash")):
                raise ErroApi(404, "Pedido de acesso nao encontrado.")
            if aprovar:
                if papel not in PAPEIS_LIBERAR:
                    raise ErroApi(400, "Libere como gestor ou como tecnico.")
                conta["status"] = "ativo"
                conta["papel"] = papel
                conta.pop("confirmar_hash", None)     # B1.6: link antigo nao vale mais
                conta.pop("confirmar_ate", None)
            else:
                del usuarios[email]
            self._gravar_usuarios(empresa_id, usuarios)
        return {"ok": True}

    def entrar_email(self, email, senha, dispositivo=None):
        empresa_id, _ = self.empresa_do_email(email)
        if not empresa_id:
            # os dominios ja sao publicos (/api/empresas): aqui basta esperar o
            # mesmo tempo, sem gastar CPU com PBKDF2
            _esperar_como_hash()
            time.sleep(1.0)
            raise ErroApi(401, self._msg_login())
        return self.entrar(empresa_id, email, senha, dispositivo)

    def _podar_erros(self, agora):
        """B1.9: tira da memoria os erros de login velhos (logins inventados
        enchiam erros_login pra sempre). Chamar com a trava."""
        if agora - self._podado_em < 60 and len(self.erros_login) <= MAX_CHAVES_ERROS:
            return
        self._podado_em = agora
        validade = max(JANELA_ERROS_S, BLOQUEIO_S)
        for k in [k for k, v in self.erros_login.items()
                  if k not in self._tentando and (not v or agora - v[-1] > validade)]:
            del self.erros_login[k]
        if len(self.erros_login) > MAX_CHAVES_ERROS:     # ataque com muitos logins: os mais velhos saem
            velhos = sorted((v[-1] if v else 0, k) for k, v in self.erros_login.items()
                            if k not in self._tentando)
            for _, k in velhos[:len(self.erros_login) - MAX_CHAVES_ERROS]:
                del self.erros_login[k]

    def _bloqueado(self, chave):
        """Segundos que faltam pra liberar o login (0 = liberado). Chamar com a
        trava. B1.9: as tentativas ainda conferindo a senha (em paralelo) contam
        junto - a vaga e reservada antes do PBKDF2."""
        if not TRAVA_LOGIN:
            self.erros_login.pop(chave, None)
            return 0
        agora = time.time()
        self._podar_erros(agora)
        erros = [t for t in self.erros_login.get(chave, []) if agora - t < JANELA_ERROS_S]
        if erros:
            self.erros_login[chave] = erros[-MAX_ERROS_LOGIN:]
        else:
            self.erros_login.pop(chave, None)
        andamento = self._tentando.get(chave, 0)
        if len(erros) + andamento < MAX_ERROS_LOGIN:
            return 0
        if andamento:                # o limite esta nas tentativas conferindo agora
            return BLOQUEIO_S
        falta = BLOQUEIO_S - (agora - erros[-1])
        if falta > 0:
            return falta
        self.erros_login.pop(chave, None)    # passou o minuto: a conta de erros recomeca
        return 0

    def _fim_tentativa(self, chave, reservou, errou):
        """B1.9: devolve a vaga reservada; senha errada vira um erro (com a hora
        do FIM da conferencia: o bloqueio conta dali)."""
        with self.trava:
            if reservou:
                n = self._tentando.get(chave, 0) - 1
                if n > 0:
                    self._tentando[chave] = n
                else:
                    self._tentando.pop(chave, None)
            if errou is None:
                return
            if errou and TRAVA_LOGIN:
                self.erros_login.setdefault(chave, []).append(time.time())
            elif not errou:
                # so o balde desta tentativa: zerar o "anon" devolveria ao estranho
                # as tentativas que ele ja gastou
                self.erros_login.pop(chave, None)

    def _dispositivo_da_conta(self, dispositivo, empresa_id, login):
        """Hash do token de dispositivo, se ele e mesmo desta conta (senao None)."""
        if not isinstance(dispositivo, str) or not dispositivo:
            return None
        h = hashlib.sha256(dispositivo.encode("utf-8")).hexdigest()
        d = self.dispositivos.get(h)
        if d and d.get("empresa") == empresa_id and d.get("login") == login \
                and time.time() - d.get("usado", 0) < DIAS_DISPOSITIVO * 86400 \
                and d.get("marca") in (None, _marca_da_senha(self._usuarios_rapido(empresa_id).get(login))):
            return h
        return None

    def _lembrar_dispositivo(self, h_antigo, empresa_id, login):
        """Depois de entrar: renova o dispositivo (ou cria um). Devolve o token
        (None = continua o mesmo). Chamar com a trava."""
        agora = time.time()
        token = None
        if h_antigo is None:
            token = secrets.token_urlsafe(32)
            h_antigo = hashlib.sha256(token.encode("utf-8")).hexdigest()
        self.dispositivos[h_antigo] = {"empresa": empresa_id, "login": login, "usado": agora,
                                       "marca": _marca_da_senha(self._usuarios_rapido(empresa_id).get(login))}
        da_conta = sorted((d["usado"], h) for h, d in self.dispositivos.items()
                          if d.get("empresa") == empresa_id and d.get("login") == login)
        for _, h in da_conta[:-MAX_DISPOSITIVOS_CONTA]:
            del self.dispositivos[h]
        for h in [h for h, d in self.dispositivos.items()
                  if agora - d.get("usado", 0) > DIAS_DISPOSITIVO * 86400]:
            del self.dispositivos[h]
        _gravar_json(os.path.join(self.pasta, "dispositivos.json"), self.dispositivos)
        return token

    def entrar(self, empresa_id, login, senha, dispositivo=None):
        empresa_id = slug(empresa_id)
        login = (login or "").strip().lower()
        with self.trava:
            h_disp = self._dispositivo_da_conta(dispositivo, empresa_id, login)
            chave = ("disp", empresa_id, login, h_disp) if h_disp else ("anon", empresa_id, login)
            espera = self._bloqueado(chave)
            reservou = bool(TRAVA_LOGIN and not espera)
            if reservou:
                # B1.9: reserva a vaga ANTES de conferir a senha (na mesma trava
                # que conferiu o limite): pedidos em paralelo nunca passam dele
                self._tentando[chave] = self._tentando.get(chave, 0) + 1
        if espera:
            raise ErroApi(429, "Muitas tentativas com senha errada. Aguarde %s e tente de novo."
                          % _texto_espera(espera))
        errou, status = None, ""     # None = nem certo nem errado (erro do servidor)
        try:
            try:
                empresa = self.empresa(empresa_id)
            except ErroApi:
                empresa = None
            usuarios = self._usuarios(empresa_id) if empresa else {}
            conta = usuarios.get(login)
            if conta:
                _, h = hash_senha(senha or "", conta["sal"])
                ok = hmac.compare_digest(h, conta["hash"])
            else:
                _esperar_como_hash()     # o tempo da resposta nao revela quem tem conta
                ok = False
            status = conta.get("status", "ativo") if ok else ""
            errou = not (empresa and ok)
        finally:
            # pendente (senha certa) nao conta como erro: so devolve a vaga
            self._fim_tentativa(chave, reservou, errou if status != "pendente" else False)
        if errou or status == "pendente":
            # pendente responde IGUAL a senha errada (status, texto e tempo): senao
            # "criar conta + entrar" revela quais e-mails ja tinham conta
            time.sleep(1.0)          # freia tentativa de adivinhar senha
            raise ErroApi(401, self._msg_login() if "@" in login
                          else "Empresa, usuario ou senha incorretos.")
        if status != "ativo":
            # B1.9: conta desativada (so quem sabe a senha chega aqui)
            raise ErroApi(403, "Esta conta foi desativada. Fale com o gestor da empresa.")
        papel = conta.get("papel", "usuario")
        token = secrets.token_urlsafe(32)
        with self.trava:
            novo_disp = self._lembrar_dispositivo(h_disp, empresa_id, login)
            self._limpar_sessoes()
            # B1.9: no disco (e no backup) so o hash do token
            self.sessoes[_hash_token(token)] = {"empresa": empresa_id, "usuario": login, "papel": papel,
                                                "nome": conta["nome"], "marca": _marca_da_senha(conta),
                                                "expira": time.time() + DIAS_SESSAO * 86400}
            _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
        return {"token": token, "usuario": login, "nome": conta["nome"], "papel": papel,
                "empresa": empresa_id, "empresa_nome": empresa["nome"],
                "dispositivo": novo_disp or dispositivo}

    def sair(self, token):
        with self.trava:
            if self.sessoes.pop(_hash_token(token or ""), None) is not None:
                _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)

    def _limpar_sessoes(self):
        agora = time.time()
        for token in [t for t, s in self.sessoes.items() if s.get("expira", 0) < agora]:
            del self.sessoes[token]

    def sessao(self, token):
        """B1.9: confere a cada pedido se a conta ainda existe e esta ativa, e
        usa o papel/nome de agora (nao os guardados quando a pessoa entrou)."""
        h = _hash_token(token) if token else ""
        s = self.sessoes.get(h)
        if not s or s.get("expira", 0) < time.time():
            raise ErroApi(401, "Sessao expirada. Entre de novo.")
        conta = self._usuarios_rapido(s.get("empresa", "")).get(s.get("usuario", ""))
        if not isinstance(conta, dict) or conta.get("status", "ativo") != "ativo":
            with self.trava:         # acesso tirado: a sessao nao volta a valer depois
                if self.sessoes.pop(h, None) is not None:
                    _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
            raise ErroApi(401, "Seu acesso foi encerrado. Entre de novo ou fale com o gestor da empresa.")
        # B1.12: a senha trocada pela linha de comando (outro processo) tambem derruba
        marca = _marca_da_senha(conta)
        if s.setdefault("marca", marca) != marca:      # sessao de antes da B1.12: marca agora
            with self.trava:
                if self.sessoes.pop(h, None) is not None:
                    _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
            raise ErroApi(401, "A senha desta conta mudou. Entre de novo.")
        return dict(s, papel=conta.get("papel", "usuario"), nome=conta.get("nome") or s.get("nome", ""))

    # ---------------- cidades ----------------
    def _p_cidade(self, empresa_id, cidade_id):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", cidade_id or ""):
            raise ErroApi(404, "Cidade nao encontrada.")
        p = os.path.join(self._p_empresa(empresa_id), "cidades", cidade_id)
        if not os.path.isfile(os.path.join(p, "cidade.json")):
            raise ErroApi(404, "Cidade nao encontrada.")
        return p

    def listar_cidades(self, empresa_id):
        base = os.path.join(self._p_empresa(empresa_id), "cidades")
        cidades = []
        for cid in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            dados = _ler_json(os.path.join(base, cid, "cidade.json"))
            if not dados or not isinstance(dados, dict):
                # B1.9: cidade.json com defeito (ou que nao e objeto) fica de fora
                # - antes derrubava a lista inteira
                if dados is not None or os.path.isfile(os.path.join(base, cid, "cidade.json")):
                    print("cidade.json com defeito: %s/%s" % (empresa_id, cid), flush=True)
                continue
            pasta_d = os.path.join(base, cid, "diagramas")
            qtd = len([n for n in os.listdir(pasta_d) if n.endswith(EXTENSAO)]) \
                if os.path.isdir(pasta_d) else 0
            mapa_id = dados.get("mapa_id")
            if mapa_id is None:      # cidade de antes da B0.50
                mapa_id = self.mapa_da_cidade(dados.get("nome", ""), dados.get("uf", ""))
            mun = MUNICIPIOS_POR_ID().get(mapa_id) if mapa_id else None
            if dados.get("categoria") == "backbone":
                mapa_id = ""                 # backbone nao e municipio: sem mapa recortado
            cidades.append(dict(dados, id=cid, diagramas=qtd, mapa_id=mapa_id,
                                categoria=dados.get("categoria") or "cidade",
                                area=mun["bbox"] if mun else None,
                                tecnicos=dados.get("tecnicos") or [],
                                mapa=self.estado_mapa(mapa_id)))
        return sorted(cidades, key=lambda c: slug(c.get("titulo", c["id"])))

    def usuarios_ativos(self, empresa_id):
        return sorted(({"login": login, "nome": u.get("nome", login), "papel": u.get("papel", "usuario")}
                       for login, u in self._usuarios(empresa_id).items()
                       if u.get("status", "ativo") == "ativo"), key=lambda u: slug(u["nome"]))

    def _limpar_tecnicos(self, empresa_id, tecnicos):
        validos = {u["login"] for u in self.usuarios_ativos(empresa_id)}
        lista = []
        for t in tecnicos or []:
            t = str(t).strip().lower()
            if t not in validos:
                raise ErroApi(400, "Tecnico desconhecido: %s" % t)
            if t not in lista:
                lista.append(t)
        return lista

    def definir_tecnicos(self, empresa_id, cidade_id, tecnicos, por):
        """Quem vai documentar a cidade: o celular desses tecnicos baixa sozinho
        a cidade e o mapa dela e avisa com uma notificacao."""
        p = self._p_cidade(empresa_id, cidade_id)
        lista = self._limpar_tecnicos(empresa_id, tecnicos)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # de novo, na trava: pode ter sido excluida
            dados = _ler_obj(os.path.join(p, "cidade.json"))
            dados.update(tecnicos=lista, tecnicos_por=por,
                         tecnicos_em=time.strftime("%Y-%m-%d %H:%M:%S"))
            _gravar_json(os.path.join(p, "cidade.json"), dados)
        return next(c for c in self.listar_cidades(empresa_id) if c["id"] == cidade_id)

    def criar_cidade(self, empresa_id, nome, uf, por, tecnicos=None, categoria="cidade"):
        """B0.85: categoria "backbone" = trecho entre cidades (sem municipio, so o
        nome). Fica na mesma pasta 'cidades' mas aparece na aba Backbone."""
        categoria = categoria if categoria in CATEGORIAS else "cidade"
        nome, uf = (nome or "").strip(), (uf or "").strip().upper()
        if categoria == "backbone":
            uf = ""
        if not nome:
            raise ErroApi(400, "Informe o nome do backbone." if categoria == "backbone"
                          else "Informe o nome da cidade.")
        if uf and uf not in UFS:
            raise ErroApi(400, "UF invalida.")
        titulo = "%s - %s" % (nome, uf) if uf else nome
        base = slug(titulo)
        if not base:
            raise ErroApi(400, "Nome invalido.")
        if categoria == "backbone" and not base.startswith("backbone"):
            base = "backbone-" + base
        lista = self._limpar_tecnicos(empresa_id, tecnicos)
        mapa_id = self.mapa_da_cidade(nome, uf) if categoria == "cidade" else ""

        def com_sufixo(n):
            # o id inteiro (prefixo "backbone-" + sufixo "-N") cabe nos 60
            # caracteres que _p_cidade aceita - senao a cidade fica inacessivel
            suf = "" if n == 1 else "-%d" % n
            return base[:60 - len(suf)].rstrip("-") + suf
        with self.trava_empresa(empresa_id):
            self._titulo_livre(empresa_id, titulo, categoria=categoria)
            n = 1
            cid = com_sufixo(n)
            while os.path.exists(os.path.join(self._p_empresa(empresa_id), "cidades", cid)):
                n += 1
                cid = com_sufixo(n)
            p = os.path.join(self._p_empresa(empresa_id), "cidades", cid)
            dados = {"nome": nome, "uf": uf, "titulo": titulo, "criada_por": por,
                     "criada_em": time.strftime("%Y-%m-%d %H:%M:%S"),
                     "mapa_id": mapa_id, "tecnicos": lista, "categoria": categoria}
            _gravar_json(os.path.join(p, "cidade.json"), dados)
            os.makedirs(os.path.join(p, "diagramas"), exist_ok=True)
        if mapa_id:
            self.pedir_mapa(mapa_id)
        return dict(dados, id=cid, diagramas=0, mapa=self.estado_mapa(mapa_id))

    def _titulo_livre(self, empresa_id, titulo, menos=None, categoria="cidade"):
        for c in self.listar_cidades(empresa_id):
            if c["id"] != menos and c.get("categoria", "cidade") == categoria \
                    and slug(c.get("titulo", "")) == slug(titulo):
                raise ErroApi(409, "Ja existe %s \"%s\"." % (
                    "o backbone" if categoria == "backbone" else "a cidade", c.get("titulo", titulo)))

    def renomear_cidade(self, empresa_id, cidade_id, nome, uf, por):
        """Troca nome e UF (o id - a pasta - continua o mesmo)."""
        nome, uf = (nome or "").strip(), (uf or "").strip().upper()
        p = self._p_cidade(empresa_id, cidade_id)
        categoria = (_ler_obj(os.path.join(p, "cidade.json"))).get("categoria", "cidade")
        if categoria == "backbone":
            uf = ""
        if not nome:
            raise ErroApi(400, "Informe o nome.")
        if uf and uf not in UFS:
            raise ErroApi(400, "UF invalida.")
        titulo = "%s - %s" % (nome, uf) if uf else nome
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # de novo, na trava: pode ter sido excluida
            self._titulo_livre(empresa_id, titulo, menos=cidade_id, categoria=categoria)
            dados = _ler_obj(os.path.join(p, "cidade.json"))
            dados.update(nome=nome, uf=uf, titulo=titulo, renomeada_por=por,
                         renomeada_em=time.strftime("%Y-%m-%d %H:%M:%S"),
                         mapa_id=self.mapa_da_cidade(nome, uf) if categoria == "cidade" else "")
            _gravar_json(os.path.join(p, "cidade.json"), dados)
        if dados["mapa_id"]:
            self.pedir_mapa(dados["mapa_id"])
        return dict(dados, id=cidade_id, mapa=self.estado_mapa(dados["mapa_id"]))

    def excluir_cidade(self, empresa_id, cidade_id, por):
        """Nao apaga: move a pasta inteira pra lixeira da empresa."""
        p = self._p_cidade(empresa_id, cidade_id)
        lixeira = os.path.join(self._p_empresa(empresa_id), "lixeira")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # 2o pedido ao mesmo tempo: 404, nao 500
            dados = _ler_obj(os.path.join(p, "cidade.json"))
            dados.update(excluida_por=por, excluida_em=time.strftime("%Y-%m-%d %H:%M:%S"))
            _gravar_json(os.path.join(p, "cidade.json"), dados)
            os.makedirs(lixeira, exist_ok=True)
            os.replace(p, os.path.join(lixeira, _nome_unico(cidade_id)))
        return {"ok": True}

    # ---------------- tracados (B0.89) ----------------
    # Linhas importadas de KML/KMZ (traçado de cabo, rota): ficam na cidade,
    # aparecem no mapa (PC e celular) e voltam no exportar. Nao mexem nos diagramas.
    def _p_tracados(self, empresa_id, cidade_id):
        return os.path.join(self._p_cidade(empresa_id, cidade_id), "tracados.json")

    @staticmethod
    def _limpar_tracado(t, por, quando):
        if not isinstance(t, dict):
            raise ErroApi(400, "Traçado inválido.")
        pontos = []
        brutos = t.get("pontos")
        if not isinstance(brutos, list):
            raise ErroApi(400, "Traçado inválido: 'pontos' precisa ser uma lista.")
        descartados = 0
        for p in brutos:
            # so [lat, lon] (ou [lat, lon, altitude]) com numeros. Ponto ruim de
            # KML fica de fora (a importacao nao falha inteira por um ponto), mas
            # nunca e "consertado": antes "12" virava o ponto [1, 2]
            if not isinstance(p, (list, tuple)) or len(p) not in (2, 3) or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                    for v in p) or not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180):
                descartados += 1
                continue
            pontos.append([round(float(p[0]), 7), round(float(p[1]), 7)])
        if len(pontos) < 2:
            raise ErroApi(400, "Traçado precisa de pelo menos 2 pontos.")
        if len(pontos) > MAX_PONTOS_TRACADO:
            raise ErroApi(413, "Traçado com pontos demais (máximo %d)." % MAX_PONTOS_TRACADO)
        cor = _texto(t.get("cor"), "cor")
        return {"id": "t-" + secrets.token_hex(6),
                "nome": _texto(t.get("nome"), "nome").strip()[:120] or "Traçado",
                "cor": cor.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", cor) else "",
                "obs": _texto(t.get("obs"), "obs").replace("\r\n", "\n").strip()[:MAX_OBSERVACAO],
                "pasta": _texto(t.get("pasta"), "pasta").strip()[:120],
                "pontos": pontos, "por": por, "quando": quando, "_descartados": descartados}

    def tracados(self, empresa_id, cidade_id):
        dados = _ler_json(self._p_tracados(empresa_id, cidade_id), {}) or {}
        return [t for t in dados.get("tracados") or [] if isinstance(t, dict)]

    @staticmethod
    def _tracados_pra_gravar(caminho):
        lista = _ler_pra_gravar(caminho).get("tracados")
        return [t for t in lista if isinstance(t, dict)] if isinstance(lista, list) else []

    def adicionar_tracados(self, empresa_id, cidade_id, lista, por):
        if not isinstance(lista, list) or not lista:
            raise ErroApi(400, "Nenhum traçado.")
        quando = time.strftime("%Y-%m-%d %H:%M")
        novos = [self._limpar_tracado(t, por, quando) for t in lista]
        descartados = sum(t.pop("_descartados") for t in novos)
        caminho = self._p_tracados(empresa_id, cidade_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # na trava: pode ter sido excluida
            atuais = self._tracados_pra_gravar(caminho)
            if len(atuais) + len(novos) > MAX_TRACADOS:
                raise ErroApi(413, "Traçados demais nesta cidade (máximo %d)." % MAX_TRACADOS)
            todos = atuais + novos
            _gravar_json(caminho, {"tracados": todos})
        return {"tracados": todos, "adicionados": [t["id"] for t in novos],
                "pontos_descartados": descartados}

    def alterar_tracado(self, empresa_id, cidade_id, tracado_id, dados, por):
        caminho = self._p_tracados(empresa_id, cidade_id)
        for campo in ("nome", "cor", "obs"):
            _texto(dados.get(campo), campo)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # na trava: pode ter sido excluida
            todos = self._tracados_pra_gravar(caminho)
            t = next((t for t in todos if t.get("id") == tracado_id), None)
            if t is None:
                raise ErroApi(404, "Traçado não encontrado.")
            if "nome" in dados:
                t["nome"] = str(dados.get("nome") or "").strip()[:120] or t["nome"]
            if "cor" in dados:
                cor = str(dados.get("cor") or "")
                t["cor"] = cor.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", cor) else ""
            if "obs" in dados:
                t["obs"] = str(dados.get("obs") or "").replace("\r\n", "\n").strip()[:MAX_OBSERVACAO]
            if "pontos" in dados:    # B0.90: alterar o desenho do tracado no mapa
                novo = self._limpar_tracado({"pontos": dados.get("pontos")}, por, "")
                if novo["_descartados"]:     # desenho feito no mapa: ponto ruim e erro
                    raise ErroApi(400, "Traçado com ponto inválido.")
                t["pontos"] = novo["pontos"]
            t.update(por=por, quando=time.strftime("%Y-%m-%d %H:%M"))
            _gravar_json(caminho, {"tracados": todos})
        return {"tracados": todos}

    def remover_tracados(self, empresa_id, cidade_id, ids, por):
        """Nao some: vai pra tracados-lixeira.json da cidade."""
        ids = set(_textos(ids, "ids"))
        caminho = self._p_tracados(empresa_id, cidade_id)
        lixo = os.path.join(os.path.dirname(caminho), "tracados-lixeira.json")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # na trava: pode ter sido excluida
            todos = self._tracados_pra_gravar(caminho)
            sai = [dict(t, removido_por=por, removido_em=time.strftime("%Y-%m-%d %H:%M"))
                   for t in todos if t.get("id") in ids]
            if not sai:
                raise ErroApi(404, "Traçado não encontrado.")
            velhos = self._tracados_pra_gravar(lixo)
            _gravar_json(lixo, {"tracados": (velhos + sai)[-MAX_TRACADOS:]})
            todos = [t for t in todos if t.get("id") not in ids]
            _gravar_json(caminho, {"tracados": todos})
        return {"tracados": todos}

    # ---------------- diagramas ----------------
    def _p_diagrama(self, empresa_id, cidade_id, diagrama_id):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", diagrama_id or ""):
            raise ErroApi(404, "Diagrama nao encontrado.")
        return os.path.join(self._p_cidade(empresa_id, cidade_id), "diagramas",
                            diagrama_id + EXTENSAO)

    @staticmethod
    def _resumo(caminho, did):
        try:
            bruto = open(caminho, "rb").read()
        except OSError:              # B1.9: sumiu/sem permissao: fica de fora da lista
            return None
        item = {"id": did, "titulo": did, "tipo": "", "endereco": "", "equipamentos": 0,
                "fusoes": 0, "tem_coordenada": False, "modificado": os.path.getmtime(caminho),
                "versao": versao_de(bruto), "alterado_por": "", "erro": "", "imagens": [],
                "observacao": "", "observacao_por": "", "observacao_em": "", "poste": "",
                "versao_extra": Armazem._versao_extra(caminho)}
        try:
            dados = json.loads(bruto.decode("utf-8"))
            if not isinstance(dados, dict):
                raise ValueError("nao e objeto")
            local = dados.get("local") or {}
            meta = dados.get("_servidor") or {}
            if not isinstance(local, dict) or not isinstance(meta, dict):
                raise ValueError("local invalido")
            item.update(tipo=str(local.get("tipo") or ""),
                        titulo=str(local.get("nome") or "").strip() or did,
                        endereco=str(local.get("endereco") or ""),
                        tem_coordenada=False,
                        equipamentos=len(dados.get("equipamentos") or []),
                        fusoes=len(dados.get("fusoes") or []),
                        alterado_por=meta.get("alterado_por", ""),
                        # B1.8: CEO / CTO / Reserva Tecnica presa num poste (id do poste)
                        poste=str(local.get("poste") or "").strip()
                        if str(local.get("tipo") or "") in TIPOS_NO_POSTE else "")
            # B0.48: cabos ligados a outro local (pro mapa da cidade desenhar a rota)
            cabos = []
            for eq in dados.get("equipamentos") or []:
                enl = eq.get("enlace") if isinstance(eq, dict) else None
                if eq.get("tipo") == "CABO" and isinstance(enl, dict) and enl.get("diagrama"):
                    cabos.append({"id": eq.get("id"), "nome": eq.get("nome"),
                                  "fibras": eq.get("num_portas"), "enlace": enl})
            item["cabos"] = cabos
            # B0.87: fotos do local (ficam num arquivo ao lado, fora do diagrama)
            item["imagens"] = Armazem._ler_imagens_local(caminho)
            # B0.88: observacao do local (a do arquivo ao lado; senao a antiga, de dentro do diagrama)
            obs = Armazem._ler_extra_local(caminho).get("observacao")
            if isinstance(obs, dict):
                item.update(observacao=str(obs.get("texto") or ""), observacao_por=str(obs.get("por") or ""),
                            observacao_em=str(obs.get("quando") or ""))
            else:
                item.update(observacao=str(local.get("obs") or "").strip(), observacao_por="",
                            observacao_em="")
            # B0.44: coordenada pro mapa da cidade
            try:
                lat, lon = float(local.get("lat")), float(local.get("lon"))
                # NaN/Infinity (arquivo antigo) nao conta como coordenada
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    item.update(lat=lat, lon=lon, tem_coordenada=True)
            except (TypeError, ValueError):
                item["tem_coordenada"] = False
        except Exception as erro:
            item["erro"] = "arquivo com defeito (%s)" % erro.__class__.__name__
        return item

    def listar_diagramas(self, empresa_id, cidade_id):
        pasta = os.path.join(self._p_cidade(empresa_id, cidade_id), "diagramas")
        itens = []
        for nome in os.listdir(pasta) if os.path.isdir(pasta) else []:
            if nome.endswith(EXTENSAO):
                # B1.9: JSON com defeito continua na lista com "erro" (o PC mostra o
                # aviso e da pra excluir); o que nem abre fica de fora
                item = self._resumo(os.path.join(pasta, nome), nome[:-len(EXTENSAO)])
                if item is not None:
                    itens.append(item)
        resolver_postes(itens)
        ordem = {"POP": 0, "CEO": 1, "CTO": 2, "RESERVA": 3, "FALHA": 4, "POSTE": 5}
        return sorted(itens, key=lambda i: (ordem.get(i["tipo"], 6), slug(i["titulo"])))

    def ler_diagrama(self, empresa_id, cidade_id, diagrama_id):
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        if not os.path.isfile(caminho):
            raise ErroApi(404, "Diagrama nao encontrado.")
        bruto = open(caminho, "rb").read()
        try:
            conteudo = json.loads(bruto.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            # B1.9: mensagem clara em vez de "Erro interno"
            raise ErroApi(500, "O arquivo deste diagrama está com defeito no servidor. Peça ao "
                               "administrador para restaurar uma versão do histórico.")
        return {"id": diagrama_id, "conteudo": conteudo, "versao": versao_de(bruto)}

    # ---------------- imagens (B0.86) ----------------
    def _conferir_ritmo_imagens(self, empresa_id, login):
        """B1.9: no maximo IMAGENS_POR_HORA envios por pessoa por hora."""
        agora = time.time()
        with self.trava:
            if len(self._envios_imagem) > 1000:
                self._envios_imagem = {k: v for k, v in self._envios_imagem.items()
                                       if v and agora - v[-1] < 3600}
            meus = [t for t in self._envios_imagem.get((empresa_id, login), []) if agora - t < 3600]
            if len(meus) >= IMAGENS_POR_HORA:
                self._envios_imagem[(empresa_id, login)] = meus
                raise ErroApi(429, "Muitas imagens enviadas na última hora (máximo %d por pessoa). "
                                   "Tente de novo mais tarde." % IMAGENS_POR_HORA)
            self._envios_imagem[(empresa_id, login)] = meus + [agora]

    def _cota_imagens(self, empresa_id):
        try:
            gb = float(self.empresa(empresa_id).get("cota_imagens_gb") or 0)
        except (TypeError, ValueError):
            gb = 0
        return int(gb * 1024 ** 3) if gb > 0 else COTA_IMAGENS_EMPRESA

    def _uso_imagens_empresa(self, pasta):
        """Bytes das imagens da empresa (calculado uma vez; chamar com _trava_imagens)."""
        uso = self._uso_imagens.get(pasta)
        if uso is None:
            uso = 0
            if os.path.isdir(pasta):
                for item in os.scandir(pasta):
                    if ID_IMAGEM.fullmatch(item.name):
                        try:
                            uso += item.stat().st_size
                        except OSError:
                            pass
            self._uso_imagens[pasta] = uso
        return uso

    def guardar_imagem(self, empresa_id, bruto, login=None):
        if login:
            self._conferir_ritmo_imagens(empresa_id, login)
        if not bruto:
            raise ErroApi(400, "Imagem vazia.")
        if len(bruto) > MAX_IMAGEM:
            raise ErroApi(413, "Imagem grande demais (maximo %d MB)." % (MAX_IMAGEM // (1024 * 1024)))
        ext = tipo_da_imagem(bruto)
        if not ext:
            raise ErroApi(400, "So imagens JPG ou PNG.")
        iid = "%s.%s" % (hashlib.sha256(bruto).hexdigest(), ext)
        pasta = os.path.join(self._p_empresa(empresa_id), "imagens")
        caminho = os.path.join(pasta, iid)
        if not os.path.isfile(caminho):
            cota = self._cota_imagens(empresa_id)
            with self._trava_imagens:
                if not os.path.isfile(caminho):
                    uso = self._uso_imagens_empresa(pasta)
                    if uso + len(bruto) > cota:          # B1.9: o disco nao enche
                        raise ErroApi(413, "A empresa atingiu o limite de espaço para imagens "
                                           "(%s GB). Fale com o administrador do servidor."
                                           % ("%g" % (cota / 1024.0 ** 3)))
                    _gravar_bytes(caminho, bruto)        # B1.9: com fsync
                    self._uso_imagens[pasta] = uso + len(bruto)
        return {"id": iid, "tamanho": len(bruto)}

    def caminho_imagem(self, empresa_id, iid):
        if not ID_IMAGEM.fullmatch(iid or ""):
            raise ErroApi(404, "Imagem nao encontrada.")
        caminho = os.path.join(self._p_empresa(empresa_id), "imagens", iid)
        if not os.path.isfile(caminho):
            raise ErroApi(404, "Imagem nao encontrada.")
        return caminho

    # ---------------- fotos do local (B0.87) ----------------
    # Ficam em diagramas/<id>.imagens.json, fora do conteudo do diagrama: anexar
    # uma foto pela tela inicial nao muda a versao (quem esta com o diagrama
    # aberto nao leva conflito ao salvar) e programa antigo nao apaga.
    @staticmethod
    def _p_imagens_local(caminho_diagrama):
        return caminho_diagrama[:-len(EXTENSAO)] + ".imagens.json"

    @staticmethod
    def _ler_extra_local(caminho_diagrama):
        dados = _ler_json(Armazem._p_imagens_local(caminho_diagrama), {}) or {}
        return dados if isinstance(dados, dict) else {}

    @staticmethod
    def _versao_extra(caminho_diagrama):
        """B1.9: versao do arquivo de fotos/observacao do local ("" = nao tem)."""
        try:
            with open(Armazem._p_imagens_local(caminho_diagrama), "rb") as fp:
                return versao_de(fp.read())
        except OSError:
            return ""

    @staticmethod
    def _ler_imagens_local(caminho_diagrama):
        dados = Armazem._ler_extra_local(caminho_diagrama)
        return [i for i in dados.get("imagens") or []
                if isinstance(i, dict) and ID_IMAGEM.fullmatch(str(i.get("id") or ""))]

    def observacao_do_local(self, empresa_id, cidade_id, diagrama_id, por, texto, versao_base=None):
        """B0.88: observacao do local (tecnico em campo / escritorio). Fica no
        mesmo arquivo das fotos: nao muda a versao do diagrama.
        B1.9: versao_base (opcional, o "versao_extra" da lista): se outra
        pessoa mexeu depois, 409 em vez de apagar o texto dela."""
        texto = _texto(texto, "texto").replace("\r\n", "\n").strip()
        if versao_base is not None and not isinstance(versao_base, str):
            raise ErroApi(400, "Campo 'versao_base' invalido.")
        if len(texto) > MAX_OBSERVACAO:
            raise ErroApi(413, "Observacao grande demais (maximo %d letras)." % MAX_OBSERVACAO)
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            dados = _ler_pra_gravar(self._p_imagens_local(caminho))
            atual = self._versao_extra(caminho)
            if versao_base is not None and versao_base != atual:
                velha = dados.get("observacao") if isinstance(dados.get("observacao"), dict) else {}
                raise ErroApi(409, "Outra pessoa alterou a observação deste local depois que você abriu.",
                              {"versao_atual": atual, "observacao": str(velha.get("texto") or ""),
                               "observacao_por": str(velha.get("por") or ""),
                               "observacao_em": str(velha.get("quando") or "")})
            obs = {"texto": texto, "por": por, "quando": time.strftime("%Y-%m-%d %H:%M")}
            dados["observacao"] = obs
            _gravar_json(self._p_imagens_local(caminho), dados)
            nova = self._versao_extra(caminho)
        return {"observacao": obs["texto"], "observacao_por": por, "observacao_em": obs["quando"],
                "versao_extra": nova}

    def imagens_do_local(self, empresa_id, cidade_id, diagrama_id, por, adicionar=None,
                         remover=None):
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            _ler_pra_gravar(self._p_imagens_local(caminho))    # com defeito: para aqui
            imagens = self._ler_imagens_local(caminho)
            if adicionar is not None:
                if not isinstance(adicionar, dict):
                    raise ErroApi(400, "Imagem invalida.")
                iid, mini = str(adicionar.get("id") or ""), str(adicionar.get("mini") or "")
                self.caminho_imagem(empresa_id, iid)          # 404 se nao foi enviada
                if mini:
                    self.caminho_imagem(empresa_id, mini)
                if not any(i["id"] == iid for i in imagens):
                    imagens.append({"id": iid, "mini": mini,
                                    "nome": str(adicionar.get("nome") or "")[:120] or "foto." + iid[-3:],
                                    "quando": str(adicionar.get("quando") or "")[:16]
                                    or time.strftime("%Y-%m-%d %H:%M"),
                                    "por": por})
            if remover:
                imagens = [i for i in imagens if i["id"] != remover]
            dados = self._ler_extra_local(caminho)       # B0.88: guarda a observacao junto
            dados["imagens"] = imagens
            _gravar_json(self._p_imagens_local(caminho), dados)
            nova = self._versao_extra(caminho)
        return {"imagens": imagens, "versao_extra": nova}

    @staticmethod
    def _conferir_diagrama(conteudo):
        if not isinstance(conteudo, dict) or not isinstance(conteudo.get("equipamentos"), list) \
                or not isinstance(conteudo.get("local") or {}, dict):
            raise ErroApi(400, "Conteudo invalido: nao parece um diagrama do WaspFiber.")

    def _gravar_diagrama(self, caminho, conteudo, por):
        """Chamar com a trava e com a cidade conferida."""
        self._conferir_diagrama(conteudo)
        conteudo = dict(conteudo)
        conteudo["_servidor"] = {"alterado_por": por, "alterado_em": time.strftime("%Y-%m-%d %H:%M:%S")}
        # sem indent: o json usa o codificador em C (~10x mais rapido) - a trava
        # e uma so pro servidor e um diagrama grande segurava todas as empresas
        bruto = json.dumps(conteudo, ensure_ascii=False, separators=(",", ":"),
                           allow_nan=False).encode("utf-8")
        _gravar_bytes(caminho, bruto)    # B1.9: flush + fsync antes do os.replace
        return versao_de(bruto)

    def _guardar_historico(self, caminho, cidade_pasta, diagrama_id):
        if not os.path.isfile(caminho):
            return
        pasta = os.path.join(cidade_pasta, "historico", diagrama_id)
        os.makedirs(pasta, exist_ok=True)
        # sufixo aleatorio: dois salvamentos no mesmo segundo nao se sobrescrevem
        destino = os.path.join(pasta, "%s-%s%s" % (time.strftime("%Y%m%d-%H%M%S"),
                                                   secrets.token_hex(3), EXTENSAO))
        with open(caminho, "rb") as a, open(destino, "wb") as b:
            b.write(a.read())
        antigos = sorted(os.listdir(pasta))
        for velho in antigos[:-MAX_HISTORICO]:
            try:
                os.remove(os.path.join(pasta, velho))
            except OSError:
                pass

    def criar_diagrama(self, empresa_id, cidade_id, nome, conteudo, por, id_cliente=None):
        """B1.9: id_cliente (opcional, gerado pelo aparelho): o mesmo id_cliente
        de novo (fila offline reenviando) devolve o diagrama ja criado, com
        "repetido": true, em vez de criar uma copia."""
        if id_cliente == "":
            id_cliente = None
        if id_cliente is not None and (not isinstance(id_cliente, str)
                                       or not RE_ID_CLIENTE.fullmatch(id_cliente)):
            raise ErroApi(400, "Campo 'id_cliente' invalido.")
        base = slug(nome)[:70] or "diagrama"
        self._conferir_diagrama(conteudo)
        p_cidade = self._p_cidade(empresa_id, cidade_id)
        pasta = os.path.join(p_cidade, "diagramas")
        p_indice = os.path.join(p_cidade, "ids_cliente.json")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # excluida enquanto isso: 404, nao 201
            indice = _ler_obj(p_indice) if id_cliente else {}
            if id_cliente:
                ja = indice.get(id_cliente)
                if isinstance(ja, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", ja):
                    try:
                        with open(os.path.join(pasta, ja + EXTENSAO), "rb") as fp:
                            return {"id": ja, "versao": versao_de(fp.read()), "repetido": True}
                    except OSError:
                        pass             # foi excluido: cria de novo
            did, n = base, 2
            while os.path.exists(os.path.join(pasta, did + EXTENSAO)):
                did, n = "%s-%d" % (base, n), n + 1
            versao = self._gravar_diagrama(os.path.join(pasta, did + EXTENSAO), conteudo, por)
            if id_cliente:
                indice[id_cliente] = did
                _gravar_json(p_indice, indice)
        return {"id": did, "versao": versao}

    def renomear_diagrama(self, empresa_id, cidade_id, diagrama_id, nome, por):
        """Troca o nome do local (o id do diagrama continua o mesmo)."""
        nome = _texto(nome, "nome").strip()
        if not nome:
            raise ErroApi(400, "Informe o nome.")
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            try:
                conteudo = json.loads(open(caminho, "rb").read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                conteudo = None
            if not isinstance(conteudo, dict):   # B1.9: mensagem clara, nao "Erro interno"
                raise ErroApi(409, "O arquivo deste diagrama está com defeito no servidor: não dá "
                                   "para renomear. Peça ao administrador para restaurar uma versão "
                                   "do histórico.")
            self._guardar_historico(caminho, self._p_cidade(empresa_id, cidade_id), diagrama_id)
            local = conteudo.get("local") if isinstance(conteudo.get("local"), dict) else {}
            local["nome"] = nome
            conteudo["local"] = local
            versao = self._gravar_diagrama(caminho, conteudo, por)
        return {"id": diagrama_id, "versao": versao, "titulo": nome}

    def excluir_diagrama(self, empresa_id, cidade_id, diagrama_id, por, versao_base=None):
        """Nao apaga: move pra lixeira da cidade. B1.9: com versao_base (a fila
        offline do celular), 409 se alguem salvou o diagrama depois."""
        if versao_base is not None and not isinstance(versao_base, str):
            raise ErroApi(400, "Campo 'versao_base' invalido.")
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        lixeira = os.path.join(self._p_cidade(empresa_id, cidade_id), "lixeira")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            if versao_base is not None:
                atual = versao_de(open(caminho, "rb").read())
                if atual != versao_base:
                    meta = _ler_obj(caminho).get("_servidor")
                    meta = meta if isinstance(meta, dict) else {}
                    raise ErroApi(409, "Outra pessoa alterou este diagrama depois que você abriu: "
                                       "ele não foi excluído.",
                                  {"versao_atual": atual, "alterado_por": meta.get("alterado_por", ""),
                                   "alterado_em": meta.get("alterado_em", "")})
            os.makedirs(lixeira, exist_ok=True)
            base = _nome_unico(diagrama_id)    # 2 exclusoes no mesmo segundo nao se apagam
            os.replace(caminho, os.path.join(lixeira, base + EXTENSAO))
            fotos = self._p_imagens_local(caminho)
            if os.path.isfile(fotos):
                os.replace(fotos, os.path.join(lixeira, base + ".imagens.json"))
            # B1.12: quem excluiu, pra tela da lixeira (ja esta la: se falhar, nada se perde)
            try:
                dados = _ler_obj(os.path.join(lixeira, base + EXTENSAO))
                if dados:
                    meta = dados.get("_servidor") if isinstance(dados.get("_servidor"), dict) else {}
                    dados["_servidor"] = dict(meta, excluido_por=por)
                    _gravar_json(os.path.join(lixeira, base + EXTENSAO), dados)
            except OSError:
                pass
        return {"ok": True}

    # ---------------- lixeira (B1.12) ----------------
    # Quem exclui e qualquer usuario da empresa; quem restaura tambem. O "lixo" e o
    # nome na lixeira ("<id>-20261210-153000-a1b2c3"): so vale o que passa no
    # padrao E esta na pasta da propria empresa/cidade.
    @staticmethod
    def _ler_lixo(lixo):
        """(id original, "AAAA-MM-DD HH:MM") ou None se nao e nome de lixeira."""
        m = RE_LIXO.fullmatch(lixo) if isinstance(lixo, str) else None
        if not m:
            return None
        d, h = m.group(2), m.group(3)
        return m.group(1), "%s-%s-%s %s:%s" % (d[:4], d[4:6], d[6:], h[:2], h[2:4])

    def lixeira_cidades(self, empresa_id):
        base = os.path.join(self._p_empresa(empresa_id), "lixeira")
        itens = []
        for nome in os.listdir(base) if os.path.isdir(base) else []:
            lido = self._ler_lixo(nome)
            dados = _ler_json(os.path.join(base, nome, "cidade.json")) if lido else None
            if not isinstance(dados, dict):
                continue
            pasta_d = os.path.join(base, nome, "diagramas")
            itens.append({"lixo": nome, "titulo": str(dados.get("titulo") or dados.get("nome") or lido[0]),
                          "categoria": dados.get("categoria") or "cidade", "excluido_em": lido[1],
                          "excluido_por": str(dados.get("excluida_por") or ""),
                          "diagramas": len([n for n in os.listdir(pasta_d) if n.endswith(EXTENSAO)])
                          if os.path.isdir(pasta_d) else 0})
        return {"cidades": sorted(itens, key=lambda i: i["excluido_em"], reverse=True),
                "dias": DIAS_GUARDAR_LIXEIRA}

    def restaurar_cidade(self, empresa_id, lixo, por):
        """Volta a pasta inteira (locais, fotos, tracados, historico e a lixeira dela)."""
        lido = self._ler_lixo(lixo)
        if not lido:
            raise ErroApi(404, "Isso não está mais na lixeira.")
        origem = os.path.join(self._p_empresa(empresa_id), "lixeira", lixo)
        cidades = os.path.join(self._p_empresa(empresa_id), "cidades")
        with self.trava_empresa(empresa_id):
            dados = _ler_json(os.path.join(origem, "cidade.json"))
            if not isinstance(dados, dict):
                raise ErroApi(404, "Isso não está mais na lixeira.")
            titulo, categoria = str(dados.get("titulo") or lido[0]), dados.get("categoria") or "cidade"
            try:
                self._titulo_livre(empresa_id, titulo, categoria=categoria)
            except ErroApi:
                raise ErroApi(409, "Já existe %s \"%s\". Renomeie e tente restaurar de novo." % (
                    "o backbone" if categoria == "backbone" else "a cidade", titulo))
            cid, n = lido[0], 1
            while os.path.exists(os.path.join(cidades, cid)):
                n += 1
                cid = lido[0][:60 - len("-%d" % n)].rstrip("-") + "-%d" % n
            for campo in ("excluida_por", "excluida_em"):
                dados.pop(campo, None)
            dados.update(restaurada_por=por, restaurada_em=time.strftime("%Y-%m-%d %H:%M:%S"))
            os.makedirs(cidades, exist_ok=True)
            os.replace(origem, os.path.join(cidades, cid))
            _gravar_json(os.path.join(cidades, cid, "cidade.json"), dados)
        if dados.get("mapa_id"):
            self.pedir_mapa(dados["mapa_id"])
        return {"id": cid, "titulo": titulo}

    def lixeira_da_cidade(self, empresa_id, cidade_id):
        p = self._p_cidade(empresa_id, cidade_id)
        base, itens = os.path.join(p, "lixeira"), []
        for nome in os.listdir(base) if os.path.isdir(base) else []:
            lixo = nome[:-len(EXTENSAO)] if nome.endswith(EXTENSAO) else ""
            lido = self._ler_lixo(lixo)
            r = self._resumo(os.path.join(base, nome), lido[0]) if lido else None
            if not r:
                continue
            meta = _ler_obj(os.path.join(base, nome)).get("_servidor")
            fotos = _ler_obj(os.path.join(base, lixo + ".imagens.json")).get("imagens")
            itens.append({"lixo": lixo, "titulo": r["titulo"], "tipo": r["tipo"], "erro": r["erro"],
                          "equipamentos": r["equipamentos"], "fusoes": r["fusoes"],
                          "fotos": len(fotos) if isinstance(fotos, list) else 0, "excluido_em": lido[1],
                          "excluido_por": str((meta if isinstance(meta, dict) else {}).get("excluido_por") or "")})
        trs = _ler_obj(os.path.join(p, "tracados-lixeira.json")).get("tracados")
        trs = [{"id": t.get("id"), "nome": t.get("nome") or "", "cor": t.get("cor") or "",
                "pontos": len(t.get("pontos") or []), "excluido_em": t.get("removido_em") or "",
                "excluido_por": t.get("removido_por") or ""}
               for t in (trs if isinstance(trs, list) else []) if isinstance(t, dict)]
        return {"itens": sorted(itens, key=lambda i: i["excluido_em"], reverse=True),
                "tracados": trs[::-1], "dias": DIAS_GUARDAR_LIXEIRA}

    def restaurar_diagrama(self, empresa_id, cidade_id, lixo, por):
        """Volta com o mesmo id quando ele esta livre: os cabos e o poste que apontam
        pra ele voltam a funcionar. Senao entra com "-2", como um diagrama novo."""
        lido = self._ler_lixo(lixo)
        if not lido:
            raise ErroApi(404, "Isso não está mais na lixeira.")
        p = self._p_cidade(empresa_id, cidade_id)
        origem = os.path.join(p, "lixeira", lixo + EXTENSAO)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(origem):
                raise ErroApi(404, "Isso não está mais na lixeira.")
            did, n = lido[0], 1
            pasta = os.path.join(p, "diagramas")
            os.makedirs(pasta, exist_ok=True)
            while os.path.exists(os.path.join(pasta, did + EXTENSAO)):
                n += 1
                did = "%s-%d" % (lido[0][:70].rstrip("-"), n)
            destino = os.path.join(pasta, did + EXTENSAO)
            fotos = os.path.join(p, "lixeira", lixo + ".imagens.json")
            if os.path.isfile(fotos):          # antes: o diagrama nunca aparece sem as fotos
                os.replace(fotos, self._p_imagens_local(destino))
            os.replace(origem, destino)
            dados = _ler_obj(destino)
            if dados:                          # arquivo com defeito volta como estava
                meta = dict(dados.get("_servidor") if isinstance(dados.get("_servidor"), dict) else {})
                meta.pop("excluido_por", None)
                dados["_servidor"] = dict(meta, restaurado_por=por,
                                          restaurado_em=time.strftime("%Y-%m-%d %H:%M:%S"))
                _gravar_json(destino, dados)
        return {"id": did, "mesmo_id": did == lido[0]}

    def restaurar_tracados(self, empresa_id, cidade_id, ids, por):
        ids = set(_textos(ids, "tracados"))
        caminho = self._p_tracados(empresa_id, cidade_id)
        lixo = os.path.join(os.path.dirname(caminho), "tracados-lixeira.json")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            guardados = self._tracados_pra_gravar(lixo)
            atuais = self._tracados_pra_gravar(caminho)
            tem = {t.get("id") for t in atuais}
            voltam = [t for t in guardados if t.get("id") in ids and t.get("id") not in tem]
            if not voltam:
                raise ErroApi(404, "Isso não está mais na lixeira.")
            if len(atuais) + len(voltam) > MAX_TRACADOS:
                raise ErroApi(413, "Traçados demais nesta cidade (máximo %d)." % MAX_TRACADOS)
            limpos = [{k: v for k, v in t.items() if k not in ("removido_por", "removido_em")} for t in voltam]
            _gravar_json(caminho, {"tracados": atuais + limpos})    # primeiro volta, depois sai de la
            _gravar_json(lixo, {"tracados": [t for t in guardados if t.get("id") not in ids]})
        return {"ok": True, "restaurados": len(voltam)}

    def salvar_diagrama(self, empresa_id, cidade_id, diagrama_id, conteudo, versao_base,
                        por, forcar=False, com_imagens=False, quem=None):
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        self._conferir_diagrama(conteudo)
        if versao_base is not None and not isinstance(versao_base, str):
            raise ErroApi(400, "Campo 'versao_base' invalido.")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado (pode ter sido apagado).")
            atual = versao_de(open(caminho, "rb").read())
            if atual != versao_base and not forcar:
                meta = _ler_obj(caminho).get("_servidor")
                meta = meta if isinstance(meta, dict) else {}
                raise ErroApi(409, "Outra pessoa salvou este diagrama depois que voce abriu.",
                              {"versao_atual": atual, "alterado_por": meta.get("alterado_por", ""),
                               "alterado_em": meta.get("alterado_em", "")})
            self._guardar_historico(caminho, self._p_cidade(empresa_id, cidade_id), diagrama_id)
            if not com_imagens:
                conteudo = manter_imagens(_ler_json(caminho, {}), conteudo)
            versao = self._gravar_diagrama(caminho, conteudo, por)
            if atual != versao_base:     # B1.9: forcou por cima da versao de outra pessoa
                self.auditar(empresa_id, quem or por, "forcar_salvar", "%s/%s" % (cidade_id, diagrama_id),
                             versao_base=versao_base, versao_sobrescrita=atual, versao_nova=versao)
        return {"id": diagrama_id, "versao": versao}


# ============================================================================
#  BACKUP
# ============================================================================

def fazer_backup(pasta_dados, pasta_backups):
    """Copia a pasta de dados inteira num .tar.gz com a data; guarda os
    ultimos MAX_BACKUPS. Devolve o caminho do arquivo criado."""
    os.makedirs(pasta_backups, exist_ok=True)
    destino = os.path.join(pasta_backups,
                           "waspfiber-dados-%s.tar.gz" % time.strftime("%Y%m%d-%H%M%S"))
    tmp = destino + ".tmp"
    try:
        with tarfile.open(tmp, "w:gz") as tar:
            # B0.86: as imagens ficam de fora (nunca mudam nem sao apagadas - copiar
            # todas todo dia so encheria o disco). B1.9: elas tem o backup_imagens.
            tar.add(pasta_dados, arcname="waspfiber-dados",
                    filter=lambda info: None if info.name.endswith(".tmp")
                    or "/imagens/" in info.name + "/" else info)
        os.replace(tmp, destino)
    finally:
        if os.path.exists(tmp):          # B1.9: falhou no meio: nao deixa o .tmp
            os.remove(tmp)
    antigos = sorted(n for n in os.listdir(pasta_backups)
                     if n.startswith("waspfiber-dados-") and n.endswith(".tar.gz"))
    for velho in antigos[:-MAX_BACKUPS]:
        try:
            os.remove(os.path.join(pasta_backups, velho))
        except OSError:
            pass
    return destino


def _data_do_nome(nome):
    """B1.9: instante do nome da lixeira/historico ("<id>-20261210-153000-a1b2c3[.ext]"),
    ou None se o nome nao tem data (ai nao e apagado)."""
    achados = re.findall(r"(?:^|-)(\d{8}-\d{6})-[0-9a-f]{6}(?=\.|$)", nome)
    if not achados:
        return None
    try:
        return time.mktime(time.strptime(achados[-1], "%Y%m%d-%H%M%S"))
    except (ValueError, OverflowError):
        return None


def limpar_antigos(pasta_dados, dias=None):
    """B1.9: apaga da lixeira (cidades e diagramas excluidos) e do historico
    de versoes o que tem mais de DIAS_GUARDAR_LIXEIRA dias. So mexe nessas
    pastas - nunca nos dados em uso. Devolve quantos itens saiu."""
    dias = DIAS_GUARDAR_LIXEIRA if dias is None else dias
    limite = time.time() - dias * 86400

    def _pastas(caminho):
        try:
            return sorted(n for n in os.listdir(caminho) if os.path.isdir(os.path.join(caminho, n)))
        except OSError:
            return []
    base = os.path.join(pasta_dados, "empresas")
    alvos = []
    for emp in _pastas(base):
        alvos.append(os.path.join(base, emp, "lixeira"))
        cidades = os.path.join(base, emp, "cidades")
        for cid in _pastas(cidades):
            alvos.append(os.path.join(cidades, cid, "lixeira"))
            hist = os.path.join(cidades, cid, "historico")
            alvos.extend(os.path.join(hist, d) for d in _pastas(hist))
    removidos = 0
    for pasta in alvos:
        try:
            nomes = os.listdir(pasta)
        except OSError:
            continue
        for nome in nomes:
            quando = _data_do_nome(nome)
            if quando is None or quando >= limite:
                continue
            caminho = os.path.join(pasta, nome)
            try:
                if os.path.isdir(caminho) and not os.path.islink(caminho):
                    shutil.rmtree(caminho)
                else:
                    os.remove(caminho)
                removidos += 1
            except OSError:
                pass
    return removidos


def backup_imagens(pasta_dados, pasta_backups):
    """B1.9: copia as imagens novas para <backups>/imagens/<empresa>/ (as
    imagens nunca mudam: so as que faltam; hardlink quando da, senao copia).
    Devolve quantas copiou."""
    base = os.path.join(pasta_dados, "empresas")
    copiadas = 0
    for emp in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        origem = os.path.join(base, emp, "imagens")
        if not os.path.isdir(origem):
            continue
        destino = os.path.join(pasta_backups, "imagens", emp)
        os.makedirs(destino, exist_ok=True)
        for nome in os.listdir(origem):
            alvo = os.path.join(destino, nome)
            if not ID_IMAGEM.fullmatch(nome) or os.path.exists(alvo):
                continue
            try:
                os.link(os.path.join(origem, nome), alvo)
            except OSError:          # outro disco / sem hardlink: copia
                tmp = "%s.%s.tmp" % (alvo, secrets.token_hex(4))
                try:
                    shutil.copyfile(os.path.join(origem, nome), tmp)
                    os.replace(tmp, alvo)
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
            copiadas += 1
    return copiadas


def rodar_backup(pasta_dados, pasta_backups):
    """B1.9: o backup completo - .tar.gz do dia (sem imagens), copia das
    imagens novas e limpeza da lixeira/historico antigos. O resultado (ou o
    erro) fica em <backups>/ultimo-status.json, alem do print."""
    caminho_status = os.path.join(pasta_backups, "ultimo-status.json")
    anterior = _ler_obj(caminho_status)
    status = {"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": False,
              "ultimo_ok_em": anterior.get("ultimo_ok_em", "")}
    try:
        status["arquivo"] = fazer_backup(pasta_dados, pasta_backups)
        status["imagens_copiadas"] = backup_imagens(pasta_dados, pasta_backups)
        # a limpeza vem DEPOIS do backup: o que sai ainda fica nos .tar.gz recentes
        status["antigos_apagados"] = limpar_antigos(pasta_dados)
        status["ok"] = True
        status["ultimo_ok_em"] = status["quando"]
        return status
    except Exception as erro:
        status["erro"] = "%s: %s" % (erro.__class__.__name__, erro)
        raise
    finally:
        try:
            _gravar_json(caminho_status, status)
        except OSError as erro:
            print("backup: nao gravou %s: %s" % (caminho_status, erro), flush=True)


def backup_periodico(pasta_dados, pasta_backups):
    """Thread: faz backup quando o ultimo tem mais de um dia (confere de
    hora em hora - entao tambem logo depois de ligar)."""
    while True:
        try:
            existentes = sorted(n for n in os.listdir(pasta_backups)
                                if n.endswith(".tar.gz")) if os.path.isdir(pasta_backups) else []
            ultimo = os.path.getmtime(os.path.join(pasta_backups, existentes[-1])) \
                if existentes else 0
            if time.time() - ultimo >= INTERVALO_BACKUP_S - 60:
                st = rodar_backup(pasta_dados, pasta_backups)
                print("backup: %s (imagens novas: %d, antigos apagados: %d)"
                      % (st["arquivo"], st["imagens_copiadas"], st["antigos_apagados"]), flush=True)
        except Exception as erro:
            print("backup falhou:", erro, flush=True)
        time.sleep(3600)


# ============================================================================
#  HTTP
# ============================================================================

class LeitorComPrazo(io.RawIOBase):
    """B1.13: le do socket com um prazo total (prazo, em time.monotonic; None = sem)
    alem da espera maxima por pedaco."""

    def __init__(self, conexao, espera):
        self.conexao, self.espera, self.prazo = conexao, espera, None

    def readable(self):
        return True

    def readinto(self, destino):
        espera = self.espera
        if self.prazo is not None:
            espera = min(espera, self.prazo - time.monotonic())
            if espera <= 0:
                raise TimeoutError("prazo total de leitura")
        antes = self.conexao.gettimeout()
        self.conexao.settimeout(espera)
        try:
            return self.conexao.recv_into(destino)
        finally:
            self.conexao.settimeout(antes)


class Manipulador(BaseHTTPRequestHandler):
    armazem = None
    server_version = "WaspFiber/" + VERSAO_SERVIDOR
    protocol_version = "HTTP/1.1"
    # B1.9: conexao parada (sem mandar nada) por mais que isso e fechada - antes
    # segurava a thread pra sempre (slowloris)
    timeout = TEMPO_CONEXAO_S

    def setup(self):
        super().setup()
        self.rfile.close()
        self._leitor = LeitorComPrazo(self.connection, self.timeout)
        self.rfile = io.BufferedReader(self._leitor, 1 << 16)

    def handle_one_request(self):
        # a espera pelo proximo pedido (conexao aberta parada) + o tempo dos cabecalhos
        self._leitor.prazo = time.monotonic() + self.timeout + TEMPO_CABECALHOS_S
        super().handle_one_request()

    def _ler_corpo(self, tamanho):
        self._corpo_lido = True          # se o prazo acabar, nao espera o resto: so fecha
        self._leitor.prazo = time.monotonic() + TEMPO_CORPO_S + tamanho / RITMO_MINIMO
        try:
            return self.rfile.read(tamanho)
        finally:
            self._leitor.prazo = None

    def log_message(self, formato, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), formato % args))

    def _fechar_se_sobrou(self):
        """Antes de responder: corpo que a rota nao leu (erro antes de _corpo,
        rota sem corpo) NAO pode ficar na conexao - seria lido como outro pedido."""
        if getattr(self, "_tamanho_cl", 0) and not getattr(self, "_corpo_lido", True):
            self.close_connection = True
        if self.close_connection:
            self.send_header("Connection", "close")

    def _responder(self, status, dados):
        try:
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:       # texto com surrogate: responde mesmo assim
            corpo = json.dumps(dados, ensure_ascii=True).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self._fechar_se_sobrou()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _conferir_cabecalhos(self):
        """Content-Length so com digitos e uma vez so; Transfer-Encoding (chunked)
        nao e aceito. Senao cliente e proxy podem discordar de onde o pedido acaba."""
        self._tamanho_cl, self._corpo_lido = 0, False
        valores = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self._corpo_lido = True       # nao da pra saber o tamanho: so fecha
            raise ErroApi(411, "Envie o tamanho do corpo (Content-Length).")
        if len(valores) > 1 or (valores and not re.fullmatch(r"[0-9]{1,12}", valores[0].strip())):
            self.close_connection = True
            self._corpo_lido = True
            raise ErroApi(400, "Content-Length invalido.")
        self._tamanho_cl = int(valores[0]) if valores else 0

    def _descartar_resto(self):
        """Depois de responder, antes de fechar: le (e joga fora) o corpo que
        sobrou, pra o cliente receber a resposta (ex.: 413) e nao um RST."""
        if getattr(self, "_corpo_lido", True) or not getattr(self, "_tamanho_cl", 0) \
                or self._tamanho_cl > LIMITE_DESCARTE:     # grande demais pra esperar: so fecha
            return
        self._corpo_lido = True
        falta = min(self._tamanho_cl, LIMITE_DESCARTE)
        self._leitor.prazo = time.monotonic() + 15
        self._leitor.espera = 5
        try:
            self.wfile.flush()
            while falta > 0:
                bloco = self.rfile.read(min(1 << 16, falta))
                if not bloco:
                    break
                falta -= len(bloco)
        except OSError:
            pass

    def _corpo(self, maximo=None):
        tamanho = self._tamanho_cl
        if tamanho > (maximo or MAX_CORPO):
            self.close_connection = True
            raise ErroApi(413, "Arquivo grande demais.")
        if not tamanho:
            self._corpo_lido = True
            return {}
        bruto = self._ler_corpo(tamanho)

        def sem_nan(constante):
            raise ValueError(constante)
        try:
            dados = json.loads(bruto.decode("utf-8"), parse_constant=sem_nan)
            # o que entra tem que poder ser gravado e lido de volta por qualquer
            # cliente: sem NaN/Infinity (1e999 vira infinito), sem surrogate
            # solto, sem aninhamento absurdo
            json.dumps(dados, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, RecursionError, UnicodeError):
            raise ErroApi(400, "JSON invalido.")
        if not isinstance(dados, dict):
            raise ErroApi(400, "O corpo precisa ser um objeto JSON.")
        if _profundidade(dados) > MAX_PROFUNDIDADE_JSON:
            raise ErroApi(400, "JSON aninhado demais.")
        return dados

    def _corpo_bruto(self, maximo):
        tamanho = self._tamanho_cl
        if tamanho > maximo:
            self.close_connection = True
            raise ErroApi(413, "Arquivo grande demais.")
        bruto = self._ler_corpo(tamanho) if tamanho else b""
        self._corpo_lido = True
        return bruto

    def _enviar_pagina(self, corpo, tipo="text/html; charset=utf-8", cache="no-cache"):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self._fechar_se_sobrou()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _tratar_confirmar(self, metodo):
        """B1.3: o link do e-mail do "Criar conta". O GET so mostra o botao:
        antivirus e visualizadores de e-mail abrem os links sozinhos, e isso
        nao pode confirmar no lugar da pessoa."""
        if metodo == "POST":
            bruto = self._corpo_bruto(MAX_CORPO_SEM_LOGIN)
            try:
                campos = urllib.parse.parse_qs(bruto.decode("ascii"))
            except UnicodeDecodeError:
                campos = {}
            token = (campos.get("t") or [""])[0]
            empresa = self.armazem.confirmar_email(token, (campos.get("senha") or [""])[0])
            if empresa is False:
                return self._enviar_pagina(site.pagina_aviso(
                    "Senha diferente",
                    "Esta não é a senha do último pedido de conta com este e-mail. Tente de novo. "
                    "Se não lembra a senha, ou se não foi você que pediu, use Criar conta no "
                    "WaspFiber: vai chegar um link novo, com a senha que você escolher.",
                    botao=("Confirmar", token)))
            if empresa:
                return self._enviar_pagina(site.pagina_aviso(
                    "E-mail confirmado",
                    "Pronto! A sua conta na %s está liberada. Já pode entrar no WaspFiber "
                    "com o seu e-mail e a senha." % empresa))
            return self._enviar_pagina(site.pagina_aviso(
                "Link inválido",
                "Este link não vale mais: ele já foi usado, passou de 48 horas ou foi "
                "trocado por um pedido mais novo. Se precisar, peça o acesso de novo "
                "no WaspFiber (Criar conta)."))
        consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        token = (consulta.get("t") or [""])[0]
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", token):
            return self._enviar_pagina(site.pagina_aviso(
                "Link inválido", "O link está incompleto. Abra de novo pelo e-mail."))
        return self._enviar_pagina(site.pagina_aviso(
            "Confirmar e-mail",
            "Digite a senha que você escolheu ao criar a conta. Confirmado, a sua conta "
            "fica liberada na hora.", botao=("Confirmar", token)))

    def _tratar_web(self, partes):
        """W1.0: versao web. /app -> /app/; /app/ -> index.html; o resto sai de PASTA_WEB
        (so caminhos com letras, numeros, ponto, _ e -; nada fora da pasta)."""
        if partes == ["app"] and not self.path.split("?")[0].endswith("/"):
            self.send_response(301)
            self.send_header("Location", "/app/")
            self.send_header("Content-Length", "0")
            self._fechar_se_sobrou()
            self.end_headers()
            return
        resto = partes[1:] or ["index.html"]
        if len(resto) > 6 or not all(SEGMENTO_WEB.match(p) for p in resto):
            raise ErroApi(404, "Nada aqui.")
        base = os.path.realpath(PASTA_WEB)
        caminho = os.path.realpath(os.path.join(base, *resto))
        ext = os.path.splitext(caminho)[1].lower()
        if not caminho.startswith(base + os.sep) or ext not in TIPOS_WEB \
                or not os.path.isfile(caminho):
            raise ErroApi(404, "Nada aqui.")
        # bibliotecas ficam em vendor/<nome>-<versao>/: nunca mudam com o mesmo nome
        imutavel = resto[0] == "vendor"
        cache = "public, max-age=31536000, immutable" if imutavel else "no-cache"
        gz = caminho + ".gz"
        usar_gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower() \
            and os.path.isfile(gz) and os.path.getmtime(gz) >= os.path.getmtime(caminho)
        enviar = gz if usar_gz else caminho
        st = os.stat(enviar)
        etag = '"w-%x-%x%s"' % (st.st_size, st.st_mtime_ns, "-gz" if usar_gz else "")
        nao_mudou = (self.headers.get("If-None-Match") or "").strip() == etag
        self.send_response(304 if nao_mudou else 200)
        self.send_header("Content-Type", TIPOS_WEB[ext])
        self.send_header("Cache-Control", cache)
        self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Security-Policy", CSP_WEB)
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        if usar_gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", "0" if nao_mudou else str(st.st_size))
        self._fechar_se_sobrou()
        self.end_headers()
        if nao_mudou or self.command == "HEAD":
            return
        with open(enviar, "rb") as arq:
            while True:
                bloco = arq.read(1 << 16)
                if not bloco:
                    break
                self.wfile.write(bloco)

    def _tratar_site(self, partes):
        """B0.84: site de download. True se a rota era do site."""
        if partes in ([], ["baixar"]):
            self._enviar_pagina(site.pagina(self.versoes))
            return True
        if len(partes) == 2 and partes[0] == "site":
            caminho = site.arquivo_do_site(partes[1])
            if caminho:
                with open(caminho, "rb") as arq:
                    self._enviar_pagina(arq.read(), "image/png", "public, max-age=86400")
                return True
        if len(partes) == 2 and partes[0] == "baixar":
            caminho = self.versoes.caminho(partes[1])
            if not caminho:
                raise ErroApi(404, "Arquivo nao encontrado.")
            ext = os.path.splitext(caminho)[1].lower()
            self._enviar_arquivo(caminho, partes[1], site.TIPOS.get(ext), partes[1])
            return True
        if partes == ["favicon.ico"]:
            caminho = site.arquivo_do_site("icone.png")
            if caminho:
                with open(caminho, "rb") as arq:
                    self._enviar_pagina(arq.read(), "image/png", "public, max-age=86400")
                return True
        return False

    def _enviar_arquivo(self, caminho, versao, tipo=None, nome=None):
        """Manda o arquivo em pedacos; com "Range: bytes=N-" continua de onde parou.
        B0.91: tambem "bytes=N-M" (o celular baixa o mapa em varias faixas ao
        mesmo tempo - o Funnel limita a velocidade de cada conexao)."""
        # B1.14: abre ANTES dos cabecalhos: se nao der, ainda da pra responder o erro
        with open(caminho, "rb") as arq:
            self._enviar_aberto(arq, os.stat(caminho), versao, tipo, nome)

    def _enviar_aberto(self, arq, st, versao, tipo, nome):
        total = st.st_size
        # ETag forte: muda se o arquivo for trocado (mesmo com o mesmo nome/versao)
        etag = '"%s-%x-%x"' % (re.sub(r"[^A-Za-z0-9._-]", "", str(versao)), total, st.st_mtime_ns)
        inicio, fim = 0, total - 1
        faixa = self.headers.get("Range") or ""
        se_faixa = self.headers.get("If-Range")
        if se_faixa and se_faixa.strip() != etag:
            faixa = ""        # o arquivo mudou desde o 1o pedaco: manda inteiro (RFC 9110)
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", faixa.strip())
        parcial = False
        if m:
            inicio = int(m.group(1))
            if m.group(2):
                fim = min(int(m.group(2)), total - 1)
            if inicio >= total or fim < inicio:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % total)
                self.send_header("Content-Length", "0")
                self._fechar_se_sobrou()
                self.end_headers()
                return
            parcial = inicio > 0 or fim < total - 1
        self.send_response(206 if parcial else 200)
        self.send_header("Content-Type", tipo or "application/octet-stream")
        self.send_header("Content-Length", str(fim - inicio + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        if nome:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % nome)
        if parcial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (inicio, fim, total))
        self._fechar_se_sobrou()
        self.end_headers()
        if self.command == "HEAD":
            return
        falta = fim - inicio + 1
        arq.seek(inicio)
        while falta > 0:
            # B1.9: 64 KiB - o timeout do socket vale pro sendall inteiro: bloco
            # pequeno nao derruba celular lento (4 faixas de ~30 KB/s cada)
            bloco = arq.read(min(1 << 16, falta))
            if not bloco:
                break
            self.wfile.write(bloco)
            falta -= len(bloco)
        if falta > 0:                  # o arquivo encolheu: quem baixa ve a conexao cair
            self.close_connection = True

    def _sessao(self):
        cab = self.headers.get("Authorization") or ""
        token = cab[7:] if cab.startswith("Bearer ") else ""
        return token, self.armazem.sessao(token)

    def end_headers(self):
        super().end_headers()
        self._cabecalho_enviado = True

    def _tratar(self, metodo):
        self._cabecalho_enviado = False
        self._leitor.prazo = None        # os cabecalhos ja chegaram; o corpo tem o prazo dele
        try:
            self._conferir_cabecalhos()
            partes = [p for p in self.path.split("?")[0].split("/") if p]
            if partes[:1] != ["api"]:
                if partes == ["confirmar"] and metodo in ("GET", "HEAD", "POST"):
                    return self._tratar_confirmar(metodo)
                if partes[:1] == ["app"] and metodo in ("GET", "HEAD"):
                    return self._tratar_web(partes)
                if metodo in ("GET", "HEAD") and self._tratar_site(partes):
                    return
                raise ErroApi(404, "Nada aqui.")
            if desktop_desativado() and \
                    (self.headers.get("User-Agent") or "").startswith("Python-urllib"):
                raise ErroApi(410, AVISO_DESKTOP_DESATIVADO)
            if metodo == "HEAD":
                metodo = "GET"    # HEAD = GET sem corpo (_responder/_enviar_* ja cuidam)
            rota = partes[1:]
            a = self.armazem
            if rota == ["saude"] and metodo == "GET":
                return self._responder(200, {"ok": True, "servidor": "WaspFiber",
                                             "versao": VERSAO_SERVIDOR})
            if rota == ["versao"] and metodo == "GET":
                # B0.84: publico - o programa e o app conferem se ha versao nova
                return self._responder(200, self.versoes.para_api())
            if rota == ["entrar"] and metodo == "POST":
                d = self._corpo(MAX_CORPO_SEM_LOGIN)
                disp = d.get("dispositivo") if isinstance(d.get("dispositivo"), str) else None
                senha = _texto(d.get("senha"), "senha")
                if d.get("email"):
                    return self._responder(200, a.entrar_email(_texto(d.get("email"), "email"),
                                                               senha, disp))
                return self._responder(200, a.entrar(_texto(d.get("empresa"), "empresa"),
                                                     _texto(d.get("usuario"), "usuario"),
                                                     senha, disp))
            if rota == ["empresas"] and metodo == "GET":
                # tela de login (B0.42): escolher a empresa e o e-mail ja vem com o
                # dominio dela. So nome e dominios - nada de usuarios ou dados.
                return self._responder(200, {"empresas": [
                    {"id": eid, "nome": dados.get("nome", eid), "dominios": dados["dominios"]}
                    for eid, dados in sorted(a._empresas(), key=lambda e: slug(e[1].get("nome", "")))
                    if dados.get("dominios")]})
            if rota == ["empresa-do-email"] and metodo == "GET":
                consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                eid, dados = a.empresa_do_email((consulta.get("email") or [""])[0])
                if not eid:
                    raise ErroApi(404, "Dominio nao cadastrado.")
                return self._responder(200, {"empresa_nome": dados["nome"]})
            if rota == ["contas"] and metodo == "POST":
                d = self._corpo(MAX_CORPO_SEM_LOGIN)
                time.sleep(0.5)          # freia cadastro em massa
                return self._responder(201, a.criar_conta(_texto(d.get("nome"), "nome"),
                                                          _texto(d.get("email"), "email"),
                                                          _texto(d.get("senha"), "senha")))
            token, s = self._sessao()
            emp, por = s["empresa"], s["nome"]
            if rota == ["sair"] and metodo == "POST":
                a.sair(token)
                return self._responder(200, {"ok": True})
            if rota == ["eu"] and metodo == "GET":
                return self._responder(200, {"usuario": s["usuario"], "nome": s["nome"],
                                             "papel": s.get("papel", "usuario"), "empresa": emp,
                                             "empresa_nome": a.empresa(emp)["nome"]})
            if rota == ["mapas"] and metodo == "GET":
                return self._responder(200, {"mapas": a.listar_mapas()})
            if len(rota) == 2 and rota[0] == "mapas" and metodo == "GET":
                caminho = a.caminho_mapa(rota[1])
                versao = next((m["versao"] for m in a.listar_mapas() if m["id"] == rota[1]), "")
                return self._enviar_arquivo(caminho, versao)
            if rota[:1] == ["pedidos"]:
                if not eh_gestor(s.get("papel")):
                    raise ErroApi(403, "So os gestores da empresa liberam acessos.")
                if rota == ["pedidos"] and metodo == "GET":
                    return self._responder(200, {"pedidos": a.pedidos(emp)})
                if len(rota) == 2 and rota[1] in ("aprovar", "recusar") and metodo == "POST":
                    d = self._corpo()
                    return self._responder(200, a.decidir_pedido(emp, _texto(d.get("email"), "email"),
                                                                 rota[1] == "aprovar",
                                                                 _texto(d.get("papel"), "papel")
                                                                 or "tecnico"))
            # B1.9: gestor desativa/ativa a conta de alguem da equipe
            if len(rota) == 2 and rota[0] == "usuarios" and rota[1] in ("desativar", "ativar") \
                    and metodo == "POST":
                if not eh_gestor(s.get("papel")):
                    raise ErroApi(403, "Só os gestores da empresa desativam ou ativam contas.")
                d = self._corpo()
                return self._responder(200, a.definir_status_usuario(
                    emp, _texto(d.get("login"), "login"), rota[1] == "ativar",
                    quem=s["usuario"], papel_quem=s.get("papel")))
            if rota == ["usuarios", "papel"] and metodo == "POST":
                if not eh_gestor(s.get("papel")):
                    raise ErroApi(403, "Só administradores e gestores definem o nível das contas.")
                d = self._corpo()
                return self._responder(200, a.definir_papel_usuario(
                    emp, _texto(d.get("login"), "login"), _texto(d.get("papel"), "papel"), s["usuario"]))
            admin = eh_gestor(s.get("papel"))
            if rota == ["municipios"] and metodo == "GET":
                return self._responder(200, {"ufs": [u for u in ESTADOS_ATENDIDOS
                                                     if u in _carregar_municipios()["uf"]]})
            if len(rota) == 2 and rota[0] == "municipios" and metodo == "GET":
                return self._responder(200, {"municipios": municipios_da_uf(rota[1])})
            if rota == ["imagens"] and metodo == "POST":
                # B0.86: corpo = os bytes da imagem (JPG ou PNG)
                return self._responder(201, a.guardar_imagem(emp, self._corpo_bruto(MAX_IMAGEM),
                                                             s["usuario"]))
            if len(rota) == 2 and rota[0] == "imagens" and metodo in ("GET", "HEAD"):
                caminho = a.caminho_imagem(emp, rota[1])
                with open(caminho, "rb") as arq:
                    return self._enviar_pagina(arq.read(), TIPO_DA_IMAGEM[rota[1].rsplit(".", 1)[1]],
                                               "private, max-age=31536000, immutable")
            # B1.12: lixeira (listar e restaurar)
            if rota == ["lixeira"] and metodo == "GET":
                return self._responder(200, a.lixeira_cidades(emp))
            if rota == ["lixeira", "restaurar"] and metodo == "POST":
                lixo = self._corpo().get("lixo")
                r = a.restaurar_cidade(emp, lixo, por)
                a.auditar(emp, s["usuario"], "restaurar_cidade", r["id"], lixo=lixo)
                return self._responder(200, r)
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "lixeira" and metodo == "GET":
                return self._responder(200, a.lixeira_da_cidade(emp, rota[1]))
            if len(rota) == 4 and rota[0] == "cidades" and rota[2:] == ["lixeira", "restaurar"] \
                    and metodo == "POST":
                d = self._corpo()
                if d.get("tracados") is not None:
                    r = a.restaurar_tracados(emp, rota[1], d["tracados"], por)
                    a.auditar(emp, s["usuario"], "restaurar_tracados", rota[1], ids=d["tracados"])
                else:
                    r = a.restaurar_diagrama(emp, rota[1], d.get("lixo"), por)
                    a.auditar(emp, s["usuario"], "restaurar_diagrama", "%s/%s" % (rota[1], r["id"]),
                              lixo=d.get("lixo"))
                return self._responder(200, r)
            if rota == ["usuarios"] and metodo == "GET":
                return self._responder(200, {"usuarios": a.usuarios_ativos(emp)})
            if rota == ["cidades"]:
                if metodo == "GET":
                    return self._responder(200, {"cidades": a.listar_cidades(emp)})
                if metodo == "POST":
                    d = self._corpo()
                    if d.get("tecnicos") and not admin:
                        raise ErroApi(403, "So os gestores escolhem os tecnicos da cidade.")
                    return self._responder(201, a.criar_cidade(emp, _texto(d.get("nome"), "nome"),
                                                               _texto(d.get("uf"), "uf"), por,
                                                               _textos(d.get("tecnicos"), "tecnicos"),
                                                               _texto(d.get("categoria"), "categoria")
                                                               or "cidade"))
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "tecnicos" and metodo == "POST":
                if not admin:
                    raise ErroApi(403, "So os gestores escolhem os tecnicos da cidade.")
                d = self._corpo()
                return self._responder(200, a.definir_tecnicos(emp, rota[1],
                                                               _textos(d.get("tecnicos"), "tecnicos"), por))
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "mapa" and metodo == "GET":
                a._p_cidade(emp, rota[1])
                c = next((c for c in a.listar_cidades(emp) if c["id"] == rota[1]), None)
                est = c["mapa"] if c else {}
                if est.get("estado") != "pronto":
                    raise ErroApi(404, "O mapa dessa cidade ainda nao esta pronto.", {"mapa": est})
                return self._enviar_arquivo(a.caminho_mapa_cidade(est["id"]), est["versao"])
            if len(rota) == 2 and rota[0] == "cidades" and metodo == "DELETE":
                r = a.excluir_cidade(emp, rota[1], por)
                a.auditar(emp, s["usuario"], "excluir_cidade", rota[1])      # B1.9
                return self._responder(200, r)
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "renomear" \
                    and metodo == "POST":
                d = self._corpo()
                r = a.renomear_cidade(emp, rota[1], _texto(d.get("nome"), "nome"),
                                      _texto(d.get("uf"), "uf"), por)
                a.auditar(emp, s["usuario"], "renomear_cidade", rota[1], titulo=r.get("titulo", ""))
                return self._responder(200, r)
            if len(rota) == 5 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "renomear" and metodo == "POST":
                d = self._corpo()
                r = a.renomear_diagrama(emp, rota[1], rota[3], d.get("nome"), por)
                a.auditar(emp, s["usuario"], "renomear_diagrama", "%s/%s" % (rota[1], rota[3]),
                          titulo=r.get("titulo", ""))
                return self._responder(200, r)
            # B0.89: tracados da cidade (linhas do KML/KMZ)
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "tracados":
                if metodo == "GET":
                    return self._responder(200, {"tracados": a.tracados(emp, rota[1])})
                if metodo == "POST":
                    return self._responder(200, a.adicionar_tracados(emp, rota[1],
                                                                     self._corpo().get("tracados"), por))
            if len(rota) == 4 and rota[0] == "cidades" and rota[2] == "tracados" and metodo == "PUT":
                return self._responder(200, a.alterar_tracado(emp, rota[1], rota[3], self._corpo(), por))
            if len(rota) == 4 and rota[0] == "cidades" and rota[2] == "tracados" \
                    and rota[3] == "remover" and metodo == "POST":
                d = self._corpo()
                r = a.remover_tracados(emp, rota[1], d.get("ids"), por)
                a.auditar(emp, s["usuario"], "remover_tracados", rota[1], ids=_textos(d.get("ids"), "ids"))
                return self._responder(200, r)
            # B0.88: observacao do local (PUT {"texto": "..."})
            if len(rota) == 5 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "observacao" and metodo == "PUT":
                d = self._corpo()
                return self._responder(200, a.observacao_do_local(emp, rota[1], rota[3], por,
                                                                  d.get("texto"), d.get("versao_base")))
            # B0.87: fotos do local (POST {"imagem": {...}} / DELETE .../imagens/<id>)
            if len(rota) == 5 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "imagens" and metodo == "POST":
                return self._responder(200, a.imagens_do_local(emp, rota[1], rota[3], por,
                                                               adicionar=self._corpo().get("imagem")))
            if len(rota) == 6 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "imagens" and metodo == "DELETE":
                return self._responder(200, a.imagens_do_local(emp, rota[1], rota[3], por,
                                                               remover=rota[5]))
            if len(rota) == 4 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and metodo == "DELETE":
                # B1.9: ?versao_base=N (ou no corpo JSON): 409 se o diagrama mudou depois
                consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                vb = (consulta.get("versao_base") or [None])[0]
                if vb is None and self._tamanho_cl:
                    vb = self._corpo().get("versao_base")
                r = a.excluir_diagrama(emp, rota[1], rota[3], por, vb)
                a.auditar(emp, s["usuario"], "excluir_diagrama", "%s/%s" % (rota[1], rota[3]),
                          versao_base=vb)
                return self._responder(200, r)
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "diagramas":
                if metodo == "GET":
                    return self._responder(200, {"diagramas": a.listar_diagramas(emp, rota[1])})
                if metodo == "POST":
                    d = self._corpo()
                    r = a.criar_diagrama(emp, rota[1], _texto(d.get("nome"), "nome"),
                                         d.get("conteudo"), por, d.get("id_cliente"))
                    # B1.9: id_cliente ja visto -> 200 com o diagrama que ja existe
                    return self._responder(200 if r.get("repetido") else 201, r)
            if len(rota) == 4 and rota[0] == "cidades" and rota[2] == "diagramas":
                if metodo == "GET":
                    return self._responder(200, a.ler_diagrama(emp, rota[1], rota[3]))
                if metodo == "PUT":
                    d = self._corpo()
                    return self._responder(200, a.salvar_diagrama(
                        emp, rota[1], rota[3], d.get("conteudo"), d.get("versao_base"), por,
                        bool(d.get("forcar")), bool(d.get("com_imagens")), quem=s["usuario"]))
            raise ErroApi(404, "Nada aqui.")
        except ErroApi as erro:
            if self._cabecalho_enviado:
                self.close_connection = True
            else:
                self._responder(erro.status, dict(erro.extra, erro=erro.mensagem))
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError):
            # B1.10: o cliente fechou a conexao no meio (download cancelado, celular sem
            # sinal): nao ha a quem responder - nao tenta mandar 500 nem suja o log
            self.close_connection = True
        except Exception as erro:   # nunca derruba o servidor
            onde = traceback.extract_tb(erro.__traceback__)[-1:]
            self.log_message("ERRO %r em %s", erro, ", ".join("%s:%s" % (q.name, q.lineno) for q in onde))
            if self._cabecalho_enviado:
                # B1.12: a resposta ja comecou: um JSON de erro aqui entraria no meio do
                # arquivo baixado. Fecha, e quem baixa sabe que veio incompleto
                self.close_connection = True
                return
            try:
                self._responder(500, {"erro": "Erro interno do servidor."})
            except OSError:
                self.close_connection = True
        finally:
            try:
                self._descartar_resto()
            except OSError:
                self.close_connection = True

    def do_GET(self):
        self._tratar("GET")

    def do_HEAD(self):
        self._tratar("HEAD")

    def do_POST(self):
        self._tratar("POST")

    def do_PUT(self):
        self._tratar("PUT")

    def do_DELETE(self):
        self._tratar("DELETE")


class ServidorWasp(ThreadingHTTPServer):
    """B1.9: no maximo MAX_CONEXOES conexoes atendidas ao mesmo tempo (uma
    thread cada); as que passam disso recebem 503 na hora e sao fechadas."""
    daemon_threads = True

    def __init__(self, endereco, classe, max_conexoes=None):
        self.max_conexoes = max_conexoes or MAX_CONEXOES
        self._vagas = threading.BoundedSemaphore(self.max_conexoes)
        super().__init__(endereco, classe)

    def process_request(self, request, client_address):
        if not self._vagas.acquire(blocking=False):
            corpo = json.dumps({"erro": "Servidor ocupado. Tente de novo em instantes."},
                               ensure_ascii=True).encode("ascii")
            try:
                request.settimeout(2)
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\n"
                                b"Content-Type: application/json; charset=utf-8\r\n"
                                b"Retry-After: 5\r\nConnection: close\r\n"
                                b"Content-Length: " + str(len(corpo)).encode("ascii") + b"\r\n\r\n" + corpo)
                # o que o cliente ja mandou e nao foi lido viraria um RST que apaga
                # o 503 do lado dele: le (sem esperar) o que ja chegou
                request.setblocking(False)
                for _ in range(16):
                    if not request.recv(65536):
                        break
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._vagas.release()        # a thread nem comecou
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._vagas.release()


def criar_servidor(pasta_dados, endereco="0.0.0.0", porta=8765, pasta_mapas=None,
                   gerar_mapa=None, pasta_versoes=None, config_email=None):
    """gerar_mapa(bbox, saida): troca o recorte de verdade (Java) - so nos testes.
    config_email: JSON do Correio (B1.3); sem ele, nao confirma o e-mail."""
    armazem = Armazem(pasta_dados, pasta_mapas)
    armazem.correio = Correio(config_email)
    versoes = site.Versoes(pasta_versoes)
    # B0.51: o celular voltou a baixar o mapa do Nordeste inteiro, entao o
    # recorte por cidade fica desligado (liga com WASPFIBER_RECORTAR_MAPAS=1)
    if gerar_mapa is not None or os.environ.get("WASPFIBER_RECORTAR_MAPAS") == "1":
        armazem.gerador = GeradorMapas(armazem.pasta_mapas, gerar_mapa)
        armazem.pedir_mapas_faltando()
    classe = type("ManipuladorWasp", (Manipulador,), {"armazem": armazem, "versoes": versoes})
    return ServidorWasp((endereco, porta), classe)


# ============================================================================
#  LINHA DE COMANDO
# ============================================================================

def main(argv=None):
    ap = argparse.ArgumentParser(description="Servidor WaspFiber")
    sub = ap.add_subparsers(dest="comando", required=True)
    for nome in ("servir", "criar-empresa", "criar-usuario", "listar", "backup",
                 "definir-dominio", "renomear-usuario", "desativar-usuario", "ativar-usuario"):
        p = sub.add_parser(nome)
        p.add_argument("--dados", default="~/waspfiber-dados")
        if nome in ("servir", "backup"):
            p.add_argument("--backups", default="~/waspfiber-backups")
        if nome == "servir":
            p.add_argument("--email", default=CONFIG_EMAIL_PADRAO,
                           help="JSON com o SMTP pra confirmar o e-mail do 'Criar conta'")
            # B1.9: o waspfiber.service passa 127.0.0.1 (o Tailscale Funnel chega pelo
            # localhost); o padrao continua 0.0.0.0 pra quem roda na mao
            p.add_argument("--endereco", default="0.0.0.0")
            p.add_argument("--porta", type=int, default=8765)
        if nome == "criar-empresa":
            p.add_argument("id")
            p.add_argument("nome")
        if nome == "criar-usuario":
            p.add_argument("empresa")
            p.add_argument("login")
            p.add_argument("nome")
            p.add_argument("--admin", action="store_true")
        if nome == "definir-dominio":
            p.add_argument("empresa")
            p.add_argument("dominio")
        if nome == "renomear-usuario":
            p.add_argument("empresa")
            p.add_argument("antigo")
            p.add_argument("novo")
        if nome in ("desativar-usuario", "ativar-usuario"):     # B1.9
            p.add_argument("empresa")
            p.add_argument("login")
    p = sub.add_parser("testar-email", help="manda um e-mail de teste com a configuracao do SMTP")
    p.add_argument("para")
    p.add_argument("--email", default=CONFIG_EMAIL_PADRAO)
    p = sub.add_parser("publicar-versao", help="anuncia uma versao nova pro site e pros apps")
    p.add_argument("plataforma", choices=site.PLATAFORMAS)
    p.add_argument("versao")
    p.add_argument("arquivo")
    p.add_argument("--notas", default="", help="novidades (uma por linha)")
    p.add_argument("--codigo", type=int, help="versionCode do Android")
    p.add_argument("--versoes", default=None, help="pasta (padrao ~/waspfiber-versoes)")
    args = ap.parse_args(argv)
    if args.comando == "testar-email":
        correio = Correio(args.email)
        if correio.config() is None:
            sys.exit("Configuracao de e-mail ausente ou incompleta em %s (veja a classe Correio)."
                     % correio.caminho)
        erros = []
        try:
            msg = email.message.EmailMessage()
            cfg = correio.config()
            msg["From"], msg["To"], msg["Subject"] = cfg["remetente"], args.para, "Teste do WaspFiber"
            msg["Date"] = email.utils.formatdate(localtime=True)
            msg.set_content("Se você recebeu esta mensagem, o servidor WaspFiber consegue enviar "
                            "e-mails.\nLink usado nas confirmações: %s/confirmar\n"
                            % cfg["url_publica"].rstrip("/"))
            Correio._smtp(cfg, msg)
        except Exception as erro:
            erros.append(erro)
        if erros:
            sys.exit("Falhou: %s" % erros[0])
        print("Enviado para %s." % args.para)
        return
    if args.comando == "publicar-versao":
        try:
            info = site.Versoes(args.versoes).publicar(args.plataforma, args.versao,
                                                       os.path.expanduser(args.arquivo),
                                                       args.notas, args.codigo)
        except ValueError as erro:
            sys.exit(str(erro))
        print("Publicado: %s %s (%s bytes, sha256 %s)" % (args.plataforma, info["versao"],
                                                         info["tamanho"], info["sha256"]))
        return
    try:
        _executar_comando(args)
    except (ErroApi, ValueError) as erro:    # B1.9: mensagem, nao traceback
        sys.exit(getattr(erro, "mensagem", None) or str(erro))


def _executar_comando(args):
    armazem = Armazem(args.dados)
    if args.comando == "servir":
        srv = criar_servidor(args.dados, args.endereco, args.porta, config_email=args.email)
        if EXIGIR_CONFIRMAR_EMAIL and srv.RequestHandlerClass.armazem.correio.config():
            print("Criar conta: confirma o e-mail (configuracao em %s)" % args.email, flush=True)
        elif EXIGIR_CONFIRMAR_EMAIL:
            print("AVISO: sem a configuracao de e-mail (%s), o Criar conta nao confirma o "
                  "e-mail: os pedidos ficam para o gestor aprovar no programa." % args.email, flush=True)
        threading.Thread(target=backup_periodico, daemon=True, args=(
            armazem.pasta, os.path.abspath(os.path.expanduser(args.backups)))).start()
        print("WaspFiber %s servindo em %s:%d (dados em %s)"
              % (VERSAO_SERVIDOR, args.endereco, args.porta, armazem.pasta), flush=True)
        srv.serve_forever()
    elif args.comando == "backup":
        st = rodar_backup(armazem.pasta, os.path.abspath(os.path.expanduser(args.backups)))
        print("Backup: %s (imagens novas: %d, antigos apagados: %d)"
              % (st["arquivo"], st["imagens_copiadas"], st["antigos_apagados"]))
    elif args.comando == "criar-empresa":
        print("Empresa criada:", armazem.criar_empresa(args.id, args.nome))
    elif args.comando == "criar-usuario":
        senha = getpass.getpass("Senha para %s: " % args.login)
        if senha != getpass.getpass("Repita a senha: "):
            sys.exit("As senhas nao conferem.")
        armazem.definir_usuario(args.empresa, args.login, args.nome, senha,
                                "admin" if args.admin else "usuario")
        print("Usuario '%s' pronto na empresa '%s'." % (args.login, args.empresa))
    elif args.comando == "definir-dominio":
        print("Dominios da empresa '%s': %s" % (
            args.empresa, ", ".join(armazem.definir_dominio(args.empresa, args.dominio))))
    elif args.comando == "renomear-usuario":
        armazem.renomear_usuario(args.empresa, args.antigo, args.novo)
        print("Usuario '%s' agora e '%s'." % (args.antigo, args.novo))
    elif args.comando in ("desativar-usuario", "ativar-usuario"):
        r = armazem.definir_status_usuario(args.empresa, args.login,
                                           args.comando == "ativar-usuario")
        print("Usuario '%s' da empresa '%s': %s." % (r["login"], args.empresa, r["status"]))
    elif args.comando == "listar":
        for emp, dados in armazem._empresas():
            usuarios = armazem._usuarios(emp)
            print("%s  (%s)  dominios: %s  cidades: %d" % (
                emp, dados.get("nome", ""), ", ".join(dados.get("dominios") or []) or "-",
                len(armazem.listar_cidades(emp))))
            for login, u in sorted(usuarios.items()):
                print("    %-40s %-8s %s" % (login, u.get("papel", "usuario"),
                                             u.get("status", "ativo")))


if __name__ == "__main__":
    main()
