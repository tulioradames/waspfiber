# -*- coding: utf-8 -*-
"""Localizacao do diagrama no mapa (B0.34 / B0.35).

Cada rede (.wasp.json) e um LOCAL do campo - um POP, uma caixa de emenda
(CEO) ou uma CTO - com coordenada. Este modulo tem:

- ler_coordenada(): entende o que a pessoa cola - "-23.55, -46.63", o link
  do Google Maps, ou o formato do Google Earth (23°33'01.8"S 46°38'00.0"W);
- os links pra abrir o ponto no Google Maps e no Google Earth (navegador);
- MapaWidget: um mapa de verdade dentro do programa, com arrastar, zoom na
  roda e clique pra marcar o ponto;
- buscar_endereco() / endereco_do_ponto(): busca de endereco (Nominatim).

FONTES DO MAPA
- Ruas do OpenStreetMap e satelite da Esri, sem chave e sem custo pra quem
  usa. (Proximo passo: o servidor de mapas do proprio WaspFiber.)

So biblioteca padrao (tkinter + urllib): o PNG e lido pelo proprio Tk.
"""

import base64
import colorsys
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

import tkinter as tk

AGENTE = "WaspFiber/B0.35 (diagramas FTTX; desktop)"
VERDE_PETROLEO = "#087f75"

# tipos de local que um diagrama pode ser
TIPOS_LOCAL = (("POP", "POP"), ("CEO", "CEO"), ("CTO", "CTO"),
               # B0.88: itens do mapa sem diagrama de fusao (so observacao e fotos)
               ("RESERVA", "Reserva Técnica"), ("FALHA", "Falha"),
               # B1.8: o poste e onde CEO, CTO e Reserva Tecnica ficam presas
               ("POSTE", "Poste"))
ROTULO_TIPO_LOCAL = dict(TIPOS_LOCAL)
# B1.8: o que pode ser vinculado a um poste (a localizacao passa a ser a do poste)
TIPOS_NO_POSTE = ("CEO", "CTO", "RESERVA")

ZOOM_MIN, ZOOM_MAX = 3, 19
TAM_TILE = 256
_RAIO_TERRA_M = 6378137.0
_LIMITE_MERC = math.pi * _RAIO_TERRA_M      # 20037508.34 m

FONTES = {
    "mapa": {"rotulo": "Mapa", "zoom_max": 19,
             "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
             "credito": "© colaboradores do OpenStreetMap"},
    # zoom 18 e o maximo confiavel do satelite: no 19 a Esri nao tem foto em
    # muitos lugares (responde erro) - B0.43
    "satelite": {"rotulo": "Satélite", "zoom_max": 18,
                 # o servico de tiles da Esri entrega JPEG (o Tk nao le sem
                 # PIL); o "export" da mesma camada entrega PNG do mesmo recorte
                 "url": ("https://server.arcgisonline.com/ArcGIS/rest/services/"
                         "World_Imagery/MapServer/export?bbox={bbox}&bboxSR=3857"
                         "&imageSR=3857&size=256,256&format=png&f=image"),
                 "credito": "Imagens © Esri, Maxar, Earthstar Geographics"},
}
# B0.54: mapa escuro = as mesmas ruas do OSM com as cores trocadas aqui no
# programa (sem servico de terceiros, sem chave). Ver escurecer_png().
FONTES["escuro"] = {"rotulo": "Mapa escuro", "zoom_max": 19, "base": "mapa",
                    "credito": FONTES["mapa"]["credito"]}
FONTES_DISPONIVEIS = ("mapa", "escuro", "satelite")


# ============================================================================
#  MAPA ESCURO
# ============================================================================

def _cor_escura(r, g, b):
    """Claro vira escuro e escuro vira claro, mantendo o tom (agua continua
    azulada, parque esverdeado). O fundo do OSM (#f2efe9) cai perto do
    fundo do programa; as ruas brancas ficam um pouco acima dele."""
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    if l >= 0.93:
        nl = 0.075 + (l - 0.93) / 0.07 * 0.17
    else:
        nl = 0.075 + (0.93 - l) / 0.93 * 0.78
    nr, ng, nb = colorsys.hls_to_rgb(h, max(0.0, min(1.0, nl)), s * 0.45)
    return bytes((int(nr * 255 + 0.5), int(ng * 255 + 0.5), int(nb * 255 + 0.5)))


def _pedacos_png(dados):
    pos = 8
    while pos + 8 <= len(dados):
        tam = int.from_bytes(dados[pos:pos + 4], "big")
        tipo = dados[pos + 4:pos + 8]
        yield tipo, dados[pos + 8:pos + 8 + tam]
        pos += 12 + tam


def _montar_png(pedacos):
    saida = [b"\x89PNG\r\n\x1a\n"]
    for tipo, corpo in pedacos:
        saida.append(len(corpo).to_bytes(4, "big") + tipo + corpo
                     + zlib.crc32(tipo + corpo).to_bytes(4, "big"))
    return b"".join(saida)


