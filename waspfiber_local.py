# -*- coding: utf-8 -*-
"""Localizacao do diagrama sem interface (B1.13 / W1.0).

Coordenadas (ler, formatar, links), o "local" de cada diagrama (tipo, cidade,
endereco, poste) e o config.json do mapa. Sai de waspfiber_mapa.py pra poder
rodar sem tkinter: o mesmo codigo serve o programa de Windows e a versao web
(Pyodide). waspfiber_mapa reexporta tudo, entao quem usava mapa.X continua igual.

So biblioteca padrao.
"""

import json
import math
import os
import re
import urllib.parse


# tipos de local que um diagrama pode ser
TIPOS_LOCAL = (("POP", "POP"), ("CEO", "CEO"), ("CTO", "CTO"),
               # B0.88: itens do mapa sem diagrama de fusao (so observacao e fotos)
               ("RESERVA", "Reserva Técnica"), ("FALHA", "Falha"),
               # B1.8: o poste e onde CEO, CTO e Reserva Tecnica ficam presas
               ("POSTE", "Poste"))
ROTULO_TIPO_LOCAL = dict(TIPOS_LOCAL)
# B1.8: o que pode ser vinculado a um poste (a localizacao passa a ser a do poste)
TIPOS_NO_POSTE = ("CEO", "CTO", "RESERVA")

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
