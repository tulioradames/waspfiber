# -*- coding: utf-8 -*-
"""
WaspFiber - diagramas de fusao e fibra optica (FTTX)
====================================================
Programa desktop para documentar fusoes de rede FTTX: cadastre DIOs,
Acomodadores (com splitters), OLTs (com placas) e Switches/RBs (com
grupamentos), conecte porta a porta com dois cliques no diagrama e exporte
o diagrama, o relatorio porta a porta e a lista de pendencias.

NAO precisa instalar nada: usa apenas a biblioteca padrao do Python
(tkinter). O diagrama e desenhado no proprio Canvas do tkinter e as
exportacoes (PDF, SVG, PS, CSV) sao escritas direto pelo programa.

Como rodar:      python waspfiber.py
Autoteste:       python waspfiber.py --autoteste
"""

import json
import os
import re
import sys
import textwrap
import time
import unicodedata
from collections import namedtuple

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import waspfiber_ui as nix_ui   # icones, botoes, menus e cartoes da interface
import waspfiber_mapa as mapa   # localizacao do diagrama (B0.34)
import waspfiber_nuvem as nuvem   # servidor: login, cidades e diagramas (B0.39)
import waspfiber_atualizar as atualizar   # versao nova pelo servidor (B0.84)
import waspfiber_kml as kml     # importar / exportar KML e KMZ (B0.89)

APP_NOME = "WaspFiber"
VERSAO = "B1.12"
EXTENSAO = ".wasp.json"
EXTENSAO_NIX = ".nix.json"      # redes salvas quando o programa se chamava Nix

# ============================================================================
#  MODELO DE DADOS
# ============================================================================

TIPO_DIO = "DIO"
TIPO_ACOMODADOR = "ACOMODADOR"
TIPO_CABO = "CABO"
TIPOS_ATIVOS = ["OLT", "SWITCH", "RB"]
TIPOS_PASSIVOS = [TIPO_DIO, TIPO_CABO, TIPO_ACOMODADOR]
TODOS_TIPOS = TIPOS_PASSIVOS + TIPOS_ATIVOS
# B0.47: o que entra em cada local. Em CEO e CTO so cabo e acomodador;
# POP (ou diagrama sem local) aceita tudo.
TIPOS_POR_LOCAL = {"CEO": [TIPO_CABO, TIPO_ACOMODADOR],
                   "CTO": [TIPO_CABO, TIPO_ACOMODADOR]}

# Equipamentos de "passagem", com dois lados (B0.25): o DIO tem a traseira
# (onde a fibra do cabo e fundida na bandeja) e a frente (onde entra o
# cordao); o cabo tem a ponta A e a ponta B de cada fibra. Cada lado vira um
# "modulo" interno, entao a porta continua sendo (equipamento, lado, numero).
TIPOS_COM_LADOS = (TIPO_DIO, TIPO_CABO)
LADOS = {TIPO_DIO: (("T", "Traseira (fusão)"), ("F", "Frente (conector)")),
         TIPO_CABO: (("A", "Ponta A"), ("B", "Ponta B"))}
LADO_PADRAO = {TIPO_DIO: "F", TIPO_CABO: "A"}
TIPO_MODULO_LADO = "LADO"

# Codigo de cores das fibras e dos tubos - ABNT NBR 14721 (o usado no Brasil)
CORES_ABNT = [("verde", "#2e9e44"), ("amarelo", "#f2d200"), ("branco", "#f0f0f0"),
              ("azul", "#2f6fde"), ("vermelho", "#e03030"), ("violeta", "#8a3fd1"),
              ("marrom", "#8b5a2b"), ("rosa", "#ff5fa8"), ("preto", "#0b0b0b"),
              ("cinza", "#8f8f8f"), ("laranja", "#ff8a1f"), ("aqua", "#33d6e6")]
FIBRAS_POR_TUBO_PADRAO = 12


def _cor_abnt(posicao):
    """(nome, cor) da posicao (0, 1, 2...) na sequencia ABNT. Passando de 12
    as cores se repetem com marcacao (anel); sem ela no nome, a fibra 13 e
    a 1 (ou o tubo 13 e o 1) ficavam com o mesmo nome."""
    nome, cor = CORES_ABNT[posicao % 12]
    volta = posicao // 12
    if volta == 1:
        nome += " (anel)"
    elif volta > 1:
        nome += " (%d anéis)" % volta
    return nome, cor


def cor_fibra(numero, fibras_por_tubo=FIBRAS_POR_TUBO_PADRAO):
    """(nome, cor) da fibra: a sequencia de 12 cores recomeca a cada tubo."""
    fpt = max(1, int(fibras_por_tubo or FIBRAS_POR_TUBO_PADRAO))
    return _cor_abnt((numero - 1) % fpt)


def tubo_da_fibra(numero, fibras_por_tubo=FIBRAS_POR_TUBO_PADRAO):
    """(numero do tubo, nome da cor, cor) - o tubo tambem segue a ABNT."""
    fpt = max(1, int(fibras_por_tubo or FIBRAS_POR_TUBO_PADRAO))
    tubo = (numero - 1) // fpt + 1
    nome, cor = _cor_abnt(tubo - 1)
    return tubo, nome, cor

SIMPLEX = "SIMPLEX"
DUPLEX = "DUPLEX"

# Tipo de conector de cada porta (B0.31). Porta duplex é sempre LC (o SC
# duplex praticamente nao existe em campo). Traseira do DIO e pontas de
# fibra de cabo sao fusao: nao tem conector.
CONECTORES = ("SC", "LC")
POLIMENTOS = ("APC", "UPC")


def conector_padrao(tipo_eq, tipo_mod, lado=None):
    """(conector, polimento) com que a porta nasce - padrao de FTTH:
    DIO e splitter SC/APC (verde), placa GPON SC/UPC, o resto LC/UPC."""
    if tipo_mod == "LADO":
        return ("SC", "APC") if (tipo_eq == "DIO" and lado == "F") else (None, None)
    if tipo_mod in TIPOS_SPLITTER:
        return ("SC", "APC")
    if tipo_mod in ("GPON-8", "GPON-16"):
        return ("SC", "UPC")
    return ("LC", "UPC")


def texto_conector(conector, polimento, duplex=False):
    if not conector:
        return ""
    return "%s/%s%s" % (conector, polimento or "", " duplex" if duplex else "")

# Placas de OLT: nome -> nº de portas + se o GBIC fica travado
TIPOS_PLACA_OLT = {
    "GPON-8": {"portas": 8, "gbic_fixo": SIMPLEX, "rotulo": "Placa GPON (8 portas)"},
    "GPON-16": {"portas": 16, "gbic_fixo": SIMPLEX, "rotulo": "Placa GPON (16 portas)"},
    "CONTROLE": {"portas": 4, "gbic_fixo": None, "rotulo": "Placa de Controle (4 portas)"},
}

# Splitters de acomodador: porta 1 = entrada (ENT), demais = saidas (S1, S2...)
# "- CTO" = splitter de atendimento da CTO (saidas pros clientes) (B0.46)
TIPOS_SPLITTER = {"1x2": 2, "1x4": 4, "1x8": 8, "1x16": 16, "1x32": 32, "1x64": 64,
                  "1x8 - CTO": 8, "1x16 - CTO": 16}
# Splitters desbalanceados 1x2 (FBT): nome "1x2 10/90" -> (% da S1, % da S2).
# S1 = derivacao (o menor percentual), S2 = passagem (o maior). Entram
# depois dos balanceados, pra aparecer no fim das listas.
PERCENTUAIS_SPLITTER = {"1x2 %d/%d" % (a, 100 - a): (a, 100 - a)
                        for a in (1, 5, 10, 15, 20, 25, 30, 35, 40, 45)}
TIPOS_SPLITTER.update((tipo, 2) for tipo in PERCENTUAIS_SPLITTER)
MAX_SPLITTERS_POR_ACOMODADOR = 12

# Grupamentos de SWITCH/RB: quantidade de portas definida pelo usuario
TIPOS_GRUPO_ATIVO = {
    "SFP": "Portas SFP+/SFP28",
    "QSFP": "Portas QSFP (40/100GE)",
}


class Porta:
    """Uma porta dentro de um modulo. Portas de DIO nao usam esta classe."""

    def __init__(self, numero, tipo_gbic=SIMPLEX, conector=None, polimento=None,
                 potencia=None):
        self.numero = numero
        self.tipo_gbic = tipo_gbic
        self.conector = conector
        self.polimento = polimento
        self.potencia = potencia       # dBm de saida (porta de OLT), ou None

    def limite(self):
        return 1 if self.tipo_gbic == SIMPLEX else 2

    def to_dict(self):
        d = {"numero": self.numero, "tipo_gbic": self.tipo_gbic,
             "conector": self.conector, "polimento": self.polimento}
        if self.potencia is not None:
            d["potencia"] = self.potencia
        return d


class Modulo:
    """Placa de OLT, grupamento de SWITCH/RB ou splitter de acomodador."""

    def __init__(self, id_, nome, tipo, num_portas, gbic_fixo=None, conector=None,
                 polimento=None):
        self.id = id_
        self.nome = nome
        self.tipo = tipo
        self.gbic_fixo = gbic_fixo
        inicial = gbic_fixo or SIMPLEX
        if inicial == DUPLEX and conector:
            conector = "LC"
        self.portas = {i: Porta(i, inicial, conector, polimento)
                       for i in range(1, num_portas + 1)}

    @property
    def num_portas(self):
        return len(self.portas)

    def eh_splitter(self):
        return self.tipo in TIPOS_SPLITTER

    def eh_lado(self):
        return self.tipo == TIPO_MODULO_LADO

    def to_dict(self):
        return {"id": self.id, "nome": self.nome, "tipo": self.tipo,
                "gbic_fixo": self.gbic_fixo,
                "portas": {str(k): v.to_dict() for k, v in self.portas.items()}}

    @staticmethod
    def from_dict(d):
        m = Modulo(d["id"], d["nome"], d["tipo"], 0, d.get("gbic_fixo"))
        m.portas = {int(k): Porta(v["numero"], v.get("tipo_gbic", SIMPLEX),
                                  v.get("conector"), v.get("polimento"), v.get("potencia"))
                    for k, v in d.get("portas", {}).items()}
        return m

    def completar_conectores(self, tipo_eq, lado=None, forcar=False):
        """Portas sem tipo (redes antigas, portas novas) recebem o padrao."""
        conector, polimento = conector_padrao(tipo_eq, self.tipo, lado)
        for porta in self.portas.values():
            if forcar or (porta.conector is None and conector):
                porta.conector = "LC" if porta.tipo_gbic == DUPLEX and conector else conector
                porta.polimento = polimento


def orientacao_padrao(tipo):
    """DIO e OLT em pe (uma porta por linha, alinhadas com o vizinho);
    switch/RB deitados (fileiras de gaiolas). Da pra girar qualquer um."""
    return "vertical" if tipo in (TIPO_DIO, "OLT") else "horizontal"


def _inteiro(valor):
    """int de um contador lido do arquivo (ausente/invalido = 0)."""
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return 0


def _maior_sufixo(ids):
    """Maior numero no fim dos ids ("FUS-0012" -> 12, "CTO-SPLIT-03" -> 3):
    o contador comeca dai, pra o proximo id nao repetir um que ja existe."""
    maior = 0
    for i in ids:
        m = re.search(r"(\d+)$", str(i))
        if m:
            maior = max(maior, int(m.group(1)))
    return maior


class Equipamento:
    """DIO (portas soltas) ou ACOMODADOR/OLT/SWITCH/RB (portas em modulos).

    pos_x/pos_y = canto superior esquerdo da caixa no diagrama. O eixo Y
    cresce PARA BAIXO (como na tela), pra nao precisar inverter nada.
    """

    def __init__(self, id_, nome, tipo, num_portas=0, ordem=0):
        if tipo not in TODOS_TIPOS:
            raise ValueError("Tipo inválido: %s" % tipo)
        self.id = id_
        self.nome = nome
        self.tipo = tipo
        self.num_portas = num_portas if tipo in TIPOS_COM_LADOS else 0
        self.fibras_por_tubo = FIBRAS_POR_TUBO_PADRAO
        # B0.48: cabo que continua em outro local (outro diagrama da cidade):
        # {"diagrama", "cabo", "titulo", "saida", "saida_outro", "rota": [[lat, lon]...], "metros"}
        self.enlace = None
        # B0.86: fotos anexadas: [{"id": "<sha256>.jpg", "mini": "<sha256>.png" ou "",
        # "nome", "quando", "por"}] - os arquivos ficam no servidor (por empresa)
        self.imagens = []
        self.modulos = {}
        self._contador_modulo = 0
        self.ordem = ordem
        self.lado = None
        # DIO: "vertical" (uma porta por linha, alinhada com as fibras do
        # cabo - padrao desde a B0.27) ou "horizontal" (o painel visto de frente)
        self.orientacao = orientacao_padrao(tipo)
        self.pos_x = 0.0
        self.pos_y = 0.0
        if self.tem_lados():
            self._montar_lados()

    def is_dio(self):
        return self.tipo == TIPO_DIO

    def is_cabo(self):
        return self.tipo == TIPO_CABO

    def tem_lados(self):
        """DIO e cabo: portas soltas, com dois lados (sem placas/splitters)."""
        return self.tipo in TIPOS_COM_LADOS

    def _montar_lados(self):
        """(Re)cria os dois lados com num_portas cada. As fusoes ficam na
        rede, presas so ao numero - entao refazer os lados nao perde nada."""
        for lado_id, nome in LADOS[self.tipo]:
            antigo = self.modulos.get(lado_id)
            conector, polimento = conector_padrao(self.tipo, TIPO_MODULO_LADO, lado_id)
            # so o cabo e travado em simplex; a porta do DIO pode ser duplex (LC)
            novo = Modulo(lado_id, nome, TIPO_MODULO_LADO, self.num_portas,
                          SIMPLEX if self.is_cabo() else None, conector, polimento)
            if antigo is not None:        # mantem o tipo de cada porta que ja existia
                for n, porta in antigo.portas.items():
                    if n in novo.portas:
                        novo.portas[n] = porta
            self.modulos[lado_id] = novo

    def lado_efetivo(self):
        """Para que lado da caixa saem os conectores das portas."""
        if self.lado in ("esquerda", "direita"):
            return self.lado
        # DIO: frente (conectores) pra direita, traseira (fusao) pra esquerda;
        # cabo: ponta B pra direita, A pra esquerda. Acomodador: saidas pra
        # esquerda e ENT pra direita. Ativos: portas olhando pra esquerda,
        # de frente pro DIO.
        return "direita" if self.tipo in TIPOS_COM_LADOS else "esquerda"

    def _novo_id_modulo(self, prefixo):
        # pula id ja usado (arquivo antigo/editado sem _contador_modulo):
        # repetir o id substituiria o modulo que ja existe
        while True:
            self._contador_modulo += 1
            novo = "%s-%s-%02d" % (self.id, prefixo, self._contador_modulo)
            if novo not in self.modulos:
                return novo

    def add_placa(self, tipo_placa, nome=None):
        if self.tipo != "OLT":
            raise ValueError("Placas só podem ser adicionadas a uma OLT.")
        if tipo_placa not in TIPOS_PLACA_OLT:
            raise ValueError("Tipo de placa inválido: %s" % tipo_placa)
        info = TIPOS_PLACA_OLT[tipo_placa]
        nome = nome or "Placa %d (%s)" % (len(self.modulos) + 1, info["rotulo"])
        m = Modulo(self._novo_id_modulo("PLACA"), nome, tipo_placa,
                   info["portas"], info["gbic_fixo"], *conector_padrao("OLT", tipo_placa))
        self.modulos[m.id] = m
        return m

    def add_splitter(self, tipo_splitter="1x8", nome=None):
        if self.tipo != TIPO_ACOMODADOR:
            raise ValueError("Splitters só podem ser adicionados a um ACOMODADOR.")
        if tipo_splitter not in TIPOS_SPLITTER:
            raise ValueError("Tipo de splitter inválido: %s" % tipo_splitter)
        if len(self.modulos) >= MAX_SPLITTERS_POR_ACOMODADOR:
            raise ValueError("Um acomodador comporta no máximo %d splitters."
                             % MAX_SPLITTERS_POR_ACOMODADOR)
        nome = nome or "Splitter %d (%s)" % (len(self.modulos) + 1, tipo_splitter)
        m = Modulo(self._novo_id_modulo("SPLIT"), nome, tipo_splitter,
                   1 + TIPOS_SPLITTER[tipo_splitter], SIMPLEX,
                   *conector_padrao(TIPO_ACOMODADOR, tipo_splitter))
        self.modulos[m.id] = m
        return m

    def add_grupamento(self, tipo_grupo, num_portas, nome=None):
        if self.tipo not in ("SWITCH", "RB"):
            raise ValueError("Grupamentos só podem ser adicionados a SWITCH ou RB.")
        if tipo_grupo not in TIPOS_GRUPO_ATIVO:
            raise ValueError("Tipo de grupamento inválido: %s" % tipo_grupo)
        if num_portas < 1:
            raise ValueError("O grupamento precisa de pelo menos 1 porta.")
        nome = nome or "%s (%dp)" % (TIPOS_GRUPO_ATIVO[tipo_grupo], num_portas)
        m = Modulo(self._novo_id_modulo("GRP"), nome, tipo_grupo, num_portas, None,
                   *conector_padrao(self.tipo, tipo_grupo))
        self.modulos[m.id] = m
        return m

    def total_portas(self):
        if self.tem_lados():
            return self.num_portas
        return sum(m.num_portas for m in self.modulos.values())

    def to_dict(self):
        d = {"id": self.id, "nome": self.nome, "tipo": self.tipo, "ordem": self.ordem,
             "lado": self.lado, "pos_x": self.pos_x, "pos_y": self.pos_y,
             "orientacao": self.orientacao}
        if self.imagens:
            d["imagens"] = [dict(i) for i in self.imagens]
        if self.tem_lados():
            d["num_portas"] = self.num_portas
            if self.is_cabo():
                d["fibras_por_tubo"] = self.fibras_por_tubo
                if self.enlace:
                    d["enlace"] = self.enlace
            else:
                # so o que foge do padrao (duplex, outro conector)
                especiais = {}
                for lado_id, _ in LADOS[self.tipo]:
                    padrao = conector_padrao(self.tipo, TIPO_MODULO_LADO, lado_id)
                    for n, porta in self.modulos[lado_id].portas.items():
                        if porta.tipo_gbic != SIMPLEX or \
                                (porta.conector, porta.polimento) != padrao:
                            especiais.setdefault(lado_id, {})[str(n)] = porta.to_dict()
                if especiais:
                    d["portas_especiais"] = especiais
        else:
            d["modulos"] = [m.to_dict() for m in self.modulos.values()]
            d["_contador_modulo"] = self._contador_modulo
        return d

    @staticmethod
    def from_dict(d):
        eq = Equipamento(d["id"], d["nome"], d["tipo"],
                         d.get("num_portas", 0), d.get("ordem", 0))
        eq.lado = d.get("lado")
        eq.pos_x = d.get("pos_x") or 0.0
        eq.pos_y = d.get("pos_y") or 0.0
        eq.fibras_por_tubo = d.get("fibras_por_tubo") or FIBRAS_POR_TUBO_PADRAO
        enl = d.get("enlace")
        eq.enlace = dict(enl) if isinstance(enl, dict) and enl.get("diagrama") and eq.is_cabo() else None
        eq.orientacao = d.get("orientacao") or orientacao_padrao(eq.tipo)
        eq.imagens = [dict(i) for i in d.get("imagens") or []
                      if isinstance(i, dict) and isinstance(i.get("id"), str) and i["id"]]
        for md in ([] if eq.tem_lados() else d.get("modulos", [])):
            m = Modulo.from_dict(md)
            m.completar_conectores(eq.tipo)        # redes antigas: padrao de FTTH
            eq.modulos[m.id] = m
        for lado_id, portas in (d.get("portas_especiais") or {}).items():
            mod = eq.modulos.get(lado_id)
            for n, pd in portas.items():
                if mod is not None and int(n) in mod.portas:
                    mod.portas[int(n)] = Porta(int(n), pd.get("tipo_gbic", SIMPLEX),
                                               pd.get("conector"), pd.get("polimento"))
        eq._contador_modulo = max(_inteiro(d.get("_contador_modulo")),
                                  _maior_sufixo(eq.modulos))
        return eq


class Fusao:
    """Liga a porta (eq_a, modulo_a, porta_a) a porta (eq_b, modulo_b, porta_b).
    modulo_* e None quando a ponta e um DIO."""

    def __init__(self, id_, eq_a, modulo_a, porta_a, eq_b, modulo_b, porta_b, rotulo=""):
        self.id = id_
        self.eq_a, self.modulo_a, self.porta_a = eq_a, modulo_a, porta_a
        self.eq_b, self.modulo_b, self.porta_b = eq_b, modulo_b, porta_b
        self.rotulo = rotulo
        self.perda = None      # B0.48: enlace entre locais = perda do cabo (metragem)

    def pontas(self):
        return ((self.eq_a, self.modulo_a, self.porta_a),
                (self.eq_b, self.modulo_b, self.porta_b))

    def toca(self, eq_id, modulo_id, porta_num):
        return (eq_id, modulo_id, porta_num) in self.pontas()

    def outra_ponta(self, eq_id, modulo_id, porta_num):
        a, b = self.pontas()
        return b if a == (eq_id, modulo_id, porta_num) else a

    def to_dict(self):
        return {"id": self.id, "rotulo": self.rotulo,
                "eq_a": self.eq_a, "modulo_a": self.modulo_a, "porta_a": self.porta_a,
                "eq_b": self.eq_b, "modulo_b": self.modulo_b, "porta_b": self.porta_b}

    @staticmethod
    def from_dict(d):
        return Fusao(d["id"], d["eq_a"], d.get("modulo_a"), d["porta_a"],
                     d["eq_b"], d.get("modulo_b"), d["porta_b"], d.get("rotulo", ""))


class Rede:
    """Todos os equipamentos + fusoes, com as regras de validacao."""

    # colunas do diagrama, da ponta do cliente ate a central:
    # acomodador (CTO) | cabo | DIO | ativos - como o sinal chega no campo
    FAIXA_X = {TIPO_ACOMODADOR: 0.0, TIPO_CABO: 440.0, TIPO_DIO: 800.0}
    FAIXA_X_ATIVO = 1660.0
    GAP_Y = 40.0
    GAP_COLUNA = 160.0

    def __init__(self):
        self.equipamentos = {}
        self.fusoes = {}
        self._contador = 0
        self._contador_fusao = 0
        self._contador_ordem = 0
        # indice (eq_id, modulo_id, porta) -> fusoes, pra nao varrer a lista
        # inteira a cada consulta (o diagrama consulta porta por porta)
        self._indice = {}
        # B0.34: o local do campo a que este diagrama pertence (POP, caixa de
        # emenda ou CTO) - tipo, nome, endereco, cidade, lat/lon, observacao
        self.local = mapa.local_vazio()

    def definir_local(self, dados):
        self.local = mapa.normalizar_local(dados)

    # ---------------- indice de ocupacao ----------------
    def reindexar(self):
        self._indice = {}
        for f in self.fusoes.values():
            for ponta in f.pontas():
                self._indice.setdefault(ponta, []).append(f)

    def lado_padrao(self, eq_id, modulo_id):
        """Compatibilidade: porta de DIO/cabo informada sem lado (None, como
        nas versoes antigas) vale como a frente do DIO / ponta A do cabo."""
        if modulo_id is None:
            eq = self.equipamentos.get(eq_id)
            if eq is not None and eq.tem_lados():
                return LADO_PADRAO[eq.tipo]
        return modulo_id

    def fusoes_na_porta(self, eq_id, modulo_id, porta_num):
        if modulo_id is None:
            modulo_id = self.lado_padrao(eq_id, None)
        return list(self._indice.get((eq_id, modulo_id, porta_num), ()))

    def ocupacao(self, eq):
        """(usadas, total) pra mostrar capacidade. DIO e cabo contam por
        posicao: a porta/fibra esta em uso se qualquer lado tiver fusao."""
        if eq.tem_lados():
            lados = [l for l, _ in LADOS[eq.tipo]]
            usadas = sum(1 for n in range(1, eq.num_portas + 1)
                         if any(self._indice.get((eq.id, l, n)) for l in lados))
            return usadas, eq.num_portas
        portas = self.todas_as_portas(eq)
        return sum(1 for c in portas if self._indice.get(c)), len(portas)

    # ---------------- equipamentos ----------------
    def _faixa_x(self, tipo):
        return self.FAIXA_X.get(tipo, self.FAIXA_X_ATIVO)

    def _posicao_padrao(self, tipo):
        """Espalha equipamentos novos em 3 faixas verticais (DIO / acomodador /
        ativos), empilhando abaixo do ultimo da mesma faixa."""
        fx = self._faixa_x(tipo)
        na_faixa = [e for e in self.equipamentos.values() if self._faixa_x(e.tipo) == fx]
        if not na_faixa:
            return fx, 0.0
        base = max(e.pos_y + layout_equipamento(e)["altura"] + self.altura_extra(e)
                   for e in na_faixa)
        return fx, base + self.GAP_Y

    def tipos_permitidos(self):
        """Tipos de equipamento que este local aceita (CEO/CTO: cabo e acomodador)."""
        return list(TIPOS_POR_LOCAL.get((self.local or {}).get("tipo") or "", TODOS_TIPOS))

    def add_equipamento(self, nome, tipo, num_portas=0, id_=None, fibras_por_tubo=None):
        if tipo not in self.tipos_permitidos():
            raise ValueError("Em %s só entram: %s." % (self.local.get("tipo"),
                             ", ".join("Cabo" if t == TIPO_CABO else "Acomodador"
                                       if t == TIPO_ACOMODADOR else t
                                       for t in self.tipos_permitidos())))
        if id_ is None:
            self._contador += 1
            id_ = "%s-%03d" % (tipo, self._contador)
            while id_ in self.equipamentos:        # ids ja usados nao colidem
                self._contador += 1
                id_ = "%s-%03d" % (tipo, self._contador)
        if id_ in self.equipamentos:
            raise ValueError("Já existe equipamento com ID '%s'." % id_)
        self._contador_ordem += 1
        if tipo in TIPOS_COM_LADOS and num_portas < 1:
            raise ValueError("Informe pelo menos 1 %s." % ("fibra" if tipo == TIPO_CABO
                                                           else "porta"))
        eq = Equipamento(id_, nome, tipo, num_portas, self._contador_ordem)
        if fibras_por_tubo:
            eq.fibras_por_tubo = max(1, min(int(fibras_por_tubo), 24))
        eq.pos_x, eq.pos_y = self._posicao_padrao(tipo)
        self.equipamentos[id_] = eq
        return eq

    def remover_equipamento(self, eq_id):
        if eq_id not in self.equipamentos:
            return
        for fid in [f.id for f in self.fusoes.values()
                    if f.eq_a == eq_id or f.eq_b == eq_id]:
            del self.fusoes[fid]
        del self.equipamentos[eq_id]
        self.reindexar()

    def remover_modulo(self, eq_id, modulo_id):
        if self.equipamentos[eq_id].tem_lados():
            raise ValueError("Os lados de um DIO/cabo não podem ser removidos.")
        for fid in [f.id for f in self.fusoes.values()
                    if (f.eq_a == eq_id and f.modulo_a == modulo_id)
                    or (f.eq_b == eq_id and f.modulo_b == modulo_id)]:
            del self.fusoes[fid]
        self.equipamentos[eq_id].modulos.pop(modulo_id, None)
        self.reindexar()

    def definir_posicao(self, eq_id, x, y):
        eq = self.equipamentos[eq_id]
        eq.pos_x, eq.pos_y = x, y

    def girar_dio(self, eq_id):
        """DIO, OLT, switch ou RB: em pe (vertical) <-> deitado (horizontal)."""
        eq = self.equipamentos[eq_id]
        if not (eq.is_dio() or eq.tipo in TIPOS_ATIVOS):
            raise ValueError("Só DIO, OLT, switch e RB podem ser girados.")
        eq.orientacao = "horizontal" if eq.orientacao == "vertical" else "vertical"
        return eq.orientacao

    def inverter_lado(self, eq_id):
        eq = self.equipamentos[eq_id]
        eq.lado = "esquerda" if eq.lado_efetivo() == "direita" else "direita"

    # ---------------- duplicar e criar em lote (v2.2) ----------------
    def duplicar_equipamento(self, eq_id, novo_nome=None):
        """Cria uma copia do equipamento com os mesmos modulos e portas
        (mesmos tipos, mesmas quantidades, mesmo GBIC). NAO copia as fusoes:
        a copia nasce toda livre, que e o que se quer ao repetir um padrao."""
        original = self.equipamentos[eq_id]
        nome = novo_nome or proximo_nome(original.nome,
                                         [e.nome for e in self.equipamentos.values()])
        copia = self.add_equipamento(nome, original.tipo,
                                     original.num_portas if original.tem_lados() else 0,
                                     fibras_por_tubo=original.fibras_por_tubo)
        copia.lado = original.lado
        copia.orientacao = original.orientacao
        for mod in ([] if original.tem_lados() else original.modulos.values()):
            if original.tipo == "OLT":
                copia.add_placa(mod.tipo, mod.nome)
            elif original.tipo == TIPO_ACOMODADOR:
                copia.add_splitter(mod.tipo, mod.nome)
            else:
                copia.add_grupamento(mod.tipo, mod.num_portas, mod.nome)
        # porta a porta: duplex, conector, polimento e potencia (antes so o
        # duplex dos grupamentos ia; DIO, splitter e placa voltavam ao padrao)
        pares = (zip(original.modulos.values(), copia.modulos.values())
                 if not original.tem_lados() else
                 ((m, copia.modulos[k]) for k, m in original.modulos.items()
                  if k in copia.modulos))
        for mod, novo in pares:
            for numero, porta in mod.portas.items():
                destino = novo.portas.get(numero)
                if destino is not None:
                    destino.tipo_gbic = porta.tipo_gbic
                    destino.conector = porta.conector
                    destino.polimento = porta.polimento
                    destino.potencia = porta.potencia
        return copia

    def criar_em_lote(self, nome_base, tipo, quantidade, inicio=1,
                      num_portas=0, tipo_modulo=None, qtd_modulos=0, fibras_por_tubo=None):
        """Cria varios equipamentos iguais de uma vez, numerados.
        nome_base aceita um marcador de numeracao: use '#' (ex.: 'DIO-##'
        vira DIO-01, DIO-02...). Sem marcador, o numero vai no fim."""
        if quantidade < 1:
            raise ValueError("Informe uma quantidade de pelo menos 1.")
        if quantidade > 200:
            raise ValueError("Máximo de 200 equipamentos por vez.")
        criados = []
        for i in range(quantidade):
            nome = formatar_nome_numerado(nome_base, inicio + i)
            eq = self.add_equipamento(nome, tipo,
                                      num_portas if tipo in TIPOS_COM_LADOS else 0,
                                      fibras_por_tubo=fibras_por_tubo)
            for _ in range(qtd_modulos):
                if tipo == "OLT":
                    eq.add_placa(tipo_modulo or "GPON-16")
                elif tipo == TIPO_ACOMODADOR:
                    eq.add_splitter(tipo_modulo or "1x8")
                elif tipo in ("SWITCH", "RB"):
                    eq.add_grupamento(tipo_modulo or "SFP", num_portas or 24)
            criados.append(eq)
        return criados

    # ---------------- organizar o layout (v2.2) ----------------
    def organizar_layout(self):
        """Arruma as caixas em colunas - acomodadores | cabos | DIOs | ativos,
        o caminho do cliente ate a central - em ordem alfabetica e sem
        sobreposicao. Util depois de cadastrar muita coisa."""
        ordem = ["clientes", TIPO_ACOMODADOR, TIPO_CABO, TIPO_DIO, "ativos"]
        colunas = {c: [] for c in ordem}
        for eq in self.equipamentos.values():
            if eq.is_cabo() and self._cabo_de_cliente(eq):
                colunas["clientes"].append(eq)
            else:
                colunas[eq.tipo if eq.tipo in colunas else "ativos"].append(eq)
        movidos = 0
        x = 0.0
        for chave in ordem:
            lista = colunas[chave]
            if not lista:
                continue
            y = 0.0
            for eq in sorted(lista, key=lambda e: (e.nome or "").lower()):
                if (eq.pos_x, eq.pos_y) != (x, y):
                    movidos += 1
                eq.pos_x, eq.pos_y = x, y
                y += layout_equipamento(eq)["altura"] + self.altura_extra(eq) + self.GAP_Y
            x += max(layout_equipamento(e)["largura"] for e in lista) + self.GAP_COLUNA
        return movidos

    def altura_extra(self, eq):
        """Quanto a regua de conexao passa da caixa quando ha mais fibras
        ligadas num lado do que cabe na altura (DIO e ativos)."""
        if eq.is_cabo() or eq.tipo == TIPO_ACOMODADOR or eq.orientacao == "vertical":
            return 0.0
        if eq.is_dio():
            grupos = [[(eq.id, l, n) for n in range(1, eq.num_portas + 1)] for l in ("T", "F")]
        else:
            grupos = [self.todas_as_portas(eq)]
        ligadas = max([sum(1 for c in g if self._indice.get(c)) for g in grupos] or [0])
        disponivel = layout_equipamento(eq)["altura"] - ALT_TITULO - 10.0
        return max(0.0, (ligadas - 1) * ESPACO_MIN_CONEXAO - disponivel + 12.0)

    def _cabo_de_cliente(self, cabo):
        """Cabo de distribuicao/drop: sai das saidas de splitter e nao chega
        em DIO nenhum. Fica a esquerda da CTO, do lado dos clientes."""
        sai_de_splitter = chega_em_dio = False
        for lado, _ in LADOS[TIPO_CABO]:
            for n in range(1, cabo.num_portas + 1):
                for f in self._indice.get((cabo.id, lado, n), ()):
                    outro = f.outra_ponta(cabo.id, lado, n)
                    eq = self.equipamentos.get(outro[0])
                    if eq is None:
                        continue
                    if eq.is_dio():
                        chega_em_dio = True
                    elif eq.tipo == TIPO_ACOMODADOR and outro[2] != 1:
                        sai_de_splitter = True
        return sai_de_splitter and not chega_em_dio

    # ---------------- edicao ----------------
    def _portas_ocupadas_acima(self, eq_id, modulo_id, limite):
        eq = self.equipamentos[eq_id]
        if modulo_id is None and eq.tem_lados():
            return [n for n in range(limite + 1, eq.num_portas + 1)
                    if any(self._indice.get((eq_id, l, n)) for l, _ in LADOS[eq.tipo])]
        total = eq.modulos[modulo_id].num_portas
        return [n for n in range(limite + 1, total + 1)
                if self.fusoes_na_porta(eq_id, modulo_id, n)]

    def editar_equipamento(self, eq_id, novo_nome=None, novo_id=None, novo_num_portas=None):
        eq = self.equipamentos[eq_id]

        if novo_num_portas is not None and eq.tem_lados() and novo_num_portas != eq.num_portas:
            if novo_num_portas < 1:
                raise ValueError("O %s precisa de pelo menos 1 %s."
                                 % (eq.tipo, "fibra" if eq.is_cabo() else "porta"))
            travando = self._portas_ocupadas_acima(eq_id, None, novo_num_portas)
            if travando:
                raise ValueError(
                    "Não é possível reduzir para %d portas: porta com fusão: %s. "
                    "Remova as fusões antes."
                    % (novo_num_portas, ", ".join(map(str, travando))))
            eq.num_portas = novo_num_portas
            eq._montar_lados()

        if novo_id and novo_id != eq_id:
            if novo_id in self.equipamentos:
                raise ValueError("Já existe um equipamento com ID '%s'." % novo_id)
            del self.equipamentos[eq_id]
            eq.id = novo_id
            self.equipamentos[novo_id] = eq
            for f in self.fusoes.values():
                if f.eq_a == eq_id:
                    f.eq_a = novo_id
                if f.eq_b == eq_id:
                    f.eq_b = novo_id
            self.reindexar()

        if novo_nome:
            eq.nome = novo_nome

    def editar_modulo(self, eq_id, modulo_id, novo_tipo=None, novo_num_portas=None,
                      novo_nome=None):
        """Edita nome, tipo e/ou quantidade de portas de um modulo. Reduzir a
        quantidade so e permitido se as portas removidas estiverem livres."""
        eq = self.equipamentos[eq_id]
        if eq.tem_lados():
            raise ValueError("Os lados de um DIO/cabo não são editáveis: mude a "
                             "quantidade de portas/fibras no próprio equipamento.")
        mod = eq.modulos[modulo_id]

        alvo_n = None
        alvo_gbic = mod.gbic_fixo
        if novo_tipo and novo_tipo != mod.tipo:
            if eq.tipo == "OLT":
                if novo_tipo not in TIPOS_PLACA_OLT:
                    raise ValueError("Tipo de placa inválido: %s" % novo_tipo)
                alvo_n = TIPOS_PLACA_OLT[novo_tipo]["portas"]
                alvo_gbic = TIPOS_PLACA_OLT[novo_tipo]["gbic_fixo"]
            elif eq.tipo == TIPO_ACOMODADOR:
                if novo_tipo not in TIPOS_SPLITTER:
                    raise ValueError("Tipo de splitter inválido: %s" % novo_tipo)
                alvo_n = 1 + TIPOS_SPLITTER[novo_tipo]
            else:
                if novo_tipo not in TIPOS_GRUPO_ATIVO:
                    raise ValueError("Tipo de grupamento inválido: %s" % novo_tipo)
        if novo_num_portas is not None and eq.tipo in ("SWITCH", "RB"):
            if novo_num_portas < 1:
                raise ValueError("O grupamento precisa de pelo menos 1 porta.")
            alvo_n = novo_num_portas

        if alvo_n is not None and alvo_n != mod.num_portas:
            travando = self._portas_ocupadas_acima(eq_id, modulo_id, alvo_n)
            if travando:
                raise ValueError(
                    "Não é possível ficar com %d portas: porta com fusão: %s. "
                    "Remova as fusões antes."
                    % (alvo_n, ", ".join(map(str, travando))))

        if alvo_gbic == SIMPLEX and mod.gbic_fixo != SIMPLEX:
            com_duas = [n for n in mod.portas
                        if len(self.fusoes_na_porta(eq_id, modulo_id, n)) > 1]
            if com_duas:
                raise ValueError(
                    "Não é possível travar em SIMPLEX: porta com 2 fusões: %s. "
                    "Remova uma de cada antes." % ", ".join(map(str, com_duas)))

        if alvo_n is not None and alvo_n != mod.num_portas:
            antigas = mod.portas
            mod.portas = {i: antigas.get(i) or Porta(i, alvo_gbic or SIMPLEX)
                          for i in range(1, alvo_n + 1)}
        if novo_tipo:
            mod.tipo = novo_tipo
        if alvo_gbic:
            mod.gbic_fixo = alvo_gbic
            for p in mod.portas.values():
                p.tipo_gbic = alvo_gbic
        if novo_nome:
            mod.nome = novo_nome
        mudou_tipo = bool(novo_tipo) and (eq.tipo == "OLT" or eq.tipo in ("SWITCH", "RB"))
        mod.completar_conectores(eq.tipo, forcar=mudou_tipo and alvo_n is not None)

    # ---------------- portas ----------------
    def _valida_ponta(self, eq_id, modulo_id, porta_num):
        if eq_id not in self.equipamentos:
            raise ValueError("Equipamento '%s' não encontrado." % eq_id)
        eq = self.equipamentos[eq_id]
        if eq.tem_lados() and modulo_id in eq.modulos and \
                not 1 <= porta_num <= eq.num_portas:
            raise ValueError("%s %d fora do intervalo de '%s' (1-%d)."
                             % ("Fibra" if eq.is_cabo() else "Porta", porta_num,
                                eq.nome, eq.num_portas))
        else:
            if modulo_id not in eq.modulos:
                raise ValueError("Módulo não encontrado em '%s'." % eq.nome)
            if porta_num not in eq.modulos[modulo_id].portas:
                raise ValueError("Porta %d não existe em '%s'."
                                 % (porta_num, eq.modulos[modulo_id].nome))

    def limite_porta(self, eq_id, modulo_id, porta_num):
        eq = self.equipamentos[eq_id]
        modulo_id = self.lado_padrao(eq_id, modulo_id)
        return eq.modulos[modulo_id].portas[porta_num].limite()

    def tipo_gbic_porta(self, eq_id, modulo_id, porta_num):
        eq = self.equipamentos[eq_id]
        if eq.is_cabo():
            return None
        modulo_id = self.lado_padrao(eq_id, modulo_id)
        return eq.modulos[modulo_id].portas[porta_num].tipo_gbic

    def _porta_do_conector(self, eq_id, modulo_id, porta_num):
        """A Porta que guarda o conector: no DIO e sempre a da frente (a
        traseira e a fusao da mesma posicao)."""
        eq = self.equipamentos[eq_id]
        if eq.is_dio():
            return eq.modulos["F"].portas[porta_num]
        return eq.modulos[self.lado_padrao(eq_id, modulo_id)].portas[porta_num]

    def conector_da_porta(self, eq_id, modulo_id, porta_num):
        """(conector, polimento) - (None, None) na fusao (traseira do DIO,
        fibra de cabo)."""
        eq = self.equipamentos.get(eq_id)
        modulo_id = self.lado_padrao(eq_id, modulo_id)
        if eq is None or eq.is_cabo() or (eq.is_dio() and modulo_id == "T"):
            return None, None
        porta = self._porta_do_conector(eq_id, modulo_id, porta_num)
        return porta.conector, porta.polimento

    def definir_conector(self, eq_id, modulo_id, porta_num, conector=None, polimento=None):
        eq = self.equipamentos[eq_id]
        if eq.is_cabo():
            raise ValueError("Fibra de cabo é fundida: não tem conector.")
        porta = self._porta_do_conector(eq_id, modulo_id, porta_num)
        if conector is not None:
            if conector not in CONECTORES:
                raise ValueError("Conector inválido: %s (use SC ou LC)." % conector)
            if conector == "SC" and porta.tipo_gbic == DUPLEX:
                raise ValueError("Porta duplex é sempre LC. Passe a porta pra simplex "
                                 "antes de trocar pra SC.")
            porta.conector = conector
        if polimento is not None:
            if polimento not in POLIMENTOS:
                raise ValueError("Polimento inválido: %s (use APC ou UPC)." % polimento)
            porta.polimento = polimento

    def definir_conector_em_lote(self, eq_id, modulo_id, conector=None, polimento=None):
        """Mesmo conector em todas as portas do modulo (ou do DIO inteiro).
        Porta duplex continua LC. Devolve quantas portas mudaram."""
        eq = self.equipamentos[eq_id]
        if eq.is_cabo():
            raise ValueError("Fibra de cabo é fundida: não tem conector.")
        if eq.is_dio():
            modulo_id = "F"
        mudou = 0
        for n, porta in eq.modulos[modulo_id].portas.items():
            antes = (porta.conector, porta.polimento)
            self.definir_conector(eq_id, modulo_id, n,
                                  None if (conector == "SC" and porta.tipo_gbic == DUPLEX)
                                  else conector, polimento)
            mudou += antes != (porta.conector, porta.polimento)
        return mudou

    def potencia_da_porta(self, eq_id, modulo_id, porta_num):
        eq = self.equipamentos.get(eq_id)
        if eq is None or eq.tipo not in TIPOS_ATIVOS:
            return None
        mod = eq.modulos.get(modulo_id)
        porta = mod.portas.get(porta_num) if mod else None
        return porta.potencia if porta else None

    def definir_potencia(self, eq_id, modulo_id, porta_num, dbm):
        """Potencia de saida (dBm) de uma porta de OLT/ativo; None tira."""
        eq = self.equipamentos[eq_id]
        if eq.tipo not in TIPOS_ATIVOS:
            raise ValueError("Só porta de OLT, switch ou RB tem potência de saída.")
        if dbm is not None:
            dbm = float(dbm)
            if not -40.0 <= dbm <= 30.0:
                raise ValueError("Potência fora da faixa: use de -40 a +30 dBm.")
        eq.modulos[modulo_id].portas[porta_num].potencia = dbm

    def definir_potencia_em_lote(self, eq_id, modulo_id, dbm):
        for n in self.equipamentos[eq_id].modulos[modulo_id].portas:
            self.definir_potencia(eq_id, modulo_id, n, dbm)

    def definir_tipo_porta(self, eq_id, modulo_id, porta_num, tipo_gbic):
        eq = self.equipamentos[eq_id]
        if eq.is_cabo():
            raise ValueError("Fibra de cabo não tem GBIC nem adaptador duplex.")
        if eq.is_dio():
            # adaptador duplex vale pra posicao inteira: traseira e frente
            if tipo_gbic == SIMPLEX:
                for lado in ("T", "F"):
                    if len(self.fusoes_na_porta(eq_id, lado, porta_num)) > 1:
                        raise ValueError("A porta %d já tem 2 fibras na %s. Remova uma "
                                         "antes de voltar pra simplex."
                                         % (porta_num, "traseira" if lado == "T" else "frente"))
            for lado in ("T", "F"):
                eq.modulos[lado].portas[porta_num].tipo_gbic = tipo_gbic
            if tipo_gbic == DUPLEX:
                eq.modulos["F"].portas[porta_num].conector = "LC"
            return
        mod = eq.modulos[modulo_id]
        if mod.gbic_fixo and tipo_gbic != mod.gbic_fixo:
            raise ValueError("O módulo '%s' só aceita portas %s (GBIC travado)."
                             % (mod.nome, mod.gbic_fixo))
        if tipo_gbic == SIMPLEX and len(self.fusoes_na_porta(eq_id, modulo_id, porta_num)) > 1:
            raise ValueError("A porta já tem 2 fusões. Remova uma antes de voltar "
                             "para SIMPLEX.")
        mod.portas[porta_num].tipo_gbic = tipo_gbic
        if tipo_gbic == DUPLEX and mod.portas[porta_num].conector:
            mod.portas[porta_num].conector = "LC"      # duplex é sempre LC

    def rotulo_porta(self, eq_id, modulo_id, porta_num):
        """Nome curto da porta: ENT/S1/S2... num splitter; na OLT a contagem
        comeca em 0, como no equipamento (0-15); no resto, o numero."""
        eq = self.equipamentos.get(eq_id)
        if eq is None or eq.tem_lados():
            return str(porta_num)
        mod = eq.modulos.get(modulo_id)
        if mod is not None and mod.eh_splitter():
            if porta_num == 1:
                return "ENT"
            pct = PERCENTUAIS_SPLITTER.get(mod.tipo)
            if pct and porta_num - 2 < len(pct):     # desbalanceado: S1 10% / S2 90%
                return "S%d %d%%" % (porta_num - 1, pct[porta_num - 2])
            return "S%d" % (porta_num - 1)
        if eq.tipo == "OLT":
            return str(porta_num - 1)
        return str(porta_num)

    def nome_porta(self, eq_id, modulo_id, porta_num):
        eq = self.equipamentos.get(eq_id)
        if eq is None:
            return "%s:%s" % (eq_id, porta_num)
        modulo_id = self.lado_padrao(eq_id, modulo_id)
        if eq.is_dio():
            return "%s porta %s (%s)" % (eq.nome, porta_num,
                                         "traseira" if modulo_id == "T" else "frente")
        if eq.is_cabo():
            cor = cor_fibra(porta_num, eq.fibras_por_tubo)[0]
            if eq.num_portas > (eq.fibras_por_tubo or FIBRAS_POR_TUBO_PADRAO):
                # mais de um tubo: so a cor da fibra se repete em cada tubo
                tubo, nome_t, _ = tubo_da_fibra(porta_num, eq.fibras_por_tubo)
                cor = "tubo %d %s, %s" % (tubo, nome_t, cor)
            return "%s fibra %s (%s) ponta %s" % (eq.nome, porta_num, cor, modulo_id)
        mod = eq.modulos.get(modulo_id)
        return "%s / %s porta %s" % (eq.nome, mod.nome if mod else modulo_id,
                                     self.rotulo_porta(eq_id, modulo_id, porta_num))

    def porta_status(self, eq_id, modulo_id, porta_num):
        modulo_id = self.lado_padrao(eq_id, modulo_id)
        n = len(self.fusoes_na_porta(eq_id, modulo_id, porta_num))
        if n == 0:
            return "livre"
        return "parcial" if n < self.limite_porta(eq_id, modulo_id, porta_num) else "completa"

    def todas_as_portas(self, eq=None):
        """Lista (eq_id, modulo_id, numero) de todas as portas - de um
        equipamento, ou da rede inteira."""
        equipamentos = [eq] if eq is not None else list(self.equipamentos.values())
        saida = []
        for e in equipamentos:
            for m in e.modulos.values():
                saida += [(e.id, m.id, n) for n in sorted(m.portas)]
        return saida

    # ---------------- fusoes ----------------
    def criar_fusao(self, eq_a, modulo_a, porta_a, eq_b, modulo_b, porta_b, rotulo=""):
        modulo_a = self.lado_padrao(eq_a, modulo_a)
        modulo_b = self.lado_padrao(eq_b, modulo_b)
        self._valida_ponta(eq_a, modulo_a, porta_a)
        self._valida_ponta(eq_b, modulo_b, porta_b)
        if (eq_a, modulo_a, porta_a) == (eq_b, modulo_b, porta_b):
            raise ValueError("Não é possível conectar uma porta a ela mesma.")
        for eq_id, mod_id, num in ((eq_a, modulo_a, porta_a), (eq_b, modulo_b, porta_b)):
            usadas = len(self.fusoes_na_porta(eq_id, mod_id, num))
            limite = self.limite_porta(eq_id, mod_id, num)
            if usadas >= limite:
                raise ValueError("A porta %s já atingiu o limite de %s."
                                 % (self.nome_porta(eq_id, mod_id, num), quantos(limite, "fusão", "fusões")))
        self._contador_fusao += 1
        while "FUS-%04d" % self._contador_fusao in self.fusoes:
            self._contador_fusao += 1       # nunca reaproveita id de fusao existente
        f = Fusao("FUS-%04d" % self._contador_fusao, eq_a, modulo_a, porta_a,
                  eq_b, modulo_b, porta_b, rotulo)
        self.fusoes[f.id] = f
        for ponta in f.pontas():
            self._indice.setdefault(ponta, []).append(f)
        return f

    def remover_fusao(self, fusao_id):
        if self.fusoes.pop(fusao_id, None) is not None:
            self.reindexar()

    # ---------------- persistencia ----------------
    def to_dict(self):
        return {"versao": VERSAO,
                "local": dict(self.local),
                "equipamentos": [e.to_dict() for e in self.equipamentos.values()],
                "fusoes": [f.to_dict() for f in self.fusoes.values()],
                "_contador": self._contador,
                "_contador_fusao": self._contador_fusao,
                "_contador_ordem": self._contador_ordem}

    @staticmethod
    def from_dict(d):
        r = Rede()
        r.local = mapa.normalizar_local(d.get("local"))
        for ed in d.get("equipamentos", []):
            eq = Equipamento.from_dict(ed)
            r.equipamentos[eq.id] = eq
        for fd in d.get("fusoes", []):
            f = Fusao.from_dict(fd)
            # redes antigas: porta de DIO sem lado -> frente (conector)
            f.modulo_a = r.lado_padrao(f.eq_a, f.modulo_a)
            f.modulo_b = r.lado_padrao(f.eq_b, f.modulo_b)
            r.fusoes[f.id] = f
        r._contador = d.get("_contador", len(r.equipamentos))
        r._contador_fusao = max(_inteiro(d.get("_contador_fusao")), _maior_sufixo(r.fusoes))
        r._contador_ordem = d.get("_contador_ordem",
                                  max([e.ordem for e in r.equipamentos.values()], default=0))
        r.reindexar()
        if _versao_num(d.get("versao")) < (0, 28):
            # ate a B0.27 so o DIO girava: os outros voltam pro padrao
            for eq in r.equipamentos.values():
                if not eq.is_dio():
                    eq.orientacao = orientacao_padrao(eq.tipo)
        if _versao_num(d.get("versao")) < (0, 28):
            # B0.27: DIO agora fica em pe (vertical) por padrao
            # as caixas mudaram de tamanho (desenho real): rearruma pra nao
            # ficarem umas por cima das outras
            r.organizar_layout()
        return r

    def salvar(self, caminho):
        with open(caminho, "w", encoding="utf-8") as fp:
            json.dump(self.to_dict(), fp, ensure_ascii=False, indent=2)

    @staticmethod
    def carregar(caminho):
        with open(caminho, "r", encoding="utf-8") as fp:
            return Rede.from_dict(json.load(fp))


def _versao_num(versao):
    """'B0.25' -> (0, 25). Versoes antigas (2.x, sem versao) -> (-1, 0)."""
    achado = re.match(r"B(\d+)\.(\d+)", str(versao or ""))
    return (int(achado.group(1)), int(achado.group(2))) if achado else (-1, 0)


# ---------------------------------------------------------------- nomes
def formatar_nome_numerado(base, numero):
    """'DIO-##' + 7 -> 'DIO-07'. Sem '#', o numero entra no fim: 'DIO' -> 'DIO 7'."""
    base = (base or "").strip() or "Equipamento"
    marcador = re.search(r"#+", base)
    if marcador:
        largura = len(marcador.group(0))
        return base[:marcador.start()] + str(numero).zfill(largura) + base[marcador.end():]
    return "%s %d" % (base, numero)


def proximo_nome(nome, existentes):
    """Sugere um nome livre pra uma copia: 'DIO-01' -> 'DIO-02';
    'CTO Centro' -> 'CTO Centro (2)'."""
    existentes = set(existentes or ())
    numero_final = re.search(r"(\d+)(\D*)$", nome or "")
    candidatos = []
    if numero_final:
        largura = len(numero_final.group(1))
        valor = int(numero_final.group(1))
        for passo in range(1, 500):
            novo = (nome[:numero_final.start(1)] + str(valor + passo).zfill(largura)
                    + numero_final.group(2))
            candidatos.append(novo)
    else:
        candidatos = ["%s (%d)" % (nome, i) for i in range(2, 500)]
    for candidato in candidatos:
        if candidato not in existentes:
            return candidato
    return "%s (copia)" % nome


def sem_acento(texto):
    """Pra busca: 'Jardim Paulista' casa com 'paulista', com ou sem acento."""
    normalizado = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in normalizado if not unicodedata.combining(c)).lower()


# ============================================================================
#  BUSCA (v2.2)
# ============================================================================

def buscar(rede, termo, limite=200):
    """Procura o texto em equipamentos, modulos, portas e rotulos de fusao.
    Devolve uma lista de achados: {tipo, titulo, detalhe, chave, eq_id}.
    'chave' e a porta (eq, modulo, numero) quando o achado aponta pra uma
    porta - e o que o diagrama usa pra centralizar e destacar."""
    alvo = sem_acento(termo).strip()
    if not alvo:
        return []
    achados = []

    for eq in sorted(rede.equipamentos.values(), key=lambda e: (e.nome or "").lower()):
        if alvo in sem_acento(eq.nome) or alvo in sem_acento(eq.id):
            usadas, total = rede.ocupacao(eq)
            achados.append({"tipo": "equipamento", "titulo": eq.nome,
                            "detalhe": "%s - %d/%d %s em uso"
                                       % (eq.tipo, usadas, total,
                                          "fibras" if eq.is_cabo() else "portas"),
                            "chave": None, "eq_id": eq.id})
        for mod in ([] if eq.tem_lados() else eq.modulos.values()):
            if alvo in sem_acento(mod.nome):
                achados.append({"tipo": "modulo", "titulo": mod.nome,
                                "detalhe": "%s - %d portas" % (eq.nome, mod.num_portas),
                                "chave": (eq.id, mod.id, min(mod.portas) if mod.portas else 1),
                                "eq_id": eq.id})

    for f in sorted(rede.fusoes.values(), key=lambda x: x.id):
        if alvo in sem_acento(f.rotulo):
            a, b = f.pontas()
            achados.append({"tipo": "fusao", "titulo": f.rotulo or f.id,
                            "detalhe": "%s  <->  %s" % (rede.nome_porta(*a),
                                                        rede.nome_porta(*b)),
                            "chave": a, "eq_id": a[0]})

    # "DIO Centro 15" ou so "15": tambem procura numero de porta
    numero = re.search(r"(\d+)\s*$", alvo)
    if numero:
        procurado = int(numero.group(1))
        prefixo = alvo[:numero.start()].strip()
        for eq in rede.equipamentos.values():
            if prefixo and prefixo not in sem_acento(eq.nome):
                continue
            for chave in rede.todas_as_portas(eq):
                # compara com o numero que aparece na tela (OLT conta de 0,
                # splitter tem S1, S2...)
                rotulo = rede.rotulo_porta(*chave)
                # (no splitter desbalanceado o rotulo e "S1 10%": vale o "S1")
                if rotulo != str(procurado) and rotulo.split(" ")[0] != "S%d" % procurado:
                    continue
                achados.append({"tipo": "porta", "titulo": rede.nome_porta(*chave),
                                "detalhe": "porta %s" % rede.porta_status(*chave),
                                "chave": chave, "eq_id": eq.id})
                if len(achados) >= limite:
                    break

    # tira repetidos mantendo a ordem
    vistos, unicos = set(), []
    for achado in achados:
        assinatura = (achado["tipo"], achado["titulo"], achado["detalhe"])
        if assinatura in vistos:
            continue
        vistos.add(assinatura)
        unicos.append(achado)
    return unicos[:limite]


# ============================================================================
#  PENDENCIAS: o que esta faltando ou inconsistente na documentacao (v2.2)
# ============================================================================

def pendencias(rede):
    """Lista o que merece atencao na rede documentada. Cada item:
    {gravidade, tipo, item, detalhe, chave}. gravidade: 'erro' | 'aviso' | 'info'."""
    itens = []

    # 1. nomes repetidos: confundem relatorio e diagrama
    por_nome = {}
    for eq in rede.equipamentos.values():
        por_nome.setdefault(sem_acento(eq.nome), []).append(eq)
    for lista in por_nome.values():
        if len(lista) > 1:
            # so os 10 primeiros ids: centenas deles viravam uma linha
            # maior que a pagina do PDF
            ids = ", ".join(e.id for e in lista[:10])
            if len(lista) > 10:
                ids += " +%d" % (len(lista) - 10)
            itens.append({"gravidade": "aviso", "tipo": "Nome repetido",
                          "item": lista[0].nome,
                          "detalhe": "%d equipamentos com o mesmo nome (ids: %s)"
                                     % (len(lista), ids),
                          "chave": None})

    for eq in sorted(rede.equipamentos.values(), key=lambda e: (e.nome or "").lower()):
        portas = rede.todas_as_portas(eq)
        usadas, total = rede.ocupacao(eq)
        unidade = "fibras" if eq.is_cabo() else "portas"

        # 2. equipamento sem nenhuma fusao: cadastrado e esquecido
        if total and not usadas:
            itens.append({"gravidade": "aviso", "tipo": "Sem conexão",
                          "item": eq.nome,
                          "detalhe": "%s com %d %s e nenhuma fusão cadastrada"
                                     % (eq.tipo, total, unidade),
                          "chave": portas[0]})

        # 3. equipamento lotado: nao cabe mais cliente
        if total and usadas == total:
            itens.append({"gravidade": "info", "tipo": "Lotado",
                          "item": eq.nome,
                          "detalhe": "todas as %d %s estão em uso" % (total, unidade),
                          "chave": portas[0]})

        for mod in eq.modulos.values():
            # 4. splitter sem alimentacao: as saidas nao levam sinal nenhum
            if mod.eh_splitter():
                entrada = (eq.id, mod.id, 1)
                saidas_usadas = [n for n in mod.portas
                                 if n != 1 and rede.fusoes_na_porta(eq.id, mod.id, n)]
                if not rede.fusoes_na_porta(*entrada):
                    gravidade = "erro" if saidas_usadas else "aviso"
                    itens.append({"gravidade": gravidade, "tipo": "Splitter sem entrada",
                                  "item": "%s / %s" % (eq.nome, mod.nome),
                                  "detalhe": ("a ENT não está fundida"
                                              + (" e já tem %s" % quantos(len(saidas_usadas), "saída ligada",
                                                                   "saídas ligadas")
                                                 if saidas_usadas
                                                 else "")),
                                  "chave": entrada})

            # 5. porta duplex com so uma fibra: TX sem RX (ou o contrario)
            for numero, porta in mod.portas.items():
                if porta.tipo_gbic != DUPLEX:
                    continue
                qtd = len(rede.fusoes_na_porta(eq.id, mod.id, numero))
                if qtd == 1:
                    itens.append({"gravidade": "erro", "tipo": "Duplex pela metade",
                                  "item": rede.nome_porta(eq.id, mod.id, numero),
                                  "detalhe": "porta duplex com 1 fibra ligada de 2",
                                  "chave": (eq.id, mod.id, numero)})

    # 6. fusao sem rotulo: dificulta achar o cliente depois
    # (fusao de fibra de cabo e de bandeja do DIO dispensa rotulo: a fibra
    # ja e identificada pelo numero e pela cor)
    def _de_bandeja(f):
        for eq_id, mod_id, _ in f.pontas():
            eq = rede.equipamentos.get(eq_id)
            if eq is not None and (eq.is_cabo() or (eq.is_dio() and mod_id == "T")):
                return True
        return False
    sem_rotulo = [f for f in rede.fusoes.values()
                  if not (f.rotulo or "").strip() and not _de_bandeja(f)]
    if sem_rotulo:
        itens.append({"gravidade": "info", "tipo": "Fusão sem rótulo",
                      "item": quantos(len(sem_rotulo), "fusão", "fusões"),
                      "detalhe": "sem rótulo fica difícil achar o cliente na busca "
                                 "(ex.: %s)" % ", ".join(f.id for f in sem_rotulo[:5]),
                      "chave": sem_rotulo[0].pontas()[0]})

    ordem = {"erro": 0, "aviso": 1, "info": 2}
    itens.sort(key=lambda x: (ordem.get(x["gravidade"], 9), x["tipo"], x["item"]))
    return itens


def resumo_capacidade(rede):
    """Quantas portas livres existem, por equipamento - a pergunta que mais
    aparece no dia a dia ('onde ainda cabe cliente?')."""
    linhas = []
    for eq in sorted(rede.equipamentos.values(), key=lambda e: (e.nome or "").lower()):
        usadas, total = rede.ocupacao(eq)
        if not total:
            continue
        linhas.append({"equipamento": eq.nome, "tipo": eq.tipo,
                       "total": total, "usadas": usadas,
                       "livres": total - usadas,
                       "ocupacao": round(usadas * 100.0 / total, 1)})
    return linhas


# ============================================================================
#  RASTREIO DO CAMINHO DA FIBRA (por onde o sinal passa e quanto perde)
# ============================================================================

# Perdas de referencia de mercado (arredondadas). Se a sua operadora usa
# valores medidos (OTDR), e so trocar aqui.
PERDA_FUSAO_DB = 0.1
PERDA_CONECTOR_DB = 0.5          # par de conectores no adaptador do DIO
# splitter PLC balanceado: perda de insercao tipica (com uniformidade)
PERDA_SPLITTER_DB = {"1x2": 3.7, "1x4": 7.3, "1x8": 10.5, "1x16": 13.7,
                     "1x32": 17.1, "1x64": 20.5,
                     "1x8 - CTO": 10.5, "1x16 - CTO": 13.7}
# splitter desbalanceado 1x2: a perda depende da SAIDA (S1 derivacao, S2
# passagem) - valores tipicos de mercado, ja com a perda em excesso
PERDA_SPLITTER_DESBAL_DB = {"1x2 1/99": (20.0, 0.3), "1x2 5/95": (13.7, 0.4),
                            "1x2 10/90": (10.5, 0.6), "1x2 15/85": (8.7, 0.9),
                            "1x2 20/80": (7.4, 1.1), "1x2 25/75": (6.4, 1.4),
                            "1x2 30/70": (5.6, 1.7), "1x2 35/65": (4.9, 2.1),
                            "1x2 40/60": (4.3, 2.5), "1x2 45/55": (3.8, 2.9)}
SENSIBILIDADE_ONU_DBM = -28.0    # abaixo disso: critico (tipico GPON)
LIMIAR_ALERTA_DBM = -25.0        # entre o limiar e a sensibilidade: alerta



def perda_splitter(tipo, porta):
    """Perda (dB) entre a ENT e a saida 'porta' (numero da porta no modulo,
    como em rotulo_porta: 2 = S1, 3 = S2...). No balanceado e a mesma em
    todas as saidas; no desbalanceado, S1 (derivacao) ou S2 (passagem).
    Tipo desconhecido: 0."""
    desbal = PERDA_SPLITTER_DESBAL_DB.get(tipo)
    if desbal is not None:
        return desbal[porta - 2] if 2 <= porta <= len(desbal) + 1 else 0.0
    return PERDA_SPLITTER_DB.get(tipo, 0.0)


MAX_NOS_RASTREIO = 600           # trava de seguranca contra redes gigantes
MAX_PROFUNDIDADE_RASTREIO = 14


def classificar_potencia(dbm):
    if dbm is None or dbm != dbm:      # nan nao e "ok"
        return None
    if dbm < SENSIBILIDADE_ONU_DBM:
        return "critico"
    if dbm < LIMIAR_ALERTA_DBM:
        return "alerta"
    return "ok"


def _saltos_da_porta(rede, chave, via_entrada=None, chegou_por=None, so_fusao=None):
    """Por onde o sinal pode seguir a partir de uma porta. Dois tipos de
    salto: pela FUSAO (vai pra porta da outra ponta) e por DENTRO de um
    splitter (a entrada alimenta as saidas, e cada saida chega na entrada).

    via_entrada diz como chegamos nesta porta, pra respeitar o sentido do
    sinal: se chegamos na ENTRADA vindo de uma saida (subindo em direcao a
    OLT), o sinal NAO volta a descer pelas outras saidas - um splitter
    combina nesse sentido, nao distribui."""
    eq_id, mod_id, num = chave
    saltos = []
    for f in rede.fusoes_na_porta(*chave):
        if so_fusao is not None and f.id != so_fusao:
            continue                 # adaptador duplex: segue so a fibra par
        if via_entrada == "fusao":
            # chegou por uma fibra: numa porta duplex a outra fibra e outro
            # caminho (TX x RX) - o sinal nao pula de uma pra outra
            continue
        saltos.append({"destino": f.outra_ponta(*chave), "via": "fusao",
                       "perda": PERDA_FUSAO_DB if f.perda is None else f.perda,
                       "rotulo": f.rotulo,
                       "fusao_id": f.id})
    eq = rede.equipamentos.get(eq_id)
    if eq is not None and eq.tem_lados():
        # passagem: no DIO o sinal atravessa o adaptador (traseira <-> frente);
        # no cabo, a fibra leva de uma ponta a outra
        for outro, _nome in LADOS[eq.tipo]:
            if outro == mod_id:
                continue
            if eq.is_dio():
                # adaptador duplex: a 1a fibra de tras casa com a 1a da frente
                # e a 2a com a 2a - o TX nao "vaza" pro RX
                par = None
                if rede.tipo_gbic_porta(eq_id, mod_id, num) == DUPLEX and chegou_por:
                    daqui = [f.id for f in sorted(rede.fusoes_na_porta(*chave),
                                                  key=lambda x: x.id)]
                    de_la = [f.id for f in sorted(rede.fusoes_na_porta(eq_id, outro, num),
                                                  key=lambda x: x.id)]
                    if chegou_por in daqui:
                        k = daqui.index(chegou_por)
                        par = de_la[k] if k < len(de_la) else "-"
                c, p = rede.conector_da_porta(eq_id, "F", num)
                saltos.append({"destino": (eq_id, outro, num), "via": "dio",
                               "perda": PERDA_CONECTOR_DB,
                               "rotulo": "conector %s" % texto_conector(c, p) if c else "conector",
                               "fusao_id": None, "so_fusao": par})
            else:
                saltos.append({"destino": (eq_id, outro, num), "via": "cabo",
                               "perda": 0.0, "rotulo": "fibra %d %s"
                               % (num, cor_fibra(num, eq.fibras_por_tubo)[0]),
                               "fusao_id": None})
    elif eq is not None:
        mod = eq.modulos.get(mod_id)
        if mod is not None and mod.eh_splitter():
            # a perda e a da SAIDA por onde o sinal passa (no desbalanceado
            # a S1 perde bem mais que a S2)
            if num == 1:                       # entrada -> todas as saidas
                if via_entrada != "splitter":  # so quando o sinal esta descendo
                    for outra in sorted(mod.portas):
                        if outra != 1:
                            saltos.append({"destino": (eq_id, mod_id, outra),
                                           "via": "splitter",
                                           "perda": perda_splitter(mod.tipo, outra),
                                           "rotulo": mod.tipo, "fusao_id": None})
            else:                              # saida -> sobe pra entrada
                saltos.append({"destino": (eq_id, mod_id, 1), "via": "splitter",
                               "perda": perda_splitter(mod.tipo, num),
                               "rotulo": mod.tipo, "fusao_id": None})
    return saltos


def rastrear_caminho(rede, chave, potencia_dbm=5.0):
    """Percorre a rede a partir de uma porta e devolve a arvore do caminho.
    Cada no: {chave, nome, via, rotulo, perda, perda_acum, potencia, filhos}.
    Nao inclui atenuacao de cabo (este programa nao guarda a metragem da
    rota - isso fica no cadastro de cabos/mapa)."""
    contador = {"nos": 1}

    def novo_no(chave_no, via, rotulo, perda, perda_acum):
        return {"chave": chave_no, "nome": rede.nome_porta(*chave_no), "via": via,
                "rotulo": rotulo or "", "perda": perda, "perda_acum": perda_acum,
                "potencia": None if potencia_dbm is None else potencia_dbm - perda_acum,
                "filhos": [], "truncado": False, "fusao_id": None}

    raiz = novo_no(chave, "inicio", "", 0.0, 0.0)

    def expandir(no, visitados, profundidade):
        if profundidade >= MAX_PROFUNDIDADE_RASTREIO or contador["nos"] >= MAX_NOS_RASTREIO:
            no["truncado"] = True
            return
        for salto in _saltos_da_porta(rede, no["chave"], no["via"], no.get("fusao_id"),
                                      no.get("so_fusao")):
            destino = salto["destino"]
            if destino in visitados:
                continue
            if contador["nos"] >= MAX_NOS_RASTREIO:
                no["truncado"] = True
                return
            contador["nos"] += 1
            filho = novo_no(destino, salto["via"], salto["rotulo"], salto["perda"],
                            no["perda_acum"] + salto["perda"])
            filho["fusao_id"] = salto["fusao_id"]
            filho["so_fusao"] = salto.get("so_fusao")
            no["filhos"].append(filho)
            expandir(filho, visitados | {destino}, profundidade + 1)

    expandir(raiz, {chave}, 0)
    return raiz


def calcular_potencias(rede):
    """Pra cada porta de OLT com potencia informada, percorre o caminho e
    anota a potencia que chega em cada porta e em cada fibra. Se dois
    caminhos chegam no mesmo ponto, vale o mais forte.
    Devolve {"portas": {chave: dBm}, "fusoes": {id: dBm}, "fontes": {chave: dBm}}."""
    portas, fusoes, fontes = {}, {}, {}
    for eq in rede.equipamentos.values():
        if eq.tipo not in TIPOS_ATIVOS:
            continue
        for mod in eq.modulos.values():
            for n, porta in mod.portas.items():
                if porta.potencia is None:
                    continue
                chave = (eq.id, mod.id, n)
                fontes[chave] = porta.potencia
                pilha = [rastrear_caminho(rede, chave, porta.potencia)]
                while pilha:
                    no = pilha.pop()
                    dbm = no["potencia"]
                    if dbm is not None:
                        if dbm > portas.get(no["chave"], -999.0):
                            portas[no["chave"]] = dbm
                        fid = no.get("fusao_id")
                        if fid and dbm > fusoes.get(fid, -999.0):
                            fusoes[fid] = dbm
                    pilha.extend(no["filhos"])
    return {"portas": portas, "fusoes": fusoes, "fontes": fontes}


# ============================================================================
#  CABOS ENTRE LOCAIS (B0.48) - um cabo que sai de um diagrama e chega em outro
# ============================================================================

PERDA_CABO_DB_KM = 0.35          # fibra monomodo em 1490/1550 nm (referencia)
MAX_DIAGRAMAS_COMPOSTA = 40


def perda_do_enlace(metros):
    return max(0.0, float(metros or 0)) * PERDA_CABO_DB_KM / 1000.0


def distancia_rota(pontos):
    """Metros ao longo dos pontos [[lat, lon], ...] (haversine)."""
    import math
    total = 0.0
    for (la1, lo1), (la2, lo2) in zip(pontos, pontos[1:]):
        f1, f2 = math.radians(la1), math.radians(la2)
        df, dl = f2 - f1, math.radians(lo2 - lo1)
        a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
        total += 2 * 6371000.0 * math.asin(min(1.0, math.sqrt(a)))
    return total


def montar_rede_composta(conteudo_atual, did_atual, carregar, max_diagramas=MAX_DIAGRAMAS_COMPOSTA):
    """Junta o diagrama aberto com os que estao ligados a ele por cabos (e os
    ligados a esses...), pra o sinal e o rastreio atravessarem de um local pro
    outro. carregar(did) -> conteudo (dict) ou None.

    Os equipamentos do diagrama aberto ficam com o id de sempre; os dos outros
    ganham o prefixo "<diagrama>::" e o nome "<local> · <nome>". Cada cabo
    ligado vira, fibra a fibra, uma ligacao da ponta de saida de um lado com a
    ponta de saida do outro, com a perda da metragem.
    Devolve (rede, {did: titulo})."""
    conteudos = {did_atual: conteudo_atual}
    fila = [did_atual]
    while fila and len(conteudos) < max_diagramas:
        did = fila.pop(0)
        for eq in conteudos[did].get("equipamentos") or []:
            enl = eq.get("enlace") if isinstance(eq, dict) else None
            outro = enl.get("diagrama") if isinstance(enl, dict) else None
            if outro and outro not in conteudos and len(conteudos) < max_diagramas:
                try:
                    c = carregar(outro)
                except Exception:
                    c = None
                if isinstance(c, dict):
                    conteudos[outro] = c
                    fila.append(outro)
    r = Rede()
    r.local = mapa.normalizar_local(conteudo_atual.get("local"))
    titulos = {}

    def novo_id(did, eid):
        return eid if did == did_atual else "%s::%s" % (did, eid)

    for did, c in conteudos.items():
        titulo = str((c.get("local") or {}).get("nome") or did)
        titulos[did] = titulo
        sub = Rede.from_dict(c)
        for eq in sub.equipamentos.values():
            d = eq.to_dict()
            d["id"] = novo_id(did, eq.id)
            if did != did_atual:
                d["nome"] = "%s · %s" % (titulo, eq.nome)
            novo = Equipamento.from_dict(d)
            r.equipamentos[novo.id] = novo
        for f in sub.fusoes.values():
            fid = f.id if did == did_atual else "%s::%s" % (did, f.id)
            nf = Fusao(fid, novo_id(did, f.eq_a), f.modulo_a, f.porta_a,
                       novo_id(did, f.eq_b), f.modulo_b, f.porta_b, f.rotulo)
            r.fusoes[fid] = nf
    feitos = set()
    for did, c in conteudos.items():
        for eq in c.get("equipamentos") or []:
            enl = eq.get("enlace") if isinstance(eq, dict) else None
            if not isinstance(enl, dict) or enl.get("diagrama") not in conteudos:
                continue
            a = novo_id(did, eq.get("id"))
            b = novo_id(enl["diagrama"], enl.get("cabo"))
            if a not in r.equipamentos or b not in r.equipamentos or a == b:
                continue
            chave = tuple(sorted((a, b)))
            if chave in feitos:
                continue
            feitos.add(chave)
            ea, eb = r.equipamentos[a], r.equipamentos[b]
            sa = enl.get("saida") if enl.get("saida") in ("A", "B") else "B"
            sb = enl.get("saida_outro") if enl.get("saida_outro") in ("A", "B") else "A"
            metros = float(enl.get("metros") or 0)
            for n in range(1, min(ea.num_portas, eb.num_portas) + 1):
                f = Fusao("ENL::%s::%s::%d" % (a, b, n), a, sa, n, b, sb, n,
                          "cabo até %s (%.0f m)" % (titulos.get(enl["diagrama"], ""), metros))
                f.perda = perda_do_enlace(metros)
                r.fusoes[f.id] = f
    r.reindexar()
    return r, titulos


def formatar_dbm(dbm):
    """-6.4 -> '-6,4 dBm' (virgula, como se escreve aqui)."""
    # arredonda antes: -0.04 virava "-0,0 dBm" (o + 0.0 tira o zero negativo)
    return ("%+.1f dBm" % (round(dbm, 1) + 0.0)).replace(".", ",")


def pontas_finais(no, acumulado=None):
    """Lista as pontas onde o caminho termina (as folhas da arvore)."""
    acumulado = [] if acumulado is None else acumulado
    if not no["filhos"]:
        acumulado.append(no)
    else:
        for filho in no["filhos"]:
            pontas_finais(filho, acumulado)
    return acumulado


def fusoes_do_rastreio(no, acumulado=None):
    """Ids das fusoes usadas no caminho - serve pra destacar no diagrama."""
    acumulado = set() if acumulado is None else acumulado
    if no.get("fusao_id"):
        acumulado.add(no["fusao_id"])
    for filho in no["filhos"]:
        fusoes_do_rastreio(filho, acumulado)
    return acumulado


def trajetos_do_pulso(arvore, portas, caminhos):
    """B0.59: pra animar o rastreio, cada ponta final vira um trajeto de pontos
    (coordenadas da cena) com a perda acumulada em cada ponto: sai da porta
    escolhida, segue o desenho de cada fusao e, dentro da caixa (DIO, cabo,
    splitter), vai reto de uma porta a outra. Ramos do splitter viram
    trajetos separados. portas: cena.portas; caminhos: cena.caminhos."""
    trajetos = []

    def centro(chave):
        p = portas.get(tuple(chave))
        return None if p is None else (p["x"], p["y"])

    def andar(no, pts):
        alvo = centro(no["chave"])
        if alvo is None:                    # porta de outro local (cabo ligado)
            if len(pts) > 1:
                trajetos.append(pts)
            return
        if not pts:
            pts = [(alvo[0], alvo[1], 0.0)]
        else:
            perda = no["perda_acum"]
            linha = caminhos.get(no.get("fusao_id")) if no["via"] == "fusao" else None
            if linha:
                ux, uy = pts[-1][0], pts[-1][1]
                a, b = linha[0], linha[-1]
                if (a[0] - ux) ** 2 + (a[1] - uy) ** 2 > (b[0] - ux) ** 2 + (b[1] - uy) ** 2:
                    linha = list(reversed(linha))
                pts = pts + [(x, y, perda) for x, y in linha] + [(alvo[0], alvo[1], perda)]
            else:
                pts = pts + [(alvo[0], alvo[1], perda)]
        if not no["filhos"]:
            if len(pts) > 1:
                trajetos.append(pts)
            return
        for filho in no["filhos"]:
            andar(filho, pts)

    andar(arvore, [])
    return trajetos


def ponto_do_trajeto(pts, fracao):
    """(x, y, perda) a 'fracao' (0..1) do comprimento do trajeto."""
    trechos = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(pts, pts[1:])]
    falta = sum(trechos) * max(0.0, min(1.0, fracao))
    for (a, b), d in zip(zip(pts, pts[1:]), trechos):
        if d > 0 and falta <= d:
            k = falta / d
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, b[2])
        falta -= d
    return pts[-1]


def rastreio_em_texto(no, nivel=0, linhas=None, mostrar_potencia=True):
    """Formata a arvore do rastreio como texto identado."""
    linhas = [] if linhas is None else linhas
    prefixo = "   " * nivel + ("" if nivel == 0 else "|- ")
    via = {"inicio": "", "fusao": "fusão", "splitter": "splitter",
           "dio": "atravessa o DIO", "cabo": "pelo cabo"}.get(no["via"], no["via"])
    detalhe = []
    if via:
        detalhe.append(via)
    if no["rotulo"]:
        detalhe.append(no["rotulo"])
    if no["perda"]:
        detalhe.append("-%.2f dB" % no["perda"])
    texto = prefixo + no["nome"]
    if detalhe:
        texto += "   (" + ", ".join(detalhe) + ")"
    if mostrar_potencia and no["potencia"] is not None:
        texto += "   => %.2f dBm" % no["potencia"]
    elif no["perda_acum"]:
        texto += "   => perda total %.2f dB" % no["perda_acum"]
    linhas.append(texto)
    if no["truncado"]:
        linhas.append("   " * (nivel + 1) + "|- (rastreio interrompido: caminho muito longo)")
    for filho in no["filhos"]:
        rastreio_em_texto(filho, nivel + 1, linhas, mostrar_potencia)
    return linhas


# ============================================================================
#  TEMA VISUAL (a mesma paleta vale pra tela, pro SVG e pro PDF)
# ============================================================================

TEMA_GRAFITE = {
    "nome": "Grafite",
    "escuro": True,
    "fundo": "#0e181a",
    "caixa_fundo": "#202626", "caixa_borda": "#35413c", "caixa_lw": 1.0,
    "titulo_cor": "#eef1f4", "titulo_tam": 10.5, "titulo_regua": "#232a34",
    "tipo_cor": "#76838f", "tipo_tam": 6.8,
    "modulo_fundo": "#181d24", "modulo_cor": "#8b98a4", "modulo_regua": "#232a34",
    "porta_cor": "#b0bac2", "porta_tam": 7.8, "zebra": "#11151a",
    "livre": "#39424a", "uso": "#53c08d", "parcial": "#d9a441",
    "fibra": "#64727c", "duplex1": "#e08a4c", "duplex2": "#6aa9e0",
    "rotulo_cor": "#8b98a2",
    "destaque": "#4dd0e1", "halo": "#1d4f59", "selecao": "#4dd0e1",
    "cabecalho_cor": "#eef1f4",
    # equipamentos "de verdade" (B0.25)
    "chassi": "#192629", "chassi_borda": "#557072", "chassi_titulo": "#223337",
    "bandeja": "#141f21", "adaptador": "#2a3138", "adaptador_borda": "#4a545e",
    "slot": "#090b0e", "vazio": "#3a424a", "led_off": "#2f363d", "numero": "#7fb3ff",
    "sfp": "#4dd0e1", "fusao_ok": "#d7dde2", "cordao": "#e0b300", "ferrolho": "#8a949c",
    # polimento do conector, nas cores de mercado: APC verde, UPC azul
    "apc": "#3fbf6a", "upc": "#4a8fe7",
    # cores da janela (tkinter)
    "ui_fundo": "#141f21", "ui_painel": "#192629", "ui_borda": "#2b3b3e",
    "ui_texto": "#eff6f5", "ui_texto_fraco": "#a7bcbb", "ui_acento": "#69d8c0",
    "ui_acento_texto": "#062f29", "ui_campo": "#101a1c", "ui_hover": "#223337",
    "ui_profundo": "#0e181a", "ui_acento_hover": "#91e7d4", "ui_selecao": "#1b3d39",
    "ui_trilho": "#496260", "ui_contorno": "#435b5c",
    "ui_erro": "#ff9186", "ui_aviso": "#ffcb76", "ui_ok": "#64d8a2",
}

TEMA_LINHO = {
    "nome": "Linho",
    "escuro": False,
    "fundo": "#faf9f7",
    "caixa_fundo": "#ffffff", "caixa_borda": "#e4e0d9", "caixa_lw": 1.0,
    "titulo_cor": "#1c1b19", "titulo_tam": 10.5, "titulo_regua": "#ded9d1",
    "tipo_cor": "#a39b8e", "tipo_tam": 6.8,
    "modulo_fundo": None, "modulo_cor": "#8d857a", "modulo_regua": "#eceae5",
    "porta_cor": "#5d574f", "porta_tam": 7.8, "zebra": None,
    "livre": "#d9d4cc", "uso": "#2f6f5e", "parcial": "#b98b2e",
    "fibra": "#9a9287", "duplex1": "#b06c3a", "duplex2": "#5a7f9c",
    "rotulo_cor": "#8d857a",
    "destaque": "#2f6f5e", "halo": "#dbe8e2", "selecao": "#2f6f5e",
    "cabecalho_cor": "#1c1b19",
    "chassi": "#f3f1ed", "chassi_borda": "#d9d4cc", "chassi_titulo": "#ebe7e0",
    "bandeja": "#ffffff", "adaptador": "#ece9e3", "adaptador_borda": "#bdb6ab",
    "slot": "#d6d1c8", "vazio": "#d9d4cc", "led_off": "#e2ddd5", "numero": "#2f5fa8",
    "sfp": "#2f6f5e", "fusao_ok": "#5d574f", "cordao": "#c79a00", "ferrolho": "#8d857a",
    "apc": "#2f8f4e", "upc": "#2f5fa8",
    "ui_fundo": "#faf9f7", "ui_painel": "#ffffff", "ui_borda": "#e4e0d9",
    "ui_texto": "#1c1b19", "ui_texto_fraco": "#8d857a", "ui_acento": "#2f6f5e",
    "ui_acento_texto": "#ffffff", "ui_campo": "#ffffff", "ui_hover": "#f1efea",
    "ui_selecao": "#dcece4", "ui_contorno": "#c8c2b7",
    "ui_profundo": "#f3f1ed", "ui_acento_hover": "#285f50", "ui_trilho": "#c9c3b9",
    "ui_erro": "#b4453c", "ui_aviso": "#b98b2e", "ui_ok": "#2f6f5e",
}

# Tema claro: superfícies neutras e verde-petróleo reservado para navegação e ações.
TEMA_PRANCHETA = {
    "nome": "Prancheta",
    "escuro": False,
    "fundo": "#f3f5f5",
    "grade": "#e8edeb", "grade_forte": "#dfe6e3",
    "caixa_fundo": "#ffffff", "caixa_borda": "#202b2a", "caixa_lw": 1.1,
    "titulo_cor": "#202b2a", "titulo_tam": 10.5, "titulo_regua": "#202b2a",
    "tipo_cor": "#526562", "tipo_tam": 6.8,
    "modulo_fundo": None, "modulo_cor": "#415753", "modulo_regua": "#dfe6e3",
    "porta_cor": "#354a46", "porta_tam": 7.8, "zebra": None,
    "livre": "#b8c8c2", "uso": "#1f7a4d", "parcial": "#b7791f",
    "fibra": "#677a75", "duplex1": "#b4541f", "duplex2": "#2e5e8c",
    "rotulo_cor": "#354a46",
    "destaque": "#e8590c", "halo": "#f6d3bd", "selecao": "#e8590c",
    "cabecalho_cor": "#202b2a",
    "chassi": "#ffffff", "chassi_borda": "#5b7776", "chassi_titulo": "#e7f1ef",
    "bandeja": "#f8faf9", "adaptador": "#e6f2ef", "adaptador_borda": "#536963",
    "slot": "#d7e2de", "vazio": "#b8c8c2", "led_off": "#d7e2de", "numero": "#1d4e89",
    "sfp": "#1d4e89", "fusao_ok": "#354a46", "cordao": "#c99700", "ferrolho": "#526562",
    "apc": "#1f8a4c", "upc": "#1d5fbf",
    "ui_fundo": "#ffffff", "ui_painel": "#ffffff", "ui_borda": "#dee7e6",
    "ui_texto": "#142d30", "ui_texto_fraco": "#52696d", "ui_acento": "#00776b",
    "ui_acento_texto": "#ffffff", "ui_campo": "#f7faf9", "ui_hover": "#eff5f4",
    "ui_profundo": "#f2f6f5", "ui_acento_hover": "#005e55", "ui_selecao": "#dff3ee",
    "ui_trilho": "#99aeac", "ui_contorno": "#c3d3d1",
    "ui_erro": "#b42318", "ui_aviso": "#935610", "ui_ok": "#147653",
}

TEMAS = {"prancheta": TEMA_PRANCHETA, "grafite": TEMA_GRAFITE, "linho": TEMA_LINHO}
TEMA = TEMA_PRANCHETA        # tema ativo do programa (B0.59: Prancheta e o padrao)


def aplicar_tema(nome):
    """Troca o tema ativo ('prancheta', 'grafite' ou 'linho'). O diagrama, o
    SVG e o PDF seguem o que estiver ativo. Vale pras janelas criadas depois."""
    global TEMA
    TEMA = TEMAS.get(str(nome).lower(), TEMA_PRANCHETA)
    return TEMA


def tema_preferido():
    """O tema que a pessoa escolheu (guardado junto da configuracao do mapa)."""
    nome = str(mapa.ler_config().get("tema", "prancheta")).lower()
    return nome if nome in ("prancheta", "grafite") else "prancheta"


# ============================================================================
#  GEOMETRIA E CENA (primitivas independentes de quem vai desenhar)
# ============================================================================

ALT_TITULO = 34.0          # nome em cima, tipo embaixo (B0.53)
MARGEM_INTERNA = 12.0
ALT_CABECALHO = 70.0        # faixa reservada pro cabecalho do diagrama

# ---- desenho "como na vida real" (B0.25) ----
PASSO_DIO = 26.0            # distancia entre portas do DIO (adaptador SC)
COLUNAS_DIO = 12            # portas por fileira
PORTAS_POR_BANDEJA = 24     # 2 fileiras de 12 por bandeja
ALT_FILEIRA_DIO = 44.0
LARGURA_CABO = 220.0
ALT_FIBRA = 15.0
LARGURA_ACOMODADOR = 332.0   # B0.57/B0.58: folga pro nome do splitter
ALT_SAIDA_SPLITTER = 15.0
LARGURA_ATIVO = {"OLT": 284.0, "SWITCH": 436.0, "RB": 316.0}
CELULA_MODULO = {"GPON-8": 32.0, "GPON-16": 32.0, "CONTROLE": 46.0,
                 "SFP": 34.0, "QSFP": 46.0}
ALT_FILEIRA_ATIVO = 46.0


def quantos(n, singular, plural=None):
    """'1 fusão', '3 fusões' (B0.53: nada de 'fusao(oes)')."""
    if plural is None:
        plural = singular + "s"
    return "%d %s" % (n, singular if n == 1 else plural)


def espacado(texto):
    """D I O - o espacamento entre letras que o tkinter nao tem, na mao.
    So pra textos curtos sem espaco dentro (o SVG junta espacos repetidos)."""
    return " ".join(str(texto))


def _bandejas_dio(n):
    """Lista com a quantidade de portas de cada bandeja (24, 24, ..., resto)."""
    n = max(1, n)
    return [min(PORTAS_POR_BANDEJA, n - i) for i in range(0, n, PORTAS_POR_BANDEJA)]


LARGURA_DIO_VERTICAL = 240.0
LARGURA_ATIVO_VERTICAL = 230.0
PORTAS_POR_BANDEJA_VERTICAL = 12     # bandeja de 12: casa com o tubo de 12 do cabo


def _bandejas_verticais(n):
    n = max(1, n)
    q = PORTAS_POR_BANDEJA_VERTICAL
    return [min(q, n - i) for i in range(0, n, q)]


def _alt_bandeja(qtd):
    fileiras = 1 if qtd <= COLUNAS_DIO else 2
    return fileiras * ALT_FILEIRA_DIO + 8.0


def _tubos_do_cabo(eq):
    """[(tubo, [fibras...]), ...] seguindo as fibras por tubo do cabo."""
    fpt = max(1, eq.fibras_por_tubo or FIBRAS_POR_TUBO_PADRAO)
    tubos = []
    for inicio in range(1, eq.num_portas + 1, fpt):
        tubos.append(((inicio - 1) // fpt + 1,
                      list(range(inicio, min(inicio + fpt, eq.num_portas + 1)))))
    return tubos


def _grade_ativo(eq, mod):
    """(celula, colunas, fileiras) de um modulo de OLT/SWITCH/RB."""
    largura = LARGURA_ATIVO.get(eq.tipo, 316.0)
    celula = CELULA_MODULO.get(mod.tipo, 34.0)
    colunas = max(1, int((largura - 28.0) // celula))
    fileiras = max(1, -(-mod.num_portas // colunas))
    return celula, colunas, fileiras


def layout_equipamento(eq):
    """Largura e altura da caixa do equipamento no diagrama (as duas medidas
    que o resto do programa usa pra posicionar e organizar)."""
    topo = ALT_TITULO + 8.0
    if eq.is_dio() and eq.orientacao == "vertical":
        bandejas = _bandejas_verticais(eq.num_portas)
        altura = topo + sum(16.0 + q * ALT_FIBRA for q in bandejas) + 8.0
        return {"largura": LARGURA_DIO_VERTICAL, "altura": altura}
    if eq.is_dio():
        colunas = max(1, min(COLUNAS_DIO, eq.num_portas))
        meia = colunas * PASSO_DIO + 18.0
        bandejas = _bandejas_dio(eq.num_portas)
        altura = (ALT_TITULO + 22.0 + sum(_alt_bandeja(q) for q in bandejas)
                  + 10.0 * (len(bandejas) - 1) + 12.0)
        return {"largura": 2 * meia + 44.0, "altura": altura, "meia": meia}
    if eq.is_cabo():
        altura = topo + sum(16.0 + len(f) * ALT_FIBRA for _, f in _tubos_do_cabo(eq)) + 8.0
        return {"largura": LARGURA_CABO, "altura": altura}
    if eq.tipo == TIPO_ACOMODADOR:
        altura = topo
        for mod in eq.modulos.values():
            saidas = mod.num_portas - 1
            altura += 18.0 + max(saidas * ALT_SAIDA_SPLITTER + 10.0, 44.0) + 10.0
        return {"largura": LARGURA_ACOMODADOR, "altura": max(altura + 4.0, ALT_TITULO + 40.0)}
    if eq.orientacao == "vertical":
        altura = topo + sum(16.0 + m.num_portas * ALT_FIBRA for m in eq.modulos.values())
        return {"largura": LARGURA_ATIVO_VERTICAL,
                "altura": max(altura + 8.0, ALT_TITULO + 40.0)}
    altura = topo
    for mod in eq.modulos.values():
        _, _, fileiras = _grade_ativo(eq, mod)
        altura += 18.0 + fileiras * ALT_FILEIRA_ATIVO + 8.0
    return {"largura": LARGURA_ATIVO.get(eq.tipo, 316.0),
            "altura": max(altura + 4.0, ALT_TITULO + 40.0)}


def cor_linha_fibra(cor, tema):
    """A cor da fibra, legivel no fundo: preta no tema escuro e branca no
    claro sumiriam, entao viram um cinza."""
    if tema.get("escuro") and cor == "#0b0b0b":
        return "#6a6a6a"
    if not tema.get("escuro") and cor == "#f0f0f0":
        return "#b8b8b8"
    return cor


def _ortogonal(p0, p3, xm, raio=7.0):
    """B0.56: caminho em angulo reto (sai na horizontal, desce/sobe em xm,
    entra na horizontal), com cantos levemente arredondados."""
    (x0, y0), (x3, y3) = p0, p3
    if abs(y3 - y0) < 0.5:
        return [p0, p3]
    r = min(raio, abs(y3 - y0) / 2.0, abs(xm - x0) or raio, abs(x3 - xm) or raio)
    sy = 1.0 if y3 > y0 else -1.0
    s1 = 1.0 if xm >= x0 else -1.0
    s2 = 1.0 if x3 >= xm else -1.0
    pts = [p0]
    # 1o canto: horizontal -> vertical
    for k in range(4):
        a = k / 3.0
        pts.append((xm - s1 * r * (1 - a) ** 1.6, y0 + sy * r * a ** 1.6))
    # 2o canto: vertical -> horizontal
    for k in range(4):
        a = k / 3.0
        pts.append((xm + s2 * r * a ** 1.6, y3 - sy * r * (1 - a) ** 1.6))
    pts.append(p3)
    return pts


def _e_jumper(rede, pa, pb):
    """Cordao (jumper): liga equipamento ativo ou a frente de DIO."""
    for eq_id, mod_id, _n in (pa, pb):
        eq = rede.equipamentos.get(eq_id)
        if eq is None:
            return False
        if eq.tipo in TIPOS_ATIVOS:
            continue
        if eq.is_dio() and mod_id == "F":
            continue
        return False
    return True


def _bezier(p0, c1, c2, p3, passos=22):
    """Amostra uma curva de bezier cubica como uma lista de pontos."""
    pts = []
    for i in range(passos + 1):
        t = i / float(passos)
        u = 1.0 - t
        a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
        pts.append((a * p0[0] + b * c1[0] + c * c2[0] + d * p3[0],
                    a * p0[1] + b * c1[1] + c * c2[1] + d * p3[1]))
    return pts


class Cena:
    """Lista de primitivas em coordenadas do "mundo" (y cresce pra baixo).
    Quem desenha (Canvas do tkinter, SVG ou PDF) so percorre esta lista."""

    def __init__(self, tema=None):
        self.itens = []        # dicts: ret | linha | texto | oval
        self.potencias = None  # dBm calculados (camada de potencia), se houver
        self.portas = {}       # (eq,mod,num) -> {"x","y","lado"}
        self.titulos = {}      # eq_id -> {"x0","y0","x1","y1"}
        self.tema = tema or TEMA
        self.minx = self.miny = 0.0
        self.maxx = self.maxy = 0.0

    def ret(self, x, y, w, h, fill=None, outline=None, largura=1.0, tags=()):
        self.itens.append({"t": "ret", "x": x, "y": y, "w": w, "h": h,
                           "fill": fill, "outline": outline, "lw": largura,
                           "tags": tuple(tags)})

    def linha(self, pontos, cor="#000000", largura=1.0, tracejado=None, tags=()):
        self.itens.append({"t": "linha", "pts": list(pontos), "cor": cor,
                           "lw": largura, "dash": tracejado, "tags": tuple(tags)})

    def texto(self, x, y, texto, tamanho=9.0, cor=None, ancora="w",
              negrito=False, tags=(), fundo=None, caber=None):
        """fundo: cor de uma pilula atras do texto (rotulo em cima de fibra).
        caber: largura maxima (B0.57); na tela o texto e cortado com '…' pela
        medida real da fonte (no zoom pequeno a letra tem tamanho minimo)."""
        it = {"t": "texto", "x": x, "y": y, "s": texto,
              "tam": tamanho, "cor": cor or self.tema["porta_cor"],
              "anc": ancora, "bold": negrito, "tags": tuple(tags)}
        if fundo:
            it["fundo"] = fundo
        if caber:
            it["caber"] = caber
        self.itens.append(it)

    def fluxo(self, x, y, partes, tamanho=6.6, cor=None):
        """Legenda em linha, alinhada a direita em x. partes: [(texto, quadrado)]
        onde quadrado e uma cor (ou None) desenhada antes do texto, ou o texto
        "|" pra um separador. Quem desenha mede as letras de verdade, entao
        nada encavala em nenhum zoom."""
        self.itens.append({"t": "fluxo", "x": x, "y": y, "partes": list(partes),
                           "tam": tamanho, "cor": cor or self.tema["tipo_cor"],
                           "tags": ()})

    def oval(self, x, y, raio, cor, largura=2.0, tags=()):
        self.itens.append({"t": "oval", "x": x, "y": y, "r": raio, "cor": cor,
                           "lw": largura, "tags": tuple(tags)})

    def calcular_limites(self, margem=30.0):
        xs, ys = [], []
        for it in self.itens:
            if it["t"] == "ret":
                xs += [it["x"], it["x"] + it["w"]]
                ys += [it["y"], it["y"] + it["h"]]
            elif it["t"] == "linha":
                xs += [p[0] for p in it["pts"]]
                ys += [p[1] for p in it["pts"]]
            elif it["t"] in ("texto", "oval", "fluxo"):
                xs.append(it["x"])
                ys.append(it["y"])
        if not xs:
            xs, ys = [0.0, 400.0], [0.0, 300.0]
        self.minx, self.maxx = min(xs) - margem, max(xs) + margem
        self.miny, self.maxy = min(ys) - margem, max(ys) + margem
        return self.minx, self.miny, self.maxx, self.maxy

    def pintar_grade(self, passo=20.0):
        """B0.59: grade de prancheta bem fina atras do desenho (logo depois do
        fundo); a cada 5 quadrados, uma linha um pouco mais forte."""
        t = self.tema
        linhas = []
        x0 = (int(self.minx // passo) + 1) * passo
        k = int(round(x0 / passo))
        x = x0
        while x < self.maxx:
            linhas.append({"t": "linha", "pts": [(x, self.miny), (x, self.maxy)],
                           "cor": t["grade_forte"] if k % 5 == 0 else t["grade"],
                           "lw": 0.5, "dash": None, "tags": ("grade",)})
            x += passo
            k += 1
        y0 = (int(self.miny // passo) + 1) * passo
        k = int(round(y0 / passo))
        y = y0
        while y < self.maxy:
            linhas.append({"t": "linha", "pts": [(self.minx, y), (self.maxx, y)],
                           "cor": t["grade_forte"] if k % 5 == 0 else t["grade"],
                           "lw": 0.5, "dash": None, "tags": ("grade",)})
            y += passo
            k += 1
        self.itens[1:1] = linhas

    def pintar_fundo(self):
        """Fundo do tamanho exato da cena, atras de tudo."""
        self.itens.insert(0, {"t": "ret", "x": self.minx, "y": self.miny,
                              "w": self.largura, "h": self.altura,
                              "fill": self.tema["fundo"], "outline": None,
                              "lw": 0, "tags": ("fundo",)})

    @property
    def largura(self):
        return self.maxx - self.minx

    @property
    def altura(self):
        return self.maxy - self.miny


def _estilo_fusao(rede, f, tema):
    """Cor e tracejado da linha de uma fusao:
    - as 2 fibras de uma porta duplex: cores quente/fria e tracejado;
    - fibra de cabo: a cor da propria fibra (codigo ABNT);
    - cordao (frente do DIO, porta de ativo): amarelo, como o cordao monomodo;
    - o resto (bandeja, splitter): cinza."""
    for eq_id, mod_id, num in f.pontas():
        eq = rede.equipamentos.get(eq_id)
        if eq is None or eq.tem_lados():
            continue
        if rede.tipo_gbic_porta(eq_id, mod_id, num) == DUPLEX:
            irmas = sorted(rede.fusoes_na_porta(eq_id, mod_id, num), key=lambda x: x.id)
            indice = [x.id for x in irmas].index(f.id) if f in irmas else 0
            return (tema["duplex1"] if indice == 0 else tema["duplex2"]), (5, 4)
    for eq_id, mod_id, num in f.pontas():
        eq = rede.equipamentos.get(eq_id)
        if eq is not None and eq.is_cabo():
            return cor_linha_fibra(cor_fibra(num, eq.fibras_por_tubo)[1], tema), None
    for eq_id, mod_id, num in f.pontas():
        eq = rede.equipamentos.get(eq_id)
        if eq is not None and (eq.tipo in TIPOS_ATIVOS or (eq.is_dio() and mod_id == "F")):
            return tema["cordao"], None
    return tema["fibra"], None


def _distribuir(topo, base, indice, quantidade):
    """Ponto de saida da fibra na borda: espalha as portas de um grupo ao
    longo da altura dele, pra as linhas nao sairem todas do mesmo ponto."""
    if quantidade <= 1:
        return (topo + base) / 2.0
    return topo + 4.0 + indice * (base - topo - 8.0) / float(quantidade - 1)


def _cor_status(t, status):
    return {"livre": t["vazio"], "parcial": t["parcial"], "completa": t["uso"]}[status]


def _desenhar_titulo(cena, eq, x0, y0, largura, subtitulo):
    t = cena.tema
    tag_eq, tag_tit = "eq:%s" % eq.id, "titulo:%s" % eq.id
    cena.ret(x0, y0, largura, ALT_TITULO, fill=t["chassi_titulo"], outline=t["chassi_borda"],
             largura=t["caixa_lw"], tags=(tag_eq, tag_tit))
    # duas linhas: o nome nunca briga com o tipo (antes "CTO-Bairro-01OMODADOR")
    util = largura - 24.0
    nome = caber_texto(eq.nome, util, 9.0, True)
    cena.texto(x0 + 12, y0 + 12.0, nome, 9.0, t["titulo_cor"], "w", True,
               tags=(tag_eq, tag_tit), caber=util)
    cena.texto(x0 + 12, y0 + 25.0, caber_texto(subtitulo, util, t["tipo_tam"]),
               t["tipo_tam"], t["tipo_cor"], "w", tags=(tag_eq, tag_tit), caber=util)
    cena.titulos[eq.id] = {"x0": x0, "y0": y0, "x1": x0 + largura, "y1": y0 + ALT_TITULO}


ESPACO_MIN_CONEXAO = 13.0   # distancia minima entre duas saidas de fibra na borda


def _registrar(cena, chave, cx, cy, ax, ay, lado, grupo=None):
    """Guarda onde a porta esta (centro, pra clicar e centralizar) e de onde
    sai a fibra (ancora na borda da caixa). Com 'grupo' (topo, base), a
    altura da saida e decidida depois, so entre as portas que tem fusao."""
    cena.portas[chave] = {"x": cx, "y": cy, "ax": ax, "ay": ay, "lado": lado,
                          "grupo": grupo}


def _espalhar(desejados, topo, base, espaco):
    """Posicoes em ordem, cada uma o mais perto possivel da desejada, com
    'espaco' minimo entre vizinhas e dentro de [topo, base]."""
    n = len(desejados)
    if n == 0:
        return []
    if n > 1 and (base - topo) < espaco * (n - 1):
        # nao cabe na altura da caixa: desce alem dela (vira uma regua de
        # conexao presa na borda) em vez de apertar as saidas
        return [topo + i * espaco for i in range(n)]
    ys = []
    for d in desejados:
        y = max(d, topo) if not ys else max(d, ys[-1] + espaco)
        ys.append(y)
    ys[-1] = min(ys[-1], base)
    for i in range(n - 2, -1, -1):
        ys[i] = min(ys[i], ys[i + 1] - espaco)
    if ys[0] < topo:                       # nao coube encostado: desce tudo
        ys = [topo + i * espaco for i in range(n)]
    return ys


def _resolver_conexoes(cena, rede):
    """Saida das fibras na borda: so as portas com fusao ganham saida, cada
    uma na altura da propria porta (ou o mais perto possivel), com espaco
    pra ver qual linha e de qual porta."""
    grupos = {}
    for chave, p in cena.portas.items():
        if p["grupo"] is not None and rede.fusoes_na_porta(*chave):
            grupos.setdefault(p["grupo"], []).append(chave)
    for (gid, topo, base), chaves in grupos.items():
        # ordem natural (fileira, numero): a porta 1 sai em cima da 2, e as
        # linhas pra outro equipamento em ordem nao se cruzam
        chaves.sort(key=lambda c: (cena.portas[c]["y"], c[2]))
        desejados = [cena.portas[c]["y"] for c in chaves]
        ys = _espalhar(desejados, topo + 4, base - 4, ESPACO_MIN_CONEXAO)
        for c, y in zip(chaves, ys):
            cena.portas[c]["ay"] = y
        if ys[-1] > base - 4:
            ax = cena.portas[chaves[0]]["ax"]
            t = cena.tema
            cena.ret(ax - 5, base - 2, 10, ys[-1] + 9 - base, fill=t["chassi"],
                     outline=t["chassi_borda"], largura=t["caixa_lw"])


def _desenhar_conexoes(cena, rede):
    """Conector bem visivel na borda de cada porta ligada, na cor da linha,
    com o numero da porta do lado (DIO e ativos)."""
    t = cena.tema
    for chave, p in cena.portas.items():
        fusoes = rede.fusoes_na_porta(*chave)
        ax, ay = p["ax"], p["ay"]
        tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
        if not fusoes:
            if p["grupo"] is None:
                cena.ret(ax - 1.4, ay - 1.4, 2.8, 2.8, fill=t["ferrolho"], outline=None)
            continue
        cor, _ = _estilo_fusao(rede, fusoes[0], t)
        fora = 1.0 if p["lado"] == "direita" else -1.0
        # plugue: corpo fino na cor da fibra pra fora da caixa + ferrolho
        # encostado na borda (em vez do quadrado grande)
        corpo_x = ax if fora > 0 else ax - 7.0
        cena.ret(corpo_x, ay - 2.2, 7.0, 4.4, fill=cor, outline=None, tags=(tag,))
        cena.ret(ax - 1.5 if fora > 0 else ax - 1.5, ay - 1.2, 3.0, 2.4, fill=t["ferrolho"],
                 outline=None, tags=(tag,))
        if p["grupo"] is not None:
            cena.texto(ax + fora * 8.0, ay - 5.0, rede.rotulo_porta(*chave), 6.4,
                       t["numero"], "w" if fora > 0 else "e", True, tags=(tag,))



def _tipo_do_modulo(rede, eq, mod):
    """'  ·  SC/APC' quando todas as portas do modulo tem o mesmo conector."""
    tipos = {rede.conector_da_porta(eq.id, mod.id, n) for n in mod.portas}
    if len(tipos) == 1:
        c, p = tipos.pop()
        if c:
            return "  ·  %s/%s" % (c, p)
    return "  ·  conectores mistos" if len(tipos) > 1 else ""


def _desenhar_potencias(cena, rede, potencias):
    """Valor em dBm do lado de fora de cada porta por onde o sinal passa
    (abaixo da linha, pra nao brigar com o numero da porta)."""
    t = cena.tema
    for chave, dbm in potencias["portas"].items():
        p = cena.portas.get(chave)
        if p is None:
            continue
        fora = 1.0 if p["lado"] == "direita" else -1.0
        fonte = chave in potencias["fontes"]
        texto = ("TX " if fonte else "") + formatar_dbm(dbm)
        cor = t["ui_acento"] if fonte else cor_nivel(t, dbm)
        x = p["ax"] + fora * 9.0
        y = p["ay"] + (6.5 if not fonte else -6.0)
        cena.ret(x - (0 if fora > 0 else 1) * (len(texto) * 3.6) - 1, y - 4, len(texto) * 3.6 + 2,
                 8, fill=t["fundo"], outline=None)
        cena.texto(x, y, texto, 5.8, cor, "w" if fora > 0 else "e", True)


def cor_polimento(t, polimento, padrao=None):
    return {"APC": t["apc"], "UPC": t["upc"]}.get(polimento, padrao or t["adaptador_borda"])


def _adaptador(cena, rede, chave, cx, cy, larg, alt, tags):
    """Adaptador/conector visto de frente: a borda na cor do polimento (APC
    verde, UPC azul); com fibra ligada, o conector aparece encaixado na mesma
    cor. Duplex (sempre LC) tem dois furos, um pra cada fibra."""
    t = cena.tema
    conector, polimento = rede.conector_da_porta(*chave)
    cor = cor_polimento(t, polimento)
    duplex = rede.tipo_gbic_porta(*chave) == DUPLEX
    usadas = len(rede.fusoes_na_porta(*chave))
    cena.ret(cx - larg / 2.0, cy - alt / 2.0, larg, alt, fill=t["caixa_fundo"], outline=cor,
             largura=1.0, tags=tags)
    furos = 2 if duplex else 1
    fw = (larg - 6.0 - 2.0 * (furos - 1)) / furos
    fh = alt - 6.0 if conector != "LC" or duplex else alt - 7.0
    for k in range(furos):
        fx = cx - larg / 2.0 + 3.0 + k * (fw + 2.0)
        ocupado = usadas > k
        cena.ret(fx, cy - fh / 2.0, fw, fh, fill=cor if ocupado else None,
                 outline=None if ocupado else t["adaptador_borda"], largura=0.65, tags=tags)
    return conector, polimento, duplex


def _desenhar_dio(cena, rede, eq, x0, y0, info):
    """DIO como o painel real: bandejas de 24 (2 fileiras de 12), traseira
    (fusao) de um lado e frente (conector) do outro."""
    t = cena.tema
    largura, meia = info["largura"], info["meia"]
    tag_eq = "eq:%s" % eq.id
    frente_dir = eq.lado_efetivo() == "direita"
    x_esq, x_dir = x0 + 12.0, x0 + largura - 12.0 - meia
    x_lado = {"T": x_esq if frente_dir else x_dir, "F": x_dir if frente_dir else x_esq}
    sub = {"T": "TRASEIRA  ·  FUSÃO", "F": "FRENTE  ·  CONECTOR"}
    for lado in ("T", "F"):
        cena.texto(x_lado[lado] + meia / 2.0, y0 + ALT_TITULO + 11, sub[lado], 6.0,
                   t["tipo_cor"], "center", tags=(tag_eq,))
    y = y0 + ALT_TITULO + 22.0
    inicio = 1
    for qtd in _bandejas_dio(eq.num_portas):
        alt = _alt_bandeja(qtd)
        for lado in ("T", "F"):
            bx = x_lado[lado]
            na_esquerda = bx == x_esq
            cena.ret(bx, y, meia, alt, fill=t["bandeja"], outline=t["chassi_borda"],
                     largura=0.8, tags=(tag_eq,))
            for i in range(qtd):
                num = inicio + i
                fileira, coluna = divmod(i, COLUNAS_DIO)
                px = bx + 9.0 + coluna * PASSO_DIO
                py = y + 4.0 + fileira * ALT_FILEIRA_DIO
                status = rede.porta_status(eq.id, lado, num)
                usado = status != "livre"
                tag = "porta:%s|%s|%d" % (eq.id, lado, num)
                cena.texto(px + 11, py + 7, str(num), 6.4, t["numero"], "center", True,
                           tags=(tag_eq, tag))
                cena.ret(px + 2, py + 12, 18, 18, fill=t["adaptador"],
                         outline=t["adaptador_borda"], largura=0.8, tags=(tag_eq, tag))
                if lado == "T":
                    cena.ret(px + 7, py + 17, 8, 8, fill=t["fusao_ok"] if usado else t["vazio"],
                             outline=None, tags=(tag_eq, tag))
                else:
                    _adaptador(cena, rede, (eq.id, "F", num), px + 11, py + 21, 16, 14,
                               (tag_eq, tag))
                cena.ret(px + 2, py + 32, 18, 2, fill=t["uso"] if usado else t["led_off"],
                         outline=None, tags=(tag_eq, tag))
                ax = x0 if na_esquerda else x0 + largura
                _registrar(cena, (eq.id, lado, num), px + 11, py + 21, ax, py + 21,
                           "esquerda" if na_esquerda else "direita",
                           grupo=((eq.id, lado), y0 + ALT_TITULO + 2.0,
                                  y0 + info["altura"]))
        inicio += qtd
        y += alt + 10.0
    # setinha no meio: o sinal atravessa o adaptador
    cx, cy = x0 + largura / 2.0, y0 + ALT_TITULO + 22.0 + 20.0
    d = 3.0 if frente_dir else -3.0
    cena.linha([(cx - d, cy - 5), (cx + d, cy), (cx - d, cy + 5)], t["tipo_cor"], 1.2,
               tags=(tag_eq,))


def _desenhar_dio_vertical(cena, rede, eq, x0, y0, info):
    """DIO em pe: uma porta por linha, traseira (fusao) de um lado e frente
    (conector) do outro, bandejas de 12. As linhas ficam na mesma altura das
    fibras do cabo ao lado, entao a fibra N chega reto na porta N."""
    t = cena.tema
    largura = info["largura"]
    tag_eq = "eq:%s" % eq.id
    frente_dir = eq.lado_efetivo() == "direita"
    y = y0 + ALT_TITULO + 8.0
    inicio = 1
    for b, qtd in enumerate(_bandejas_verticais(eq.num_portas)):
        cena.texto(x0 + largura / 2.0, y + 8, "BANDEJA %d" % (b + 1), 6.2, t["modulo_cor"],
                   "center", tags=(tag_eq,))
        # rotulo de cada lado centrado em cima da coluna de adaptadores
        cena.texto(x0 + 26, y + 8, "FRENTE" if not frente_dir else "TRASEIRA", 5.4,
                   t["tipo_cor"], "center", tags=(tag_eq,))
        cena.texto(x0 + largura - 26, y + 8, "FRENTE" if frente_dir else "TRASEIRA", 5.4,
                   t["tipo_cor"], "center", tags=(tag_eq,))
        y += 16.0
        cena.ret(x0 + 6, y - 1, largura - 12, qtd * ALT_FIBRA + 2, fill=t["bandeja"],
                 outline=t["chassi_borda"], largura=0.8, tags=(tag_eq,))
        for i in range(qtd):
            num = inicio + i
            cy = y + ALT_FIBRA / 2.0
            # passagem interna (adaptador): fio fino ligando os dois lados
            cena.linha([(x0 + 40, cy), (x0 + largura - 40, cy)], t["led_off"], 1.0,
                       tags=(tag_eq,))
            cena.ret(x0 + largura / 2.0 - 13, cy - 6, 26, 12, fill=t["bandeja"], outline=None,
                     tags=(tag_eq,))
            cena.texto(x0 + largura / 2.0, cy, str(num), 6.6, t["numero"], "center", True,
                       tags=(tag_eq, "porta:%s|%s|%d" % (eq.id, "F", num)))
            for lado in ("T", "F"):
                na_esquerda = (lado == "T") == frente_dir
                tag = "porta:%s|%s|%d" % (eq.id, lado, num)
                usadas = len(rede.fusoes_na_porta(eq.id, lado, num))
                cx = x0 + 26 if na_esquerda else x0 + largura - 26
                if lado == "F":
                    conector, polimento, duplex = _adaptador(
                        cena, rede, (eq.id, "F", num), cx, cy, 22, 12, (tag_eq, tag))
                    tx = cx - 16 if not na_esquerda else cx + 16
                    cena.texto(tx, cy, texto_conector(conector, polimento,
                                                      duplex).replace(" duplex", " dx"),
                               5.2, cor_polimento(t, polimento, t["tipo_cor"]),
                               "e" if not na_esquerda else "w", tags=(tag_eq, tag))
                else:
                    duplex = rede.tipo_gbic_porta(eq.id, "T", num) == DUPLEX
                    cena.ret(cx - 11, cy - 6, 22, 12, fill=t["adaptador"],
                             outline=t["adaptador_borda"], largura=0.8, tags=(tag_eq, tag))
                    for k in range(2 if duplex else 1):
                        largura_f = 12 if not duplex else 6
                        fx = cx - 6 + k * 7 if duplex else cx - 6
                        cena.ret(fx, cy - 3, largura_f - (1 if duplex else 0), 6,
                                 fill=t["fusao_ok"] if usadas > k else t["vazio"],
                                 outline=None, tags=(tag_eq, tag))
                _registrar(cena, (eq.id, lado, num), cx, cy, x0 if na_esquerda else x0 + largura,
                           cy, "esquerda" if na_esquerda else "direita")
            y += ALT_FIBRA
        inicio += qtd


def _desenhar_cabo(cena, rede, eq, x0, y0, info):
    """Cabo com os tubos e as fibras nas cores ABNT; ponta A de um lado e
    ponta B do outro."""
    t = cena.tema
    largura = info["largura"]
    tag_eq = "eq:%s" % eq.id
    b_dir = eq.lado_efetivo() == "direita"
    y = y0 + ALT_TITULO + 8.0
    for tubo, fibras in _tubos_do_cabo(eq):
        nome_t, cor_t = _cor_abnt(tubo - 1)
        cena.ret(x0 + 12, y + 4, 12, 8, fill=cor_t, outline=t["adaptador_borda"], largura=0.6,
                 tags=(tag_eq,))
        cena.texto(x0 + 30, y + 8, "TUBO %d  ·  %s" % (tubo, nome_t.upper()), 6.2,
                   t["modulo_cor"], "w", tags=(tag_eq,))
        y += 16.0
        topo = y
        for num in fibras:
            nome_f, cor_f = cor_fibra(num, eq.fibras_por_tubo)
            cy = y + ALT_FIBRA / 2.0
            cena.linha([(x0 + 34, cy), (x0 + largura - 34, cy)], cor_linha_fibra(cor_f, t),
                       1.2, tags=(tag_eq,))
            cena.ret(x0 + largura / 2.0 - 13, cy - 6, 26, 12, fill=t["chassi"], outline=None,
                     tags=(tag_eq,))
            cena.texto(x0 + largura / 2.0, cy, str(num), 6.4, t["numero"], "center", True,
                       tags=(tag_eq,))
            for lado in ("A", "B"):
                na_esquerda = (lado == "A") == b_dir
                tag = "porta:%s|%s|%d" % (eq.id, lado, num)
                usado = bool(rede.fusoes_na_porta(eq.id, lado, num))
                cx = x0 + 24 if na_esquerda else x0 + largura - 24
                # fibra com a capinha colorida (tubete) e a ponta
                cena.ret(cx - 9, cy - 2.5, 18, 5, fill=cor_f, outline=t["adaptador_borda"],
                         largura=0.5, tags=(tag_eq, tag))
                fx = cx - 13 if na_esquerda else cx + 9
                cena.ret(fx, cy - 1.5, 4, 3, fill=t["uso"] if usado else t["ferrolho"],
                         outline=None, tags=(tag_eq, tag))
                ax = x0 if na_esquerda else x0 + largura
                _registrar(cena, (eq.id, lado, num), cx, cy, ax, cy,
                           "esquerda" if na_esquerda else "direita")
            y += ALT_FIBRA
        cena.ret(x0 + 4, topo, 3, y - topo, fill=cor_t, outline=None, tags=(tag_eq,))


def _desenhar_acomodador(cena, rede, eq, x0, y0, info):
    """CTO/acomodador: cada splitter PLC com a entrada de um lado e as saidas
    conectorizadas do outro."""
    t = cena.tema
    largura = info["largura"]
    tag_eq = "eq:%s" % eq.id
    saidas_esq = eq.lado_efetivo() == "esquerda"
    y = y0 + ALT_TITULO + 8.0
    for mod in eq.modulos.values():
        cab = "%s  ·  PLC %s%s" % (mod.nome.upper(), mod.tipo, _tipo_do_modulo(rede, eq, mod))
        cena.texto(x0 + 12, y + 8, caber_texto(cab, largura - 24.0, 6.2), 6.2,
                   t["modulo_cor"], "w", tags=(tag_eq,), caber=largura - 24.0)
        y += 18.0
        saidas = sorted(n for n in mod.portas if n != 1)
        alt = max(len(saidas) * ALT_SAIDA_SPLITTER + 10.0, 44.0)
        bx = x0 + largura / 2.0 - 26
        cena.ret(bx, y, 52, alt, fill=t["adaptador"], outline=t["adaptador_borda"],
                 largura=0.8, tags=(tag_eq,))
        cena.texto(bx + 26, y + alt / 2.0, mod.tipo, 8.0, t["titulo_cor"], "center", True,
                   tags=(tag_eq,), caber=48.0)
        # entrada (ENT), no lado oposto das saidas
        meio = y + alt / 2.0
        ent_cx = x0 + largura - 34 if saidas_esq else x0 + 34
        borda_corpo = bx + 52 if saidas_esq else bx
        cena.linha([(borda_corpo, meio), (ent_cx + (-8 if saidas_esq else 8), meio)],
                   t["ferrolho"], 1.6, tags=(tag_eq,))
        tag = "porta:%s|%s|%d" % (eq.id, mod.id, 1)
        status = rede.porta_status(eq.id, mod.id, 1)
        _adaptador(cena, rede, (eq.id, mod.id, 1), ent_cx, meio, 16, 14, (tag_eq, tag))
        cena.texto(ent_cx, meio - 13, "ENT", 6.0, t["tipo_cor"], "center", tags=(tag_eq, tag))
        _registrar(cena, (eq.id, mod.id, 1), ent_cx, meio,
                   x0 + largura if saidas_esq else x0, meio,
                   "direita" if saidas_esq else "esquerda")
        # saidas
        for k, num in enumerate(saidas):
            cy = y + 5.0 + k * ALT_SAIDA_SPLITTER + ALT_SAIDA_SPLITTER / 2.0
            cx = x0 + 30 if saidas_esq else x0 + largura - 30
            corpo = bx if saidas_esq else bx + 52
            cena.linha([(corpo, cy), (cx + (28 if saidas_esq else -28), cy)], t["ferrolho"],
                       0.8, tags=(tag_eq,))
            tag = "porta:%s|%s|%d" % (eq.id, mod.id, num)
            status = rede.porta_status(eq.id, mod.id, num)
            _adaptador(cena, rede, (eq.id, mod.id, num), cx, cy, 16, 12, (tag_eq, tag))
            cena.texto(cx + 11 if saidas_esq else cx - 11, cy, rede.rotulo_porta(eq.id, mod.id, num), 6.0,
                       t["tipo_cor"], "w" if saidas_esq else "e", tags=(tag_eq, tag))
            _registrar(cena, (eq.id, mod.id, num), cx, cy, x0 if saidas_esq else x0 + largura,
                       cy, "esquerda" if saidas_esq else "direita")
        y += alt + 10.0
    if not eq.modulos:
        cena.texto(x0 + largura / 2.0, y0 + ALT_TITULO + 20, "sem splitter", 6.6,
                   t["tipo_cor"], "center", tags=(tag_eq,))


def _desenhar_ativo(cena, rede, eq, x0, y0, info):
    """OLT/SWITCH/RB: cada placa ou grupamento como uma fileira de gaiolas
    SFP; com fusao, aparece o modulo encaixado e o LED aceso."""
    t = cena.tema
    largura = info["largura"]
    tag_eq = "eq:%s" % eq.id
    portas_esq = eq.lado_efetivo() == "esquerda"
    y = y0 + ALT_TITULO + 8.0
    for mod in eq.modulos.values():
        extra = "  ·  GBIC %s" % mod.gbic_fixo if mod.gbic_fixo else ""
        cena.texto(x0 + 12, y + 8, caber_texto(mod.nome.upper() + extra, largura - 24.0, 6.2),
                   6.2, t["modulo_cor"], "w", tags=(tag_eq,), caber=largura - 24.0)
        y += 18.0
        celula, colunas, fileiras = _grade_ativo(eq, mod)
        gaiola = celula - 6.0
        numeros = sorted(mod.portas)
        alt = fileiras * ALT_FILEIRA_ATIVO
        for i, num in enumerate(numeros):
            fileira, coluna = divmod(i, colunas)
            px = x0 + 14.0 + coluna * celula
            py = y + fileira * ALT_FILEIRA_ATIVO
            tag = "porta:%s|%s|%d" % (eq.id, mod.id, num)
            status = rede.porta_status(eq.id, mod.id, num)
            usadas = len(rede.fusoes_na_porta(eq.id, mod.id, num))
            duplex = rede.tipo_gbic_porta(eq.id, mod.id, num) == DUPLEX
            cena.texto(px + gaiola / 2.0, py + 7, rede.rotulo_porta(eq.id, mod.id, num), 6.4,
                       t["numero"], "center", True, tags=(tag_eq, tag))
            cena.ret(px, py + 12, gaiola, 20, fill=t["adaptador"], outline=t["adaptador_borda"],
                     largura=0.8, tags=(tag_eq, tag))
            cor_mod = cor_polimento(t, rede.conector_da_porta(eq.id, mod.id, num)[1], t["sfp"])
            if duplex:                   # LC duplex: dois furos (TX / RX)
                furo = (gaiola - 14.0) / 2.0
                for k in range(2):
                    fx = px + 5 + k * (furo + 4)
                    cena.ret(fx, py + 16, furo, 12, fill=t["slot"], outline=None,
                             tags=(tag_eq, tag))
                    if usadas > k:
                        cena.ret(fx + 2, py + 18, furo - 4, 8, fill=cor_mod, outline=None,
                                 tags=(tag_eq, tag))
            else:
                cena.ret(px + 5, py + 16, gaiola - 10, 12, fill=t["slot"], outline=None,
                         tags=(tag_eq, tag))
                if usadas:
                    cena.ret(px + 8, py + 18, gaiola - 16, 8, fill=cor_mod, outline=None,
                             tags=(tag_eq, tag))
            led = {"livre": t["led_off"], "parcial": t["parcial"], "completa": t["uso"]}[status]
            cena.ret(px + gaiola / 2.0 - 2, py + 35, 4, 4, fill=led, outline=None,
                     tags=(tag_eq, tag))
            ax = x0 if portas_esq else x0 + largura
            _registrar(cena, (eq.id, mod.id, num), px + gaiola / 2.0, py + 22, ax, py + 22,
                       "esquerda" if portas_esq else "direita",
                       grupo=((eq.id, "lado"), y0 + ALT_TITULO + 2.0, y0 + info["altura"]))
        y += alt + 8.0
    if not eq.modulos:
        cena.texto(x0 + largura / 2.0, y0 + ALT_TITULO + 20,
                   "sem placa" if eq.tipo == "OLT" else "sem grupamento", 6.6,
                   t["tipo_cor"], "center", tags=(tag_eq,))


def _desenhar_ativo_vertical(cena, rede, eq, x0, y0, info):
    """OLT/switch/RB em pe: cada placa (ou grupamento) e uma coluna de portas,
    uma por linha, com a gaiola SFP virada pra borda - igual ao DIO em pe,
    entao a porta 0 da placa fica na altura da porta 1 do DIO ao lado."""
    t = cena.tema
    largura = info["largura"]
    tag_eq = "eq:%s" % eq.id
    portas_esq = eq.lado_efetivo() == "esquerda"
    y = y0 + ALT_TITULO + 8.0
    for mod in eq.modulos.values():
        extra = " · GBIC %s" % mod.gbic_fixo if mod.gbic_fixo else ""
        texto = caber_texto(mod.nome.upper() + extra, largura - 28.0, 6.0)
        cena.texto(x0 + largura / 2.0, y + 8, texto, 6.0, t["modulo_cor"], "center",
                   tags=(tag_eq,), caber=largura - 28.0)
        y += 16.0
        cena.ret(x0 + 6, y - 1, largura - 12, mod.num_portas * ALT_FIBRA + 2,
                 fill=t["bandeja"], outline=t["chassi_borda"], largura=0.8, tags=(tag_eq,))
        for num in sorted(mod.portas):
            cy = y + ALT_FIBRA / 2.0
            tag = "porta:%s|%s|%d" % (eq.id, mod.id, num)
            status = rede.porta_status(eq.id, mod.id, num)
            usadas = len(rede.fusoes_na_porta(eq.id, mod.id, num))
            duplex = rede.tipo_gbic_porta(eq.id, mod.id, num) == DUPLEX
            cx = x0 + 28 if portas_esq else x0 + largura - 28
            conector, polimento = rede.conector_da_porta(eq.id, mod.id, num)
            cor_mod = cor_polimento(t, polimento, t["sfp"])
            # gaiola SFP vista de frente, virada pra borda
            cena.ret(cx - 13, cy - 6, 26, 12, fill=t["adaptador"], outline=t["adaptador_borda"],
                     largura=0.8, tags=(tag_eq, tag))
            if duplex:
                for k in range(2):
                    fx = cx - 10 + k * 11
                    cena.ret(fx, cy - 3.5, 9, 7, fill=t["slot"], outline=None, tags=(tag_eq, tag))
                    if usadas > k:
                        cena.ret(fx + 1.5, cy - 2, 6, 4, fill=cor_mod, outline=None,
                                 tags=(tag_eq, tag))
            else:
                cena.ret(cx - 10, cy - 3.5, 20, 7, fill=t["slot"], outline=None, tags=(tag_eq, tag))
                if usadas:
                    cena.ret(cx - 8, cy - 2, 16, 4, fill=cor_mod, outline=None,
                             tags=(tag_eq, tag))
            # numero (OLT conta de 0), o tipo do conector e o LED, por dentro
            nx = cx + 22 if portas_esq else cx - 22
            cena.texto(nx, cy, rede.rotulo_porta(eq.id, mod.id, num), 6.6, t["numero"],
                       "w" if portas_esq else "e", True, tags=(tag_eq, tag))
            cena.texto(nx + (18 if portas_esq else -18), cy,
                       texto_conector(conector, polimento, duplex), 5.4,
                       cor_polimento(t, polimento, t["tipo_cor"]),
                       "w" if portas_esq else "e", tags=(tag_eq, tag))
            led = {"livre": t["led_off"], "parcial": t["parcial"], "completa": t["uso"]}[status]
            lx = x0 + largura - 20 if portas_esq else x0 + 16
            cena.ret(lx, cy - 2, 4, 4, fill=led, outline=None, tags=(tag_eq, tag))
            _registrar(cena, (eq.id, mod.id, num), cx, cy, x0 if portas_esq else x0 + largura,
                       cy, "esquerda" if portas_esq else "direita")
            y += ALT_FIBRA
    if not eq.modulos:
        cena.texto(x0 + largura / 2.0, y0 + ALT_TITULO + 20,
                   "sem placa" if eq.tipo == "OLT" else "sem grupamento", 6.6,
                   t["tipo_cor"], "center", tags=(tag_eq,))


def _subtitulo(rede, eq):
    if eq.is_dio():
        return "%d PORTAS" % eq.num_portas
    if eq.is_cabo():
        if eq.enlace:
            m = float(eq.enlace.get("metros") or 0)
            return "%dFO  ->  %s (%s)" % (eq.num_portas, eq.enlace.get("titulo") or eq.enlace.get("diagrama"),
                                          ("%.2f km" % (m / 1000)).replace(".", ",") if m >= 1000 else "%.0f m" % m)
        return "%dFO" % eq.num_portas
    if eq.tipo == TIPO_ACOMODADOR:
        return "ACOMODADOR  ·  %d SPLITTER%s" % (len(eq.modulos), "" if len(eq.modulos) == 1 else "S")
    return eq.tipo


def cor_nivel(t, dbm):
    """Verde / laranja / vermelho pela potencia que chega (faixas do GPON)."""
    return {"ok": t["uso"], "alerta": t["ui_aviso"], "critico": t["ui_erro"]}[
        classificar_potencia(dbm)]


def montar_cena(rede, selecionado=None, com_legenda=True, destaque=None, tema=None,
                selecao_lote=None, potencias=None, legenda_no_desenho=True):
    """Constroi a cena completa do diagrama a partir da rede.
    destaque: ids de fusoes pra desenhar realcadas (usado pelo rastreio).
    tema: usa o tema ativo do programa se nao for informado."""
    t = tema or TEMA
    cena = Cena(t)
    destaque = destaque or set()

    for eq in sorted(rede.equipamentos.values(), key=lambda e: e.ordem):
        info = layout_equipamento(eq)
        x0, y0 = eq.pos_x, eq.pos_y
        cena.ret(x0, y0, info["largura"], info["altura"], fill=t["chassi"],
                 outline=t["chassi_borda"], largura=t["caixa_lw"], tags=("eq:%s" % eq.id,))
        _desenhar_titulo(cena, eq, x0, y0, info["largura"], _subtitulo(rede, eq))
        if eq.is_dio() and eq.orientacao == "vertical":
            _desenhar_dio_vertical(cena, rede, eq, x0, y0, info)
        elif eq.is_dio():
            _desenhar_dio(cena, rede, eq, x0, y0, info)
        elif eq.is_cabo():
            _desenhar_cabo(cena, rede, eq, x0, y0, info)
        elif eq.tipo == TIPO_ACOMODADOR:
            _desenhar_acomodador(cena, rede, eq, x0, y0, info)
        elif eq.orientacao == "vertical":
            _desenhar_ativo_vertical(cena, rede, eq, x0, y0, info)
        else:
            _desenhar_ativo(cena, rede, eq, x0, y0, info)

    _resolver_conexoes(cena, rede)
    itens_equipamentos = cena.itens
    cena.itens = []
    por_cima = []          # destaque do rastreio e rotulos ficam acima das caixas
    # B0.55: caixas dos rotulos ja desenhados (pra nao encavalar); B0.57: as
    # caixas dos equipamentos entram tambem, pro rotulo nao cair em cima delas
    # B0.58: com 8 de folga em volta, o rotulo nem encosta na borda da caixa
    rotulos_postos = [(e.pos_x - 8, e.pos_y - 8, e.pos_x + layout_equipamento(e)["largura"] + 8,
                       e.pos_y + layout_equipamento(e)["altura"] + 8, "caixa")
                      for e in rede.equipamentos.values()]

    # ---- fusoes ----
    cena.caminhos = {}     # B0.59: fusao_id -> pontos da linha (pulso do rastreio)
    for f in sorted(rede.fusoes.values(), key=lambda x: x.id):
        pa, pb = f.pontas()
        if pa not in cena.portas or pb not in cena.portas:
            continue
        a, b = cena.portas[pa], cena.portas[pb]
        p0, p3 = (a["ax"], a["ay"]), (b["ax"], b["ay"])
        cor, dash = _estilo_fusao(rede, f, t)
        if a["lado"] == b["lado"]:
            # as duas pontas olham pro mesmo lado: arco pra fora, em vez de
            # atravessar as caixas por dentro
            fora = 60.0 + abs(p0[1] - p3[1]) * 0.18
            bx = (max(p0[0], p3[0]) + fora if a["lado"] == "direita"
                  else min(p0[0], p3[0]) - fora)
            c1, c2 = (bx, p0[1]), (bx, p3[1])
        else:
            dx = max(abs(p3[0] - p0[0]) * 0.5, 40.0)
            s0 = 1.0 if a["lado"] == "direita" else -1.0
            s3 = 1.0 if b["lado"] == "direita" else -1.0
            c1, c2 = (p0[0] + s0 * dx, p0[1]), (p3[0] + s3 * dx, p3[1])
        pts = _bezier(p0, c1, c2, p3)
        if _e_jumper(rede, pa, pb):
            # B0.56: jumper em angulo reto, como num esquema; cada um numa
            # "faixa" um pouco diferente pra as descidas nao se sobreporem
            faixa = (sum(ord(ch) for ch in f.id) % 5 - 2) * 6.0
            if a["lado"] == b["lado"]:
                pts = _ortogonal(p0, p3, c1[0] + faixa)
            elif (a["lado"] == "direita") == (p3[0] > p0[0]) and abs(p3[0] - p0[0]) > 30:
                pts = _ortogonal(p0, p3, (p0[0] + p3[0]) / 2.0 + faixa)
        cena.caminhos[f.id] = pts
        if f.id in destaque:
            n = len(cena.itens)
            cena.linha(pts, t["halo"], 10.0, None, tags=("fusao:%s" % f.id,))
            cena.linha(pts, t["destaque"], 2.8, None, tags=("fusao:%s" % f.id,))
            por_cima += cena.itens[n:]
            del cena.itens[n:]
        elif destaque:
            # B0.55: com um caminho destacado, as outras fusoes ficam apagadas
            cena.linha(pts, misturar(cor, t["fundo"], 0.72), 1.2, dash,
                       tags=("fusao:%s" % f.id,))
        else:
            if potencias and f.id in potencias["fusoes"]:
                # fibra com sinal: contorno na cor do nivel, a cor da fibra por cima
                cena.linha(pts, cor_nivel(t, potencias["fusoes"][f.id]), 4.6, None,
                           tags=("fusao:%s" % f.id,))
            cena.linha(pts, cor, 1.7, dash, tags=("fusao:%s" % f.id,))
        if f.rotulo:
            meio = _lugar_do_rotulo(pts, f.rotulo, rotulos_postos)
            n = len(cena.itens)
            cena.texto(meio[0], meio[1] - 7, f.rotulo, 6.6, t["rotulo_cor"],
                       "center", tags=("fusao:%s" % f.id,), fundo=t["fundo"])
            por_cima += cena.itens[n:]
            del cena.itens[n:]
    # a fibra que so passa por tras de uma caixa some atras dela (como no
    # papel), em vez de riscar por cima das portas
    cena.itens = cena.itens + itens_equipamentos

    _desenhar_conexoes(cena, rede)
    cena.potencias = potencias
    if potencias:
        _desenhar_potencias(cena, rede, potencias)
    # B0.57: destaque e rotulos por ultimo (camada de cima): nenhuma linha,
    # conector ou valor de sinal passa por cima deles
    cena.itens += por_cima

    # portas marcadas com Shift (fusao em lote)
    for chave in (selecao_lote or ()):
        if chave in cena.portas:
            p = cena.portas[chave]
            cena.oval(p["x"], p["y"], 9.0, t["selecao"], 1.6)
    if selecionado:
        chave = (selecionado["eq_id"], selecionado["modulo_id"], selecionado["porta_num"])
        if chave in cena.portas:
            p = cena.portas[chave]
            cena.oval(p["x"], p["y"], 13.0, t["selecao"], 2.0)

    cena.calcular_limites()

    if com_legenda:
        # cabecalho discreto no lugar da legenda cheia de itens
        topo = cena.miny - ALT_CABECALHO
        cena.texto(cena.minx + 40, topo + 20, espacado(APP_NOME.upper()), 14.0,
                   t["cabecalho_cor"], "w", True)
        cena.texto(cena.minx + 40, topo + 40,
                   "DIAGRAMA DE FUSÕES   ·   " + VERSAO, 6.8, t["tipo_cor"], "w")
        local = getattr(rede, "local", None)
        if mapa.local_preenchido(local):
            linha_local = mapa.resumo_local(local)
            if local.get("endereco"):
                linha_local += "   ·   " + local["endereco"]
            cena.texto(cena.minx + 40, topo + 55, linha_local.upper(), 6.8,
                       t["cabecalho_cor"], "w")
        conta = lambda cond: len([e for e in rede.equipamentos.values() if cond(e)])
        usadas = sum(rede.ocupacao(e)[0] for e in rede.equipamentos.values() if not e.is_cabo())
        total = sum(rede.ocupacao(e)[1] for e in rede.equipamentos.values() if not e.is_cabo())
        cena.texto(cena.maxx - 40, topo + 30,
                   "%d CABO   ·   %d DIO   ·   %d ACOMODADOR   ·   %d ATIVO   ·   %d FUSÕES"
                   "   ·   %d/%d PORTAS"
                   % (conta(lambda e: e.is_cabo()), conta(lambda e: e.is_dio()),
                      conta(lambda e: e.tipo == TIPO_ACOMODADOR),
                      conta(lambda e: e.tipo in TIPOS_ATIVOS), len(rede.fusoes), usadas, total),
                   6.8, t["tipo_cor"], "e")
        # legenda (sinal e polimento) numa linha so, medida na hora de desenhar
        partes = []
        if potencias and potencias["fontes"]:
            partes += [("SINAL (dBm)", None), ("OK", t["uso"]),
                       ("< -25 ALERTA", t["ui_aviso"]), ("< -28 CRÍTICO", t["ui_erro"]), ("|", None)]
        partes += [("POLIMENTO", None), ("APC", t["apc"]), ("UPC", t["upc"])]
        if legenda_no_desenho:      # B0.56: na tela a legenda e um painel fixo
            cena.fluxo(cena.maxx - 40, topo + 47, partes, 6.4, t["tipo_cor"])
        cena.calcular_limites()
    cena.pintar_fundo()
    if t.get("grade"):
        cena.pintar_grade()
    return cena


# ============================================================================
#  EXPORTACAO: SVG
# ============================================================================

def _xml_escape(s):
    # caractere de controle (ex.: \x0b colado num nome) deixa o SVG invalido
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s))
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def exportar_svg(cena, caminho):
    dx, dy = -cena.minx, -cena.miny
    partes = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" '
              'viewBox="0 0 %.0f %.0f">' % (cena.largura, cena.altura,
                                            cena.largura, cena.altura),
              '<rect width="100%%" height="100%%" fill="%s"/>'
              % (cena.tema or TEMA)["fundo"],
              '<g font-family="Helvetica, Arial, sans-serif">']
    ancoras = {"w": "start", "e": "end", "center": "middle"}
    for it in expandir_itens(cena.itens):
        if it["t"] == "ret":
            partes.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                          'fill="%s" stroke="%s" stroke-width="%.1f"/>'
                          % (it["x"] + dx, it["y"] + dy, it["w"], it["h"],
                             it["fill"] or "none", it["outline"] or "none", it["lw"]))
        elif it["t"] == "linha":
            pts = " ".join("%.1f,%.1f" % (p[0] + dx, p[1] + dy) for p in it["pts"])
            dash = (' stroke-dasharray="%s"' % ",".join(map(str, it["dash"]))
                    if it["dash"] else "")
            partes.append('<polyline points="%s" fill="none" stroke="%s" '
                          'stroke-width="%.1f"%s/>' % (pts, it["cor"], it["lw"], dash))
        elif it["t"] == "texto":
            partes.append('<text x="%.1f" y="%.1f" font-size="%.1f" fill="%s" '
                          'text-anchor="%s"%s>%s</text>'
                          % (it["x"] + dx, it["y"] + dy + it["tam"] * 0.36, it["tam"],
                             it["cor"], ancoras.get(it["anc"], "start"),
                             ' font-weight="bold"' if it["bold"] else "",
                             _xml_escape(it["s"])))
        elif it["t"] == "oval":
            partes.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" '
                          'stroke="%s" stroke-width="%.1f"/>'
                          % (it["x"] + dx, it["y"] + dy, it["r"], it["cor"], it["lw"]))
    partes.append("</g></svg>")
    with open(caminho, "w", encoding="utf-8") as fp:
        fp.write("\n".join(partes))
    return caminho


# ============================================================================
#  EXPORTACAO: PDF (escrito na mao, sem bibliotecas)
# ============================================================================

# larguras aproximadas da Helvetica (em milesimos de em), so pra alinhar texto
_LARG_PADRAO = 556
_LARGURAS = {" ": 278, "!": 278, '"': 355, "'": 191, "(": 333, ")": 333, ",": 278,
             "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "[": 278, "]": 278,
             "i": 222, "j": 222, "l": 222, "f": 278, "t": 278, "r": 333, "I": 278,
             "m": 833, "w": 722, "M": 833, "W": 944, "A": 667, "B": 667, "C": 722,
             "D": 722, "E": 667, "F": 611, "G": 778, "H": 722, "J": 500, "K": 667,
             "L": 556, "N": 722, "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667,
             "T": 611, "U": 722, "V": 667, "X": 667, "Y": 667, "Z": 611}


def _ponto_no_caminho(pts, fracao):
    """Ponto a 'fracao' do comprimento do caminho (nao do numero de pontos:
    no jumper em angulo os pontos ficam todos nos cantos)."""
    trechos = [((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
               for (x0, y0), (x1, y1) in zip(pts, pts[1:])]
    falta = sum(trechos) * fracao
    for (a, b), d in zip(zip(pts, pts[1:]), trechos):
        if d > 0 and falta <= d:
            k = falta / d
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)
        falta -= d
    return pts[-1]


def _lugar_do_rotulo(pts, texto, postos):
    """Ponto da curva onde o rotulo da fusao nao cobre outro rotulo nem uma
    caixa: tenta o meio e depois outros pontos do caminho; anota a caixa usada.
    B0.57: a caixa reservada e maior, porque com o zoom pequeno a letra tem
    tamanho minimo e fica relativamente maior que o desenho."""
    larg = largura_texto(texto, 6.6) * FOLGA_TELA * 0.75 + 5
    alt = 9.0
    escolhido = None
    # em cima da linha primeiro; se nao der, logo abaixo dela
    for desloc in (0.0, 15.0):
        for fracao in (0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78, 0.14, 0.86):
            x, y = _ponto_no_caminho(pts, fracao)
            y += desloc
            caixa = (x - larg, y - 7 - alt, x + larg, y - 7 + alt)
            if not any(caixa[0] < b[2] and b[0] < caixa[2] and caixa[1] < b[3] and b[1] < caixa[3]
                       for b in postos):
                escolhido = (x, y, caixa)
                break
        if escolhido:
            break
    if escolhido is None:
        # tudo ocupado: aceita encostar noutro rotulo, mas nao em cima de caixa
        for desloc in (0.0, 15.0):
            for fracao in (0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78, 0.14, 0.86):
                x, y = _ponto_no_caminho(pts, fracao)
                y += desloc
                caixa = (x - larg, y - 7 - alt, x + larg, y - 7 + alt)
                if not any(caixa[0] < b[2] and b[0] < caixa[2] and caixa[1] < b[3]
                           and b[1] < caixa[3] for b in postos if len(b) > 4):
                    escolhido = (x, y, caixa)
                    break
            if escolhido:
                break
    if escolhido is None:
        # B0.58: ultimo recurso: o meio do caminho, empurrado de lado pra fora
        # da caixa que ele cobriria (pro lado que anda menos)
        x, y = _ponto_no_caminho(pts, 0.5)
        for b in postos:
            if (len(b) > 4 and x - larg < b[2] and b[0] < x + larg
                    and y - 7 - alt < b[3] and b[1] < y - 7 + alt):
                esq, dir_ = (x + larg) - b[0], b[2] - (x - larg)
                x = x - esq if esq <= dir_ else x + dir_
        escolhido = (x, y, (x - larg, y - 7 - alt, x + larg, y - 7 + alt))
    postos.append(escolhido[2])
    return escolhido[0], escolhido[1]


FATOR_DPI = 1.0   # B0.55: 1.0 em 100%; 1.25 em 125%; 1.5 em 150%...


def area_de_trabalho(raiz):
    """B0.57: (x, y, largura, altura) da tela SEM a barra de tarefas. Antes a
    janela usava a tela inteira menos 90 px e, em telas de 900 px de altura, o
    rodape ficava escondido atras da barra de tarefas."""
    try:
        import ctypes
        import ctypes.wintypes as wt
        r = wt.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return 0, 0, raiz.winfo_screenwidth(), raiz.winfo_screenheight() - 48


def medir_escala_da_tela(raiz):
    """Le a escala do Windows (o Tk ja ajusta as fontes); os tamanhos fixos
    em pixels da interface passam por ppx() pra acompanhar."""
    global FATOR_DPI
    try:
        FATOR_DPI = max(1.0, float(raiz.tk.call("tk", "scaling")) / (96.0 / 72.0))
    except (tk.TclError, ValueError):
        FATOR_DPI = 1.0
    return FATOR_DPI


def ppx(n):
    """Pixels de projeto (em 100%) -> pixels da tela atual."""
    return int(round(n * FATOR_DPI))


def ligar_dpi_do_windows():
    """B0.55: sem isso o Windows estica a janela em 125-150% e tudo fica
    borrado. Tem que ser chamado antes de criar a janela."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def largura_texto(texto, tamanho, negrito=False):
    total = sum(_LARGURAS.get(c, _LARG_PADRAO) for c in str(texto))
    return total / 1000.0 * tamanho * (1.06 if negrito else 1.0)


# a tela usa Segoe UI em pontos (1 pt = 1,33 px) e nunca menos de 6 pt: o texto
# sai mais largo que a medida Helvetica. Pra decidir o que cabe numa caixa,
# conta com essa folga.
FOLGA_TELA = 1.7


def caber_texto(texto, largura, tamanho, negrito=False):
    """Corta com reticencias o que nao cabe na largura (medida com folga)."""
    texto = str(texto)
    if largura_texto(texto, tamanho, negrito) * FOLGA_TELA <= largura:
        return texto
    while len(texto) > 4 and largura_texto(texto + "…", tamanho, negrito) * FOLGA_TELA > largura:
        texto = texto[:-1]
    return texto.rstrip() + "…"


def _medida_padrao(s, tam, negrito):
    return largura_texto(s, tam, negrito), tam * 1.2


def expandir_itens(itens, medir=_medida_padrao):
    """Itens prontos pra desenhar: desfaz as legendas ('fluxo') em textos e
    quadrados e poe a pilula escura atras dos textos com fundo. 'medir' diz
    (largura, altura) de um texto nas unidades da cena, do jeito que quem
    desenha vai mostrar."""
    for it in itens:
        if it["t"] == "fluxo":
            tam, y = it["tam"], it["y"]
            _, alt = medir("Hg", tam, False)
            q = alt * 0.62
            x = it["x"]
            for texto, quadrado in reversed(it["partes"]):
                if texto == "|":
                    x -= alt * 0.5
                    yield {"t": "linha", "pts": [(x, y - alt * 0.45), (x, y + alt * 0.45)],
                           "cor": it["cor"], "lw": 0.6, "dash": None, "tags": ()}
                    x -= alt * 0.9
                    continue
                w, _ = medir(texto, tam, False)
                yield {"t": "texto", "x": x, "y": y, "s": texto, "tam": tam,
                       "cor": it["cor"], "anc": "e", "bold": False, "tags": ()}
                x -= w
                if quadrado:
                    x -= q * 0.6
                    yield {"t": "ret", "x": x - q, "y": y - q / 2.0, "w": q, "h": q,
                           "fill": quadrado, "outline": None, "lw": 0, "tags": ()}
                    x -= q
                x -= alt * 1.1
            continue
        if it["t"] == "texto" and it.get("fundo"):
            w, h = medir(it["s"], it["tam"], it["bold"])
            x0 = it["x"] - {"w": 0.0, "e": w, "center": w / 2.0}[it["anc"]]
            m = h * 0.22
            yield {"t": "ret", "x": x0 - m, "y": it["y"] - h / 2.0 - m * 0.5,
                   "w": w + 2 * m, "h": h + m, "fill": it["fundo"], "outline": None,
                   "lw": 0, "tags": it["tags"]}
        yield it


def _pdf_txt(s):
    """Texto para dentro de um PDF: latin-1 (WinAnsi) com escapes."""
    try:
        b = str(s).encode("cp1252", "replace")
    except Exception:
        b = str(s).encode("latin-1", "replace")
    out = bytearray()
    for c in b:
        if c in (0x28, 0x29, 0x5C):   # ( ) \
            out += b"\\" + bytes([c])
        elif c < 32 or c > 126:
            out += ("\\%03o" % c).encode("ascii")
        else:
            out.append(c)
    return out.decode("ascii")


class PaginaPDF:
    """Acumula operadores de desenho de uma pagina (origem embaixo-esquerda)."""

    def __init__(self, largura, altura):
        self.largura = largura
        self.altura = altura
        self.ops = []

    def _cor(self, cor_hex, traco=True):
        cor_hex = (cor_hex or "#000000").lstrip("#")
        if len(cor_hex) == 3:
            cor_hex = "".join(c * 2 for c in cor_hex)
        r, g, b = (int(cor_hex[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        self.ops.append("%.3f %.3f %.3f %s" % (r, g, b, "RG" if traco else "rg"))

    def retangulo(self, x, y, w, h, fill=None, stroke=None, lw=1.0):
        if fill:
            self._cor(fill, False)
        if stroke:
            self._cor(stroke, True)
            self.ops.append("%.2f w" % lw)
        self.ops.append("%.2f %.2f %.2f %.2f re" % (x, y, w, h))
        self.ops.append("B" if (fill and stroke) else ("f" if fill else "S"))

    def polilinha(self, pts, cor="#000000", lw=1.0, dash=None):
        if len(pts) < 2:
            return
        self._cor(cor, True)
        self.ops.append("%.2f w" % lw)
        self.ops.append("[%s] 0 d" % (" ".join("%.1f" % d for d in dash) if dash else ""))
        self.ops.append("%.2f %.2f m" % pts[0])
        for p in pts[1:]:
            self.ops.append("%.2f %.2f l" % p)
        self.ops.append("S")
        self.ops.append("[] 0 d")

    def texto(self, x, y, s, tamanho=9.0, cor="#000000", negrito=False):
        self._cor(cor, False)
        self.ops.append("BT /%s %.2f Tf %.2f %.2f Td (%s) Tj ET"
                        % ("F2" if negrito else "F1", tamanho, x, y, _pdf_txt(s)))

    def circulo(self, x, y, r, cor="#000000", lw=1.0):
        k = 0.5523 * r
        self._cor(cor, True)
        self.ops.append("%.2f w" % lw)
        self.ops.append("%.2f %.2f m" % (x + r, y))
        for (c1, c2, p) in (((x + r, y + k), (x + k, y + r), (x, y + r)),
                            ((x - k, y + r), (x - r, y + k), (x - r, y)),
                            ((x - r, y - k), (x - k, y - r), (x, y - r)),
                            ((x + k, y - r), (x + r, y - k), (x + r, y))):
            self.ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (c1 + c2 + p))
        self.ops.append("S")

    def conteudo(self):
        return "\n".join(self.ops).encode("latin-1", "replace")


def escrever_pdf(paginas, caminho):
    """Monta um PDF valido a partir de uma lista de PaginaPDF."""
    objetos = []          # lista de bytes (objeto 1..N)

    def add(corpo):
        objetos.append(corpo)
        return len(objetos)

    fonte_normal = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                       b"/Encoding /WinAnsiEncoding >>")
    fonte_negrito = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
                        b"/Encoding /WinAnsiEncoding >>")
    id_paginas = add(b"")          # reservado: preenchido no fim
    ids_pagina = []
    for pag in paginas:
        fluxo = pag.conteudo()
        id_conteudo = add(b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo
                          + b"\nendstream")
        id_pag = add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] "
                      "/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> "
                      "/Contents %d 0 R >>"
                      % (id_paginas, pag.largura, pag.altura, fonte_normal,
                         fonte_negrito, id_conteudo)).encode("ascii"))
        ids_pagina.append(id_pag)
    objetos[id_paginas - 1] = ("<< /Type /Pages /Count %d /Kids [%s] >>"
                               % (len(ids_pagina),
                                  " ".join("%d 0 R" % i for i in ids_pagina))
                               ).encode("ascii")
    id_catalogo = add(("<< /Type /Catalog /Pages %d 0 R >>" % id_paginas).encode("ascii"))

    saida = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    posicoes = []
    for i, corpo in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % i + corpo + b"\nendobj\n"
    inicio_xref = len(saida)
    saida += b"xref\n0 %d\n" % (len(objetos) + 1)
    saida += b"0000000000 65535 f \n"
    for pos in posicoes:
        saida += b"%010d 00000 n \n" % pos
    saida += (b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
              % (len(objetos) + 1, id_catalogo, inicio_xref))
    with open(caminho, "wb") as fp:
        fp.write(bytes(saida))
    return caminho


def pagina_do_diagrama(cena, largura_pag=None, altura_pag=None, margem=24.0):
    """Desenha a cena numa pagina de PDF, escolhendo um tamanho proporcional
    ao diagrama (redes grandes viram paginas grandes, texto nunca espremido)."""
    if largura_pag is None:
        largura_pag = min(max(cena.largura + 2 * margem, 420.0), 5000.0)
    if altura_pag is None:
        altura_pag = min(max(cena.altura + 2 * margem, 300.0), 5000.0)
    escala = min((largura_pag - 2 * margem) / cena.largura,
                 (altura_pag - 2 * margem) / cena.altura)
    pag = PaginaPDF(largura_pag, altura_pag)
    tema = cena.tema or TEMA
    pag.retangulo(0, 0, largura_pag, altura_pag, fill=tema["fundo"])

    def conv(x, y):
        return (margem + (x - cena.minx) * escala,
                altura_pag - margem - (y - cena.miny) * escala)

    for it in expandir_itens(cena.itens):
        if it["t"] == "ret":
            x, y = conv(it["x"], it["y"] + it["h"])
            pag.retangulo(x, y, it["w"] * escala, it["h"] * escala,
                          it["fill"], it["outline"], max(it["lw"] * escala, 0.3))
        elif it["t"] == "linha":
            pag.polilinha([conv(*p) for p in it["pts"]], it["cor"],
                          max(it["lw"] * escala, 0.3),
                          [d * escala for d in it["dash"]] if it["dash"] else None)
        elif it["t"] == "texto":
            tam = it["tam"] * escala
            larg = largura_texto(it["s"], tam, it["bold"])
            x, y = conv(it["x"], it["y"])
            if it["anc"] == "e":
                x -= larg
            elif it["anc"] == "center":
                x -= larg / 2.0
            pag.texto(x, y - tam * 0.36, it["s"], tam, it["cor"], it["bold"])
        elif it["t"] == "oval":
            x, y = conv(it["x"], it["y"])
            pag.circulo(x, y, it["r"] * escala, it["cor"], max(it["lw"] * escala, 0.4))
    return pag


# ============================================================================
#  RELATORIOS: porta a porta, pendencias e capacidade
# ============================================================================

COLUNAS = [("Equipamento", 34, 26), ("Módulo", 170, 24), ("Porta", 300, 7),
           ("Conector", 336, 11), ("Status", 396, 9), ("Conectado a", 452, 34),
           ("Rótulo", 660, 16)]
LARG_A4 = 842.0   # A4 paisagem
ALT_A4 = 595.0


def linhas_relatorio(rede):
    """Uma linha por porta; portas duplex com 2 fusoes rendem 2 linhas."""
    saida = []
    for eq in sorted(rede.equipamentos.values(), key=lambda e: (e.tipo, e.nome)):
        grupos = [(m.id, m, sorted(m.portas)) for m in eq.modulos.values()]
        for mod_id, mod, numeros in grupos:
            for num in numeros:
                c, pol = rede.conector_da_porta(eq.id, mod_id, num)
                duplex = rede.tipo_gbic_porta(eq.id, mod_id, num) == DUPLEX
                gbic = (texto_conector(c, pol, duplex).replace(" duplex", " dx") if c
                        else "fusao")
                base = [eq.nome + " (%s)" % eq.tipo,
                        mod.nome if mod else "-",
                        rede.rotulo_porta(eq.id, mod_id, num), gbic,
                        rede.porta_status(eq.id, mod_id, num)]
                fusoes = rede.fusoes_na_porta(eq.id, mod_id, num)
                if not fusoes:
                    saida.append(base + ["-", "-"])
                    continue
                for f in sorted(fusoes, key=lambda x: x.id):
                    destino = rede.nome_porta(*f.outra_ponta(eq.id, mod_id, num))
                    saida.append(base + [destino, f.rotulo or "-"])
    return saida


def _pagina_tabela(titulo, colunas, linhas, numero, total, tema=None):
    """Monta uma pagina A4 paisagem com uma tabela simples (altura da linha
    se ajusta ao texto, nomes longos quebram em varias linhas)."""
    t = tema or TEMA
    pag = PaginaPDF(LARG_A4, ALT_A4)
    pag.retangulo(0, 0, LARG_A4, ALT_A4, fill=t["fundo"])
    pag.texto(34, ALT_A4 - 34, titulo, 13.0, t["titulo_cor"], True)
    if total > 1:
        pag.texto(LARG_A4 - 120, ALT_A4 - 34, "página %d/%d" % (numero, total),
                  9.0, t["tipo_cor"])
    y = ALT_A4 - 60
    for nome_coluna, x, _ in colunas:
        pag.texto(x, y, nome_coluna, 8.5, t["titulo_cor"], True)
    pag.polilinha([(30, y - 5), (LARG_A4 - 30, y - 5)], t["titulo_regua"], 0.8)
    y -= 18
    usadas = 0
    for dados in linhas:
        blocos = [textwrap.wrap(str(v), larg) or ["-"]
                  for (_, _, larg), v in zip(colunas, dados)]
        alt = max(len(b) for b in blocos) * 9.0 + 3.0
        if y - alt < 30:
            if usadas:
                break
            # linha mais alta que a pagina inteira: antes ela sumia do PDF;
            # agora sai cortada no que cabe, com "..." no fim
            cabem = max(1, int((y - 30 - 3.0) // 9.0))
            blocos = [b if len(b) <= cabem else b[:cabem - 1] + [b[cabem - 1][:-3] + "..."]
                      for b in blocos]
            alt = max(len(b) for b in blocos) * 9.0 + 3.0
        for (_, x, _), bloco in zip(colunas, blocos):
            for i, parte in enumerate(bloco):
                pag.texto(x, y - i * 9.0, parte, 7.5, t["porta_cor"])
        y -= alt
        pag.polilinha([(30, y + 3), (LARG_A4 - 30, y + 3)], t["modulo_regua"], 0.4)
        usadas += 1
    return pag, usadas


def _paginas_de_tabela(titulo, colunas, linhas, tema=None):
    """Quebra a tabela em quantas paginas forem necessarias."""
    t = tema or TEMA
    if not linhas:
        pag, _ = _pagina_tabela(titulo, colunas, [], 1, 1, t)
        pag.texto(34, ALT_A4 - 90, "(nada a listar)", 9.0, t["tipo_cor"])
        return [pag]
    paginas, indice = [], 0
    while indice < len(linhas):
        pag, usadas = _pagina_tabela(titulo, colunas, linhas[indice:],
                                     len(paginas) + 1, 0, t)
        if usadas == 0:              # protecao: linha gigante nao trava o loop
            usadas = 1
        paginas.append(pag)
        indice += usadas
    # agora que sabemos o total, reescreve o "pagina X/Y"
    total = len(paginas)
    if total > 1:
        for i, pag in enumerate(paginas, start=1):
            pag.texto(LARG_A4 - 120, ALT_A4 - 34, "página %d/%d" % (i, total),
                      9.0, t["tipo_cor"])
    return paginas


def paginas_do_relatorio(rede, tema=None):
    return _paginas_de_tabela("Relatório de portas e fusões", COLUNAS,
                              linhas_relatorio(rede), tema)


COLUNAS_PENDENCIAS = [("Gravidade", 34, 10), ("Tipo", 110, 22), ("Item", 250, 40),
                      ("Detalhe", 500, 55)]
COLUNAS_CAPACIDADE = [("Equipamento", 34, 34), ("Tipo", 260, 12), ("Total", 340, 8),
                      ("Em uso", 400, 8), ("Livres", 460, 8), ("Ocupação", 520, 10)]


def linhas_pendencias(rede):
    return [[p["gravidade"].upper(), p["tipo"], p["item"], p["detalhe"]]
            for p in pendencias(rede)]


def linhas_capacidade(rede):
    return [[c["equipamento"], c["tipo"], str(c["total"]), str(c["usadas"]),
             str(c["livres"]), "%.1f%%" % c["ocupacao"]] for c in resumo_capacidade(rede)]


def exportar_relatorio_pdf(rede, cena, caminho, incluir_extras=True, tema=None):
    """PDF completo: diagrama + portas/fusoes + pendencias + capacidade."""
    t = tema or (cena.tema if cena is not None else TEMA)
    paginas = [pagina_do_diagrama(cena)] if cena is not None else []
    paginas += paginas_do_relatorio(rede, t)
    if incluir_extras:
        paginas += _paginas_de_tabela("Pendências (o que merece atenção)",
                                      COLUNAS_PENDENCIAS, linhas_pendencias(rede), t)
        paginas += _paginas_de_tabela("Capacidade: portas livres por equipamento",
                                      COLUNAS_CAPACIDADE, linhas_capacidade(rede), t)
    return escrever_pdf(paginas, caminho)


def _escrever_csv(caminho, cabecalho, linhas):
    """CSV com ';' e BOM (utf-8-sig), do jeito que o Excel em portugues espera."""
    import csv
    with open(caminho, "w", newline="", encoding="utf-8-sig") as fp:
        escritor = csv.writer(fp, delimiter=";")
        escritor.writerow(cabecalho)
        for linha in linhas:
            escritor.writerow(linha)
    return caminho


def exportar_relatorio_csv(rede, caminho):
    """Mesma tabela do PDF, mas em CSV pra abrir no Excel e poder filtrar,
    ordenar e contar."""
    return _escrever_csv(caminho, [t for t, _, _ in COLUNAS], linhas_relatorio(rede))


def exportar_pendencias_csv(rede, caminho):
    return _escrever_csv(caminho, [t for t, _, _ in COLUNAS_PENDENCIAS],
                         linhas_pendencias(rede))


def exportar_capacidade_csv(rede, caminho):
    return _escrever_csv(caminho, [t for t, _, _ in COLUNAS_CAPACIDADE],
                         linhas_capacidade(rede))


# ============================================================================
#  PASTA DE CONFIGURACAO / RECUPERACAO AUTOMATICA
# ============================================================================

def pasta_do_programa():
    """Pasta onde o programa guarda o autosave (nao mistura com os arquivos
    do usuario). No Windows: %APPDATA%\\WaspFiber."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber")
    try:
        os.makedirs(pasta, exist_ok=True)
    except OSError:
        pasta = os.path.expanduser("~")
    return pasta


def pastas_antigas():
    """Onde as versoes anteriores (Nix, FTTX Diagramador) guardavam as coisas
    - so pra nao perder uma recuperacao pendente de quem ja usava."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    return [os.path.join(base, "Nix"), os.path.join(base, "FTTX-Diagramador")]


# B1.9: uma instancia "principal" (a primeira aberta, com o mutex do Windows)
# usa recuperacao.json; as outras janelas abertas ao mesmo tempo usam
# recuperacao-<pid>.json, assim uma nunca apaga nem sobrescreve a da outra.
_ARQUIVO_AUTOSAVE = "recuperacao.json"
_MUTEX_INSTANCIA = None
_RE_AUTOSAVE_PID = re.compile(r"recuperacao-(\d+)\.json$")


def instancia_unica(nome="Local\\WaspFiber-Desktop-Instancia"):
    """Pega o mutex do Windows. True = esta e a unica aberta; False = ja havia
    outra (esta passa a gravar a recuperacao em recuperacao-<pid>.json)."""
    global _MUTEX_INSTANCIA, _ARQUIVO_AUTOSAVE
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        alca = kernel32.CreateMutexW(None, False, nome)
        ja_havia = ctypes.get_last_error() == 183          # ERROR_ALREADY_EXISTS
    except Exception:
        return True
    _MUTEX_INSTANCIA = alca            # fica aberto ate o processo acabar
    if ja_havia:
        _ARQUIVO_AUTOSAVE = "recuperacao-%d.json" % os.getpid()
    return not ja_havia


def liberar_instancia():
    """B1.9: solta o mutex (antes de reabrir o programa: tema, atualizacao)."""
    global _MUTEX_INSTANCIA
    if _MUTEX_INSTANCIA and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_MUTEX_INSTANCIA))
        except Exception:
            pass
    _MUTEX_INSTANCIA = None


def processo_vivo(pid):
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = ctypes.c_void_p
            alca = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
            if not alca:
                return ctypes.get_last_error() == 5       # acesso negado: existe
            try:
                codigo = ctypes.c_ulong()
                ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(alca), ctypes.byref(codigo))
                return bool(ok) and codigo.value == 259    # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(ctypes.c_void_p(alca))
        except Exception:
            return True                # na duvida, nao mexe no arquivo da outra
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def caminho_autosave():
    return os.path.join(pasta_do_programa(), _ARQUIVO_AUTOSAVE)


def caminhos_autosave_antigos():
    return [os.path.join(p, "recuperacao.json") for p in pastas_antigas()]


def autosaves_orfaos():
    """B1.9: recuperacao-<pid>.json de janelas que ja fecharam (ou cairam)."""
    pasta = pasta_do_programa()
    try:
        nomes = sorted(os.listdir(pasta))
    except OSError:
        return []
    saida = []
    principal = os.path.join(pasta, "recuperacao.json")
    if principal != caminho_autosave():
        # esta janela e "a segunda": a recuperacao.json so e orfa se quem a gravou morreu
        for c in (principal, principal + ".bak"):
            try:
                with open(c, encoding="utf-8") as fp:
                    pid = (json.load(fp).get("_autosave") or {}).get("pid")
            except Exception:
                continue
            if pid and not processo_vivo(int(pid)):
                saida.append(principal)
            break
    for nome in nomes:
        m = _RE_AUTOSAVE_PID.match(nome)
        caminho = os.path.join(pasta, nome)
        if m and caminho != caminho_autosave() and not processo_vivo(int(m.group(1))):
            saida.append(caminho)
    return saida


def tempo_duplo_clique_ms():
    """B1.11: o tempo de duplo clique do Windows (+ folga); 500 ms fora do Windows."""
    try:
        import ctypes
        return int(ctypes.windll.user32.GetDoubleClickTime()) + 30
    except Exception:
        return 500


def gravar_autosave(rede, caminho_original=None, documento=None):
    """Grava uma copia de seguranca a cada alteracao. Falha em silencio: e
    protecao, nao pode atrapalhar o trabalho.
    B1.9: grava inteiro ou nada (tmp + fsync + os.replace) e guarda a copia
    anterior em .bak - se a principal estragar, a leitura usa a .bak."""
    try:
        dados = rede.to_dict()
        dados["_autosave"] = {"quando": time.strftime("%d/%m/%Y %H:%M:%S"),
                              "arquivo": caminho_original or "", "documento": documento,
                              "pid": os.getpid()}
        caminho = caminho_autosave()
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False)
            fp.flush()
            os.fsync(fp.fileno())
        if os.path.exists(caminho):
            try:
                os.replace(caminho, caminho + ".bak")
            except OSError:
                pass        # .bak preso (antivirus): a principal nova vale mais que a copia
        os.replace(tmp, caminho)
        return True
    except Exception:
        return False


def _ler_um_autosave(caminho):
    with open(caminho, "r", encoding="utf-8") as fp:
        dados = json.load(fp)
    info = dados.pop("_autosave", {})
    rede = Rede.from_dict(dados)
    return rede, info


def ler_autosave(caminho=None):
    """Devolve (rede, info) do autosave, ou (None, None) se nao houver.
    Tambem olha a pasta da versao antiga (FTTX Diagramador), pra quem
    atualizou com trabalho pendente. B1.9: principal estragada -> .bak."""
    if caminho is None:
        caminho = caminho_autosave()
        for antigo in caminhos_autosave_antigos():
            if not os.path.exists(caminho) and not os.path.exists(caminho + ".bak") \
                    and os.path.exists(antigo):
                caminho = antigo
    for tentativa in (caminho, caminho + ".bak"):
        if not os.path.exists(tentativa):
            continue
        try:
            rede, info = _ler_um_autosave(tentativa)
        except Exception:
            continue                   # estragado: tenta a copia anterior
        if not rede.equipamentos:
            return None, None
        return rede, info
    return None, None


def apagar_autosave(caminho=None):
    """Apaga a recuperacao DESTA janela (nunca a de outra aberta junto)."""
    caminhos = [caminho] if caminho else [caminho_autosave()] + caminhos_autosave_antigos()
    for base in caminhos:
        for c in (base, base + ".bak", base + ".tmp"):
            try:
                if os.path.exists(c):
                    os.remove(c)
            except OSError:
                pass


# ============================================================================
#  B1.9: ERROS INESPERADOS -> %LOCALAPPDATA%\WaspFiber\erros.log
# ============================================================================

LIMITE_LOG_ERROS = 1024 * 1024
_ULTIMO_AVISO_ERRO = [0.0]
INTERVALO_AVISO_ERRO = 30.0


def caminho_log_erros():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber")
    os.makedirs(pasta, exist_ok=True)
    return os.path.join(pasta, "erros.log")


def registrar_erro(tipo, valor, tb, onde=""):
    """Escreve o traceback no erros.log (gira em ~1 MB). Nunca levanta."""
    import traceback
    try:
        caminho = caminho_log_erros()
        if os.path.exists(caminho) and os.path.getsize(caminho) > LIMITE_LOG_ERROS:
            os.replace(caminho, caminho + ".1")
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        with open(caminho, "a", encoding="utf-8") as fp:
            fp.write("==== %s  %s %s%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), APP_NOME,
                                                  VERSAO, (" (%s)" % onde) if onde else "", texto))
        return caminho
    except Exception:
        return None


def avisar_erro_inesperado(tipo, valor, tb, onde="", janela=None):
    """Registra e mostra um aviso curto (no maximo um a cada 30 s)."""
    caminho = registrar_erro(tipo, valor, tb, onde)
    agora = time.time()
    if agora - _ULTIMO_AVISO_ERRO[0] < INTERVALO_AVISO_ERRO:
        return
    _ULTIMO_AVISO_ERRO[0] = agora
    try:
        messagebox.showerror("Erro inesperado",
                             "Ocorreu um erro inesperado (%s). O seu trabalho continua aberto.\n\n"
                             "Os detalhes ficaram em erros.log:\n%s"
                             % (getattr(tipo, "__name__", "erro"), caminho or "(não gravado)"),
                             parent=janela)
    except Exception:
        pass


def instalar_avisos_de_erro(janela=None):
    """sys.excepthook e threading.excepthook gravam no erros.log; as threads
    so gravam (a janela nao pode ser tocada de fora da thread dela)."""
    import threading

    def ganchinho(tipo, valor, tb):
        if issubclass(tipo, KeyboardInterrupt):
            sys.__excepthook__(tipo, valor, tb)
            return
        avisar_erro_inesperado(tipo, valor, tb, "principal", janela)

    def ganchinho_thread(args):
        if args.exc_type is SystemExit:
            return
        registrar_erro(args.exc_type, args.exc_value, args.exc_traceback,
                       "thread %s" % getattr(args.thread, "name", "?"))

    sys.excepthook = ganchinho
    threading.excepthook = ganchinho_thread


# ============================================================================
#  REDE DE EXEMPLO
# ============================================================================

def rede_exemplo():
    """Rede de demonstracao, do jeito que ela existe no campo: a OLT liga por
    cordao na FRENTE do DIO; na TRASEIRA do DIO as fibras do cabo C1 estao
    fundidas na bandeja; a outra ponta do C1 chega na CTO e alimenta o
    splitter 1x8, cujas saidas descem pelo cabo de distribuicao C2 ate os
    clientes. Tem ainda switch com grupamentos, portas duplex (TX/RX), um
    jumper entre DIOs e um loop interno."""
    r = Rede()
    olt = r.add_equipamento("OLT-Central-01", "OLT", id_="OLT-01")
    gpon = olt.add_placa("GPON-16", "Placa 1 - GPON16")
    ctrl = olt.add_placa("CONTROLE", "Placa 2 - Controle")
    sw = r.add_equipamento("SWITCH-AGREG-01", "SWITCH", id_="SW-01")
    sfp = sw.add_grupamento("SFP", 24, "Grupamento SFP+ (24p)")
    qsfp = sw.add_grupamento("QSFP", 6, "Grupamento QSFP (6p)")
    dio1 = r.add_equipamento("DIO-Centro-01", TIPO_DIO, 24, id_="DIO-01")
    dio2 = r.add_equipamento("DIO-Centro-02", TIPO_DIO, 12, id_="DIO-02")
    c1 = r.add_equipamento("C1 Rua das Flores", TIPO_CABO, 24, id_="CABO-01")
    c2 = r.add_equipamento("C2 Distribuição", TIPO_CABO, 12, id_="CABO-02")
    cto = r.add_equipamento("CTO-Bairro-01", TIPO_ACOMODADOR, id_="ACOMO-01")
    sp = cto.add_splitter("1x8", "Splitter Rua das Flores")

    # central: OLT -> frente do DIO (cordoes)
    r.criar_fusao(olt.id, gpon.id, 5, dio1.id, "F", 5, "PON 4")
    r.criar_fusao(olt.id, gpon.id, 3, dio1.id, "F", 3, "PON 2")
    r.definir_potencia(olt.id, gpon.id, 5, 5.0)      # SFP GPON classe C+: +5 dBm
    r.definir_potencia(olt.id, gpon.id, 3, 5.0)
    r.criar_fusao(olt.id, ctrl.id, 1, dio1.id, "F", 10, "Uplink mgmt")
    r.definir_tipo_porta(olt.id, ctrl.id, 2, DUPLEX)
    r.criar_fusao(olt.id, ctrl.id, 2, dio1.id, "F", 11, "TX")
    r.criar_fusao(olt.id, ctrl.id, 2, dio2.id, "F", 5, "RX")
    r.criar_fusao(sw.id, sfp.id, 1, dio2.id, "F", 1, "Uplink OLT")
    r.definir_tipo_porta(sw.id, qsfp.id, 1, DUPLEX)
    r.criar_fusao(sw.id, qsfp.id, 1, dio2.id, "F", 2, "TX")
    r.criar_fusao(sw.id, qsfp.id, 1, dio2.id, "F", 3, "RX")
    r.criar_fusao(dio1.id, "F", 1, dio2.id, "F", 8, "Jumper")
    r.criar_fusao(sw.id, sfp.id, 2, sw.id, sfp.id, 3, "Loop")

    # bandeja: as 12 primeiras fibras do C1 fundidas na traseira do DIO-01
    for n in range(1, 13):
        r.criar_fusao(dio1.id, "T", n, c1.id, "B", n)
    # campo: fibra 5 do C1 alimenta o splitter; saidas descem pelo C2
    r.criar_fusao(c1.id, "A", 5, cto.id, sp.id, 1)
    r.criar_fusao(cto.id, sp.id, 2, c2.id, "B", 1, "Cliente A")
    r.criar_fusao(cto.id, sp.id, 3, c2.id, "B", 2, "Cliente B")
    r.organizar_layout()
    r.definir_local({"tipo": "POP", "nome": "POP Centro", "cidade": "São Paulo - SP",
                     "endereco": "Praça da Sé", "lat": -23.550520, "lon": -46.633308,
                     "obs": "Rede de exemplo"})
    return r


# ============================================================================
#  INTERFACE: DIALOGOS
# ============================================================================

class DialogoBase(simpledialog.Dialog):
    """Base dos dialogos: botoes no tema (o simpledialog usa os botoes
    classicos, brancos no Windows), 'Cancelar' em portugues e a barra de
    titulo escura pedida ANTES da janela aparecer."""

    def protocol(self, nome=None, funcao=None):
        # o simpledialog chama isto logo antes de mostrar a janela: e a hora
        # certa de escurecer a barra de titulo (depois, o Windows ignora)
        if nome == "WM_DELETE_WINDOW":
            nix_ui.barra_de_titulo_escura(self)
        return super().protocol(nome, funcao)

    def _folga_do_corpo(self):
        """B0.55: o simpledialog encosta o conteudo na borda (padx=5) e, com a
        barra de titulo escura, o campo da direita ficava rente/cortado.
        Da 16 px de respiro dos lados."""
        for filho in self.pack_slaves():
            if filho.winfo_class() == "Frame":
                filho.pack_configure(padx=16, pady=(14, 6))
                break

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Cancelar", width=12,
                   command=self.cancel).pack(side="right", padx=4)
        ttk.Button(caixa, text="OK", width=12, style="Acento.TButton",
                   command=self.ok).pack(side="right", padx=4)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


class DialogEscolherLista(DialogoBase):
    """Escolher um item de uma lista (B0.48). resultado = valor escolhido."""

    def __init__(self, parent, titulo, pergunta, opcoes):
        self.pergunta, self.opcoes, self.resultado = pergunta, list(opcoes), None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text=self.pergunta, wraplength=ppx(420)).pack(anchor="w", pady=(0, 6))
        self.lista = tk.Listbox(master, width=56, height=min(14, max(4, len(self.opcoes))),
                                bg=TEMA["ui_campo"], fg=TEMA["ui_texto"], highlightthickness=0,
                                selectbackground=TEMA["ui_acento"], selectforeground=TEMA["ui_acento_texto"],
                                activestyle="none", borderwidth=0)
        for _, texto in self.opcoes:
            self.lista.insert(tk.END, texto)
        if self.opcoes:
            self.lista.selection_set(0)
        self.lista.pack(fill="both", expand=True)
        self.lista.bind("<Double-Button-1>", lambda e: self.ok())
        return self.lista

    def validate(self):
        return bool(self.lista.curselection())

    def apply(self):
        self.resultado = self.opcoes[self.lista.curselection()[0]][0]


class DialogRotaCabo(DialogoBase):
    """Tracar o cabo no mapa (B0.48): comeca num local, cada clique e um poste
    ou esquina e termina no outro local. resultado = (pontos, metros).
    B0.90: tambem altera um tracado pronto - arrastar um ponto move, clicar na
    linha poe um ponto no meio, botao direito num ponto tira. Sem origem e
    destino (tracado do KML) todos os pontos se mexem, inclusive as pontas."""

    def __init__(self, parent, origem, destino, inicial=None, titulo=None, cor=None, marcadores=None):
        self.origem, self.destino = origem, destino
        self.fixo = origem is not None and destino is not None
        ini = [tuple(p) for p in (inicial or [])]
        self.meio = (ini[1:-1] if len(ini) > 2 else []) if self.fixo else ini
        self.cor, self.outros = cor, list(marcadores or [])
        self._historico, self._movendo = [], False
        self.resultado = None
        super().__init__(parent, titulo or "Rota do cabo: %s → %s" % (origem["titulo"], destino["titulo"]))

    def body(self, master):
        if self.fixo:
            texto = ("Clique nos postes / esquinas por onde o cabo passa, na ordem, de %s até %s. "
                     % (self.origem["titulo"], self.destino["titulo"]))
        else:
            texto = "Clique fora da linha para continuar o traçado. "
        texto += ("Arraste um ponto para movê-lo, clique em cima da linha para pôr um ponto no meio "
                  "e clique com o botão direito num ponto para tirá-lo. "
                  "Arrastar o mapa move; a roda do mouse dá zoom.")
        ttk.Label(master, text=texto, wraplength=ppx(760)).pack(anchor="w", pady=(0, 6))
        self._icones = icones_do_mapa()
        if self.fixo:
            centro = (self.origem["lat"], self.origem["lon"])
        else:
            centro = tuple(self.meio[0]) if self.meio else None
        self.mapa = mapa.MapaWidget(master, TEMA, largura=ppx(780), altura=ppx(480), modo="rota",
                                    ao_marcar=self._ponto, ao_vertice=self._vertice,
                                    icones=self._icones.get, cores=COR_LOCAL, centro=centro)
        self.mapa.pack(fill="both", expand=True)
        fixos = [dict(self.origem, id="origem"), dict(self.destino, id="destino")] if self.fixo else []
        self.mapa.definir_marcadores(self.outros + fixos, enquadrar=False)
        barra = ttk.Frame(master)
        barra.pack(fill="x", pady=(6, 0))
        self.lbl = ttk.Label(barra, text="")
        self.lbl.pack(side="left")
        ttk.Button(barra, text="Limpar", command=self._limpar).pack(side="right", padx=4)
        ttk.Button(barra, text="Desfazer", command=self._desfazer).pack(side="right", padx=4)
        self._atualizar()
        if self.meio:                 # alterando um tracado pronto: mostra ele inteiro
            self.after_idle(self._enquadrar_rota)
        return self.mapa

    def _enquadrar_rota(self):
        pts = self._pontos()
        lats, lons = [p[0] for p in pts], [p[1] for p in pts]
        self.mapa.mostrar_area([min(lats), min(lons), max(lats), max(lons)], margem=60)

    def _pontos(self):
        if not self.fixo:
            return list(self.meio)
        return [(self.origem["lat"], self.origem["lon"])] + list(self.meio) + \
               [(self.destino["lat"], self.destino["lon"])]

    def _atualizar(self):
        pts = self._pontos()
        metros = distancia_rota(pts) if len(pts) >= 2 else 0.0
        linha = {"id": "rota", "pontos": pts, "largura": 4, "vertices": True if self.fixo else "todos"}
        if self.cor:
            linha["cor"] = self.cor
        self.mapa.definir_linhas([linha])
        partes = [("%.2f km" % (metros / 1000)) if metros >= 1000 else "%.0f m" % metros,
                  quantos(len(self.meio) if self.fixo else len(pts), "ponto")]
        if self.fixo:
            partes.append("perda do cabo %.2f dB" % perda_do_enlace(metros))
        self.lbl.config(text="  |  ".join(partes).replace(".", ","))

    def _guardar(self):
        self._historico.append(list(self.meio))
        del self._historico[:-200]

    def _ponto(self, lat, lon):
        self._guardar()
        self.meio.append((lat, lon))
        self._atualizar()

    def _vertice(self, acao, i, lat, lon):
        """B0.90: i e o indice na linha desenhada (com as pontas fixas, se houver)."""
        j = i - 1 if self.fixo else i
        if acao in ("mover", "soltar"):
            if not 0 <= j < len(self.meio):
                return
            if not self._movendo:
                self._guardar()
            self._movendo = acao == "mover"
            self.meio[j] = (lat, lon)
        elif acao == "tirar":
            if not 0 <= j < len(self.meio):
                return
            self._guardar()
            del self.meio[j]
        elif acao == "inserir":
            self._guardar()
            self.meio.insert(max(0, min(j, len(self.meio))), (lat, lon))
        self._atualizar()

    def _desfazer(self):
        if self._historico:
            self.meio = self._historico.pop()
            self._movendo = False
            self._atualizar()

    def _limpar(self):
        if self.meio:
            self._guardar()
            self.meio = []
            self._atualizar()

    def validate(self):
        if not self.fixo and len(self.meio) < 2:
            messagebox.showwarning("Traçado", "O traçado precisa de pelo menos 2 pontos.", parent=self)
            return False
        return True

    def apply(self):
        pts = self._pontos()
        self.resultado = ([list(p) for p in pts], distancia_rota(pts))


class DialogTexto(DialogoBase):
    """Pergunta de uma linha no tema (no lugar do simpledialog.askstring,
    que vem com botoes classicos e 'Cancel' em ingles)."""

    def __init__(self, parent, titulo, pergunta, inicial=""):
        self.pergunta, self.inicial, self.resultado = pergunta, inicial, None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text=self.pergunta, wraplength=ppx(380), justify="left").pack(
            anchor="w", pady=(4, 6))
        self.e_texto = ttk.Entry(master, width=48)
        self.e_texto.insert(0, self.inicial or "")
        self.e_texto.pack(fill="x")
        self.e_texto.select_range(0, "end")
        return self.e_texto

    def apply(self):
        self.resultado = self.e_texto.get()


def perguntar_texto(titulo, pergunta, parent=None, initialvalue=""):
    """Devolve o texto digitado, ou None se cancelar."""
    return DialogTexto(parent, titulo, pergunta, initialvalue).resultado


NOME_BASE_TIPO = {TIPO_CABO: "Cabo", TIPO_DIO: "DIO", TIPO_ACOMODADOR: "Acomodador"}


def nome_sugerido(tipo, existentes):
    """B0.56: "Cabo 3", "DIO 2"... o proximo numero livre daquele tipo."""
    base = NOME_BASE_TIPO.get(tipo, tipo)
    usados = {n.strip().lower() for n in existentes}
    i = 1
    while ("%s %d" % (base, i)).lower() in usados:
        i += 1
    return "%s %d" % (base, i)


class DialogNovoEquipamento(DialogoBase):
    def __init__(self, parent, tipos=None, existentes=()):
        self.resultado = None
        self.tipos = list(tipos or TODOS_TIPOS)
        self.existentes = list(existentes)
        self._sugestao = ""
        super().__init__(parent, "Novo equipamento")

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=TIPO_DIO if TIPO_DIO in self.tipos else self.tipos[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, width=22,
                          state="readonly", values=self.tipos)
        cb.grid(row=0, column=1, pady=3)
        cb.bind("<<ComboboxSelected>>", self._muda_tipo)

        ttk.Label(master, text="Nome:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=25)
        self.e_nome.grid(row=1, column=1, pady=3)

        self.lbl_qtd = ttk.Label(master, text="Portas do DIO:")
        self.lbl_qtd.grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=25)
        self.e_qtd.insert(0, "24")
        self.e_qtd.grid(row=2, column=1, pady=3)

        self.lbl_fpt = ttk.Label(master, text="Fibras por tubo:")
        self.lbl_fpt.grid(row=3, column=0, sticky="w", pady=3)
        self.e_fpt = ttk.Entry(master, width=25)
        self.e_fpt.insert(0, str(FIBRAS_POR_TUBO_PADRAO))
        self.e_fpt.grid(row=3, column=1, pady=3)

        self.lbl_split = ttk.Label(master, text="Tipo de splitter:")
        self.lbl_split.grid(row=4, column=0, sticky="w", pady=3)
        self.var_split = tk.StringVar(value="1x8")
        self.cb_split = ttk.Combobox(master, textvariable=self.var_split, width=22,
                                     state="readonly", values=list(TIPOS_SPLITTER))
        self.cb_split.grid(row=4, column=1, pady=3)

        self.dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(300))
        self.dica.grid(row=5, column=0, columnspan=2, pady=(8, 0), sticky="w")
        self._muda_tipo()
        self.e_nome.select_range(0, "end")
        return self.e_nome

    def _muda_tipo(self, _=None):
        tipo = self.var_tipo.get()
        # nome sugerido acompanha o tipo enquanto a pessoa nao digitou outro
        atual = self.e_nome.get().strip()
        if not atual or atual == self._sugestao:
            self._sugestao = nome_sugerido(tipo, self.existentes)
            self.e_nome.delete(0, "end")
            self.e_nome.insert(0, self._sugestao)
            self.e_nome.select_range(0, "end")
        self.e_fpt.config(state="normal" if tipo == TIPO_CABO else "disabled")
        self.cb_split.config(state="readonly" if tipo == TIPO_ACOMODADOR else "disabled")
        if tipo == TIPO_DIO:
            self.lbl_qtd.config(text="Portas do DIO:")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Cada porta tem dois lados: a traseira (fusão com a "
                                  "fibra do cabo, na bandeja) e a frente (conector do "
                                  "cordão). Bandejas de 24 portas.")
        elif tipo == TIPO_CABO:
            self.lbl_qtd.config(text="Fibras (FO):")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Fibras e tubos no código de cores ABNT (verde, "
                                  "amarelo, branco, azul...). Cada fibra tem a ponta A "
                                  "e a ponta B.")
        elif tipo == TIPO_ACOMODADOR:
            self.lbl_qtd.config(text="Splitters iniciais:")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Cada splitter nasce com 1 entrada (ENT) e as saídas "
                                  "(S1, S2...). Da pra adicionar/trocar depois.")
        else:
            self.lbl_qtd.config(text="(portas vêm dos módulos)")
            self.e_qtd.config(state="disabled")
            self.dica.config(text="As portas de OLT/SWITCH/RB vêm das placas e "
                                  "grupamentos, cadastrados depois de criar o equipamento.")

    def validate(self):
        tipo = self.var_tipo.get()
        if not self.e_nome.get().strip():
            messagebox.showwarning("Falta o nome", "Informe um nome para o equipamento.")
            return False
        if tipo == TIPO_CABO:
            try:
                if not 1 <= int(self.e_fpt.get()) <= 24:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Fibras por tubo", "Informe de 1 a 24 fibras por tubo.")
                return False
        if tipo in (TIPO_DIO, TIPO_CABO, TIPO_ACOMODADOR):
            try:
                qtd = int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
            if qtd < 1:
                messagebox.showwarning("Quantidade inválida", "Precisa ser pelo menos 1.")
                return False
            if tipo == TIPO_ACOMODADOR and qtd > MAX_SPLITTERS_POR_ACOMODADOR:
                messagebox.showwarning("Muitos splitters",
                                       "Máximo de %d splitters." % MAX_SPLITTERS_POR_ACOMODADOR)
                return False
        return True

    def apply(self):
        tipo = self.var_tipo.get()
        qtd = int(self.e_qtd.get()) if tipo in (TIPO_DIO, TIPO_CABO, TIPO_ACOMODADOR) else 0
        fpt = int(self.e_fpt.get()) if tipo == TIPO_CABO else None
        self.resultado = (self.e_nome.get().strip(), tipo, qtd, fpt, self.var_split.get() or "1x8")


class DialogLote(DialogoBase):
    """Cria varios equipamentos iguais de uma vez (v2.2)."""

    def __init__(self, parent, tipos=None):
        self.resultado = None
        self.tipos = list(tipos or TODOS_TIPOS)
        super().__init__(parent, "Criar vários equipamentos")

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=TIPO_DIO if TIPO_DIO in self.tipos else self.tipos[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, width=24,
                          state="readonly", values=self.tipos)
        cb.grid(row=0, column=1, pady=3, sticky="w")
        cb.bind("<<ComboboxSelected>>", self._atualizar)

        ttk.Label(master, text="Nome base:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_base = ttk.Entry(master, width=27)
        self.e_base.insert(0, "DIO-##")
        self.e_base.grid(row=1, column=1, pady=3, sticky="w")
        self.e_base.bind("<KeyRelease>", self._atualizar)

        ttk.Label(master, text="Quantidade:").grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=27)
        self.e_qtd.insert(0, "12")
        self.e_qtd.grid(row=2, column=1, pady=3, sticky="w")
        self.e_qtd.bind("<KeyRelease>", self._atualizar)

        ttk.Label(master, text="Começar em:").grid(row=3, column=0, sticky="w", pady=3)
        self.e_inicio = ttk.Entry(master, width=27)
        self.e_inicio.insert(0, "1")
        self.e_inicio.grid(row=3, column=1, pady=3, sticky="w")
        self.e_inicio.bind("<KeyRelease>", self._atualizar)

        self.lbl_portas = ttk.Label(master, text="Portas de cada DIO:")
        self.lbl_portas.grid(row=4, column=0, sticky="w", pady=3)
        self.e_portas = ttk.Entry(master, width=27)
        self.e_portas.insert(0, "24")
        self.e_portas.grid(row=4, column=1, pady=3, sticky="w")

        self.lbl_mod = ttk.Label(master, text="Módulos em cada um:")
        self.lbl_mod.grid(row=5, column=0, sticky="w", pady=3)
        quadro_mod = ttk.Frame(master)
        quadro_mod.grid(row=5, column=1, pady=3, sticky="w")
        self.e_qtd_mod = ttk.Entry(quadro_mod, width=5)
        self.e_qtd_mod.insert(0, "1")
        self.e_qtd_mod.pack(side="left")
        self.var_tipo_mod = tk.StringVar()
        self.cb_tipo_mod = ttk.Combobox(quadro_mod, textvariable=self.var_tipo_mod,
                                        width=16, state="readonly")
        self.cb_tipo_mod.pack(side="left", padx=4)

        self.previa = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(330))
        self.previa.grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(master, text="Use ## no nome base pra dizer onde entra o número "
                               "(DIO-## vira DIO-01, DIO-02...).",
                  style="Fraco.TLabel", wraplength=ppx(330)).grid(row=7, column=0, columnspan=2,
                                                          sticky="w", pady=(4, 0))
        self._atualizar()
        return self.e_base

    def _atualizar(self, _=None):
        tipo = self.var_tipo.get()
        if tipo in TIPOS_COM_LADOS:
            self.lbl_portas.config(text="Portas de cada DIO:" if tipo == TIPO_DIO
                                   else "Fibras de cada cabo:")
            self.e_portas.config(state="normal")
            self.cb_tipo_mod["values"] = []
            self.cb_tipo_mod.set("")
            self.cb_tipo_mod.config(state="disabled")
            self.e_qtd_mod.config(state="disabled")
            self.lbl_mod.config(text="(%s não tem módulos)" % tipo)
        else:
            self.e_qtd_mod.config(state="normal")
            self.cb_tipo_mod.config(state="readonly")
            self.lbl_mod.config(text="Módulos em cada um:")
            if tipo == "OLT":
                valores = list(TIPOS_PLACA_OLT)
                self.e_portas.config(state="disabled")
                self.lbl_portas.config(text="(portas vêm das placas)")
            elif tipo == TIPO_ACOMODADOR:
                valores = list(TIPOS_SPLITTER)
                self.e_portas.config(state="disabled")
                self.lbl_portas.config(text="(portas vêm dos splitters)")
            else:
                valores = list(TIPOS_GRUPO_ATIVO)
                self.e_portas.config(state="normal")
                self.lbl_portas.config(text="Portas de cada grupamento:")
            self.cb_tipo_mod["values"] = valores
            if self.var_tipo_mod.get() not in valores:
                self.cb_tipo_mod.current(0)
        try:
            qtd = int(self.e_qtd.get())
            inicio = int(self.e_inicio.get())
            base = self.e_base.get()
            nomes = [formatar_nome_numerado(base, inicio + i) for i in range(min(qtd, 3))]
            texto = ", ".join(nomes)
            if qtd > 3:
                texto += ", ...  até  " + formatar_nome_numerado(base, inicio + qtd - 1)
            self.previa.config(text="Vai criar %d: %s" % (qtd, texto))
        except ValueError:
            self.previa.config(text="Preencha quantidade e início com números.")

    def validate(self):
        try:
            qtd = int(self.e_qtd.get())
            int(self.e_inicio.get())
        except ValueError:
            messagebox.showwarning("Número inválido",
                                   "Quantidade e início precisam ser números inteiros.")
            return False
        if not 1 <= qtd <= 200:
            messagebox.showwarning("Quantidade inválida", "Informe de 1 a 200.")
            return False
        if not self.e_base.get().strip():
            messagebox.showwarning("Falta o nome", "Informe um nome base.")
            return False
        if str(self.e_portas.cget("state")) == "normal":
            try:
                if int(self.e_portas.get()) < 1:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Portas inválidas", "Informe um número maior que zero.")
                return False
        if str(self.e_qtd_mod.cget("state")) == "normal":
            try:
                if int(self.e_qtd_mod.get()) < 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Módulos inválidos", "Informe um número (0 ou mais).")
                return False
        return True

    def apply(self):
        tipo = self.var_tipo.get()
        portas = (int(self.e_portas.get())
                  if str(self.e_portas.cget("state")) == "normal" else 0)
        qtd_mod = (int(self.e_qtd_mod.get())
                   if str(self.e_qtd_mod.cget("state")) == "normal" else 0)
        self.resultado = {"nome_base": self.e_base.get().strip(), "tipo": tipo,
                          "quantidade": int(self.e_qtd.get()),
                          "inicio": int(self.e_inicio.get()), "num_portas": portas,
                          "tipo_modulo": self.var_tipo_mod.get() or None,
                          "qtd_modulos": qtd_mod}


class DialogNovoModulo(DialogoBase):
    def __init__(self, parent, equipamento):
        self.eq = equipamento
        self.resultado = None
        super().__init__(parent, "Nova placa / grupamento / splitter")

    def body(self, master):
        if self.eq.tipo == "OLT":
            valores, rotulo = list(TIPOS_PLACA_OLT), "Tipo de placa:"
        elif self.eq.tipo == TIPO_ACOMODADOR:
            valores, rotulo = list(TIPOS_SPLITTER), "Tipo de splitter:"
        else:
            valores, rotulo = list(TIPOS_GRUPO_ATIVO), "Tipo de grupamento:"
        ttk.Label(master, text=rotulo).grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=valores[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, values=valores,
                          state="readonly", width=22)
        cb.grid(row=0, column=1, pady=3)
        cb.bind("<<ComboboxSelected>>", self._atualiza)

        ttk.Label(master, text="Nome (opcional):").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=25)
        self.e_nome.grid(row=1, column=1, pady=3)

        self.lbl_qtd = ttk.Label(master, text="Portas:")
        self.lbl_qtd.grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=25)
        self.e_qtd.insert(0, "24")
        self.e_qtd.grid(row=2, column=1, pady=3)

        self.info = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(300))
        self.info.grid(row=3, column=0, columnspan=2, pady=(8, 0), sticky="w")
        self._atualiza()
        return cb

    def _atualiza(self, _=None):
        tipo = self.var_tipo.get()
        if self.eq.tipo == "OLT":
            info = TIPOS_PLACA_OLT[tipo]
            self.e_qtd.config(state="disabled")
            self.info.config(text="%s - %d portas, GBIC %s."
                             % (info["rotulo"], info["portas"],
                                info["gbic_fixo"] or "livre (simplex ou duplex)"))
        elif self.eq.tipo == TIPO_ACOMODADOR:
            self.e_qtd.config(state="disabled")
            pct = PERCENTUAIS_SPLITTER.get(tipo)
            if pct:
                s1, s2 = PERDA_SPLITTER_DESBAL_DB[tipo]
                texto = ("Splitter desbalanceado %s: porta 1 = entrada (ENT), S1 = %d%% "
                         "(derivação, %.1f dB), S2 = %d%% (passagem, %.1f dB)."
                         % (tipo, pct[0], s1, pct[1], s2))
            else:
                texto = ("Splitter %s: porta 1 = entrada (ENT), %d saídas."
                         % (tipo, TIPOS_SPLITTER[tipo]))
            self.info.config(text=texto)
        else:
            self.e_qtd.config(state="normal")
            self.info.config(text="%s - informe quantas portas. GBIC livre por porta."
                             % TIPOS_GRUPO_ATIVO[tipo])

    def validate(self):
        if self.eq.tipo in ("SWITCH", "RB"):
            try:
                if int(self.e_qtd.get()) < 1:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Quantidade inválida",
                                       "Informe um número inteiro maior que zero.")
                return False
        return True

    def apply(self):
        qtd = int(self.e_qtd.get()) if self.eq.tipo in ("SWITCH", "RB") else 0
        self.resultado = (self.var_tipo.get(), self.e_nome.get().strip() or None, qtd)


OPCOES_CONECTOR = ["(manter como está)", "SC/APC", "SC/UPC", "LC/APC", "LC/UPC"]


def _campo_conector_lote(master, linha, rotulo="Conector de todas as portas:"):
    """Combobox pra trocar o conector de todas as portas de uma vez."""
    ttk.Label(master, text=rotulo).grid(row=linha, column=0, sticky="w", pady=3)
    var = tk.StringVar(value=OPCOES_CONECTOR[0])
    ttk.Combobox(master, textvariable=var, values=OPCOES_CONECTOR, state="readonly",
                 width=27).grid(row=linha, column=1, pady=3)
    ttk.Label(master, text="Porta duplex continua LC (muda só o polimento).",
              style="Fraco.TLabel").grid(row=linha + 1, column=0, columnspan=2, sticky="w")
    return var


def _ler_conector_lote(var):
    """'SC/APC' -> ('SC', 'APC'); '(manter...)' -> None."""
    valor = var.get() if var is not None else ""
    return tuple(valor.split("/")) if "/" in valor else None


class DialogEditarEquipamento(DialogoBase):
    def __init__(self, parent, equipamento):
        self.eq = equipamento
        self.resultado = None
        super().__init__(parent, "Editar equipamento")

    def body(self, master):
        ttk.Label(master, text="Nome:").grid(row=0, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=30)
        self.e_nome.insert(0, self.eq.nome)
        self.e_nome.grid(row=0, column=1, pady=3)

        ttk.Label(master, text="ID:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_id = ttk.Entry(master, width=30)
        self.e_id.insert(0, self.eq.id)
        self.e_id.grid(row=1, column=1, pady=3)

        if self.eq.tem_lados():
            ttk.Label(master, text="Fibras:" if self.eq.is_cabo() else "Portas:").grid(row=2, column=0, sticky="w", pady=3)
            self.e_qtd = ttk.Entry(master, width=30)
            self.e_qtd.insert(0, str(self.eq.num_portas))
            self.e_qtd.grid(row=2, column=1, pady=3)
        else:
            self.e_qtd = None
            ttk.Label(master, text="(%s, %s)"
                      % (quantos(len(self.eq.modulos), "módulo", "módulos"),
                         quantos(self.eq.total_portas(), "porta")),
                      style="Fraco.TLabel").grid(row=2, column=0, columnspan=2,
                                              sticky="w", pady=3)
        self.var_conector = (_campo_conector_lote(master, 3, "Conector da frente (todas):")
                             if self.eq.is_dio() else None)
        return self.e_nome

    def validate(self):
        if self.e_qtd is not None:
            try:
                int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
        return True

    def apply(self):
        self.resultado = (self.e_nome.get().strip() or None,
                          self.e_id.get().strip() or None,
                          int(self.e_qtd.get()) if self.e_qtd is not None else None)
        self.conector_lote = _ler_conector_lote(self.var_conector)


class DialogEditarModulo(DialogoBase):
    def __init__(self, parent, equipamento, modulo):
        self.eq, self.mod = equipamento, modulo
        self.resultado = None
        super().__init__(parent, "Editar módulo")

    def body(self, master):
        if self.eq.tipo == "OLT":
            valores = list(TIPOS_PLACA_OLT)
        elif self.eq.tipo == TIPO_ACOMODADOR:
            valores = list(TIPOS_SPLITTER)
        else:
            valores = list(TIPOS_GRUPO_ATIVO)
        ttk.Label(master, text="Nome:").grid(row=0, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=30)
        self.e_nome.insert(0, self.mod.nome)
        self.e_nome.grid(row=0, column=1, pady=3)

        ttk.Label(master, text="Tipo:").grid(row=1, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=self.mod.tipo if self.mod.tipo in valores
                                     else valores[0])
        ttk.Combobox(master, textvariable=self.var_tipo, values=valores,
                     state="readonly", width=27).grid(row=1, column=1, pady=3)

        if self.eq.tipo in ("SWITCH", "RB"):
            ttk.Label(master, text="Portas:").grid(row=2, column=0, sticky="w", pady=3)
            self.e_qtd = ttk.Entry(master, width=30)
            self.e_qtd.insert(0, str(self.mod.num_portas))
            self.e_qtd.grid(row=2, column=1, pady=3)
        else:
            self.e_qtd = None
        ttk.Label(master, text="Reduzir portas só funciona se as portas removidas "
                              "estiverem livres.", style="Fraco.TLabel",
                  wraplength=ppx(320)).grid(row=3, column=0, columnspan=2, pady=(8, 0))
        self.var_conector = _campo_conector_lote(master, 4)
        return self.e_nome

    def validate(self):
        if self.e_qtd is not None:
            try:
                int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
        return True

    def apply(self):
        self.resultado = (self.var_tipo.get(),
                          int(self.e_qtd.get()) if self.e_qtd is not None else None,
                          self.e_nome.get().strip() or None)
        self.conector_lote = _ler_conector_lote(self.var_conector)


class DialogPorta(DialogoBase):
    """Edita o GBIC da porta e gerencia as fusoes dela."""

    def __init__(self, parent, rede, eq_id, modulo_id, porta_num, ao_mudar,
                 ao_rastrear=None):
        self.rede = rede
        self.eq_id, self.modulo_id, self.porta_num = eq_id, modulo_id, porta_num
        self.ao_mudar = ao_mudar
        self.ao_rastrear = ao_rastrear
        super().__init__(parent, rede.nome_porta(eq_id, modulo_id, porta_num)[:60])

    def body(self, master):
        eq = self.rede.equipamentos[self.eq_id]
        ttk.Label(master, text=self.rede.nome_porta(self.eq_id, self.modulo_id,
                                                   self.porta_num),
                  font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=3,
                                                           sticky="w", pady=(0, 6))
        linha = 1
        self.var_gbic = None
        if not eq.is_cabo():
            # conector (SC/LC), polimento (APC/UPC) e simplex/duplex
            mod_conector = "F" if eq.is_dio() else self.modulo_id
            mod = eq.modulos[mod_conector]
            porta = mod.portas[self.porta_num]
            titulo = ("Adaptador da porta %d (frente e traseira)" % self.porta_num
                      if eq.is_dio() else "Conector")
            quadro = ttk.LabelFrame(master, text=titulo)
            quadro.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
            self.var_gbic = tk.StringVar(value=porta.tipo_gbic)
            self.var_conector = tk.StringVar(value=porta.conector or "SC")
            self.var_polimento = tk.StringVar(value=porta.polimento or "UPC")
            fixo = mod.gbic_fixo
            ttk.Label(quadro, text="Tipo:").grid(row=0, column=0, sticky="w", padx=(4, 8))
            ttk.Radiobutton(quadro, text="Simplex", value=SIMPLEX, variable=self.var_gbic,
                            state="disabled" if fixo else "normal",
                            command=self._salvar_gbic).grid(row=0, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="Duplex (sempre LC)", value=DUPLEX,
                            variable=self.var_gbic, state="disabled" if fixo else "normal",
                            command=self._salvar_gbic).grid(row=0, column=2, sticky="w")
            ttk.Label(quadro, text="Conector:").grid(row=1, column=0, sticky="w", padx=(4, 8))
            self.rb_sc = ttk.Radiobutton(quadro, text="SC", value="SC",
                                         variable=self.var_conector,
                                         command=self._salvar_conector)
            self.rb_sc.grid(row=1, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="LC", value="LC", variable=self.var_conector,
                            command=self._salvar_conector).grid(row=1, column=2, sticky="w")
            ttk.Label(quadro, text="Polimento:").grid(row=2, column=0, sticky="w", padx=(4, 8))
            ttk.Radiobutton(quadro, text="APC (verde)", value="APC",
                            variable=self.var_polimento,
                            command=self._salvar_conector).grid(row=2, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="UPC (azul)", value="UPC",
                            variable=self.var_polimento,
                            command=self._salvar_conector).grid(row=2, column=2, sticky="w")
            if fixo:
                ttk.Label(quadro, text="Simplex/duplex travado em %s pelo tipo do módulo."
                          % fixo, style="Fraco.TLabel").grid(row=3, column=0, columnspan=3,
                                                          sticky="w", padx=4)
            self._ajustar_sc()
            linha += 1
        if eq.tipo in TIPOS_ATIVOS:
            quadro_p = ttk.LabelFrame(master, text="Potência de saída (dBm)")
            quadro_p.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
            self.e_pot = ttk.Entry(quadro_p, width=10)
            atual = self.rede.potencia_da_porta(self.eq_id, self.modulo_id, self.porta_num)
            if atual is not None:
                self.e_pot.insert(0, ("%g" % atual).replace(".", ","))
            self.e_pot.pack(side="left", padx=4, pady=4)
            ttk.Button(quadro_p, text="Aplicar", command=self._salvar_potencia).pack(
                side="left", padx=4)
            ttk.Label(quadro_p, text="vazio = sem potência. O caminho aparece marcado no "
                                     "diagrama.", style="Fraco.TLabel").pack(side="left", padx=6)
            linha += 1

        quadro_f = ttk.LabelFrame(master, text="Fusões desta porta")
        quadro_f.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
        self.lista = tk.Listbox(quadro_f, height=4, width=60)
        self.lista.pack(side="left", padx=(4, 0), pady=4)
        ttk.Button(quadro_f, text="Remover", command=self._remover).pack(side="left", padx=6)
        linha += 1

        quadro_n = ttk.LabelFrame(master, text="Conectar esta porta a...")
        quadro_n.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
        ttk.Label(quadro_n, text="Equipamento:").grid(row=0, column=0, sticky="w")
        self.cb_eq = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_eq.grid(row=0, column=1, pady=2)
        self.cb_eq.bind("<<ComboboxSelected>>", self._muda_eq)
        ttk.Label(quadro_n, text="Módulo:").grid(row=1, column=0, sticky="w")
        self.cb_mod = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_mod.grid(row=1, column=1, pady=2)
        self.cb_mod.bind("<<ComboboxSelected>>", self._muda_mod)
        ttk.Label(quadro_n, text="Porta:").grid(row=2, column=0, sticky="w")
        self.cb_porta = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_porta.grid(row=2, column=1, pady=2)
        ttk.Label(quadro_n, text="Rótulo:").grid(row=3, column=0, sticky="w")
        self.e_rotulo = ttk.Entry(quadro_n, width=35)
        self.e_rotulo.grid(row=3, column=1, pady=2)
        ttk.Button(quadro_n, text="Adicionar fusão",
                   command=self._adicionar).grid(row=4, column=1, sticky="e", pady=4)

        self._eqs = sorted(self.rede.equipamentos.values(), key=lambda e: e.nome)
        self.cb_eq["values"] = ["%s [%s]" % (e.nome, e.id) for e in self._eqs]
        if self._eqs:
            self.cb_eq.current(0)
            self._muda_eq()
        self._atualizar_lista()
        return self.lista

    def _eq_destino(self):
        i = self.cb_eq.current()
        return self._eqs[i] if 0 <= i < len(self._eqs) else None

    def _muda_eq(self, _=None):
        eq = self._eq_destino()
        if eq is None:
            return
        if True:
            self._mods = list(eq.modulos.values())
            self.cb_mod["values"] = [m.nome for m in self._mods]
            if self._mods:
                self.cb_mod.current(0)
            else:
                self.cb_mod.set("")
        self._muda_mod()

    def _muda_mod(self, _=None):
        eq = self._eq_destino()
        if eq is None:
            return
        if True:
            i = self.cb_mod.current()
            if not self._mods or i < 0:
                self.cb_porta["values"] = []
                self._numeros_destino, self._mod_id_destino = [], None
                return
            mod = self._mods[i]
            numeros, mod_id = sorted(mod.portas), mod.id
        opcoes = []
        for n in numeros:
            usadas = len(self.rede.fusoes_na_porta(eq.id, mod_id, n))
            limite = self.rede.limite_porta(eq.id, mod_id, n)
            opcoes.append("%s (%d/%d)%s" % (self.rede.rotulo_porta(eq.id, mod_id, n),
                                            usadas, limite,
                                            "  [cheia]" if usadas >= limite else ""))
        self._numeros_destino, self._mod_id_destino = numeros, mod_id
        self.cb_porta["values"] = opcoes
        if opcoes:
            self.cb_porta.current(0)

    def _atualizar_lista(self):
        self.lista.delete(0, tk.END)
        self._fusoes = self.rede.fusoes_na_porta(self.eq_id, self.modulo_id, self.porta_num)
        limite = self.rede.limite_porta(self.eq_id, self.modulo_id, self.porta_num)
        for f in self._fusoes:
            destino = self.rede.nome_porta(*f.outra_ponta(self.eq_id, self.modulo_id,
                                                          self.porta_num))
            # B0.55: sem o codigo interno (FUS-0002) e com seta de verdade
            self.lista.insert(tk.END, "→  %s%s"
                              % (destino, ("  ·  %s" % f.rotulo) if f.rotulo else ""))
        if not self._fusoes:
            self.lista.insert(tk.END, "Nenhuma fusão (esta porta aceita %s)."
                              % quantos(limite, "fusão", "fusões"))

    def _salvar_potencia(self):
        texto = self.e_pot.get().strip().replace(",", ".").replace("+", "").replace("dBm", "")
        try:
            self.rede.definir_potencia(self.eq_id, self.modulo_id, self.porta_num,
                                       float(texto) if texto.strip() else None)
        except ValueError as erro:
            messagebox.showerror("Potência inválida", str(erro) if "faixa" in str(erro)
                                 else "Digite só o número em dBm, ex.: 5 ou -1,5.")
            return
        self.ao_mudar()

    def _porta_conector(self):
        eq = self.rede.equipamentos[self.eq_id]
        return eq.modulos["F" if eq.is_dio() else self.modulo_id].portas[self.porta_num]

    def _ajustar_sc(self):
        """Duplex e sempre LC: com duplex marcado, SC fica desabilitado."""
        duplex = self.var_gbic.get() == DUPLEX
        self.rb_sc.configure(state="disabled" if duplex else "normal")
        if duplex:
            self.var_conector.set("LC")

    def _salvar_gbic(self):
        try:
            self.rede.definir_tipo_porta(self.eq_id, self.modulo_id, self.porta_num,
                                         self.var_gbic.get())
        except ValueError as erro:
            messagebox.showerror("Não foi possível mudar simplex/duplex", str(erro))
            self.var_gbic.set(self._porta_conector().tipo_gbic)
        self._ajustar_sc()
        self._atualizar_lista()
        self.ao_mudar()

    def _salvar_conector(self):
        try:
            self.rede.definir_conector(self.eq_id, self.modulo_id, self.porta_num,
                                       self.var_conector.get(), self.var_polimento.get())
        except ValueError as erro:
            messagebox.showerror("Não foi possível mudar o conector", str(erro))
            porta = self._porta_conector()
            self.var_conector.set(porta.conector or "SC")
            self.var_polimento.set(porta.polimento or "UPC")
        self.ao_mudar()

    def _adicionar(self):
        eq = self._eq_destino()
        i = self.cb_porta.current()
        if eq is None or i < 0 or not self._numeros_destino:
            messagebox.showwarning("Escolha a porta",
                                   "Selecione o equipamento, o módulo e a porta.")
            return
        try:
            self.rede.criar_fusao(self.eq_id, self.modulo_id, self.porta_num,
                                  eq.id, self._mod_id_destino,
                                  self._numeros_destino[i], self.e_rotulo.get().strip())
        except ValueError as erro:
            messagebox.showerror("Não foi possível conectar", str(erro))
            return
        self.e_rotulo.delete(0, tk.END)
        self._atualizar_lista()
        self._muda_mod()
        self.ao_mudar()

    def _remover(self):
        selecao = self.lista.curselection()
        if not selecao or not self._fusoes or selecao[0] >= len(self._fusoes):
            return
        self.rede.remover_fusao(self._fusoes[selecao[0]].id)
        self._atualizar_lista()
        self._muda_mod()
        self.ao_mudar()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 0, 12, 6))
        ttk.Button(caixa, text="Fechar", command=self.ok).pack(side="right", padx=4, pady=6)
        if self.ao_rastrear is not None:
            ttk.Button(caixa, text="Rastrear caminho da fibra",
                       command=self._rastrear).pack(side="right", padx=4, pady=6)
        caixa.pack(fill="x")
        self.bind("<Return>", lambda _: self.ok())
        self.bind("<Escape>", lambda _: self.ok())

    def _rastrear(self):
        chave = (self.eq_id, self.modulo_id, self.porta_num)
        self.ok()
        self.ao_rastrear(chave)


def em_segundo_plano(janela, funcao, ao_terminar):
    """Roda funcao() numa thread (internet nao pode travar a janela) e chama
    ao_terminar(resultado, erro) de volta na thread da interface."""
    import threading
    caixa = {}

    def rodar():
        try:
            caixa["resultado"] = funcao()
        except Exception as erro:
            caixa["erro"] = erro

    fio = threading.Thread(target=rodar, daemon=True)
    fio.start()

    def conferir():
        if fio.is_alive():
            janela.after(80, conferir)
            return
        try:
            if janela.winfo_exists():
                ao_terminar(caixa.get("resultado"), caixa.get("erro"))
        except tk.TclError:
            pass
    janela.after(80, conferir)


class DialogLocal(DialogoBase):
    """Localizacao do diagrama (B0.34): o diagrama pertence a um local do
    campo - POP, caixa de emenda ou CTO. Ficha do local a esquerda e o mapa a
    direita: clique no mapa marca o ponto; colar a coordenada (ou o link do
    Google Maps) tambem marca. Google Maps / Earth abrem no navegador."""

    def __init__(self, parent, local, baixador=None):
        self.local = mapa.normalizar_local(local)
        self.baixador = baixador
        self.resultado = None
        self._resultados_busca = []
        super().__init__(parent, "Localização do diagrama")

    # ---------------- montagem ----------------
    def body(self, master):
        t = TEMA
        ficha = ttk.Frame(master)
        ficha.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        linha = 0

        def rotulo(texto):
            nonlocal linha
            ttk.Label(ficha, text=texto).grid(row=linha, column=0, sticky="w", pady=(6, 1))
            linha += 1

        rotulo("Este diagrama é de um:")
        self.var_tipo = tk.StringVar(value=mapa.ROTULO_TIPO_LOCAL.get(self.local["tipo"], ""))
        ttk.Combobox(ficha, textvariable=self.var_tipo, state="readonly", width=34,
                     values=[r for _, r in mapa.TIPOS_LOCAL]).grid(row=linha, column=0,
                                                                   sticky="we")
        linha += 1

        rotulo("Nome / identificação do local:")
        self.e_nome = ttk.Entry(ficha, width=36)
        self.e_nome.insert(0, self.local["nome"])
        self.e_nome.grid(row=linha, column=0, sticky="we")
        linha += 1

        rotulo("Endereço (Enter procura no mapa):")
        caixa_end = ttk.Frame(ficha)
        caixa_end.grid(row=linha, column=0, sticky="we")
        self.e_endereco = ttk.Entry(caixa_end, width=27)
        self.e_endereco.insert(0, self.local["endereco"])
        self.e_endereco.pack(side="left", fill="x", expand=True)
        self.e_endereco.bind("<Return>", lambda _e: (self._buscar(), "break")[1])
        ttk.Button(caixa_end, text="Procurar", width=9,
                   command=self._buscar).pack(side="left", padx=(4, 0))
        linha += 1
        # resultados da busca (aparece so quando ha mais de um)
        self.lista_busca = tk.Listbox(ficha, height=4, activestyle="none", bd=0,
                                      highlightthickness=1, bg=t["ui_painel"],
                                      fg=t["ui_texto"], selectbackground=t["ui_acento"],
                                      selectforeground=t["ui_acento_texto"],
                                      highlightbackground=t["ui_borda"])
        self.lista_busca.bind("<<ListboxSelect>>", self._escolher_busca)
        self._linha_lista = linha
        linha += 1

        rotulo("Cidade:")
        self.e_cidade = ttk.Entry(ficha, width=36)
        self.e_cidade.insert(0, self.local["cidade"])
        self.e_cidade.grid(row=linha, column=0, sticky="we")
        linha += 1

        rotulo("Coordenada (cole do Google Maps ou Earth):")
        self.var_coord = tk.StringVar(
            value="" if self.local["lat"] is None
            else mapa.formatar_coordenada(self.local["lat"], self.local["lon"]))
        self.e_coord = ttk.Entry(ficha, width=36, textvariable=self.var_coord)
        self.e_coord.grid(row=linha, column=0, sticky="we")
        self.e_coord.bind("<Return>", lambda _e: (self._ler_coord(centralizar=True), "break")[1])
        self.var_coord.trace_add("write", lambda *_: self._ler_coord())
        linha += 1
        self.lbl_coord = ttk.Label(ficha, text="", style="Fraco.TLabel", wraplength=ppx(280))
        self.lbl_coord.grid(row=linha, column=0, sticky="w", pady=(2, 0))
        linha += 1


        acoes = ttk.Frame(ficha)
        acoes.grid(row=linha, column=0, sticky="we", pady=(12, 0))
        self.bt_maps = ttk.Button(acoes, text="Abrir no Google Maps",
                                  command=lambda: self._abrir(mapa.link_google_maps))
        self.bt_maps.pack(fill="x", pady=2)
        self.bt_earth = ttk.Button(acoes, text="Abrir no Google Earth",
                                   command=lambda: self._abrir(mapa.link_google_earth))
        self.bt_earth.pack(fill="x", pady=2)
        self.bt_endereco = ttk.Button(acoes, text="Preencher endereço pelo ponto",
                                      command=self._endereco_do_ponto)
        self.bt_endereco.pack(fill="x", pady=2)
        ttk.Button(acoes, text="Limpar coordenada", command=self._limpar).pack(fill="x", pady=2)
        linha += 1
        self.lbl_status = ttk.Label(ficha, text="", style="Fraco.TLabel", wraplength=ppx(280))
        self.lbl_status.grid(row=linha, column=0, sticky="w", pady=(8, 0))

        # ----- mapa -----
        lado = ttk.Frame(master)
        lado.grid(row=0, column=1, sticky="nsew")
        topo = ttk.Frame(lado)
        topo.pack(fill="x", pady=(0, 6))
        ttk.Label(topo, text="Clique no mapa para marcar o local. Arraste move, "
                             "roda do mouse dá zoom.", style="Fraco.TLabel").pack(side="left")
        self.var_fonte = tk.StringVar(value=mapa.fonte_inicial(bool(TEMA.get("escuro"))))
        self.quadro_fontes = ttk.Frame(topo)
        self.quadro_fontes.pack(side="right")
        self._montar_fontes()
        centro = None if self.local["lat"] is None else (self.local["lat"], self.local["lon"])
        self.mapa = mapa.MapaWidget(lado, t, largura=ppx(680), altura=ppx(500), centro=centro,
                                    ao_marcar=self._marcado_no_mapa, baixador=self.baixador,
                                    fonte=self.var_fonte.get())
        self.mapa.pack(fill="both", expand=True)
        if centro:
            self.mapa.marcar(*centro)
        self._ler_coord()
        return self.e_nome

    # ---------------- fonte do mapa ----------------
    def _montar_fontes(self):
        for chave in mapa.fontes_disponiveis():
            ttk.Radiobutton(self.quadro_fontes, text=mapa.FONTES[chave]["rotulo"], value=chave,
                            variable=self.var_fonte, command=self._escolher_fonte
                            ).pack(side="left", padx=(8, 0))

    def _escolher_fonte(self):
        self.mapa.trocar_fonte(self.var_fonte.get())
        mapa.gravar_config({"fonte": self.var_fonte.get()})

    # ---------------- coordenada ----------------
    def _ponto(self):
        return mapa.ler_coordenada(self.var_coord.get())

    def _ler_coord(self, centralizar=False):
        texto = self.var_coord.get().strip()
        ponto = mapa.ler_coordenada(texto)
        if ponto:
            self.lbl_coord.configure(text=mapa.formatar_dms(*ponto))
            if hasattr(self, "mapa"):
                self.mapa.marcar(ponto[0], ponto[1], centralizar=centralizar
                                 or self.mapa.marcador is None)
        else:
            self.lbl_coord.configure(text="Coordenada não reconhecida." if texto else
                                     "Sem coordenada: clique no mapa ou cole aqui.")
        estado = "normal" if ponto else "disabled"
        for botao in ("bt_maps", "bt_earth", "bt_endereco"):
            if hasattr(self, botao):
                getattr(self, botao).configure(state=estado)
        return ponto

    def _marcado_no_mapa(self, lat, lon):
        self.var_coord.set(mapa.formatar_coordenada(lat, lon))

    def _limpar(self):
        self.var_coord.set("")
        self.mapa.marcar(None, None)

    # ---------------- google ----------------
    def _abrir(self, gerar_link):
        ponto = self._ponto()
        if not ponto:
            return
        import webbrowser
        webbrowser.open(gerar_link(*ponto))

    # ---------------- busca de endereco ----------------
    def _buscar(self):
        texto = self.e_endereco.get().strip()
        cidade = self.e_cidade.get().strip()
        if not texto:
            self.lbl_status.configure(text="Digite o endereço para procurar.")
            return
        consulta = texto if (not cidade or cidade.lower() in texto.lower()) \
            else "%s, %s" % (texto, cidade)
        self.lbl_status.configure(text="Procurando \"%s\"..." % consulta)
        em_segundo_plano(self, lambda: mapa.buscar_endereco(consulta), self._busca_pronta)

    def _busca_pronta(self, resultados, erro):
        self.lista_busca.grid_forget()
        if erro:
            self.lbl_status.configure(text="Não consegui procurar (sem internet?). "
                                           "Cole a coordenada ou clique no mapa.")
            return
        self._resultados_busca = resultados or []
        if not self._resultados_busca:
            self.lbl_status.configure(text="Nenhum lugar encontrado com esse endereço.")
            return
        _, lat, lon = self._resultados_busca[0]
        self.mapa.marcar(lat, lon, centralizar=True, avisar=True)
        if len(self._resultados_busca) > 1:
            self.lista_busca.delete(0, "end")
            for descricao, _, _ in self._resultados_busca:
                self.lista_busca.insert("end", descricao)
            self.lista_busca.grid(row=self._linha_lista, column=0, sticky="we", pady=(4, 0))
            self.lista_busca.selection_set(0)
            self.lbl_status.configure(text="%d lugares encontrados - escolha na lista. "
                                           "Confira o ponto no mapa." % len(self._resultados_busca))
        else:
            self.lbl_status.configure(text="Achei. Confira o ponto no mapa (clique pra ajustar).")

    def _escolher_busca(self, _evento=None):
        escolha = self.lista_busca.curselection()
        if escolha and escolha[0] < len(self._resultados_busca):
            _, lat, lon = self._resultados_busca[escolha[0]]
            self.mapa.marcar(lat, lon, centralizar=True, avisar=True)

    def _endereco_do_ponto(self):
        ponto = self._ponto()
        if not ponto:
            return
        self.lbl_status.configure(text="Buscando o endereço do ponto...")

        def pronto(resultado, erro):
            if erro or not resultado:
                self.lbl_status.configure(text="Não consegui achar o endereço (sem internet?).")
                return
            endereco, cidade = resultado
            if endereco:
                self.e_endereco.delete(0, "end")
                self.e_endereco.insert(0, endereco)
            if cidade:
                self.e_cidade.delete(0, "end")
                self.e_cidade.insert(0, cidade)
            self.lbl_status.configure(text="Endereço preenchido. Confira o número.")
        em_segundo_plano(self, lambda: mapa.endereco_do_ponto(*ponto), pronto)

    # ---------------- ok ----------------
    def validate(self):
        texto = self.var_coord.get().strip()
        if texto and not self._ponto():
            messagebox.showwarning("Coordenada", "Não entendi a coordenada.\n\nExemplos que "
                                   "funcionam:\n-23.550520, -46.633308\n"
                                   "23°33'01.9\"S 46°38'00.0\"W\nou o link do Google Maps.",
                                   parent=self)
            return False
        return True

    def apply(self):
        rotulo_para_tipo = {r: k for k, r in mapa.TIPOS_LOCAL}
        ponto = self._ponto()
        self.resultado = mapa.normalizar_local({
            "tipo": rotulo_para_tipo.get(self.var_tipo.get(), ""),
            "nome": self.e_nome.get(),
            "endereco": self.e_endereco.get(),
            "cidade": self.e_cidade.get(),
            "lat": ponto[0] if ponto else None,
            "lon": ponto[1] if ponto else None,
            "obs": self.local["obs"],      # B0.88: editada pela tela inicial / celular
            "poste": self.local["poste"],  # B1.8: some sozinho se o tipo deixar de ir em poste
        })


class DialogFormato(DialogoBase):
    """Escolhe o formato antes de salvar."""

    def __init__(self, parent, formatos, titulo="Escolher formato"):
        self.formatos = formatos
        self.resultado = None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text="Formato do arquivo:").pack(anchor="w", pady=(0, 4))
        self.var = tk.StringVar(value=self.formatos[0][0])
        for chave, descricao in self.formatos:
            ttk.Radiobutton(master, text=descricao, value=chave,
                            variable=self.var).pack(anchor="w")

    def apply(self):
        self.resultado = self.var.get()


class DialogRastreio(DialogoBase):
    """Mostra por onde o sinal passa a partir de uma porta, com a perda
    acumulada e a potencia estimada em cada ponta."""

    def __init__(self, parent, rede, chave, ao_destacar=None):
        self.rede = rede
        self.chave = chave
        self.ao_destacar = ao_destacar
        self.arvore = None
        super().__init__(parent, "Rastrear caminho da fibra")

    def body(self, master):
        t = TEMA
        ttk.Label(master, text=self.rede.nome_porta(*self.chave),
                  font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=4,
                                                           sticky="w", pady=(0, 6))
        ttk.Label(master, text="Potência de saída (dBm):").grid(row=1, column=0, sticky="w")
        self.e_potencia = ttk.Entry(master, width=8)
        # usa a potencia da propria porta da OLT, se tiver; senao 5 dBm
        pot = self.rede.potencia_da_porta(*self.chave)
        self.e_potencia.insert(0, "%.1f" % (pot if pot is not None else 5.0))
        self.e_potencia.grid(row=1, column=1, sticky="w")
        ttk.Button(master, text="Recalcular",
                   command=self._calcular).grid(row=1, column=2, sticky="w", padx=4)
        ttk.Button(master, text="Destacar no diagrama",
                   command=self._destacar).grid(row=1, column=3, sticky="e")

        # B0.54: lista em degraus (antes era texto ASCII com "|-")
        self.tela = tk.Canvas(master, width=ppx(720), height=ppx(430), bg=t["ui_profundo"],
                              highlightthickness=1, highlightbackground=t["ui_borda"],
                              borderwidth=0)
        self.tela.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=(8, 0))
        barra = ttk.Scrollbar(master, orient="vertical", command=self.tela.yview)
        barra.grid(row=2, column=4, sticky="ns", pady=(8, 0))
        self.tela.configure(yscrollcommand=barra.set)
        self.tela.bind("<Configure>", lambda _: self._desenhar())
        self.tela.bind("<MouseWheel>",
                       lambda ev: self.tela.yview_scroll(-1 if ev.delta > 0 else 1, "units"))

        self.resumo = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(760))
        self.resumo.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self._calcular()
        return self.e_potencia

    def _potencia_informada(self):
        texto = (self.e_potencia.get().strip().replace("\u2212", "-").replace(",", ".")
                 .replace("+", ""))
        texto = re.sub(r"\s*dbm\s*$", "", texto, flags=re.IGNORECASE)
        try:
            valor = float(texto)
        except ValueError:
            return None
        # float() aceita "nan" e "inf"; e fora de -40..+30 e erro de digitacao
        return valor if -40.0 <= valor <= 30.0 else None

    @staticmethod
    def _num(v):
        return ("%.2f" % v).replace(".", ",")

    def _cor_nivel(self, dbm):
        return {"ok": TEMA["ui_ok"], "alerta": TEMA["ui_aviso"],
                "critico": TEMA["ui_erro"]}.get(classificar_potencia(dbm), TEMA["ui_texto"])

    def _via(self, no):
        via = {"inicio": "início", "fusao": "fusão", "splitter": "splitter",
               "dio": "conector do DIO", "cabo": "pelo cabo"}.get(no["via"], no["via"])
        if no["rotulo"]:
            via = no["rotulo"] if no["via"] == "dio" else via + " " + no["rotulo"]
        if no["perda"]:
            via += "  ·  -%s dB" % self._num(no["perda"])
        return via

    def _desenhar(self):
        """Degraus: bolinha por ponta, trilho fino ligando ao anterior, perda
        do trecho em cinza e a potencia na direita em fonte tabular."""
        c, t = self.tela, TEMA
        c.delete("all")
        if not self.arvore:
            return
        mostrar = self._potencia_informada() is not None
        largura = max(c.winfo_width(), ppx(520))
        fonte, fraca, tabular = ("Segoe UI", 10), ("Segoe UI", 9), ("Consolas", 10)
        passo, recuo, x0 = ppx(44), ppx(18), ppx(22)
        y = [ppx(14)]

        def direita(no):
            if mostrar and no["potencia"] is not None:
                return "%s dBm" % self._num(no["potencia"]), self._cor_nivel(no["potencia"])
            return "-%s dB" % self._num(no["perda_acum"]), t["ui_texto_fraco"]

        def desenhar(no, nivel, pai):
            x = x0 + min(nivel, 12) * recuo
            yc = y[0] + ppx(9)
            if pai is not None:
                px, py = pai
                if x == px:
                    c.create_line(px, py + ppx(6), px, yc - ppx(6), fill=t["ui_trilho"], width=1)
                else:   # ramo (splitter/duplex): desce e vira pro lado
                    c.create_line(px, py + ppx(6), px, yc, x - ppx(6), yc, fill=t["ui_trilho"], width=1)
            destaque = pai is None or not no["filhos"]
            cor = t["ui_texto"] if destaque else t["ui_texto_fraco"]
            c.create_oval(x - ppx(4), yc - ppx(4), x + ppx(4), yc + ppx(4), outline=cor, width=1.5,
                          fill=cor if destaque else t["ui_profundo"])
            c.create_text(x + ppx(14), yc, text=no["nome"], anchor="w", fill=t["ui_texto"],
                          font=("Segoe UI Semibold", 10) if pai is None else fonte)
            c.create_text(x + ppx(14), yc + ppx(18), text=self._via(no), anchor="w",
                          fill=t["ui_texto_fraco"], font=fraca)
            valor, cor_v = direita(no)
            c.create_text(largura - ppx(16), yc, text=valor, anchor="e", fill=cor_v, font=tabular)
            y[0] += passo
            if no["truncado"]:
                c.create_text(x + ppx(14) + recuo, y[0], anchor="w", fill=t["ui_aviso"], font=fraca,
                              text="rastreio interrompido: caminho muito longo")
                y[0] += ppx(24)
            # caminho reto fica na mesma coluna; so recua quando abre em ramos
            prox = nivel if len(no["filhos"]) == 1 else nivel + 1
            for filho in no["filhos"]:
                desenhar(filho, prox, (x, yc))

        desenhar(self.arvore, 0, None)

        # pontas finais, da pior pra melhor
        pontas = sorted(pontas_finais(self.arvore), key=lambda n: -n["perda_acum"])
        y[0] += ppx(6)
        c.create_line(ppx(16), y[0], largura - ppx(16), y[0], fill=t["ui_borda"])
        y[0] += ppx(18)
        c.create_text(ppx(16), y[0], anchor="w", fill=t["ui_texto_fraco"],
                      font=("Segoe UI", 8, "bold"), text="PONTAS FINAIS · %d" % len(pontas))
        y[0] += ppx(22)
        for ponta in pontas:
            c.create_text(ppx(16), y[0], anchor="w", fill=t["ui_texto"], font=fonte, text=ponta["nome"])
            valor, cor_v = direita(ponta)
            c.create_text(largura - ppx(16), y[0], anchor="e", fill=cor_v, font=tabular, text=valor)
            y[0] += ppx(24)
        c.configure(scrollregion=(0, 0, largura, y[0] + ppx(8)))

    def _calcular(self):
        potencia = self._potencia_informada()
        self.arvore = rastrear_caminho(self.rede, self.chave, potencia)
        pontas = pontas_finais(self.arvore)
        self._desenhar()

        pior = max((p["perda_acum"] for p in pontas), default=0.0)
        aviso = ("Cabo ligado a outro local: entra a metragem da rota (%.2f dB/km). Cabo só "
                 "deste local: sem metragem. Perdas usadas: fusão %%.1f dB, splitter %%s; "
                 "desbalanceado (S1/S2) %%s." % PERDA_CABO_DB_KM
                 % (PERDA_FUSAO_DB,
                    ", ".join("%s=%.1f" % (k, v) for k, v in PERDA_SPLITTER_DB.items()),
                    ", ".join("%s=%.1f/%.1f" % (k.split(" ")[1], a, b)
                              for k, (a, b) in PERDA_SPLITTER_DESBAL_DB.items())))
        self.resumo.config(text="%s | pior perda: %.2f dB\n%s"
                           % (quantos(len(pontas), "ponta final", "pontas finais"), pior, aviso))

    def _destacar(self):
        if self.ao_destacar and self.arvore:
            try:
                self.ao_destacar(fusoes_do_rastreio(self.arvore), self.arvore)
            except TypeError:                       # quem so quer as fusoes
                self.ao_destacar(fusoes_do_rastreio(self.arvore))

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 0, 12, 0))
        ttk.Button(caixa, text="Fechar", command=self.ok).pack(side="right", padx=4)
        ttk.Button(caixa, text="Copiar texto", command=self._copiar).pack(side="right", padx=4)
        caixa.pack(fill="x", pady=6)
        self.bind("<Escape>", lambda _: self.ok())

    def _copiar(self):
        try:
            self.clipboard_clear()
            if not self.arvore:
                return
            linhas = rastreio_em_texto(self.arvore,
                                       mostrar_potencia=self._potencia_informada() is not None)
            self.clipboard_append("\n".join(linhas))
            messagebox.showinfo("Copiado", "Caminho copiado para a área de transferência.")
        except tk.TclError:
            pass


def aviso_de_vazio(tabela, texto):
    """B0.56: frase no meio de uma tabela vazia (em vez de um quadro em branco).
    texto vazio esconde o aviso."""
    aviso = getattr(tabela, "_aviso_vazio", None)
    if aviso is None:
        try:
            fundo = ttk.Style().lookup("Treeview", "fieldbackground") or TEMA["ui_profundo"]
        except tk.TclError:
            fundo = TEMA["ui_profundo"]
        aviso = tk.Label(tabela.master, text="", bg=fundo,
                         fg=TEMA["ui_texto_fraco"], font=("Segoe UI", 10),
                         wraplength=ppx(420), justify="center")
        tabela._aviso_vazio = aviso
    if texto:
        aviso.configure(text=texto)
        aviso.place(in_=tabela, relx=0.5, rely=0.45, anchor="center")
        aviso.lift()
    else:
        aviso.place_forget()


class DialogBusca(tk.Toplevel):
    """Busca por equipamento, modulo, rotulo de fusao (nome do cliente) ou
    numero de porta - e leva o diagrama ate o achado (v2.2).
    Fica aberta enquanto voce navega pelos resultados."""

    TIPOS = {"equipamento": ("Equipamento", "box"), "modulo": ("Módulo", "layers"),
             "fusao": ("Fusão", "cable"), "porta": ("Porta", "locate-fixed")}

    def __init__(self, parent, rede, ao_escolher):
        super().__init__(parent)
        self.rede = rede
        self.ao_escolher = ao_escolher
        self.achados = []
        self.title("Buscar na rede")
        self.geometry("%dx%d" % (ppx(760), ppx(440)))
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(parent)

        topo = ttk.Frame(self, padding=8)
        topo.pack(fill="x")
        ttk.Label(topo, text="Procurar:").pack(side="left")
        self.e_termo = ttk.Entry(topo, width=40)
        self.e_termo.pack(side="left", padx=6)
        self.e_termo.bind("<KeyRelease>", lambda _: self._procurar())
        self.e_termo.bind("<Return>", lambda _: self._abrir_primeiro())
        self.e_termo.bind("<Down>", lambda _: self.lista.focus_set())
        ttk.Button(topo, text="Buscar", command=self._procurar).pack(side="left")
        ttk.Button(topo, text="Fechar", command=self.destroy).pack(side="right")

        ttk.Label(self, text="Digite parte do nome do equipamento, do módulo, do rótulo "
                             "da fusão (nome do cliente) ou o número da porta. "
                             "Clique num resultado pra ir até ele no diagrama.",
                  style="Fraco.TLabel", wraplength=ppx(700)).pack(anchor="w", padx=12)

        quadro = ttk.Frame(self, padding=8)
        quadro.pack(fill="both", expand=True)
        self.lista = ttk.Treeview(quadro, columns=("item", "detalhe"),
                                  show=("tree", "headings"), height=14)
        self.lista.heading("#0", text="Tipo")
        self.lista.heading("item", text="Item")
        self.lista.heading("detalhe", text="Detalhe")
        self.lista.column("#0", width=ppx(122), stretch=False)
        self.lista.column("item", width=ppx(250))
        self.lista.column("detalhe", width=ppx(350))
        self.lista.pack(side="left", fill="both", expand=True)
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        barra.pack(side="right", fill="y")
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.bind("<<TreeviewSelect>>", lambda _: self._abrir_selecionado())
        self.lista.bind("<Return>", lambda _: self._abrir_selecionado())

        self.status = ttk.Label(self, text="", style="Fraco.TLabel",
                                padding=(12, 0, 12, 10))
        self.status.pack(anchor="w")
        self.e_termo.focus_set()
        self.bind("<Escape>", lambda _: self.destroy())
        aviso_de_vazio(self.lista, "Digite acima o que procura: nome do equipamento, "
                                   "do cliente ou o número da porta.")

    def _procurar(self):
        termo = self.e_termo.get()
        self.achados = buscar(self.rede, termo)
        self.lista.delete(*self.lista.get_children())
        for i, achado in enumerate(self.achados):
            tipo, glifo = self.TIPOS[achado["tipo"]]
            self.lista.insert("", "end", iid=str(i),
                              image=nix_ui.icone(glifo, "fraco", 14), text=tipo,
                              values=(achado["titulo"], achado["detalhe"]))
        if not termo.strip():
            aviso_de_vazio(self.lista, "Digite acima o que procura: nome do equipamento, "
                                       "do cliente ou o número da porta.")
        elif not self.achados:
            aviso_de_vazio(self.lista, "Nada encontrado para '%s'.\nConfira a grafia ou "
                                       "tente só uma parte do nome." % termo.strip())
        else:
            aviso_de_vazio(self.lista, "")
        if not termo.strip():
            self.status.config(text="")
        else:
            self.status.config(text="%s para '%s'."
                               % (quantos(len(self.achados), "resultado"), termo.strip()))

    def _abrir_selecionado(self):
        selecao = self.lista.selection()
        if not selecao:
            return
        indice = int(selecao[0])
        if 0 <= indice < len(self.achados):
            self.ao_escolher(self.achados[indice])

    def _abrir_primeiro(self):
        if self.achados:
            self.lista.selection_set("0")
            self.ao_escolher(self.achados[0])


# ============================================================================
#  IMAGENS DOS EQUIPAMENTOS (B0.86)
# ============================================================================

LADO_MINIATURA = 320               # px do lado maior da miniatura (PNG)
TAMANHO_MAX_IMAGEM = 15 * 1024 * 1024

# O Tk nao le JPG: a miniatura da foto e feita pelo System.Drawing do Windows
# (ja vem com o Windows). Gira conforme o EXIF, como a foto aparece no celular.
_PS_MINIATURA = r"""
param([string]$Entrada, [string]$Saida, [int]$Lado)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($Entrada)
try {
  if ($img.PropertyIdList -contains 274) {
    switch ($img.GetPropertyItem(274).Value[0]) {
      3 { $img.RotateFlip('Rotate180FlipNone') }
      6 { $img.RotateFlip('Rotate90FlipNone') }
      8 { $img.RotateFlip('Rotate270FlipNone') }
    }
  }
  $f = [Math]::Min(1.0, $Lado / [Math]::Max($img.Width, $img.Height))
  $w = [Math]::Max(1, [int]($img.Width * $f))
  $h = [Math]::Max(1, [int]($img.Height * $f))
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.InterpolationMode = 'HighQualityBicubic'
  $g.DrawImage($img, 0, 0, $w, $h)
  $bmp.Save($Saida, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
} finally { $img.Dispose() }
"""


def miniatura_jpg(bruto, lado=LADO_MINIATURA):
    """PNG pequeno de uma foto JPG, ou None (fora do Windows / foto com defeito).
    Roda fora da thread da interface (leva ~1 s)."""
    if os.name != "nt":
        return None
    import shutil
    import subprocess
    import tempfile
    pasta = tempfile.mkdtemp(prefix="waspfiber_mini_")
    try:
        entrada, saida, script = (os.path.join(pasta, n) for n in ("foto.jpg", "mini.png", "mini.ps1"))
        with open(entrada, "wb") as fp:
            fp.write(bruto)
        with open(script, "w", encoding="utf-8-sig") as fp:
            fp.write(_PS_MINIATURA)
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", script, "-Entrada", entrada, "-Saida", saida, "-Lado", str(lado)],
                       timeout=60, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        if os.path.isfile(saida):
            with open(saida, "rb") as fp:
                mini = fp.read()
            return mini if nuvem.tipo_da_imagem(mini) == "png" else None
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    return None


def miniatura_png(bruto, mestre, lado=LADO_MINIATURA):
    """PNG pequeno de um PNG (pelo proprio Tk; thread da interface)."""
    import base64
    foto = tk.PhotoImage(data=bruto, format="png", master=mestre)
    fator = max(1, -(-max(foto.width(), foto.height()) // lado))
    if fator > 1:
        foto = foto.subsample(fator)
    # PhotoImage.data() so existe no Python 3.13+: o comando Tcl funciona em todos
    dados = foto.tk.call(foto.name, "data", "-format", "png")
    return dados if isinstance(dados, bytes) else base64.b64decode(dados)


def foto_que_cabe(bruto, mestre, largura, altura):
    """PhotoImage do PNG reduzido pra caber em largura x altura."""
    foto = tk.PhotoImage(data=bruto, format="png", master=mestre)
    fator = max(1, -(-foto.width() // largura), -(-foto.height() // altura))
    return foto.subsample(fator) if fator > 1 else foto


def bytes_da_imagem(conexao, iid):
    """Copia do computador ou baixa do servidor (fora da thread da interface)."""
    caminho = nuvem.caminho_local_imagem(iid)
    if caminho and os.path.isfile(caminho):
        with open(caminho, "rb") as fp:
            return fp.read()
    if conexao is None:
        raise nuvem.ErroServidor("Sem conexão com o servidor.", sem_conexao=True)
    return conexao.baixar_imagem(iid)


class DialogImagens(tk.Toplevel):
    """Fotos do local - POP / CEO / CTO (B0.87: pela tela inicial, fora do
    diagrama): miniaturas, anexar, abrir no visualizador do Windows, salvar
    uma copia e remover. Cada mudanca ja vai direto pro servidor."""

    COLUNAS = 3

    def __init__(self, tela, item):
        app = tela.app
        super().__init__(app)
        self.tela, self.app = tela, app
        self.cidade_id, self.did = tela.cidade["id"], item["id"]
        self.titulo = "%s %s" % (mapa.ROTULO_TIPO_LOCAL.get(item.get("tipo"), item.get("tipo") or ""),
                                 item.get("titulo") or "")
        self.imagens = list(item.get("imagens") or [])
        self._fotos = {}          # id da miniatura -> PhotoImage (o Tk precisa da referencia)
        self._quadros = {}
        self._sel = None
        self._ocupado = False
        t = TEMA
        self.title("Fotos - %s" % self.titulo.strip())
        self.configure(bg=t["ui_fundo"])
        self.transient(app)
        nix_ui.barra_de_titulo_escura(self)
        self.geometry("%dx%d" % (ppx(660), ppx(540)))
        self.minsize(ppx(460), ppx(360))

        topo = tk.Frame(self, bg=t["ui_fundo"])
        topo.pack(fill="x", padx=16, pady=(14, 8))
        textos = tk.Frame(topo, bg=t["ui_fundo"])
        textos.pack(side="left", fill="x", expand=True)
        tk.Label(textos, text=self.titulo.strip(), bg=t["ui_fundo"], fg=t["ui_texto"],
                 anchor="w", font=(app.fonte_ui, 12)).pack(fill="x")
        self.lbl_info = tk.Label(textos, text="", bg=t["ui_fundo"], fg=t["ui_texto_fraco"],
                                 anchor="w", font=(app.fonte_ui, 8))
        self.lbl_info.pack(fill="x")
        self.bt_anexar = nix_ui.BotaoIcone(topo, t, "image-plus", texto="Anexar foto",
                                           variante="acento", comando=self.anexar)
        self.bt_anexar.pack(side="right")

        quadro = tk.Frame(self, bg=t["ui_fundo"])
        quadro.pack(fill="both", expand=True, padx=(10, 4))
        barra = ttk.Scrollbar(quadro, orient="vertical")
        self.tela_rolagem = tk.Canvas(quadro, bg=t["ui_fundo"], highlightthickness=0, bd=0,
                                      yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.tela_rolagem.yview)
        self.tela_rolagem.pack(side="left", fill="both", expand=True)
        self.grade = tk.Frame(self.tela_rolagem, bg=t["ui_fundo"])
        janela = self.tela_rolagem.create_window(0, 0, window=self.grade, anchor="nw")
        self.grade.bind("<Configure>", lambda _e: self.tela_rolagem.configure(
            scrollregion=self.tela_rolagem.bbox("all")))
        self.tela_rolagem.bind("<Configure>",
                               lambda e: self.tela_rolagem.itemconfigure(janela, width=e.width))
        self.tela_rolagem.bind("<MouseWheel>", self._rolar)

        rodape = ttk.Frame(self, padding=(14, 8, 14, 14))
        rodape.pack(fill="x")
        self.lbl_status = ttk.Label(rodape, text="", style="Fraco.TLabel")
        self.lbl_status.pack(side="left", fill="x", expand=True)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.bt_remover = ttk.Button(rodape, text="Remover", command=self.remover)
        self.bt_remover.pack(side="right", padx=(0, 6))
        self.bt_salvar = ttk.Button(rodape, text="Salvar uma cópia...", command=self.salvar_copia)
        self.bt_salvar.pack(side="right", padx=(0, 6))
        self.bt_abrir = ttk.Button(rodape, text="Abrir", style="Acento.TButton", command=self.abrir)
        self.bt_abrir.pack(side="right", padx=(0, 6))
        self.bind("<Escape>", lambda _e: self.destroy())
        # "break": sem ele o Delete seguia pro bind_all e apagava o equipamento
        self.bind("<Delete>", lambda _e: (self.remover(), "break")[1])
        self.bind("<Return>", lambda _e: self.abrir())
        self.atualizar()

    # ---------------- lista ----------------
    def _rolar(self, evento):
        if self.tela_rolagem.yview() != (0.0, 1.0):
            self.tela_rolagem.yview_scroll(-1 if evento.delta > 0 else 1, "units")

    def atualizar(self):
        t = TEMA
        ids = [i["id"] for i in self.imagens]
        self.lbl_info.configure(text=(quantos(len(ids), "foto", "fotos")
                                      + "   ·   duplo clique abre a foto") if ids else
                                "Fotos da caixa, do poste, da etiqueta ou do lugar (JPG ou PNG)")
        for filho in self.grade.winfo_children():
            filho.destroy()
        self._quadros = {}
        if not ids:
            vazio = tk.Frame(self.grade, bg=t["ui_fundo"])
            vazio.grid(row=0, column=0, columnspan=self.COLUNAS, pady=ppx(60))
            tk.Label(vazio, image=nix_ui.icone("image", "fraco"), bg=t["ui_fundo"]).pack()
            tk.Label(vazio, text="Nenhuma foto deste local.", bg=t["ui_fundo"],
                     fg=t["ui_texto"], font=(self.app.fonte_ui, 10)).pack(pady=(8, 2))
            tk.Label(vazio, text="Clique em Anexar foto para escolher fotos do computador.",
                     bg=t["ui_fundo"], fg=t["ui_texto_fraco"],
                     font=(self.app.fonte_ui, 8)).pack()
        for i, info in enumerate(self.imagens):
            self._montar_quadro(i, info)
        for coluna in range(self.COLUNAS):
            self.grade.columnconfigure(coluna, weight=1, uniform="col")
        if self._sel not in ids:
            self._sel = None
        self._marcar()

    def _montar_quadro(self, i, info):
        t = TEMA
        quadro = tk.Frame(self.grade, bg=t["ui_painel"], highlightthickness=2,
                          highlightbackground=t["ui_painel"], cursor="hand2")
        quadro.grid(row=i // self.COLUNAS, column=i % self.COLUNAS, padx=6, pady=6, sticky="nsew")
        caixa = tk.Frame(quadro, bg=t.get("ui_profundo", t["ui_fundo"]),
                         width=ppx(180), height=ppx(135))
        caixa.pack_propagate(False)
        caixa.pack(padx=6, pady=(6, 4))
        foto = tk.Label(caixa, bg=caixa.cget("bg"), fg=t["ui_texto_fraco"], compound="top",
                        image=nix_ui.icone("image", "fraco"), text="carregando...",
                        font=(self.app.fonte_ui, 8))
        foto.pack(expand=True)
        nome = info.get("nome") or "foto"
        tk.Label(quadro, text=nome if len(nome) <= 26 else nome[:24] + "...", bg=t["ui_painel"],
                 fg=t["ui_texto"], anchor="w", font=(self.app.fonte_ui, 9)).pack(fill="x", padx=8)
        detalhe = "   ·   ".join(x for x in (str(info.get("quando") or "")[:16],
                                             str(info.get("por") or "")) if x)
        tk.Label(quadro, text=detalhe, bg=t["ui_painel"], fg=t["ui_texto_fraco"], anchor="w",
                 font=(self.app.fonte_ui, 8)).pack(fill="x", padx=8, pady=(0, 6))
        iid = info["id"]
        for parte in [quadro, caixa, foto] + list(quadro.pack_slaves()):
            parte.bind("<Button-1>", lambda _e, x=iid: self._escolher(x))
            parte.bind("<Double-Button-1>", lambda _e, x=iid: (self._escolher(x), self.abrir()))
            parte.bind("<MouseWheel>", self._rolar)
        self._quadros[iid] = quadro
        carregar_miniatura(self, self.app.conexao, info, foto, self._fotos, ppx(180), ppx(135))

    def _escolher(self, iid):
        self._sel = iid
        self._marcar()

    def _marcar(self):
        t = TEMA
        for iid, quadro in self._quadros.items():
            try:
                quadro.configure(highlightbackground=t["ui_acento"] if iid == self._sel
                                 else t["ui_painel"])
            except tk.TclError:
                pass
        estado = "normal" if self._sel and not self._ocupado else "disabled"
        for botao in (self.bt_abrir, self.bt_salvar, self.bt_remover):
            botao.configure(state=estado)

    def _info(self):
        return next((i for i in self.imagens if i["id"] == self._sel), None)

    def _mudou(self, imagens):
        self.imagens = list(imagens)
        self.tela.imagens_mudaram(self.did, self.imagens)
        if self.winfo_exists():
            self.atualizar()

    # ---------------- acoes ----------------
    def anexar(self):
        if self._ocupado:
            return
        lidos = ler_fotos_escolhidas(self, "Anexar foto ao local")
        if not lidos:
            return
        conexao = self.app.conexao
        if conexao is None:
            messagebox.showwarning("Anexar foto", "Entre no servidor para anexar fotos.", parent=self)
            return
        self._ocupado = True
        self._marcar()
        self.lbl_status.configure(text="Enviando %s..." % quantos(len(lidos), "foto", "fotos"))
        cid, did = self.cidade_id, self.did

        def trabalho():
            imagens = None
            for nome, bruto, tipo, mini in lidos:
                if mini is None and tipo == "jpg":
                    mini = miniatura_jpg(bruto)
                for dados in [bruto] + ([mini] if mini else []):
                    conexao.enviar_imagem(dados)
                    nuvem.guardar_imagem_local(dados)
                imagens = conexao.anexar_imagem_local(cid, did, {
                    "id": nuvem.id_da_imagem(bruto),
                    "mini": nuvem.id_da_imagem(mini) if mini else "",
                    "nome": nome, "quando": time.strftime("%Y-%m-%d %H:%M")})
            return imagens

        def pronto(imagens, erro):
            self._ocupado = False
            if not self.winfo_exists():
                if imagens is not None:
                    self.tela.imagens_mudaram(did, imagens)
                return
            self.lbl_status.configure(text="")
            if erro is not None:
                self._marcar()
                messagebox.showerror("Anexar foto", "Não deu para anexar:\n%s" % erro, parent=self)
                return
            self._sel = imagens[-1]["id"] if imagens else None
            self.lbl_status.configure(text="Anexada. Já está no servidor para todos verem.")
            self._mudou(imagens or [])

        em_segundo_plano(self, trabalho, pronto)

    def _com_bytes(self, ao_ter):
        """Pega os bytes da foto escolhida (fora da interface) e chama ao_ter(info, bytes)."""
        info = self._info()
        if info is None:
            return
        self.lbl_status.configure(text="Baixando a foto...")
        conexao = self.app.conexao

        def pronto(bruto, erro):
            self.lbl_status.configure(text="")
            if erro is not None:
                messagebox.showerror("Foto", "Não deu para pegar a foto:\n%s" % erro, parent=self)
                return
            ao_ter(info, bruto)

        em_segundo_plano(self, lambda: bytes_da_imagem(conexao, info["id"]), pronto)

    def abrir(self):
        self._com_bytes(lambda info, bruto: abrir_foto_no_windows(self, info["id"], bruto))

    def salvar_copia(self):
        info = self._info()
        if info is None:
            return
        ext = "." + info["id"].rsplit(".", 1)[-1]
        nome = info.get("nome") or ("foto" + ext)
        destino = filedialog.asksaveasfilename(
            parent=self, title="Salvar uma cópia da foto", initialfile=nome,
            defaultextension=ext, filetypes=[("Imagem", "*" + ext), ("Todos os arquivos", "*.*")])
        if not destino:
            return

        def gravar(_info, bruto):
            try:
                with open(destino, "wb") as fp:
                    fp.write(bruto)
                self.lbl_status.configure(text="Cópia salva em %s" % destino)
            except OSError as erro:
                messagebox.showerror("Foto", "Não deu para salvar:\n%s" % erro, parent=self)
        self._com_bytes(gravar)

    def remover(self):
        info = self._info()
        if info is None or self._ocupado:
            return
        if not messagebox.askyesno("Remover foto", "Remover \"%s\" de %s?\n\nTodos deixam de ver "
                                   "esta foto." % (info.get("nome") or "foto", self.titulo.strip()),
                                   parent=self):
            return
        conexao = self.app.conexao
        if conexao is None:
            return
        self._ocupado = True
        self._marcar()

        def pronto(imagens, erro):
            self._ocupado = False
            if erro is not None:
                self._marcar()
                messagebox.showerror("Remover foto", "Não deu para remover:\n%s" % erro, parent=self)
                return
            self._sel = None
            self.lbl_status.configure(text="Foto removida.")
            self._mudou(imagens)

        cid, did = self.cidade_id, self.did
        em_segundo_plano(self, lambda: conexao.remover_imagem_local(cid, did, info["id"]), pronto)


def distancia_texto(pontos):
    metros = distancia_rota(pontos)
    return ("%.2f km" % (metros / 1000)) if metros >= 1000 else "%.0f m" % metros


class JanelaProgresso(tk.Toplevel):
    """Barra de progresso com Cancelar (importar KML: um pedido por item)."""

    def __init__(self, pai, titulo, total):
        super().__init__(pai)
        self.title(titulo)
        self.transient(pai)
        self.resizable(False, False)
        self.configure(bg=TEMA["ui_fundo"])
        nix_ui.barra_de_titulo_escura(self)
        self.total, self.cancelado = max(1, total), False
        quadro = ttk.Frame(self, padding=18)
        quadro.pack(fill="both", expand=True)
        self.rotulo = ttk.Label(quadro, text="Preparando...", width=52)
        self.rotulo.pack(anchor="w")
        self.barra = ttk.Progressbar(quadro, maximum=self.total, length=ppx(380))
        self.barra.pack(fill="x", pady=(8, 10))
        ttk.Button(quadro, text="Cancelar", command=self._cancelar).pack(anchor="e")
        self.protocol("WM_DELETE_WINDOW", self._cancelar)
        self.update()

    def _cancelar(self):
        self.cancelado = True

    def passo(self, feitos, texto):
        self.barra["value"] = feitos
        self.rotulo.configure(text="%d de %d  ·  %s" % (feitos + 1, self.total, texto[:60]))
        self.update()

    def fechar(self):
        self.destroy()


class DialogImportarKml(DialogoBase):
    """B0.89: o que entra do KML/KMZ. Cada pasta do arquivo vira um tipo
    (ou 'pelo nome'); as linhas viram tracados da cidade."""
    OPCOES = [("AUTO", "Pelo nome (POP, CEO, CTO...)")] + \
        [(k, r) for k, r in mapa.TIPOS_LOCAL] + [("", "Não importar")]

    def __init__(self, parent, nome_arquivo, dados, usados):
        self.nome_arquivo, self.dados, self.usados = nome_arquivo, dados, usados
        self.grupos = kml.grupos(dados["pontos"])
        self.escolhas = {}
        for pasta, pontos, sugerido in self.grupos:
            tipos = {p["tipo"] for p in pontos if p["tipo"]}
            self.escolhas[pasta] = "AUTO" if len(tipos) > 1 else sugerido
        self.resultado = None
        super().__init__(parent, "Importar KML/KMZ")

    def _rotulo(self, valor):
        return dict(self.OPCOES)[valor]

    def body(self, master):
        d = self.dados
        resumo = "%s: %s e %s" % (self.nome_arquivo, quantos(len(d["pontos"]), "ponto"),
                                  quantos(len(d["linhas"]), "linha"))
        if d["poligonos"]:
            resumo += " (%s fora: o WaspFiber não usa áreas)" % quantos(d["poligonos"], "área")
        ttk.Label(master, text=resumo, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.tabela = None
        if self.grupos:
            ttk.Label(master, text="Cada pasta do arquivo entra como:", style="Fraco.TLabel").pack(
                anchor="w", pady=(10, 4))
            quadro = ttk.Frame(master)
            quadro.pack(fill="both", expand=True)
            self.tabela = ttk.Treeview(quadro, columns=("pasta", "qtd", "tipo"), show="headings",
                                       height=min(10, max(3, len(self.grupos))), selectmode="extended")
            for col, txt, larg in (("pasta", "Pasta", 260), ("qtd", "Pontos", 120), ("tipo", "Entra como", 200)):
                self.tabela.heading(col, text=txt)
                self.tabela.column(col, width=ppx(larg), anchor="w" if col != "qtd" else "e")
            for k, (pasta, pontos, _s) in enumerate(self.grupos):
                novos = len([p for p in pontos if (p["nome"] or "").strip().lower() not in self.usados])
                qtd = str(len(pontos)) if novos == len(pontos) else "%d (%d já existe%s)" % (len(pontos), len(pontos) - novos, "m" if len(pontos) - novos > 1 else "")
                self.tabela.insert("", "end", iid=str(k),
                                   values=(pasta or "(sem pasta)", qtd, self._rotulo(self.escolhas[pasta])))
            self.tabela.pack(side="left", fill="both", expand=True)
            rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.tabela.yview)
            rolagem.pack(side="right", fill="y")
            self.tabela.configure(yscrollcommand=rolagem.set)
            linha = ttk.Frame(master)
            linha.pack(fill="x", pady=(8, 0))
            ttk.Label(linha, text="Escolhidas entram como:").pack(side="left")
            self.var_tipo = tk.StringVar()
            self.combo = ttk.Combobox(linha, textvariable=self.var_tipo, state="readonly", width=30,
                                      values=[r for _, r in self.OPCOES])
            self.combo.pack(side="left", padx=(8, 0))
            self.combo.bind("<<ComboboxSelected>>", self._aplicar_tipo)
            self.tabela.bind("<<TreeviewSelect>>", self._mostrar_tipo)
            self.tabela.selection_set("0")
        self.var_tracados = tk.BooleanVar(value=bool(d["linhas"]))
        if d["linhas"]:
            ttk.Checkbutton(master, variable=self.var_tracados,
                            text="Importar as %s como traçados (aparecem no mapa)"
                                 % quantos(len(d["linhas"]), "linha")).pack(anchor="w", pady=(10, 0))
        self.var_pular = tk.BooleanVar(value=True)
        if self.grupos:
            ttk.Checkbutton(master, variable=self.var_pular,
                            text="Pular pontos com nome que já existe nesta cidade").pack(anchor="w", pady=(4, 0))
        ttk.Label(master, text="A descrição de cada ponto vira a observação do item. "
                               "Nada é apagado nem alterado no que já existe.",
                  style="Fraco.TLabel", wraplength=ppx(560), justify="left").pack(anchor="w", pady=(10, 0))
        return self.tabela

    def _selecionadas(self):
        return [self.grupos[int(i)][0] for i in self.tabela.selection()] if self.tabela else []

    def _mostrar_tipo(self, _e=None):
        sel = self._selecionadas()
        valores = {self.escolhas[p] for p in sel}
        self.var_tipo.set(self._rotulo(valores.pop()) if len(valores) == 1 else "")

    def _aplicar_tipo(self, _e=None):
        valor = {r: k for k, r in self.OPCOES}.get(self.var_tipo.get())
        if valor is None:
            return
        for iid in self.tabela.selection():
            pasta = self.grupos[int(iid)][0]
            self.escolhas[pasta] = valor
            self.tabela.set(iid, "tipo", self._rotulo(valor))

    def validate(self):
        if not any(self.escolhas.values()) and not self.var_tracados.get():
            messagebox.showwarning("Importar KML/KMZ", "Nada escolhido para importar.", parent=self)
            return False
        return True

    def apply(self):
        self.resultado = {"grupos": dict(self.escolhas), "tracados": bool(self.var_tracados.get()),
                          "pular": bool(self.var_pular.get())}


class DialogTracados(DialogoBase):
    """B0.89: os tracados da cidade - ver no mapa, renomear, excluir."""

    def __init__(self, parent, tela):
        self.tela = tela
        super().__init__(parent, "Traçados - %s" % tela.cidade["titulo"])

    def body(self, master):
        t = TEMA
        ttk.Label(master, text="Linhas importadas de KML/KMZ. Clique numa linha no mapa para ver o nome.",
                  style="Fraco.TLabel").pack(anchor="w", pady=(0, 6))
        self.lista = tk.Listbox(master, width=64, height=14, selectmode="extended",
                                bg=t["ui_campo"], fg=t["ui_texto"], highlightthickness=0,
                                selectbackground=t["ui_acento"], selectforeground=t["ui_acento_texto"],
                                activestyle="none", borderwidth=0)
        self.lista.pack(fill="both", expand=True)
        botoes = ttk.Frame(master)
        botoes.pack(fill="x", pady=(8, 0))
        ttk.Button(botoes, text="Ver no mapa", command=self._ver).pack(side="left")
        ttk.Button(botoes, text="Renomear", command=self._renomear).pack(side="left", padx=(6, 0))
        if self.tela._pode_excluir():
            ttk.Button(botoes, text="Excluir", command=self._excluir).pack(side="left", padx=(6, 0))
        self._encher()
        return self.lista

    def _encher(self):
        self.lista.delete(0, "end")
        for tr in self.tela.tracados:
            self.lista.insert("end", "%s   ·   %s%s" % (tr["nome"], distancia_texto(tr["pontos"]),
                                                       ("   ·   " + tr["pasta"]) if tr.get("pasta") else ""))

    def _escolhidos(self):
        return [self.tela.tracados[i] for i in self.lista.curselection()]

    def _ver(self):
        sel = self._escolhidos()
        if sel:
            pts = [p for tr in sel for p in tr["pontos"]]
            lats, lons = [p[0] for p in pts], [p[1] for p in pts]
            self.tela.mapa_cidade.mostrar_area([min(lats), min(lons), max(lats), max(lons)])

    def _renomear(self):
        sel = self._escolhidos()
        if len(sel) == 1 and self.tela.renomear_tracado(sel[0]):
            self._encher()

    def _excluir(self):
        if self.tela.excluir_tracados(self._escolhidos()):
            self._encher()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Fechar", width=12, command=self.cancel).pack(side="right", padx=4)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


def caixa_de_texto(pai, altura=6, largura=48):
    """Texto de varias linhas no tema (Enter pula linha, nao fecha o dialogo)."""
    t = TEMA
    caixa = tk.Text(pai, width=largura, height=altura, wrap="word", bd=0, undo=True,
                    bg=t["ui_painel"], fg=t["ui_texto"], insertbackground=t["ui_texto"],
                    highlightthickness=1, highlightbackground=t["ui_borda"],
                    highlightcolor=t["ui_acento"], font=("TkDefaultFont", 10), padx=6, pady=4)
    caixa.bind("<Return>", lambda _e: (caixa.insert("insert", "\n"), "break")[1])
    return caixa


class DialogObservacao(DialogoBase):
    """Observacao de um item do mapa (B0.88): POP, CEO, CTO, Reserva Tecnica, Falha."""

    def __init__(self, parent, item):
        self.item, self.resultado = item, None
        nome = "%s %s" % (mapa.ROTULO_TIPO_LOCAL.get(item.get("tipo"), item.get("tipo") or ""),
                          item.get("titulo") or "")
        super().__init__(parent, "Observação - %s" % nome.strip())

    def body(self, master):
        item = self.item
        ttk.Label(master, text="O que o técnico precisa saber deste lugar (acesso, referência, "
                               "o que encontrou, o que falta fazer):", wraplength=ppx(440),
                  justify="left").pack(anchor="w", pady=(2, 6))
        self.t_obs = caixa_de_texto(master, altura=9, largura=56)
        self.t_obs.insert("1.0", item.get("observacao") or "")
        self.t_obs.pack(fill="both", expand=True)
        quem = " em ".join(x for x in (item.get("observacao_por"), item.get("observacao_em")) if x)
        if quem:
            ttk.Label(master, text="Última alteração: %s" % quem, style="Fraco.TLabel").pack(
                anchor="w", pady=(6, 0))
        return self.t_obs

    def apply(self):
        self.resultado = self.t_obs.get("1.0", "end").strip()


def ler_fotos_escolhidas(janela, titulo):
    """Pergunta os arquivos e le: [(nome, bytes, 'jpg'|'png', mini_png ou None)]."""
    caminhos = filedialog.askopenfilenames(
        parent=janela, title=titulo,
        filetypes=[("Imagens (JPG, PNG)", "*.jpg *.jpeg *.png"), ("Todos os arquivos", "*.*")])
    lidos = []
    for caminho in caminhos or ():
        nome = os.path.basename(caminho)
        try:
            with open(caminho, "rb") as fp:
                bruto = fp.read()
        except OSError as erro:
            messagebox.showerror(titulo, "Não deu para ler %s:\n%s" % (nome, erro), parent=janela)
            continue
        tipo = nuvem.tipo_da_imagem(bruto)
        if tipo is None:
            messagebox.showwarning(titulo, "%s não é uma imagem JPG ou PNG." % nome, parent=janela)
            continue
        if len(bruto) > TAMANHO_MAX_IMAGEM:
            messagebox.showwarning(titulo, "%s é grande demais (máximo %d MB)."
                                   % (nome, TAMANHO_MAX_IMAGEM // (1024 * 1024)), parent=janela)
            continue
        try:
            mini = miniatura_png(bruto, janela) if tipo == "png" else None
        except (tk.TclError, ValueError):     # PNG que o Tk nao le: segue sem miniatura
            mini = None
        lidos.append((nome, bruto, tipo, mini))
    return lidos


def carregar_miniatura(janela, conexao, info, rotulo, cache, largura, altura):
    """Poe a miniatura da foto no rotulo (baixa fora da interface se precisar)."""
    alvo = info.get("mini") or ""
    if not alvo:
        rotulo.configure(text="sem prévia\n(clique duplo abre)")
        return

    def mostrar(foto):
        try:
            rotulo.configure(image=foto, text="")
        except tk.TclError:
            pass                       # a lista foi refeita nesse meio tempo

    chave = (alvo, largura, altura)
    if chave in cache:
        mostrar(cache[chave])
        return

    def pronto(bruto, erro):
        if erro is not None or not bruto:
            try:
                rotulo.configure(text="sem prévia (sem internet)" if getattr(
                    erro, "sem_conexao", False) else "sem prévia")
            except tk.TclError:
                pass
            return
        try:
            cache[chave] = foto_que_cabe(bruto, janela, largura, altura)
        except tk.TclError:
            return
        mostrar(cache[chave])

    em_segundo_plano(janela, lambda: bytes_da_imagem(conexao, alvo), pronto)


def abrir_foto_no_windows(janela, iid, bruto):
    caminho = nuvem.caminho_local_imagem(iid)
    if not (caminho and os.path.isfile(caminho)):
        nuvem.guardar_imagem_local(bruto)
    try:
        if hasattr(os, "startfile"):
            os.startfile(caminho)
        else:
            import webbrowser
            webbrowser.open("file://" + caminho)
    except OSError as erro:
        messagebox.showerror("Foto", "Não deu para abrir a foto:\n%s" % erro, parent=janela)


class DialogPendencias(tk.Toplevel):
    """O que merece atencao na rede + quanto ainda cabe de cliente (v2.2)."""

    def __init__(self, parent, rede, ao_escolher, ao_exportar):
        super().__init__(parent)
        self.rede = rede
        self.ao_escolher = ao_escolher
        self.ao_exportar = ao_exportar
        self.itens = []
        self.title("Pendências e capacidade")
        self.geometry("%dx%d" % (ppx(1000), ppx(560)))
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(parent)

        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=8, pady=8)

        aba1 = ttk.Frame(abas)
        abas.add(aba1, text="Pendências")
        ttk.Label(aba1, text="Duplo clique leva até o item no diagrama.",
                  style="Fraco.TLabel").pack(anchor="w", padx=6, pady=6)
        self.tabela = ttk.Treeview(aba1, columns=("grav", "tipo", "item", "detalhe"),
                                   show="headings")
        for coluna, titulo, largura in (("grav", "Gravidade", 90), ("tipo", "Tipo", 150),
                                        ("item", "Item", 280), ("detalhe", "Detalhe", 400)):
            self.tabela.heading(coluna, text=titulo)
            self.tabela.column(coluna, width=largura)
        self.tabela.pack(fill="both", expand=True, padx=6)
        self.tabela.tag_configure("erro", foreground=TEMA["ui_erro"])
        self.tabela.tag_configure("aviso", foreground=TEMA["ui_aviso"])
        self.tabela.tag_configure("info", foreground=TEMA["ui_texto_fraco"])
        self.tabela.bind("<Double-Button-1>", lambda _: self._abrir())

        aba2 = ttk.Frame(abas)
        abas.add(aba2, text="Capacidade (portas livres)")
        self.tabela_cap = ttk.Treeview(
            aba2, columns=("eq", "tipo", "total", "usadas", "livres", "ocup"),
            show="headings")
        for coluna, titulo, largura in (("eq", "Equipamento", 300), ("tipo", "Tipo", 110),
                                        ("total", "Total", 70), ("usadas", "Em uso", 70),
                                        ("livres", "Livres", 70), ("ocup", "Ocupação", 90)):
            self.tabela_cap.heading(coluna, text=titulo)
            self.tabela_cap.column(coluna, width=largura)
        self.tabela_cap.pack(fill="both", expand=True, padx=6, pady=6)

        rodape = ttk.Frame(self, padding=(10, 0, 10, 10))
        rodape.pack(fill="x")
        self.resumo = ttk.Label(rodape, text="", style="Fraco.TLabel")
        self.resumo.pack(side="left")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="Exportar CSV",
                   command=self.ao_exportar).pack(side="right", padx=6)
        ttk.Button(rodape, text="Atualizar", command=self.atualizar).pack(side="right")
        self.atualizar()
        self.bind("<Escape>", lambda _: self.destroy())

    def atualizar(self):
        self.itens = pendencias(self.rede)
        self.tabela.delete(*self.tabela.get_children())
        for i, item in enumerate(self.itens):
            self.tabela.insert("", "end", iid=str(i), tags=(item["gravidade"],),
                               values=(item["gravidade"].upper(), item["tipo"],
                                       item["item"], item["detalhe"]))
        self.tabela_cap.delete(*self.tabela_cap.get_children())
        for linha in resumo_capacidade(self.rede):
            self.tabela_cap.insert("", "end",
                                   values=(linha["equipamento"], linha["tipo"],
                                           linha["total"], linha["usadas"],
                                           linha["livres"], "%.1f%%" % linha["ocupacao"]))
        aviso_de_vazio(self.tabela, "" if self.itens else
                       "Nenhuma pendência — tudo certo neste diagrama.")
        aviso_de_vazio(self.tabela_cap, "" if self.tabela_cap.get_children() else
                       "Nenhuma porta neste diagrama ainda.")
        erros = sum(1 for i in self.itens if i["gravidade"] == "erro")
        avisos = sum(1 for i in self.itens if i["gravidade"] == "aviso")
        livres = sum(l["livres"] for l in resumo_capacidade(self.rede))
        self.resumo.config(text="%s, %s, %s no total  |  "
                                "%s na rede"
                           % (quantos(erros, "erro"), quantos(avisos, "aviso"),
                              quantos(len(self.itens), "item", "itens"),
                              quantos(livres, "porta livre", "portas livres")))

    def _abrir(self):
        selecao = self.tabela.selection()
        if not selecao:
            return
        indice = int(selecao[0])
        if 0 <= indice < len(self.itens):
            item = self.itens[indice]
            if item.get("chave"):
                self.ao_escolher({"chave": item["chave"], "eq_id": item["chave"][0]})


# ============================================================================
#  INTERFACE: JANELA PRINCIPAL
# ============================================================================

# ============================================================================
#  TELA INICIAL: CIDADES E DIAGRAMAS (B0.36)
# ============================================================================

# Símbolos de cada tipo de local, compartilhados com o Android.
ICONE_LOCAL = {"POP": "local-pop", "CEO": "local-ceo", "CTO": "local-cto",
               "RESERVA": "local-reserva", "FALHA": "local-falha", "POSTE": "local-poste"}
# B0.88: itens do mapa que nao tem diagrama de fusao - so observacao e fotos
# (B1.8: o poste tambem; ele abre a lista do que esta preso nele)
TIPOS_SEM_DIAGRAMA = ("RESERVA", "FALHA", "POSTE")
PREFIXO_NOME_LOCAL = {"RESERVA": "Reserva", "FALHA": "Falha", "POSTE": "Poste"}
TIPOS_NO_POSTE = mapa.TIPOS_NO_POSTE        # B1.8: CEO, CTO e Reserva Tecnica


def sem_diagrama(item):
    return (item or {}).get("tipo") in TIPOS_SEM_DIAGRAMA


def resolver_postes(itens):
    """B1.8: o mesmo que o servidor faz (e repetido aqui pra servidor antigo
    ou lista guardada): o que esta preso num poste fica na coordenada dele, e
    o poste ganha "no_poste" = [{id, tipo, titulo}]. Vinculo com algo que nao
    e (mais) poste e ignorado."""
    postes = {i["id"]: i for i in itens if i.get("tipo") == "POSTE"}
    for p in postes.values():
        p["no_poste"] = []
    for i in itens:
        p = postes.get(i.get("poste") or "")
        if p is None or i.get("tipo") not in TIPOS_NO_POSTE:
            i["poste"] = ""
            continue
        p["no_poste"].append({"id": i["id"], "tipo": i["tipo"], "titulo": i["titulo"]})
        if p.get("tem_coordenada") and p.get("lat") is not None:
            i.update(lat=p["lat"], lon=p["lon"], tem_coordenada=True)
    # B1.8: o que nao esta preso mas fica no mesmo lugar do poste (ate kml.RAIO_POSTE_M)
    # sumia embaixo do pino dele: o poste passa a contar e listar ("no_local") e o
    # item ganha "junto_de" (so pra mostrar; o vinculo continua sendo o "poste")
    com_lugar = [p for p in postes.values() if p.get("tem_coordenada") and p.get("lat") is not None]
    for p in postes.values():
        p["no_local"] = []
    for i in itens:
        i["junto_de"] = ""
        if i.get("tipo") == "POSTE" or i.get("poste") or i.get("lat") is None or not com_lugar:
            continue
        perto = min(com_lugar, key=lambda p: kml.distancia_m(i["lat"], i["lon"], p["lat"], p["lon"]))
        if kml.distancia_m(i["lat"], i["lon"], perto["lat"], perto["lon"]) <= kml.RAIO_POSTE_M:
            i["junto_de"] = perto["id"]
            perto["no_local"].append({"id": i["id"], "tipo": i["tipo"], "titulo": i["titulo"]})
    return itens


def no_lugar_do_poste(poste):
    """B1.8: tudo o que aparece no poste - preso nele e so no mesmo lugar."""
    return list((poste or {}).get("no_poste") or []) + list((poste or {}).get("no_local") or [])


def nome_local_sugerido(tipo, existentes):
    """B0.56: "CTO 04" = proximo numero livre daquele tipo de local na cidade."""
    base = PREFIXO_NOME_LOCAL.get(tipo, tipo)
    usados = {n.strip().lower() for n in existentes}
    i = 1
    while ("%s %02d" % (base, i)).lower() in usados:
        i += 1
    return "%s %02d" % (base, i)


class DialogNovoDiagrama(DialogoBase):
    """Novo item do mapa numa cidade: POP, CEO, CTO (com diagrama de fusao) ou
    Reserva Tecnica / Falha (B0.88: so observacao e fotos), o nome e a observacao."""

    SEM_POSTE = "(nenhum - localização própria)"

    def __init__(self, parent, cidade, existentes=(), postes=(), poste=""):
        """postes = [(id, titulo)] da cidade (B1.8); poste = ja vem preso nele
        (da janela do poste: so CEO, CTO e Reserva Tecnica)."""
        self.cidade = cidade
        self.resultado = None
        self.existentes = list(existentes)
        self.postes = list(postes)
        self.poste_fixo = poste
        self._sugestao = ""
        super().__init__(parent, "Adicionar ao mapa - %s" % cidade["titulo"])

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=mapa.ROTULO_TIPO_LOCAL["CTO"])
        tipos = [r for k, r in mapa.TIPOS_LOCAL if not self.poste_fixo or k in TIPOS_NO_POSTE]
        cb = ttk.Combobox(master, textvariable=self.var_tipo, state="readonly", width=28,
                          values=tipos)
        cb.grid(row=0, column=1, pady=3, sticky="w")
        cb.bind("<<ComboboxSelected>>", self._sugerir)
        # B1.8: CEO / CTO / Reserva Tecnica pode ja nascer presa num poste
        self.lbl_poste = ttk.Label(master, text="No poste:")
        self.var_poste = tk.StringVar(value=next((t for i, t in self.postes if i == self.poste_fixo),
                                                 self.SEM_POSTE))
        self.cb_poste = ttk.Combobox(master, textvariable=self.var_poste, state="readonly", width=28,
                                     values=[self.SEM_POSTE] + [t for _, t in self.postes])
        self.cb_poste.bind("<<ComboboxSelected>>", lambda _e: self._dica())
        ttk.Label(master, text="Nome / identificação:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=31)
        self.e_nome.grid(row=1, column=1, pady=3, sticky="w")
        self._sugerir()
        self.var_mapa = tk.BooleanVar(value=True)
        ttk.Checkbutton(master, text="Marcar a localização no mapa em seguida",
                        variable=self.var_mapa).grid(row=2, column=0, columnspan=2,
                                                     sticky="w", pady=(8, 0))
        ttk.Label(master, text="Observação (opcional):").grid(row=3, column=0, columnspan=2,
                                                               sticky="w", pady=(10, 2))
        self.t_obs = caixa_de_texto(master, altura=3)
        self.t_obs.grid(row=4, column=0, columnspan=2, sticky="we")
        self.lbl_dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(380),
                                  justify="left")
        self.lbl_dica.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._dica()
        return self.e_nome

    def _tipo(self):
        return {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "CTO")

    def _poste(self):
        if self._tipo() not in TIPOS_NO_POSTE:
            return ""
        return next((i for i, t in self.postes if t == self.var_poste.get()), "")

    def _dica(self):
        tipo = self._tipo()
        if tipo in TIPOS_NO_POSTE and self.postes:
            self.lbl_poste.grid(row=6, column=0, sticky="w", pady=(8, 3))
            self.cb_poste.grid(row=6, column=1, sticky="w", pady=(8, 3))
        else:
            self.lbl_poste.grid_remove()
            self.cb_poste.grid_remove()
        if tipo == "POSTE":
            texto = ("Sem diagrama de fusão: depois prenda nele as CEOs, CTOs e Reservas "
                     "Técnicas (elas ficam na localização do poste).")
        elif tipo in TIPOS_SEM_DIAGRAMA:
            texto = "Sem diagrama de fusão: só a observação e as fotos (o técnico completa pelo celular)."
        else:
            texto = "Ex.: POP Centro, CEO-012, CTO Rua das Flores 03"
        if self._poste():
            texto += "\nPreso no poste: a localização é a do poste."
        self.lbl_dica.configure(text=texto)

    def _sugerir(self, _=None):
        if hasattr(self, "lbl_dica"):
            self._dica()          # trocou o tipo: dica e escolha do poste mudam mesmo com nome digitado
        atual = self.e_nome.get().strip()
        if atual and atual != self._sugestao:
            return
        tipo = {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "CTO")
        self._sugestao = nome_local_sugerido(tipo, self.existentes)
        self.e_nome.delete(0, "end")
        self.e_nome.insert(0, self._sugestao)
        self.e_nome.select_range(0, "end")

    def validate(self):
        if not self.e_nome.get().strip():
            messagebox.showwarning("Novo diagrama", "Informe o nome do local.", parent=self)
            return False
        return True

    def apply(self):
        tipo = {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "")
        poste = self._poste()
        # preso no poste: a localizacao ja e a do poste, nao precisa marcar
        self.resultado = (tipo, self.e_nome.get().strip(), bool(self.var_mapa.get()) and not poste,
                          self.t_obs.get("1.0", "end").strip(), poste)


class DialogPoste(DialogoBase):
    """B1.8: o poste nao tem diagrama - abre esta janela com o que esta preso
    nele (CEO, CTO, Reserva Tecnica). resultado: ("abrir", id), ("tirar", id),
    ("vincular", id), ("novo",) ou None (fechou)."""

    def __init__(self, parent, tela, poste):
        self.tela, self.poste, self.resultado = tela, poste, None
        super().__init__(parent, "Poste - %s" % poste["titulo"])

    def body(self, master):
        p = self.poste
        cab = ttk.Frame(master)
        cab.pack(fill="x")
        ttk.Label(cab, text="  " + p["titulo"], compound="left", style="Titulo.TLabel",
                  image=nix_ui.icone("local-poste", cor_do_local("POSTE"), 18)).pack(side="left")
        ttk.Label(master, style="Fraco.TLabel", text=(
            mapa.formatar_coordenada(p["lat"], p["lon"]) if p.get("tem_coordenada")
            else "Sem localização no mapa: marque o poste para os equipamentos aparecerem no mapa.")
        ).pack(anchor="w", pady=(2, 10))
        no_poste = [self.tela._item(e["id"]) or e for e in p.get("no_poste") or []]
        ttk.Label(master, text="Equipamentos neste poste (%d):" % len(no_poste)).pack(anchor="w")
        lista = ttk.Frame(master)
        lista.pack(fill="x", pady=(4, 10))
        if not no_poste:
            ttk.Label(lista, style="Fraco.TLabel", wraplength=ppx(400), justify="left",
                      text="Nenhum ainda. CEO, CTO e Reserva Técnica presos no poste ficam na "
                           "localização dele e aparecem no pino do poste.").pack(anchor="w")
        for e in no_poste:
            linha = ttk.Frame(lista)
            linha.pack(fill="x", pady=2)
            ttk.Label(linha, compound="left", width=40,
                      text="  %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"]), e["titulo"]),
                      image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"),
                                         cor_do_local(e["tipo"]) or "fraco", 14)).pack(side="left")
            ttk.Button(linha, text="Tirar do poste",
                       command=lambda d=e["id"]: self._fim(("tirar", d))).pack(side="right")
            ttk.Button(linha, text="Diagrama" if not sem_diagrama(e) else "Abrir",
                       command=lambda d=e["id"]: self._fim(("abrir", d))).pack(side="right", padx=(0, 6))
        juntos = [self.tela._item(e["id"]) or e for e in p.get("no_local") or []]
        if juntos:
            ttk.Label(master, text="No mesmo lugar, sem vínculo (%d):" % len(juntos)).pack(anchor="w")
            lista2 = ttk.Frame(master)
            lista2.pack(fill="x", pady=(4, 10))
            for e in juntos:
                linha = ttk.Frame(lista2)
                linha.pack(fill="x", pady=2)
                ttk.Label(linha, compound="left", width=40,
                          text="  %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"] or "?"), e["titulo"]),
                          image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"),
                                             cor_do_local(e["tipo"]) or "fraco", 14)).pack(side="left")
                if e.get("tipo") in TIPOS_NO_POSTE:
                    ttk.Button(linha, text="Prender no poste",
                               command=lambda d=e["id"]: self._fim(("vincular", d))).pack(side="right")
                ttk.Button(linha, text="Diagrama" if not sem_diagrama(e) else "Abrir",
                           command=lambda d=e["id"]: self._fim(("abrir", d))).pack(side="right", padx=(0, 6))
        botoes = ttk.Frame(master)
        botoes.pack(fill="x")
        ttk.Button(botoes, text="Novo equipamento no poste", style="Acento.TButton",
                   command=lambda: self._fim(("novo",))).pack(side="left")
        ttk.Button(botoes, text="Colocar um que já existe",
                   command=self._vincular).pack(side="left", padx=(6, 0))
        return None

    def _vincular(self):
        titulos = {i["id"]: i["titulo"] for i in self.tela.itens}
        opcoes = [(i["id"], "%s  ·  %s%s" % (mapa.ROTULO_TIPO_LOCAL.get(i["tipo"], i["tipo"]), i["titulo"],
                                            "   (está no poste %s)" % titulos.get(i["poste"], "?")
                                            if i.get("poste") else ""))
                  for i in self.tela.itens
                  if i.get("tipo") in TIPOS_NO_POSTE and i.get("poste") != self.poste["id"]]
        if not opcoes:
            messagebox.showinfo("Colocar no poste", "Não há CEO, CTO nem Reserva Técnica fora deste poste.",
                                parent=self)
            return
        escolha = DialogEscolherLista(self, "Colocar no poste %s" % self.poste["titulo"],
                                      "Qual equipamento fica neste poste? (a localização dele passa "
                                      "a ser a do poste)", opcoes).resultado
        if escolha:
            self._fim(("vincular", escolha))

    def _fim(self, acao):
        self.resultado = acao
        self.cancel()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Fechar", width=12, command=self.cancel).pack(side="right", padx=4)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


def misturar(cor_a, cor_b, fracao):
    """Mistura duas cores '#rrggbb' (fracao=0 -> a, 1 -> b)."""
    a = [int(cor_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(cor_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * fracao) for x, y in zip(a, b))


# As cores identificam o tipo no mapa e nas etiquetas.
COR_LOCAL = {"POP": "#406695", "CEO": "#925a23", "CTO": "#236e62",
             "RESERVA": "#6a4c9c", "FALHA": "#b3362f", "POSTE": "#5b6470"}
COR_LOCAL_ESCURO = {"POP": "#a3bde4", "CEO": "#e0b17d", "CTO": "#8ccab8",
                    "RESERVA": "#c4b1e6", "FALHA": "#f2a199", "POSTE": "#b8c0ca"}


def icones_do_mapa():
    return {tipo: nix_ui.icone(glifo, "branco", 32) for tipo, glifo in ICONE_LOCAL.items()}


def cor_do_local(tipo):
    return (COR_LOCAL_ESCURO if TEMA["escuro"] else COR_LOCAL).get(tipo)


class Selo(tk.Label):
    """Etiqueta pequena colorida: POP / CEO / CTO."""

    def __init__(self, pai, texto, cor, fundo, fonte):
        super().__init__(pai, text=texto, fg=cor, bg=misturar(fundo, cor, 0.16),
                         font=(fonte, 7, "bold"), padx=6, pady=1)


AcaoLista = namedtuple("AcaoLista", "nome_icone dica comando")


class LinhaLista(tk.Frame):
    """Cidades e locais. Um único menu contextual atende todas as linhas."""

    def __init__(self, pai, tema, icone, titulo, detalhe="", direita="", ao_clicar=None,
                 ao_duplo=None, fonte="TkDefaultFont", estilo="lista", selo=None,
                 fonte_titulo=None, cor_icone=None, acoes=()):
        self.tema, self.estilo, self.selecionado = tema, estilo, False
        self.nome_icone, self.cor_icone = icone, cor_icone
        self.cor_base = pai.cget("bg")
        super().__init__(pai, bg=self.cor_base, cursor="hand2")
        self.columnconfigure(2, weight=1)
        self.barra = tk.Frame(self, bg=self.cor_base, width=3)
        self.barra.grid(row=0, column=0, rowspan=2, sticky="ns")
        self.img = tk.Label(self, image=nix_ui.icone(icone, cor_icone or "fraco"), bg=self.cor_base)
        self.img.grid(row=0, column=1, rowspan=2, padx=(11, 9), pady=12, sticky="n")
        linha_titulo = tk.Frame(self, bg=self.cor_base)
        linha_titulo.grid(row=0, column=2, sticky="we", pady=(10, 0))
        self.selo = None
        if selo:
            self.selo = Selo(linha_titulo, selo[0], selo[1], self.cor_base, fonte)
            self.selo.pack(side="right", padx=(4, 0))
        self.lbl_titulo = tk.Label(linha_titulo, text=titulo, bg=self.cor_base, fg=tema["ui_texto"],
                                   font=(fonte_titulo or fonte, 10), anchor="w", justify="left")
        self.lbl_titulo.pack(side="left", fill="x", expand=True)
        self.lbl_detalhe = tk.Label(self, text=detalhe, bg=self.cor_base, fg=tema["ui_texto_fraco"],
                                    anchor="w", justify="left", font=(fonte, 9))
        self.lbl_detalhe.grid(row=1, column=2, columnspan=2, sticky="we", padx=(0, 10), pady=(1, 10))
        for texto in (self.lbl_titulo, self.lbl_detalhe):
            texto.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 4, 60)))
        self.lbl_direita = tk.Label(self, text=direita, bg=self.cor_base, fg=tema["ui_texto_fraco"],
                                    anchor="e", font=(fonte, 9))
        if direita:
            self.lbl_direita.grid(row=0, column=3, padx=(4, 10))
        self.botoes_acao = [AcaoLista(*a) for a in acoes]
        self.mais = None
        if self.botoes_acao:
            self.mais = nix_ui.BotaoIcone(self, tema, "ellipsis", dica="Ações de " + titulo,
                                          comando=self._mostrar_acoes)
            self.mais.grid(row=0, column=3, padx=(5, 6), pady=(7, 0))
        self._fundos = (self, self.img, linha_titulo, self.lbl_titulo, self.lbl_detalhe,
                        self.lbl_direita)
        for parte in self._fundos + ((self.selo,) if self.selo else ()):
            parte.bind("<Enter>", lambda _e: self._pintar(True))
            parte.bind("<Leave>", lambda _e: self._pintar(False))
            if ao_clicar:
                parte.bind("<ButtonRelease-1>", lambda _e: ao_clicar())
            if ao_duplo:
                parte.bind("<Double-Button-1>", lambda _e: ao_duplo())
            if self.mais:
                parte.bind("<Button-3>", self._mostrar_acoes)

    def _mostrar_acoes(self, evento=None):
        menu = self.winfo_toplevel().menu_contexto
        x = evento.x_root if evento else self.mais.winfo_rootx()
        y = evento.y_root if evento else self.mais.winfo_rooty() + self.mais.winfo_height()
        itens = [(a.nome_icone, a.dica, "", a.comando) for a in self.botoes_acao]
        menu.abrir_em(x, y, itens)

    def _pintar(self, hover=False):
        t = self.tema
        fundo = t["ui_selecao"] if self.selecionado else t["ui_hover"] if hover else self.cor_base
        for parte in self._fundos:
            parte.configure(bg=fundo)
        if self.selo is not None:
            self.selo.configure(bg=misturar(fundo, self.selo.cget("fg"), 0.11))
        self.barra.configure(bg=t["ui_acento"] if self.selecionado else fundo)
        if self.mais:
            self.mais._sair()
        self.img.configure(image=nix_ui.icone(self.nome_icone, self.cor_icone or (
            "acento" if self.selecionado else "texto" if hover else "fraco")))

    def marcar(self, sim):
        self.selecionado = sim
        self.lbl_titulo.configure(fg=self.tema["ui_acento"] if sim else self.tema["ui_texto"])
        self._pintar()


class ListaRolavel(tk.Frame):
    """Coluna com rolagem (Canvas + Frame), a roda do mouse funciona em cima
    de qualquer linha."""

    def __init__(self, pai, tema, fundo=None):
        fundo = fundo or tema["ui_fundo"]
        super().__init__(pai, bg=fundo)
        self.tema = tema
        barra = ttk.Scrollbar(self, orient="vertical")
        self.tela = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0,
                              yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.tela.yview)
        self.tela.pack(side="left", fill="both", expand=True)
        self.corpo = tk.Frame(self.tela, bg=fundo)
        janela = self.tela.create_window(0, 0, window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", lambda _e: self.tela.configure(
            scrollregion=self.tela.bbox("all")))
        self.tela.bind("<Configure>", lambda e: self.tela.itemconfigure(janela, width=e.width))

    def limpar(self):
        for filho in self.corpo.winfo_children():
            filho.destroy()
        self.tela.yview_moveto(0)

    def ligar_roda(self):
        def rolar(evento):
            if getattr(evento, "num", None) == 4 or getattr(evento, "delta", 0) > 0:
                self.tela.yview_scroll(-2, "units")
            else:
                self.tela.yview_scroll(2, "units")
            return "break"

        def ligar(widget):
            for sequencia in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(sequencia, rolar, add="+")
            for filho in widget.winfo_children():
                ligar(filho)
        ligar(self.tela)
        ligar(self.corpo)


def _quando(segundos):
    try:
        return time.strftime("%d/%m/%Y  %H:%M", time.localtime(segundos))
    except (OverflowError, OSError, ValueError):
        return ""


def marca_wordmark(pai, tema, fonte_titulo, fonte, tamanho_logo=48, subtitulo=True):
    """Assinatura horizontal da marca."""
    caixa = tk.Frame(pai, bg=pai.cget("bg"))
    tk.Label(caixa, image=nix_ui.logo_cabecalho(tamanho_logo), bg=pai.cget("bg")).pack(side="left")
    textos = tk.Frame(caixa, bg=pai.cget("bg"))
    textos.pack(side="left", padx=(12, 0))
    nome = tk.Frame(textos, bg=pai.cget("bg"))
    nome.pack(anchor="w")
    for parte, cor in (("Wasp", "ui_texto"), ("Fiber", "ui_acento")):
        tk.Label(nome, text=parte, bg=pai.cget("bg"), fg=tema[cor],
                 font=(fonte_titulo, 15), bd=0, padx=0).pack(side="left")
    nix_ui.Tooltip(nome, "%s %s" % (APP_NOME, VERSAO), tema)
    if subtitulo:
        tk.Label(textos, text="Documentação de redes de fibra óptica (FTTH)",
                 bg=pai.cget("bg"), fg=tema["ui_texto_fraco"], font=(fonte, 8)).pack(anchor="w")
    return caixa


class DialogNovaCidade(DialogoBase):
    """Cadastra (ou edita) uma cidade no servidor da empresa. B0.51: primeiro o
    ESTADO, depois a cidade escolhida na lista de municipios daquele estado;
    ao escolher, o mapa da tela vai pra cidade (ao_escolher(bbox)).
    buscar_municipios(uf) -> [{nome, bbox}] (vazio/erro = digita o nome)."""

    def __init__(self, parent, cidade=None, buscar_municipios=None, ao_escolher=None, ufs=None):
        self.cidade = cidade            # editando uma cidade existente (B0.45)
        self.ufs = tuple(ufs or nuvem.UFS)   # B0.52: so os estados atendidos
        self.buscar_municipios = buscar_municipios
        self.ao_escolher = ao_escolher
        self.municipios = []
        self.visiveis = []
        self.area = None
        self.resultado = None
        super().__init__(parent, "Editar cidade" if cidade else "Nova cidade")

    def body(self, master):
        ttk.Label(master, text="1. Estado:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_uf = tk.StringVar(value=(self.cidade or {}).get("uf", ""))
        self.cb_uf = ttk.Combobox(master, textvariable=self.var_uf, width=6, state="readonly",
                                  values=self.ufs)
        self.cb_uf.grid(row=0, column=1, sticky="w", pady=3)
        self.cb_uf.bind("<<ComboboxSelected>>", lambda e: self._carregar_uf())
        ttk.Label(master, text="2. Cidade:").grid(row=1, column=0, sticky="w", pady=(10, 3))
        self.var_nome = tk.StringVar(value=(self.cidade or {}).get("nome", ""))
        self.e_nome = ttk.Entry(master, textvariable=self.var_nome, width=40)
        self.e_nome.grid(row=1, column=1, sticky="we", pady=(10, 3))
        self.var_nome.trace_add("write", lambda *a: self._filtrar())
        quadro = ttk.Frame(master)
        quadro.grid(row=2, column=1, sticky="nsew", pady=(2, 0))
        self.lista = tk.Listbox(quadro, width=40, height=12, bg=TEMA["ui_campo"], fg=TEMA["ui_texto"],
                                highlightthickness=0, selectbackground=TEMA["ui_acento"],
                                selectforeground=TEMA["ui_acento_texto"], activestyle="none", borderwidth=0,
                                exportselection=False)
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left", fill="both", expand=True)
        barra.pack(side="left", fill="y")
        self.lista.bind("<<ListboxSelect>>", lambda e: self._escolheu())
        self.lista.bind("<Double-Button-1>", lambda e: self.ok())
        self.lbl_dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(360), justify="left")
        self.lbl_dica.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        if self.var_uf.get():
            self._carregar_uf(manter_nome=True)
        else:
            self.lbl_dica.configure(text="Escolha o estado: aparecem as cidades dele.")
        return self.e_nome if self.var_uf.get() else self.cb_uf

    def _carregar_uf(self, manter_nome=False):
        uf = self.var_uf.get()
        self.municipios, self.area = [], None
        if uf and self.buscar_municipios:
            try:
                self.municipios = list(self.buscar_municipios(uf) or [])
            except Exception:
                self.municipios = []
        if self.municipios:
            self.lbl_dica.configure(text="%d cidades. Digite pra procurar e escolha na lista: "
                                         "o mapa vai pra cidade." % len(self.municipios))
        else:
            self.lbl_dica.configure(text="Sem a lista de cidades deste estado: digite o nome.")
        if not manter_nome:
            self.var_nome.set("")
        self._filtrar()
        self.e_nome.focus_set()

    def _filtrar(self):
        busca = sem_acento(self.var_nome.get().strip()).lower()
        self.visiveis = [m for m in self.municipios if busca in sem_acento(m["nome"]).lower()]
        self.lista.delete(0, tk.END)
        for m in self.visiveis:
            self.lista.insert(tk.END, m["nome"])
        exato = [k for k, m in enumerate(self.visiveis) if sem_acento(m["nome"]).lower() == busca]
        if exato:
            self.lista.selection_set(exato[0])
            self.lista.see(exato[0])

    def _escolheu(self):
        sel = self.lista.curselection()
        if not sel:
            return
        m = self.visiveis[sel[0]]
        self.area = m["bbox"]
        if self.var_nome.get() != m["nome"]:
            self.var_nome.set(m["nome"])      # (refiltra e mantem so ela marcada)
        if self.ao_escolher:
            self.ao_escolher(m["bbox"])

    def _municipio(self, nome):
        chave = sem_acento(nome).lower()
        return next((m for m in self.municipios if sem_acento(m["nome"]).lower() == chave), None)

    def validate(self):
        if not self.var_uf.get():
            messagebox.showwarning(self.title(), "Escolha primeiro o estado.", parent=self)
            return False
        nome = self.var_nome.get().strip()
        if not nome:
            messagebox.showwarning(self.title(), "Escolha a cidade na lista.", parent=self)
            return False
        if self.municipios and not self._municipio(nome):
            messagebox.showwarning(self.title(), "%s não está na lista de cidades de %s. "
                                   "Escolha uma cidade da lista." % (nome, self.var_uf.get()), parent=self)
            return False
        return True

    def apply(self):
        nome = self.var_nome.get().strip()
        m = self._municipio(nome) if self.municipios else None
        if m:
            nome, self.area = m["nome"], m["bbox"]
        self.resultado = (nome, self.var_uf.get())


class PainelAcesso(tk.Frame):
    """Entrar no WaspFiber / Criar conta (B0.42): a pessoa ESCOLHE A EMPRESA
    numa lista e o e-mail ja vem com o dominio dela (ex.: Zaaz NE ->
    @zaaztelecom.com.br); so digita a parte antes do @. O servidor e fixo.
    'Criar conta' so aceita o dominio da empresa e fica aguardando o
    administrador aprovar.

    modo_unico=True: so o 'Entrar' (sessao vencida no meio do trabalho)."""

    ESCOLHA = "Escolha a sua empresa"

    def __init__(self, pai, tema, fonte, fonte_titulo, ao_entrar, modo_unico=False):
        super().__init__(pai, bg=pai.cget("bg"))
        self.tema, self.fonte, self.fonte_titulo = tema, fonte, fonte_titulo
        self.ao_entrar, self.modo_unico = ao_entrar, modo_unico
        self.modo = "entrar"
        self.empresas = None             # [{id, nome, dominios}] vindas do servidor
        self.empresa = None              # a escolhida
        self.campos = {}
        self._carregando = False
        fundo = self.cget("bg")
        self.lbl_titulo = tk.Label(self, text="", bg=fundo, fg=tema["ui_texto"],
                                   font=(fonte_titulo, 18))
        self.lbl_titulo.pack(anchor="w")
        self.lbl_sub = tk.Label(self, text="", bg=fundo, fg=tema["ui_texto_fraco"],
                                font=(fonte, 10))
        self.lbl_sub.pack(anchor="w", pady=(4, 10))
        self.corpo = tk.Frame(self, bg=fundo)
        self.corpo.pack(fill="x")
        self.msg = tk.Label(self, text="", bg=fundo, fg=tema["ui_erro"], font=(fonte, 8),
                            wraplength=ppx(300), justify="left")
        self.msg.pack(anchor="w", pady=(8, 0))
        # nasce com texto: sem texto o BotaoIcone vira botao "so icone" (tamanho fixo)
        self.botao = nix_ui.BotaoIcone(self, tema, None, texto="Entrar", variante="acento",
                                       comando=self.enviar)
        self.botao.pack(fill="x", pady=(10, 0), ipady=4)
        self.troca = tk.Frame(self, bg=fundo)
        if not modo_unico:
            self.troca.pack(pady=(12, 0))
        self.lbl_troca = tk.Label(self.troca, text="", bg=fundo, fg=tema["ui_texto_fraco"],
                                  font=(fonte, 9))
        self.lbl_troca.pack(side="left")
        self.link_troca = tk.Label(self.troca, text="", bg=fundo, fg=tema["ui_acento"],
                                   font=(fonte, 9, "underline"), cursor="hand2")
        self.link_troca.pack(side="left", padx=(4, 0))
        self.link_troca.bind("<ButtonRelease-1>", lambda _e: self.trocar_modo())
        self.montar("entrar")
        self.carregar_empresas()

    # ---------------- montagem ----------------
    def _rotulo(self, texto):
        tk.Label(self.corpo, text=texto, bg=self.cget("bg"), fg=self.tema["ui_texto_fraco"],
                 font=(self.fonte_titulo, 9)).pack(anchor="w", pady=(10, 4))

    def _campo(self, chave, rotulo, valor="", oculto=False):
        self._rotulo(rotulo)
        entrada = ttk.Entry(self.corpo, width=42, style="Acesso.TEntry", show="•" if oculto else "")
        entrada.insert(0, valor)
        entrada.pack(fill="x")
        entrada.bind("<Return>", lambda _e: (self.enviar(), "break")[1])
        self.campos[chave] = entrada
        return entrada

    def _campo_empresa(self):
        self._rotulo("Empresa")
        self.var_empresa = tk.StringVar(value="")
        caixa = ttk.Combobox(self.corpo, textvariable=self.var_empresa, state="readonly",
                             style="Acesso.TCombobox", width=40)
        caixa.pack(fill="x")
        caixa.bind("<<ComboboxSelected>>", lambda _e: self._escolheu_empresa())
        self.campos["empresa"] = caixa

    def _campo_email(self, rotulo):
        """[ parte antes do @ ][ @dominio-da-empresa ] - o dominio nao se digita."""
        t = self.tema
        self._rotulo(rotulo)
        linha = tk.Frame(self.corpo, bg=t["ui_contorno"])
        linha.pack(fill="x")
        dentro = tk.Frame(linha, bg=t["ui_campo"])
        dentro.pack(fill="x", padx=1, pady=1)
        entrada = tk.Entry(dentro, bd=0, relief="flat", bg=t["ui_campo"], fg=t["ui_texto"],
                           insertbackground=t["ui_texto"], highlightthickness=0,
                           font=(self.fonte, 9), width=18)
        entrada.pack(side="left", fill="x", expand=True, padx=(10, 0), ipady=8)
        entrada.bind("<FocusIn>", lambda _: linha.configure(bg=t["ui_acento"]))
        entrada.bind("<FocusOut>", lambda _: linha.configure(bg=t["ui_contorno"]))
        entrada.bind("<Return>", lambda _e: (self.enviar(), "break")[1])
        entrada.bind("<KeyRelease>", lambda _e: self._colou_email_inteiro(), add="+")
        self.var_dominio = tk.StringVar(value="")
        self.lbl_dominio = tk.Label(dentro, textvariable=self.var_dominio, bg=t["ui_campo"],
                                    fg=t["ui_acento"], font=(self.fonte, 9), padx=6)
        self.lbl_dominio.pack(side="right")
        self.cb_dominio = ttk.Combobox(dentro, textvariable=self.var_dominio, state="readonly",
                                       width=22)
        self.campos["email"] = entrada

    def montar(self, modo):
        self.modo = modo
        local = self.campos["email"].get() if "email" in self.campos else ""
        for filho in self.corpo.winfo_children():
            filho.destroy()
        self.campos = {}
        if modo == "entrar":
            self.lbl_titulo.configure(text="Entrar no WaspFiber")
            self.lbl_sub.configure(text="Use seu e-mail corporativo para acessar a rede.")
            self._campo_empresa()
            self._campo_email("E-mail")
            self._campo("senha", "Senha", oculto=True)
            self.botao.configure(text="Entrar")
            self.lbl_troca.configure(text="Ainda não tem conta?")
            self.link_troca.configure(text="Criar conta")
        else:
            self.lbl_titulo.configure(text="Criar conta")
            self.lbl_sub.configure(text="Cadastre seu e-mail corporativo.")
            self._campo_empresa()
            self._campo("nome", "Seu nome")
            self._campo_email("E-mail da empresa")
            self._campo("senha", "Senha (pelo menos 8 caracteres)", oculto=True)
            self._campo("senha2", "Repita a senha", oculto=True)
            self.botao.configure(text="Criar conta")
            self.lbl_troca.configure(text="Já tem conta?")
            self.link_troca.configure(text="Entrar")
        self.campos["email"].insert(0, local)
        self._preencher_lista()
        self.mostrar_msg("")

    @property
    def foco(self):
        for chave in ("nome", "email", "senha"):
            if chave in self.campos and not self.campos[chave].get():
                return self.campos[chave]
        return self.campos["senha"]

    def trocar_modo(self):
        self.montar("criar" if self.modo == "entrar" else "entrar")
        self.after(50, lambda: self.foco.focus_set())

    def mostrar_msg(self, texto, tipo="erro"):
        cor = {"erro": self.tema["ui_erro"], "ok": self.tema["ui_ok"],
               "info": self.tema["ui_texto_fraco"]}[tipo]
        self.msg.configure(text=texto, fg=cor)

    # ---------------- empresas ----------------
    def carregar_empresas(self):
        if self._carregando:
            return
        self._carregando = True
        self.campos["empresa"].configure(values=())
        self.var_empresa.set("Carregando as empresas...")

        def pronto(lista, erro):
            self._carregando = False
            if erro:
                self.empresas = None
                self.var_empresa.set("")
                self.mostrar_msg("Sem conexão com o WaspFiber. Confira a internet e tente "
                                 "de novo (clique em %s)." % self.botao.cget("text"))
                return
            self.empresas = lista or []
            if self.msg.cget("text").startswith("Sem conexão"):
                self.mostrar_msg("")
            self._preencher_lista()
        em_segundo_plano(self, lambda: nuvem.Conexao.empresas(), pronto)

    def _preencher_lista(self):
        if self.empresas is None:
            self.var_empresa.set("Carregando as empresas..." if self._carregando else "")
            self._mostrar_dominio()
            return
        self.campos["empresa"].configure(values=[e["nome"] for e in self.empresas])
        if self.empresa is None:
            # ultima empresa usada (pelo e-mail lembrado) - ou a unica que existe
            lembrado = (nuvem.ler_sessao().get("email") or "").lower()
            dominio = lembrado.rsplit("@", 1)[1] if "@" in lembrado else ""
            self.empresa = next((e for e in self.empresas if dominio in e["dominios"]), None)
            if self.empresa is None and len(self.empresas) == 1:
                self.empresa = self.empresas[0]
            if self.empresa and lembrado and not self.campos["email"].get():
                self.campos["email"].insert(0, lembrado.rsplit("@", 1)[0])
        self.var_empresa.set(self.empresa["nome"] if self.empresa else self.ESCOLHA)
        self._mostrar_dominio()

    def _escolheu_empresa(self):
        nome = self.var_empresa.get()
        self.empresa = next((e for e in self.empresas or [] if e["nome"] == nome), None)
        self._mostrar_dominio()
        self.mostrar_msg("")
        self.campos["email"].focus_set()

    def _mostrar_dominio(self):
        """O '@dominio' preso no fim do campo de e-mail (lista, se a empresa
        tiver mais de um)."""
        dominios = (self.empresa or {}).get("dominios") or []
        self.cb_dominio.pack_forget()
        self.lbl_dominio.pack_forget()
        if len(dominios) > 1:
            self.cb_dominio.configure(values=["@" + d for d in dominios])
            if self.var_dominio.get() not in self.cb_dominio.cget("values"):
                self.var_dominio.set("@" + dominios[0])
            self.cb_dominio.pack(side="right", padx=(0, 1))
        else:
            self.var_dominio.set(("@" + dominios[0]) if dominios else "@ ...")
            self.lbl_dominio.configure(fg=self.tema["ui_acento"] if dominios
                                       else self.tema["ui_texto_fraco"])
            self.lbl_dominio.pack(side="right")

    def _colou_email_inteiro(self):
        """Se a pessoa colar o e-mail inteiro, escolhe a empresa pelo dominio
        e deixa so a parte antes do @."""
        texto = self.campos["email"].get()
        if "@" in texto and self.empresas:
            local, dominio = texto.rsplit("@", 1)
            achada = next((e for e in self.empresas if dominio.strip().lower() in e["dominios"]),
                          None)
            if achada:
                self.empresa = achada
                self.var_empresa.set(achada["nome"])
                self.var_dominio.set("@" + dominio.strip().lower())
                self._mostrar_dominio()
                self.campos["email"].delete(0, "end")
                self.campos["email"].insert(0, local)

    def preencher(self, email):
        """Escolhe a empresa pelo dominio e preenche a parte antes do @."""
        self.campos["email"].delete(0, "end")
        self.campos["email"].insert(0, email)
        self._colou_email_inteiro()

    def email_completo(self):
        """O e-mail montado (parte digitada + @dominio da empresa), ou None."""
        local = self.campos["email"].get().strip().lower()
        if not self.empresa or not local or "@" in local or " " in local:
            return None
        return "%s%s" % (local, self.var_dominio.get())

    def _conferir(self):
        if self.empresas is None:
            self.carregar_empresas()
            self.mostrar_msg("Buscando as empresas no WaspFiber...", "info")
            return None
        if not self.empresa:
            self.mostrar_msg("Escolha a sua empresa.")
            return None
        email = self.email_completo()
        if not email:
            self.mostrar_msg("Digite o seu e-mail (só a parte antes do @).")
            return None
        return email

    # ---------------- enviar ----------------
    def enviar(self):
        if self.modo == "entrar":
            self._entrar()
        else:
            self._criar()

    def _entrar(self):
        email = self._conferir()
        if not email:
            return
        senha = self.campos["senha"].get()
        if not senha:
            self.mostrar_msg("Digite a senha.")
            return
        self.mostrar_msg("Entrando...", "info")
        self.update_idletasks()
        try:
            conexao = nuvem.Conexao.entrar_email(email, senha)
        except nuvem.ErroServidor as falha:
            self.mostrar_msg(str(falha))
            self.campos["senha"].delete(0, "end")
            return
        self.campos["senha"].delete(0, "end")
        self.mostrar_msg("")
        self.ao_entrar(conexao)

    def _criar(self):
        email = self._conferir()
        if not email:
            return
        nome = self.campos["nome"].get().strip()
        senha, senha2 = self.campos["senha"].get(), self.campos["senha2"].get()
        if not nome or not senha:
            self.mostrar_msg("Preencha o nome e a senha.")
            return
        if senha != senha2:
            self.mostrar_msg("As duas senhas não conferem.")
            self.campos["senha2"].delete(0, "end")
            return
        if len(senha) < 8:
            self.mostrar_msg("A senha precisa ter pelo menos 8 caracteres.")
            return
        self.mostrar_msg("Enviando o pedido...", "info")
        self.update_idletasks()
        try:
            r = nuvem.Conexao.criar_conta(nome, email, senha)
        except nuvem.ErroServidor as falha:
            self.mostrar_msg(str(falha))
            return
        self.montar("entrar")
        if r.get("mensagem"):
            # B1.9: o servidor diz o que fazer (ex.: confirmar o link do e-mail e depois
            # entrar direto) - mostra do jeito que veio
            self.mostrar_msg(r["mensagem"], "ok")
            return
        if r.get("status") == "ativo":          # B1.7: conta ja liberada, sem aprovacao
            self.mostrar_msg("Conta criada. Já pode entrar com o seu e-mail e a senha.", "ok")
            return
        self.mostrar_msg("Pedido enviado para a %s. Assim que o administrador aprovar, "
                         "entre com o seu e-mail e a senha." % r.get("empresa_nome", "empresa"),
                         "ok")


class DialogEntrar(DialogoBase):
    """Login quando a sessao vence no meio do trabalho."""

    def __init__(self, parent):
        self.conexao = None
        super().__init__(parent, "Entrar no WaspFiber")

    def body(self, master):
        ttk.Label(master, text="A sessão terminou. Entre de novo pra continuar (o diagrama "
                               "aberto não se perde).", wraplength=ppx(320),
                  justify="left").pack(anchor="w", pady=(0, 6))
        self.painel = PainelAcesso(master, TEMA, "TkDefaultFont", "TkDefaultFont",
                                   self._entrou, modo_unico=True)
        self.painel.pack(fill="x")
        return self.painel.foco

    def buttonbox(self):
        self._folga_do_corpo()
        self.bind("<Escape>", self.cancel)

    def _entrou(self, conexao):
        self.conexao = conexao
        self.ok()

    def validate(self):
        return self.conexao is not None


class DialogPedidos(tk.Toplevel):
    """Pedidos de acesso da empresa (so o administrador ve): aprovar / recusar."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Pedidos de acesso")
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(app)
        self.geometry("%dx%d" % (ppx(720), ppx(420)))
        t = TEMA
        tk.Label(self, text="Pedidos de acesso", bg=t["ui_fundo"], fg=t["ui_texto"],
                 font=(app.fonte_titulo, 13)).pack(anchor="w", padx=18, pady=(16, 2))
        tk.Label(self, text="Contas criadas com o e-mail da empresa. Gestor: cuida da empresa "
                            "(libera acessos). T\u00e9cnico: documenta e tamb\u00e9m exclui.",
                 bg=t["ui_fundo"], fg=t["ui_texto_fraco"], font=(app.fonte_ui, 9)).pack(
            anchor="w", padx=18)
        self.lista = ListaRolavel(self, t)
        self.lista.pack(fill="both", expand=True, padx=12, pady=12)
        self.atualizar()

    def atualizar(self):
        t = TEMA
        self.lista.limpar()
        try:
            pedidos = self.app.conexao.pedidos()
        except nuvem.ErroServidor as erro:
            tk.Label(self.lista.corpo, text=str(erro), bg=t["ui_fundo"], fg=t["ui_erro"],
                     wraplength=ppx(480), justify="left").pack(anchor="w", padx=8, pady=8)
            return
        if not pedidos:
            tk.Label(self.lista.corpo, text="Nenhum pedido aguardando.", bg=t["ui_fundo"],
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 10)).pack(pady=30)
        for p in pedidos:
            linha = tk.Frame(self.lista.corpo, bg=t["ui_painel"], highlightthickness=1,
                             highlightbackground=t["ui_borda"])
            linha.pack(fill="x", pady=3)
            textos = tk.Frame(linha, bg=t["ui_painel"])
            textos.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            tk.Label(textos, text=p["nome"], bg=t["ui_painel"], fg=t["ui_texto"],
                     font=(self.app.fonte_titulo, 10), anchor="w").pack(anchor="w")
            tk.Label(textos, text="%s   ·   pediu em %s" % (p["email"], p["criado_em"]),
                     bg=t["ui_painel"], fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 8),
                     anchor="w").pack(anchor="w")
            nix_ui.BotaoIcone(linha, t, "x", texto="Recusar",
                              comando=lambda e=p["email"]: self.decidir(e, False)).pack(
                side="right", padx=(0, 8))
            nix_ui.BotaoIcone(linha, t, "check", texto="Liberar gestor",
                              comando=lambda e=p["email"]: self.decidir(e, True, "gestor")).pack(
                side="right", padx=4)
            nix_ui.BotaoIcone(linha, t, "check", texto="Liberar t\u00e9cnico", variante="acento",
                              comando=lambda e=p["email"]: self.decidir(e, True, "tecnico")).pack(
                side="right", padx=4)
        self.lista.ligar_roda()

    def decidir(self, email, aprovar, papel="tecnico"):
        if not aprovar and not messagebox.askyesno(
                "Recusar pedido", "Recusar o acesso de %s? A conta pedida e apagada." % email,
                parent=self):
            return
        try:
            self.app.conexao.decidir_pedido(email, aprovar, papel)
        except nuvem.ErroServidor as erro:
            messagebox.showwarning("Pedidos de acesso", str(erro), parent=self)
        self.atualizar()
        if self.app.tela_inicio.visivel():
            self.app.tela_inicio.atualizar_pedidos()


# B0.85: abas da tela inicial - categoria: (titulo da aba, botao de criar, icone)
ABAS_INICIO = {"cidade": ("Cidades", "Nova cidade", "building-2"),
               "backbone": ("Backbone", "Novo backbone", "network")}


def categoria_de(grupo):
    """'cidade' ou 'backbone' (cidades de antes da B0.85 nao tem o campo)."""
    return "backbone" if (grupo or {}).get("categoria") == "backbone" else "cidade"


class TelaInicio(tk.Frame):
    """Primeira tela do programa (B0.39: tudo no SERVIDOR). Sem sessao, mostra
    o login; depois, as cidades da empresa e os diagramas (POP / CEO / CTO)
    de cada uma - ou cadastrar uma cidade / um diagrama novo. Fica por cima
    do editor e some quando um diagrama e aberto."""

    def __init__(self, app):
        t = TEMA
        super().__init__(app, bg=t["ui_fundo"])
        self.app = app
        self.cidade = None
        self._municipios = {}       # B0.51: cidades de cada estado (do servidor)
        self._itens_mapa = []
        self.cidades = []
        self.itens = []
        self.linhas_cidade = {}
        self.linhas_diagrama = {}
        self.diagrama_escolhido = None
        BotaoIcone = nix_ui.BotaoIcone
        fonte, titulo = app.fonte_ui, app.fonte_titulo
        profundo = t["ui_profundo"]

        # ----- cabecalho -----
        topo = self.topo = tk.Frame(self, bg=t["ui_painel"])
        marca_wordmark(topo, t, titulo, fonte, tamanho_logo=40, subtitulo=False).pack(side="left", padx=18)
        BotaoIcone(topo, t, "circle-help", texto="Como usar",
                   comando=app.acao_ajuda).pack(side="right", padx=(0, 18))
        BotaoIcone(topo, t, "settings-2", texto="Configurações",
                   comando=app.acao_configuracoes).pack(side="right", padx=(0, 6))
        self.linha_topo = tk.Frame(self, bg=t["ui_borda"], height=1)

        self.corpo = tk.Frame(self, bg=t["ui_fundo"])

        # ----- coluna das cidades -----
        esquerda = tk.Frame(self.corpo, bg=t["ui_fundo"], width=ppx(248))
        esquerda.pack(side="left", fill="y")
        esquerda.pack_propagate(False)
        # B0.85: abas Cidades / Backbone (cada uma guarda os seus diagramas)
        self.aba = nuvem.ler_sessao().get("ultima_aba", "cidade")
        if self.aba not in ABAS_INICIO:
            self.aba = "cidade"
        self.todas = []
        cab = tk.Frame(esquerda, bg=t["ui_fundo"])
        cab.pack(fill="x", padx=(12, 10), pady=(15, 12))
        self.abas = {}
        for chave, (texto, _, _) in ABAS_INICIO.items():
            caixa = tk.Frame(cab, bg=t["ui_fundo"], cursor="hand2")
            caixa.pack(side="left", padx=(0, 4))
            rotulo = tk.Label(caixa, text=texto, bg=t["ui_fundo"], fg=t["ui_texto"],
                              font=(titulo, 10), padx=6, pady=5, cursor="hand2")
            rotulo.pack()
            traco = tk.Frame(caixa, height=2, bg=t["ui_fundo"])
            traco.pack(fill="x", padx=6)
            for w in (caixa, rotulo):
                w.bind("<Button-1>", lambda _e, c=chave: self.trocar_aba(c))
            self.abas[chave] = (rotulo, traco)
        BotaoIcone(cab, t, "rotate-cw", dica="Atualizar (buscar de novo no servidor)",
                   comando=self.atualizar).pack(side="right")
        botoes = tk.Frame(esquerda, bg=t["ui_fundo"])
        botoes.pack(fill="x", padx=16, pady=(0, 8))
        self.bt_novo_grupo = BotaoIcone(botoes, t, "plus", texto=ABAS_INICIO[self.aba][1],
                                        variante="suave", comando=self.nova_cidade)
        self.bt_novo_grupo.pack(fill="x")
        self._pintar_abas()
        self.lista_cidades = ListaRolavel(esquerda, t)
        self.lista_cidades.pack(fill="both", expand=True, padx=(10, 8))

        # quadro do servidor: onde esta conectado, quem e, envios pendentes
        rodape = tk.Frame(esquerda, bg=t["ui_painel"])
        rodape.pack(fill="x", side="bottom", before=cab)
        tk.Frame(rodape, bg=t["ui_borda"], height=1).pack(fill="x")
        dentro = tk.Frame(rodape, bg=t["ui_painel"])
        dentro.pack(fill="x", padx=16, pady=12)
        linha = tk.Frame(dentro, bg=t["ui_painel"])
        linha.pack(fill="x")
        self.lbl_servidor_titulo = tk.Label(linha, text="●  Conectado", bg=t["ui_painel"],
                                            fg=t["ui_ok"], font=(titulo, 9))
        self.lbl_servidor_titulo.pack(side="left")
        self.bt_sair = BotaoIcone(linha, t, "x", texto="Sair", comando=self.sair)
        self.bt_sair.pack(side="right")
        self.lbl_empresa = tk.Label(dentro, text="", bg=t["ui_painel"], fg=t["ui_texto"],
                                    font=(titulo, 10), anchor="w", justify="left", wraplength=ppx(212))
        self.lbl_empresa.pack(anchor="w", pady=(2, 0))
        self.lbl_servidor = tk.Label(dentro, text="", bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                                     font=(fonte, 8), anchor="w", justify="left", wraplength=ppx(212))
        self.lbl_servidor.pack(anchor="w")
        self.bt_pedidos = BotaoIcone(dentro, t, "circle-alert", texto="Pedidos de acesso",
                                     variante="normal", comando=lambda: DialogPedidos(self.app))
        self.quadro_pendentes = tk.Frame(dentro, bg=t["ui_painel"])
        self.lbl_pendentes = tk.Label(self.quadro_pendentes, text="", bg=t["ui_painel"],
                                      fg=t["ui_aviso"], font=(fonte, 8), anchor="w",
                                      justify="left", wraplength=ppx(200))
        self.lbl_pendentes.pack(side="left")
        BotaoIcone(self.quadro_pendentes, t, "rotate-cw", texto="Enviar",
                   comando=lambda: self.app._sincronizar(avisar=True)).pack(side="right")

        tk.Frame(self.corpo, bg=t["ui_borda"], width=1).pack(side="left", fill="y")

        # ----- area dos diagramas (mais escura) -----
        self.direita = tk.Frame(self.corpo, bg=profundo)
        self.direita.pack(side="left", fill="both", expand=True)
        self.cab_cidade = tk.Frame(self.direita, bg=profundo)
        linha_nome = tk.Frame(self.cab_cidade, bg=profundo)
        linha_nome.pack(fill="x")
        BotaoIcone(linha_nome, t, "plus", texto="Adicionar ao mapa", variante="acento",
                   dica="Adicionar local, equipamento ou poste", comando=self.novo_diagrama
                   ).pack(side="right", padx=(10, 0))
        BotaoIcone(linha_nome, t, "upload", texto="Exportar KMZ",
                   dica="Exportar locais e traçados para o Google Earth ou My Maps",
                   comando=self.exportar_kml).pack(side="right")
        BotaoIcone(linha_nome, t, "download", texto="Importar",
                   dica="Importar KML, KMZ ou um diagrama .wasp.json",
                   comando=self.importar).pack(side="right")
        edicao = tk.Frame(linha_nome, bg=profundo)
        edicao.pack(side="left", fill="x", expand=True)
        self.lbl_cidade = tk.Label(edicao, text="", bg=profundo, fg=t["ui_texto"],
                                   font=(titulo, 16), anchor="w", justify="left")
        self.lbl_cidade.pack(side="left")
        self.bt_editar_cidade = BotaoIcone(edicao, t, "pencil", dica="Editar o nome",
                                           comando=self.editar_cidade)
        self.bt_editar_cidade.pack(side="left", padx=(8, 0))
        self.bt_excluir_cidade = BotaoIcone(edicao, t, "trash-2", dica="Mover para a lixeira",
                                           comando=self.excluir_cidade)
        self.bt_excluir_cidade.pack(side="left")
        edicao.bind("<Configure>", lambda e: self.lbl_cidade.configure(wraplength=max(110, e.width - 80)))

        self.barra_diagramas = tk.Frame(self.direita, bg=profundo)
        self.resumo = tk.Frame(self.barra_diagramas, bg=profundo)
        self.bt_fonte_mapa = BotaoIcone(self.barra_diagramas, t, "map", texto="Mapa escuro",
                                        dica="Alternar entre ruas, mapa escuro e satélite",
                                        comando=self._trocar_fonte_mapa)
        self.bt_fonte_mapa.pack(side="right")
        BotaoIcone(self.barra_diagramas, t, "maximize-2", dica="Enquadrar todos no mapa",
                   comando=lambda: self.mapa_cidade.enquadrar()).pack(side="right")
        self.bt_tracados = BotaoIcone(self.barra_diagramas, t, "spline", texto="Traçados",
                                      dica="Linhas importadas de KML ou KMZ", comando=self.abrir_tracados)
        self.tracados = []
        self.resumo.pack(side="left", fill="x", expand=True)
        self.area = tk.Frame(self.direita, bg=profundo)
        self._organizar_mapa()

        # O painel lateral concentra lista e fotos. O mapa mantém o enquadramento
        # entre o primeiro e o segundo clique, mesmo quando o local tem imagens.
        painel = t["ui_painel"]
        coluna = tk.Frame(self.area, bg=painel, width=ppx(330), highlightthickness=1,
                          highlightbackground=t["ui_borda"], highlightcolor=t["ui_borda"])
        coluna.pack(side="right", fill="y", padx=(14, 0))
        coluna.pack_propagate(False)
        cab_lista = tk.Frame(coluna, bg=painel)
        cab_lista.pack(fill="x", padx=(14, 8), pady=8)
        self.titulo_lista = tk.Label(cab_lista, text="Locais", bg=painel,
                                     fg=t["ui_texto"], font=(titulo, 11))
        self.titulo_lista.pack(side="left")
        self.bt_abrir = BotaoIcone(cab_lista, t, "folder-open", texto="Abrir",
                                   dica="Abrir o local selecionado (Enter)", comando=self.abrir_escolhido)
        self.bt_abrir.pack(side="right")
        tk.Frame(coluna, bg=t["ui_borda"], height=1).pack(fill="x")
        self.faixa_fotos = tk.Frame(coluna, bg=painel)
        self.lista_diagramas = ListaRolavel(coluna, t, fundo=painel)
        self.lista_diagramas.pack(fill="both", expand=True)
        self._icones_mapa = icones_do_mapa()
        pilha = tk.Frame(self.area, bg=profundo)
        pilha.pack(side="left", fill="both", expand=True)
        self._fotos_faixa = {}
        self.mapa_cidade = mapa.MapaWidget(
            pilha, t, largura=ppx(500), altura=ppx(380), modo="ver",
            ao_escolher=self._escolheu_no_mapa,
            ao_abrir=lambda did: self.abrir_item(did),
            icones=self._icones_mapa.get, cores=COR_LOCAL,
            ao_escolher_linha=self._escolheu_cabo,
            ao_clicar_marcador=self._clicou_no_pino)
        self.mapa_cidade.pack(side="left", fill="both", expand=True)
        self._mostrar_fonte_mapa()

        # mensagem no lugar da lista (sem cidades / sem conexao)
        self.aviso = tk.Frame(self.direita, bg=profundo)
        self.aviso_titulo = tk.Label(self.aviso, text="", bg=profundo, fg=t["ui_texto"],
                                     font=(titulo, 15))
        self.aviso_titulo.pack()
        self.aviso_texto = tk.Label(self.aviso, text="", bg=profundo, fg=t["ui_texto_fraco"],
                                    font=(fonte, 9), justify="center")
        self.aviso_texto.pack(pady=(8, 18))
        self.aviso_botoes = tk.Frame(self.aviso, bg=profundo)
        self.aviso_botoes.pack()

        # A marca ocupa uma coluna própria. A outra rola quando o cadastro
        # ou a mensagem de validação não cabem numa tela de pouca altura.
        self.login = tk.Frame(self, bg=painel)
        marca = tk.Canvas(self.login, bg=profundo, highlightthickness=0, bd=0)
        marca.place(x=0, y=0, relwidth=0.44, relheight=1)
        marca.bind("<Configure>", self._identidade)
        links = tk.Frame(marca, bg=profundo)
        links.place(relx=0.5, rely=0.92, anchor="center")
        BotaoIcone(links, t, "settings-2", texto="Configurações",
                   comando=app.acao_configuracoes).pack(side="left", padx=4)
        BotaoIcone(links, t, "circle-help", texto="Como usar",
                   comando=app.acao_ajuda).pack(side="left", padx=4)
        acesso = ListaRolavel(self.login, t, fundo=painel)
        acesso.place(relx=0.44, y=0, relwidth=0.56, relheight=1)
        self.form = PainelAcesso(acesso.corpo, t, fonte, titulo, self._entrou)
        self.form.pack()
        def alinhar(_evento):
            altura = max(16, (acesso.winfo_height() - self.form.winfo_reqheight()) // 2)
            self.form.pack_configure(pady=altura)
        acesso.bind("<Configure>", alinhar, add="+")
        self.form.bind("<Configure>", alinhar, add="+")
        acesso.ligar_roda()
        self.bind_all("<Return>", self._enter, add="+")

    def _identidade(self, evento):
        """Feixe de fibras com terminações, separado dos campos do formulário."""
        c, w, h = evento.widget, evento.width, evento.height
        c.delete("all")
        fundo, tinta = TEMA["ui_profundo"], TEMA["ui_acento"]
        for i in range(6):
            y = int(h * .70) + ppx(8 * i)
            x = int(w * .47) - ppx(4 * i)
            ponta = int(w * .70) + ppx((5 - i) * 18)
            desvio = ppx(36)
            cor = misturar(fundo, tinta, .24 + .055 * i)
            c.create_line(0, y, x, y, x + desvio, y + desvio, ponta, y + desvio,
                          width=ppx(2), fill=cor)
            c.create_oval(ponta - ppx(3), y + desvio - ppx(3), ponta + ppx(3), y + desvio + ppx(3),
                          fill=tinta, outline=fundo)
        c.create_image(w / 2, h * .38, image=nix_ui.logo_emblema())
        c.create_text(w / 2, h * .38 + ppx(125), text=APP_NOME, font=(self.app.fonte_titulo, 25),
                      fill=TEMA["ui_texto"])
        c.create_text(w / 2, h * .38 + ppx(162), text="Documentação de redes ópticas",
                      fill=TEMA["ui_texto_fraco"], font=(self.app.fonte_ui, 11))

    # ---------------- estado ----------------
    @property
    def conexao(self):
        return self.app.conexao

    def mostrar(self):
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()
        self.atualizar()

    def visivel(self):
        return bool(self.place_info())

    def _mostrar_login(self, mensagem=""):
        self.corpo.pack_forget()
        self.topo.pack_forget()
        self.linha_topo.pack_forget()
        self.login.pack(fill="both", expand=True)
        if self.form.modo != "entrar":
            self.form.montar("entrar")
        self.form.mostrar_msg(mensagem)
        self.after(50, lambda: self.form.foco.focus_set())

    def _entrou(self, conexao):
        self.app.conexao = conexao
        self.app.after(300, self.app._sincronizar)
        self.atualizar()

    def sair(self):
        if self.conexao and nuvem.pendentes():
            if not messagebox.askyesno(
                    "Sair", "Ainda há diagramas aguardando envio pro servidor. Eles continuam "
                            "guardados neste computador e são enviados no próximo login.\n\n"
                            "Sair mesmo assim?"):
                return
        if self.conexao:
            self.conexao.sair()
        self.app.conexao = None
        self.cidade = None
        self.atualizar()

    def _chamar(self, funcao, titulo="Servidor"):
        """Chama o servidor; trata sessao vencida e falta de conexao.
        Devolve (ok, resultado)."""
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            return True, funcao()
        except nuvem.ErroServidor as erro:
            if erro.status == 401:
                self.app.conexao = None
                self._mostrar_login(str(erro))
            elif erro.sem_conexao:
                self._mostrar_aviso("Sem conexão com o servidor", str(erro) +
                                    "\nConfira a rede (ou a VPN) e tente de novo.",
                                    [("rotate-cw", "Tentar de novo", self.atualizar)])
            else:
                messagebox.showwarning(titulo, str(erro))
            return False, None
        finally:
            self.configure(cursor="")

    # ---------------- dados ----------------
    def atualizar(self):
        if not self.conexao:
            self._mostrar_login()
            return
        self.login.pack_forget()
        if not self.corpo.winfo_manager():
            self.topo.pack(fill="x", ipady=7)
            self.linha_topo.pack(fill="x")
            self.corpo.pack(fill="both", expand=True)
        info = self.conexao.info
        self.lbl_empresa.configure(text="%s  ·  %s" % (info.get("empresa_nome") or info.get("empresa", ""),
                                                       info.get("nome") or info.get("usuario", "")))
        self.lbl_servidor.configure(text=info.get("usuario", ""))
        self.atualizar_pendentes()
        self.atualizar_pedidos()
        ok, todas = self._chamar(self.conexao.cidades)
        if not ok:
            return
        self.todas = todas
        self._listar_aba()

    def _pintar_abas(self):
        t = TEMA
        for chave, (rotulo, traco) in self.abas.items():
            ativa = chave == self.aba
            qtd = len([c for c in self.todas if categoria_de(c) == chave])
            rotulo.configure(text="%s%s" % (ABAS_INICIO[chave][0], "  %d" % qtd if qtd else ""),
                             fg=t["ui_acento"] if ativa else t["ui_texto_fraco"])
            traco.configure(bg=t["ui_acento"] if ativa else t["ui_fundo"])

    def trocar_aba(self, chave):
        """B0.85: Cidades <-> Backbone."""
        if chave == self.aba or chave not in ABAS_INICIO:
            return
        self.aba = chave
        s = nuvem.ler_sessao()
        s["ultima_aba"] = chave
        nuvem.gravar_sessao(s)
        self.cidade = None
        self.bt_novo_grupo.configure(text=ABAS_INICIO[chave][1])
        if self.conexao:
            self._listar_aba()

    def _listar_aba(self):
        lista = [c for c in self.todas if categoria_de(c) == self.aba]
        icone = ABAS_INICIO[self.aba][2]
        self._pintar_abas()
        self.cidades = lista
        self.lista_cidades.limpar()
        self.linhas_cidade = {}
        for cidade in lista:
            qtd = cidade.get("diagramas", 0)
            linha = LinhaLista(self.lista_cidades.corpo, TEMA, icone, cidade["titulo"],
                               "%d diagrama%s" % (qtd, "" if qtd == 1 else "s"),
                               ao_clicar=lambda c=cidade: self.escolher_cidade(c),
                               ao_duplo=lambda c=cidade: self.escolher_cidade(c),
                               fonte=self.app.fonte_ui, fonte_titulo=self.app.fonte_titulo)
            linha.pack(fill="x", pady=1)
            self.linhas_cidade[cidade["id"]] = linha
        self.lista_cidades.ligar_roda()
        if not lista:
            self.cidade = None
            if self.aba == "backbone":
                self._mostrar_aviso("Nenhum backbone ainda",
                                    "O backbone guarda os diagramas da rede que liga as cidades "
                                    "(POPs e caixas de emenda do trecho),\nseparados dos diagramas "
                                    "de cada cidade. Tudo fica no servidor.",
                                    [("plus", "Novo backbone", self.nova_cidade)])
            else:
                self._mostrar_aviso("Comece cadastrando uma cidade",
                                    "Cada cidade guarda os diagramas dos POPs, caixas de emenda "
                                    "e CTOs dela.\nTudo fica no servidor: a equipe toda vê as "
                                    "mesmas cidades.",
                                    [("plus", "Nova cidade", self.nova_cidade)])
            return
        ultima = nuvem.ler_sessao().get(self._chave_ultima())
        escolhida = next((c for c in lista if self.cidade and c["id"] == self.cidade["id"]), None) \
            or next((c for c in lista if c["id"] == ultima), None) or lista[0]
        self.escolher_cidade(escolhida, registrar=False)

    def atualizar_pedidos(self):
        """Administrador da empresa: botao com quantos pedidos de acesso esperam."""
        if not self._admin():
            self.bt_pedidos.pack_forget()
            return
        try:
            qtd = len(self.conexao.pedidos())
        except nuvem.ErroServidor:
            qtd = 0
        self.bt_pedidos.configure(text="Pedidos de acesso (%d)" % qtd if qtd
                                  else "Pedidos de acesso")
        self.bt_pedidos.variante = "acento" if qtd else "normal"
        self.bt_pedidos._sair()
        self.bt_pedidos.pack(anchor="w", pady=(8, 0))

    def atualizar_pendentes(self):
        qtd = len(nuvem.pendentes())
        if qtd:
            self.lbl_pendentes.configure(text="%d diagrama%s aguardando envio" % (
                qtd, "" if qtd == 1 else "s"))
            self.quadro_pendentes.pack(fill="x", pady=(8, 0))
        else:
            self.quadro_pendentes.pack_forget()

    def _mostrar_aviso(self, titulo, texto, botoes):
        for parte in (self.cab_cidade, self.barra_diagramas, self.area):
            parte.pack_forget()
        self.aviso_titulo.configure(text=titulo)
        self.aviso_texto.configure(text=texto)
        for filho in self.aviso_botoes.winfo_children():
            filho.destroy()
        for i, (icone, texto_bt, comando) in enumerate(botoes):
            nix_ui.BotaoIcone(self.aviso_botoes, TEMA, icone, texto=texto_bt,
                              variante="acento" if i == 0 else "normal",
                              comando=comando).pack(side="left", padx=3)
        self.aviso.place(relx=0.5, rely=0.45, anchor="center")

    def _organizar_mapa(self):
        self.cab_cidade.pack(fill="x", padx=18, pady=(14, 2))
        self.barra_diagramas.pack(fill="x", padx=18, pady=(0, 8))
        self.area.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _esconder_aviso(self):
        self.aviso.place_forget()
        if not self.cab_cidade.winfo_ismapped():
            self._organizar_mapa()

    def _chave_ultima(self):
        return "ultimo_backbone" if self.aba == "backbone" else "ultima_cidade"

    def _nome_grupo(self):
        """'a cidade' / 'o backbone' (pras mensagens)."""
        return "o backbone" if categoria_de(self.cidade or {}) == "backbone" else "a cidade"

    def escolher_cidade(self, cidade, registrar=True):
        self.cidade = cidade
        if registrar:
            s = nuvem.ler_sessao()
            s[self._chave_ultima()] = cidade["id"]
            nuvem.gravar_sessao(s)
        for chave, linha in self.linhas_cidade.items():
            linha.marcar(chave == cidade["id"])
        self._esconder_aviso()
        self.lbl_cidade.configure(text=cidade["titulo"])
        if self._pode_excluir():
            self.bt_excluir_cidade.pack(side="left")
        else:
            self.bt_excluir_cidade.pack_forget()
        self.listar_diagramas()

    def _montar_resumo(self, itens):
        t = TEMA
        profundo = t["ui_profundo"]
        for filho in self.resumo.winfo_children():
            filho.destroy()
        if not itens:
            tk.Label(self.resumo, text="Nenhum diagrama ainda", bg=profundo,
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 9)).pack(side="left")
            return
        for tipo in ("POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE"):
            qtd = len([i for i in itens if i["tipo"] == tipo])
            if qtd:
                Selo(self.resumo, tipo, cor_do_local(tipo), profundo,
                     self.app.fonte_ui).pack(side="left")
                tk.Label(self.resumo, text=str(qtd), bg=profundo, fg=t["ui_texto"],
                         font=(self.app.fonte_ui, 9)).pack(side="left", padx=(3, 10))
        outros = len([i for i in itens if i["tipo"] not in COR_LOCAL])
        if outros:
            tk.Label(self.resumo, text="%d sem tipo" % outros, bg=profundo,
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 9)).pack(side="left",
                                                                               padx=(0, 14))
        sem_local = len([i for i in itens if not i["tem_coordenada"] and not i["erro"]])
        if sem_local:
            tk.Label(self.resumo, text="%d sem GPS" % sem_local, bg=profundo,
                     fg=t["ui_aviso"], font=(self.app.fonte_ui, 9)).pack(side="left")

    def listar_diagramas(self):
        t = TEMA
        self.lista_diagramas.limpar()
        self.linhas_diagrama = {}
        self.diagrama_escolhido = None
        self._mostrar_faixa_fotos(None)
        ok, itens = self._chamar(lambda: self.conexao.diagramas(self.cidade["id"]))
        if not ok:
            return
        self.itens = resolver_postes(itens)
        self.tracados = self._buscar_tracados()
        self._montar_resumo(itens)
        self._remontar_lista(itens)
        self._atualizar_mapa(itens)

    def _buscar_tracados(self):
        """B0.89: linhas da cidade (servidor antigo: nenhuma)."""
        try:
            tracados = self.conexao.tracados(self.cidade["id"])
        except nuvem.ErroServidor:
            tracados = []
        if tracados:
            self.bt_tracados.configure(text="Traçados (%d)" % len(tracados))
            self.bt_tracados.pack(side="right", before=self.resumo)
        else:
            self.bt_tracados.pack_forget()
        return tracados

    def _remontar_lista(self, itens):
        t = TEMA
        self.lista_diagramas.limpar()
        self.titulo_lista.configure(text="Locais   %d" % len(itens))
        self.linhas_diagrama = {}
        if not itens:
            caixa = tk.Frame(self.lista_diagramas.corpo, bg=t["ui_painel"])
            caixa.pack(fill="x", pady=(4, 0))
            tk.Label(caixa, text="Nenhum diagrama %s ainda" % (
                         "neste backbone" if categoria_de(self.cidade) == "backbone" else "nesta cidade"),
                     bg=t["ui_painel"],
                     fg=t["ui_texto"], font=(self.app.fonte_titulo, 11)).pack(pady=(26, 4))
            tk.Label(caixa, text="Adicione o POP, uma CEO ou uma CTO,\nou importe um KML/KMZ do Google Earth.",
                     bg=t["ui_painel"], fg=t["ui_texto_fraco"], justify="center",
                     font=(self.app.fonte_ui, 9)).pack(pady=(0, 14))
            nix_ui.BotaoIcone(caixa, t, "plus", texto="Adicionar ao mapa", variante="acento",
                              comando=self.novo_diagrama).pack(pady=(0, 6))
            nix_ui.BotaoIcone(caixa, t, "download", texto="Importar KML / KMZ",
                              comando=self.importar).pack(pady=(0, 26))
        titulos = {i["id"]: i["titulo"] for i in itens}
        for item in itens:
            partes = []
            if item.get("poste") and not item["erro"]:
                # B1.8: preso num poste - a localizacao e a dele
                partes.append("no poste %s" % titulos.get(item["poste"], "?"))
            elif item.get("junto_de") and not item["erro"]:
                partes.append("no mesmo lugar do poste %s" % titulos.get(item["junto_de"], "?"))
            if item["erro"]:
                partes.append(item["erro"])
            elif item["tipo"] == "POSTE":
                no_poste = no_lugar_do_poste(item)
                partes.append(("%s: %s" % (quantos(len(no_poste), "equipamento").replace(" ", "\u00a0"),
                                           ", ".join(e["titulo"] for e in no_poste[:4])
                                           + (", ..." if len(no_poste) > 4 else "")))
                              if no_poste else "nenhum equipamento no poste")
                if not item["tem_coordenada"]:
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", "\u00a0"))
            elif sem_diagrama(item):
                # B0.88: reserva / falha - mostra o comeco da observacao
                obs = (item.get("observacao") or "").strip().splitlines()
                partes.append((obs[0][:60] + ("..." if len(obs[0]) > 60 or len(obs) > 1 else ""))
                              if obs else "sem observação")
                if not item["tem_coordenada"] and not item.get("poste"):
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", "\u00a0"))
            else:
                if item["endereco"]:
                    partes.append(item["endereco"])
                # espaco inseparavel: quebra no "·", nunca entre "25" e "fusões"
                partes.append("%s  ·  %s" % (
                    quantos(item["equipamentos"], "equipamento").replace(" ", "\u00a0"),
                    quantos(item["fusoes"], "fusão", "fusões").replace(" ", "\u00a0")))
                if not item["tem_coordenada"]:
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", " "))
            if nuvem.pendente_de(self.cidade["id"], item["id"]):
                partes.append("alterações deste PC aguardando envio")
            quando = _quando(item["modificado"])
            if item.get("alterado_por"):
                quando += "  ·  por %s" % item["alterado_por"]
            cor_tipo = cor_do_local(item["tipo"])
            selo = (item["tipo"], cor_tipo) if cor_tipo else None
            linha = LinhaLista(self.lista_diagramas.corpo, t,
                               ICONE_LOCAL.get(item["tipo"], "file-text"), item["titulo"],
                               "  ·  ".join(partes) + "\n" + quando, "",
                               ao_clicar=lambda i=item: self._escolher_diagrama(i, no_mapa=True,
                                                                                da_lista=True),
                               ao_duplo=lambda i=item: self._abrir_da_lista(i),
                               fonte=self.app.fonte_ui, fonte_titulo=self.app.fonte_titulo,
                               estilo="cartao", selo=selo,
                               cor_icone=cor_tipo,
                               acoes=self._acoes_diagrama(item))
            linha.pack(fill="x")
            tk.Frame(self.lista_diagramas.corpo, bg=t["ui_borda"], height=1).pack(fill="x", padx=(44, 12))
            self.linhas_diagrama[item["id"]] = linha
        self.lista_diagramas.ligar_roda()

    # ---------------- editar / excluir (B0.45) ----------------
    def _admin(self):
        # B0.51: gestor liberado no programa pode o mesmo que o admin
        return bool(self.conexao and self.conexao.info.get("papel") in ("admin", "gestor"))

    def _pode_excluir(self):
        # B0.92: todo usuario da empresa exclui cidade, local e tracado (vai pra lixeira)
        return bool(self.conexao)

    def _acoes_diagrama(self, item):
        acoes = [("image", "Fotos e observação", lambda i=item: self.abrir_fotos(i))]
        if item.get("tipo") == "POSTE":
            acoes.insert(0, ("box", "Equipamentos do poste", lambda i=item: self.abrir_poste(i)))
        if item.get("poste"):
            # B1.8: preso no poste - a localizacao e a do poste
            acoes.append(("x", "Tirar do poste", lambda i=item: self.tirar_do_poste(i)))
        elif item.get("tipo") in TIPOS_NO_POSTE and any(i.get("tipo") == "POSTE" for i in self.itens):
            acoes.append(("local-poste", "Colocar num poste", lambda i=item: self.colocar_no_poste(i)))
        if sem_diagrama(item) and not item.get("poste"):
            acoes.append(("map-pin", "Marcar no mapa", lambda i=item: self.marcar_no_mapa(i)))
        acoes.append(("pencil", "Renomear", lambda i=item: self.renomear_diagrama(i)))
        if self._pode_excluir():
            acoes.append(("trash-2", "Excluir", lambda i=item: self.excluir_diagrama(i)))
        return acoes

    def editar_cidade(self):
        if not self.cidade:
            return
        if categoria_de(self.cidade) == "backbone":
            nome = perguntar_texto("Renomear backbone", "Novo nome do backbone:", self.app,
                                   initialvalue=self.cidade.get("nome") or self.cidade["titulo"])
            if not nome or not nome.strip() or nome.strip() == self.cidade.get("nome"):
                return
            cid = self.cidade["id"]
            ok, grupo = self._chamar(lambda: self.conexao.renomear_cidade(cid, nome.strip(), ""),
                                     "Renomear backbone")
            if ok:
                self.cidade = grupo
                self.atualizar()
            return
        dialogo = DialogNovaCidade(self.app, self.cidade, self._buscar_municipios, self._ir_para_area,
                                   self._ufs_atendidas())
        if not dialogo.resultado:
            self._atualizar_mapa(self._itens_mapa)      # desistiu: o mapa volta
            return
        nome, uf = dialogo.resultado
        cid = self.cidade["id"]
        ok, cidade = True, self.cidade
        if (nome, uf) != (self.cidade.get("nome"), self.cidade.get("uf")):
            ok, cidade = self._chamar(lambda: self.conexao.renomear_cidade(cid, nome, uf), "Editar cidade")
        if ok:
            self.cidade = cidade
            self.atualizar()

    def _ufs_atendidas(self):
        """(B0.52) estados que aparecem ao criar cidade (do servidor; sem rede = todos)"""
        if "_ufs" not in self._municipios:
            try:
                self._municipios["_ufs"] = self.conexao.ufs_municipios() or None
            except Exception:
                return None
        return self._municipios["_ufs"]

    def _buscar_municipios(self, uf):
        """(B0.51) cidades do estado (lista do servidor, guardada enquanto o programa roda)"""
        if uf not in self._municipios:
            self._municipios[uf] = self.conexao.municipios(uf)
        return self._municipios[uf]

    def _ir_para_area(self, bbox):
        """(B0.51) escolheu a cidade no dialogo: o mapa vai pra ela"""
        self._vez_mapa = getattr(self, "_vez_mapa", 0) + 1   # cancela a busca pelo nome
        self.mapa_cidade.aviso = ""
        self.mapa_cidade.mostrar_area(bbox)

    def excluir_cidade(self):
        if not self.cidade:
            return
        qtd = len(self.itens)
        nome = self._nome_grupo()          # "a cidade" / "o backbone"
        if not messagebox.askyesno(
                "Excluir", "Excluir %s %s%s?\n\n%s sai da lista de todo mundo da empresa e vai pra "
                "lixeira do servidor (da pra recuperar pelo administrador do servidor)."
                % (nome, self.cidade["titulo"],
                   (" e os %d diagrama%s %s" % (qtd, "" if qtd == 1 else "s",
                                                "dele" if nome.startswith("o ") else "dela"))
                   if qtd else "", "Ele" if nome.startswith("o ") else "Ela")):
            return
        ok, _ = self._chamar(lambda: self.conexao.excluir_cidade(self.cidade["id"]), "Excluir")
        if ok:
            for item in self.itens:
                nuvem.tirar_da_fila(self.cidade["id"], item["id"])
            self.cidade = None
            self.atualizar()

    def renomear_diagrama(self, item):
        nome = perguntar_texto("Renomear", "Novo nome do %s:" % (item["tipo"] or "diagrama"),
                               self.app, initialvalue=item["titulo"])
        if not nome or not nome.strip() or nome.strip() == item["titulo"]:
            return
        ok, _ = self._chamar(lambda: self.conexao.renomear_diagrama(self.cidade["id"], item["id"],
                                                                     nome.strip()), "Renomear")
        if ok:
            self.listar_diagramas()

    def excluir_diagrama(self, item):
        no_poste = (item.get("no_poste") or []) if item.get("tipo") == "POSTE" else []
        aviso_poste = ("\n\n%s ficam no lugar onde o poste está, sem o vínculo."
                       % quantos(len(no_poste), "equipamento preso nele", "equipamentos presos nele")
                       if no_poste else "")
        if not messagebox.askyesno(
                "Excluir", "Excluir o %s \"%s\"?\n\nEle vai pra lixeira do servidor (da pra "
                           "recuperar pelo administrador do servidor).%s"
                % (mapa.ROTULO_TIPO_LOCAL.get(item["tipo"]) or item["tipo"] or "diagrama", item["titulo"],
                   aviso_poste)):
            return
        for e in no_poste:
            # B1.8: solta antes, na coordenada atual do poste
            preso = self._item(e["id"])
            if preso is not None and not self.tirar_do_poste_sem_listar(preso):
                return
        ok, _ = self._chamar(lambda: self.conexao.excluir_diagrama(self.cidade["id"], item["id"]),
                             "Excluir")
        if ok:
            nuvem.tirar_da_fila(self.cidade["id"], item["id"])
            self.listar_diagramas()

    # ---------------- mapa da cidade (B0.44) ----------------
    def _escolheu_cabo(self, lid, x, y):
        if lid.startswith("tr|"):
            return self._escolheu_tracado(lid[3:], x, y)
        info = getattr(self, "_cabos_mapa", {}).get(lid)
        if not info:
            return
        da, ta, db, tb, cabo, enl = info
        m = float(enl.get("metros") or 0)
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="%s  -  %s fibras  -  %s" % (cabo.get("nome"), cabo.get("fibras"),
                                                             ("%.2f km" % (m / 1000)) if m >= 1000 else "%.0f m" % m),
                         state="disabled")
        menu.add_separator()
        menu.add_command(label="Alterar traçado...", command=lambda: self.alterar_rota_cabo(lid))
        menu.add_separator()
        menu.add_command(label="Abrir %s" % ta, command=lambda: self.app.abrir_diagrama(self.cidade, da))
        menu.add_command(label="Abrir %s" % tb, command=lambda: self.app.abrir_diagrama(self.cidade, db))
        menu.tk_popup(x, y)

    def _marcadores_da_cidade(self, menos=()):
        """B0.90: os locais da cidade, pra servir de referencia ao alterar um tracado."""
        return [{"id": i["id"], "lat": i.get("lat"), "lon": i.get("lon"), "tipo": i["tipo"],
                 "titulo": i["titulo"]} for i in getattr(self, "_itens_mapa", None) or []
                if i["id"] not in menos and i.get("lat") is not None and i.get("lon") is not None]

    def alterar_rota_cabo(self, lid):
        """B0.90: mexer na rota de um cabo entre locais direto do mapa da cidade.
        Grava a rota (e a metragem) nos dois diagramas, como ao ligar o cabo."""
        info = getattr(self, "_cabos_mapa", {}).get(lid)
        if not info or not self.cidade:
            return False
        da, ta, db, tb, cabo, enl = info
        cid = self.cidade["id"]
        ok, docs = self._chamar(lambda: (self.conexao.abrir(cid, da), self.conexao.abrir(cid, db)),
                                "Alterar traçado")
        if not ok:
            return False
        doc_a, doc_b = docs

        def enlace_de(doc, cabo_id):
            eq = next((e for e in doc["conteudo"].get("equipamentos") or [] if e.get("id") == cabo_id), None)
            return (eq or {}).get("enlace")

        enl_a, enl_b = enlace_de(doc_a, cabo.get("id")), enlace_de(doc_b, enl.get("cabo"))
        if not enl_a or not enl_b:
            messagebox.showwarning("Alterar traçado", "Este cabo não está mais ligado nos dois locais. "
                                   "Abra o diagrama e ligue o cabo de novo.")
            return False
        la, lb = doc_a["conteudo"].get("local") or {}, doc_b["conteudo"].get("local") or {}
        if la.get("lat") is None or lb.get("lat") is None:
            messagebox.showwarning("Alterar traçado", "Os dois locais precisam estar marcados no mapa.")
            return False
        origem = {"lat": la["lat"], "lon": la["lon"], "tipo": la.get("tipo"), "titulo": la.get("nome") or ta}
        destino = {"lat": lb["lat"], "lon": lb["lon"], "tipo": lb.get("tipo"), "titulo": lb.get("nome") or tb}
        rota = [tuple(p) for p in enl_a.get("rota") or []]
        # a rota de A comeca em A; se veio ao contrario (dado antigo), desvira
        if len(rota) >= 2 and distancia_rota([rota[0], (origem["lat"], origem["lon"])]) > \
                distancia_rota([rota[-1], (origem["lat"], origem["lon"])]):
            rota.reverse()
        d = DialogRotaCabo(self.app, origem, destino, rota,
                           titulo="Alterar traçado: %s (%s → %s)" % (cabo.get("nome") or "cabo",
                                                                     origem["titulo"], destino["titulo"]),
                           marcadores=self._marcadores_da_cidade(menos=(da, db)))
        if not d.resultado:
            return False
        pontos, metros = d.resultado
        enl_b.update(rota=[list(p) for p in reversed(pontos)], metros=metros)
        enl_a.update(rota=pontos, metros=metros)

        def gravar():
            self.conexao.salvar(cid, db, doc_b["conteudo"], doc_b["versao"])
            self.conexao.salvar(cid, da, doc_a["conteudo"], doc_a["versao"])

        ok, _ = self._chamar(gravar, "Alterar traçado")
        if ok:
            self.listar_diagramas()
        return ok

    def _atualizar_mapa(self, itens):
        self._itens_mapa = itens
        # B1.8: o que esta preso num poste nao ganha pino proprio - o pino do
        # poste mostra quantos equipamentos tem
        marcadores = [{"id": i["id"], "lat": i.get("lat"), "lon": i.get("lon"),
                       "tipo": i["tipo"], "titulo": i["titulo"],
                       "qtd": len(no_lugar_do_poste(i))}
                      for i in itens if not i.get("poste") and not i.get("junto_de")]
        self.mapa_cidade.definir_marcadores(marcadores)
        # B0.48: os cabos entre locais (cada um uma vez)
        self._cabos_mapa, feitos, linhas = {}, set(), []
        # B0.89: tracados do KML (por baixo dos cabos entre locais)
        for tr in getattr(self, "tracados", None) or []:
            linhas.append({"id": "tr|" + tr["id"], "pontos": [tuple(p) for p in tr["pontos"]],
                           "largura": 3, "cor": tr.get("cor") or kml.COR_TRACADO})
        titulos = {i["id"]: i["titulo"] for i in itens}
        for i in itens:
            for c in i.get("cabos") or []:
                enl = c.get("enlace") or {}
                chave = tuple(sorted(((i["id"], c.get("id")), (enl.get("diagrama"), enl.get("cabo")))))
                if chave in feitos or len(enl.get("rota") or []) < 2:
                    continue
                feitos.add(chave)
                lid = "%s|%s" % (i["id"], c.get("id"))
                self._cabos_mapa[lid] = (i["id"], i["titulo"], enl.get("diagrama"),
                                         titulos.get(enl.get("diagrama")) or enl.get("titulo"), c, enl)
                linhas.append({"id": lid, "pontos": [tuple(p) for p in enl["rota"]], "largura": 4})
        self.mapa_cidade.definir_linhas(linhas)
        if self.mapa_cidade.marcadores:
            self.mapa_cidade.aviso = ""
            return
        backbone = categoria_de(self.cidade or {}) == "backbone"
        self.mapa_cidade.aviso = ("Nenhum equipamento %s tem localização ainda: abra o "
                                  "diagrama e marque o local no mapa."
                                  % ("deste backbone" if backbone else "desta cidade")) if itens else ""
        self.mapa_cidade.redesenhar()
        cidade = self.cidade
        if backbone:
            return          # backbone nao e um lugar so: o mapa fica onde esta
        if cidade and cidade.get("area"):
            # B0.51: cidade da lista de municipios: o servidor ja manda a area
            self.mapa_cidade.mostrar_area(cidade["area"])
            return
        # sem nenhum ponto: centraliza na propria cidade (busca pelo nome)

        vez = self._vez_mapa = getattr(self, "_vez_mapa", 0) + 1

        def pronto(achados, erro):
            # B0.52: se o mapa ja foi levado pra outra cidade (dialogo), nao volta
            if vez != self._vez_mapa:
                return
            if not erro and achados and self.cidade is cidade and not self.mapa_cidade.marcadores:
                self.mapa_cidade.centralizar(achados[0][1], achados[0][2], 13)
        em_segundo_plano(self, lambda: mapa.buscar_endereco(cidade["titulo"], 1), pronto)

    def _escolheu_no_mapa(self, did):
        item = next((i for i in self.itens if i["id"] == did), None)
        if item:
            self._escolher_diagrama(item)
            linha = self.linhas_diagrama.get(did)
            if linha is not None:
                # rola a lista ate o cartao escolhido
                self.lista_diagramas.update_idletasks()
                total = max(1, self.lista_diagramas.corpo.winfo_height())
                self.lista_diagramas.tela.yview_moveto(max(0, (linha.winfo_y() - 20) / total))

    # B0.54: o botao roda Mapa -> Mapa escuro -> Satelite -> Mapa
    PROXIMA_FONTE = {"mapa": "escuro", "escuro": "satelite", "satelite": "mapa"}

    def _trocar_fonte_mapa(self):
        nova = self.PROXIMA_FONTE.get(self.mapa_cidade.fonte, "mapa")
        self.mapa_cidade.trocar_fonte(nova)
        mapa.gravar_config({"fonte": nova})
        self._mostrar_fonte_mapa()

    def _mostrar_fonte_mapa(self):
        # o botao diz pra onde vai
        proxima = self.PROXIMA_FONTE.get(self.mapa_cidade.fonte, "mapa")
        self.bt_fonte_mapa.configure(text=mapa.FONTES[proxima]["rotulo"])

    def _abrir_da_lista(self, item):
        """B1.11: duplo clique na lista - a ficha adiada do 1o clique nao aparece mais."""
        self._cancelar_faixa_adiada()
        self.abrir_item(item["id"])

    def _cancelar_faixa_adiada(self):
        pendente = getattr(self, "_faixa_adiada", None)
        if pendente:
            try:
                self.after_cancel(pendente)
            except tk.TclError:
                pass
        self._faixa_adiada = None

    def _escolher_diagrama(self, item, no_mapa=False, da_lista=False):
        """da_lista (B1.11): clique numa linha da lista. A ficha do local so aparece
        depois do tempo do duplo clique: se aparecesse na hora, ela empurrava a lista e
        o 2o clique caia na ficha (abria a observacao/fotos em vez do diagrama)."""
        self._cancelar_faixa_adiada()
        self.diagrama_escolhido = item["id"]
        if "titulo" not in item:
            item = self._item(self.diagrama_escolhido) or item
        for did, linha in self.linhas_diagrama.items():
            linha.marcar(did == item["id"])
        if no_mapa:
            # B1.8: o que esta num poste e mostrado pelo pino do poste
            self.mapa_cidade.escolher(item.get("poste") or item.get("junto_de") or item["id"],
                                      centralizar=True)
        if da_lista:
            def mostrar(did=item["id"]):
                self._faixa_adiada = None
                if self.diagrama_escolhido == did:
                    self._mostrar_faixa_depois_de_escolher(item, no_mapa)
            self._faixa_adiada = self.after(tempo_duplo_clique_ms(), mostrar)
            return
        self._mostrar_faixa_depois_de_escolher(item, no_mapa)

    def _mostrar_faixa_depois_de_escolher(self, item, no_mapa):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._mostrar_faixa_fotos(item)
        if no_mapa:
            # A ficha reduz a altura útil da lista. Não desloque linhas que
            # continuam visíveis, para preservar o duplo clique.
            lista = self.lista_diagramas
            linha = self.linhas_diagrama.get(item["id"])
            if linha:
                lista.update_idletasks()
                fim = linha.winfo_y() + linha.winfo_height()
                altura = lista.tela.winfo_height()
                if fim > lista.tela.canvasy(altura):
                    lista.tela.yview_moveto((fim - altura) / max(1, lista.corpo.winfo_height()))

    # ---------------- fotos do local (B0.87) ----------------
    MAX_FOTOS_FAIXA = 3

    def _mostrar_faixa_fotos(self, item):
        """Detalhes do local na base da lista, sem cobrir os marcadores."""
        if item is None:
            self._cancelar_faixa_adiada()     # B1.11: lista recarregada / saiu da cidade
        t = TEMA
        faixa = self.faixa_fotos
        for filho in faixa.winfo_children():
            filho.destroy()
        if item is None:
            faixa.pack_forget()
            return
        faixa.pack(side="bottom", fill="x", before=self.lista_diagramas)
        painel, fonte = t["ui_painel"], self.app.fonte_ui
        imagens = item.get("imagens") or []
        tk.Frame(faixa, height=2, bg=t["ui_selecao"]).pack(fill="x")
        cab = tk.Frame(faixa, bg=painel)
        cab.pack(fill="x", padx=(12, 6), pady=(6, 0))
        nix_ui.BotaoIcone(cab, t, "image-plus", dica="Anexar foto",
                          comando=lambda: self.abrir_fotos(item, anexar=True)).pack(side="right")
        nix_ui.BotaoIcone(cab, t, "message-square-text", dica="Editar observação",
                          comando=lambda: self.editar_observacao(item)).pack(side="right")
        if imagens:
            nix_ui.BotaoIcone(cab, t, "image", dica="Ver fotos (%d)" % len(imagens),
                              comando=lambda: self.abrir_fotos(item)).pack(side="right")
        tk.Label(cab, text=item.get("titulo") or "", bg=painel, fg=t["ui_texto"], anchor="w",
                 font=(self.app.fonte_titulo, 10)).pack(side="left", fill="x", expand=True)
        self._faixa_do_poste(faixa, item)
        obs = " ".join((item.get("observacao") or "").split())
        acao = tk.Label(faixa, text=textwrap.shorten(obs, width=86, placeholder="…") if obs
                        else "Adicionar observação", bg=painel, fg=t["ui_texto_fraco"] if obs else t["ui_acento"],
                        anchor="w", justify="left", font=(fonte, 9), cursor="hand2", wraplength=ppx(288))
        acao.pack(fill="x", padx=12, pady=(0, 10))
        acao.bind("<Button-1>", lambda _: self.editar_observacao(item))
        if not imagens:
            return
        corpo = tk.Frame(faixa, bg=painel)
        corpo.pack(fill="x", padx=12, pady=(0, 12))
        larg, alt = ppx(82), ppx(58)
        for info in imagens[:self.MAX_FOTOS_FAIXA]:
            caixa = tk.Frame(corpo, bg=t["ui_profundo"], width=larg, height=alt, cursor="hand2")
            caixa.pack_propagate(False)
            caixa.pack(side="left", padx=(0, 8))
            foto = tk.Label(caixa, bg=t["ui_profundo"], fg=t["ui_texto_fraco"], text="...",
                            font=(fonte, 7), cursor="hand2")
            foto.pack(expand=True, fill="both")
            for w in (caixa, foto):
                w.bind("<Button-1>", lambda _e, i=item: self.abrir_fotos(i))
                w.bind("<Double-Button-1>", lambda _e, x=info: self._abrir_uma_foto(x))
            carregar_miniatura(self, self.conexao, info, foto, self._fotos_faixa, larg, alt)
        resto = len(imagens) - self.MAX_FOTOS_FAIXA
        if resto > 0:
            mais = tk.Label(corpo, text="+%d" % resto, bg=painel, fg=t["ui_texto"],
                            font=(self.app.fonte_titulo, 12), cursor="hand2")
            mais.pack(side="left", padx=(4, 0))
            mais.bind("<Button-1>", lambda _e, i=item: self.abrir_fotos(i))

    def _faixa_do_poste(self, faixa, item):
        """Mostra o acesso aos equipamentos ou ao poste do local selecionado."""
        t, painel, fonte = TEMA, TEMA["ui_painel"], self.app.fonte_ui
        if item.get("tipo") == "POSTE":
            linha = tk.Frame(faixa, bg=painel)
            linha.pack(fill="x", padx=12, pady=(2, 4))
            no_poste = no_lugar_do_poste(item)
            nix_ui.BotaoIcone(linha, t, "box", texto="Equipamentos do poste (%d)" % len(no_poste),
                              variante="suave", comando=lambda: self.abrir_poste(item)).pack(fill="x")
        elif item.get("poste") or item.get("junto_de"):
            poste = self._item(item.get("poste") or item["junto_de"])
            if poste is not None:
                rotulo = tk.Label(faixa, text=(
                    "No poste %s (a localização é a do poste)" % poste["titulo"] if item.get("poste")
                    else "No mesmo lugar do poste %s, sem vínculo (clique para ver o poste)" % poste["titulo"]),
                                  image=nix_ui.icone("local-poste", cor_do_local("POSTE"), 14), compound="left",
                                  bg=painel, fg=t["ui_texto"], font=(fonte, 9), anchor="w", cursor="hand2", wraplength=ppx(260), justify="left")
                rotulo.pack(fill="x", padx=14, pady=(2, 4))
                rotulo.bind("<Button-1>", lambda _e, p=poste: self.abrir_poste(p))

    def _clicou_no_pino(self, did, x, y):
        """B1.8: clique no pino do poste com equipamentos - abre a lista ali mesmo."""
        poste = self._item(did)
        if poste is None or poste.get("tipo") != "POSTE" or not no_lugar_do_poste(poste):
            return
        menu = self._menu_do_poste(poste)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _menu_do_poste(self, poste):
        t = TEMA
        menu = tk.Menu(self, tearoff=0, bg=t["ui_painel"], fg=t["ui_texto"],
                       activebackground=t["ui_acento"], activeforeground=t["ui_acento_texto"])
        menu.add_command(label="Poste %s" % poste["titulo"], state="disabled")
        for titulo, lista in (("Presos no poste", poste.get("no_poste") or []),
                              ("No mesmo lugar (sem vínculo)", poste.get("no_local") or [])):
            if not lista:
                continue
            menu.add_separator()
            menu.add_command(label=titulo, state="disabled")
            for e in lista:
                menu.add_command(
                    label="   %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"] or "?"), e["titulo"]),
                    image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"), cor_do_local(e["tipo"]) or "fraco", 14),
                    compound="left", command=lambda did=e["id"]: self.abrir_item(did))
        menu.add_separator()
        menu.add_command(label="Equipamentos do poste...", command=lambda p=poste: self.abrir_poste(p))
        return menu

    def _item(self, did):
        return next((i for i in self.itens if i["id"] == did), None)

    # ---------------- poste (B1.8) ----------------
    def abrir_poste(self, poste):
        """Janela do poste: o que esta preso nele, abrir, tirar, colocar mais."""
        if not self.cidade or not self.conexao:
            return
        while True:
            poste = self._item(poste["id"]) or poste
            dialogo = DialogPoste(self.app, self, poste)
            acao = dialogo.resultado
            if not acao:
                return
            if acao[0] == "abrir":
                self.abrir_item(acao[1])
                return
            if acao[0] == "novo":
                self.app.novo_diagrama(self.cidade, poste=poste["id"])
                return
            # "vincular" / "tirar": grava e reabre a janela com a lista nova
            if acao[0] == "vincular":
                self.colocar_no_poste(self._item(acao[1]) or {}, poste)
            elif acao[0] == "tirar":
                self.tirar_do_poste(self._item(acao[1]) or {})

    def _gravar_local(self, did, mudar, titulo):
        """Abre o diagrama no servidor, muda o "local" e salva (False se nao deu)."""
        cid = self.cidade["id"]
        ok, dados = self._chamar(lambda: self.conexao.abrir(cid, did), titulo)
        if not ok:
            return False
        conteudo = dados["conteudo"]
        local = mapa.normalizar_local(conteudo.get("local"))
        mudar(local)
        conteudo["local"] = mapa.normalizar_local(local)
        ok, _ = self._chamar(lambda: self.conexao.salvar(cid, did, conteudo, dados["versao"]), titulo)
        return ok

    def colocar_no_poste(self, item, poste=None):
        """Prende um CEO / CTO / Reserva Tecnica num poste: a localizacao passa a ser a do poste."""
        if not item or item.get("tipo") not in TIPOS_NO_POSTE or not self.cidade:
            return False
        if poste is None:
            postes = [(i["id"], i["titulo"] + ("" if i["tem_coordenada"] else "  (sem localização)"))
                      for i in self.itens if i["tipo"] == "POSTE"]
            if not postes:
                messagebox.showinfo("Colocar num poste", "Esta cidade ainda não tem nenhum poste.")
                return False
            escolha = DialogEscolherLista(self.app, "Colocar num poste",
                                          "Em qual poste fica %s %s?" % (item["tipo"], item["titulo"]),
                                          postes).resultado
            poste = self._item(escolha) if escolha else None
            if poste is None:
                return False

        def mudar(local):
            local["poste"] = poste["id"]
            if poste.get("tem_coordenada"):
                local["lat"], local["lon"] = poste["lat"], poste["lon"]
        if not self._gravar_local(item["id"], mudar, "Colocar num poste"):
            return False
        self.listar_diagramas()
        novo = self._item(item["id"])
        if novo is not None:
            self._escolher_diagrama(novo, no_mapa=True)
        return True

    def tirar_do_poste_sem_listar(self, item):
        """Solta do poste: fica onde o poste esta, sem vinculo."""
        if not item or not item.get("poste") or not self.cidade:
            return False

        def mudar(local):
            local["poste"] = ""
            if item.get("lat") is not None:
                local["lat"], local["lon"] = item["lat"], item["lon"]
        return self._gravar_local(item["id"], mudar, "Tirar do poste")

    def tirar_do_poste(self, item):
        if not self.tirar_do_poste_sem_listar(item):
            return False
        self.listar_diagramas()
        return True

    def editar_observacao(self, item):
        if not self.cidade or not self.conexao:
            return
        dialogo = DialogObservacao(self.app, item)
        if dialogo.resultado is None or dialogo.resultado == (item.get("observacao") or "").strip():
            return
        cid, did = self.cidade["id"], item["id"]
        ok, r = self._chamar(lambda: self.conexao.observacao_local(cid, did, dialogo.resultado),
                             "Observação")
        if ok:
            self.item_mudou(did, observacao=r["observacao"], observacao_por=r["observacao_por"],
                            observacao_em=r["observacao_em"])

    def marcar_no_mapa(self, item):
        """B0.88: Reserva Tecnica / Falha nao abrem diagrama - a localizacao e
        marcada daqui (o mesmo dialogo do editor)."""
        if not self.cidade or not self.conexao:
            return
        cid, did = self.cidade["id"], item["id"]
        ok, dados = self._chamar(lambda: self.conexao.abrir(cid, did), "Marcar no mapa")
        if not ok:
            return
        conteudo = dados["conteudo"]
        local = dict(conteudo.get("local") or {})
        if not local.get("cidade"):
            local["cidade"] = self.cidade["titulo"]
        dialogo = DialogLocal(self.app, local)
        if dialogo.resultado is None:
            return
        conteudo["local"] = dialogo.resultado
        ok, _ = self._chamar(lambda: self.conexao.salvar(cid, did, conteudo, dados["versao"]),
                             "Marcar no mapa")
        if ok:
            novo_local = mapa.normalizar_local(dialogo.resultado)
            if item.get("tipo") == "POSTE" and novo_local["lat"] is not None:
                # B1.8: o servidor ja mostra os equipamentos na coordenada nova do
                # poste; grava nela tambem, pra quem usa programa antigo / KML
                for e in item.get("no_poste") or []:
                    def mudar(local, la=novo_local["lat"], lo=novo_local["lon"]):
                        local["lat"], local["lon"] = la, lo
                    self._gravar_local(e["id"], mudar, "Marcar no mapa")
            self.listar_diagramas()
            novo = next((i for i in self.itens if i["id"] == did), None)
            if novo is not None:
                self._escolher_diagrama(novo, no_mapa=True)

    def _abrir_uma_foto(self, info):
        conexao = self.conexao

        def pronto(bruto, erro):
            if erro is not None:
                messagebox.showerror("Foto", "Não deu para pegar a foto:\n%s" % erro)
                return
            abrir_foto_no_windows(self, info["id"], bruto)
        em_segundo_plano(self, lambda: bytes_da_imagem(conexao, info["id"]), pronto)

    def abrir_fotos(self, item, anexar=False):
        if not self.cidade:
            return
        if self.diagrama_escolhido != item["id"]:
            self._escolher_diagrama(item, no_mapa=True)
        janela = getattr(self, "_janela_fotos", None)
        try:
            if janela is not None and janela.winfo_exists():
                if janela.did == item["id"] and janela.cidade_id == self.cidade["id"]:
                    janela.lift()
                    janela.focus_set()
                    if anexar:
                        janela.anexar()
                    return
                janela.destroy()
        except tk.TclError:
            pass
        self._janela_fotos = DialogImagens(self, item)
        if anexar:
            self._janela_fotos.after(50, self._janela_fotos.anexar)

    def imagens_mudaram(self, did, imagens):
        """A janela de fotos mexeu: atualiza o cartao e a faixa sem ir ao servidor."""
        self.item_mudou(did, imagens=list(imagens))

    def item_mudou(self, did, **campos):
        item = next((i for i in self.itens if i["id"] == did), None)
        if item is None:
            return
        item.update(campos)
        escolhido = self.diagrama_escolhido
        rolagem = self.lista_diagramas.tela.yview()[0]
        self._remontar_lista(self.itens)
        self.lista_diagramas.tela.yview_moveto(rolagem)
        alvo = next((i for i in self.itens if i["id"] == escolhido), None)
        if alvo is not None:
            self._escolher_diagrama(alvo)

    def _enter(self, evento):
        if self.visivel() and self.conexao and evento.widget.winfo_toplevel() is self.app \
                and self.diagrama_escolhido:
            self.abrir_escolhido()

    # ---------------- acoes ----------------
    def abrir_item(self, did):
        """Clique duplo / Abrir: POP, CEO e CTO abrem o diagrama; Reserva Tecnica e
        Falha (sem diagrama) abrem a observacao e as fotos; o Poste (B1.8) abre
        a lista dos equipamentos presos nele."""
        item = next((i for i in self.itens if i["id"] == did), None)
        if item is not None and item["tipo"] == "POSTE":
            self.abrir_poste(item)
        elif item is not None and sem_diagrama(item):
            self.abrir_fotos(item)
        elif self.cidade:
            self.app.abrir_diagrama(self.cidade, did)

    def abrir_escolhido(self):
        if self.diagrama_escolhido and self.cidade:
            self.abrir_item(self.diagrama_escolhido)
        elif self.cidade:
            self.app.status.config(text="Escolha um diagrama da lista (ou crie um novo).")

    def nova_cidade(self):
        if not self.conexao:
            return
        if self.aba == "backbone":
            nome = perguntar_texto("Novo backbone",
                                   "Nome do backbone (ex.: Backbone Campina Grande - João Pessoa):",
                                   self.app)
            if not nome or not nome.strip():
                return
            ok, grupo = self._chamar(lambda: self.conexao.criar_cidade(nome.strip(), "",
                                                                       categoria="backbone"),
                                     "Novo backbone")
            if ok:
                self.cidade = grupo
                s = nuvem.ler_sessao()
                s["ultimo_backbone"] = grupo["id"]
                nuvem.gravar_sessao(s)
                self.atualizar()
            return
        dialogo = DialogNovaCidade(self.app, None, self._buscar_municipios, self._ir_para_area,
                                   self._ufs_atendidas())
        if not dialogo.resultado:
            if self.cidade:
                self._atualizar_mapa(self._itens_mapa)  # desistiu: o mapa volta
            return
        nome, uf = dialogo.resultado
        ok, cidade = self._chamar(lambda: self.conexao.criar_cidade(nome, uf), "Nova cidade")
        if ok:
            self.cidade = cidade
            s = nuvem.ler_sessao()
            s["ultima_cidade"] = cidade["id"]
            nuvem.gravar_sessao(s)
            self.atualizar()

    def novo_diagrama(self):
        if self.cidade:
            self.app.novo_diagrama(self.cidade)

    def importar(self):
        if not self.cidade:
            return
        caminho = filedialog.askopenfilename(
            title="Importar para %s" % self.cidade["titulo"],
            filetypes=[("Google Earth / My Maps e diagramas", "*.kmz *.kml *%s *.json" % EXTENSAO),
                       ("Google Earth / My Maps (*.kmz, *.kml)", "*.kmz *.kml"),
                       ("Diagrama WaspFiber (*%s)" % EXTENSAO, "*%s" % EXTENSAO),
                       ("Todos (*.*)", "*.*")])
        if not caminho:
            return
        if caminho.lower().endswith((".kml", ".kmz")):
            self.importar_kml(caminho)
        else:
            self.app.importar_diagrama(self.cidade, caminho)

    # ---------------- KML / KMZ (B0.89) ----------------
    def importar_kml(self, caminho):
        try:
            dados = kml.ler(caminho)
        except (kml.ErroKml, OSError) as erro:
            messagebox.showerror("Importar KML/KMZ", "%s\n\n%s" % (os.path.basename(caminho), erro))
            return None
        if not dados["pontos"] and not dados["linhas"]:
            messagebox.showinfo("Importar KML/KMZ", "Não há pontos nem linhas neste arquivo%s." % (
                " (só %d áreas, que o WaspFiber não usa)" % dados["poligonos"] if dados["poligonos"] else ""))
            return None
        usados = {(i.get("titulo") or "").strip().lower() for i in self.itens}
        dialogo = DialogImportarKml(self.app, os.path.basename(caminho), dados, usados)
        escolha = dialogo.resultado
        if not escolha:
            return None
        cid, titulo_cidade = self.cidade["id"], self.cidade["titulo"]
        fila, pulados = [], 0
        for pasta, pontos, _sug in kml.grupos(dados["pontos"]):
            tipo_g = escolha["grupos"].get(pasta)
            if not tipo_g:
                continue
            for p in pontos:
                tipo = (p["tipo"] or "CTO") if tipo_g == "AUTO" else tipo_g
                nome = (p["nome"] or "").strip()[:80]
                if nome and escolha["pular"] and nome.lower() in usados:
                    pulados += 1
                    continue
                if not nome:
                    nome = nome_local_sugerido(tipo, usados)
                usados.add(nome.lower())
                fila.append((tipo, nome, p))
        # B1.8: postes primeiro, pra CEO / CTO / Reserva do arquivo ja nascerem presos neles
        fila.sort(key=lambda f: f[0] != "POSTE")
        postes = [{"id": i["id"], "nome": i["titulo"], "lat": i.get("lat"), "lon": i.get("lon")}
                  for i in self.itens if i.get("tipo") == "POSTE"]
        n_postes = 0
        tracados = [{"nome": l["nome"], "pontos": l["pontos"], "cor": l["cor"], "obs": l["desc"],
                     "pasta": l["pasta"]} for l in dados["linhas"]] if escolha["tracados"] else []
        if escolha["pular"]:
            # o mesmo traçado (nome e pontos) importado de novo nao duplica
            def chave(t):
                return (t["nome"], len(t["pontos"]), tuple(round(x, 6) for x in t["pontos"][0]),
                        tuple(round(x, 6) for x in t["pontos"][-1]))
            ja = {chave(t) for t in self.tracados}
            antes = len(tracados)
            tracados = [t for t in tracados if chave(t) not in ja]
            pulados += antes - len(tracados)
        progresso = JanelaProgresso(self.app, "Importando %s" % os.path.basename(caminho),
                                    len(fila) + (1 if tracados else 0))
        criados, falhas, parou = 0, [], ""
        for k, (tipo, nome, p) in enumerate(fila):
            if progresso.cancelado:
                parou = "Cancelado no meio: o que já foi criado ficou."
                break
            progresso.passo(k, "%s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(tipo, tipo), nome))
            rede = Rede()
            local = {"tipo": tipo, "nome": nome, "cidade": titulo_cidade, "lat": p["lat"],
                     "lon": p["lon"], "endereco": p.get("endereco") or "",
                     "obs": (p.get("desc") or "")[:4000]}
            if tipo in TIPOS_NO_POSTE:
                poste = kml.poste_do_ponto(p, postes)
                if poste:
                    pp = next(x for x in postes if x["id"] == poste)
                    local.update(poste=poste, lat=pp["lat"], lon=pp["lon"])
            rede.definir_local(local)
            try:
                criado = self.conexao.criar_diagrama(cid, nome, rede.to_dict())
                criados += 1
                if tipo == "POSTE":
                    postes.append({"id": criado["id"], "nome": nome, "lat": p["lat"], "lon": p["lon"],
                                   "no_poste": p.get("no_poste") or []})   # B1.9
                elif local.get("poste"):
                    n_postes += 1
            except nuvem.ErroServidor as erro:
                if erro.sem_conexao or erro.status == 401:
                    parou = str(erro)
                    break
                falhas.append("%s: %s" % (nome, erro))
        n_tr = 0
        if tracados and not parou:
            progresso.passo(len(fila), "Traçados (%d)" % len(tracados))
            try:
                for i in range(0, len(tracados), 200):
                    r = self.conexao.adicionar_tracados(cid, tracados[i:i + 200])
                    n_tr += len(r.get("adicionados") or [])
            except nuvem.ErroServidor as erro:
                falhas.append("Traçados: %s" % erro)
        progresso.fechar()
        self.listar_diagramas()
        self.mapa_cidade.enquadrar()
        partes = ["%s criados no mapa" % quantos(criados, "item", "itens")]
        if n_postes:
            partes.append("%s presos em postes" % quantos(n_postes, "equipamento"))
        if tracados:
            partes.append(quantos(n_tr, "traçado"))
        if pulados:
            partes.append("%d pulados (nome que já existia)" % pulados)
        texto = "\n".join(partes)
        if parou:
            texto += "\n\nParou: %s" % parou
        if falhas:
            texto += "\n\nNão entraram (%d):\n%s" % (len(falhas), "\n".join(falhas[:12]))
        (messagebox.showwarning if (falhas or parou) else messagebox.showinfo)("Importar KML/KMZ", texto)
        return {"criados": criados, "tracados": n_tr, "pulados": pulados, "falhas": falhas}

    def exportar_kml(self, caminho=None):
        if not self.cidade:
            return None
        if caminho is None:
            sugestao = re.sub(r'[\\/:*?"<>|]+', "-", self.cidade["titulo"]).strip() or "WaspFiber"
            caminho = filedialog.asksaveasfilename(
                title="Exportar %s" % self.cidade["titulo"], initialfile=sugestao + ".kmz",
                defaultextension=".kmz",
                filetypes=[("Google Earth (*.kmz)", "*.kmz"), ("KML (*.kml)", "*.kml")])
            if not caminho:
                return None
        titulos = {i["id"]: i.get("titulo") for i in self.itens}
        itens = [{"tipo": i.get("tipo"), "nome": i.get("titulo"), "lat": i.get("lat"), "lon": i.get("lon"),
                  "obs": i.get("observacao") or "", "endereco": i.get("endereco") or "",
                  # B1.8: o vinculo com o poste vai no KMZ (e volta ao importar)
                  "poste": titulos.get(i.get("poste") or "", ""),
                  "no_poste": [e["titulo"] for e in i.get("no_poste") or []]}
                 for i in self.itens]
        com_local = [i for i in itens if i["lat"] is not None and i["lon"] is not None]
        try:
            kml.escrever(caminho, self.cidade["titulo"], com_local, self.tracados)
        except OSError as erro:
            messagebox.showerror("Exportar KMZ", "%s\n\n%s" % (caminho, erro))
            return None
        texto = "%s e %s em\n%s" % (quantos(len(com_local), "item", "itens"),
                                     quantos(len(self.tracados), "traçado"), caminho)
        if len(com_local) < len(itens):
            texto += "\n\n%d sem localização no mapa ficaram de fora." % (len(itens) - len(com_local))
        messagebox.showinfo("Exportar KMZ", texto + "\n\nAbre no Google Earth, no My Maps e no geoGRID.")
        return caminho

    def abrir_tracados(self):
        if self.cidade and self.tracados:
            DialogTracados(self.app, self)

    def _escolheu_tracado(self, tid, x, y):
        tr = next((t for t in self.tracados if t["id"] == tid), None)
        if tr is None:
            return
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="%s  -  %s" % (tr["nome"], distancia_texto(tr["pontos"])), state="disabled")
        if tr.get("pasta"):
            menu.add_command(label=tr["pasta"], state="disabled")
        if tr.get("obs"):
            menu.add_command(label=tr["obs"].splitlines()[0][:70], state="disabled")
        menu.add_separator()
        menu.add_command(label="Alterar traçado...", command=lambda: self.alterar_tracado(tr))
        menu.add_command(label="Renomear...", command=lambda: self.renomear_tracado(tr))
        if self._pode_excluir():
            menu.add_command(label="Excluir traçado", command=lambda: self.excluir_tracados([tr]))
        menu.add_command(label="Todos os traçados...", command=self.abrir_tracados)
        menu.tk_popup(x, y)

    def alterar_tracado(self, tr):
        """B0.90: mexer no desenho do tracado (pontos) no mapa."""
        d = DialogRotaCabo(self.app, None, None, tr["pontos"], titulo="Alterar traçado: %s" % tr["nome"],
                           cor=tr.get("cor") or kml.COR_TRACADO, marcadores=self._marcadores_da_cidade())
        if not d.resultado:
            return False
        pontos = d.resultado[0]
        if pontos == [list(p) for p in tr["pontos"]]:
            return False
        ok, lista = self._chamar(lambda: self.conexao.alterar_tracado(self.cidade["id"], tr["id"],
                                                                      pontos=pontos), "Alterar traçado")
        if ok:
            self.tracados = lista
            self._atualizar_mapa(self.itens)
        return ok

    def renomear_tracado(self, tr):
        nome = perguntar_texto("Renomear traçado", "Nome do traçado:", self.app, tr["nome"])
        if not nome or nome.strip() == tr["nome"]:
            return False
        ok, lista = self._chamar(lambda: self.conexao.alterar_tracado(self.cidade["id"], tr["id"],
                                                                      nome=nome.strip()), "Renomear traçado")
        if ok:
            self.tracados = lista
            self._atualizar_mapa(self.itens)
        return ok

    def excluir_tracados(self, lista):
        if not lista or not self._pode_excluir():
            return False
        texto = ("Excluir o traçado \"%s\"?" % lista[0]["nome"]) if len(lista) == 1 else \
            "Excluir %d traçados?" % len(lista)
        if not messagebox.askyesno("Excluir traçado", texto + "\n\n(fica na lixeira do servidor)"):
            return False
        ok, novos = self._chamar(lambda: self.conexao.remover_tracados(self.cidade["id"],
                                                                       [t["id"] for t in lista]),
                                 "Excluir traçado")
        if ok:
            self.tracados = novos
            self._buscar_tracados()
            self._atualizar_mapa(self.itens)
        return ok


def reabrir_programa():
    """Abre uma copia nova do programa (pra trocar o tema). True se abriu.
    B0.83: no .exe (PyInstaller onefile) a copia nova herdava as variaveis do
    processo atual e usava a pasta temporaria _MEI dele, que e apagada quando
    o atual fecha: o programa reaberto quebrava. PYINSTALLER_RESET_ENVIRONMENT
    faz a copia nova se desempacotar sozinha."""
    import subprocess
    congelado = getattr(sys, "frozen", False)
    args = [sys.executable] if congelado else [sys.executable, os.path.abspath(__file__)]
    liberar_instancia()                # B1.9: a copia nova nao pode se achar "a segunda"
    try:
        subprocess.Popen(args, close_fds=True, env=atualizar.ambiente_limpo(),
                         cwd=os.path.dirname(os.path.abspath(sys.executable)) if congelado else None)
    except OSError:
        return False
    return True


class DialogAtualizacao(tk.Toplevel):
    """B0.84: avisa que saiu versao nova, baixa com barra de progresso e troca o
    .exe. resultado: "atualizar" (baixado, pode trocar), "pular" ou None."""

    def __init__(self, app, info, url):
        super().__init__(app)
        self.app, self.info, self.url = app, info, url
        self.resultado, self.arquivo = None, None
        self._cancelar = False
        self._baixando = False
        t = TEMA
        self.title("Atualização do WaspFiber")
        self.configure(bg=t["ui_fundo"])
        self.resizable(False, False)
        self.transient(app)
        corpo = ttk.Frame(self, padding=(20, 18, 20, 8))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Versão nova: %s" % info["versao"],
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(corpo, text="Você usa a %s. Tamanho do download: %.1f MB."
                  % (VERSAO, (info.get("tamanho") or 0) / 1048576.0),
                  style="Fraco.TLabel").pack(anchor="w", pady=(2, 10))
        notas = [l.strip(" -*\t") for l in (info.get("notas") or "").splitlines() if l.strip(" -*\t")]
        if notas:
            ttk.Label(corpo, text="Novidades:").pack(anchor="w")
            for linha in notas[:8]:
                ttk.Label(corpo, text="•  " + linha, wraplength=ppx(400),
                          justify="left").pack(anchor="w", padx=(6, 0))
        self.barra = ttk.Progressbar(corpo, length=ppx(400), mode="determinate", maximum=1000)
        self.lbl = ttk.Label(corpo, text="", style="Fraco.TLabel", wraplength=ppx(400))
        self.lbl.pack(anchor="w", pady=(12, 0))
        if not atualizar.pode_se_trocar():
            self.lbl.configure(text="Este programa está rodando pelo código-fonte (.py): "
                                    "ele baixa a versão nova, mas não troca sozinho.")
        caixa = ttk.Frame(self, padding=(20, 4, 16, 16))
        caixa.pack(fill="x")
        self.bt_ok = ttk.Button(caixa, text="Atualizar agora", style="Acento.TButton",
                                command=self._atualizar)
        self.bt_ok.pack(side="right", padx=4)
        self.bt_depois = ttk.Button(caixa, text="Agora não", command=self._fechar)
        self.bt_depois.pack(side="right", padx=4)
        self.bt_pular = ttk.Button(caixa, text="Pular esta versão", command=self._pular)
        self.bt_pular.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self.bind("<Escape>", lambda _e: self._fechar())
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_width()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_height()) // 3
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        self.grab_set()
        self.bt_ok.focus_set()
        self.wait_window()

    def _fechar(self):
        if self._baixando:
            self._cancelar = True
            return
        self.destroy()

    def _pular(self):
        self.resultado = "pular"
        self.destroy()

    def _atualizar(self):
        if self._baixando:
            return
        self._baixando, self._cancelar = True, False
        self.bt_ok.configure(state="disabled")
        self.bt_pular.configure(state="disabled")
        self.bt_depois.configure(text="Cancelar")
        self.barra.pack(anchor="w", pady=(12, 0), before=self.lbl)
        self.lbl.configure(text="Baixando...")
        andamento = {"feito": 0, "total": int(self.info.get("tamanho") or 0)}

        def progresso(feito, total):
            andamento["feito"], andamento["total"] = feito, total or andamento["total"]

        def mostrar():
            if not self._baixando:
                return
            try:
                total = andamento["total"] or 1
                self.barra["value"] = min(1000, andamento["feito"] * 1000 // total)
                self.lbl.configure(text="Baixando... %.1f de %.1f MB"
                                   % (andamento["feito"] / 1048576.0, total / 1048576.0))
                self.after(150, mostrar)
            except tk.TclError:
                pass

        def pronto(caminho, erro):
            self._baixando = False
            if erro is not None:
                if self._cancelar:
                    self.destroy()
                    return
                self.lbl.configure(text=str(erro))
                self.bt_ok.configure(state="normal", text="Tentar de novo")
                self.bt_pular.configure(state="normal")
                self.bt_depois.configure(text="Agora não")
                return
            self.arquivo, self.resultado = caminho, "atualizar"
            self.destroy()

        mostrar()
        em_segundo_plano(self, lambda: atualizar.baixar(self.url, self.info, progresso,
                                                        lambda: self._cancelar), pronto)


class DialogConfiguracoes(DialogoBase):
    """B0.83: Configuracoes do programa. resultado = {"tema", "fonte"}."""

    def __init__(self, parent):
        self.resultado = None
        super().__init__(parent, "Configurações")

    def body(self, master):
        config = mapa.ler_config()
        self.var_tema = tk.StringVar(value=tema_preferido())
        fonte = config.get("fonte")
        self.var_fonte = tk.StringVar(value=fonte if fonte in mapa.FONTES_DISPONIVEIS else "auto")

        ttk.Label(master, text="Configurações", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(master, text="%s %s" % (APP_NOME, VERSAO),
                  style="Fraco.TLabel").pack(anchor="w", pady=(0, 10))

        aparencia = ttk.LabelFrame(master, text="Aparência", padding=(12, 8))
        aparencia.pack(fill="x", pady=(0, 10))
        primeiro = None
        for chave, texto in (("prancheta", "Claro (Prancheta) - padrão"),
                             ("grafite", "Escuro (Grafite)")):
            rb = ttk.Radiobutton(aparencia, text=texto, value=chave, variable=self.var_tema)
            rb.pack(anchor="w", pady=2)
            primeiro = primeiro or rb
        ttk.Label(aparencia, text="Tema atual: %s. A troca vale ao reabrir o programa "
                                  "(ele oferece reabrir na hora)." % TEMA["nome"],
                  style="Fraco.TLabel", wraplength=ppx(380)).pack(anchor="w", pady=(4, 0))

        quadro_mapa = ttk.LabelFrame(master, text="Mapa", padding=(12, 8))
        quadro_mapa.pack(fill="x", pady=(0, 10))
        ttk.Label(quadro_mapa, text="Mapa que aparece ao abrir:").pack(anchor="w", pady=(0, 2))
        opcoes = [("auto", "Automático (segue o tema)")] + [
            (chave, mapa.FONTES[chave]["rotulo"]) for chave in mapa.FONTES_DISPONIVEIS]
        for chave, texto in opcoes:
            ttk.Radiobutton(quadro_mapa, text=texto, value=chave,
                            variable=self.var_fonte).pack(anchor="w", pady=2)

        self._procurar = False
        self.var_auto = tk.BooleanVar(value=config.get("atualizar_sozinho", True) is not False)
        quadro_at = ttk.LabelFrame(master, text="Atualizações", padding=(12, 8))
        quadro_at.pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(quadro_at, text="Avisar quando sair uma versão nova",
                        variable=self.var_auto).pack(anchor="w", pady=2)
        linha_at = ttk.Frame(quadro_at)
        linha_at.pack(fill="x", pady=(4, 0))
        ttk.Button(linha_at, text="Procurar agora", command=self._procurar_agora).pack(side="left")
        ttk.Label(linha_at, text="  Versão instalada: %s" % VERSAO,
                  style="Fraco.TLabel").pack(side="left")

        pasta = ttk.LabelFrame(master, text="Arquivos do programa", padding=(12, 8))
        pasta.pack(fill="x")
        ttk.Label(pasta, text=mapa.pasta_cache(), style="Fraco.TLabel",
                  wraplength=ppx(380)).pack(anchor="w")
        ttk.Button(pasta, text="Abrir pasta", command=self._abrir_pasta).pack(anchor="w", pady=(6, 0))
        return primeiro

    def _abrir_pasta(self):
        caminho = mapa.pasta_cache()
        try:
            os.makedirs(caminho, exist_ok=True)
            os.startfile(caminho)
        except (OSError, AttributeError) as erro:
            messagebox.showerror("Configurações", "Não consegui abrir a pasta:\n%s" % erro,
                                 parent=self)

    def _procurar_agora(self):
        self._procurar = True
        self.ok()

    def apply(self):
        self.resultado = {"tema": self.var_tema.get(), "fonte": self.var_fonte.get(),
                          "atualizar_sozinho": bool(self.var_auto.get()),
                          "procurar": self._procurar}


class App(tk.Tk):
    DICA = ("Clique numa porta do diagrama e depois em outra para criar a fusão. "
            "Arraste o equipamento (por qualquer parte) para movê-lo. "
            "Roda do mouse = zoom, arrastar no vazio = mover a vista.")

    def __init__(self):
        windows = sys.platform == "win32"
        if windows:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WaspFiber.Desktop.Editor")
        super().__init__()
        if windows:
            # O Explorer pode consultar o ícone assim que a janela fica visível.
            self.withdraw()
        nix_ui.usar_janela(self)
        self._definir_icone()
        medir_escala_da_tela(self)
        nix_ui.tingir_icones(TEMA)
        self.title(APP_NOME)
        ax, ay, tela_l, tela_a = area_de_trabalho(self)
        # altura: a area livre menos a barra de titulo (~40 px) e uma folga
        larg, alt = min(ppx(1380), tela_l - 40), min(ppx(850), tela_a - ppx(40) - 16)
        self.geometry("%dx%d+%d+%d" % (larg, alt, ax + max(0, (tela_l - larg) // 2),
                                       ay + max(0, (tela_a - alt - ppx(40)) // 3)))
        nix_ui.barra_de_titulo_em_todas(self, TEMA.get("escuro", True), TEMA["ui_fundo"])
        self.minsize(min(ppx(1000), tela_l - 80), min(ppx(620), tela_a - 120))

        self.rede = Rede()
        self.caminho_atual = None
        # B0.39: os diagramas ficam no servidor. documento = o diagrama aberto
        # (cidade, id e versao no servidor); conexao = login lembrado
        self.documento = None
        self.conexao = nuvem.Conexao.da_sessao_salva()
        self._sincronizando = False
        self.porta_selecionada = None
        self.escala = 1.0
        self.cena = None
        self._arraste_eq = None
        self.mostrar_potencia = True   # camada de potencia (dBm) no diagrama
        self.selecao_lote = []         # portas marcadas com Shift+clique
        self._origem_arraste = None
        self._redesenho_pendente = False
        self.destaque = set()          # fusoes realcadas pelo rastreio
        self.alteracoes_pendentes = False
        self._estado_salvo = None      # B1.9: assinatura da rede como foi salva (desfazer ate ela)
        self._descartou = False        # B1.9: a pessoa escolheu "descartar" no ultimo aviso
        self.report_callback_exception = self._erro_na_janela   # B1.9: nada de erro mudo
        self._historico = []           # estados anteriores (desfazer)
        self._refazer = []
        self._janela_busca = None
        self._janela_pendencias = None

        self._aplicar_estilo()
        self._montar_menu()
        self._montar_layout()
        self._montar_atalhos()
        self.protocol("WM_DELETE_WINDOW", self.acao_sair)
        nix_ui.barra_de_titulo_escura(self)
        self.atualizar_tudo(centralizar=True)
        # B0.36: o programa abre na tela das cidades, nao direto no diagrama
        self.tela_inicio = TelaInicio(self)
        self.tela_inicio.mostrar()
        if windows:
            self.deiconify()
        self.after(1500, self._sincronizar_periodico)   # envia o que ficou sem conexao
        self.after(400, self._oferecer_recuperacao)
        self.after(3000, self._checagem_ao_abrir)       # B0.84: versao nova no servidor

    # ---------------- protecao do trabalho ----------------
    def _snapshot(self):
        """Guarda o estado atual antes de uma alteracao, pra permitir desfazer."""
        try:
            self._historico.append(json.dumps(self.rede.to_dict()))
        except Exception:
            return
        if len(self._historico) > 60:
            self._historico.pop(0)
        self._refazer.clear()

    def _marcar_alterado(self):
        self.alteracoes_pendentes = True
        gravar_autosave(self.rede, self.caminho_atual, getattr(self, "documento", None))
        if hasattr(self, "lbl_alterado"):
            self._atualizar_cabecalho()

    def _assinatura_rede(self):
        try:
            return json.dumps(self.rede.to_dict(), sort_keys=True, ensure_ascii=False)
        except Exception:
            return None

    def _marcar_salvo(self):
        """B1.9: salvo (no servidor ou na fila deste PC): lembra como a rede
        estava, pra que desfazer ate aqui volte a contar como salvo."""
        self.alteracoes_pendentes = False
        self._estado_salvo = self._assinatura_rede()

    def _erro_na_janela(self, tipo, valor, tb):
        """B1.9: erro num clique/atalho: vai pro erros.log e avisa (sem repetir)."""
        avisar_erro_inesperado(tipo, valor, tb, "interface", self)

    def acao_desfazer(self, _evento=None):
        if not self._historico:
            self.status.config(text="Nada para desfazer.")
            return
        try:
            self._refazer.append(json.dumps(self.rede.to_dict()))
            self.rede = Rede.from_dict(json.loads(self._historico.pop()))
        except Exception as erro:
            messagebox.showerror("Não foi possível desfazer", str(erro))
            return
        self._depois_de_trocar_rede()
        self.status.config(text="Desfeito. (%s)" % quantos(len(self._historico), "passo restante",
                                                              "passos restantes"))

    def acao_refazer(self, _evento=None):
        if not self._refazer:
            self.status.config(text="Nada para refazer.")
            return
        try:
            self._historico.append(json.dumps(self.rede.to_dict()))
            self.rede = Rede.from_dict(json.loads(self._refazer.pop()))
        except Exception as erro:
            messagebox.showerror("Não foi possível refazer", str(erro))
            return
        self._depois_de_trocar_rede()

    def _depois_de_trocar_rede(self):
        """Depois de desfazer/refazer/abrir: as janelas auxiliares apontam pra
        rede antiga, entao elas se atualizam ou fecham."""
        self.porta_selecionada = None
        self.destaque = set()
        if self._estado_salvo is not None and self._assinatura_rede() == self._estado_salvo:
            # B1.9: desfez ate o estado salvo: nao ha mais nada pendente
            self.alteracoes_pendentes = False
            apagar_autosave()
            if hasattr(self, "lbl_alterado"):
                self._atualizar_cabecalho()
        else:
            self._marcar_alterado()
        self.atualizar_tudo()
        for janela in (self._janela_busca, self._janela_pendencias):
            if janela is not None and janela.winfo_exists():
                janela.rede = self.rede
                if hasattr(janela, "atualizar"):
                    janela.atualizar()
                elif hasattr(janela, "_procurar"):
                    janela._procurar()

    def _confirmar_descarte(self, titulo):
        """Pergunta o que fazer com alteracoes nao salvas. True = pode seguir."""
        self._descartou = False
        if not self.alteracoes_pendentes:
            return True
        resposta = messagebox.askyesnocancel(
            titulo, "Você tem alterações que ainda não foram salvas.\n\n"
                    "Salvar antes de continuar?\n\n"
                    "Sim = salvar    |    Não = descartar    |    Cancelar = voltar")
        if resposta is None:
            return False
        if resposta:
            self.acao_salvar()
            return not self.alteracoes_pendentes   # se cancelou o Salvar como, aborta
        self._descartou = True
        return True

    def acao_sair(self):
        if not self._confirmar_descarte("Sair"):
            return
        # B1.9: so apaga a recuperacao se o trabalho chegou no servidor/na fila
        # (ou se a pessoa mandou descartar); senao fica pra proxima vez
        if not self.alteracoes_pendentes or self._descartou:
            apagar_autosave()
        self.destroy()

    def _oferecer_recuperacao(self):
        """Se o programa foi fechado no meio do trabalho, oferece o que ficou.
        B1.9: tambem a recuperacao de outra janela do WaspFiber que fechou/caiu
        (recuperacao-<pid>.json de processo que nao existe mais)."""
        if self.rede.equipamentos:
            return
        candidatos = [None] + autosaves_orfaos()      # None = a desta janela
        for caminho in candidatos:
            rede, info = ler_autosave(caminho)
            if rede is None:
                if caminho is not None:
                    apagar_autosave(caminho)          # orfao vazio/estragado
                continue
            quando = (info or {}).get("quando", "sessão anterior")
            arquivo = (info or {}).get("arquivo") or ""
            detalhe = ("\nArquivo de origem: %s" % arquivo) if arquivo else ""
            if messagebox.askyesno(
                    "Recuperar trabalho",
                    "Encontrei um trabalho da sessão anterior que não foi salvo "
                    "(%d equipamentos, %d fusões), de %s.%s\n\nQuer recuperar?"
                    % (len(rede.equipamentos), len(rede.fusoes), quando, detalhe)):
                self.rede = rede
                self.caminho_atual = None
                self.documento = (info or {}).get("documento")
                self.alteracoes_pendentes = True
                self._estado_salvo = None
                if caminho is not None:
                    # passa a ser a recuperacao desta janela
                    if gravar_autosave(self.rede, None, self.documento):
                        apagar_autosave(caminho)
                self.mostrar_editor()
                self.atualizar_tudo(centralizar=True)
                return
            apagar_autosave(caminho)

    CLASSES_DE_CAMPO = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")

    def _no_editor(self):
        """True quando o diagrama esta na tela (nao a tela das cidades/login)."""
        inicio = getattr(self, "tela_inicio", None)
        return not (inicio is not None and inicio.visivel())

    def _evento_na_principal(self, evento, janelas_de_apoio=False):
        """bind_all pega a tecla em qualquer janela: dentro de um dialogo
        (porta, rota, fotos) o atalho mexeria no diagrama por tras dele -
        o Ctrl+Z trocaria a rede e o dialogo perderia o que fez.
        janelas_de_apoio (B1.4): a busca avancada e as pendencias ficam
        abertas ao lado do diagrama e se atualizam quando a rede muda
        (_depois_de_trocar_rede) - nelas os atalhos com Ctrl valem."""
        try:
            pega = self.grab_current()
            if pega is not None and pega.winfo_toplevel() is not self:
                return False
        except (KeyError, tk.TclError):
            return False
        if evento is None:
            return True
        try:
            janela = evento.widget.winfo_toplevel()
        except (AttributeError, KeyError, tk.TclError):
            return False             # widget interno do Tk (ex.: lista do combobox)
        if janela is self:
            return True
        return janelas_de_apoio and janela in (self._janela_busca, self._janela_pendencias)

    def _atalho(self, funcao, fora_de_campo=False):
        """B0.55: atalhos do editor so valem com o diagrama na tela; os de
        edicao (desfazer, refazer, duplicar) nao disparam enquanto se digita
        num campo - la o Ctrl+Z e do campo, nao do diagrama."""
        def tratar(evento=None):
            if not self._no_editor() or not self._evento_na_principal(evento, True):
                return None
            if fora_de_campo and evento is not None:
                try:
                    classe = evento.widget.winfo_class()
                except (AttributeError, tk.TclError):
                    classe = ""
                if classe in self.CLASSES_DE_CAMPO:
                    return None
            funcao()
            return "break"
        return tratar

    def _montar_atalhos(self):
        # maiuscula tambem: com o Caps Lock ligado o Tk manda "Control-S"
        pares = [
            ("s", self._atalho(self.acao_salvar)),
            ("o", self._atalho(self.acao_abrir)),
            ("z", self._atalho(self.acao_desfazer, fora_de_campo=True)),
            ("y", self._atalho(self.acao_refazer, fora_de_campo=True)),
            ("k", self._atalho(self.abrir_paleta)),
            ("f", self._atalho(self.acao_buscar)),          # B0.55: Ctrl+F = buscar
            ("l", self._atalho(self.acao_buscar)),
            ("r", self._atalho(self.acao_rastrear)),        # B0.55: Ctrl+R = rastrear
            ("d", self._atalho(self.acao_duplicar_equipamento, fora_de_campo=True)),
        ]
        for letra, funcao in pares:
            self.bind_all("<Control-%s>" % letra, funcao)
            self.bind_all("<Control-%s>" % letra.upper(), funcao)
            # o bind_all roda depois da classe do campo: o Ctrl+K do Entry
            # apagava ate o fim e o Ctrl+O do Text quebrava a linha antes
            # do atalho. Na classe, o atalho vem primeiro e para ali.
            if letra in "kof":
                for classe in self.CLASSES_DE_CAMPO:
                    self.bind_class(classe, "<Control-%s>" % letra, funcao)
                    self.bind_class(classe, "<Control-%s>" % letra.upper(), funcao)
        self.bind_all("<Control-comma>", lambda e: (self.acao_configuracoes(), "break")[1]
                      if self._evento_na_principal(e, True) else None)
        self.bind_all("<F1>", lambda _: self.acao_ajuda())
        self.bind_all("<F5>", self._atalho(self.acao_pendencias))
        self.bind_all("<KeyPress-i>", self._tecla_atalho(self.acao_inverter_lado))
        self.bind_all("<KeyPress-I>", self._tecla_atalho(self.acao_inverter_lado))
        self.bind_all("<KeyPress-p>", self._tecla_atalho(self.acao_alternar_potencia))
        self.bind_all("<KeyPress-P>", self._tecla_atalho(self.acao_alternar_potencia))
        self.bind_all("<Delete>", self._tecla_atalho(self.acao_remover_equipamento))
        self.bind_all("<Escape>", self._tecla_esc)

    # ---------------- janela ----------------
    def _definir_icone(self):
        if sys.platform == "win32":
            caminho = os.path.join(os.path.dirname(__file__), "waspfiber.ico")
            try:
                self.iconbitmap(default=caminho)
                self.iconbitmap(caminho)
                nix_ui.icones_nativos(self, caminho)
                return
            except tk.TclError:
                pass
        try:
            self.iconphoto(True, nix_ui.logo_icone())
        except tk.TclError:
            pass

    def _montar_menu(self):
        """Sem barra de menu nativa (no Windows ela e branca e ignora o tema).
        Tudo fica no menu '...' do canto e na paleta de comandos (Ctrl+K)."""
        self.config(menu="")
        # barra de titulo escura nas janelas de dialogo tambem
        self._janelas_escurecidas = set()
        self.bind_class("Toplevel", "<Map>", self._escurecer_dialogo, add="+")

    def _escurecer_dialogo(self, evento):
        janela = evento.widget
        if str(janela) in self._janelas_escurecidas or getattr(janela, "_titulo_escuro", False):
            return
        self._janelas_escurecidas.add(str(janela))
        try:
            if not janela.overrideredirect():
                nix_ui.barra_de_titulo_escura(janela)
        except Exception:
            pass

    def _comandos(self):
        """Tudo que o programa sabe fazer: alimenta a paleta (Ctrl+K) e o
        menu '...'. (icone, nome, atalho, funcao, palavras extras pra busca)"""
        return [
            ("house", "Início (cidades e diagramas)", "", self.mostrar_inicio,
             "voltar cidade cidades pasta início diagramas trocar abrir"),
            ("plus", "Novo equipamento", "", self.acao_novo_equipamento,
             "criar cadastrar dio olt switch rb acomodador cto cabo fibra"),
            ("layers", "Criar vários equipamentos", "", self.acao_criar_lote, "lote leva serie"),
            ("copy", "Duplicar equipamento", "Ctrl+D", self.acao_duplicar_equipamento,
             "copiar repetir"),
            ("pencil", "Editar equipamento", "", self.acao_editar_equipamento,
             "renomear nome portas"),
            ("box", "Novo módulo", "", self.acao_novo_modulo,
             "placa gpon controle grupamento sfp qsfp splitter"),
            ("arrow-left-right", "Inverter lado das portas", "", self.acao_inverter_lado,
             "espelhar lado"),
            ("activity", "Mostrar / ocultar potência (dBm)", "P", self.acao_alternar_potencia,
             "sinal dbm nível atenuação camada"),
            ("activity", "Potência de saída da porta da OLT", "", self.acao_potencia_porta,
             "dbm sinal transmissão tx laser"),
            ("rotate-cw", "Girar (vertical / horizontal)", "", self.acao_girar_dio,
             "virar deitar em pé orientação"),
            ("trash-2", "Excluir equipamento", "", self.acao_remover_equipamento,
             "remover apagar deletar"),
            ("map-pin", "Localização do diagrama (mapa)", "", self.acao_local,
             "mapa local gps coordenada endereço pop cto ceo caixa emenda onde fica"),
            ("map", "Abrir no Google Maps", "", self.acao_google_maps,
             "mapa google maps navegador rota como chegar"),
            ("globe", "Abrir no Google Earth", "", self.acao_google_earth,
             "google earth satélite 3d navegador"),
            ("route", "Rastrear caminho da fibra", "Ctrl+R", self.acao_rastrear,
             "perda potência db sinal caminho"),
            ("x", "Limpar destaque do rastreio", "", self.acao_limpar_destaque, "tirar"),
            ("triangle-alert", "Pendências e capacidade", "F5", self.acao_pendencias,
             "erros problemas portas livres ocupação"),
            ("search", "Busca avançada (tabela)", "", self.acao_busca_avancada,
             "procurar cliente porta"),
            ("layout-grid", "Organizar layout", "", self.acao_organizar,
             "arrumar colunas alinhar"),
            ("maximize-2", "Centralizar o diagrama", "", lambda: self.atualizar_tudo(True),
             "enquadrar ajustar tela zoom"),
            ("zoom-in", "Aproximar", "", lambda: self.aplicar_zoom(1.2), "zoom mais"),
            ("zoom-out", "Afastar", "", lambda: self.aplicar_zoom(1 / 1.2), "zoom menos"),
            ("undo-2", "Desfazer", "Ctrl+Z", self.acao_desfazer, "voltar"),
            ("redo-2", "Refazer", "Ctrl+Y", self.acao_refazer, ""),
            ("file-plus", "Novo diagrama", "", self.acao_nova, "novo criar pop cto ceo caixa"),
            ("download", "Importar diagrama de arquivo", "Ctrl+O", self.acao_abrir,
             "abrir arquivo carregar json importar enviar servidor"),
            ("save", "Salvar", "Ctrl+S", self.acao_salvar, "gravar arquivo"),
            ("save", "Salvar como cópia", "", self.acao_salvar_como, "gravar copia duplicar servidor"),
            ("download", "Exportar diagrama", "", self.acao_exportar,
             "pdf svg ps imagem imprimir"),
            ("file-text", "Relatório PDF completo", "", self.acao_relatorio,
             "exportar imprimir tabela"),
            ("file-down", "Planilha para o Excel (CSV)", "", self.acao_relatorio_csv,
             "exportar csv excel tabela"),
            ("circle-help", "Como usar", "F1", self.acao_ajuda, "ajuda manual"),
            ("activity", "Autoteste", "", self.acao_autoteste, "verificar diagnóstico"),
            ("settings-2", "Configurações", "Ctrl+,", self.acao_configuracoes,
             "configuração preferências opções ajustes tema mapa pasta"),
            ("download", "Procurar atualização", "", self.acao_procurar_atualizacao,
             "versão nova atualizar update baixar"),
            ("layers", self._nome_troca_tema(), "", self.acao_trocar_tema,
             "tema aparência cor escuro claro prancheta grafite papel"),
            ("x", "Sair do WaspFiber", "", self.acao_sair, "fechar"),
        ]

    def _nome_troca_tema(self):
        return ("Tema escuro (Grafite)" if TEMA is TEMA_PRANCHETA
                else "Tema claro (Prancheta)")

    def acao_trocar_tema(self):
        """B0.59: Prancheta (claro, padrao) <-> Grafite (escuro). As janelas sao
        montadas com as cores do tema, entao a troca vale ao reabrir."""
        self._mudar_tema("grafite" if TEMA is TEMA_PRANCHETA else "prancheta")

    def _mudar_tema(self, novo):
        """Grava o tema escolhido e oferece reabrir o programa ja com ele."""
        if novo not in ("prancheta", "grafite"):
            return
        if not mapa.gravar_config({"tema": novo}):
            messagebox.showerror("Tema", "Não consegui gravar a configuração em:\n%s"
                                 % mapa.pasta_cache(), parent=self)
            return
        if TEMAS[novo] is TEMA:
            return
        if not messagebox.askyesno(
                "Tema", "O tema %s vale a partir da próxima vez que o programa abrir.\n\n"
                        "Reabrir agora?" % TEMAS[novo]["nome"], parent=self):
            return
        if not self._confirmar_descarte("Reabrir"):
            return
        if not self.alteracoes_pendentes or self._descartou:     # B1.9
            apagar_autosave()
        if not reabrir_programa():
            messagebox.showerror("Tema", "Não consegui reabrir o programa sozinho. "
                                 "Feche e abra de novo para ver o tema %s."
                                 % TEMAS[novo]["nome"], parent=self)
            return
        self.destroy()

    def acao_configuracoes(self):
        """B0.83: tela de Configuracoes (tema, mapa, pasta de configuracao)."""
        dialogo = DialogConfiguracoes(self)
        if not dialogo.resultado:
            return
        fonte = dialogo.resultado["fonte"]
        mapa.gravar_config({"fonte": None if fonte == "auto" else fonte,
                            "atualizar_sozinho": dialogo.resultado["atualizar_sozinho"]})
        if dialogo.resultado.get("procurar"):
            self.after(50, lambda: self.verificar_atualizacao(manual=True))
        tela = getattr(self, "tela_inicio", None)
        mapa_cidade = getattr(tela, "mapa_cidade", None)
        if mapa_cidade is not None:
            try:
                mapa_cidade.trocar_fonte(mapa.fonte_inicial(bool(TEMA.get("escuro"))))
                tela._mostrar_fonte_mapa()
            except (tk.TclError, AttributeError):
                pass
        self._mudar_tema(dialogo.resultado["tema"])

    # ---------------- B0.84: atualizacao automatica ----------------
    def _url_atualizacao(self):
        return os.environ.get("WASPFIBER_ATUALIZACAO") or (
            self.conexao.url if self.conexao else nuvem.SERVIDOR_PADRAO)

    def _checagem_ao_abrir(self):
        """Ao abrir: confere em silencio (sem internet, nao fala nada)."""
        config = mapa.ler_config()
        try:
            falhou = atualizar.falha_da_ultima_troca()      # B1.9: a troca nao deu certo
        except OSError:
            falhou = None
        if falhou:
            mapa.gravar_config({"atualizado_de": None})
            messagebox.showwarning("Atualização", falhou, parent=self)
            config["atualizado_de"] = None
        if config.get("atualizado_de") and config["atualizado_de"] != VERSAO:
            mapa.gravar_config({"atualizado_de": None})
            messagebox.showinfo("Atualização", "WaspFiber atualizado: %s → %s."
                                % (config["atualizado_de"], VERSAO), parent=self)
        if config.get("atualizar_sozinho", True) is False:
            return
        if not (atualizar.pode_se_trocar() or os.environ.get("WASPFIBER_ATUALIZACAO")):
            return                     # rodando pelo .py: so quando pedir
        self.verificar_atualizacao(manual=False)

    def verificar_atualizacao(self, manual=True):
        if getattr(self, "_procurando_versao", False):
            return
        self._procurando_versao = True
        url = self._url_atualizacao()
        if manual:
            self.status.config(text="Procurando versão nova...")

        def pronto(info, erro):
            self._procurando_versao = False
            if erro is not None:
                if manual:
                    self.status.config(text="")
                    messagebox.showwarning("Atualização", str(erro), parent=self)
                return
            if not info:
                if manual:
                    self.status.config(text="")
                    messagebox.showinfo("Atualização", "Você já está na versão mais nova (%s)."
                                        % VERSAO, parent=self)
                return
            if not manual and mapa.ler_config().get("pular_versao") == info.get("versao"):
                return
            if self.grab_current() is not None and not manual:
                # tem dialogo aberto: tenta de novo daqui a pouco
                self.after(20000, lambda: self.verificar_atualizacao(manual=False))
                return
            self.status.config(text="")
            self._oferecer_atualizacao(info, url)

        em_segundo_plano(self, lambda: atualizar.consultar(url, VERSAO), pronto)

    def acao_procurar_atualizacao(self):
        self.verificar_atualizacao(manual=True)

    def _oferecer_atualizacao(self, info, url):
        dialogo = DialogAtualizacao(self, info, url)
        if dialogo.resultado == "pular":
            mapa.gravar_config({"pular_versao": info.get("versao")})
            return
        if dialogo.resultado != "atualizar" or not dialogo.arquivo:
            return
        if not atualizar.pode_se_trocar():
            messagebox.showinfo("Atualização", "Versão nova baixada em:\n%s\n\nComo este programa "
                                "roda pelo código-fonte, troque o arquivo à mão." % dialogo.arquivo,
                                parent=self)
            return
        if not self._confirmar_descarte("Atualizar"):
            return
        try:
            destino = atualizar.trocar_e_reabrir(dialogo.arquivo)
        except OSError as erro:
            messagebox.showerror("Atualização", "Não consegui trocar o programa:\n%s" % erro,
                                 parent=self)
            return
        mapa.gravar_config({"pular_versao": None, "atualizado_de": VERSAO})
        if not self.alteracoes_pendentes or self._descartou:     # B1.9
            apagar_autosave()
        liberar_instancia()
        self.status.config(text="Atualizando para %s: o programa vai reabrir sozinho..."
                           % os.path.basename(destino))
        self.update_idletasks()
        self.after(300, self.destroy)

    # comandos mostrados quando a paleta abre sem nada digitado
    PALETA_INICIAL = ("Novo equipamento", "Rastrear caminho da fibra",
                      "Pendências e capacidade", "Salvar", "Início (cidades e diagramas)",
                      "Exportar diagrama", "Relatório PDF completo", "Organizar layout")

    def _itens_menu(self):
        c = {nome: (ic, nome, atalho, fn) for ic, nome, atalho, fn, _ in self._comandos()}
        grupo = lambda *nomes: [c[n] for n in nomes]
        return (grupo("Início (cidades e diagramas)") + [None]
                + grupo("Novo diagrama", "Salvar", "Salvar como cópia",
                        "Importar diagrama de arquivo") + [None]
                + grupo("Exportar diagrama", "Relatório PDF completo",
                        "Planilha para o Excel (CSV)") + [None]
                + grupo("Localização do diagrama (mapa)", "Abrir no Google Maps",
                        "Abrir no Google Earth") + [None]
                + grupo("Criar vários equipamentos", "Pendências e capacidade") + [None]
                + grupo("Configurações") + [None]
                + grupo("Como usar", "Autoteste", "Sair do WaspFiber"))

    # ---------------- aparencia ----------------
    def _aplicar_estilo(self):
        """Veste a janela inteira com o tema ativo: cores, tipografia e
        bordas. O tkinter so deixa customizar a fundo com o tema 'clam'."""
        t = TEMA
        self.configure(bg=t["ui_fundo"])
        try:
            import tkinter.font as tkfont
            familia = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
            disponiveis = set(tkfont.families(self))
            if familia not in disponiveis:
                familia = "TkDefaultFont"
            for nome, tamanho in (("TkDefaultFont", 9), ("TkTextFont", 9),
                                  ("TkMenuFont", 9), ("TkHeadingFont", 9)):
                try:
                    fonte = tkfont.nametofont(nome)
                    if familia != "TkDefaultFont":
                        fonte.configure(family=familia, size=tamanho)
                except tk.TclError:
                    pass
            self.fonte_ui = familia if familia != "TkDefaultFont" else "TkDefaultFont"
            self.fonte_titulo = ("Segoe UI Semibold" if "Segoe UI Semibold" in disponiveis
                                 else self.fonte_ui)
        except Exception:
            self.fonte_ui = "TkDefaultFont"
            self.fonte_titulo = "TkDefaultFont"
        self.fonte_acao = tkfont.Font(self, name="WaspAction", family=self.fonte_titulo, size=10,
                                      exists="WaspAction" in tkfont.names(self))

        estilo = ttk.Style(self)
        try:
            estilo.theme_use("clam")
        except tk.TclError:
            pass
        estilo.configure(".", background=t["ui_fundo"], foreground=t["ui_texto"],
                         fieldbackground=t["ui_campo"], bordercolor=t["ui_borda"],
                         lightcolor=t["ui_borda"], darkcolor=t["ui_borda"],
                         focuscolor=t["ui_acento"], borderwidth=0)
        estilo.configure("TFrame", background=t["ui_fundo"])
        estilo.configure("Painel.TFrame", background=t["ui_painel"])
        estilo.configure("TLabel", background=t["ui_fundo"], foreground=t["ui_texto"])
        estilo.configure("Fraco.TLabel", foreground=t["ui_texto_fraco"])
        estilo.configure("Secao.TLabel", foreground=t["ui_texto_fraco"],
                         font=(self.fonte_ui, 8))
        estilo.configure("Titulo.TLabel", foreground=t["ui_texto"],
                         font=(self.fonte_ui, 11, "bold"))
        estilo.configure("Status.TLabel", background=t["ui_painel"],
                         foreground=t["ui_texto_fraco"])

        estilo.configure("TButton", background=t["ui_painel"], foreground=t["ui_texto"],
                         borderwidth=0, focusthickness=0, padding=(9, 7),
                         relief="flat", anchor="center")
        estilo.map("TButton",
                   background=[("pressed", t["ui_acento"]), ("active", t["ui_hover"])],
                   foreground=[("pressed", t["ui_acento_texto"])])
        estilo.configure("Acento.TButton", background=t["ui_acento"],
                         foreground=t["ui_acento_texto"], font="WaspAction")
        estilo.map("Acento.TButton", background=[("active", t.get("ui_acento_hover", t["ui_acento"]))])
        estilo.configure("Discreto.TButton", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], padding=(2, 5),
                         font=(self.fonte_ui, 8))
        estilo.map("Discreto.TButton", background=[("active", t["ui_hover"])],
                   foreground=[("active", t["ui_texto"])])

        estilo.configure("Treeview", background=t["ui_painel"],
                         fieldbackground=t["ui_painel"], foreground=t["ui_texto"],
                         borderwidth=0, rowheight=ppx(26))
        estilo.map("Treeview", background=[("selected", t["ui_acento"])],
                   foreground=[("selected", t["ui_acento_texto"])])
        estilo.configure("Treeview.Heading", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], borderwidth=0,
                         relief="flat", padding=(6, 4))
        estilo.map("Treeview.Heading", background=[("active", t["ui_hover"])])
        estilo.configure("Lateral.Treeview", background=t["ui_fundo"],
                         fieldbackground=t["ui_fundo"], foreground=t["ui_texto"],
                         borderwidth=0, rowheight=ppx(25), indent=14)
        estilo.map("Lateral.Treeview", background=[("selected", t["ui_hover"])],
                   foreground=[("selected", t["ui_acento"])])
        estilo.layout("Lateral.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        for classe in ("TEntry", "TCombobox", "TSpinbox"):
            estilo.configure(classe, fieldbackground=t["ui_campo"],
                             background=t["ui_campo"], foreground=t["ui_texto"],
                             bordercolor=t["ui_contorno"], arrowcolor=t["ui_texto_fraco"],
                             insertcolor=t["ui_texto"], padding=(7, 5))
            estilo.map(classe, bordercolor=[("focus", t["ui_acento"])])
            estilo.configure("Acesso." + classe, padding=(10, 8))
        estilo.map("TCombobox", fieldbackground=[("readonly", t["ui_campo"])],
                   foreground=[("readonly", t["ui_texto"])])
        self.option_add("*Toplevel.background", t["ui_fundo"])
        self.option_add("*Frame.background", t["ui_fundo"])
        self.option_add("*TCombobox*Listbox.background", t["ui_painel"])
        self.option_add("*TCombobox*Listbox.foreground", t["ui_texto"])
        self.option_add("*TCombobox*Listbox.selectBackground", t["ui_acento"])
        self.option_add("*TCombobox*Listbox.selectForeground", t["ui_acento_texto"])

        estilo.configure("TScrollbar", background=t["ui_borda"], troughcolor=t["ui_fundo"],
                         bordercolor=t["ui_fundo"], arrowcolor=t["ui_texto_fraco"],
                         width=10)
        estilo.map("TScrollbar", background=[("active", t["ui_texto_fraco"])])
        # barras de rolagem finas, sem as setinhas
        for orient, eixo in (("Vertical", "ns"), ("Horizontal", "we")):
            estilo.layout("%s.TScrollbar" % orient, [
                ("%s.Scrollbar.trough" % orient, {"sticky": eixo, "children": [
                    ("%s.Scrollbar.thumb" % orient, {"expand": "1", "sticky": "nswe"})]})])
        estilo.configure("TScrollbar", arrowsize=8, gripcount=0)
        estilo.configure("TSeparator", background=t["ui_borda"])
        estilo.configure("TLabelframe", background=t["ui_fundo"],
                         bordercolor=t["ui_borda"], foreground=t["ui_texto_fraco"])
        estilo.configure("TLabelframe.Label", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"])
        estilo.configure("TNotebook", background=t["ui_fundo"], borderwidth=0)
        estilo.configure("TNotebook.Tab", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], padding=(14, 7), borderwidth=0)
        estilo.map("TNotebook.Tab", background=[("selected", t["ui_painel"])],
                   foreground=[("selected", t["ui_texto"])])
        # B0.54: bolinha escura com borda fina (o clam desenha branca por padrao)
        borda_ind = t.get("ui_trilho", t["ui_borda"])
        for classe in ("TRadiobutton", "TCheckbutton"):
            estilo.configure(classe, background=t["ui_fundo"], foreground=t["ui_texto"],
                             indicatorcolor=t["ui_campo"], indicatorbackground=t["ui_campo"],
                             indicatorforeground=t["ui_acento"],
                             upperbordercolor=borda_ind, lowerbordercolor=borda_ind)
            estilo.map(classe, indicatorcolor=[("selected", t["ui_acento"])],
                       indicatorbackground=[("pressed", t["ui_hover"]), ("", t["ui_campo"])],
                       background=[("active", t["ui_fundo"])])

        # widgets classicos (listbox, text, menu) nao usam ttk
        self.option_add("*Listbox.background", t["ui_painel"])
        self.option_add("*Listbox.foreground", t["ui_texto"])
        self.option_add("*Listbox.selectBackground", t["ui_acento"])
        self.option_add("*Listbox.selectForeground", t["ui_acento_texto"])
        self.option_add("*Listbox.highlightThickness", 0)
        self.option_add("*Listbox.borderWidth", 0)
        self.option_add("*Text.background", t["ui_campo"])
        self.option_add("*Text.foreground", t["ui_texto"])
        self.option_add("*Text.insertBackground", t["ui_texto"])
        self.option_add("*Text.highlightThickness", 0)
        self.option_add("*Menu.background", t["ui_painel"])
        self.option_add("*Menu.foreground", t["ui_texto"])
        self.option_add("*Menu.activeBackground", t["ui_acento"])
        self.option_add("*Menu.activeForeground", t["ui_acento_texto"])
        self.option_add("*Menu.borderWidth", 0)
        self.option_add("*Menu.relief", "flat")
        self.option_add("*Toplevel.background", t["ui_fundo"])
        # widgets classicos que nao vem do ttk: o corpo dos dialogos (Frame),
        # e os campos/botoes da caixinha de pergunta (askstring)
        self.option_add("*Frame.background", t["ui_fundo"])
        self.option_add("*Label.background", t["ui_fundo"])
        self.option_add("*Label.foreground", t["ui_texto"])
        self.option_add("*Entry.background", t["ui_campo"])
        self.option_add("*Entry.foreground", t["ui_texto"])
        self.option_add("*Entry.insertBackground", t["ui_texto"])
        self.option_add("*Entry.selectBackground", t["ui_acento"])
        self.option_add("*Entry.selectForeground", t["ui_acento_texto"])
        self.option_add("*Entry.relief", "flat")
        self.option_add("*Entry.highlightThickness", 1)
        self.option_add("*Entry.highlightBackground", t["ui_borda"])
        self.option_add("*Entry.highlightColor", t["ui_acento"])
        self.option_add("*Button.background", t["ui_painel"])
        self.option_add("*Button.foreground", t["ui_texto"])
        self.option_add("*Button.activeBackground", t["ui_hover"])
        self.option_add("*Button.activeForeground", t["ui_texto"])
        self.option_add("*Button.relief", "flat")
        self.option_add("*Button.borderWidth", 0)
        self.option_add("*Button.highlightThickness", 0)
        self.option_add("*Button.padX", 14)
        self.option_add("*Button.padY", 4)

    def _secao(self, pai, texto):
        """Titulo de secao: maiusculas pequenas e discretas, com uma regua."""
        quadro = ttk.Frame(pai)
        quadro.pack(fill="x", pady=(14, 6))
        ttk.Label(quadro, text=espacado(texto.upper()),
                  style="Secao.TLabel").pack(anchor="w")
        ttk.Separator(quadro, orient="horizontal").pack(fill="x", pady=(5, 0))
        return quadro

    def _montar_layout(self):
        """Layout 'minimo + Ctrl+K' (B0.24): barra fina no topo com o campo de
        comando, equipamentos em cartoes na lateral e o diagrama ocupando o
        resto, com os controles de zoom flutuando no canto."""
        t = TEMA
        BotaoIcone = nix_ui.BotaoIcone
        self._sel_eq_id = None
        self.cartoes = {}
        self.paleta = None

        # ----- rodape -----
        rodape = tk.Frame(self, bg=t["ui_painel"])
        rodape.pack(fill="x", side="bottom")
        tk.Frame(rodape, bg=t["ui_borda"], height=1).pack(fill="x")
        self.status = ttk.Label(rodape, text="Pronto", style="Status.TLabel")
        self.status.pack(side="left", padx=14, pady=6)
        self.status_direita = ttk.Label(rodape, text="Ctrl+K  Comandos     F1  Ajuda",
                                        style="Status.TLabel")
        self.status_direita.pack(side="right", padx=14, pady=6)

        # ----- barra do topo -----
        barra = tk.Frame(self, bg=t["ui_fundo"])
        barra.pack(fill="x", padx=14, pady=7)
        tk.Frame(self, bg=t["ui_borda"], height=1).pack(fill="x")
        BotaoIcone(barra, t, "house", dica="Início: cidades e diagramas",
                   comando=self.mostrar_inicio).pack(side="left", padx=(0, 8))
        marca = tk.Label(barra, image=nix_ui.logo_cabecalho(40), bg=t["ui_fundo"])
        marca.pack(side="left")
        nix_ui.Tooltip(marca, "%s %s" % (APP_NOME, VERSAO), t)
        self.lbl_arquivo = tk.Label(barra, text="", bg=t["ui_fundo"], fg=t["ui_texto"], justify="left",
                                    font=(self.fonte_titulo, 10))
        self.lbl_arquivo.pack(side="left", padx=(10, 0))
        # Reserve espaço para o menu, o estado de envio e os controles à direita.
        barra.bind("<Configure>", lambda e: self.lbl_arquivo.configure(
            wraplength=max(ppx(180), e.width - ppx(740))))
        self.lbl_alterado = tk.Label(barra, text="", bg=t["ui_fundo"], fg=t["ui_acento"],
                                     font=(self.fonte_ui, 10))
        self.lbl_alterado.pack(side="left", padx=(4, 0))
        nix_ui.Tooltip(self.lbl_alterado, "Alterações não salvas (Ctrl+S)", t)
        # B0.34: onde fica este diagrama (POP / caixa de emenda / CTO)
        self.botao_local = BotaoIcone(barra, t, "map-pin", texto="Definir localização",
                                      comando=self.acao_local, variante="normal")
        self.botao_local.pack(side="left", padx=(14, 0))
        self.dica_local = nix_ui.Tooltip(self.botao_local, "Localização do diagrama no mapa", t)

        self.botao_menu = BotaoIcone(barra, t, "ellipsis", dica="Menu")
        self.botao_menu.pack(side="right")
        BotaoIcone(barra, t, "save", texto="Salvar", variante="acento", dica="Salvar (Ctrl+S)",
                   comando=self.acao_salvar).pack(side="right", padx=(10, 8))
        self.menu_principal = nix_ui.MenuSuspenso(self.botao_menu, t, self._itens_menu(),
                                                  alinhar="direita")
        self.botao_menu.comando = self.menu_principal.abrir
        BotaoIcone(barra, t, "redo-2", dica="Refazer  (Ctrl+Y)",
                   comando=self.acao_refazer).pack(side="right")
        BotaoIcone(barra, t, "undo-2", dica="Desfazer  (Ctrl+Z)",
                   comando=self.acao_desfazer).pack(side="right")

        # campo de comando no meio: clicar (ou Ctrl+K) abre a paleta
        self.campo_comando = tk.Frame(barra, bg=t["ui_painel"], cursor="xterm",
                                      highlightthickness=1, highlightbackground=t["ui_borda"])
        self.campo_comando.pack(side="left", expand=True, padx=16)
        partes = (tk.Label(self.campo_comando, image=nix_ui.icone("search", "fraco"),
                           bg=t["ui_painel"]),
                  tk.Label(self.campo_comando, text="Buscar comandos",
                           bg=t["ui_painel"], fg=t["ui_texto_fraco"], width=18, anchor="w",
                           font=(self.fonte_ui, 9)),
                  tk.Label(self.campo_comando, text="Ctrl+K", bg=t["ui_borda"],
                           fg=t["ui_texto_fraco"], font=(self.fonte_ui, 8), padx=6))
        partes[0].pack(side="left", padx=(10, 6), pady=6)
        partes[1].pack(side="left")
        partes[2].pack(side="left", padx=8)
        for parte in (self.campo_comando,) + partes:
            parte.bind("<ButtonRelease-1>", lambda _e: self.abrir_paleta())

        # ----- barra lateral -----
        lateral = tk.Frame(self, bg=t["ui_fundo"], width=ppx(260))
        lateral.pack(side="left", fill="y")
        lateral.pack_propagate(False)
        topo = tk.Frame(lateral, bg=t["ui_fundo"])
        topo.pack(fill="x", padx=(16, 8), pady=(12, 10))
        self.lbl_qtd_eq = tk.Label(topo, text="Equipamentos", bg=t["ui_fundo"],
                                   fg=t["ui_texto"], font=(self.fonte_titulo, 11))
        self.lbl_qtd_eq.pack(side="left")
        BotaoIcone(topo, t, "plus", dica="Novo equipamento", variante="suave",
                   comando=self.acao_novo_equipamento).pack(side="right")
        BotaoIcone(topo, t, "layers", dica="Criar vários",
                   comando=self.acao_criar_lote).pack(side="right")

        # detalhe do equipamento selecionado (some quando nao ha selecao)
        self.painel_detalhe = tk.Frame(lateral, bg=t["ui_fundo"], height=ppx(340))
        self.painel_detalhe.pack_propagate(False)
        self._montar_detalhe(self.painel_detalhe)

        def _dividir_lateral(evento):
            # B0.55: o detalhe ocupa no maximo ~48% da lateral, pra lista de
            # equipamentos nao ficar espremida em telas baixas
            altura = max(ppx(200), min(ppx(340), int(evento.height * 0.48)))
            if int(self.painel_detalhe.cget("height")) != altura:
                self.painel_detalhe.configure(height=altura)
        lateral.bind("<Configure>", _dividir_lateral, add="+")

        # lista de cartoes com rolagem
        quadro_lista = tk.Frame(lateral, bg=t["ui_fundo"])
        quadro_lista.pack(fill="both", expand=True)
        self._quadro_lista = quadro_lista
        barra_lista = ttk.Scrollbar(quadro_lista, orient="vertical")
        self.tela_cartoes = tk.Canvas(quadro_lista, bg=t["ui_fundo"], highlightthickness=0,
                                      bd=0, yscrollcommand=nix_ui.rolagem_automatica(barra_lista))
        barra_lista.configure(command=self.tela_cartoes.yview)
        self.tela_cartoes.pack(side="left", fill="both", expand=True)
        self.quadro_cartoes = tk.Frame(self.tela_cartoes, bg=t["ui_fundo"])
        janela_id = self.tela_cartoes.create_window(0, 0, window=self.quadro_cartoes,
                                                    anchor="nw")
        self.quadro_cartoes.bind("<Configure>", lambda _e: self.tela_cartoes.configure(
            scrollregion=self.tela_cartoes.bbox("all")))
        self.tela_cartoes.bind("<Configure>", lambda e: self.tela_cartoes.itemconfigure(
            janela_id, width=e.width))
        for alvo in (self.tela_cartoes, self.quadro_cartoes):
            alvo.bind("<MouseWheel>", self._rolar_cartoes)
            alvo.bind("<Button-4>", self._rolar_cartoes)
            alvo.bind("<Button-5>", self._rolar_cartoes)
        self.vazio = tk.Frame(self.quadro_cartoes, bg=t["ui_fundo"])
        BotaoIcone(self.vazio, t, "plus", texto="Novo equipamento", variante="acento",
                   comando=self.acao_novo_equipamento).pack(anchor="w", pady=2)

        tk.Frame(self, bg=t["ui_borda"], width=1).pack(side="left", fill="y")

        # ----- diagrama -----
        direita = tk.Frame(self, bg=t["fundo"])
        direita.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(direita, bg=TEMA["fundo"], highlightthickness=0, borderwidth=0,
                                closeenough=4.0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._fundo_press)
        self.canvas.bind("<B1-Motion>", self._fundo_motion)
        self.canvas.bind("<ButtonRelease-1>", self._fundo_release)
        self.canvas.bind("<Configure>", lambda _e: self.rede.equipamentos or
                         self._desenhar_canvas())        # rede vazia: recentraliza o convite
        self.canvas.bind("<MouseWheel>", self._roda)              # Windows/Mac
        self.canvas.bind("<Button-4>", lambda e: self.aplicar_zoom(1.2, (e.x, e.y)))   # Linux
        self.canvas.bind("<Button-5>", lambda e: self.aplicar_zoom(1 / 1.2, (e.x, e.y)))

        # dica flutuante no alto do diagrama (aparece so quando ha porta escolhida)
        self.lbl_dica = tk.Label(direita, text="", bg=t["ui_painel"], fg=t["ui_texto"],
                                 padx=14, pady=7, font=(self.fonte_ui, 9))

        # controles flutuando no canto do diagrama
        flutuante = tk.Frame(direita, bg=t["ui_painel"], highlightthickness=1,
                              highlightbackground=t["ui_borda"], highlightcolor=t["ui_borda"], padx=4, pady=3)
        flutuante.place(relx=1.0, rely=1.0, x=-18, y=-18, anchor="se")
        BotaoIcone(flutuante, t, "zoom-out", dica="Afastar", variante="normal",
                   comando=lambda: self.aplicar_zoom(1 / 1.2)).pack(side="left")
        self.lbl_zoom = tk.Label(flutuante, text="100%", bg=t["ui_painel"],
                                 fg=t["ui_texto_fraco"], width=5, font=(self.fonte_ui, 8))
        self.lbl_zoom.pack(side="left")
        BotaoIcone(flutuante, t, "zoom-in", dica="Aproximar", variante="normal",
                   comando=lambda: self.aplicar_zoom(1.2)).pack(side="left")
        tk.Frame(flutuante, bg=t["ui_borda"], width=1, height=18).pack(side="left", padx=4)
        BotaoIcone(flutuante, t, "maximize-2", dica="Centralizar", variante="normal",
                   comando=lambda: self.atualizar_tudo(centralizar=True)).pack(side="left")
        self.botao_potencia = BotaoIcone(flutuante, t, "activity", variante="acento",
                                         dica="Mostrar / ocultar a potência (dBm)  (P)",
                                         comando=self.acao_alternar_potencia)
        self.botao_potencia.pack(side="left")
        BotaoIcone(flutuante, t, "layout-grid", dica="Organizar layout", variante="normal",
                   comando=self.acao_organizar).pack(side="left")

        # B0.56: legenda fixa no canto (legivel em qualquer zoom)
        self.painel_legenda = tk.Frame(direita, bg=t["ui_painel"], padx=10, pady=8,
                                       highlightthickness=1, highlightbackground=t["ui_borda"],
                                       highlightcolor=t["ui_borda"])
        self._legenda_atual = None

        self.menu_contexto = nix_ui.MenuSuspenso(self.canvas, t, [])
        # Esc fecha o que estiver aberto; clique fora fecha a paleta
        self.bind_all("<ButtonPress-1>", self._clique_fora_da_paleta, add="+")

    def _atualizar_legenda(self, potencias):
        """Painel no canto de baixo do diagrama: polimento e, com potencia
        informada, as faixas de sinal. So refaz quando muda."""
        t = TEMA
        com_sinal = bool(potencias and potencias.get("fontes"))
        chave = (bool(self.rede.equipamentos), com_sinal)
        if chave == self._legenda_atual:
            return
        self._legenda_atual = chave
        painel = self.painel_legenda
        for filho in painel.winfo_children():
            filho.destroy()
        if not self.rede.equipamentos:
            painel.place_forget()
            return
        linhas = [("POLIMENTO", [("APC", t["apc"]), ("UPC", t["upc"])])]
        if com_sinal:
            linhas.insert(0, ("SINAL", [("OK", t["uso"]), ("< -25 dBm", t["ui_aviso"]),
                                        ("< -28 dBm", t["ui_erro"])]))
        for i, (titulo, itens) in enumerate(linhas):
            tk.Label(painel, text=titulo.capitalize(), bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                     font=(self.fonte_titulo, 9), anchor="w").grid(row=i, column=0, sticky="w",
                                                               pady=(0 if i == 0 else 4, 0))
            linha = tk.Frame(painel, bg=t["ui_painel"])
            linha.grid(row=i, column=1, sticky="w", padx=(6, 0), pady=(0 if i == 0 else 4, 0))
            for texto, cor in itens:
                tk.Frame(linha, bg=cor, width=ppx(9), height=ppx(9)).pack(side="left", padx=(6, 4))
                tk.Label(linha, text=texto, bg=t["ui_painel"], fg=t["ui_texto"],
                         font=(self.fonte_ui, 8)).pack(side="left")
        painel.place(relx=0.0, rely=1.0, x=18, y=-18, anchor="sw")

    def _montar_detalhe(self, pai):
        t = TEMA
        BotaoIcone = nix_ui.BotaoIcone
        tk.Frame(pai, bg=t["ui_borda"], height=1).pack(fill="x")
        cab = tk.Frame(pai, bg=t["ui_fundo"])
        cab.pack(fill="x", padx=(12, 8), pady=(10, 2))
        self.det_icone = tk.Label(cab, bg=t["ui_fundo"])
        self.det_icone.pack(side="left")
        self.det_nome = tk.Label(cab, text="", bg=t["ui_fundo"], fg=t["ui_texto"],
                                 anchor="w", font=(self.fonte_ui, 10))
        self.det_nome.pack(side="left", padx=(8, 0), fill="x", expand=True)
        acoes = tk.Frame(pai, bg=t["ui_fundo"])
        acoes.pack(fill="x", padx=(8, 8), pady=(0, 4))
        for nome, dica, cmd in (("pencil", "Editar equipamento", self.acao_editar_equipamento),
                                ("copy", "Duplicar  (Ctrl+D)", self.acao_duplicar_equipamento),
                                ("arrow-left-right", "Inverter lado das portas",
                                 self.acao_inverter_lado),
                                ("rotate-cw", "Girar (vertical / horizontal)",
                                 self.acao_girar_dio),
                                ("route", "Rastrear a porta escolhida  (Ctrl+R)",
                                 self.acao_rastrear),
                                ("trash-2", "Excluir equipamento",
                                 self.acao_remover_equipamento)):
            BotaoIcone(acoes, t, nome, dica=dica, comando=cmd).pack(side="left")

        sub = tk.Frame(pai, bg=t["ui_fundo"])
        sub.pack(fill="x", padx=(16, 8), pady=(6, 2))
        self.det_titulo_portas = tk.Label(sub, text=espacado("PORTAS"), bg=t["ui_fundo"],
                                          fg=t["ui_texto_fraco"], font=(self.fonte_ui, 8))
        self.det_titulo_portas.pack(side="left")
        self.det_botoes_modulo = tk.Frame(sub, bg=t["ui_fundo"])
        self.det_botoes_modulo.pack(side="right")
        for nome, dica, cmd in (("trash-2", "Excluir o módulo escolhido", self.acao_remover_modulo),
                                ("pencil", "Editar o módulo escolhido", self.acao_editar_modulo),
                                ("plus", "Novo módulo", self.acao_novo_modulo)):
            BotaoIcone(self.det_botoes_modulo, t, nome, dica=dica,
                       comando=cmd).pack(side="right")

        quadro = tk.Frame(pai, bg=t["ui_fundo"])
        quadro.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 6))
        barra = ttk.Scrollbar(quadro, orient="vertical")
        self.arvore = ttk.Treeview(quadro, columns=("info",), show="tree",
                                   style="Lateral.Treeview", selectmode="browse",
                                   yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.arvore.yview)
        self.arvore.column("#0", width=150)
        self.arvore.column("info", width=70, anchor="e")
        self.arvore.pack(side="left", fill="both", expand=True)
        self.arvore.bind("<Double-Button-1>", lambda _: self.acao_abrir_item_arvore())
        self.arvore.bind("<Return>", lambda _: self.acao_abrir_item_arvore())
        self.arvore.tag_configure("livre", foreground=t["ui_texto_fraco"])
        self.arvore.tag_configure("uso", foreground=t["ui_ok"])
        self.arvore.tag_configure("modulo", foreground=t["ui_texto"])

    def _rolar_cartoes(self, evento):
        if getattr(evento, "num", None) == 4 or getattr(evento, "delta", 0) > 0:
            passo = -1
        else:
            passo = 1
        if self.tela_cartoes.yview() != (0.0, 1.0):
            self.tela_cartoes.yview_scroll(passo * 2, "units")
        return "break"

    def _mostrar_dica(self, texto):
        """Balao no alto do diagrama; texto vazio esconde."""
        if texto:
            self.lbl_dica.configure(text=texto)
            self.lbl_dica.place(relx=0.5, y=14, anchor="n")
            self.lbl_dica.lift()
        else:
            self.lbl_dica.place_forget()

    def _tecla_esc(self, _evento=None):
        """Esc fecha, nesta ordem: paleta, menu, porta escolhida, destaque."""
        if not self._evento_na_principal(_evento):
            return                       # Esc de um dialogo e do dialogo
        if self.paleta is not None:
            self.fechar_paleta()
        elif self.menu_principal.aberto():
            self.menu_principal.fechar()
        elif self.menu_contexto.aberto():
            self.menu_contexto.fechar()
        elif self.porta_selecionada is not None:
            self._limpar_selecao()
        elif self.destaque:
            self.acao_limpar_destaque()

    # ---------------- paleta de comandos (Ctrl+K) ----------------
    def abrir_paleta(self, texto=""):
        if getattr(self, "tela_inicio", None) is not None and self.tela_inicio.visivel():
            return
        """Campo unico pra achar qualquer comando OU qualquer coisa na rede
        (equipamento, modulo, cliente, porta). Setas escolhem, Enter executa."""
        if self.paleta is not None:
            self.fechar_paleta()
            return
        self.menu_principal.fechar()
        t = TEMA
        self.paleta = tk.Frame(self, bg=t["ui_borda"])
        corpo = tk.Frame(self.paleta, bg=t["ui_painel"])
        corpo.pack(padx=1, pady=1, fill="both")
        linha = tk.Frame(corpo, bg=t["ui_painel"])
        linha.pack(fill="x", padx=12, pady=10)
        tk.Label(linha, image=nix_ui.icone("search", "texto"),
                 bg=t["ui_painel"]).pack(side="left")
        self.var_paleta = tk.StringVar(value=texto)
        self.e_paleta = tk.Entry(linha, textvariable=self.var_paleta, bg=t["ui_painel"],
                                 fg=t["ui_texto"], insertbackground=t["ui_texto"],
                                 relief="flat", bd=0, highlightthickness=0, width=52,
                                 font=(self.fonte_ui, 11))
        self.e_paleta.pack(side="left", padx=8, fill="x", expand=True)
        tk.Frame(corpo, bg=t["ui_borda"], height=1).pack(fill="x")
        self.lista_paleta = tk.Frame(corpo, bg=t["ui_painel"])
        self.lista_paleta.pack(fill="x", pady=4)
        tk.Label(corpo, text="ENTER executa   ·   setas escolhem   ·   ESC fecha",
                 bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                 font=(self.fonte_ui, 8)).pack(anchor="w", padx=12, pady=(2, 8))

        self.e_paleta.bind("<Down>", lambda _e: self._mover_paleta(1))
        self.e_paleta.bind("<Up>", lambda _e: self._mover_paleta(-1))
        self.e_paleta.bind("<Return>", lambda _e: self._executar_paleta())
        self.e_paleta.bind("<KP_Enter>", lambda _e: self._executar_paleta())
        self.e_paleta.bind("<Escape>", lambda _e: (self.fechar_paleta(), "break")[1])
        self.var_paleta.trace_add("write", lambda *_: self._filtrar_paleta())
        self._filtrar_paleta()

        self.update_idletasks()
        y = self.campo_comando.winfo_rooty() - self.winfo_rooty() - 2
        centro = (self.campo_comando.winfo_rootx() - self.winfo_rootx()
                  + self.campo_comando.winfo_width() // 2)
        meia = self.paleta.winfo_reqwidth() // 2
        centro = max(meia + 6, min(centro, self.winfo_width() - meia - 6))
        self.paleta.place(x=centro, y=max(y, 6), anchor="n")
        self.paleta.lift()
        self.e_paleta.focus_set()
        self.e_paleta.icursor("end")

    def fechar_paleta(self):
        if self.paleta is not None:
            self.paleta.destroy()
            self.paleta = None
            try:
                self.canvas.focus_set()
            except tk.TclError:
                pass

    def _clique_fora_da_paleta(self, evento):
        if self.paleta is None:
            return
        if nix_ui.dentro_de(evento.widget, self.paleta) or \
                nix_ui.dentro_de(evento.widget, self.campo_comando):
            return
        self.fechar_paleta()

    def resultados_paleta(self, texto):
        """Lista (icone, titulo, detalhe/atalho, funcao, secao) pro texto
        digitado. Separada da tela pra poder ser testada."""
        termo = sem_acento(texto).strip()
        comandos = self._comandos()
        if not termo:
            por_nome = {c[1]: c for c in comandos}
            return [(por_nome[n][0], n, por_nome[n][2], por_nome[n][3], "SUGESTÕES")
                    for n in self.PALETA_INICIAL if n in por_nome]
        palavras = termo.split()
        no_titulo, nas_extras = [], []
        for ic, nome, atalho, funcao, extras in comandos:
            titulo = sem_acento(nome)
            tudo = titulo + " " + sem_acento(extras)
            if all(p in titulo for p in palavras):
                no_titulo.append((ic, nome, atalho, funcao, "COMANDOS"))
            elif all(p in tudo for p in palavras):
                nas_extras.append((ic, nome, atalho, funcao, "COMANDOS"))
        saida = no_titulo[:6]

        icones = {"modulo": "box", "fusao": "cable", "porta": "activity"}
        achados = buscar(self.rede, texto, limite=40)
        primeira_porta = None
        for achado in achados[:8]:
            if achado["tipo"] == "equipamento":
                eq = self.rede.equipamentos.get(achado["eq_id"])
                ic = nix_ui.ICONE_POR_TIPO.get(eq.tipo if eq else "", "box")
            else:
                ic = icones.get(achado["tipo"], "box")
            detalhe = achado["detalhe"]
            if len(detalhe) > 46:
                detalhe = detalhe[:45] + "\u2026"
            saida.append((ic, achado["titulo"], detalhe,
                          lambda a=achado: self.ir_para(a), "NA REDE"))
            if primeira_porta is None and achado.get("chave") and achado["tipo"] in ("porta", "fusao"):
                primeira_porta = achado
        if primeira_porta is not None:
            chave = primeira_porta["chave"]
            saida.append(("route", "Rastrear a partir de %s" % self.rede.nome_porta(*chave),
                          "", lambda c=chave: self._rastrear_chave(c), "NA REDE"))
        # comandos achados so pelas palavras extras vem depois da rede
        return saida + nas_extras[:max(0, 6 - len(no_titulo))]

    def _filtrar_paleta(self):
        if self.paleta is None:
            return
        t = TEMA
        for filho in self.lista_paleta.winfo_children():
            filho.destroy()
        self._itens_paleta = self.resultados_paleta(self.var_paleta.get())
        self._linhas_paleta = []
        self._indice_paleta = 0
        if not self._itens_paleta:
            tk.Label(self.lista_paleta, text="Nada encontrado.", bg=t["ui_painel"],
                     fg=t["ui_texto_fraco"], font=(self.fonte_ui, 9)).pack(
                anchor="w", padx=14, pady=10)
            return
        secao_atual = None
        for i, (ic, titulo, detalhe, _fn, secao) in enumerate(self._itens_paleta):
            if secao != secao_atual:
                secao_atual = secao
                tk.Label(self.lista_paleta, text=espacado(secao), bg=t["ui_painel"],
                         fg=t["ui_texto_fraco"], font=(self.fonte_ui, 7)).pack(
                    anchor="w", padx=14, pady=(6, 2))
            linha = tk.Frame(self.lista_paleta, bg=t["ui_painel"], cursor="hand2")
            linha.pack(fill="x", padx=4)
            img = tk.Label(linha, image=nix_ui.icone(ic, "fraco"), bg=t["ui_painel"])
            img.pack(side="left", padx=(10, 10), pady=6)
            rot = tk.Label(linha, text=titulo, bg=t["ui_painel"], fg=t["ui_texto"],
                           anchor="w", font=(self.fonte_ui, 9))
            rot.pack(side="left")
            det = tk.Label(linha, text=detalhe, bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                           anchor="e", font=(self.fonte_ui, 8))
            det.pack(side="right", padx=12)
            self._linhas_paleta.append((linha, img, rot, det, ic))
            for parte in (linha, img, rot, det):
                parte.bind("<Enter>", lambda _e, k=i: self._marcar_paleta(k))
                parte.bind("<ButtonRelease-1>", lambda _e, k=i: self._executar_paleta(k))
        self._marcar_paleta(0)

    def _marcar_paleta(self, indice):
        t = TEMA
        if not self._linhas_paleta:
            return
        self._indice_paleta = indice % len(self._linhas_paleta)
        for i, (linha, img, rot, det, ic) in enumerate(self._linhas_paleta):
            ativo = i == self._indice_paleta
            fundo = t["ui_hover"] if ativo else t["ui_painel"]
            for parte in (linha, img, rot, det):
                parte.configure(bg=fundo)
            img.configure(image=nix_ui.icone(ic, "texto" if ativo else "fraco"))

    def _mover_paleta(self, passo):
        self._marcar_paleta(self._indice_paleta + passo)
        return "break"

    def _executar_paleta(self, indice=None):
        if not self._itens_paleta:
            return "break"
        if indice is None:
            indice = self._indice_paleta
        funcao = self._itens_paleta[indice][3]
        self.fechar_paleta()
        self.after(10, funcao)          # depois de fechar: pode abrir um dialogo
        return "break"

    # ---------------- desenho ----------------
    def _potencias(self):
        """Potencia calculada pra camada do diagrama (None se desligada ou
        se nenhuma porta de OLT tem potencia informada)."""
        if not self.mostrar_potencia:
            return None
        calc = calcular_potencias(self._rede_para_sinal())
        if not calc["fontes"]:
            return None
        # B0.48: o que veio de outro local (pelo cabo) nao e desenhado aqui
        return {"portas": {k: v for k, v in calc["portas"].items() if "::" not in k[0]},
                "fusoes": {k: v for k, v in calc["fusoes"].items() if "::" not in k},
                "fontes": calc["fontes"]}

    def atualizar_tudo(self, centralizar=False):
        pot = self._potencias()
        self.cena = montar_cena(self.rede, self.porta_selecionada,
                                destaque=self.destaque, selecao_lote=self.selecao_lote,
                                potencias=pot, legenda_no_desenho=False)   # B1.12: cabecalho de volta
        self._desenhar_canvas()
        self._atualizar_legenda(pot)
        if centralizar:
            self._ajustar_zoom_para_caber()
        self._atualizar_listas()
        titulo = APP_NOME
        if self._nome_documento():
            titulo += " - " + self._nome_documento()
        if self.alteracoes_pendentes:
            titulo += "  *(não salvo)"
        self.title(titulo)

    def _desenhar_grade(self, e, passo=20.0):
        c, t = self.canvas, TEMA
        if passo * e < 5:
            return
        larg = max(self.cena.largura * e, c.winfo_width()) + passo * e
        alt = max(self.cena.altura * e, c.winfo_height()) + passo * e
        for eixo, total in (("x", larg), ("y", alt)):
            base = self.cena.minx if eixo == "x" else self.cena.miny
            k = int(base // passo) + 1
            while True:
                p = (k * passo - base) * e
                if p > total:
                    break
                cor = t["grade_forte"] if k % 5 == 0 else t["grade"]
                if eixo == "x":
                    c.create_line(p, 0, p, alt, fill=cor, width=1, tags=("grade",))
                else:
                    c.create_line(0, p, larg, p, fill=cor, width=1, tags=("grade",))
                k += 1

    def _desenhar_canvas(self):
        c = self.canvas
        c.configure(bg=TEMA["fundo"])
        c.delete("all")
        if not self.rede.equipamentos:
            self._desenhar_vazio()
            return
        e = self.escala
        dx, dy = -self.cena.minx, -self.cena.miny

        def px(x, y):
            return ((x + dx) * e, (y + dy) * e)

        import tkinter.font as tkfont
        familia = getattr(self, "fonte_ui", "Helvetica")
        fontes = {}

        def fonte_de(tam_cena, negrito):
            # B0.55: tamanho negativo = pixels; o desenho e em pixels, entao o
            # texto acompanha as caixas em qualquer escala do Windows
            tam = max(int(round(tam_cena * e * 96.0 / 72.0)), 8)
            chave = (tam, bool(negrito))
            if chave not in fontes:
                fontes[chave] = tkfont.Font(self, family=familia, size=-tam,
                                            weight="bold" if negrito else "normal")
            return fontes[chave]

        def medir(s, tam_cena, negrito):
            f = fonte_de(tam_cena, negrito)
            return f.measure(s) / e, f.metrics("linespace") / e

        # B0.59: a grade da prancheta cobre a tela toda (nao so a area do
        # desenho) e anda junto com o diagrama; o fundo e a cor do canvas
        com_grade = bool(TEMA.get("grade"))
        if com_grade:
            self._desenhar_grade(e)
        for it in expandir_itens(self.cena.itens, medir):
            tags = it["tags"]
            if com_grade and ("grade" in tags or "fundo" in tags):
                continue
            if it["t"] == "ret":
                x0, y0 = px(it["x"], it["y"])
                x1, y1 = px(it["x"] + it["w"], it["y"] + it["h"])
                c.create_rectangle(x0, y0, x1, y1, fill=it["fill"] or "",
                                   outline=it["outline"] or "",
                                   width=max(it["lw"] * e, 1.0), tags=tags)
            elif it["t"] == "linha":
                pts = [v for p in it["pts"] for v in px(*p)]
                kw = {}
                if it["dash"]:
                    kw["dash"] = tuple(max(int(d * e), 1) for d in it["dash"])
                c.create_line(*pts, fill=it["cor"], width=max(it["lw"] * e, 1.0),
                              tags=tags, **kw)
            elif it["t"] == "texto":
                if it["tam"] * e < 3.2:
                    continue   # zoom muito pequeno: nem desenha o texto
                x, y = px(it["x"], it["y"])
                s = it["s"]
                if it.get("caber"):
                    f = fonte_de(it["tam"], it["bold"])
                    limite = it["caber"] * e
                    if f.measure(s) > limite:
                        while len(s) > 2 and f.measure(s + "\u2026") > limite:
                            s = s[:-1]
                        s = s.rstrip(" ·") + "\u2026"
                c.create_text(x, y, text=s, font=fonte_de(it["tam"], it["bold"]),
                              fill=it["cor"],
                              anchor={"w": "w", "e": "e", "center": "center"}[it["anc"]],
                              tags=tags)
            elif it["t"] == "oval":
                x, y = px(it["x"], it["y"])
                r = it["r"] * e
                c.create_oval(x - r, y - r, x + r, y + r, outline=it["cor"],
                              width=max(it["lw"] * e, 1.0), tags=tags)

        c.configure(scrollregion=(0, 0, self.cena.largura * e, self.cena.altura * e))
        if hasattr(self, "lbl_zoom"):
            self.lbl_zoom.configure(text="%d%%" % round(e * 100))
        # cliques nas portas e arraste pelos titulos
        for chave in self.cena.portas:
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            c.tag_bind(tag, "<ButtonPress-1>",
                       lambda ev, k=chave: self._clique_porta(k))
            c.tag_bind(tag, "<Shift-ButtonPress-1>",
                       lambda ev, k=chave: self._clique_porta_shift(k))
        # passar o mouse numa fibra (ou numa porta ligada) acende o caminho
        # e marca as duas portas: da pra ver na hora onde ela chega
        for f in self.rede.fusoes.values():
            tag = "fusao:%s" % f.id
            c.tag_bind(tag, "<Enter>", lambda ev, fid=f.id: self._acender_fusoes([fid]))
            c.tag_bind(tag, "<Leave>", lambda ev: self._apagar_fusoes())
        for chave in self.cena.portas:
            fusoes = self.rede.fusoes_na_porta(*chave)
            if not fusoes:
                continue
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            ids = [f.id for f in fusoes]
            c.tag_bind(tag, "<Enter>", lambda ev, i=ids: self._acender_fusoes(i))
            c.tag_bind(tag, "<Leave>", lambda ev: self._apagar_fusoes())
        # arrastar: pega o equipamento por qualquer parte (menos pelas portas,
        # que continuam sendo clique pra fundir)
        for chave in self.cena.portas:
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            c.tag_bind(tag, "<Button-3>", lambda ev, k=chave: self._menu_porta(ev, k))
        for eq_id in self.cena.titulos:
            c.tag_bind("eq:%s" % eq_id, "<Button-3>",
                       lambda ev, i=eq_id: self._menu_equipamento(ev, i))
        for eq_id in self.cena.titulos:
            tag = "eq:%s" % eq_id
            # so o "pegar" fica no item; mover e soltar ficam no canvas (o
            # item embaixo do mouse e redesenhado no meio do arraste - preso
            # a ele, o Tk parava de mandar os movimentos)
            c.tag_bind(tag, "<ButtonPress-1>", lambda ev, i=eq_id: self._titulo_press(ev, i))
            c.tag_bind(tag, "<Enter>", lambda ev: self._cursor_canvas())
            c.tag_bind(tag, "<Leave>", lambda ev: self._cursor_canvas())

    def _desenhar_vazio(self):
        """Orienta a criação do primeiro equipamento no diagrama."""
        c, t = self.canvas, TEMA
        self.update_idletasks()
        cx = max(c.winfo_width(), 400) / 2.0
        cy = max(c.winfo_height(), 300) / 2.0 - 30
        c.configure(scrollregion=(0, 0, c.winfo_width(), c.winfo_height()))
        c.xview_moveto(0)
        c.yview_moveto(0)
        familia = getattr(self, "fonte_ui", "TkDefaultFont")
        c.create_image(cx, cy - 72, image=nix_ui.logo(64))
        c.create_text(cx, cy, text="Adicione o primeiro equipamento", fill=t["ui_texto"],
                      font=(self.fonte_titulo, 16))
        c.create_text(cx, cy + 26, fill=t["ui_texto_fraco"], font=(familia, 9),
                      text="Selecione + na barra lateral para começar.")
        if hasattr(self, "lbl_zoom"):
            self.lbl_zoom.configure(text="%d%%" % round(self.escala * 100))

    def _acender_fusoes(self, ids):
        c, t, e = self.canvas, TEMA, self.escala
        self._apagar_fusoes()
        textos = []
        for fid in ids:
            f = self.rede.fusoes.get(fid)
            if f is None:
                continue
            for item in c.find_withtag("fusao:%s" % fid):
                if c.type(item) == "line":
                    # 'disabled': o realce nao "pega" o mouse (senao sairia da
                    # linha original e apagaria/acenderia sem parar)
                    c.create_line(*c.coords(item), fill=t["destaque"], state="disabled",
                                  width=max(4.0 * e, 2.5), tags=("acesa",))
            for ponta in f.pontas():
                p = self.cena.portas.get(ponta)
                if p is None:
                    continue
                for (x, y, r) in ((p["x"], p["y"], 14.0), (p["ax"], p["ay"], 7.0)):
                    x = (x - self.cena.minx) * e
                    y = (y - self.cena.miny) * e
                    c.create_oval(x - r * e, y - r * e, x + r * e, y + r * e, state="disabled",
                                  outline=t["destaque"], width=2, tags=("acesa",))
            a, b = f.pontas()
            pot = (self.cena.potencias or {}).get("fusoes", {}).get(fid) \
                if self.cena.potencias else None
            textos.append("%s  \u2194  %s%s%s" % (self.rede.nome_porta(*a), self.rede.nome_porta(*b),
                                                ("   [%s]" % f.rotulo) if f.rotulo else "",
                                                ("   \u00b7   %s" % formatar_dbm(pot))
                                                if pot is not None else ""))
        if textos:
            self.status.config(text="   |   ".join(textos))

    def _apagar_fusoes(self):
        self.canvas.delete("acesa")

    def _ajustar_zoom_para_caber(self):
        self.update_idletasks()
        if not self.rede.equipamentos:
            self.escala = 1.0
            self._desenhar_canvas()
            return
        largura = max(self.canvas.winfo_width(), 200)
        altura = max(self.canvas.winfo_height(), 200)
        if self.cena.largura <= 0 or self.cena.altura <= 0:
            return
        self.escala = max(0.08, min(largura / self.cena.largura,
                                    altura / self.cena.altura, 2.0))
        self._desenhar_canvas()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def aplicar_zoom(self, fator, ancora=None):
        antes = self.escala
        self.escala = max(0.08, min(self.escala * fator, 4.0))
        if abs(self.escala - antes) < 1e-6:
            return
        if ancora is None:
            ancora = (self.canvas.winfo_width() / 2.0, self.canvas.winfo_height() / 2.0)
        mundo_x = self.canvas.canvasx(ancora[0]) / antes
        mundo_y = self.canvas.canvasy(ancora[1]) / antes
        self._desenhar_canvas()
        novo_x = mundo_x * self.escala - ancora[0]
        novo_y = mundo_y * self.escala - ancora[1]
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        self.canvas.xview_moveto(max(0.0, novo_x / total_x))
        self.canvas.yview_moveto(max(0.0, novo_y / total_y))

    def _roda(self, evento):
        self.aplicar_zoom(1.2 if evento.delta > 0 else 1 / 1.2, (evento.x, evento.y))

    def centralizar_em(self, x_mundo, y_mundo):
        """Rola a vista pra deixar um ponto do diagrama no centro da tela."""
        self.update_idletasks()
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        px = (x_mundo - self.cena.minx) * self.escala - self.canvas.winfo_width() / 2.0
        py = (y_mundo - self.cena.miny) * self.escala - self.canvas.winfo_height() / 2.0
        self.canvas.xview_moveto(min(max(px / total_x, 0.0), 1.0))
        self.canvas.yview_moveto(min(max(py / total_y, 0.0), 1.0))

    # ---------------- barra lateral ----------------
    def _atualizar_listas(self):
        t = TEMA
        self._eqs_ordenados = sorted(self.rede.equipamentos.values(), key=lambda e: e.ordem)
        if self._sel_eq_id not in self.rede.equipamentos:
            self._sel_eq_id = None
        ids = [eq.id for eq in self._eqs_ordenados]
        if ids != list(self.cartoes):
            # entrou ou saiu equipamento: refaz os cartoes
            for cartao in self.cartoes.values():
                cartao.destroy()
            self.cartoes = {}
            for eq in self._eqs_ordenados:
                cartao = nix_ui.CartaoEquipamento(
                    self.quadro_cartoes, t, eq, 0, 0,
                    ao_clicar=self._clicar_cartao,
                    ao_duplo=self.acao_editar_equipamento)
                cartao.ao_rodar(self._rolar_cartoes)
                cartao.pack(fill="x", padx=(8, 4))
                self.cartoes[eq.id] = cartao
        for eq in self._eqs_ordenados:
            usadas, total = self.rede.ocupacao(eq)
            cartao = self.cartoes[eq.id]
            cartao.atualizar(eq, usadas, total)
            cartao.marcar(eq.id == self._sel_eq_id)
        if self._eqs_ordenados:
            self.vazio.pack_forget()
        else:
            self.vazio.pack(fill="x", padx=16)
        self.lbl_qtd_eq.configure(text="Equipamentos" + "   %d" % len(ids)
                                  if ids else "Equipamentos")
        self._atualizar_arvore()

        ocup = [self.rede.ocupacao(e) for e in self.rede.equipamentos.values()
                if not e.is_cabo()]
        usadas, total_portas = sum(o[0] for o in ocup), sum(o[1] for o in ocup)
        self.status.config(text="%s   ·   %s   ·   %d/%d portas em uso"
                           % (quantos(len(self.rede.equipamentos), "equipamento"),
                              quantos(len(self.rede.fusoes), "fusão", "fusões"),
                              usadas, total_portas))
        self._atualizar_cabecalho()

    def _nome_documento(self):
        doc = getattr(self, "documento", None)
        if doc or self.rede.local.get("nome"):
            return self.rede.local.get("nome") or doc["id"]
        if self.caminho_atual:
            return os.path.basename(self.caminho_atual).split(".")[0]
        return ""

    def _atualizar_cabecalho(self):
        arquivo = self._nome_documento() or "Diagrama sem nome"
        doc = getattr(self, "documento", None)
        cidade = (doc or {}).get("cidade")
        self.lbl_arquivo.configure(text=("%s   ›   %s" % (cidade["titulo"], arquivo))
                                   if cidade else arquivo)
        self.title("%s - %s" % (APP_NOME, arquivo) if doc else APP_NOME)
        aguardando = bool(doc and nuvem.pendente_de(cidade["id"], doc["id"]))
        if self.alteracoes_pendentes:
            self.lbl_alterado.configure(text="•", fg=TEMA["ui_acento"])
        elif aguardando:
            self.lbl_alterado.configure(text="aguardando envio ao servidor", fg=TEMA["ui_aviso"])
        else:
            self.lbl_alterado.configure(text="")
        if hasattr(self, "botao_local"):
            local = self.rede.local
            if mapa.local_preenchido(local):
                nome = local.get("nome") or ""
                tipo = local.get("tipo") or ""
                texto = "  ·  ".join(p for p in (tipo, nome) if p) or "Localização"
                if tipo and nome.upper().startswith(tipo.upper()):
                    texto = nome
                if cidade and nome == arquivo:
                    texto = tipo or "Localização"
                dica = mapa.resumo_local(local) + (
                    "\nClique para ver no mapa" if local["lat"] is not None
                    else "\nSem coordenada - clique para marcar no mapa")
            else:
                texto, dica = "Definir localização", "Localização do diagrama no mapa"
            self.botao_local.configure(text=texto, wraplength=ppx(150))
            self.dica_local.texto = dica
        self.lbl_zoom.configure(text="%d%%" % round(self.escala * 100))

    def _clicar_cartao(self, eq_id):
        self._selecionar_equipamento(eq_id)
        self.ir_para({"eq_id": eq_id, "chave": None})

    def _atualizar_arvore(self):
        self.arvore.delete(*self.arvore.get_children())
        eq = self._eq_selecionado()
        if eq is None:
            self.painel_detalhe.pack_forget()
            return
        if not self.painel_detalhe.winfo_ismapped():
            self.painel_detalhe.pack(side="bottom", fill="x", before=self._quadro_lista)
        self.det_icone.configure(image=nix_ui.icone(
            nix_ui.ICONE_POR_TIPO.get(eq.tipo, "box"), "texto"))
        self.det_nome.configure(text=eq.nome)
        if eq.tem_lados():
            self.det_titulo_portas.configure(
                text=espacado("FIBRAS" if eq.is_cabo() else "PORTAS"))
            self.det_botoes_modulo.pack_forget()
        else:
            self.det_titulo_portas.configure(text=espacado("MÓDULOS"))
            if not self.det_botoes_modulo.winfo_ismapped():
                self.det_botoes_modulo.pack(side="right")
        for mod in eq.modulos.values():
            usadas_mod = sum(1 for n in mod.portas if self.rede.fusoes_na_porta(eq.id, mod.id, n))
            no = self.arvore.insert("", "end", iid="m|%s|%s" % (eq.id, mod.id),
                                    text=mod.nome,
                                    values=("%d/%d" % (usadas_mod, mod.num_portas),),
                                    tags=("modulo",), open=eq.tem_lados() and len(eq.modulos) == 2
                                    and mod.id == LADO_PADRAO.get(eq.tipo))
            for n in sorted(mod.portas):
                usadas = len(self.rede.fusoes_na_porta(eq.id, mod.id, n))
                limite = self.rede.limite_porta(eq.id, mod.id, n)
                if eq.is_cabo():
                    texto = "Fibra %d  ·  %s" % (n, cor_fibra(n, eq.fibras_por_tubo)[0])
                else:
                    texto = "Porta %s" % self.rede.rotulo_porta(eq.id, mod.id, n)
                self.arvore.insert(no, "end", iid="p|%s|%s|%d" % (eq.id, mod.id, n),
                                   text=texto,
                                   values=("%d/%d" % (usadas, limite),),
                                   tags=("livre" if usadas == 0 else "uso",))

    def _eq_selecionado(self):
        return self.rede.equipamentos.get(getattr(self, "_sel_eq_id", None))

    def _selecionar_equipamento(self, eq_id):
        if eq_id not in self.rede.equipamentos:
            return False
        self._sel_eq_id = eq_id
        for outro, cartao in self.cartoes.items():
            cartao.marcar(outro == eq_id)
        cartao = self.cartoes.get(eq_id)
        if cartao is not None and self._eqs_ordenados:
            # rola a lista ate o cartao
            self.update_idletasks()
            total = max(self.quadro_cartoes.winfo_height(), 1)
            topo = cartao.winfo_y() / float(total)
            vista = self.tela_cartoes.yview()
            if not (vista[0] <= topo <= vista[1] - 0.02):
                self.tela_cartoes.yview_moveto(max(0.0, topo - 0.1))
        self._atualizar_arvore()
        return True

    def _item_arvore(self):
        selecao = self.arvore.selection()
        if not selecao:
            return None
        partes = selecao[0].split("|")
        if partes[0] == "m":
            return ("modulo", partes[1], partes[2], None)
        return ("porta", partes[1], partes[2] or None, int(partes[3]))

    # ---------------- inicio / servidor (B0.39) ----------------
    def mostrar_editor(self):
        if getattr(self, "tela_inicio", None) is not None:
            self.tela_inicio.place_forget()

    def _limpar_editor(self):
        self.rede = Rede()
        self.caminho_atual = None
        self.documento = None
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        self.alteracoes_pendentes = False
        self._estado_salvo = None

    def mostrar_inicio(self):
        """Volta pra tela das cidades (pergunta antes se ha algo nao salvo)."""
        if self.tela_inicio.visivel():
            return
        if not self._confirmar_descarte("Voltar ao início"):
            return
        self.fechar_paleta()
        cidade = (self.documento or {}).get("cidade")
        self._limpar_editor()
        apagar_autosave()
        self.atualizar_tudo(centralizar=True)
        if cidade:
            self.tela_inicio.cidade = cidade
        self.tela_inicio.mostrar()

    def _carregar_documento(self, cidade, diagrama_id, conteudo, versao, nao_enviado=False):
        self.rede = Rede.from_dict(conteudo)
        self.caminho_atual = None
        self.documento = {"cidade": cidade, "id": diagrama_id, "versao": versao}
        self._ligados = {}
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        if nao_enviado:
            self.alteracoes_pendentes = True
            self._estado_salvo = None
        else:
            self._marcar_salvo()
        apagar_autosave()          # B1.9: so a desta janela (cada janela tem a sua)
        self.mostrar_editor()
        self.atualizar_tudo(centralizar=True)

    def _erro_servidor(self, erro, titulo):
        """Mensagem de erro do servidor; sessao vencida pede login de novo.
        Devolve True se a pessoa entrou de novo (vale tentar outra vez)."""
        if erro.status == 401:
            dialogo = DialogEntrar(self)
            if dialogo.conexao:
                self.conexao = dialogo.conexao
                return True
            return False
        messagebox.showwarning(titulo, str(erro))
        return False

    def abrir_diagrama(self, cidade, diagrama_id):
        if not self._confirmar_descarte("Abrir diagrama"):
            return False
        guardado = nuvem.pendente_de(cidade["id"], diagrama_id)
        if guardado:
            # o que ficou neste PC sem chegar no servidor vale mais: abre ele
            self._carregar_documento(cidade, diagrama_id, guardado["conteudo"],
                                     guardado["versao_base"], nao_enviado=True)
            self.status.config(text="Este diagrama tem alterações deste computador que ainda "
                                    "não chegaram no servidor (salve pra enviar).")
            return True
        if not self.conexao:
            messagebox.showwarning("Abrir diagrama", "Entre no servidor primeiro.")
            return False
        try:
            dados = self.conexao.abrir(cidade["id"], diagrama_id)
        except nuvem.ErroServidor as erro:
            if self._erro_servidor(erro, "Abrir diagrama"):
                return self.abrir_diagrama(cidade, diagrama_id)
            return False
        try:
            self._carregar_documento(cidade, diagrama_id, dados["conteudo"], dados["versao"])
        except Exception as erro:
            messagebox.showerror("Abrir diagrama", "O diagrama no servidor está com defeito:\n%s"
                                 % erro)
            return False
        return True

    def _criar_no_servidor(self, cidade, nome, rede, titulo="Novo diagrama"):
        if not self.conexao:
            messagebox.showwarning(titulo, "Entre no servidor primeiro (tela inicial).")
            return None
        try:
            return self.conexao.criar_diagrama(cidade["id"], nome, rede.to_dict())
        except nuvem.ErroServidor as erro:
            if self._erro_servidor(erro, titulo):
                return self._criar_no_servidor(cidade, nome, rede, titulo)
            if erro.sem_conexao:
                messagebox.showwarning(titulo, "Sem conexão com o servidor: o diagrama novo só "
                                               "pode ser criado com o servidor no ar.")
            return None

    def novo_diagrama(self, cidade, poste=""):
        """Cria o diagrama de um local (POP / CEO / CTO) na cidade, direto no
        servidor, e abre no editor. poste (B1.8): ja nasce preso nesse poste."""
        itens = [i for i in getattr(getattr(self, "tela_inicio", None), "itens", None) or []
                 if isinstance(i, dict)]
        existentes = [i.get("titulo") or i.get("nome") or "" for i in itens]
        postes = [(i["id"], i.get("titulo") or i["id"]) for i in itens if i.get("tipo") == "POSTE"]
        extra = {"postes": postes, "poste": poste} if postes or poste else {}
        dialogo = DialogNovoDiagrama(self, cidade, existentes, **extra)
        if not dialogo.resultado:
            return None
        tipo, nome, marcar, obs = dialogo.resultado[:4]
        poste = dialogo.resultado[4] if len(dialogo.resultado) > 4 else ""
        rede = Rede()
        local = {"tipo": tipo, "nome": nome, "cidade": cidade["titulo"]}
        do_poste = next((i for i in itens if i.get("id") == poste), None) if poste else None
        if do_poste is not None:
            local["poste"] = poste
            if do_poste.get("tem_coordenada"):
                local.update(lat=do_poste["lat"], lon=do_poste["lon"])
        rede.definir_local(local)
        if rede.local.get("poste"):
            marcar = False        # preso no poste: a localizacao ja e a do poste
        criado = self._criar_no_servidor(cidade, nome, rede)
        if not criado:
            return None
        if obs:
            try:
                self.conexao.observacao_local(cidade["id"], criado["id"], obs)
            except nuvem.ErroServidor as erro:
                messagebox.showwarning("Observação", "O item foi criado, mas a observação não "
                                                     "foi gravada:\n%s" % erro)
        if tipo in TIPOS_SEM_DIAGRAMA:
            # B0.88: sem diagrama de fusao - fica na tela inicial, ja escolhido
            tela = self.tela_inicio
            tela.listar_diagramas()
            item = next((i for i in tela.itens if i["id"] == criado["id"]), None)
            if item is not None:
                tela._escolher_diagrama(item)
                if marcar:
                    self.after(150, lambda: tela.marcar_no_mapa(item))
            return criado["id"]
        self._carregar_documento(cidade, criado["id"], rede.to_dict(), criado["versao"])
        self.status.config(text="Diagrama criado no servidor: %s / %s" % (cidade["titulo"], nome))
        if marcar:
            self.after(150, self.acao_local)
        return criado["id"]

    def importar_diagrama(self, cidade, caminho=None):
        """Manda um .wasp.json deste computador pra cidade (no servidor)."""
        caminho = caminho or filedialog.askopenfilename(
            title="Importar diagrama para %s" % cidade["titulo"],
            filetypes=[("Rede WaspFiber (*%s)" % EXTENSAO, "*%s" % EXTENSAO),
                       ("Rede da versão Nix (*%s)" % EXTENSAO_NIX, "*%s" % EXTENSAO_NIX),
                       ("Arquivos da versão FTTX (*.json)", "*.json"),
                       ("Todos (*.*)", "*.*")])
        if not caminho:
            return None
        if not self._confirmar_descarte("Importar diagrama"):
            return None
        try:
            rede = Rede.carregar(caminho)
        except Exception as erro:
            messagebox.showerror("Importar diagrama", "%s\n\n%s" % (caminho, erro))
            return None
        nome = rede.local.get("nome") or os.path.basename(caminho).split(".")[0]
        if not rede.local.get("cidade"):
            rede.local["cidade"] = cidade["titulo"]
        criado = self._criar_no_servidor(cidade, nome, rede, "Importar diagrama")
        if not criado:
            return None
        self._carregar_documento(cidade, criado["id"], rede.to_dict(), criado["versao"])
        self.status.config(text="Importado pro servidor: %s / %s" % (cidade["titulo"], nome))
        return criado["id"]

    def _cidade_em_uso(self):
        return (self.documento or {}).get("cidade") or getattr(self.tela_inicio, "cidade", None)

    def acao_nova(self):
        cidade = self._cidade_em_uso()
        if cidade and self.conexao:
            if self._confirmar_descarte("Novo diagrama"):
                self.novo_diagrama(cidade)
        else:
            self.mostrar_inicio()

    def acao_abrir(self):
        cidade = self._cidade_em_uso()
        if cidade and self.conexao:
            self.importar_diagrama(cidade)
        else:
            messagebox.showinfo("Importar diagrama", "Escolha a cidade na tela inicial antes "
                                                    "de importar um arquivo.")

    def acao_salvar(self):
        if not self.documento:
            return self.acao_salvar_como()
        return self._salvar_no_servidor()

    def _salvar_no_servidor(self, forcar=False):
        doc = self.documento
        cidade = doc["cidade"]
        conteudo = self.rede.to_dict()
        titulo = self.rede.local.get("nome") or doc["id"]
        try:
            if not self.conexao:
                raise nuvem.ErroServidor("Sem login no servidor.", sem_conexao=True)
            r = self.conexao.salvar(cidade["id"], doc["id"], conteudo, doc["versao"], forcar)
        except nuvem.ErroServidor as erro:
            if erro.sem_conexao:
                # guarda neste PC so ate o servidor voltar (B1.9: 5xx/429 tambem)
                try:
                    nuvem.enfileirar(cidade["id"], doc["id"], conteudo, doc["versao"], titulo,
                                     cidade["titulo"])
                except OSError as falha:
                    # B1.9: disco cheio/sem permissao: a recuperacao continua, nada e apagado
                    gravar_autosave(self.rede, self.caminho_atual, doc)
                    messagebox.showwarning(
                        "Salvar", "O servidor não respondeu e não consegui guardar o diagrama "
                        "neste computador:\n%s\n\nO trabalho continua aberto (e na recuperação "
                        "automática). Libere espaço no disco e tente salvar de novo." % falha)
                    return False
                self._marcar_salvo()
                apagar_autosave()
                self.status.config(text="Sem conexão com o servidor: guardado neste computador "
                                        "e enviado assim que o servidor voltar.")
                self.atualizar_tudo()
                return True
            if erro.status == 409:
                quem = erro.extra.get("alterado_por") or "outra pessoa"
                quando = erro.extra.get("alterado_em") or ""
                resposta = messagebox.askyesnocancel(
                    "Outra pessoa salvou este diagrama",
                    "%s salvou este diagrama no servidor%s, depois que você abriu.\n\n"
                    "Sim = salvar a sua versão por cima (a dela fica no histórico do servidor)\n"
                    "Não = salvar a sua como uma CÓPIA\n"
                    "Cancelar = voltar sem salvar" % (quem, (" em " + quando) if quando else ""))
                if resposta is None:
                    return False
                if resposta:
                    return self._salvar_no_servidor(forcar=True)
                return self.acao_salvar_como()
            if self._erro_servidor(erro, "Salvar"):
                return self._salvar_no_servidor(forcar)
            return False
        doc["versao"] = r["versao"]
        nuvem.tirar_da_fila(cidade["id"], doc["id"])
        self._marcar_salvo()
        apagar_autosave()
        self.status.config(text="Salvo no servidor: %s / %s" % (cidade["titulo"], titulo))
        self.atualizar_tudo()
        return True

    def acao_salvar_como(self):
        """Salva uma CÓPIA no servidor, com outro nome, na mesma cidade."""
        cidade = self._cidade_em_uso()
        if not cidade or not self.conexao:
            messagebox.showinfo("Salvar", "Escolha a cidade na tela inicial (casinha) e crie o "
                                          "diagrama por lá: tudo fica no servidor.")
            return False
        atual = self.rede.local.get("nome") or "Diagrama"
        nome = perguntar_texto("Salvar como cópia", "Nome da cópia (fica em %s, no servidor):"
                               % cidade["titulo"], self,
                               initialvalue=(atual + " (copia)") if self.documento else atual)
        if not nome or not nome.strip():
            return False
        nome = nome.strip()
        self.rede.local["nome"] = nome
        criado = self._criar_no_servidor(cidade, nome, self.rede, "Salvar como cópia")
        if not criado:
            return False
        self.documento = {"cidade": cidade, "id": criado["id"], "versao": criado["versao"]}
        self._marcar_salvo()
        apagar_autosave()
        self.status.config(text="Copia salva no servidor: %s / %s" % (cidade["titulo"], nome))
        self.atualizar_tudo()
        return True

    def _sincronizar(self, avisar=False):
        """Manda pro servidor o que ficou guardado sem conexao. Roda sozinho
        a cada minuto (em segundo plano: nao trava a tela)."""
        if getattr(self, "_sincronizando", False):
            return
        if not self.conexao or not (nuvem.pendentes() or nuvem.imagens_pendentes()):
            if avisar:
                self.status.config(text="Nada aguardando envio." if self.conexao else
                                   "Entre no servidor pra enviar.")
            return
        self._sincronizando = True
        conexao = self.conexao

        def pronto(resultado, erro):
            self._sincronizando = False
            if erro is not None and not isinstance(erro, nuvem.ErroServidor):
                registrar_erro(type(erro), erro, erro.__traceback__, "sincronizar")   # B1.9
            if erro or not resultado:
                return
            doc = self.documento
            for item in resultado.get("detalhes", []):
                if doc and item["cidade"] == doc["cidade"]["id"] and \
                        item["diagrama"] == doc["id"] and item.get("versao"):
                    doc["versao"] = item["versao"]
            partes = []
            if resultado["enviados"]:
                partes.append("%s pro servidor" % quantos(len(resultado["enviados"]), "enviado"))
            if resultado["copias"]:
                partes.append("%s cópia porque alguém salvou antes: %s"
                              % (quantos(len(resultado["copias"]), "virou", "viraram"),
                                 ", ".join(resultado["copias"])))
            if resultado["falhou"] and avisar:
                partes.append("o servidor ainda não respondeu")
            partes += resultado.get("avisos") or []          # B1.9: imagem grande demais...
            if partes:
                self.status.config(text="Diagramas guardados neste PC: " + "; ".join(partes) + ".")
            if self.tela_inicio.visivel() and (resultado["enviados"] or resultado["copias"]):
                self.tela_inicio.atualizar()
            else:
                self.tela_inicio.atualizar_pendentes()
            self._atualizar_cabecalho()
        em_segundo_plano(self, lambda: nuvem.enviar_pendentes(conexao), pronto)

    def _sincronizar_periodico(self):
        self._sincronizar()
        self.after(60000, self._sincronizar_periodico)

    def acao_exemplo(self):
        # B0.38: saiu da interface (menu, paleta e telas). Fica so pro
        # autoteste e pros testes automaticos.
        if not self._confirmar_descarte("Carregar rede de exemplo"):
            return
        self.rede = rede_exemplo()
        self.caminho_atual = None
        self.documento = None
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        self.alteracoes_pendentes = False
        self._estado_salvo = None
        self.mostrar_editor()
        self.atualizar_tudo(centralizar=True)

    def acao_exportar(self):
        dialogo = DialogFormato(self, [
            ("pdf", "PDF - tema da tela (%s)" % TEMA["nome"]),
            ("pdf_claro", "PDF - fundo claro, pra imprimir"),
            ("svg", "SVG - tema da tela (abre no navegador, dá pra editar)"),
            ("svg_claro", "SVG - fundo claro"),
            ("ps", "PS / PostScript (impressão direta)")])
        fmt = dialogo.resultado
        if not fmt:
            return
        tema_saida = TEMA_LINHO if fmt.endswith("_claro") else TEMA
        fmt = fmt.replace("_claro", "")
        caminho = filedialog.asksaveasfilename(
            title="Exportar diagrama", defaultextension="." + fmt,
            filetypes=[("%s (*.%s)" % (fmt.upper(), fmt), "*." + fmt)])
        if not caminho:
            return
        if not caminho.lower().endswith("." + fmt):
            caminho += "." + fmt
        try:
            cena = montar_cena(self.rede, destaque=self.destaque, tema=tema_saida,
                               potencias=self._potencias())
            if fmt == "pdf":
                escrever_pdf([pagina_do_diagrama(cena)], caminho)
            elif fmt == "svg":
                exportar_svg(cena, caminho)
            else:
                # o PostScript tem que cobrir o diagrama INTEIRO, nao so o
                # pedaco visivel na tela
                largura = max(self.cena.largura * self.escala, 1)
                altura = max(self.cena.altura * self.escala, 1)
                self.canvas.postscript(file=caminho, colormode="color",
                                       x=0, y=0, width=largura, height=altura,
                                       pagewidth=min(largura, 2000))
        except Exception as erro:
            messagebox.showerror("Erro ao exportar", str(erro))
            return
        messagebox.showinfo("Exportado", "Diagrama salvo em:\n%s" % caminho)

    def acao_relatorio(self):
        escolha = DialogFormato(self, [
            ("claro", "Fundo claro - pra imprimir (recomendado)"),
            ("tema", "Tema da tela (%s)" % TEMA["nome"])],
            titulo="Relatório PDF")
        if not escolha.resultado:
            return
        tema_saida = TEMA_LINHO if escolha.resultado == "claro" else TEMA
        caminho = filedialog.asksaveasfilename(title="Exportar relatório",
                                               defaultextension=".pdf",
                                               initialfile="waspfiber-relatorio.pdf",
                                               filetypes=[("PDF (*.pdf)", "*.pdf")])
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"
        try:
            exportar_relatorio_pdf(self.rede, montar_cena(self.rede, tema=tema_saida,
                                                          potencias=self._potencias()),
                                   caminho, tema=tema_saida)
        except Exception as erro:
            messagebox.showerror("Erro ao gerar o relatório", str(erro))
            return
        messagebox.showinfo("Relatório gerado",
                            "Salvo em:\n%s\n\nTem o diagrama, a tabela porta a porta, "
                            "as pendências e a capacidade." % caminho)

    def acao_relatorio_csv(self, tipo=None):
        if tipo is None:
            dialogo = DialogFormato(
                self, [("portas", "Portas e fusões (tabela completa)"),
                       ("pendencias", "Pendências (o que merece atenção)"),
                       ("capacidade", "Capacidade (portas livres por equipamento)")],
                titulo="Exportar para Excel")
            tipo = dialogo.resultado
            if not tipo:
                return
        nomes = {"portas": "waspfiber-portas.csv", "pendencias": "waspfiber-pendencias.csv",
                 "capacidade": "waspfiber-capacidade.csv"}
        caminho = filedialog.asksaveasfilename(
            title="Exportar para Excel", defaultextension=".csv",
            initialfile=nomes.get(tipo, "waspfiber.csv"),
            filetypes=[("CSV para Excel (*.csv)", "*.csv")])
        if not caminho:
            return
        if not caminho.lower().endswith(".csv"):
            caminho += ".csv"
        try:
            if tipo == "pendencias":
                exportar_pendencias_csv(self.rede, caminho)
            elif tipo == "capacidade":
                exportar_capacidade_csv(self.rede, caminho)
            else:
                exportar_relatorio_csv(self.rede, caminho)
        except Exception as erro:
            messagebox.showerror("Erro ao gerar o CSV", str(erro))
            return
        messagebox.showinfo("CSV gerado", "Salvo em:\n%s\n\nAbra no Excel para filtrar, "
                                          "ordenar e contar." % caminho)

    def acao_ajuda(self):
        messagebox.showinfo("Como usar", (
            "Ctrl+K abre a PALETA: digite o que quer fazer (\"rastrear\", \"exportar\", "
            "\"novo\") ou o que procura na rede (cliente, equipamento, porta) e "
            "aperte Enter. Tudo o que o programa faz está ali.\n\n"
            "O botão ... no canto de cima tem o menu (abrir, salvar, exportar).\n\n"
            "INÍCIO (casinha no topo): as CIDADES e os DIAGRAMAS de cada uma. Cada "
            "cidade é uma pasta; cada POP, CEO ou CTO é um diagrama dentro "
            "dela. Use uma pasta compartilhada no servidor pra equipe toda.\n\n"
            "1. Na tela inicial (casinha), escolha a cidade e abra ou crie o diagrama "
            "do POP, da CEO ou da CTO.\n\n"
            "2. O + da barra lateral cadastra um equipamento (DIO, CABO, acomodador, "
            "OLT, switch, RB); o ícone ao lado cria "
            "vários de uma vez (DIO-01 ... DIO-24).\n\n"
            "3. Clique num cartão pra escolher o equipamento: embaixo aparecem as "
            "ações (editar, duplicar, inverter, rastrear, excluir) e a lista de "
            "módulos e portas. Duplo clique numa porta abre GBIC e fusões.\n\n"
            "4. No diagrama, clique numa porta e depois em outra para fundir. "
            "O DIO tem traseira (fusão da fibra do cabo) e frente (cordão). "
            "Pra fundir várias de uma vez: clique na primeira, Shift+clique na última "
            "e depois clique na primeira porta de destino.\n\n"
            "Botão direito no equipamento: inverter lado (tecla I), girar, editar, "
            "duplicar, excluir. Botão direito numa porta da OLT: potência de saída - o "
            "caminho do sinal aparece marcado em dBm (tecla P liga/desliga).\n\n"
            "Duplo clique numa porta da lista lateral troca o conector (SC/LC), o "
            "polimento (APC verde / UPC azul) e simplex/duplex (duplex é sempre LC).\n\n"
            "5. RASTREAR (Ctrl+R): por onde o sinal passa, perda em dB e potência "
            "em cada ponta. Esc tira o destaque.\n\n"
            "6. PENDÊNCIAS (F5): splitter sem entrada, duplex pela metade, nomes "
            "repetidos - e quantas portas ainda estão livres.\n\n"
            "7. LOCALIZAÇÃO: o botão com o pino, no topo, diz de qual local é o "
            "diagrama (POP, CEO ou CTO). Clique no mapa pra marcar, ou "
            "cole a coordenada / o link do Google Maps. Dali abre no Google Maps "
            "e no Google Earth.\n\n"
            "Arraste o equipamento por qualquer parte pra movê-lo; o botão de girar "
            "deita/levanta o DIO. Roda do mouse = zoom; arrastar no vazio = mover a vista. "
            "Ctrl+Z desfaz, Ctrl+S salva. Se fechar no meio do trabalho, o programa "
            "oferece recuperar na próxima abertura."))

    # ---------------- localizacao (B0.34) ----------------
    def acao_local(self):
        poste_id = self.rede.local.get("poste")
        if poste_id:
            # B1.8: preso num poste - a localizacao e a do poste
            poste = next((i for i in getattr(self.tela_inicio, "itens", None) or []
                          if i.get("id") == poste_id), None)
            if not messagebox.askyesno(
                    "Localização", "Este equipamento está preso no poste %s: a localização dele é a "
                                   "do poste (mexa o poste para mudar).\n\nTirar do poste para "
                                   "marcar outro lugar?" % (poste["titulo"] if poste else poste_id)):
                return
            local = dict(self.rede.local, poste="")
        else:
            local = self.rede.local
        dialogo = DialogLocal(self, local)
        if dialogo.resultado is None or dialogo.resultado == self.rede.local:
            return
        self._snapshot()
        self.rede.definir_local(dialogo.resultado)
        self._marcar_alterado()
        self.atualizar_tudo()
        self.status.config(text="Localização do diagrama: %s"
                           % (mapa.resumo_local(self.rede.local) or "removida"))

    def _abrir_no_google(self, gerar_link, nome):
        local = self.rede.local
        if local.get("lat") is None:
            if messagebox.askyesno(nome, "Este diagrama ainda não tem coordenada.\n\n"
                                         "Marcar o local no mapa agora?"):
                self.acao_local()
            if self.rede.local.get("lat") is None:
                return
            local = self.rede.local
        import webbrowser
        webbrowser.open(gerar_link(local["lat"], local["lon"]))
        self.status.config(text="Abrindo no %s: %s" % (
            nome, mapa.formatar_coordenada(local["lat"], local["lon"])))

    def acao_google_maps(self):
        self._abrir_no_google(mapa.link_google_maps, "Google Maps")

    def acao_google_earth(self):
        self._abrir_no_google(mapa.link_google_earth, "Google Earth")

    def acao_autoteste(self):
        caminho = os.path.join(pasta_do_programa(), "autoteste.txt")
        try:
            ok = autoteste(caminho)
        except Exception as erro:
            messagebox.showerror("Autoteste", "Falhou: %s" % erro)
            return
        messagebox.showinfo("Autoteste",
                            ("Tudo funcionando." if ok else "Alguma coisa falhou.")
                            + "\n\nDetalhes salvos em:\n%s" % caminho)

    # ---------------- cadastro ----------------
    def _nome_livre(self, nome):
        """Avisa se ja existe outro equipamento com o mesmo nome (confunde nos
        relatorios). O usuario decide se continua."""
        iguais = [e for e in self.rede.equipamentos.values()
                  if (e.nome or "").strip().lower() == (nome or "").strip().lower()]
        if not iguais:
            return True
        return messagebox.askyesno(
            "Nome repetido",
            "Já existe um equipamento chamado '%s' (%s).\n\nNomes iguais ficam "
            "difíceis de distinguir no relatório e no diagrama.\n\nContinuar assim?"
            % (iguais[0].nome, iguais[0].id))

    def acao_novo_equipamento(self):
        dialogo = DialogNovoEquipamento(self, self.rede.tipos_permitidos(),
                                        [e.nome for e in self.rede.equipamentos.values()])
        if not dialogo.resultado:
            return
        nome, tipo, qtd, fpt, tipo_split = dialogo.resultado
        if not self._nome_livre(nome):
            return
        self._snapshot()
        try:
            eq = self.rede.add_equipamento(nome, tipo, qtd if tipo in TIPOS_COM_LADOS else 0,
                                           fibras_por_tubo=fpt)
            if tipo == TIPO_ACOMODADOR:
                for _ in range(qtd):
                    eq.add_splitter(tipo_split)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível criar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self._selecionar_equipamento(eq.id)

    def acao_criar_lote(self):
        """Cadastra uma leva numerada de equipamentos de uma vez (v2.2)."""
        dialogo = DialogLote(self, self.rede.tipos_permitidos())
        if not dialogo.resultado:
            return
        dados = dialogo.resultado
        self._snapshot()
        try:
            criados = self.rede.criar_em_lote(
                dados["nome_base"], dados["tipo"], dados["quantidade"],
                dados["inicio"], dados["num_portas"], dados["tipo_modulo"],
                dados["qtd_modulos"])
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível criar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self.status.config(text="%s: %s ... %s"
                           % (quantos(len(criados), "equipamento criado", "equipamentos criados"),
                              criados[0].nome, criados[-1].nome))

    def acao_duplicar_equipamento(self):
        """Repete o equipamento selecionado com os mesmos modulos (v2.2)."""
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha na lista o equipamento a duplicar.")
            return
        sugestao = proximo_nome(eq.nome, [e.nome for e in self.rede.equipamentos.values()])
        nome = perguntar_texto("Duplicar equipamento",
                                      "Nome da cópia de '%s':" % eq.nome,
                                      initialvalue=sugestao, parent=self)
        if not nome or not nome.strip():
            return
        if not self._nome_livre(nome.strip()):   # como no cadastro normal
            return
        self._snapshot()
        try:
            copia = self.rede.duplicar_equipamento(eq.id, nome.strip())
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível duplicar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo()
        self._selecionar_equipamento(copia.id)
        self.status.config(text="'%s' duplicado como '%s' (%s, sem fusões)."
                           % (eq.nome, copia.nome,
                              quantos(len(copia.modulos), "módulo", "módulos")))

    def acao_organizar(self):
        """Arruma as caixas em colunas, sem sobreposicao (v2.2)."""
        if not self.rede.equipamentos:
            return
        self._snapshot()
        movidos = self.rede.organizar_layout()
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self.status.config(text="Layout organizado (%s). "
                                "Ctrl+Z volta como estava."
                                % quantos(movidos, "caixa movida", "caixas movidas"))

    def acao_editar_equipamento(self):
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha um equipamento na barra lateral.")
            return
        dialogo = DialogEditarEquipamento(self, eq)
        if not dialogo.resultado:
            return
        novo_nome = dialogo.resultado[0]
        if novo_nome and novo_nome != eq.nome and not self._nome_livre(novo_nome):
            return
        self._snapshot()
        try:
            self.rede.editar_equipamento(eq.id, *dialogo.resultado)
            if getattr(dialogo, "conector_lote", None):
                self.rede.definir_conector_em_lote(eq.id, "F", *dialogo.conector_lote)
        except ValueError as erro:
            messagebox.showerror("Não foi possível editar", str(erro))
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_remover_equipamento(self):
        eq = self._eq_selecionado()
        if eq is None:
            return
        if messagebox.askyesno("Remover", "Remover '%s' e todas as fusões dele?\n\n"
                               "(dá pra desfazer com Ctrl+Z)" % eq.nome):
            self._snapshot()
            self.rede.remover_equipamento(eq.id)
            self.porta_selecionada = None
            self.destaque = set()
            self._marcar_alterado()
            self.atualizar_tudo()

    def acao_alternar_potencia(self):
        self.mostrar_potencia = not self.mostrar_potencia
        self.botao_potencia.variante = "acento" if self.mostrar_potencia else "normal"
        self.botao_potencia._sair()
        self.atualizar_tudo()
        if self.mostrar_potencia and not calcular_potencias(self._rede_para_sinal())["fontes"]:
            self.status.config(text="Nenhuma porta de OLT tem potência: clique com o botão "
                                    "direito numa porta da OLT > Potência de saída.")
        else:
            self.status.config(text="Potência no diagrama: %s."
                               % ("ligada" if self.mostrar_potencia else "desligada"))

    def acao_potencia_porta(self, chave=None):
        """Pergunta a potencia de saida (dBm) de uma porta de OLT/ativo."""
        chave = chave or self._porta_para_rastrear()
        if chave is None or self.rede.equipamentos[chave[0]].tipo not in TIPOS_ATIVOS:
            messagebox.showinfo("Potência", "Escolha uma porta de OLT (clique na porta ou "
                                            "use o botão direito em cima dela).")
            return
        atual = self.rede.potencia_da_porta(*chave)
        texto = perguntar_texto(
            "Potência de saída",
            "%s\n\nPotência de saída em dBm (ex.: 3, 5, 7 ou -1,5).\n"
            "Deixe vazio pra tirar." % self.rede.nome_porta(*chave),
            parent=self, initialvalue="" if atual is None else ("%g" % atual).replace(".", ","))
        if texto is None:
            return
        texto = texto.strip().replace(",", ".").replace("+", "").replace("dBm", "").strip()
        try:
            valor = float(texto) if texto else None
        except ValueError:
            messagebox.showerror("Potência inválida", "Digite só o número em dBm, ex.: 5 ou -1,5.")
            return
        self._snapshot()
        try:
            self.rede.definir_potencia(*chave, valor)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Potência inválida", str(erro))
            return
        self._limpar_selecao()
        self._marcar_alterado()
        if valor is not None and not self.mostrar_potencia:
            self.acao_alternar_potencia()
        self.atualizar_tudo()
        self.status.config(text="%s: %s" % (self.rede.nome_porta(*chave),
                                            formatar_dbm(valor) if valor is not None
                                            else "sem potência"))

    def acao_girar_dio(self):
        eq = self._eq_selecionado()
        if eq is None or not (eq.is_dio() or eq.tipo in TIPOS_ATIVOS):
            messagebox.showinfo("Girar", "Escolha um DIO, OLT, switch ou RB na barra lateral.")
            return
        self._snapshot()
        nova = self.rede.girar_dio(eq.id)
        self._marcar_alterado()
        self.atualizar_tudo()
        self.ir_para({"eq_id": eq.id, "chave": None})
        self.status.config(text="%s agora está na %s. Se encostou em outra caixa, use "
                                "Organizar." % (eq.nome, nova))

    def acao_inverter_lado(self):
        eq = self._eq_selecionado()
        if eq is None:
            return
        self._snapshot()
        self.rede.inverter_lado(eq.id)
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_novo_modulo(self):
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha o equipamento na barra lateral.")
            return
        if eq.tem_lados():
            messagebox.showinfo(eq.tipo, "%s não tem módulos. Use Editar para mudar a "
                                         "quantidade de %s."
                                % (eq.tipo, "fibras" if eq.is_cabo() else "portas"))
            return
        dialogo = DialogNovoModulo(self, eq)
        if not dialogo.resultado:
            return
        tipo, nome, qtd = dialogo.resultado
        self._snapshot()
        try:
            if eq.tipo == "OLT":
                eq.add_placa(tipo, nome)
            elif eq.tipo == TIPO_ACOMODADOR:
                eq.add_splitter(tipo, nome)
            else:
                eq.add_grupamento(tipo, qtd, nome)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível adicionar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_editar_modulo(self):
        item = self._item_arvore()
        if item and item[0] == "modulo" and self.rede.equipamentos[item[1]].tem_lados():
            messagebox.showinfo("Lados", "Os dois lados de um DIO/cabo são fixos. "
                                         "Para mudar a quantidade, edite o equipamento.")
            return
        if item is None or item[0] != "modulo":
            messagebox.showinfo("Selecione", "Escolha um módulo na lista da barra lateral.")
            return
        _, eq_id, mod_id, _ = item
        eq = self.rede.equipamentos[eq_id]
        dialogo = DialogEditarModulo(self, eq, eq.modulos[mod_id])
        if not dialogo.resultado:
            return
        self._snapshot()
        try:
            self.rede.editar_modulo(eq_id, mod_id, *dialogo.resultado)
            if getattr(dialogo, "conector_lote", None):
                self.rede.definir_conector_em_lote(eq_id, mod_id, *dialogo.conector_lote)
        except ValueError as erro:
            messagebox.showerror("Não foi possível editar", str(erro))
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_remover_modulo(self):
        item = self._item_arvore()
        if item and item[0] == "modulo" and self.rede.equipamentos[item[1]].tem_lados():
            messagebox.showinfo("Lados", "Os dois lados de um DIO/cabo são fixos. "
                                         "Para mudar a quantidade, edite o equipamento.")
            return
        if item is None or item[0] != "modulo":
            messagebox.showinfo("Selecione", "Escolha um módulo na lista da barra lateral.")
            return
        _, eq_id, mod_id, _ = item
        nome = self.rede.equipamentos[eq_id].modulos[mod_id].nome
        if messagebox.askyesno("Remover módulo", "Remover '%s' e as fusões dele?\n\n"
                               "(dá pra desfazer com Ctrl+Z)" % nome):
            self._snapshot()
            self.rede.remover_modulo(eq_id, mod_id)
            self.porta_selecionada = None
            self.destaque = set()
            self._marcar_alterado()
            self.atualizar_tudo()

    def acao_abrir_item_arvore(self):
        item = self._item_arvore()
        if item is None:
            return
        if item[0] == "modulo":
            self.acao_editar_modulo()
            return
        _, eq_id, mod_id, num = item
        self.abrir_porta((eq_id, mod_id, num))

    def abrir_porta(self, chave):
        """Dialogo da porta: conector, simplex/duplex, potencia e fusoes."""
        eq_id, mod_id, num = chave
        self._snapshot()
        rede = self.rede
        topo = self._historico[-1] if self._historico else None
        antes = json.dumps(self.rede.to_dict())
        DialogPorta(self, self.rede, eq_id, mod_id, num, lambda: None,
                    ao_rastrear=self._rastrear_chave)
        if self.rede is not rede:
            pass                           # a rede foi trocada: o passo do topo nao e o nosso
        elif json.dumps(self.rede.to_dict()) != antes:
            self._marcar_alterado()
        elif self._historico and self._historico[-1] is topo:
            self._historico.pop()          # nada mudou: nao suja o historico
        self.atualizar_tudo()

    # ---------------- menu do botao direito ----------------
    def _no_equipamento(self, eq_id, funcao):
        """Seleciona o equipamento e roda a acao (as acoes usam a selecao)."""
        def rodar():
            if self._selecionar_equipamento(eq_id):
                funcao()
        return rodar

    def _itens_menu_equipamento(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        em = lambda f: self._no_equipamento(eq_id, f)
        itens = [("arrow-left-right", "Inverter lado", "I", em(self.acao_inverter_lado))]
        if eq.is_dio() or eq.tipo in TIPOS_ATIVOS:
            itens.append(("rotate-cw", "Girar (vertical / horizontal)", "",
                          em(self.acao_girar_dio)))
        itens.append(("pencil", "Editar", "", em(self.acao_editar_equipamento)))
        if not eq.tem_lados():
            itens.append(("box", "Novo módulo", "", em(self.acao_novo_modulo)))
        itens.append(("copy", "Duplicar", "Ctrl+D", em(self.acao_duplicar_equipamento)))
        if eq.is_cabo():
            if eq.enlace:
                outro = eq.enlace.get("titulo") or eq.enlace.get("diagrama")
                itens += [None,
                          ("external-link", "Abrir %s" % outro, "", lambda: self.acao_abrir_outro_lado(eq_id)),
                          ("route", "Refazer a rota no mapa...", "", lambda: self.acao_rota_cabo(eq_id)),
                          ("x", "Desligar de %s" % outro, "", lambda: self.acao_desligar_cabo(eq_id))]
            else:
                itens.append(("cable", "Ligar a outro local...", "", lambda: self.acao_ligar_cabo(eq_id)))
        if eq.tipo == "OLT":
            itens.append(("activity", "Potência em todas as portas PON...", "",
                          lambda: self.acao_potencia_olt(eq_id)))
        itens += [None, ("trash-2", "Excluir", "", em(self.acao_remover_equipamento))]
        return itens

    def _menu_equipamento(self, evento, eq_id):
        if self._sobre_porta():
            return                       # o menu da porta cuida
        self._selecionar_equipamento(eq_id)
        self.menu_contexto.abrir_em(evento.x_root, evento.y_root,
                                    self._itens_menu_equipamento(eq_id))
        return "break"

    def _menu_porta(self, evento, chave):
        eq = self.rede.equipamentos[chave[0]]
        itens = [("pencil", "Editar porta (conector, duplex, fusões)", "",
                  lambda: self.abrir_porta(chave))]
        if eq.tipo in TIPOS_ATIVOS:
            atual = self.rede.potencia_da_porta(*chave)
            itens.append(("activity", "Potência de saída%s..." % (
                "  (%s)" % formatar_dbm(atual) if atual is not None else ""), "",
                lambda: self.acao_potencia_porta(chave)))
        itens.append(("route", "Rastrear a partir daqui", "", lambda: self._rastrear_chave(chave)))
        if self.rede.fusoes_na_porta(*chave):
            itens.append(("x", "Remover as fusões desta porta", "",
                          lambda: self._remover_fusoes_da_porta(chave)))
        itens += [None] + self._itens_menu_equipamento(chave[0])
        self._selecionar_equipamento(chave[0])
        self.menu_contexto.abrir_em(evento.x_root, evento.y_root, itens)
        return "break"

    def _remover_fusoes_da_porta(self, chave):
        fusoes = self.rede.fusoes_na_porta(*chave)
        if not fusoes:
            return
        self._snapshot()
        for f in fusoes:
            self.rede.remover_fusao(f.id)
        self.destaque = set()
        self._marcar_alterado()
        self.atualizar_tudo()
        self.status.config(text="%s de %s. Ctrl+Z desfaz."
                           % (quantos(len(fusoes), "fusão removida", "fusões removidas"),
                              self.rede.nome_porta(*chave)))

    def acao_potencia_olt(self, eq_id):
        """Mesma potencia em todas as portas das placas GPON da OLT."""
        eq = self.rede.equipamentos[eq_id]
        placas = [m for m in eq.modulos.values() if m.tipo.startswith("GPON")]
        if not placas:
            messagebox.showinfo("Potência", "Esta OLT não tem placa GPON.")
            return
        texto = perguntar_texto(
            "Potência nas portas PON",
            "%s - %s.\n\nPotência de saída em dBm pra TODAS as portas PON "
            "(ex.: 3, 5, 7).\nDeixe vazio pra tirar."
            % (eq.nome, quantos(len(placas), "placa GPON", "placas GPON")), parent=self)
        if texto is None:
            return
        texto = texto.strip().replace(",", ".").replace("+", "").replace("dBm", "").strip()
        try:
            valor = float(texto) if texto else None
            if valor is not None and not -40.0 <= valor <= 30.0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Potência inválida", "Digite só o número em dBm (-40 a +30).")
            return
        self._snapshot()
        for placa in placas:
            self.rede.definir_potencia_em_lote(eq_id, placa.id, valor)
        self._marcar_alterado()
        if valor is not None and not self.mostrar_potencia:
            self.acao_alternar_potencia()
        self.atualizar_tudo()

    def _tecla_atalho(self, funcao):
        """Atalho de uma letra so: nao dispara enquanto se digita num campo."""
        def tratar(evento):
            classe = evento.widget.winfo_class() if hasattr(evento.widget, "winfo_class") else ""
            if classe in ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"):
                return
            if not self._no_editor() or not self._evento_na_principal(evento):
                return
            funcao()
        return tratar

    # ---------------- busca, rastreio e pendencias ----------------
    def acao_buscar(self):
        """Ctrl+F (ou Ctrl+L): a busca mora na paleta de comandos."""
        if self.paleta is None:
            self.abrir_paleta()

    def acao_busca_avancada(self):
        if self._janela_busca is not None and self._janela_busca.winfo_exists():
            self._janela_busca.lift()
            self._janela_busca.e_termo.focus_set()
            return
        self._janela_busca = DialogBusca(self, self.rede, self.ir_para)

    def ir_para(self, achado):
        """Leva a vista ate um achado da busca (ou das pendencias) e o destaca."""
        eq_id = achado.get("eq_id")
        chave = achado.get("chave")
        if eq_id and eq_id in self.rede.equipamentos:
            self._selecionar_equipamento(eq_id)
        if chave and chave in (self.cena.portas if self.cena else {}):
            self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                      "porta_num": chave[2]}
            self.atualizar_tudo()
            ponto = self.cena.portas[chave]
            self.centralizar_em(ponto["x"], ponto["y"])
            self.status.config(text="Encontrado: %s" % self.rede.nome_porta(*chave))
        elif eq_id and eq_id in self.rede.equipamentos:
            eq = self.rede.equipamentos[eq_id]
            info = layout_equipamento(eq)
            self.centralizar_em(eq.pos_x + info["largura"] / 2.0,
                                eq.pos_y + min(info["altura"], 300) / 2.0)
            self.status.config(text="Encontrado: %s" % eq.nome)

    def _porta_para_rastrear(self):
        """Usa a porta selecionada no diagrama; se nao tiver, a da arvore."""
        if self.porta_selecionada:
            p = self.porta_selecionada
            return (p["eq_id"], p["modulo_id"], p["porta_num"])
        item = self._item_arvore()
        if item and item[0] == "porta":
            return (item[1], item[2], item[3])
        return None

    def acao_rastrear(self):
        chave = self._porta_para_rastrear()
        if chave is None:
            messagebox.showinfo(
                "Escolha uma porta",
                "Selecione uma porta antes de rastrear:\n\n"
                "- clique numa porta livre no diagrama, ou\n"
                "- escolha a porta na lista de portas da barra lateral, ou\n"
                "- ache pela paleta (Ctrl+K) digitando o cliente ou a porta.")
            return
        self._rastrear_chave(chave)

    def _rastrear_chave(self, chave):
        DialogRastreio(self, self._rede_para_sinal(), chave, self._aplicar_destaque)

    # ---------------- cabos entre locais (B0.48) ----------------
    def _carregar_ligado(self, did):
        cache = getattr(self, "_ligados", None)
        if not isinstance(cache, dict):
            cache = self._ligados = {}
        if did not in cache:
            try:
                cache[did] = self.conexao.abrir(self.documento["cidade"]["id"], did)["conteudo"] \
                    if self.conexao and self.documento else None
            except nuvem.ErroServidor:
                cache[did] = None
        return cache[did]

    def _rede_para_sinal(self):
        """A rede deste diagrama junto com os locais ligados por cabo (pro sinal
        e o rastreio atravessarem). Sem cabo ligado: so este diagrama."""
        if not getattr(self, "documento", None) or not self.conexao or \
                not any(e.enlace for e in self.rede.equipamentos.values()):
            return self.rede
        comp, _ = montar_rede_composta(self.rede.to_dict(), self.documento["id"], self._carregar_ligado)
        return comp

    def _pode_ligar(self, titulo):
        if not self.documento or not self.conexao:
            messagebox.showinfo(titulo, "Abra o diagrama de uma cidade (no servidor) para ligar "
                                        "cabos entre locais.")
            return False
        return True

    @staticmethod
    def _ponta_livre(rede, eq_id, preferida):
        usa = {lado: len([f for f in rede.fusoes.values()
                          if (f.eq_a == eq_id and f.modulo_a == lado) or (f.eq_b == eq_id and f.modulo_b == lado)])
               for lado in ("A", "B")}
        if usa["A"] == 0 and usa["B"] > 0:
            return "A"
        if usa["B"] == 0 and usa["A"] > 0:
            return "B"
        return preferida

    def acao_ligar_cabo(self, eq_id):
        if not self._pode_ligar("Ligar a outro local"):
            return
        eq = self.rede.equipamentos[eq_id]
        cid = self.documento["cidade"]["id"]
        try:
            itens = [i for i in self.conexao.diagramas(cid) if i["id"] != self.documento["id"]]
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Ligar a outro local")
            return
        if not itens:
            messagebox.showinfo("Ligar a outro local", "Não há outro local nesta cidade.")
            return
        d = DialogEscolherLista(self, "Ligar a outro local", "%s vai para qual local?" % eq.nome,
                                [(i["id"], "%-4s %s%s" % (i.get("tipo") or "", i["titulo"],
                                                          "" if i.get("lat") is not None else "   (sem localização)"))
                                 for i in itens])
        if not d.resultado:
            return
        destino = next(i for i in itens if i["id"] == d.resultado)
        try:
            dados = self.conexao.abrir(cid, destino["id"])
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Ligar a outro local")
            return
        outra = Rede.from_dict(dados["conteudo"])
        cands = [e for e in outra.equipamentos.values()
                 if e.is_cabo() and e.num_portas == eq.num_portas and not e.enlace]
        opcoes = [(e.id, "E este: %s" % e.nome) for e in cands] + \
                 [("__novo__", "Criar o cabo lá (%d fibras)" % eq.num_portas)]
        d2 = DialogEscolherLista(self, "Cabo em %s" % destino["titulo"],
                                 "E o mesmo cabo de %d fibras. Já existe lá?" % eq.num_portas, opcoes)
        if not d2.resultado:
            return
        self._tracar_e_ligar(eq, destino, dados, outra,
                             None if d2.resultado == "__novo__" else d2.resultado, [])

    def _tracar_e_ligar(self, eq, destino, dados, outra, cabo_la, inicial):
        aqui, la = self.rede.local, outra.local
        if aqui.get("lat") is None or la.get("lat") is None:
            messagebox.showwarning("Falta a localização",
                                   "Marque no mapa a localização de %s antes de traçar o cabo."
                                   % ((aqui.get("nome") or "este local") if aqui.get("lat") is None
                                      else destino.get("titulo")))
            return
        d = DialogRotaCabo(self, {"lat": aqui["lat"], "lon": aqui["lon"], "tipo": aqui.get("tipo"),
                                  "titulo": aqui.get("nome") or "Este local"},
                           {"lat": la["lat"], "lon": la["lon"], "tipo": la.get("tipo"),
                            "titulo": la.get("nome") or destino.get("titulo")}, inicial)
        if not d.resultado:
            return
        pontos, metros = d.resultado
        cid = self.documento["cidade"]["id"]
        if cabo_la is None or cabo_la not in outra.equipamentos:
            cabo_la = outra.add_equipamento(eq.nome, TIPO_CABO, eq.num_portas,
                                            fibras_por_tubo=eq.fibras_por_tubo).id
        cl = outra.equipamentos[cabo_la]
        saida_aqui = (eq.enlace or {}).get("saida") or self._ponta_livre(self.rede, eq.id, "B")
        saida_la = (cl.enlace or {}).get("saida") or self._ponta_livre(outra, cabo_la, "A")
        titulo_aqui = self.rede.local.get("nome") or self.documento["id"]
        cl.enlace = {"diagrama": self.documento["id"], "cabo": eq.id, "titulo": titulo_aqui,
                     "saida": saida_la, "saida_outro": saida_aqui,
                     "rota": [list(p) for p in reversed(pontos)], "metros": metros}
        try:
            self.conexao.salvar(cid, destino["id"], outra.to_dict(), dados["versao"])
        except nuvem.ErroServidor as erro:
            if erro.status == 409:
                messagebox.showwarning("Ligar a outro local", "Alguém acabou de salvar %s. Tente de novo."
                                       % destino.get("titulo"))
            else:
                self._erro_servidor(erro, "Ligar a outro local")
            return
        self._snapshot()
        eq.enlace = {"diagrama": destino["id"], "cabo": cabo_la,
                     "titulo": la.get("nome") or destino.get("titulo"), "saida": saida_aqui,
                     "saida_outro": saida_la, "rota": pontos, "metros": metros}
        self._ligados = {}
        self._marcar_alterado()
        self.acao_salvar()
        self.atualizar_tudo()
        self.status.config(text="%s ligado a %s (%.0f m, perda %.2f dB)."
                                % (eq.nome, eq.enlace["titulo"], metros, perda_do_enlace(metros)))

    def acao_rota_cabo(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if not eq.enlace or not self._pode_ligar("Rota do cabo"):
            return
        try:
            dados = self.conexao.abrir(self.documento["cidade"]["id"], eq.enlace["diagrama"])
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Rota do cabo")
            return
        outra = Rede.from_dict(dados["conteudo"])
        destino = {"id": eq.enlace["diagrama"], "titulo": eq.enlace.get("titulo")}
        self._tracar_e_ligar(eq, destino, dados, outra, eq.enlace.get("cabo"), eq.enlace.get("rota") or [])

    def acao_desligar_cabo(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if not eq.enlace or not self._pode_ligar("Desligar o cabo"):
            return
        titulo = eq.enlace.get("titulo") or eq.enlace.get("diagrama")
        if not messagebox.askyesno("Desligar o cabo", "Desligar %s de %s?\n\nA rota no mapa e a ligação "
                                   "saem; as fusões de cada local continuam." % (eq.nome, titulo)):
            return
        cid = self.documento["cidade"]["id"]
        try:
            dados = self.conexao.abrir(cid, eq.enlace["diagrama"])
            outra = Rede.from_dict(dados["conteudo"])
            cl = outra.equipamentos.get(eq.enlace.get("cabo"))
            if cl is not None and cl.enlace and cl.enlace.get("diagrama") == self.documento["id"]:
                cl.enlace = None
                self.conexao.salvar(cid, eq.enlace["diagrama"], outra.to_dict(), dados["versao"])
        except nuvem.ErroServidor as erro:
            if erro.status != 404:
                self._erro_servidor(erro, "Desligar o cabo")
                return
        self._snapshot()
        eq.enlace = None
        self._ligados = {}
        self._marcar_alterado()
        self.acao_salvar()
        self.atualizar_tudo()

    def acao_abrir_outro_lado(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if eq.enlace and self.documento:
            self.abrir_diagrama(self.documento["cidade"], eq.enlace["diagrama"])

    def _aplicar_destaque(self, fusoes, arvore=None):
        self.destaque = set(fusoes or ())
        self._arvore_pulso = arvore
        self.atualizar_tudo()
        self.status.config(text="Caminho destacado: %s. "
                                "Esc tira o destaque."
                           % quantos(len(self.destaque), "fusão", "fusões"))
        self._iniciar_pulso()

    def acao_limpar_destaque(self):
        self.destaque = set()
        self._arvore_pulso = None
        self._parar_pulso()
        self.atualizar_tudo()

    # ---- B0.59: pulso de luz no rastreio ----
    PULSO_SEGUNDOS = 2.4       # tempo de uma volta (da porta ate as pontas)
    PULSO_PERDA_APAGA = 24.0   # com essa perda (dB) a luz chega quase apagada

    def _iniciar_pulso(self):
        """Um feixe de luz percorre o caminho rastreado (OLT -> DIO -> cabo ->
        splitter -> CTO), perdendo brilho conforme a perda acumulada em dB."""
        self._parar_pulso()
        arvore = getattr(self, "_arvore_pulso", None)
        if not arvore or not self.destaque or self.cena is None:
            return
        self._pulso_trajetos = trajetos_do_pulso(arvore, self.cena.portas,
                                                 getattr(self.cena, "caminhos", {}))
        if not self._pulso_trajetos:
            return
        self._pulso_t0 = time.time()
        self._pulso_tick()

    def _parar_pulso(self):
        job = getattr(self, "_pulso_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._pulso_job = None
        try:
            self.canvas.delete("pulso")
        except (tk.TclError, AttributeError):
            pass

    def _pulso_tick(self):
        self._pulso_job = None
        if not self.destaque or not getattr(self, "_pulso_trajetos", None):
            return
        try:
            if not self.canvas.winfo_exists():
                return
        except tk.TclError:
            return
        c, t, e = self.canvas, TEMA, self.escala
        dx, dy = -self.cena.minx, -self.cena.miny
        fase = ((time.time() - self._pulso_t0) / self.PULSO_SEGUNDOS) % 1.25
        c.delete("pulso")
        if fase <= 1.0:      # um respiro curto entre uma volta e outra
            for pts in self._pulso_trajetos:
                # rastro: pontinhos atras do feixe, cada vez menores
                for k in range(6, -1, -1):
                    x, y, perda = ponto_do_trajeto(pts, fase - k * 0.012)
                    brilho = max(0.12, 1.0 - perda / self.PULSO_PERDA_APAGA)
                    cor = misturar(t["destaque"], t["fundo"], 1.0 - brilho * (1.0 - k / 7.0))
                    r = max(1.5, (5.5 - k * 0.6) * max(e, 0.45) * (0.55 + 0.45 * brilho))
                    px, py = (x + dx) * e, (y + dy) * e
                    if k == 0:
                        halo = r * 2.2
                        c.create_oval(px - halo, py - halo, px + halo, py + halo, outline="",
                                      fill=misturar(t["destaque"], t["fundo"], 1.0 - 0.35 * brilho),
                                      tags=("pulso",))
                    c.create_oval(px - r, py - r, px + r, py + r, outline="", fill=cor,
                                  tags=("pulso",))
        self._pulso_job = self.after(33, self._pulso_tick)

    def acao_pendencias(self):
        if self._janela_pendencias is not None and self._janela_pendencias.winfo_exists():
            self._janela_pendencias.atualizar()
            self._janela_pendencias.lift()
            return
        self._janela_pendencias = DialogPendencias(
            self, self.rede, self.ir_para,
            lambda: self.acao_relatorio_csv("pendencias"))

    # ---------------- interacao no diagrama ----------------
    def _limpar_selecao(self):
        self.porta_selecionada = None
        self.selecao_lote = []
        self._mostrar_dica("")
        self.atualizar_tudo()

    def _clique_porta(self, chave):
        fusoes = self.rede.fusoes_na_porta(*chave)
        limite = self.rede.limite_porta(*chave)

        if self.porta_selecionada is None:
            if len(fusoes) >= limite:
                nomes = ", ".join(self.rede.nome_porta(*f.outra_ponta(*chave))
                                  for f in fusoes)
                if messagebox.askyesno(
                        "Porta cheia",
                        "%s\n\nJá conectada a: %s\n\nRemover as fusões desta "
                        "porta?  (da pra desfazer com Ctrl+Z)"
                        % (self.rede.nome_porta(*chave), nomes)):
                    self._snapshot()
                    for f in fusoes:
                        self.rede.remover_fusao(f.id)
                    self.destaque = set()
                    self._marcar_alterado()
                    self.atualizar_tudo()
                return "break"
            self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                      "porta_num": chave[2]}
            self._mostrar_dica("%s   \u2192   clique na porta de destino   \u00b7   Esc cancela"
                               % self.rede.nome_porta(*chave))
            self.atualizar_tudo()
            return "break"

        origem = (self.porta_selecionada["eq_id"], self.porta_selecionada["modulo_id"],
                  self.porta_selecionada["porta_num"])
        if self.selecao_lote:
            if chave in self.selecao_lote:
                self._limpar_selecao()
            else:
                self._fundir_lote(chave)
            return "break"
        if origem == chave:
            self._limpar_selecao()
            return "break"
        rotulo = perguntar_texto("Rótulo da fusão",
                                        "Rótulo (opcional, ex.: TX, RX, Cliente 12):",
                                        parent=self)
        if rotulo is None:
            self._limpar_selecao()
            return "break"
        self._snapshot()
        try:
            self.rede.criar_fusao(origem[0], origem[1], origem[2],
                                  chave[0], chave[1], chave[2], rotulo.strip())
            self._marcar_alterado()
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível conectar", str(erro))
        self._limpar_selecao()
        return "break"

    def _clique_porta_shift(self, chave):
        """Shift+clique: marca da porta escolhida ate esta (mesmo modulo / lado
        do mesmo equipamento). Depois, um clique na porta de destino funde
        todas em sequencia: 1->1, 2->2..."""
        if self.porta_selecionada is None:
            return self._clique_porta(chave)
        origem = (self.porta_selecionada["eq_id"], self.porta_selecionada["modulo_id"],
                  self.porta_selecionada["porta_num"])
        if origem[:2] != chave[:2]:
            # outro equipamento/modulo: recomeca a selecao daqui
            self._limpar_selecao()
            return self._clique_porta(chave)
        eq = self.rede.equipamentos[chave[0]]
        numeros = sorted(eq.modulos[chave[1]].portas)
        a, b = sorted((origem[2], chave[2]))
        self.selecao_lote = [(chave[0], chave[1], n) for n in numeros if a <= n <= b]
        self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                  "porta_num": self.selecao_lote[0][2]}
        primeiro, ultimo = self.selecao_lote[0], self.selecao_lote[-1]
        self._mostrar_dica("%d portas marcadas (%s a %s)   \u2192   clique na PRIMEIRA porta de "
                           "destino   \u00b7   Esc cancela"
                           % (len(self.selecao_lote), self.rede.rotulo_porta(*primeiro),
                              self.rede.rotulo_porta(*ultimo)))
        self.atualizar_tudo()
        return "break"

    def _plano_lote(self, destino):
        """[(origem, destino), ...] na ordem, ou levanta ValueError dizendo
        o que impede (falta porta, porta ocupada)."""
        eq = self.rede.equipamentos[destino[0]]
        numeros = [n for n in sorted(eq.modulos[destino[1]].portas) if n >= destino[2]]
        if len(numeros) < len(self.selecao_lote):
            raise ValueError("A partir de %s só existem %s; foram marcadas %d."
                             % (self.rede.nome_porta(*destino), quantos(len(numeros), "porta"),
                                len(self.selecao_lote)))
        pares = [(o, (destino[0], destino[1], n))
                 for o, n in zip(self.selecao_lote, numeros)]
        ocupadas = []
        for o, d in pares:
            if o == d or d in self.selecao_lote:
                raise ValueError("O destino se sobrepõe às portas marcadas.")
            for ponta in (o, d):
                if len(self.rede.fusoes_na_porta(*ponta)) >= self.rede.limite_porta(*ponta):
                    ocupadas.append(self.rede.nome_porta(*ponta))
        if ocupadas:
            raise ValueError("Já estão ocupadas:\n- " + "\n- ".join(ocupadas[:12])
                             + ("\n... e mais %d" % (len(ocupadas) - 12)
                                if len(ocupadas) > 12 else ""))
        return pares

    def _fundir_lote(self, destino):
        try:
            pares = self._plano_lote(destino)
        except ValueError as erro:
            messagebox.showerror("Não dá pra fundir em lote", str(erro))
            return
        primeiro, ultimo = pares[0][1], pares[-1][1]
        rotulo = perguntar_texto(
            "Fundir %d fibras" % len(pares),
            "%d fusões: %s ... até %s.\n\nRótulo (opcional). Use # pra numerar:\n"
            "'Cliente #' vira Cliente 1, Cliente 2..." % (
                len(pares), self.rede.nome_porta(*primeiro), self.rede.nome_porta(*ultimo)),
            parent=self)
        if rotulo is None:
            self._limpar_selecao()
            return
        rotulo = rotulo.strip()
        self._snapshot()
        estado = self._historico[-1]
        try:
            for i, (o, d) in enumerate(pares, 1):
                texto = (formatar_nome_numerado(rotulo, i) if "#" in rotulo else rotulo)
                self.rede.criar_fusao(o[0], o[1], o[2], d[0], d[1], d[2], texto)
        except ValueError as erro:
            # tudo ou nada: volta como estava
            self.rede = Rede.from_dict(json.loads(estado))
            self._historico.pop()
            messagebox.showerror("Não foi possível fundir em lote", str(erro))
            self._limpar_selecao()
            return
        self._marcar_alterado()
        self._limpar_selecao()
        self.status.config(text="%d fusões criadas de uma vez (%s ... %s). Ctrl+Z desfaz todas."
                           % (len(pares), self.rede.rotulo_porta(*pares[0][0]),
                              self.rede.rotulo_porta(*pares[-1][0])))

    def _sobre_porta(self):
        """O item embaixo do mouse e uma porta?"""
        return any(tag.startswith("porta:") for tag in self.canvas.gettags("current"))

    def _cursor_canvas(self):
        """Mao na porta (clicar pra fundir), cruz de mover no resto do
        equipamento, seta comum no vazio."""
        tags = self.canvas.gettags("current")
        if any(t.startswith("porta:") for t in tags):
            cursor = "hand2"
        elif any(t.startswith("eq:") for t in tags):
            cursor = "fleur"
        else:
            cursor = ""
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def _mundo(self, evento):
        """Coordenada do diagrama sob o mouse."""
        minx, miny = self._origem_arraste or (self.cena.minx, self.cena.miny)
        return (self.canvas.canvasx(evento.x) / self.escala + minx,
                self.canvas.canvasy(evento.y) / self.escala + miny)

    def _titulo_press(self, evento, eq_id):
        eq = self.rede.equipamentos.get(eq_id)
        if eq is None or self._sobre_porta():
            return
        self._origem_arraste = (self.cena.minx, self.cena.miny)
        mx, my = self._mundo(evento)
        self._arraste_eq = (eq_id, mx - eq.pos_x, my - eq.pos_y, eq.pos_x, eq.pos_y)
        self.canvas.configure(cursor="fleur")
        return "break"

    def _titulo_motion(self, evento):
        if self._arraste_eq is None:
            return
        eq_id, offx, offy, _, _ = self._arraste_eq
        mx, my = self._mundo(evento)
        self.rede.definir_posicao(eq_id, mx - offx, my - offy)
        if not self._redesenho_pendente:
            # redesenha no maximo ~60 vezes por segundo, nao a cada pixel
            self._redesenho_pendente = True
            self.after(16, self._redesenhar_arraste)
        return "break"

    def _redesenhar_arraste(self):
        self._redesenho_pendente = False
        if self._origem_arraste is None:
            return
        self.cena = montar_cena(self.rede, self.porta_selecionada, destaque=self.destaque,
                                selecao_lote=self.selecao_lote, potencias=self._potencias(),
                                legenda_no_desenho=False)
        # durante o arraste a origem fica parada: senao a vista pularia
        # quando o equipamento passasse da borda do diagrama
        self.cena.minx, self.cena.miny = self._origem_arraste
        self._desenhar_canvas()

    def _titulo_release(self, _evento=None):
        if self._arraste_eq is None:
            return
        eq_id, _, _, x_antes, y_antes = self._arraste_eq
        self._arraste_eq = None
        eq = self.rede.equipamentos.get(eq_id)
        if eq is not None:
            # encaixa numa grade de 10 pra alinhar facil
            eq.pos_x = round(eq.pos_x / 10.0) * 10.0
            eq.pos_y = round(eq.pos_y / 10.0) * 10.0
            moveu = (eq.pos_x, eq.pos_y) != (x_antes, y_antes)
        else:
            moveu = False
        if moveu:
            # guarda o estado de antes do arraste pro Ctrl+Z
            eq.pos_x, eq.pos_y, novo = x_antes, y_antes, (eq.pos_x, eq.pos_y)
            self._snapshot()
            eq.pos_x, eq.pos_y = novo
            self._marcar_alterado()
        # redesenha mantendo a vista no mesmo lugar
        vx = self.canvas.canvasx(0) / self.escala + self._origem_arraste[0]
        vy = self.canvas.canvasy(0) / self.escala + self._origem_arraste[1]
        self._origem_arraste = None
        self.atualizar_tudo()
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        self.canvas.xview_moveto(max(0.0, (vx - self.cena.minx) * self.escala / total_x))
        self.canvas.yview_moveto(max(0.0, (vy - self.cena.miny) * self.escala / total_y))
        if moveu:
            self._selecionar_equipamento(eq_id)
        self._cursor_canvas()
        return "break"

    def _fundo_press(self, evento):
        self.canvas.scan_mark(evento.x, evento.y)

    def _fundo_motion(self, evento):
        if self._arraste_eq is not None:
            self._titulo_motion(evento)          # arrastando um equipamento
            return
        self.canvas.scan_dragto(evento.x, evento.y, gain=1)

    def _fundo_release(self, _evento=None):
        if self._arraste_eq is not None:
            self._titulo_release()


# ============================================================================
#  AUTOTESTE (verifica o programa inteiro sem abrir janela)
# ============================================================================

def autoteste(caminho_saida=None):
    """Modo de verificacao: monta a rede de exemplo, exercita as funcoes e
    gera os arquivos, escrevendo um relatorio do que funcionou.

        WaspFiber.exe --autoteste
    """
    import tempfile
    destino = caminho_saida or os.path.join(tempfile.gettempdir(), "waspfiber_autoteste.txt")
    linhas = []
    ok = True
    try:
        rede = rede_exemplo()
        linhas.append("rede de exemplo: %d equipamentos, %d fusões"
                      % (len(rede.equipamentos), len(rede.fusoes)))
        cena = montar_cena(rede)
        linhas.append("diagrama: %d primitivas, %d portas, área %.0fx%.0f"
                      % (len(cena.itens), len(cena.portas), cena.largura, cena.altura))
        pasta = tempfile.mkdtemp(prefix="waspfiber_teste_")
        # (nome, funcao, tamanho minimo aceitavel) - a rede de exemplo nao tem
        # nenhuma pendencia, entao esse CSV sai so com o cabecalho mesmo
        alvos = [
            ("diagrama.pdf", lambda p: escrever_pdf([pagina_do_diagrama(cena)], p), 2000),
            ("diagrama.svg", lambda p: exportar_svg(cena, p), 2000),
            ("relatorio.pdf", lambda p: exportar_relatorio_pdf(rede, cena, p), 5000),
            ("portas.csv", lambda p: exportar_relatorio_csv(rede, p), 1000),
            ("pendencias.csv", lambda p: exportar_pendencias_csv(rede, p), 25),
            ("capacidade.csv", lambda p: exportar_capacidade_csv(rede, p), 100),
            ("rede.wasp.json", lambda p: rede.salvar(p), 1000),
        ]
        for nome, funcao, minimo in alvos:
            caminho = os.path.join(pasta, nome)
            funcao(caminho)
            tamanho = os.path.getsize(caminho)
            linhas.append("%s: %d bytes %s"
                          % (nome, tamanho, "ok" if tamanho >= minimo else "SUSPEITO"))
            ok = ok and tamanho >= minimo
        recarregada = Rede.carregar(os.path.join(pasta, "rede.wasp.json"))
        linhas.append("reabrir json: %d equipamentos, %d fusões"
                      % (len(recarregada.equipamentos), len(recarregada.fusoes)))

        # rastreio: da porta 5 da placa GPON o sinal passa pelo splitter 1x8
        arvore = rastrear_caminho(rede, ("OLT-01", "OLT-01-PLACA-01", 5), 5.0)
        pontas = pontas_finais(arvore)
        destacadas = fusoes_do_rastreio(arvore)
        linhas.append("rastreio: %s, %s no caminho, pior perda %.2f dB"
                      % (quantos(len(pontas), "ponta"), quantos(len(destacadas), "fusão", "fusões"),
                         max((p["perda_acum"] for p in pontas), default=0.0)))
        ok = ok and len(pontas) >= 2 and len(destacadas) >= 3

        # busca
        achados_cliente = buscar(rede, "cliente a")
        achados_eq = buscar(rede, "centro")
        linhas.append("busca: 'cliente a' -> %d achado(s); 'centro' -> %d achado(s)"
                      % (len(achados_cliente), len(achados_eq)))
        ok = ok and achados_cliente and achados_eq

        # duplicar e criar em lote
        copia = rede.duplicar_equipamento("OLT-01")
        em_lote = rede.criar_em_lote("TESTE-##", TIPO_DIO, 3, 1, 12)
        linhas.append("duplicar: '%s' com %d módulo(s) | lote: %s"
                      % (copia.nome, len(copia.modulos),
                         ", ".join(e.nome for e in em_lote)))
        ok = ok and len(copia.modulos) == 2 and len(em_lote) == 3

        # organizar layout (nao pode deixar caixas sobrepostas)
        rede.organizar_layout()
        caixas = sorted(rede.equipamentos.values(), key=lambda e: (e.pos_x, e.pos_y))
        sobreposicao = False
        for i, a in enumerate(caixas):
            for b in caixas[i + 1:]:
                if a.pos_x != b.pos_x:
                    continue
                alt_a = layout_equipamento(a)["altura"]
                if b.pos_y < a.pos_y + alt_a and a.pos_y < b.pos_y + layout_equipamento(b)["altura"]:
                    sobreposicao = True
        linhas.append("organizar layout: %d caixas, sobreposição=%s"
                      % (len(caixas), sobreposicao))
        ok = ok and not sobreposicao

        # pendencias (a copia da OLT nasce sem fusao nenhuma: tem que aparecer)
        # a rede de exemplo nasce limpa: so depois da copia e do lote (acima)
        # e que aparecem equipamentos sem nenhuma fusao
        lista = pendencias(rede)
        tipos = sorted(set(p["tipo"] for p in lista))
        linhas.append("pendências: %d item(ns) - %s" % (len(lista), ", ".join(tipos)))
        ok = ok and any(p["tipo"] == "Sem conexão" for p in lista)
        livres = sum(c["livres"] for c in resumo_capacidade(rede))
        linhas.append("capacidade: %d porta(s) livre(s) na rede de teste" % livres)

        # autosave: gravar, ler de volta e limpar
        salvo = gravar_autosave(rede, "teste")
        lida, info = ler_autosave()
        linhas.append("autosave: gravou=%s releu=%s (%s)"
                      % (salvo, lida is not None and len(lida.fusoes) == len(rede.fusoes),
                         (info or {}).get("quando", "-")))
        ok = ok and salvo and lida is not None
        apagar_autosave()

        linhas.append("tkinter disponível: %s" % (tk.TkVersion,))
        linhas.append("RESULTADO: %s" % ("TUDO OK" if ok else "FALHOU"))
        linhas.append("arquivos de teste em: %s" % pasta)
    except Exception:
        import traceback
        linhas.append("ERRO:\n" + traceback.format_exc())
        ok = False
    texto = "\n".join(linhas) + "\n"
    with open(destino, "w", encoding="utf-8") as fp:
        fp.write(texto)
    try:
        print(texto)
    except Exception:
        pass          # pythonw.exe nao tem console: o arquivo ja tem o resultado
    return ok


def main():
    if "--autoteste" in sys.argv:
        indice = sys.argv.index("--autoteste")
        saida = sys.argv[indice + 1] if len(sys.argv) > indice + 1 else None
        sys.exit(0 if autoteste(saida) else 1)
    ligar_dpi_do_windows()
    aplicar_tema(tema_preferido())
    unica = instancia_unica()          # B1.9: outra janela aberta? cada uma com a sua recuperacao
    app = App()
    instalar_avisos_de_erro(app)       # B1.9: erros vao pro erros.log
    if not unica:
        app.after(600, lambda: messagebox.showinfo(
            APP_NOME, "O WaspFiber já está aberto em outra janela.\n\nEsta também funciona; "
            "só não abra o mesmo diagrama nas duas ao mesmo tempo.", parent=app))
    app.mainloop()


if __name__ == "__main__":
    main()