def _desfiltrar(cru, largura, altura, bpp):
    linha_tam = largura * bpp
    saida = bytearray()
    anterior = bytearray(linha_tam)
    pos = 0
    for _ in range(altura):
        filtro = cru[pos]
        linha = bytearray(cru[pos + 1:pos + 1 + linha_tam])
        pos += 1 + linha_tam
        for i in range(linha_tam):
            a = linha[i - bpp] if i >= bpp else 0
            b = anterior[i]
            if filtro == 1:
                linha[i] = (linha[i] + a) & 255
            elif filtro == 2:
                linha[i] = (linha[i] + b) & 255
            elif filtro == 3:
                linha[i] = (linha[i] + ((a + b) >> 1)) & 255
            elif filtro == 4:
                c = anterior[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                linha[i] = (linha[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        saida += linha
        anterior = linha
    return saida


def escurecer_png(dados):
    """Versao escura de um tile PNG. Tile com paleta (o OSM manda assim):
    so troca as ate 256 cores da paleta - instantaneo. RGB/RGBA de 8 bits:
    troca pixel a pixel (mais lento, com cache das cores). Outro formato
    volta como veio."""
    pedacos = list(_pedacos_png(dados))
    if not pedacos or pedacos[0][0] != b"IHDR":
        return dados
    ihdr = pedacos[0][1]
    largura, altura = int.from_bytes(ihdr[0:4], "big"), int.from_bytes(ihdr[4:8], "big")
    bits, tipo, entrelacado = ihdr[8], ihdr[9], ihdr[12]
    if tipo == 3:
        novos = []
        for nome, corpo in pedacos:
            if nome == b"PLTE":
                corpo = b"".join(_cor_escura(*corpo[i:i + 3]) for i in range(0, len(corpo) - 2, 3))
            novos.append((nome, corpo))
        return _montar_png(novos)
    if bits != 8 or tipo not in (2, 6) or entrelacado:
        return dados
    bpp = 3 if tipo == 2 else 4
    cru = zlib.decompress(b"".join(c for n, c in pedacos if n == b"IDAT"))
    px = _desfiltrar(cru, largura, altura, bpp)
    cache = {}
    for i in range(0, len(px), bpp):
        rgb = bytes(px[i:i + 3])
        nova = cache.get(rgb)
        if nova is None:
            nova = cache[rgb] = _cor_escura(*rgb)
        px[i:i + 3] = nova
    linha_tam = largura * bpp
    cru = b"".join(b"\0" + bytes(px[y * linha_tam:(y + 1) * linha_tam]) for y in range(altura))
    return _montar_png([(b"IHDR", ihdr), (b"IDAT", zlib.compress(cru, 6)), (b"IEND", b"")])


# ============================================================================
#  COORDENADAS
# ============================================================================

def _valida(lat, lon):
    if lat is None or lon is None:
        return None
    if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
        return (round(lat, 7), round(lon, 7))
    return None


_NUM = r"[-+]?\d{1,3}(?:\.\d+)?"


def _dms_para_graus(graus, minutos, segundos, hemisferio):
    valor = abs(float(graus)) + float(minutos or 0) / 60.0 + float(segundos or 0) / 3600.0
    if hemisferio.upper() in ("S", "W", "O") or str(graus).strip().startswith("-"):
        valor = -valor
    return valor


# graus + minutos (podem ter decimais: 23°33.03') + segundos opcionais;
# so espaco entre eles tambem vale (23 33 1.8)
_CORPO_DMS = (r"(\d{1,3})(?:\s*[°º:]\s*|\s+)(\d{1,3}(?:[.,]\d+)?)(?:\s*['′:]\s*|\s+)?"
              r"(?:(\d{1,3}(?:[.,]\d+)?)\s*(?:\"|″|''|′′)?)?")


def _par_por_hemisferio(partes, ler):
    """Duas leituras (hemisferio + valores) -> (lat, lon); None se nao for
    uma N/S e outra L/O, ou se minutos/segundos passarem de 59."""
    valores = {}
    for parte in partes:
        hem, v = ler(parte)
        if v is None:
            return None
        valores["lat" if hem.upper() in "NS" else "lon"] = v
    if "lat" in valores and "lon" in valores:
        return _valida(valores["lat"], valores["lon"])
    return None


def _ler_dms(hem, g, m, seg):
    m = float(m.replace(",", "."))
    seg = float(seg.replace(",", ".")) if seg else 0.0
    if m >= 60 or seg >= 60:
        return hem, None             # 23 75 99 S nao e coordenada
    return hem, _dms_para_graus(g, m, seg, hem)


def _ler_texto(s):
    """Coordenada escrita (sem ser link): decimal, virgula decimal, DMS."""
    # graus, minutos, segundos + hemisferio depois (23°33'01.8"S) ou antes (S 23° 33' 01.8")
    partes = re.findall(_CORPO_DMS + r"\s*([NSEWLO])\b", s, flags=re.IGNORECASE)
    if len(partes) == 2:
        return _par_por_hemisferio(partes, lambda p: _ler_dms(p[3], p[0], p[1], p[2]))
    partes = re.findall(r"\b([NSEWLO])\s*" + _CORPO_DMS, s, flags=re.IGNORECASE)
    if len(partes) == 2:
        return _par_por_hemisferio(partes, lambda p: _ler_dms(p[0], p[1], p[2], p[3]))

    # graus decimais com hemisferio: 23.55 S 46.63 W  /  S 23.55 W 46.63
    decimal = lambda g, hem: (hem, _dms_para_graus(g.replace(",", "."), 0, 0, hem))
    partes = re.findall(r"(\d{1,3}(?:[.,]\d+)?)\s*°?\s*([NSEWLO])\b", s, flags=re.IGNORECASE)
    if len(partes) == 2:
        return _par_por_hemisferio(partes, lambda p: decimal(*p))
    partes = re.findall(r"\b([NSEWLO])\s*(\d{1,3}(?:[.,]\d+)?)\s*°?(?![\d.,])", s,
                        flags=re.IGNORECASE)
    if len(partes) == 2:
        return _par_por_hemisferio(partes, lambda p: decimal(p[1], p[0]))

    # dois numeros decimais com ponto: "-23.55, -46.63" / "-23.55 -46.63" / "-23.55°, -46.63°"
    achado = re.fullmatch(r"\(?\s*(" + _NUM + r")\s*°?\s*[,;\s]\s*(" + _NUM + r")\s*°?\s*\)?", s)
    if achado:
        return _valida(float(achado.group(1)), float(achado.group(2)))
    # virgula decimal (jeito brasileiro): "-23,55 -46,63" / "-23,55; -46,63" / "-23,55, -46,63"
    achado = re.fullmatch(r"([-+]?\d{1,3},\d+)\s*°?\s*(?:[;,]\s*|\s+)([-+]?\d{1,3},\d+)\s*°?", s)
    if achado:
        return _valida(float(achado.group(1).replace(",", ".")),
                       float(achado.group(2).replace(",", ".")))
    return None


def ler_coordenada(texto):
    """(lat, lon) a partir do que a pessoa colar, ou None se nao entender.

    Aceita: "-23.5505, -46.6333" | "-23,5505 -46,6333" (virgula decimal) |
    links do Google Maps (/place/lat,lon  /  !3dlat!4dlon  /  ?q=lat,lon  /
    @lat,lon,17z) | geo:lat,lon |
    graus-minutos-segundos do Google Earth: 23°33'01.8"S 46°38'00.0"W
    (tambem com O de oeste, minutos com decimais, hemisferio antes e sem
    os simbolos: 23 33 1.8 S 46 38 0 W)."""
    if not texto:
        return None
    # U+2212 (sinal de menos tipografico) vem de PDF e planilha
    s = urllib.parse.unquote(str(texto)).replace("\u2212", "-").strip()

    # rota (/maps/dir/): o @ e so o centro da tela, nao um ponto da rota;
    # melhor nao entender do que marcar o lugar errado
    if re.search(r"/maps/dir/", s):
        return None
    # link do Google Maps: o ponto marcado (!3d!4d) vale mais que o centro (@)
    achado = re.search(r"!3d(" + _NUM + r")!4d(" + _NUM + r")", s)
    if achado:
        return _valida(float(achado.group(1)), float(achado.group(2)))
    # /maps/place/<coordenada>/@centro: o lugar e o do caminho; o @ fica
    # a centenas de metros quando a pessoa arrastou o mapa
    achado = re.search(r"/maps/(?:place|search)/([^/@?]+)", s)
    if achado:
        ponto = _ler_texto(achado.group(1).replace("+", " ").strip())
        if ponto:
            return ponto
    achado = re.search(r"[?&](?:q|query|ll|center|destination)=(?:loc:)?\s*(" + _NUM
                       + r")\s*,\s*(" + _NUM + r")", s)
    if achado:
        return _valida(float(achado.group(1)), float(achado.group(2)))
    achado = re.match(r"geo:(" + _NUM + r"),(" + _NUM + r")", s, flags=re.IGNORECASE)
    if achado:
        return _valida(float(achado.group(1)), float(achado.group(2)))
    achado = re.search(r"@(" + _NUM + r"),(" + _NUM + r")", s)
    if achado:
        return _valida(float(achado.group(1)), float(achado.group(2)))
    return _ler_texto(s)


def formatar_coordenada(lat, lon):
    """'-23.550520, -46.633308' - o formato que o Google Maps aceita colado."""
    return "%.6f, %.6f" % (lat, lon)


def formatar_dms(lat, lon):
    """23°33'01.9"S  46°38'00.0"W - como o Google Earth mostra."""
    def um(valor, pos, neg):
        hem = pos if valor >= 0 else neg
        valor = abs(valor)
        g = int(valor)
        m = int((valor - g) * 60)
        s = (valor - g - m / 60.0) * 3600
        if s >= 59.95:
            s, m = 0.0, m + 1
        if m >= 60:
            m, g = 0, g + 1
        return "%d°%02d'%04.1f\"%s" % (g, m, s, hem)
    return "%s  %s" % (um(lat, "N", "S"), um(lon, "E", "W"))


def link_google_maps(lat, lon):
    return "https://www.google.com/maps/search/?api=1&query=%.7f,%.7f" % (lat, lon)


def link_google_earth(lat, lon, altitude_m=300):
    # @lat,lon,altitude do terreno(a),distancia da camera(d),fov(y),rumo(h),inclinacao(t)
    return ("https://earth.google.com/web/@%.7f,%.7f,0a,%dd,35y,0h,0t,0r"
            % (lat, lon, altitude_m))


def local_vazio():
    return {"tipo": "", "nome": "", "endereco": "", "cidade": "", "lat": None,
            "lon": None, "obs": "", "poste": ""}


def normalizar_local(dados):
    """Dicionario do local sempre com todas as chaves (redes antigas nao tem)."""
    base = local_vazio()
    if isinstance(dados, dict):
        for chave in base:
            if chave in dados and dados[chave] is not None:
                base[chave] = dados[chave]
    for chave in ("lat", "lon"):
        try:
            base[chave] = None if base[chave] in ("", None) else float(base[chave])
        except (TypeError, ValueError):
            base[chave] = None
    if _valida(base["lat"], base["lon"]) is None:
        base["lat"] = base["lon"] = None
    if base["tipo"] not in ROTULO_TIPO_LOCAL:
        base["tipo"] = ""
    for chave in ("nome", "endereco", "cidade", "obs", "poste"):
        base[chave] = str(base[chave] or "").strip()
    # B1.8: so CEO, CTO e Reserva Tecnica ficam num poste
    if base["tipo"] not in TIPOS_NO_POSTE:
        base["poste"] = ""
    return base


def local_preenchido(local):
    local = normalizar_local(local)
    return bool(local["tipo"] or local["nome"] or local["endereco"] or local["cidade"]
                or local["lat"] is not None)


def resumo_local(local, com_coordenada=True):
    """'CTO · CTO-Bairro-01 · -23.550520, -46.633308' (vazio se nada definido)."""
    local = normalizar_local(local)
    partes = []
    if local["tipo"]:
        partes.append(local["tipo"])
    if local["nome"]:
        partes.append(local["nome"])
    if local["cidade"]:
        partes.append(local["cidade"])
    if com_coordenada and local["lat"] is not None:
        partes.append(formatar_coordenada(local["lat"], local["lon"]))
    return "  ·  ".join(partes)


# ============================================================================
#  PROJECAO (Web Mercator, a mesma do Google/OSM)
# ============================================================================

def latlon_para_pixel(lat, lon, zoom):
    """Pixel 'do mundo' no zoom dado (o mundo inteiro tem 256 * 2^zoom px)."""
    lat = max(-85.05112878, min(85.05112878, lat))
    n = TAM_TILE * (2 ** zoom)
    x = (lon + 180.0) / 360.0 * n
    rad = math.radians(lat)
    y = (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * n
    return x, y


def pixel_para_latlon(x, y, zoom):
    n = TAM_TILE * (2 ** zoom)
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


def bbox_do_tile(x, y, zoom):
    """Recorte do tile em metros (EPSG:3857): minx,miny,maxx,maxy."""
    lado = 2 * _LIMITE_MERC / (2 ** zoom)
    minx = -_LIMITE_MERC + x * lado
    maxy = _LIMITE_MERC - y * lado
    return "%.3f,%.3f,%.3f,%.3f" % (minx, maxy - lado, minx + lado, maxy)


def url_do_tile(fonte, zoom, x, y):
    modelo = FONTES[FONTES[fonte].get("base", fonte)]["url"]
    return modelo.format(z=zoom, x=x, y=y, bbox=bbox_do_tile(x, y, zoom))


# ============================================================================
#  CONFIGURACAO (ultima vista, fonte preferida)
# ============================================================================

def pasta_cache(base=None):
    base = base or os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    return os.path.join(base, "WaspFiber", "mapa")


def _caminho_config(pasta=None):
    return os.path.join(pasta or pasta_cache(), "config.json")


def ler_config(pasta=None):
    try:
        with open(_caminho_config(pasta), encoding="utf-8") as fp:
            dados = json.load(fp)
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def gravar_config(mudancas, pasta=None):
    """Mescla as mudancas no config.json (None apaga a chave)."""
    dados = ler_config(pasta)
    for chave, valor in mudancas.items():
        if valor is None:
            dados.pop(chave, None)
        else:
            dados[chave] = valor
    try:
        pasta = pasta or pasta_cache()
        os.makedirs(pasta, exist_ok=True)
        tmp = _caminho_config(pasta) + ".novo"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False, indent=1)
        os.replace(tmp, _caminho_config(pasta))
        return True
    except OSError:
        return False


def fontes_disponiveis():
    return FONTES_DISPONIVEIS


def fonte_inicial(tema_escuro=False):
    """A fonte que a pessoa escolheu por ultimo; sem escolha, B0.57: no tema
    escuro (grafite) abre no mapa escuro, pra nao estourar um bloco claro."""
    preferida = ler_config().get("fonte")
    if preferida in FONTES_DISPONIVEIS:
        return preferida
    return "escuro" if tema_escuro else FONTES_DISPONIVEIS[0]


VISTA_PADRAO = (-15.78, -47.93, 4)    # Brasil inteiro


def ler_ultima_vista(pasta=None):
    try:
        with open(os.path.join(pasta or pasta_cache(), "ultima_vista.json"), encoding="utf-8") as fp:
            d = json.load(fp)
        vista = (float(d["lat"]), float(d["lon"]), int(d["zoom"]))
        if _valida(vista[0], vista[1]) and ZOOM_MIN <= vista[2] <= ZOOM_MAX:
            return vista
    except Exception:
        pass
    return VISTA_PADRAO


def gravar_ultima_vista(lat, lon, zoom, pasta=None):
    try:
        pasta = pasta or pasta_cache()
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, "ultima_vista.json"), "w", encoding="utf-8") as fp:
            json.dump({"lat": lat, "lon": lon, "zoom": zoom}, fp)
    except OSError:
        pass


# ============================================================================
#  REDE (tiles, busca de endereco) - fora da thread da tela
# ============================================================================

class ErroMapa(Exception):
    """Erro do servidor do mapa, ja com a mensagem pra pessoa.
    sem_imagem=True: o servidor respondeu, so nao tem foto desse pedaco/zoom
    (nao e falta de conexao)."""

    def __init__(self, mensagem, sem_imagem=False):
        super().__init__(mensagem)
        self.sem_imagem = sem_imagem


def _pedir(url, dados=None, tempo=15):
    cabecalho = {"User-Agent": AGENTE, "Accept-Language": "pt-BR,pt;q=0.9"}
    if dados is not None:
        cabecalho["Content-Type"] = "application/json"
        dados = json.dumps(dados).encode("utf-8")
    pedido = urllib.request.Request(url, data=dados, headers=cabecalho,
                                    method="POST" if dados is not None else "GET")
    with urllib.request.urlopen(pedido, timeout=tempo) as resposta:
        return resposta.read()


_baixar = _pedir


def baixar_tile(fonte, zoom, x, y, pasta=None):
    """Bytes PNG do tile: do cache em disco ou da internet."""
    caminho = os.path.join(pasta or pasta_cache(), fonte, str(zoom), str(x), "%d.png" % y)
    if os.path.exists(caminho):
        with open(caminho, "rb") as fp:
            dados = fp.read()
        if dados[:4] == b"\x89PNG":
            return dados
    base = FONTES.get(fonte, {}).get("base")
    if base:
        # o escuro sai do tile normal (que fica no cache dele tambem)
        dados = escurecer_png(baixar_tile(base, zoom, x, y, pasta))
        try:
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
            with open(caminho, "wb") as fp:
                fp.write(dados)
        except OSError:
            pass
        return dados
    try:
        dados = _pedir(url_do_tile(fonte, zoom, x, y))
    except urllib.error.HTTPError as erro:
        # o servidor respondeu, so nao tem imagem desse pedaco/zoom: nao e falta
        # de conexao (o mapa mostra a imagem ampliada do zoom anterior)
        raise ErroMapa("sem imagem neste zoom (%s)" % erro.code, sem_imagem=True)
    if dados[:4] != b"\x89PNG":
        raise ErroMapa("sem imagem neste zoom", sem_imagem=True)
    try:
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        with open(caminho, "wb") as fp:
            fp.write(dados)
    except OSError:
        pass
    return dados


def buscar_endereco(texto, limite=6):
    """[(descricao, lat, lon), ...] para um endereco (OpenStreetMap/Nominatim).
    Prioriza o Brasil. Lanca excecao se nao houver conexao."""
    consulta = urllib.parse.urlencode({"q": texto, "format": "jsonv2", "limit": limite,
                                       "countrycodes": "br", "addressdetails": 0})
    dados = json.loads(_pedir("https://nominatim.openstreetmap.org/search?" + consulta)
                       .decode("utf-8"))
    return [(d.get("display_name", ""), float(d["lat"]), float(d["lon"])) for d in dados]


def endereco_do_ponto(lat, lon):
    """(endereco, cidade) do ponto - geocodificacao reversa do Nominatim."""
    consulta = urllib.parse.urlencode({"lat": "%.7f" % lat, "lon": "%.7f" % lon,
                                       "format": "jsonv2", "zoom": 18, "addressdetails": 1})
    d = json.loads(_pedir("https://nominatim.openstreetmap.org/reverse?" + consulta)
                   .decode("utf-8"))
    a = d.get("address") or {}
    rua = a.get("road") or a.get("pedestrian") or a.get("highway") or ""
    numero = a.get("house_number") or ""
    bairro = a.get("suburb") or a.get("neighbourhood") or a.get("quarter") or ""
    cidade = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or ""
    uf = a.get("ISO3166-2-lvl4", "").replace("BR-", "") or a.get("state", "")
    endereco = ", ".join(p for p in ((rua + (", " + numero if numero else "")), bairro) if p)
    cidade_uf = cidade + ((" - " + uf) if (cidade and uf) else "")
    return endereco or d.get("display_name", ""), cidade_uf


# ============================================================================
#  WIDGET DO MAPA
# ============================================================================

class MapaWidget(tk.Canvas):
    """Mapa navegavel: arrastar move, roda do mouse da zoom no cursor e um
    clique (sem arrastar) marca o ponto e chama ao_marcar(lat, lon).

    Rapido de usar (B0.35): 8 downloads em paralelo, os tiles do centro vem
    primeiro, pedidos que sairam da tela sao descartados e, enquanto o tile
    novo nao chega, aparece o do zoom anterior ampliado (nada de quadrado
    vazio).

    baixador(fonte, z, x, y) -> bytes PNG roda nas threads de fundo; nos
    testes da pra trocar por um que nao usa a internet."""

    MAX_IMAGENS = 500
    MAX_PREVIAS = 120
    TRABALHADORES = 8

    def __init__(self, pai, tema, largura=620, altura=440, ao_marcar=None,
                 baixador=None, fonte=None, centro=None, zoom=None, modo="marcar",
                 ao_escolher=None, ao_abrir=None, icones=None, cores=None,
                 ao_escolher_linha=None, ao_vertice=None, ao_clicar_marcador=None, **kw):
        self.tema = tema
        super().__init__(pai, width=largura, height=altura, bg=tema.get("fundo", "#1c1b19"),
                         highlightthickness=1, highlightbackground=tema.get("ui_borda", "#333"),
                         cursor="fleur", **kw)
        vista = ler_ultima_vista()
        self.lat, self.lon = centro if centro else vista[:2]
        self.zoom = zoom if zoom is not None else (17 if centro else vista[2])
        self.fonte = fonte if fonte in FONTES else fonte_inicial(bool(tema.get("escuro")))
        self.zoom = min(self.zoom, self.zoom_max())    # satelite vai so ate o 18
        self.marcador = None                  # (lat, lon)
        self.ao_marcar = ao_marcar
        # B0.44 - modo "ver": mapa da cidade com varios equipamentos (POP/CEO/CTO);
        # clique escolhe, duplo clique abre. modo "marcar": clique marca o ponto.
        self.modo = modo
        self.ao_escolher, self.ao_abrir = ao_escolher, ao_abrir
        self.icones = icones or (lambda tipo: None)     # tipo -> PhotoImage do equipamento
        self.cores = cores or {}                        # tipo -> cor do marcador
        self.marcadores = []                  # [{id, lat, lon, tipo, titulo}]
        # B0.48: cabos entre locais [{id, pontos: [(lat, lon)...], cor, largura, vertices}]
        # e modo "rota": cada clique e um ponto da rota (ao_marcar), sem pino
        self.linhas = []
        self.ao_escolher_linha = ao_escolher_linha
        # B1.8: clique num pino, com a posicao na tela (o poste abre a lista do que tem nele)
        self.ao_clicar_marcador = ao_clicar_marcador
        # B0.90: alterar um tracado no modo "rota" - a linha com "vertices"
        # (True = so os do meio; "todos" = inclusive as pontas) e editavel:
        # ao_vertice(acao, indice, lat, lon) com acao mover/soltar/tirar/inserir
        self.ao_vertice = ao_vertice
        self._vertice = None
        self.escolhido = None
        self._sobre = None
        self.baixador = baixador or baixar_tile
        self.aviso = ""                       # faixa de aviso no alto do mapa
        self._imagens = {}                    # (fonte, z, x, y) -> PhotoImage
        self._ordem = []                      # LRU simples das imagens
        self._previas = {}                    # tile ampliado do zoom anterior
        self._em_andamento = set()
        self._falhas = set()
        self._desejados = []                  # fila: do centro pra borda
        self._desejados_set = set()
        self._cond = threading.Condition()
        self._chegadas = []                   # (chave, bytes ou excecao)
        self._trava_chegadas = threading.Lock()
        self._inicio_arraste = None
        self._arrastou = False
        self._redesenho = None
        self.erro_rede = None
        self._vivo = True
        for _ in range(self.TRABALHADORES):
            threading.Thread(target=self._trabalhador, daemon=True).start()
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", self._duplo)
        self.bind("<Button-3>", self._direito)
        self.bind("<Motion>", self._mover)
        self.bind("<MouseWheel>", self._roda)
        self.bind("<Button-4>", lambda e: self.aplicar_zoom(+1, (e.x, e.y)))
        self.bind("<Button-5>", lambda e: self.aplicar_zoom(-1, (e.x, e.y)))
        self.bind("<Configure>", lambda _e: self.redesenhar())
        self.bind("<Destroy>", self._destruir, add="+")
        self.after(40, self._receber)

    # ---------------- threads de download ----------------
    def _trabalhador(self):
        while True:
            with self._cond:
                while self._vivo and not self._desejados:
                    self._cond.wait()
                if not self._vivo:
                    return
                chave = self._desejados.pop(0)
                self._desejados_set.discard(chave)
                self._em_andamento.add(chave)
            fonte, z, x, y = chave
            try:
                resultado = self.baixador(fonte, z, x, y)
            except Exception as erro:          # sem internet, servidor fora...
                resultado = erro
            with self._trava_chegadas:
                self._chegadas.append((chave, resultado))

    def _pedir_tiles(self, chaves):
        """Troca a fila pelos tiles que a tela precisa agora (ja na ordem:
        do centro pra fora). O que saiu da tela nem e baixado."""
        with self._cond:
            self._desejados = [c for c in chaves if c not in self._em_andamento]
            self._desejados_set = set(self._desejados)
            if self._desejados:
                self._cond.notify_all()

    def _receber(self):
        if not self._vivo:
            return
        with self._trava_chegadas:
            chegadas, self._chegadas = self._chegadas, []
        chegou = False
        for chave, resultado in chegadas:
            with self._cond:
                self._em_andamento.discard(chave)
            if isinstance(resultado, Exception):
                self._falhas.add(chave)
                if not getattr(resultado, "sem_imagem", False):
                    self.erro_rede = str(resultado)     # so falta de conexao avisa
                chegou = True
                continue
            try:
                imagem = tk.PhotoImage(master=self,
                                       data=base64.b64encode(resultado).decode("ascii"))
            except tk.TclError:
                self._falhas.add(chave)
                continue
            self._guardar_imagem(chave, imagem)
            self._previas.pop(chave, None)
            self.erro_rede = None
            chegou = True
        if chegou:
            self.redesenhar()
        self.after(40, self._receber)

    def _guardar_imagem(self, chave, imagem):
        self._imagens[chave] = imagem
        self._ordem.append(chave)
        while len(self._ordem) > self.MAX_IMAGENS:
            velha = self._ordem.pop(0)
            if velha in self._imagens and velha not in self._ordem:
                del self._imagens[velha]

    def _previa(self, chave):
        """O tile pai (ate 4 zooms acima) recortado e ampliado - aparece na
        hora, ate o tile de verdade chegar."""
        if chave in self._previas:
            return self._previas[chave]
        fonte, z, x, y = chave
        for subida in range(1, 5):
            if z - subida < 0:
                break
            pai = self._imagens.get((fonte, z - subida, x >> subida, y >> subida))
            if pai is None:
                continue
            lado = TAM_TILE >> subida
            ox = (x - ((x >> subida) << subida)) * lado
            oy = (y - ((y >> subida) << subida)) * lado
            try:
                previa = tk.PhotoImage(master=self, width=TAM_TILE, height=TAM_TILE)
                previa.tk.call(previa, "copy", pai, "-from", ox, oy, ox + lado, oy + lado,
                               "-zoom", 1 << subida)
            except tk.TclError:
                return None
            if len(self._previas) >= self.MAX_PREVIAS:
                self._previas.pop(next(iter(self._previas)))
            self._previas[chave] = previa
            return previa
        return None

    def _destruir(self, evento):
        if evento.widget is not self:
            return
        self._vivo = False
        gravar_ultima_vista(self.lat, self.lon, self.zoom)
        with self._cond:
            self._desejados = []
            self._cond.notify_all()

    # ---------------- navegacao ----------------
    def zoom_max(self):
        return min(ZOOM_MAX, FONTES[self.fonte]["zoom_max"])

    def centralizar(self, lat, lon, zoom=None):
        self.lat, self.lon = lat, lon
        if zoom is not None:
            self.zoom = max(ZOOM_MIN, min(self.zoom_max(), int(zoom)))
        self.redesenhar()

    def marcar(self, lat, lon, centralizar=False, avisar=False):
        self.marcador = (lat, lon) if lat is not None else None
        if centralizar and lat is not None:
            self.lat, self.lon = lat, lon
            self.zoom = max(self.zoom, 17)
        self.redesenhar()
        if avisar and self.ao_marcar and lat is not None:
            self.ao_marcar(lat, lon)

    def trocar_fonte(self, fonte, aviso=""):
        if fonte in FONTES and fonte != self.fonte:
            self.fonte = fonte
            self._falhas = set()
            self._previas = {}
            self.zoom = min(self.zoom, self.zoom_max())
            self.aviso = aviso
            self.redesenhar()

    def aplicar_zoom(self, passo, ancora=None):
        novo = max(ZOOM_MIN, min(self.zoom_max(), self.zoom + passo))
        if novo == self.zoom:
            return
        w, h = self._tamanho()
        if ancora is None:
            ancora = (w / 2.0, h / 2.0)
        # mantem o ponto debaixo do cursor no mesmo lugar
        cx, cy = latlon_para_pixel(self.lat, self.lon, self.zoom)
        mx, my = cx + ancora[0] - w / 2.0, cy + ancora[1] - h / 2.0
        lat_m, lon_m = pixel_para_latlon(mx, my, self.zoom)
        self.zoom = novo
        nmx, nmy = latlon_para_pixel(lat_m, lon_m, novo)
        self.lat, self.lon = pixel_para_latlon(nmx - (ancora[0] - w / 2.0),
                                               nmy - (ancora[1] - h / 2.0), novo)
        self.redesenhar()

    def _roda(self, evento):
        self.aplicar_zoom(+1 if evento.delta > 0 else -1, (evento.x, evento.y))

    def _press(self, evento):
        self._inicio_arraste = (evento.x, evento.y, self.lat, self.lon)
        self._arrastou = False
        # B0.90: pegar um ponto da rota arrasta o ponto, nao o mapa
        self._vertice = (self.vertice_em(evento.x, evento.y)
                         if self.modo == "rota" and self.ao_vertice else None)

    def _motion(self, evento):
        if not self._inicio_arraste:
            return
        x0, y0, lat0, lon0 = self._inicio_arraste
        dx, dy = evento.x - x0, evento.y - y0
        if abs(dx) + abs(dy) > 4:
            self._arrastou = True
        if self._arrastou and self._vertice is not None:
            lat, lon = self.ponto_da_tela(evento.x, evento.y)
            self.ao_vertice("mover", self._vertice, round(lat, 7), round(lon, 7))
            return
        if self._arrastou:
            cx, cy = latlon_para_pixel(lat0, lon0, self.zoom)
            self.lat, self.lon = pixel_para_latlon(cx - dx, cy - dy, self.zoom)
            self.lat = max(-85.0, min(85.0, self.lat))
            self.lon = ((self.lon + 180.0) % 360.0) - 180.0
            self.redesenhar()

    def _release(self, evento):
        if self._inicio_arraste and not self._arrastou:
            if self.modo == "ver":
                achado = self.marcador_em(evento.x, evento.y)
                if achado:
                    self.escolher(achado["id"], avisar=True)
                    if self.ao_clicar_marcador:
                        self.ao_clicar_marcador(achado["id"], getattr(evento, "x_root", 0),
                                                getattr(evento, "y_root", 0))
                else:
                    linha = self.linha_em(evento.x, evento.y)
                    if linha and self.ao_escolher_linha:
                        self.ao_escolher_linha(linha["id"], evento.x_root, evento.y_root)
            elif self.modo == "rota":
                lat, lon = self.ponto_da_tela(evento.x, evento.y)
                seg = self.segmento_em(evento.x, evento.y) if self.ao_vertice else None
                if self._vertice is not None:
                    pass                     # clique num ponto: nada (arrastar move)
                elif seg is not None:        # B0.90: clique na linha poe um ponto no meio
                    self.ao_vertice("inserir", seg + 1, round(lat, 7), round(lon, 7))
                elif self.ao_marcar:
                    self.ao_marcar(round(lat, 7), round(lon, 7))
            else:
                lat, lon = self.ponto_da_tela(evento.x, evento.y)
                self.marcar(round(lat, 7), round(lon, 7), avisar=True)
        elif self._inicio_arraste and self._vertice is not None:
            lat, lon = self.ponto_da_tela(evento.x, evento.y)
            self.ao_vertice("soltar", self._vertice, round(lat, 7), round(lon, 7))
        self._vertice = None
        self._inicio_arraste = None

    def _direito(self, evento):
        """B0.90: botao direito num ponto da rota tira o ponto."""
        if self.modo == "rota" and self.ao_vertice:
            i = self.vertice_em(evento.x, evento.y)
            if i is not None:
                self.ao_vertice("tirar", i, None, None)

    # ---------------- varios equipamentos (B0.44) ----------------
    def definir_marcadores(self, marcadores, enquadrar=True):
        """marcadores: [{id, lat, lon, tipo, titulo, qtd?}] (sem coordenada ficam de
        fora; qtd = equipamentos presos ao poste, desenhado no canto do pino)."""
        self.marcadores = [m for m in marcadores
                           if m.get("lat") is not None and m.get("lon") is not None]
        if self.escolhido not in [m["id"] for m in self.marcadores]:
            self.escolhido = None
        if enquadrar:
            self.enquadrar()
        self.redesenhar()

    def definir_linhas(self, linhas):
        self.linhas = [l for l in linhas if len(l.get("pontos") or []) >= 2]
        self.redesenhar()

    def linha_em(self, x, y, tolerancia=7.0):
        """O cabo (linha) mais perto do mouse, ate `tolerancia` pixels."""
        melhor, dist = None, tolerancia ** 2
        for l in self.linhas:
            pts = [self.tela_do_ponto(la, lo) for la, lo in l["pontos"]]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                dx, dy = x2 - x1, y2 - y1
                t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
                d = (x1 + t * dx - x) ** 2 + (y1 + t * dy - y) ** 2
                if d <= dist:
                    melhor, dist = l, d
        return melhor

    def _linha_editavel(self):
        return next((l for l in self.linhas if l.get("vertices")), None)

    def vertice_em(self, x, y, tolerancia=9.0):
        """B0.90: indice (em pontos) do ponto editavel debaixo do mouse, ou None."""
        l = self._linha_editavel()
        if not l:
            return None
        n = len(l["pontos"])
        indices = range(n) if l.get("vertices") == "todos" else range(1, n - 1)
        melhor, dist = None, tolerancia ** 2
        for i in indices:
            px, py = self.tela_do_ponto(*l["pontos"][i])
            d = (px - x) ** 2 + (py - y) ** 2
            if d <= dist:
                melhor, dist = i, d
        return melhor

    def segmento_em(self, x, y, tolerancia=7.0):
        """B0.90: i do trecho pontos[i]-pontos[i+1] da linha editavel perto do mouse."""
        l = self._linha_editavel()
        if not l:
            return None
        pts = [self.tela_do_ponto(la, lo) for la, lo in l["pontos"]]
        melhor, dist = None, tolerancia ** 2
        for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
            dx, dy = x2 - x1, y2 - y1
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
            d = (x1 + t * dx - x) ** 2 + (y1 + t * dy - y) ** 2
            if d <= dist:
                melhor, dist = i, d
        return melhor

    def mostrar_area(self, bbox, margem=30):
        """(B0.51) bbox = [sul, oeste, norte, leste]: maior zoom em que a area cabe."""
        sul, oeste, norte, leste = bbox
        w, h = self._tamanho()
        z = ZOOM_MIN
        for z in range(min(16, self.zoom_max()), ZOOM_MIN - 1, -1):
            x1, y1 = latlon_para_pixel(norte, oeste, z)
            x2, y2 = latlon_para_pixel(sul, leste, z)
            if x2 - x1 <= max(80, w - 2 * margem) and y2 - y1 <= max(80, h - 2 * margem):
                break
        self.centralizar((sul + norte) / 2.0, (oeste + leste) / 2.0, z)

    def enquadrar(self, margem=90):
        """Zoom e centro pra caber todos os equipamentos (e os tracados) na tela."""
        pontos = [(m["lat"], m["lon"]) for m in self.marcadores]
        pontos += [tuple(p) for l in self.linhas for p in l["pontos"]]     # B0.89
        if not pontos:
            return False
        w, h = self._tamanho()
        if len(pontos) == 1:
            self.centralizar(pontos[0][0], pontos[0][1], min(17, self.zoom_max()))
            return True
        lats = [p[0] for p in pontos]
        lons = [p[1] for p in pontos]
        for z in range(min(17, self.zoom_max()), ZOOM_MIN - 1, -1):
            x1, y1 = latlon_para_pixel(max(lats), min(lons), z)
            x2, y2 = latlon_para_pixel(min(lats), max(lons), z)
            if x2 - x1 <= max(80, w - 2 * margem) and y2 - y1 <= max(80, h - 2 * margem):
                break
        lat, lon = pixel_para_latlon((x1 + x2) / 2.0, (y1 + y2) / 2.0 - 12, z)
        self.centralizar(lat, lon, z)
        return True

    def escolher(self, marcador_id, centralizar=False, avisar=False):
        self.escolhido = marcador_id
        m = next((m for m in self.marcadores if m["id"] == marcador_id), None)
        if m and centralizar:
            w, h = self._tamanho()
            x, y = self.tela_do_ponto(m["lat"], m["lon"])
            if not (60 < x < w - 60 and 60 < y < h - 30):
                self.lat, self.lon = m["lat"], m["lon"]
        self.redesenhar()
        if avisar and self.ao_escolher:
            self.ao_escolher(marcador_id)

    def marcador_em(self, x, y):
        """O equipamento cujo ícone está debaixo do mouse (ou None)."""
        melhor, dist = None, 25.0 ** 2
        for m in self.marcadores:
            mx, my = self.tela_do_ponto(m["lat"], m["lon"])
            d = (mx - x) ** 2 + (my - y) ** 2
            if d <= dist:
                melhor, dist = m, d
        return melhor

    def _duplo(self, evento):
        if self.modo == "ver" and self.ao_abrir:
            achado = self.marcador_em(evento.x, evento.y)
            if achado:
                self.ao_abrir(achado["id"])

    def _mover(self, evento):
        if self.modo == "rota" and self.ao_vertice and not self._inicio_arraste:
            sobre = self.vertice_em(evento.x, evento.y) is not None
            self.configure(cursor="hand2" if sobre else "fleur")
            return
        if self.modo != "ver" or self._inicio_arraste:
            return
        achado = self.marcador_em(evento.x, evento.y)
        novo = achado["id"] if achado else None
        if novo != self._sobre:
            self._sobre = novo
            self.configure(cursor="hand2" if novo else "fleur")
            self.redesenhar()

    def _desenhar_marcador(self, m, w, h):
        x, y = self.tela_do_ponto(m["lat"], m["lon"])
        if x < -60 or x > w + 60 or y < -20 or y > h + 60:
            return
        destaque = m["id"] == self.escolhido
        cor = self.cores.get(m.get("tipo"), "#526560")
        imagem = self.icones(m.get("tipo"))
        if imagem is None:
            self._desenhar_alvo(x, y, cor)
        else:
            metade = imagem.width() / 2 + 2
            raio = 7
            e, d = x - metade, x + metade
            t, b = y - metade, y + metade
            self.create_polygon(
                e + raio, t, e + raio, t, d - raio, t, d - raio, t,
                d, t, d, t + raio, d, t + raio, d, b - raio, d, b - raio,
                d, b, d - raio, b, d - raio, b, e + raio, b, e + raio, b,
                e, b, e, b - raio, e, b - raio, e, t + raio, e, t + raio, e, t,
                smooth=True, fill=cor, outline="#f8fbfa",
                width=2 if destaque else 1,
            )
            self.create_image(x, y, image=imagem)
        qtd = m.get("qtd") or 0
        if qtd:
            # B1.8: poste com equipamentos - bolinha com a quantidade no canto
            canto = imagem.width() / 2 if imagem is not None else 8
            bx, by = x + canto, y - canto
            self.create_oval(bx - 9, by - 9, bx + 9, by + 9, fill="#e2702a", outline="#f8fbfa", width=2)
            self.create_text(bx, by, text=str(qtd) if qtd < 100 else "99+", fill="#ffffff",
                             font=("TkDefaultFont", 7, "bold"))
        if destaque or m["id"] == self._sobre:
            texto = self.create_text(x + 26, y, text=m.get("titulo", ""), anchor="w",
                                     fill="#eef4f1", font=("TkDefaultFont", 8))
            caixa = self.bbox(texto)
            if caixa:
                fundo = self.create_rectangle(caixa[0] - 5, caixa[1] - 2, caixa[2] + 5,
                                              caixa[3] + 2, fill=cor if destaque else "#202b2a",
                                              outline="")
                self.tag_raise(texto, fundo)

    def ponto_da_tela(self, x, y):
        w, h = self._tamanho()
        cx, cy = latlon_para_pixel(self.lat, self.lon, self.zoom)
        return pixel_para_latlon(cx + x - w / 2.0, cy + y - h / 2.0, self.zoom)

    def tela_do_ponto(self, lat, lon):
        w, h = self._tamanho()
        cx, cy = latlon_para_pixel(self.lat, self.lon, self.zoom)
        px, py = latlon_para_pixel(lat, lon, self.zoom)
        return px - cx + w / 2.0, py - cy + h / 2.0

    def _tamanho(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1:
            w, h = int(self.cget("width")), int(self.cget("height"))
        return w, h

    # ---------------- desenho ----------------
    def redesenhar(self):
        if self._redesenho is None and self._vivo:
            self._redesenho = self.after_idle(self._desenhar)

    def _desenhar(self):
        self._redesenho = None
        if not self._vivo:
            return
        t = self.tema
        self.delete("all")
        w, h = self._tamanho()
        cx, cy = latlon_para_pixel(self.lat, self.lon, self.zoom)
        x0, y0 = cx - w / 2.0, cy - h / 2.0
        n = 2 ** self.zoom
        faltando = []
        falhou_na_tela = False
        for ty in range(int(math.floor(y0 / TAM_TILE)), int(math.floor((y0 + h) / TAM_TILE)) + 1):
            if ty < 0 or ty >= n:
                continue
            for tx in range(int(math.floor(x0 / TAM_TILE)), int(math.floor((x0 + w) / TAM_TILE)) + 1):
                px, py = tx * TAM_TILE - x0, ty * TAM_TILE - y0
                chave = (self.fonte, self.zoom, tx % n, ty)
                imagem = self._imagens.get(chave)
                if imagem is None:
                    imagem = self._previa(chave)
                    falhou_na_tela = falhou_na_tela or chave in self._falhas
                    if chave not in self._falhas:
                        meio = (px + TAM_TILE / 2.0 - w / 2.0) ** 2 + (py + TAM_TILE / 2.0 - h / 2.0) ** 2
                        faltando.append((meio, chave))
                if imagem is not None:
                    self.create_image(px, py, image=imagem, anchor="nw")
                else:
                    self.create_rectangle(px, py, px + TAM_TILE, py + TAM_TILE,
                                          outline=t.get("ui_borda", "#333"),
                                          fill=t.get("ui_painel", "#222"))
        # baixa primeiro o que esta no meio da tela
        self._pedir_tiles([c for _, c in sorted(faltando)])

        for l in self.linhas if self.modo in ("ver", "rota") else ():
            pts = [self.tela_do_ponto(la, lo) for la, lo in l["pontos"]]
            plano = [c for p in pts for c in p]
            self.create_line(*plano, fill="#0b0f14", width=l.get("largura", 4) + 3,
                             capstyle="round", joinstyle="round")
            self.create_line(*plano, fill=l.get("cor", t.get("ui_acento", "#4dd0e1")),
                             width=l.get("largura", 4), capstyle="round", joinstyle="round")
        if self.modo in ("ver", "rota"):
            # os equipamentos da cidade; o escolhido por cima de todos
            for m in sorted(self.marcadores, key=lambda m: (m["id"] == self.escolhido,
                                                             m["id"] == self._sobre)):
                self._desenhar_marcador(m, w, h)
        # os pontos da rota por cima dos icones (B0.90: senao o ponto que fica
        # numa caixa some e nao da pra ver que pode arrastar)
        for l in self.linhas if self.modo in ("ver", "rota") else ():
            if l.get("vertices"):
                pts = [self.tela_do_ponto(la, lo) for la, lo in l["pontos"]]
                for px, py in (pts if l.get("vertices") == "todos" else pts[1:-1]):
                    self.create_oval(px - 5, py - 5, px + 5, py + 5, fill="#f8fbfa",
                                     outline="#243530", width=2)
        if self.marcador:
            self._desenhar_alvo(*self.tela_do_ponto(*self.marcador))
        if self.modo == "marcar":
            # mira no centro, discreta
            self.create_line(w / 2 - 6, h / 2, w / 2 + 6, h / 2, fill="#ffffff", width=1)
            self.create_line(w / 2, h / 2 - 6, w / 2, h / 2 + 6, fill="#ffffff", width=1)

        credito = FONTES[self.fonte]["credito"]
        escuro = self.fonte == "escuro"
        fundo = self.create_text(w - 6, h - 5, text=credito, anchor="se",
                                 fill="#9aa3ad" if escuro else "#202020",
                                 font=("TkDefaultFont", 7))
        caixa = self.bbox(fundo)
        if caixa:
            self.create_rectangle(caixa[0] - 4, caixa[1] - 2, caixa[2] + 2, caixa[3] + 1,
                                  fill="#101318" if escuro else "#f2f2f2", outline="")
            self.tag_raise(fundo)
        self.create_text(w - 8, 8, text="zoom %d" % self.zoom, anchor="ne", fill="#ffffff",
                         font=("TkDefaultFont", 8))
        texto_aviso = self.aviso
        if not texto_aviso and falhou_na_tela and self.erro_rede:
            texto_aviso = ("Sem conexão com o servidor do mapa." if self.modo == "ver" else
                           "Sem conexão com o servidor do mapa. A coordenada pode ser "
                           "digitada ou colada ao lado.")
        if texto_aviso:
            self.create_rectangle(0, 0, w, 26, fill=t.get("ui_painel", "#222"), outline="")
            self.create_text(10, 13, anchor="w", fill=t.get("ui_aviso", "#d7a143"),
                             font=("TkDefaultFont", 8), text=texto_aviso, width=w - 20)

    def _desenhar_alvo(self, x, y, cor="#236e62"):
        self.create_oval(x - 5, y - 5, x + 5, y + 5, outline="#f8fbfa", width=4)
        self.create_oval(x - 5, y - 5, x + 5, y + 5, outline=cor, width=2)
