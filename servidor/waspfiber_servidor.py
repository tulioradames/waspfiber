# -*- coding: utf-8 -*-
"""Servidor WaspFiber (B0.39).

Guarda as cidades e os diagramas de cada empresa (provedor) e entrega pro
programa pela rede, com login. So biblioteca padrao do Python 3.8+.

Organizacao em disco (pasta de dados):

    dados/
        sessoes.json
        dispositivos.json                aparelhos que ja entraram (so o hash do token)
        empresas/<empresa>/
            empresa.json                 nome da empresa
            usuarios.json                usuarios (senha guardada com PBKDF2)
            cidades/<cidade>/
                cidade.json
                diagramas/<diagrama>.wasp.json
                historico/<diagrama>/<data>.wasp.json   (ultimas 30 versoes)

Uso:
    python3 waspfiber_servidor.py servir --dados ~/waspfiber-dados --porta 8765
    python3 waspfiber_servidor.py criar-empresa --dados ... <id> "<Nome da empresa>"
    python3 waspfiber_servidor.py criar-usuario --dados ... <empresa> <login> "<Nome>"
                                                 (a senha e pedida no terminal)
    python3 waspfiber_servidor.py listar --dados ...

API (JSON; depois do login: cabecalho  Authorization: Bearer <token>):
    GET  /api/saude
    GET  /api/mapas                    (B0.49) mapas de ruas pra usar sem internet
    GET  /api/mapas/<id>               (B0.49) o arquivo .map (aceita Range: retoma)
    GET  /api/usuarios                 (B0.50) usuarios ativos da empresa (escolher tecnicos)
    GET  /api/municipios               (B0.51) UFs com municipios cadastrados
    GET  /api/municipios/<UF>          (B0.51) [{nome, bbox}] pra escolher a cidade
    POST /api/pedidos/aprovar          (gestor) {email, papel: "gestor"|"tecnico"}
    POST /api/cidades/<c>/tecnicos     (B0.50, admin) {tecnicos: [login...]}
    GET  /api/cidades/<c>/mapa         (B0.50) mapa de ruas so da cidade (aceita Range)
    GET  /api/empresas                       (publico: nome e dominio de e-mail)
    POST /api/entrar                         {empresa, usuario, senha}
    POST /api/sair
    GET  /api/cidades
    POST /api/cidades                        {nome, uf, tecnicos?}
    GET  /api/cidades/<c>/diagramas
    POST /api/cidades/<c>/diagramas          {nome, conteudo}
    GET  /api/cidades/<c>/diagramas/<d>
    PUT  /api/cidades/<c>/diagramas/<d>      {conteudo, versao_base, forcar?}
    POST /api/cidades/<c>/renomear           {nome, uf}
    DELETE /api/cidades/<c>                  (B0.92: qualquer usuario; vai pra lixeira)
    POST /api/cidades/<c>/diagramas/<d>/renomear   {nome}
    DELETE /api/cidades/<c>/diagramas/<d>    (B0.92: qualquer usuario; vai pra lixeira)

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
import json
import math
import os
import re
import secrets
import smtplib
import ssl
import sys
import tarfile
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import waspfiber_site as site      # B0.84: site de download e versoes publicadas

VERSAO_SERVIDOR = "B1.8"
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
TRAVA_LOGIN = False
MAX_ERROS_LOGIN = 5
JANELA_ERROS_S = 15 * 60
BLOQUEIO_S = 15 * 60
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
EXIGIR_CONFIRMAR_EMAIL = False
# B1.7: a pedido, quem cria a conta com o e-mail do dominio da empresa ja
# entra (como tecnico), sem o gestor aprovar. So vale sem a confirmacao do
# e-mail ligada. LIBERAR_NA_HORA = False volta o pedido para o gestor.
LIBERAR_NA_HORA = True
CONFIRMAR_VALIDADE_S = 48 * 3600     # o link do e-mail vale 48 h
ENVIOS_POR_EMAIL_HORA = 3            # o mesmo endereco nao recebe mais que isso
ENVIOS_POR_HORA = 30                 # nem o servidor manda mais que isso no total
CONFIG_EMAIL_PADRAO = "~/waspfiber-email.json"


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


def _msg_login():
    """B1.7: sem aprovacao do gestor, nao fala mais em "aguarda a aprovacao"."""
    if LIBERAR_NA_HORA and not EXIGIR_CONFIRMAR_EMAIL:
        return "E-mail ou senha incorretos."
    return MSG_LOGIN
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


def _gravar_json(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = "%s.%s.tmp" % (caminho, secrets.token_hex(4))
    try:
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False, indent=1)
        os.replace(tmp, caminho)
    finally:
        if os.path.exists(tmp):          # falhou no meio: nao deixa .tmp pra tras
            os.remove(tmp)


def hash_senha(senha, sal=None):
    sal = sal or secrets.token_hex(16)
    with _VAGAS_HASH:
        h = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(sal), 200000)
    return sal, h.hex()


_TEMPO_HASH = []


def _esperar_como_hash():
    """Espera o tempo de um PBKDF2 sem gastar CPU (pra quem nao tem conta)."""
    if not _TEMPO_HASH:
        t = time.time()
        hash_senha("x" * 12, _SAL_FALSO)
        _TEMPO_HASH.append(time.time() - t)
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
        self.sessoes =_ler_json(os.path.join(self.pasta, "sessoes.json"), {}) or {}
        self.erros_login = {}        # (grupo, empresa, login[, dispositivo]) -> [instantes]
        # sha256(token de dispositivo) -> {empresa, login, usado}
        self.dispositivos = _ler_json(os.path.join(self.pasta, "dispositivos.json"), {}) or {}
        self.correio = Correio(None)     # B1.3: desligado ate criar_servidor configurar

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
        if not dados:
            raise ErroApi(404, "Empresa nao encontrada.")
        return dados

    # ---------------- dominio de e-mail da empresa (B0.41) ----------------
    def _empresas(self):
        base = os.path.join(self.pasta, "empresas")
        for eid in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            dados = _ler_json(os.path.join(base, eid, "empresa.json"))
            if dados:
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
    def definir_usuario(self, empresa_id, login, nome, senha, papel="usuario", status="ativo",
                        _hash=None, _extra=None):
        self.empresa(empresa_id)
        login = (login or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9._%+@-]{2,80}", login):
            raise ValueError("Login invalido (use o e-mail, ou letras, numeros, ponto, - ou _).")
        if len(senha or "") < 8:
            raise ValueError("A senha precisa ter pelo menos 8 caracteres.")
        caminho = os.path.join(self._p_empresa(empresa_id), "usuarios.json")
        sal, h = _hash or hash_senha(senha)      # PBKDF2 fora da trava (~0,2 s)
        with self.trava:
            usuarios = _ler_json(caminho, {}) or {}
            ja_tinha = login in usuarios
            usuarios[login] = {"nome": nome or login, "sal": sal, "hash": h, "papel": papel,
                               "status": status, "criado_em": time.strftime("%Y-%m-%d %H:%M:%S")}
            usuarios[login].update(_extra or {})
            _gravar_json(caminho, usuarios)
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

    def _usuarios(self, empresa_id):
        return _ler_json(os.path.join(self._p_empresa(empresa_id), "usuarios.json"), {}) or {}

    def renomear_usuario(self, empresa_id, antigo, novo):
        """Troca o login (ex.: 'tulio' -> 'tulio@empresa.com.br'), mantendo a senha."""
        antigo, novo = antigo.strip().lower(), novo.strip().lower()
        caminho = os.path.join(self._p_empresa(empresa_id), "usuarios.json")
        with self.trava:
            usuarios = self._usuarios(empresa_id)
            if antigo not in usuarios:
                raise ValueError("Usuario '%s' nao existe." % antigo)
            if novo in usuarios:
                raise ValueError("Ja existe o usuario '%s'." % novo)
            usuarios[novo] = usuarios.pop(antigo)
            _gravar_json(caminho, usuarios)

    def criar_conta(self, nome, email, senha):
        """'Criar conta' do programa: so com e-mail do dominio de uma empresa.
        A conta nasce PENDENTE: o administrador da empresa aprova no programa.
        B1.7: com LIBERAR_NA_HORA (e sem confirmar o e-mail) ja nasce ativa."""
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
        confirmar = EXIGIR_CONFIRMAR_EMAIL and self.correio.config() is not None   # B1.3/B1.6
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
                _gravar_json(os.path.join(self._p_empresa(empresa_id), "usuarios.json"), usuarios)
            # o limite vem ANTES de olhar se o e-mail existe: senao o 429 so
            # aparece pra e-mail novo e revela quem ja tem conta
            if len([u for u in usuarios.values() if u.get("status") == "pendente"]) >= 50:
                raise ErroApi(429, "Muitos pedidos de acesso aguardando aprovacao nessa empresa.")
            conta = usuarios.get(email)
            if not confirmar:
                if conta is None:
                    # e-mail que ja tem conta: mesma resposta de um pedido novo (nao
                    # revela quem tem conta) e a conta que existe fica como esta
                    if LIBERAR_NA_HORA:          # B1.7: ja entra, sem aprovacao
                        self.definir_usuario(empresa_id, email, nome, senha, "tecnico", "ativo",
                                             _hash=sal_hash)
                    else:
                        self.definir_usuario(empresa_id, email, nome, senha, "usuario", "pendente",
                                             _hash=sal_hash)
            elif self.correio.pode_enviar(email):
                if conta is None or conta.get("confirmar_hash"):
                    # pedido novo, ou um que ainda nao foi confirmado (o link antigo
                    # deixa de valer: quem tem a caixa de e-mail decide)
                    token = secrets.token_urlsafe(32)
                    self.definir_usuario(empresa_id, email, nome, senha, "usuario", "pendente",
                                         _hash=sal_hash, _extra={
                                             "confirmar_hash": _hash_token(token),
                                             "confirmar_ate": agora + CONFIRMAR_VALIDADE_S})
                    aviso = ("confirmar", token)
                else:
                    # ja tem conta (ou pedido confirmado): nada muda, so avisa o dono
                    aviso = ("ja_tem", conta.get("status"))
        resposta = {"empresa_nome": empresa["nome"], "status": "pendente"}
        if not confirmar and LIBERAR_NA_HORA:
            # B1.7: a mesma resposta para e-mail novo ou que ja tinha conta
            resposta.update(status="ativo", empresa=empresa["nome"],
                            mensagem="Conta criada na %s. Já pode entrar com o seu e-mail e a senha."
                            % empresa["nome"])
            # programas antigos (B1.6/M1.3) so mostram "Pedido enviado para a <nome>...
            # assim que o administrador aprovar": o aviso vai junto do nome
            resposta["empresa_nome"] = "%s (conta já liberada: pode entrar agora)" % empresa["nome"]
        if confirmar:
            if aviso:
                self._mandar_aviso(email, empresa["nome"], *aviso)
            resposta["confirmar_email"] = True
            resposta["mensagem"] = ("Enviamos um link para %s. Abra o e-mail e confirme; depois "
                                    "o administrador da %s libera o acesso." % (email, empresa["nome"]))
            # programas antigos (B1.2/M1.2) so mostram o nome da empresa na
            # mensagem "Pedido enviado para a ...": o aviso vai junto
            resposta["empresa_nome"] = "%s (antes, confirme o link enviado ao seu e-mail)" % empresa["nome"]
        return resposta

    def _mandar_aviso(self, email_, empresa_nome, tipo, valor):
        if tipo == "confirmar":
            link = "%s/confirmar?t=%s" % (self.correio.config()["url_publica"].rstrip("/"), valor)
            self.correio.enviar(email_, "Confirme seu e-mail no WaspFiber", (
                "Olá,\n\n"
                "Recebemos um pedido de acesso ao WaspFiber da %s com este e-mail.\n"
                "Para confirmar que o e-mail é seu, abra o link abaixo e toque em "
                "\"Confirmar\" (vale por 48 horas):\n\n%s\n\n"
                "Depois disso, o administrador da %s libera o seu acesso.\n\n"
                "Se não foi você, ignore esta mensagem: sem a confirmação o pedido não vale.\n"
                % (empresa_nome, link, empresa_nome)))
        else:
            situacao = (" e ela ainda aguarda a aprovação do administrador"
                        if valor == "pendente" else "")
            self.correio.enviar(email_, "Pedido de acesso ao WaspFiber", (
                "Olá,\n\n"
                "Alguém pediu acesso ao WaspFiber da %s com este e-mail, mas ele já tem "
                "uma conta%s. Nada foi alterado.\n\n"
                "Se foi você e esqueceu a senha, fale com o administrador da empresa. "
                "Se não foi você, pode ignorar esta mensagem.\n" % (empresa_nome, situacao)))

    def confirmar_email(self, token):
        """B1.3: o link do e-mail. Devolve o nome da empresa, ou None se o link
        nao vale (errado, usado ou vencido)."""
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            return None
        h = _hash_token(token)
        with self.trava:
            for empresa_id, dados in self._empresas():
                usuarios = self._usuarios(empresa_id)
                for login, u in usuarios.items():
                    if u.get("confirmar_hash") and hmac.compare_digest(u["confirmar_hash"], h):
                        if u.get("confirmar_ate", 0) < time.time():
                            return None
                        del u["confirmar_hash"]
                        u.pop("confirmar_ate", None)
                        u["email_confirmado_em"] = time.strftime("%Y-%m-%d %H:%M:%S")
                        _gravar_json(os.path.join(self._p_empresa(empresa_id), "usuarios.json"),
                                     usuarios)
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
        caminho = os.path.join(self._p_empresa(empresa_id), "usuarios.json")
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
            _gravar_json(caminho, usuarios)
        return {"ok": True}

    def entrar_email(self, email, senha, dispositivo=None):
        empresa_id, _ = self.empresa_do_email(email)
        if not empresa_id:
            # os dominios ja sao publicos (/api/empresas): aqui basta esperar o
            # mesmo tempo, sem gastar CPU com PBKDF2
            _esperar_como_hash()
            time.sleep(1.0)
            raise ErroApi(401, _msg_login())
        return self.entrar(empresa_id, email, senha, dispositivo)

    def _bloqueado(self, chave):
        """Minutos que faltam pra liberar o login (0 = liberado)."""
        if not TRAVA_LOGIN:
            self.erros_login.pop(chave, None)
            return 0
        agora = time.time()
        if len(self.erros_login) > 10000:      # logins inventados nao enchem a memoria
            for k in [k for k, v in self.erros_login.items()
                      if not v or agora - v[-1] > max(JANELA_ERROS_S, BLOQUEIO_S)]:
                del self.erros_login[k]
        erros = [t for t in self.erros_login.get(chave, []) if agora - t < JANELA_ERROS_S]
        self.erros_login[chave] = erros
        if len(erros) >= MAX_ERROS_LOGIN and agora - erros[-1] < BLOQUEIO_S:
            return int((BLOQUEIO_S - (agora - erros[-1])) // 60) + 1
        return 0

    def _dispositivo_da_conta(self, dispositivo, empresa_id, login):
        """Hash do token de dispositivo, se ele e mesmo desta conta (senao None)."""
        if not isinstance(dispositivo, str) or not dispositivo:
            return None
        h = hashlib.sha256(dispositivo.encode("utf-8")).hexdigest()
        d = self.dispositivos.get(h)
        if d and d.get("empresa") == empresa_id and d.get("login") == login \
                and time.time() - d.get("usado", 0) < DIAS_DISPOSITIVO * 86400:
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
        self.dispositivos[h_antigo] = {"empresa": empresa_id, "login": login, "usado": agora}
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
            minutos = self._bloqueado(chave)
            if not minutos:
                # reserva a tentativa ANTES de conferir a senha: pedidos em
                # paralelo contam todos e nao passam do limite (sai no acerto)
                self.erros_login.setdefault(chave, []).append(time.time())
        if minutos:
            raise ErroApi(429, "Muitas tentativas com senha errada. Tente de novo em %d minuto%s."
                          % (minutos, "" if minutos == 1 else "s"))
        try:
            empresa = self.empresa(empresa_id)
            usuarios = _ler_json(os.path.join(self._p_empresa(empresa_id), "usuarios.json"), {})
        except ErroApi:
            empresa, usuarios = None, {}
        conta = (usuarios or {}).get(login)
        if conta:
            _, h = hash_senha(senha or "", conta["sal"])
            ok = hmac.compare_digest(h, conta["hash"])
        else:
            _esperar_como_hash()     # o tempo da resposta nao revela quem tem conta
            ok = False
        pendente = ok and conta.get("status") == "pendente"
        if not (empresa and ok) or pendente:
            # pendente responde IGUAL a senha errada (status, texto e tempo): senao
            # "criar conta + entrar" revela quais e-mails ja tinham conta
            if pendente:
                with self.trava:
                    self.erros_login.pop(chave, None)
            time.sleep(1.0)          # freia tentativa de adivinhar senha
            raise ErroApi(401, _msg_login() if "@" in login
                          else "Empresa, usuario ou senha incorretos.")
        with self.trava:
            # so o balde desta tentativa: zerar o "anon" devolveria ao estranho
            # as tentativas que ele ja gastou
            self.erros_login.pop(chave, None)
        papel = conta.get("papel", "usuario")
        token = secrets.token_urlsafe(32)
        with self.trava:
            novo_disp = self._lembrar_dispositivo(h_disp, empresa_id, login)
            self._limpar_sessoes()
            self.sessoes[token] = {"empresa": empresa_id, "usuario": login, "papel": papel,
                                   "nome": conta["nome"], "expira": time.time() + DIAS_SESSAO * 86400}
            _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)
        return {"token": token, "usuario": login, "nome": conta["nome"], "papel": papel,
                "empresa": empresa_id, "empresa_nome": empresa["nome"],
                "dispositivo": novo_disp or dispositivo}

    def sair(self, token):
        with self.trava:
            if self.sessoes.pop(token, None) is not None:
                _gravar_json(os.path.join(self.pasta, "sessoes.json"), self.sessoes)

    def _limpar_sessoes(self):
        agora = time.time()
        for token in [t for t, s in self.sessoes.items() if s.get("expira", 0) < agora]:
            del self.sessoes[token]

    def sessao(self, token):
        s = self.sessoes.get(token or "")
        if not s or s.get("expira", 0) < time.time():
            raise ErroApi(401, "Sessao expirada. Entre de novo.")
        return s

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
            if not dados:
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
            dados = _ler_json(os.path.join(p, "cidade.json"), {}) or {}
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
        categoria = (_ler_json(os.path.join(p, "cidade.json"), {}) or {}).get("categoria", "cidade")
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
            dados = _ler_json(os.path.join(p, "cidade.json"), {}) or {}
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
            dados = _ler_json(os.path.join(p, "cidade.json"), {}) or {}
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

    def adicionar_tracados(self, empresa_id, cidade_id, lista, por):
        if not isinstance(lista, list) or not lista:
            raise ErroApi(400, "Nenhum traçado.")
        quando = time.strftime("%Y-%m-%d %H:%M")
        novos = [self._limpar_tracado(t, por, quando) for t in lista]
        descartados = sum(t.pop("_descartados") for t in novos)
        caminho = self._p_tracados(empresa_id, cidade_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # na trava: pode ter sido excluida
            atuais = self.tracados(empresa_id, cidade_id)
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
            todos = self.tracados(empresa_id, cidade_id)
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
            todos = self.tracados(empresa_id, cidade_id)
            sai = [dict(t, removido_por=por, removido_em=time.strftime("%Y-%m-%d %H:%M"))
                   for t in todos if t.get("id") in ids]
            if not sai:
                raise ErroApi(404, "Traçado não encontrado.")
            velhos = (_ler_json(lixo, {}) or {}).get("tracados") or []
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
        bruto = open(caminho, "rb").read()
        item = {"id": did, "titulo": did, "tipo": "", "endereco": "", "equipamentos": 0,
                "fusoes": 0, "tem_coordenada": False, "modificado": os.path.getmtime(caminho),
                "versao": versao_de(bruto), "alterado_por": "", "erro": "", "imagens": [],
                "observacao": "", "observacao_por": "", "observacao_em": "", "poste": ""}
        try:
            dados = json.loads(bruto.decode("utf-8"))
            local = dados.get("local") or {}
            meta = dados.get("_servidor") or {}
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
                itens.append(self._resumo(os.path.join(pasta, nome), nome[:-len(EXTENSAO)]))
        resolver_postes(itens)
        ordem = {"POP": 0, "CEO": 1, "CTO": 2, "RESERVA": 3, "FALHA": 4, "POSTE": 5}
        return sorted(itens, key=lambda i: (ordem.get(i["tipo"], 6), slug(i["titulo"])))

    def ler_diagrama(self, empresa_id, cidade_id, diagrama_id):
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        if not os.path.isfile(caminho):
            raise ErroApi(404, "Diagrama nao encontrado.")
        bruto = open(caminho, "rb").read()
        return {"id": diagrama_id, "conteudo": json.loads(bruto.decode("utf-8")),
                "versao": versao_de(bruto)}

    # ---------------- imagens (B0.86) ----------------
    def guardar_imagem(self, empresa_id, bruto):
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
            os.makedirs(pasta, exist_ok=True)
            tmp = "%s.%s.tmp" % (caminho, secrets.token_hex(4))
            with open(tmp, "wb") as fp:
                fp.write(bruto)
            os.replace(tmp, caminho)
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
    def _ler_imagens_local(caminho_diagrama):
        dados = Armazem._ler_extra_local(caminho_diagrama)
        return [i for i in dados.get("imagens") or []
                if isinstance(i, dict) and ID_IMAGEM.fullmatch(str(i.get("id") or ""))]

    def observacao_do_local(self, empresa_id, cidade_id, diagrama_id, por, texto):
        """B0.88: observacao do local (tecnico em campo / escritorio). Fica no
        mesmo arquivo das fotos: nao muda a versao do diagrama."""
        texto = _texto(texto, "texto").replace("\r\n", "\n").strip()
        if len(texto) > MAX_OBSERVACAO:
            raise ErroApi(413, "Observacao grande demais (maximo %d letras)." % MAX_OBSERVACAO)
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            dados = self._ler_extra_local(caminho)
            obs = {"texto": texto, "por": por, "quando": time.strftime("%Y-%m-%d %H:%M")}
            dados["observacao"] = obs
            _gravar_json(self._p_imagens_local(caminho), dados)
        return {"observacao": obs["texto"], "observacao_por": por, "observacao_em": obs["quando"]}

    def imagens_do_local(self, empresa_id, cidade_id, diagrama_id, por, adicionar=None,
                         remover=None):
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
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
        return {"imagens": imagens}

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
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        tmp = "%s.%s.tmp" % (caminho, secrets.token_hex(4))
        try:
            with open(tmp, "wb") as fp:
                fp.write(bruto)
            os.replace(tmp, caminho)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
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

    def criar_diagrama(self, empresa_id, cidade_id, nome, conteudo, por):
        base = slug(nome)[:70] or "diagrama"
        self._conferir_diagrama(conteudo)
        pasta = os.path.join(self._p_cidade(empresa_id, cidade_id), "diagramas")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)    # excluida enquanto isso: 404, nao 201
            did, n = base, 2
            while os.path.exists(os.path.join(pasta, did + EXTENSAO)):
                did, n = "%s-%d" % (base, n), n + 1
            versao = self._gravar_diagrama(os.path.join(pasta, did + EXTENSAO), conteudo, por)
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
            conteudo = json.loads(open(caminho, "rb").read().decode("utf-8"))
            self._guardar_historico(caminho, self._p_cidade(empresa_id, cidade_id), diagrama_id)
            local = conteudo.get("local") or {}
            local["nome"] = nome
            conteudo["local"] = local
            versao = self._gravar_diagrama(caminho, conteudo, por)
        return {"id": diagrama_id, "versao": versao, "titulo": nome}

    def excluir_diagrama(self, empresa_id, cidade_id, diagrama_id, por):
        """Nao apaga: move pra lixeira da cidade."""
        caminho = self._p_diagrama(empresa_id, cidade_id, diagrama_id)
        lixeira = os.path.join(self._p_cidade(empresa_id, cidade_id), "lixeira")
        with self.trava_empresa(empresa_id):
            self._p_cidade(empresa_id, cidade_id)
            if not os.path.isfile(caminho):
                raise ErroApi(404, "Diagrama nao encontrado.")
            os.makedirs(lixeira, exist_ok=True)
            base = _nome_unico(diagrama_id)    # 2 exclusoes no mesmo segundo nao se apagam
            os.replace(caminho, os.path.join(lixeira, base + EXTENSAO))
            fotos = self._p_imagens_local(caminho)
            if os.path.isfile(fotos):
                os.replace(fotos, os.path.join(lixeira, base + ".imagens.json"))
        return {"ok": True}

    def salvar_diagrama(self, empresa_id, cidade_id, diagrama_id, conteudo, versao_base,
                        por, forcar=False, com_imagens=False):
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
                meta = (_ler_json(caminho, {}) or {}).get("_servidor") or {}
                raise ErroApi(409, "Outra pessoa salvou este diagrama depois que voce abriu.",
                              {"versao_atual": atual, "alterado_por": meta.get("alterado_por", ""),
                               "alterado_em": meta.get("alterado_em", "")})
            self._guardar_historico(caminho, self._p_cidade(empresa_id, cidade_id), diagrama_id)
            if not com_imagens:
                conteudo = manter_imagens(_ler_json(caminho, {}), conteudo)
            versao = self._gravar_diagrama(caminho, conteudo, por)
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
    with tarfile.open(tmp, "w:gz") as tar:
        # B0.86: as imagens ficam de fora (nunca mudam nem sao apagadas - copiar
        # todas todo dia so encheria o disco)
        tar.add(pasta_dados, arcname="waspfiber-dados",
                filter=lambda info: None if info.name.endswith(".tmp")
                or "/imagens/" in info.name + "/" else info)
    os.replace(tmp, destino)
    antigos = sorted(n for n in os.listdir(pasta_backups)
                     if n.startswith("waspfiber-dados-") and n.endswith(".tar.gz"))
    for velho in antigos[:-MAX_BACKUPS]:
        try:
            os.remove(os.path.join(pasta_backups, velho))
        except OSError:
            pass
    return destino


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
                print("backup:", fazer_backup(pasta_dados, pasta_backups), flush=True)
        except Exception as erro:
            print("backup falhou:", erro, flush=True)
        time.sleep(3600)


# ============================================================================
#  HTTP
# ============================================================================

class Manipulador(BaseHTTPRequestHandler):
    armazem = None
    server_version = "WaspFiber/" + VERSAO_SERVIDOR
    protocol_version = "HTTP/1.1"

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
        limite = time.time() + 15
        try:
            self.wfile.flush()
            self.connection.settimeout(5)
            while falta > 0 and time.time() < limite:
                bloco = self.rfile.read(min(1 << 16, falta))
                if not bloco:
                    break
                falta -= len(bloco)
        except OSError:
            pass

    def _corpo(self):
        tamanho = self._tamanho_cl
        if tamanho > MAX_CORPO:
            self.close_connection = True
            raise ErroApi(413, "Arquivo grande demais.")
        if not tamanho:
            self._corpo_lido = True
            return {}
        bruto = self.rfile.read(tamanho)
        self._corpo_lido = True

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
        bruto = self.rfile.read(tamanho) if tamanho else b""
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
            bruto = self._corpo_bruto(4096)
            try:
                campos = urllib.parse.parse_qs(bruto.decode("ascii"))
            except UnicodeDecodeError:
                campos = {}
            empresa = self.armazem.confirmar_email((campos.get("t") or [""])[0])
            if empresa:
                return self._enviar_pagina(site.pagina_aviso(
                    "E-mail confirmado",
                    "Pronto! O seu pedido de acesso foi para o administrador da %s. "
                    "Assim que ele liberar, entre no WaspFiber com o seu e-mail e a senha." % empresa))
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
            "Toque no botão para confirmar que este e-mail é seu e enviar o pedido de "
            "acesso ao administrador da empresa.", botao=("Confirmar", token)))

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
        st = os.stat(caminho)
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
        with open(caminho, "rb") as arq:
            arq.seek(inicio)
            while falta > 0:
                bloco = arq.read(min(1 << 20, falta))
                if not bloco:
                    break
                self.wfile.write(bloco)
                falta -= len(bloco)

    def _sessao(self):
        cab = self.headers.get("Authorization") or ""
        token = cab[7:] if cab.startswith("Bearer ") else ""
        return token, self.armazem.sessao(token)

    def _tratar(self, metodo):
        try:
            self._conferir_cabecalhos()
            partes = [p for p in self.path.split("?")[0].split("/") if p]
            if partes[:1] != ["api"]:
                if partes == ["confirmar"] and metodo in ("GET", "HEAD", "POST"):
                    return self._tratar_confirmar(metodo)
                if metodo in ("GET", "HEAD") and self._tratar_site(partes):
                    return
                raise ErroApi(404, "Nada aqui.")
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
                d = self._corpo()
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
                d = self._corpo()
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
            admin = eh_gestor(s.get("papel"))
            if rota == ["municipios"] and metodo == "GET":
                return self._responder(200, {"ufs": [u for u in ESTADOS_ATENDIDOS
                                                     if u in _carregar_municipios()["uf"]]})
            if len(rota) == 2 and rota[0] == "municipios" and metodo == "GET":
                return self._responder(200, {"municipios": municipios_da_uf(rota[1])})
            if rota == ["imagens"] and metodo == "POST":
                # B0.86: corpo = os bytes da imagem (JPG ou PNG)
                return self._responder(201, a.guardar_imagem(emp, self._corpo_bruto(MAX_IMAGEM)))
            if len(rota) == 2 and rota[0] == "imagens" and metodo in ("GET", "HEAD"):
                caminho = a.caminho_imagem(emp, rota[1])
                with open(caminho, "rb") as arq:
                    return self._enviar_pagina(arq.read(), TIPO_DA_IMAGEM[rota[1].rsplit(".", 1)[1]],
                                               "private, max-age=31536000, immutable")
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
                return self._responder(200, a.excluir_cidade(emp, rota[1], por))
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "renomear" \
                    and metodo == "POST":
                d = self._corpo()
                return self._responder(200, a.renomear_cidade(emp, rota[1], _texto(d.get("nome"), "nome"),
                                                              _texto(d.get("uf"), "uf"), por))
            if len(rota) == 5 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "renomear" and metodo == "POST":
                d = self._corpo()
                return self._responder(200, a.renomear_diagrama(emp, rota[1], rota[3],
                                                                d.get("nome"), por))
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
                return self._responder(200, a.remover_tracados(emp, rota[1], self._corpo().get("ids"), por))
            # B0.88: observacao do local (PUT {"texto": "..."})
            if len(rota) == 5 and rota[0] == "cidades" and rota[2] == "diagramas" \
                    and rota[4] == "observacao" and metodo == "PUT":
                return self._responder(200, a.observacao_do_local(emp, rota[1], rota[3], por,
                                                                  self._corpo().get("texto")))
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
                return self._responder(200, a.excluir_diagrama(emp, rota[1], rota[3], por))
            if len(rota) == 3 and rota[0] == "cidades" and rota[2] == "diagramas":
                if metodo == "GET":
                    return self._responder(200, {"diagramas": a.listar_diagramas(emp, rota[1])})
                if metodo == "POST":
                    d = self._corpo()
                    return self._responder(201, a.criar_diagrama(emp, rota[1],
                                                                 _texto(d.get("nome"), "nome"),
                                                                 d.get("conteudo"), por))
            if len(rota) == 4 and rota[0] == "cidades" and rota[2] == "diagramas":
                if metodo == "GET":
                    return self._responder(200, a.ler_diagrama(emp, rota[1], rota[3]))
                if metodo == "PUT":
                    d = self._corpo()
                    return self._responder(200, a.salvar_diagrama(
                        emp, rota[1], rota[3], d.get("conteudo"), d.get("versao_base"), por,
                        bool(d.get("forcar")), bool(d.get("com_imagens"))))
            raise ErroApi(404, "Nada aqui.")
        except ErroApi as erro:
            self._responder(erro.status, dict(erro.extra, erro=erro.mensagem))
        except Exception as erro:   # nunca derruba o servidor
            self.log_message("ERRO %r", erro)
            self._responder(500, {"erro": "Erro interno do servidor."})
        finally:
            self._descartar_resto()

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
    return ThreadingHTTPServer((endereco, porta), classe)


# ============================================================================
#  LINHA DE COMANDO
# ============================================================================

def main(argv=None):
    ap = argparse.ArgumentParser(description="Servidor WaspFiber")
    sub = ap.add_subparsers(dest="comando", required=True)
    for nome in ("servir", "criar-empresa", "criar-usuario", "listar", "backup",
                 "definir-dominio", "renomear-usuario"):
        p = sub.add_parser(nome)
        p.add_argument("--dados", default="~/waspfiber-dados")
        if nome in ("servir", "backup"):
            p.add_argument("--backups", default="~/waspfiber-backups")
        if nome == "servir":
            p.add_argument("--email", default=CONFIG_EMAIL_PADRAO,
                           help="JSON com o SMTP pra confirmar o e-mail do 'Criar conta'")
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
    armazem = Armazem(args.dados)
    if args.comando == "servir":
        srv = criar_servidor(args.dados, args.endereco, args.porta, config_email=args.email)
        if EXIGIR_CONFIRMAR_EMAIL and srv.RequestHandlerClass.armazem.correio.config():
            print("Criar conta: confirma o e-mail (configuracao em %s)" % args.email, flush=True)
        threading.Thread(target=backup_periodico, daemon=True, args=(
            armazem.pasta, os.path.abspath(os.path.expanduser(args.backups)))).start()
        print("WaspFiber %s servindo em %s:%d (dados em %s)"
              % (VERSAO_SERVIDOR, args.endereco, args.porta, armazem.pasta), flush=True)
        srv.serve_forever()
    elif args.comando == "backup":
        print("Backup:", fazer_backup(armazem.pasta,
                                      os.path.abspath(os.path.expanduser(args.backups))))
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
