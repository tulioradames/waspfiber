# -*- coding: utf-8 -*-
"""Conexao do programa com o Servidor WaspFiber (B0.39).

Os diagramas ficam no servidor, nao no computador. Aqui ficam:
- Conexao: login e as chamadas da API (cidades, diagramas, salvar);
- a sessao lembrada (servidor, empresa, usuario e o token - nunca a senha;
  B1.9: o token fica cifrado com a conta do Windows, DPAPI)
  em %APPDATA%\\WaspFiber\\servidor.json;
- a FILA DE ENVIO: se a internet ou o servidor cair na hora de salvar, o
  diagrama fica guardado em %APPDATA%\\WaspFiber\\pendentes\\ so ate
  conseguir enviar; depois o arquivo temporario e apagado.

So biblioteca padrao (urllib).
"""

import base64
import hashlib
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# endereco do servidor: fixo, a pessoa nao escolhe (B0.41). E o publico (Tailscale
# Funnel, HTTPS), que funciona dentro e fora da empresa. WASPFIBER_SERVIDOR troca
# o endereco so pra testes / instalacao propria.
SERVIDOR_PADRAO = os.environ.get("WASPFIBER_SERVIDOR") or "https://servidor.taild43fdd.ts.net"
CAMPOS_INFO = ("usuario", "nome", "empresa", "empresa_nome", "papel")
UFS = ("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
       "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO")
TEMPO_LIMITE = 15


class ErroServidor(Exception):
    """sem_conexao=True: nao chegou no servidor (internet, servidor fora).
    status 401: sessao vencida; 409: outra pessoa salvou antes.
    B1.9: temporario=True (junto com sem_conexao): o servidor respondeu, mas
    com 5xx/429 (proxy/Funnel fora, servidor reiniciando, muitos pedidos) - quem
    chama trata como sem conexao (guarda na fila e tenta depois)."""

    def __init__(self, mensagem, status=0, extra=None, sem_conexao=False, temporario=False):
        super().__init__(mensagem)
        self.status, self.extra = status, extra or {}
        self.sem_conexao = sem_conexao or temporario
        self.temporario = temporario


def status_temporario(status):
    """B1.9: 429 e 502/503/504 (proxy/Funnel fora, servidor reiniciando) passam: vale
    tentar de novo depois. 500 nao: e erro do servidor com aquele pedido (repetir nao
    resolve e prenderia a fila nele) - aparece como erro, como antes."""
    return int(status or 0) in (429, 502, 503, 504)


def _erro_http(erro):
    """HTTPError -> ErroServidor (B1.9: 5xx/429 viram 'temporario')."""
    try:
        detalhe = json.loads(erro.read().decode("utf-8"))
        if not isinstance(detalhe, dict):
            detalhe = {}
    except Exception:
        detalhe = {}
    if status_temporario(erro.code):
        return ErroServidor(detalhe.get("erro") or "O servidor não está respondendo agora (%d). "
                            "Tente de novo daqui a pouco." % erro.code,
                            erro.code, detalhe, temporario=True)
    return ErroServidor(detalhe.get("erro") or "O servidor respondeu %d." % erro.code,
                        erro.code, detalhe)


# ============================================================================
#  ARQUIVOS LOCAIS (so a sessao e a fila temporaria)
# ============================================================================

def _pasta_programa():
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber")
    os.makedirs(pasta, exist_ok=True)
    return pasta


