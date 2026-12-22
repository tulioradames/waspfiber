# -*- coding: utf-8 -*-
"""Nucleo do WaspFiber sem interface (B1.13 / W1.0).

Modelo da rede (equipamentos, modulos, portas, fusoes), busca, pendencias,
rastreio com perda em dB, o desenho do diagrama (Cena / montar_cena) e as
exportacoes SVG, PDF e CSV. Nao usa tkinter: o mesmo codigo roda no programa
de Windows (waspfiber.py importa tudo daqui) e na versao web, dentro do
navegador (Pyodide).

So biblioteca padrao.
"""


import json
import os
import re
import sys
import textwrap
import time
import unicodedata
from collections import namedtuple

import waspfiber_local as mapa   # localizacao do diagrama (B0.34)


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
        titulo = espacado(APP_NOME.upper())
        subtitulo = "DIAGRAMA DE FUSÕES   ·   " + VERSAO
        local = getattr(rede, "local", None)
        linha_local = ""
        if mapa.local_preenchido(local):
            linha_local = mapa.resumo_local(local)
            if local.get("endereco"):
                linha_local += "   ·   " + local["endereco"]
            linha_local = linha_local.upper()
        conta = lambda cond: len([e for e in rede.equipamentos.values() if cond(e)])
        usadas = sum(rede.ocupacao(e)[0] for e in rede.equipamentos.values() if not e.is_cabo())
        total = sum(rede.ocupacao(e)[1] for e in rede.equipamentos.values() if not e.is_cabo())
        resumo = ("%d CABO   ·   %d DIO   ·   %d ACOMODADOR   ·   %d ATIVO   ·   %d FUSÕES"
                  "   ·   %d/%d PORTAS"
                  % (conta(lambda e: e.is_cabo()), conta(lambda e: e.is_dio()),
                     conta(lambda e: e.tipo == TIPO_ACOMODADOR),
                     conta(lambda e: e.tipo in TIPOS_ATIVOS), len(rede.fusoes), usadas, total))
        # legenda (sinal e polimento) numa linha so, medida na hora de desenhar
        partes = []
        if potencias and potencias["fontes"]:
            partes += [("SINAL (dBm)", None), ("OK", t["uso"]),
                       ("< -25 ALERTA", t["ui_aviso"]), ("< -28 CRÍTICO", t["ui_erro"]), ("|", None)]
        partes += [("POLIMENTO", None), ("APC", t["apc"]), ("UPC", t["upc"])]
        com_fluxo = legenda_no_desenho        # B0.56: na tela a legenda e um painel fixo
        # W1.0: em diagrama estreito (CTO/CEO com poucos equipamentos) o resumo
        # e a legenda, presos a direita, caiam em cima do titulo: se nao couberem
        # lado a lado, descem para linhas proprias embaixo do titulo
        larg = lambda txt, tam, neg=False: largura_texto(txt, tam, neg) * FOLGA_TELA
        esquerda = max(larg(titulo, 14.0, True), larg(subtitulo, 6.8), larg(linha_local, 6.8))
        larg_fluxo = largura_fluxo(partes, 6.4) * FOLGA_TELA
        direita = max(larg(resumo, 6.8), larg_fluxo if com_fluxo else 0)
        empilhar = esquerda + 40 + direita > (cena.maxx - cena.minx) - 80
        extra = (16 + (15 if com_fluxo else 0)) if empilhar else 0
        topo = cena.miny - ALT_CABECALHO - extra
        x0 = cena.minx + 40
        cena.texto(x0, topo + 20, titulo, 14.0, t["cabecalho_cor"], "w", True)
        cena.texto(x0, topo + 40, subtitulo, 6.8, t["tipo_cor"], "w")
        if linha_local:
            cena.texto(x0, topo + 55, linha_local, 6.8, t["cabecalho_cor"], "w")
        if empilhar:
            y = topo + (71 if linha_local else 56)
            cena.texto(x0, y, resumo, 6.8, t["tipo_cor"], "w")
            if com_fluxo:
                # a legenda e alinhada a direita: a ancora fica na largura dela (medida do PDF/SVG)
                cena.fluxo(x0 + largura_fluxo(partes, 6.4), y + 15, partes, 6.4, t["tipo_cor"])
            precisa = x0 + max(esquerda, direita) + 40
        else:
            cena.texto(cena.maxx - 40, topo + 30, resumo, 6.8, t["tipo_cor"], "e")
            if com_fluxo:
                cena.fluxo(cena.maxx - 40, topo + 47, partes, 6.4, t["tipo_cor"])
            precisa = x0 + esquerda + 40
        cena.calcular_limites()
        # o texto conta so pelo ponto de ancora: o fundo alarga pra caber a linha mais comprida
        cena.maxx = max(cena.maxx, precisa)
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


def largura_fluxo(partes, tam, medir=_medida_padrao):
    """Largura de uma legenda em linha ('fluxo'), do mesmo jeito que expandir_itens a monta."""
    _, alt = medir("Hg", tam, False)
    q = alt * 0.62
    total = 0.0
    for texto, quadrado in partes:
        if texto == "|":
            total += alt * 1.4
            continue
        total += medir(texto, tam, False)[0] + (q * 1.6 if quadrado else 0.0) + alt * 1.1
    return max(0.0, total - alt * 1.1)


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


def misturar(cor_a, cor_b, fracao):
    """Mistura duas cores '#rrggbb' (fracao=0 -> a, 1 -> b)."""
    a = [int(cor_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(cor_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * fracao) for x, y in zip(a, b))