def _gravar_json(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = caminho + ".novo"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(dados, fp, ensure_ascii=False)
        fp.flush()
        os.fsync(fp.fileno())          # B1.9: queda de energia nao deixa o arquivo vazio
    os.replace(tmp, caminho)


# ---------------- B1.9: token protegido pelo Windows (DPAPI) ----------------
# O token da sessao (e os de dispositivo) ficam cifrados com a conta do Windows
# (CryptProtectData, escopo do usuario): copiar o servidor.json pra outro PC ou
# outro usuario nao leva a sessao junto. Fora do Windows (testes), texto puro.
PREFIXO_DPAPI = "dpapi:"


def _dpapi(dados, proteger):
    """bytes -> bytes cifrados/decifrados; None se nao der (fora do Windows, erro)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(dados, len(dados))
        entrada = BLOB(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        saida = BLOB()
        funcao = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
        funcao.argtypes = [ctypes.POINTER(BLOB), ctypes.c_void_p, ctypes.c_void_p,
                           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(BLOB)]
        funcao.restype = wintypes.BOOL
        # 0x1 = CRYPTPROTECT_UI_FORBIDDEN (nunca abre janela)
        if not funcao(ctypes.byref(entrada), None, None, None, None, 0x1, ctypes.byref(saida)):
            return None
        try:
            return ctypes.string_at(saida.pbData, saida.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(saida.pbData, ctypes.c_void_p))
    except Exception:
        return None


def proteger_texto(texto):
    if not texto or str(texto).startswith(PREFIXO_DPAPI):
        return texto
    cifrado = _dpapi(str(texto).encode("utf-8"), True)
    if cifrado is None:
        return texto                   # fora do Windows: fica como estava
    return PREFIXO_DPAPI + base64.b64encode(cifrado).decode("ascii")


def revelar_texto(texto):
    """Texto puro (B1.8 e antes) passa direto; cifrado de outro usuario/PC -> None."""
    if not isinstance(texto, str) or not texto.startswith(PREFIXO_DPAPI):
        return texto
    try:
        claro = _dpapi(base64.b64decode(texto[len(PREFIXO_DPAPI):]), False)
        return claro.decode("utf-8") if claro is not None else None
    except (ValueError, UnicodeDecodeError):
        return None


def _segredos_da_sessao(dados, funcao):
    dados = dict(dados)
    if dados.get("token"):
        dados["token"] = funcao(dados["token"])
        if dados["token"] is None:
            dados.pop("token")
    if isinstance(dados.get("dispositivos"), dict):
        dados["dispositivos"] = {u: v for u, v in ((u, funcao(t)) for u, t in
                                                   dados["dispositivos"].items()) if v}
    return dados


def _tem_texto_puro(dados):
    valores = [dados.get("token")] + list((dados.get("dispositivos") or {}).values()
                                          if isinstance(dados.get("dispositivos"), dict) else [])
    return any(isinstance(v, str) and v and not v.startswith(PREFIXO_DPAPI) for v in valores)


def ler_sessao():
    try:
        with open(os.path.join(_pasta_programa(), "servidor.json"), encoding="utf-8") as fp:
            dados = json.load(fp)
    except (OSError, ValueError):
        return {}
    if not isinstance(dados, dict):
        return {}
    claro = _segredos_da_sessao(dados, revelar_texto)
    if _tem_texto_puro(dados) and sys.platform == "win32":
        try:
            gravar_sessao(claro)       # B1.9: token antigo em texto puro: regrava cifrado
        except OSError:
            pass
    return claro


def gravar_sessao(dados):
    _gravar_json(os.path.join(_pasta_programa(), "servidor.json"),
                 _segredos_da_sessao(dados, proteger_texto))


def _dispositivo_de(sessao, url):
    """Token de dispositivo deste PC PARA ESTE servidor (nunca manda o de um
    servidor pra outro)."""
    por_url = sessao.get("dispositivos")
    return por_url.get(url) if isinstance(por_url, dict) else None


def _com_dispositivo(sessao, url, token):
    por_url = dict(sessao.get("dispositivos") or {}) if isinstance(sessao.get("dispositivos"), dict) else {}
    if token:
        por_url[url] = token
    sessao = dict(sessao, dispositivos=por_url)
    sessao.pop("dispositivo", None)      # formato da B1.1 (um token so, sem servidor)
    return sessao


def normalizar_url(url):
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    partes = urllib.parse.urlparse(url)
    if partes.scheme in ("http", "https") and partes.hostname and not partes.port \
            and partes.scheme == "http":
        url = "%s:8765" % url
    return url


# ============================================================================
#  CONEXAO
# ============================================================================

class Conexao:
    def __init__(self, url, token=None, info=None):
        self.url = normalizar_url(url)
        self.token = token
        self.info = info or {}          # usuario, nome, empresa, empresa_nome

    # ---------------- baixo nivel ----------------
    def pedir(self, metodo, caminho, dados=None):
        corpo = None if dados is None else json.dumps(dados, ensure_ascii=False).encode("utf-8")
        cab = {"Accept": "application/json"}
        if corpo is not None:
            cab["Content-Type"] = "application/json; charset=utf-8"
        if self.token:
            cab["Authorization"] = "Bearer " + self.token
        pedido = urllib.request.Request(self.url + caminho, data=corpo, headers=cab,
                                        method=metodo)
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resp:
                return json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as erro:
            raise _erro_http(erro)
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as erro:
            motivo = getattr(erro, "reason", erro)
            raise ErroServidor("Sem conexão com o servidor %s (%s)." % (self.url, motivo),
                               sem_conexao=True)

    def pedir_bruto(self, metodo, caminho, corpo=None, tipo="application/octet-stream"):
        """B0.86: manda/recebe bytes (imagens). Devolve os bytes da resposta."""
        cab = {"Content-Type": tipo} if corpo is not None else {}
        if self.token:
            cab["Authorization"] = "Bearer " + self.token
        pedido = urllib.request.Request(self.url + caminho, data=corpo, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE * 4) as resp:
                return resp.read()
        except urllib.error.HTTPError as erro:
            raise _erro_http(erro)
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as erro:
            motivo = getattr(erro, "reason", erro)
            raise ErroServidor("Sem conexão com o servidor %s (%s)." % (self.url, motivo),
                               sem_conexao=True)

    # ---------------- imagens dos equipamentos (B0.86) ----------------
    def enviar_imagem(self, bruto):
        """Sobe a imagem (JPG/PNG); devolve o id (sha256.ext, igual ao id_da_imagem)."""
        tipo = "image/png" if tipo_da_imagem(bruto) == "png" else "image/jpeg"
        return json.loads(self.pedir_bruto("POST", "/api/imagens", bruto, tipo).decode("utf-8"))["id"]

    def baixar_imagem(self, iid):
        """Bytes da imagem; fica guardada no computador (a imagem nunca muda)."""
        caminho = caminho_local_imagem(iid)
        if caminho is None:
            raise ErroServidor("Imagem inválida.", 404)
        if os.path.isfile(caminho):
            with open(caminho, "rb") as fp:
                return fp.read()
        bruto = self.pedir_bruto("GET", "/api/imagens/%s" % iid)
        if id_da_imagem(bruto) == iid:
            _gravar_bytes(caminho, bruto)
        return bruto

    # ---------------- sessao ----------------
    @classmethod
    def entrar(cls, url, empresa, usuario, senha):
        c = cls(url)
        salvo = ler_sessao()
        r = c.pedir("POST", "/api/entrar", {"empresa": empresa, "usuario": usuario, "senha": senha,
                                            "dispositivo": _dispositivo_de(salvo, c.url)})
        c.token = r["token"]
        c.info = {k: r.get(k, "") for k in CAMPOS_INFO}
        salvo = _com_dispositivo(salvo, c.url, r.get("dispositivo"))
        gravar_sessao(dict(salvo, **dict(c.info, url=c.url, token=c.token)))
        return c

    @classmethod
    def entrar_email(cls, email, senha, url=None):
        """Login do programa (B0.41): e-mail + senha; a empresa sai do dominio."""
        c = cls(url or SERVIDOR_PADRAO)
        salvo = ler_sessao()
        # o token de dispositivo (B1.1, por servidor na B1.2): quem ja entrou deste PC nao e travado
        # por um estranho errando a senha de proposito
        r = c.pedir("POST", "/api/entrar", {"email": (email or "").strip(), "senha": senha,
                                            "dispositivo": _dispositivo_de(salvo, c.url)})
        c.token = r["token"]
        c.info = {k: r.get(k, "") for k in CAMPOS_INFO}
        salvo = _com_dispositivo(salvo, c.url, r.get("dispositivo"))
        gravar_sessao(dict(salvo, **dict(c.info, url=c.url, token=c.token,
                                         email=(email or "").strip().lower())))
        return c

    @classmethod
    def da_sessao_salva(cls):
        """A conexao da ultima vez (sem conferir no servidor), ou None."""
        s = ler_sessao()
        if not s.get("token"):
            return None
        # o endereco e sempre o padrao (o campo do servidor saiu do login)
        return cls(SERVIDOR_PADRAO, s["token"], {k: s.get(k, "") for k in CAMPOS_INFO})

    def sair(self):
        try:
            if self.token:
                self.pedir("POST", "/api/sair", {})
        except ErroServidor:
            pass
        s = ler_sessao()
        s.pop("token", None)
        gravar_sessao(s)
        self.token = None

    def conferir(self):
        """Confere a sessao no servidor (atualiza nome/empresa)."""
        r = self.pedir("GET", "/api/eu")
        self.info.update({k: r.get(k, "") for k in CAMPOS_INFO})
        return r

    def saude(self):
        return self.pedir("GET", "/api/saude")

    # ---------------- contas (B0.41) ----------------
    @classmethod
    def empresa_do_email(cls, email, url=None):
        """Nome da empresa do dominio do e-mail, ou None se nao cadastrado.
        Lanca ErroServidor se nao houver conexao."""
        email = (email or "").strip()
        if "@" not in email or "." not in email.rsplit("@", 1)[1]:
            return None
        try:
            r = cls(url or SERVIDOR_PADRAO).pedir(
                "GET", "/api/empresa-do-email?" + urllib.parse.urlencode({"email": email}))
            return r.get("empresa_nome")
        except ErroServidor as erro:
            if erro.status == 404:
                return None
            raise

    @classmethod
    def empresas(cls, url=None):
        """[{id, nome, dominios}] - as empresas pra escolher no login."""
        return cls(url or SERVIDOR_PADRAO).pedir("GET", "/api/empresas")["empresas"]

    @classmethod
    def criar_conta(cls, nome, email, senha, url=None):
        return cls(url or SERVIDOR_PADRAO).pedir(
            "POST", "/api/contas", {"nome": nome, "email": email, "senha": senha})

    def pedidos(self):
        return self.pedir("GET", "/api/pedidos")["pedidos"]

    def decidir_pedido(self, email, aprovar, papel="tecnico"):
        """(B0.51) aprovar libera como "gestor" ou "tecnico" """
        return self.pedir("POST", "/api/pedidos/%s" % ("aprovar" if aprovar else "recusar"),
                          {"email": email, "papel": papel})

    def ufs_municipios(self):
        """(B0.51) UFs com a lista de municipios no servidor"""
        return self.pedir("GET", "/api/municipios")["ufs"]

    def municipios(self, uf):
        """(B0.51) [{nome, bbox:[sul, oeste, norte, leste]}] da UF"""
        return self.pedir("GET", "/api/municipios/%s" % uf)["municipios"]

    # ---------------- cidades e diagramas ----------------
    def cidades(self):
        cidades = self.pedir("GET", "/api/cidades")["cidades"]
        for c in cidades:
            c.setdefault("titulo", c.get("nome", c["id"]))
        return cidades

    def criar_cidade(self, nome, uf="", tecnicos=None, categoria="cidade"):
        """categoria: "cidade" ou "backbone" (B0.85, aba Backbone)."""
        corpo = {"nome": nome, "uf": uf, "categoria": categoria}
        if tecnicos:
            corpo["tecnicos"] = list(tecnicos)
        return self.pedir("POST", "/api/cidades", corpo)

    def usuarios(self):
        """(B0.50) usuarios ativos da empresa: [{login, nome, papel}]"""
        return self.pedir("GET", "/api/usuarios")["usuarios"]

    def definir_tecnicos(self, cidade_id, tecnicos):
        """(B0.50, admin) quem documenta a cidade: o celular deles baixa sozinho e avisa"""
        return self.pedir("POST", "/api/cidades/%s/tecnicos" % cidade_id, {"tecnicos": list(tecnicos)})

    def renomear_cidade(self, cidade_id, nome, uf=""):
        return self.pedir("POST", "/api/cidades/%s/renomear" % cidade_id, {"nome": nome, "uf": uf})

    def excluir_cidade(self, cidade_id):
        return self.pedir("DELETE", "/api/cidades/%s" % cidade_id)

    def renomear_diagrama(self, cidade_id, diagrama_id, nome):
        return self.pedir("POST", "/api/cidades/%s/diagramas/%s/renomear" % (cidade_id, diagrama_id),
                          {"nome": nome})

    def excluir_diagrama(self, cidade_id, diagrama_id):
        return self.pedir("DELETE", "/api/cidades/%s/diagramas/%s" % (cidade_id, diagrama_id))

    # B0.87: fotos do local (POP/CEO/CTO), anexadas pela tela inicial
    def anexar_imagem_local(self, cidade_id, diagrama_id, info):
        return self.pedir("POST", "/api/cidades/%s/diagramas/%s/imagens" % (cidade_id, diagrama_id),
                          {"imagem": info})["imagens"]

    def remover_imagem_local(self, cidade_id, diagrama_id, iid):
        return self.pedir("DELETE", "/api/cidades/%s/diagramas/%s/imagens/%s"
                          % (cidade_id, diagrama_id, iid))["imagens"]

    # B0.88: observacao do local (todos os itens do mapa)
    def observacao_local(self, cidade_id, diagrama_id, texto):
        return self.pedir("PUT", "/api/cidades/%s/diagramas/%s/observacao" % (cidade_id, diagrama_id),
                          {"texto": texto})

    def diagramas(self, cidade_id):
        return self.pedir("GET", "/api/cidades/%s/diagramas" % cidade_id)["diagramas"]

    # ---- B0.89: tracados da cidade (linhas importadas de KML/KMZ) ----
    def tracados(self, cidade_id):
        return self.pedir("GET", "/api/cidades/%s/tracados" % cidade_id)["tracados"]

    def adicionar_tracados(self, cidade_id, lista):
        return self.pedir("POST", "/api/cidades/%s/tracados" % cidade_id, {"tracados": lista})

    def alterar_tracado(self, cidade_id, tracado_id, **campos):
        return self.pedir("PUT", "/api/cidades/%s/tracados/%s" % (cidade_id, tracado_id), campos)["tracados"]

    def remover_tracados(self, cidade_id, ids):
        return self.pedir("POST", "/api/cidades/%s/tracados/remover" % cidade_id, {"ids": list(ids)})["tracados"]

    def criar_diagrama(self, cidade_id, nome, conteudo):
        return self.pedir("POST", "/api/cidades/%s/diagramas" % cidade_id,
                          {"nome": nome, "conteudo": conteudo})

    def abrir(self, cidade_id, diagrama_id):
        return self.pedir("GET", "/api/cidades/%s/diagramas/%s" % (cidade_id, diagrama_id))

    def salvar(self, cidade_id, diagrama_id, conteudo, versao_base, forcar=False):
        return self.pedir("PUT", "/api/cidades/%s/diagramas/%s" % (cidade_id, diagrama_id),
                          {"conteudo": conteudo, "versao_base": versao_base, "forcar": forcar,
                           "com_imagens": True})       # B0.86: conheco "imagens" no equipamento


# ============================================================================
#  IMAGENS (B0.86): o nome e o sha256 do conteudo - o programa sabe o id antes
#  de enviar, entao sem internet a imagem ja entra no diagrama e sobe depois
# ============================================================================

ASSINATURAS_IMAGEM = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}
_ID_IMAGEM = re.compile(r"[0-9a-f]{64}\.(jpg|png)")


def tipo_da_imagem(bruto):
    for ext, assinatura in ASSINATURAS_IMAGEM.items():
        if bruto.startswith(assinatura):
            return ext
    return None


def id_da_imagem(bruto):
    ext = tipo_da_imagem(bruto)
    return "%s.%s" % (hashlib.sha256(bruto).hexdigest(), ext) if ext else None


def _pasta_imagens():
    return os.path.join(_pasta_programa(), "imagens")


def caminho_local_imagem(iid):
    """Onde a imagem fica no computador (None se o id nao for valido)."""
    return os.path.join(_pasta_imagens(), iid) if _ID_IMAGEM.fullmatch(iid or "") else None


def _gravar_bytes(caminho, bruto):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = caminho + ".novo"
    with open(tmp, "wb") as fp:
        fp.write(bruto)
    os.replace(tmp, caminho)


def guardar_imagem_local(bruto, enviar_depois=False):
    """Copia no computador; com enviar_depois fica marcada pra subir. Devolve o id."""
    iid = id_da_imagem(bruto)
    if not iid:
        raise ValueError("Só imagens JPG ou PNG.")
    _gravar_bytes(caminho_local_imagem(iid), bruto)
    if enviar_depois:
        _gravar_bytes(os.path.join(_pasta_imagens(), "enviar", iid), b"")
    return iid


def imagens_pendentes():
    pasta = os.path.join(_pasta_imagens(), "enviar")
    return sorted(n for n in os.listdir(pasta) if _ID_IMAGEM.fullmatch(n)) \
        if os.path.isdir(pasta) else []


def _tirar_marca_imagem(iid):
    try:
        os.remove(os.path.join(_pasta_imagens(), "enviar", iid))
    except OSError:
        pass


def enviar_imagens_pendentes(conexao, avisos=None):
    """Sobe as imagens anexadas sem internet. False se parou por falta de
    conexao (ou sessao vencida) - ai os diagramas esperam tambem.
    B1.9: a marca "enviar" so sai quando a imagem subiu (ou quando a copia
    local sumiu/esta estragada e o servidor recusou: nao ha o que reenviar).
    5xx/429/timeout/413 deixam a marca pra tentar de novo; o 413 (grande demais
    pro servidor) vai em avisos."""
    for iid in imagens_pendentes():
        try:
            with open(caminho_local_imagem(iid), "rb") as fp:
                bruto = fp.read()
        except OSError:
            _tirar_marca_imagem(iid)   # a copia sumiu: nao ha o que enviar
            continue
        try:
            conexao.enviar_imagem(bruto)
        except ErroServidor as erro:
            if erro.sem_conexao or erro.status == 401:
                return False
            if erro.status == 413:
                if avisos is not None:
                    avisos.append("A imagem %s é grande demais para o servidor (%.1f MB): "
                                  "continua guardada neste PC." % (iid[:12], len(bruto) / 1048576.0))
                continue
            if 400 <= erro.status < 500 and erro.status != 408 and id_da_imagem(bruto) != iid:
                _tirar_marca_imagem(iid)   # recusada E a copia daqui esta estragada
            elif avisos is not None:
                avisos.append("A imagem %s não subiu (%s): tento de novo depois." % (iid[:12], erro))
            continue
        _tirar_marca_imagem(iid)
    return True


# ============================================================================
#  FILA DE ENVIO (sem conexao: guarda e envia depois)
# ============================================================================

def _pasta_pendentes():
    return os.path.join(_pasta_programa(), "pendentes")


def _nome_pendente(cidade_id, diagrama_id):
    return "%s__%s.json" % (cidade_id, diagrama_id)


# B1.9: a sincronizacao roda numa thread e o "Salvar" sem conexao grava na
# mesma fila: a trava impede apagar um arquivo que acabou de ser regravado
TRAVA_FILA = threading.Lock()


def enfileirar(cidade_id, diagrama_id, conteudo, versao_base, titulo="", cidade_titulo=""):
    """Levanta OSError se nao der pra gravar (disco cheio...)."""
    with TRAVA_FILA:
        _gravar_json(os.path.join(_pasta_pendentes(), _nome_pendente(cidade_id, diagrama_id)),
                     {"cidade": cidade_id, "diagrama": diagrama_id, "conteudo": conteudo,
                      "versao_base": versao_base, "titulo": titulo, "cidade_titulo": cidade_titulo,
                      "quando": time.strftime("%Y-%m-%d %H:%M:%S")})


def _ler_pendente(caminho):
    """(item, sha256 dos bytes) - o hash diz depois se o arquivo mudou."""
    with open(caminho, "rb") as fp:
        bruto = fp.read()
    item = json.loads(bruto.decode("utf-8"))
    if not isinstance(item, dict):
        raise ValueError("pendente invalido")
    return item, hashlib.sha256(bruto).hexdigest()


def pendentes():
    pasta = _pasta_pendentes()
    itens = []
    for nome in sorted(os.listdir(pasta)) if os.path.isdir(pasta) else []:
        if not nome.endswith(".json"):
            continue
        try:
            with TRAVA_FILA:
                item, assinatura = _ler_pendente(os.path.join(pasta, nome))
            item["_arquivo"] = os.path.join(pasta, nome)
            item["_assinatura"] = assinatura
            itens.append(item)
        except (OSError, ValueError):
            pass
    return itens


def _tirar_se_nao_mudou(item, versao_nova=None):
    """B1.9: apaga o arquivo da fila so se ainda e o mesmo que foi enviado.
    Se foi regravado no meio do envio (Salvar sem conexao de novo), fica; e se
    a versao nova partiu da mesma base, passa a partir da versao que acabou de
    subir (senao viraria uma copia "enviado depois" sem precisar)."""
    with TRAVA_FILA:
        try:
            atual, assinatura = _ler_pendente(item["_arquivo"])
        except (OSError, ValueError):
            return
        if assinatura == item.get("_assinatura"):
            try:
                os.remove(item["_arquivo"])
            except OSError:
                pass
        elif versao_nova and atual.get("versao_base") == item.get("versao_base"):
            try:
                _gravar_json(item["_arquivo"], dict(atual, versao_base=versao_nova))
            except OSError:
                pass


def pendente_de(cidade_id, diagrama_id):
    for item in pendentes():
        if item.get("cidade") == cidade_id and item.get("diagrama") == diagrama_id:
            return item
    return None


def tirar_da_fila(cidade_id, diagrama_id):
    with TRAVA_FILA:
        try:
            os.remove(os.path.join(_pasta_pendentes(), _nome_pendente(cidade_id, diagrama_id)))
        except OSError:
            pass


def enviar_pendentes(conexao):
    """Tenta mandar o que ficou guardado. Se alguem salvou o mesmo diagrama
    enquanto isso, NADA se perde: a versao guardada vira uma copia
    '<nome> (enviado depois)' na mesma cidade.
    Devolve {'enviados': [...], 'copias': [...], 'falhou': bool}."""
    resultado = {"enviados": [], "copias": [], "falhou": False, "detalhes": [], "avisos": []}
    if not enviar_imagens_pendentes(conexao, resultado["avisos"]):   # B0.86: as imagens sobem antes
        resultado["falhou"] = True
        return resultado
    for item in pendentes():
        versao_nova = None
        try:
            r = conexao.salvar(item["cidade"], item["diagrama"], item["conteudo"],
                               item["versao_base"])
            versao_nova = r.get("versao")
            resultado["enviados"].append(item.get("titulo") or item["diagrama"])
            resultado["detalhes"].append({"cidade": item["cidade"], "diagrama": item["diagrama"],
                                          "versao": r.get("versao")})
        except ErroServidor as erro:
            if erro.sem_conexao or erro.status == 401:
                resultado["falhou"] = True
                break
            if erro.status in (409, 404):
                nome = "%s (enviado depois %s)" % (item.get("titulo") or item["diagrama"],
                                                   time.strftime("%d-%m %H%M"))
                try:
                    conexao.criar_diagrama(item["cidade"], nome, item["conteudo"])
                    resultado["copias"].append(nome)
                except ErroServidor:
                    resultado["falhou"] = True
                    break
            else:
                resultado["falhou"] = True
                break
        _tirar_se_nao_mudou(item, versao_nova)
    return resultado
