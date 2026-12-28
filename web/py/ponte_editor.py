# -*- coding: utf-8 -*-
"""Acoes da ponte usadas pelo editor de diagrama da versao web (W1.0).

O diagrama aberto fica aqui, no Python do navegador (como no programa de
Windows): a tela manda a acao, o nucleo altera a rede com as mesmas regras do
Windows e devolve o desenho (cena) pronto. Desfazer/refazer guardam o
to_dict() da rede, igual ao Windows (ate 60 passos).
"""

import base64
import json
import os
import tempfile

import waspfiber_nucleo as N
import waspfiber_local as L
from ponte import acao, ErroPonte

MAX_HISTORICO = 60


class Editor:
    def __init__(self):
        self.rede = N.Rede()
        self.historico = []
        self.refazer = []
        self.salvo = None              # assinatura da rede como esta no servidor
        self.sel = None                # porta escolhida (eq, mod, num)
        self.lote = []                 # portas marcadas com Shift
        self.destaque = set()          # fusoes do rastreio destacado
        self.arvore = None             # arvore do rastreio destacado (pulso)
        self.mostrar_potencia = True
        self.ligados = {}              # did -> conteudo dos locais ligados por cabo
        self.did = None

    def assinatura(self):
        return _assinar(self.rede.to_dict())

    @property
    def alterado(self):
        return self.salvo is None or self.assinatura() != self.salvo

    def snapshot(self):
        self.guardar_passo(json.dumps(self.rede.to_dict()))

    def guardar_passo(self, antes):
        self.historico.append(antes)
        del self.historico[:-MAX_HISTORICO]
        self.refazer = []

    def limpar_selecao(self):
        self.sel = None
        self.lote = []


ED = Editor()


def _chave(k):
    """[eq, mod, num] (ou "eq|mod|num") -> tupla que o nucleo usa."""
    if isinstance(k, str):
        eq, mod, num = k.split("|")
        return (eq, mod or None, int(num))
    if not isinstance(k, (list, tuple)) or len(k) != 3:
        raise ErroPonte("Porta inválida.")
    return (k[0], k[1] or None, int(k[2]))


def _k(chave):
    return "%s|%s|%d" % (chave[0], chave[1] or "", chave[2])


def _eq(eq_id):
    eq = ED.rede.equipamentos.get(eq_id)
    if eq is None:
        raise ErroPonte("Este equipamento não existe mais no diagrama.")
    return eq


def _rede_para_sinal():
    """A rede deste diagrama junto com os locais ligados por cabo (o sinal e o
    rastreio atravessam). Os conteudos dos outros locais vem da tela."""
    if not ED.did or not any(e.enlace for e in ED.rede.equipamentos.values()):
        return ED.rede
    comp, _ = N.montar_rede_composta(ED.rede.to_dict(), ED.did, lambda did: ED.ligados.get(did))
    return comp


def _potencias():
    if not ED.mostrar_potencia:
        return None
    calc = N.calcular_potencias(_rede_para_sinal())
    if not calc["fontes"]:
        return None
    return {"portas": {k: v for k, v in calc["portas"].items() if "::" not in k[0]},
            "fusoes": {k: v for k, v in calc["fusoes"].items() if "::" not in k},
            "fontes": calc["fontes"]}


def _sel_dict():
    if not ED.sel:
        return None
    return {"eq_id": ED.sel[0], "modulo_id": ED.sel[1], "porta_num": ED.sel[2]}


def _eqs():
    saida = []
    for eq in sorted(ED.rede.equipamentos.values(), key=lambda e: e.ordem):
        usadas, total = ED.rede.ocupacao(eq)
        saida.append({"id": eq.id, "nome": eq.nome, "tipo": eq.tipo, "usadas": usadas,
                      "total": total, "tem_lados": eq.tem_lados(), "cabo": eq.is_cabo(),
                      "dio": eq.is_dio(), "ativo": eq.tipo in N.TIPOS_ATIVOS,
                      "num_portas": eq.num_portas, "orientacao": eq.orientacao,
                      "enlace": eq.enlace or None,
                      "modulos": len(eq.modulos)})
    return saida


def _estado(com_cena=True):
    rede = ED.rede
    pot = _potencias()
    r = {"alterado": ED.alterado, "desfazer": len(ED.historico), "refazer": len(ED.refazer),
         "local": rede.local, "eqs": _eqs(), "sel": _k(ED.sel) if ED.sel else None,
         "lote": [_k(c) for c in ED.lote], "destaque": sorted(ED.destaque),
         "potencia": ED.mostrar_potencia, "com_sinal": bool(pot and pot.get("fontes"))}
    if ED.sel:
        r["sel_nome"] = rede.nome_porta(*ED.sel)
    if ED.lote:
        r["lote_texto"] = "%d portas marcadas (%s a %s)" % (
            len(ED.lote), rede.rotulo_porta(*ED.lote[0]), rede.rotulo_porta(*ED.lote[-1]))
    ocup = [rede.ocupacao(e) for e in rede.equipamentos.values() if not e.is_cabo()]
    r["resumo"] = "%s   ·   %s   ·   %d/%d portas em uso" % (
        N.quantos(len(rede.equipamentos), "equipamento"),
        N.quantos(len(rede.fusoes), "fusão", "fusões"),
        sum(o[0] for o in ocup), sum(o[1] for o in ocup))
    if com_cena:
        r["cena"] = _cena(pot)
    return r


def _cena(pot):
    rede = ED.rede
    if not rede.equipamentos:
        return None
    cena = N.montar_cena(rede, _sel_dict(), destaque=ED.destaque, selecao_lote=ED.lote,
                         potencias=pot, legenda_no_desenho=False)
    portas = {}
    for chave, p in cena.portas.items():
        fus = rede.fusoes_na_porta(*chave)
        portas[_k(chave)] = {"x": p["x"], "y": p["y"], "f": [f.id for f in fus]}
    fusoes = {}
    for f in rede.fusoes.values():
        a, b = f.pontas()
        if a not in cena.portas or b not in cena.portas:
            continue
        valor = (pot or {}).get("fusoes", {}).get(f.id) if pot else None
        fusoes[f.id] = {"a": _k(a), "b": _k(b),
                        "txt": "%s  ↔  %s%s%s" % (rede.nome_porta(*a), rede.nome_porta(*b),
                                                  ("   [%s]" % f.rotulo) if f.rotulo else "",
                                                  ("   ·   %s" % N.formatar_dbm(valor))
                                                  if valor is not None else "")}
    pulso = None
    if ED.arvore and ED.destaque:
        pulso = [[list(p) for p in pts] for pts in
                 N.trajetos_do_pulso(ED.arvore, cena.portas, getattr(cena, "caminhos", {}))]
    return {"itens": cena.itens, "minx": cena.minx, "miny": cena.miny,
            "largura": cena.largura, "altura": cena.altura, "portas": portas,
            "fusoes": fusoes, "titulos": cena.titulos, "pulso": pulso,
            "caixas": {e.id: [e.pos_x, e.pos_y, N.layout_equipamento(e)["largura"],
                              N.layout_equipamento(e)["altura"]]
                       for e in rede.equipamentos.values()}}


# ---------------------------------------------------------------- abrir / salvar
@acao
def ed_constantes():
    """Listas de tipos pros formularios (as mesmas do Windows)."""
    return {"todos_tipos": list(N.TODOS_TIPOS), "tipos_ativos": list(N.TIPOS_ATIVOS),
            "tipos_com_lados": list(N.TIPOS_COM_LADOS),
            "placas_olt": {k: v for k, v in N.TIPOS_PLACA_OLT.items()},
            "splitters": list(N.TIPOS_SPLITTER),
            "splitters_info": {k: {"saidas": v, "pct": N.PERCENTUAIS_SPLITTER.get(k),
                                   "perda": N.PERDA_SPLITTER_DESBAL_DB.get(k)}
                               for k, v in N.TIPOS_SPLITTER.items()},
            "grupos_ativo": dict(N.TIPOS_GRUPO_ATIVO),
            "max_splitters": N.MAX_SPLITTERS_POR_ACOMODADOR,
            "fibras_por_tubo": N.FIBRAS_POR_TUBO_PADRAO,
            "max_composta": N.MAX_DIAGRAMAS_COMPOSTA,
            "perda_cabo_km": N.PERDA_CABO_DB_KM, "perda_fusao": N.PERDA_FUSAO_DB,
            "perda_splitter": dict(N.PERDA_SPLITTER_DB),
            "perda_desbal": {k: list(v) for k, v in N.PERDA_SPLITTER_DESBAL_DB.items()},
            "tipo_dio": N.TIPO_DIO, "tipo_cabo": N.TIPO_CABO,
            "tipo_acomodador": N.TIPO_ACOMODADOR, "versao_nucleo": N.VERSAO}


@acao
def ed_abrir(conteudo, did=None, alterado=False):
    """Carrega o conteudo de um diagrama (do servidor ou da recuperacao)."""
    try:
        rede = N.Rede.from_dict(conteudo)
    except Exception:
        raise ErroPonte("O diagrama no servidor está com defeito e não pôde ser aberto.")
    global ED
    ED = Editor()
    ED.rede = rede
    ED.did = did
    ED.salvo = None if alterado else ED.assinatura()
    return _estado()


@acao
def ed_estado():
    return _estado()


@acao
def ed_conteudo(did=None):
    """did: o diagrama que a tela acha que esta aberto. Se nao for o daqui, recusa:
    salvar gravaria um diagrama por cima de outro."""
    if did is not None and did != ED.did:
        raise ErroPonte("Este diagrama não está mais aberto nesta tela. Abra de novo.")
    return ED.rede.to_dict()


def _canonico(v):
    """O JSON do navegador escreve 100.0 como 100: a assinatura trata os dois igual."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _canonico(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_canonico(x) for x in v]
    return v


def _assinar(conteudo):
    return json.dumps(_canonico(conteudo), sort_keys=True, ensure_ascii=False)


@acao
def ed_marcar_salvo(conteudo=None, did=None):
    """Depois de salvar: o que foi enviado passa a ser o 'salvo'. Se a pessoa
    mexeu durante o envio, continua alterado."""
    if did is not None and did != ED.did:
        raise ErroPonte("Este diagrama não está mais aberto nesta tela.")
    if conteudo is not None:
        ED.salvo = _assinar(conteudo)
    else:
        ED.salvo = ED.assinatura()
    return {"alterado": ED.alterado}


@acao
def ed_definir_ligados(ligados):
    ED.ligados = dict(ligados or {})
    return _estado()


@acao
def ed_enlaces():
    """Ids dos diagramas ligados a este por cabo (a tela carrega e manda)."""
    return sorted({e.enlace["diagrama"] for e in ED.rede.equipamentos.values()
                   if e.enlace and e.enlace.get("diagrama")})


# ---------------------------------------------------------------- desfazer
@acao
def ed_desfazer():
    if not ED.historico:
        return dict(_estado(), aviso="Nada para desfazer.")
    ED.refazer.append(json.dumps(ED.rede.to_dict()))
    ED.rede = N.Rede.from_dict(json.loads(ED.historico.pop()))
    ED.limpar_selecao()
    ED.destaque, ED.arvore = set(), None
    return dict(_estado(), aviso="Desfeito. (%s)" % N.quantos(
        len(ED.historico), "passo restante", "passos restantes"))


@acao
def ed_refazer():
    if not ED.refazer:
        return dict(_estado(), aviso="Nada para refazer.")
    ED.historico.append(json.dumps(ED.rede.to_dict()))
    ED.rede = N.Rede.from_dict(json.loads(ED.refazer.pop()))
    ED.limpar_selecao()
    ED.destaque, ED.arvore = set(), None
    return _estado()


# ---------------------------------------------------------------- alteracoes
def _alterar(funcao, aviso=None):
    """Roda funcao() com um passo de desfazer. Erro de regra (ValueError):
    nada muda e a mensagem vai pra pessoa."""
    antes = json.dumps(ED.rede.to_dict())
    try:
        r = funcao()
    except Exception as erro:          # qualquer erro: nada fica pela metade
        ED.rede = N.Rede.from_dict(json.loads(antes))
        if isinstance(erro, ValueError):
            raise ErroPonte(str(erro))
        raise
    if json.dumps(ED.rede.to_dict()) != antes:     # nada mudou: o desfazer/refazer fica como estava
        ED.guardar_passo(antes)
    est = _estado()
    if isinstance(r, dict):
        est.update(r)
    if aviso:
        est["aviso"] = aviso if isinstance(aviso, str) else aviso(r)
    return est


@acao
def ed_nome_repetido(nome, menos=None):
    """Outro equipamento ja tem esse nome? Devolve {nome, id} ou None."""
    alvo = (nome or "").strip().lower()
    for e in ED.rede.equipamentos.values():
        if e.id != menos and (e.nome or "").strip().lower() == alvo:
            return {"nome": e.nome, "id": e.id}
    return None


@acao
def ed_sugestoes(tipo=None, eq_id=None):
    nomes = [e.nome for e in ED.rede.equipamentos.values()]
    r = {"tipos": ED.rede.tipos_permitidos(), "nomes": nomes}
    if eq_id and eq_id in ED.rede.equipamentos:
        r["copia"] = N.proximo_nome(ED.rede.equipamentos[eq_id].nome, nomes)
    return r


@acao
def ed_previa_lote(nome_base, quantidade, inicio):
    try:
        qtd, ini = int(quantidade), int(inicio)
    except (TypeError, ValueError):
        return "Preencha quantidade e início com números."
    nomes = [N.formatar_nome_numerado(nome_base, ini + i) for i in range(min(max(qtd, 0), 3))]
    texto = ", ".join(nomes)
    if qtd > 3:
        texto += ", ...  até  " + N.formatar_nome_numerado(nome_base, ini + qtd - 1)
    return "Vai criar %d: %s" % (qtd, texto)


@acao
def ed_novo_equipamento(nome, tipo, qtd=0, fibras_por_tubo=None, splitter="1x8"):
    def f():
        eq = ED.rede.add_equipamento(nome, tipo, int(qtd or 0) if tipo in N.TIPOS_COM_LADOS else 0,
                                     fibras_por_tubo=fibras_por_tubo)
        if tipo == N.TIPO_ACOMODADOR:
            for _ in range(int(qtd or 0)):
                eq.add_splitter(splitter or "1x8")
        return {"novo": eq.id}
    return _alterar(f)


@acao
def ed_criar_lote(nome_base, tipo, quantidade, inicio=1, num_portas=0, tipo_modulo=None,
                  qtd_modulos=0):
    def f():
        criados = ED.rede.criar_em_lote(nome_base, tipo, int(quantidade), int(inicio),
                                        int(num_portas or 0), tipo_modulo or None,
                                        int(qtd_modulos or 0))
        return {"criados": [e.id for e in criados],
                "msg": "%s: %s ... %s" % (N.quantos(len(criados), "equipamento criado",
                                                    "equipamentos criados"),
                                          criados[0].nome, criados[-1].nome)}
    est = _alterar(f)
    est["aviso"] = est.pop("msg", None)
    return est


@acao
def ed_duplicar(eq_id, nome):
    eq = _eq(eq_id)

    def f():
        copia = ED.rede.duplicar_equipamento(eq_id, nome)
        return {"novo": copia.id, "msg": "'%s' duplicado como '%s' (%s, sem fusões)."
                % (eq.nome, copia.nome, N.quantos(len(copia.modulos), "módulo", "módulos"))}
    est = _alterar(f)
    est["aviso"] = est.pop("msg", None)
    return est


@acao
def ed_info_equipamento(eq_id):
    eq = _eq(eq_id)
    return {"id": eq.id, "nome": eq.nome, "tipo": eq.tipo, "tem_lados": eq.tem_lados(),
            "cabo": eq.is_cabo(), "dio": eq.is_dio(), "num_portas": eq.num_portas,
            "modulos": len(eq.modulos), "portas": eq.total_portas()}


@acao
def ed_editar_equipamento(eq_id, nome=None, novo_id=None, num_portas=None, conector=None):
    def f():
        if novo_id and novo_id != eq_id:
            if "|" in novo_id or "::" in novo_id or len(novo_id) > 80:
                raise ValueError("O ID não pode ter | nem :: (e no máximo 80 letras).")
            if _eq(eq_id).enlace:
                raise ValueError("Este cabo está ligado a outro local, que o conhece pelo ID. "
                                 "Desligue o cabo antes de mudar o ID.")
        ED.rede.editar_equipamento(eq_id, nome or None, novo_id or None,
                                   int(num_portas) if num_portas not in (None, "") else None)
        alvo = novo_id or eq_id
        if conector and "/" in conector:
            ED.rede.definir_conector_em_lote(alvo, "F", *conector.split("/"))
        return {"novo": alvo}
    return _alterar(f)


@acao
def ed_remover_equipamento(eq_id):
    _eq(eq_id)

    def f():
        ED.rede.remover_equipamento(eq_id)
        ED.limpar_selecao()
        ED.destaque, ED.arvore = set(), None
    return _alterar(f)


@acao
def ed_organizar():
    if not ED.rede.equipamentos:
        return _estado()
    movidos = []

    def f():
        movidos.append(ED.rede.organizar_layout())
    est = _alterar(f)
    est["aviso"] = "Layout organizado (%s). Ctrl+Z volta como estava." % N.quantos(
        movidos[0], "caixa movida", "caixas movidas")
    return est


@acao
def ed_girar(eq_id):
    eq = _eq(eq_id)
    if not (eq.is_dio() or eq.tipo in N.TIPOS_ATIVOS):
        raise ErroPonte("Só DIO, OLT, switch ou RB podem girar.")
    nova = []

    def f():
        nova.append(ED.rede.girar_dio(eq_id))
    est = _alterar(f)
    est["aviso"] = "%s agora está na %s. Se encostou em outra caixa, use Organizar." % (
        eq.nome, nova[0])
    return est


@acao
def ed_inverter(eq_id):
    _eq(eq_id)
    return _alterar(lambda: ED.rede.inverter_lado(eq_id))


@acao
def ed_mover(eq_id, x, y):
    """Fim do arraste: grade de 10 (como no Windows), um passo de desfazer."""
    eq = _eq(eq_id)
    nx, ny = round(float(x) / 10.0) * 10.0, round(float(y) / 10.0) * 10.0
    if (nx, ny) == (eq.pos_x, eq.pos_y):
        return _estado()
    return _alterar(lambda: ED.rede.definir_posicao(eq_id, nx, ny))


@acao
def ed_cena_arraste(eq_id, x, y):
    """Durante o arraste: so redesenha (sem desfazer nem grade)."""
    eq = _eq(eq_id)
    ax, ay = eq.pos_x, eq.pos_y
    eq.pos_x, eq.pos_y = float(x), float(y)
    try:
        return {"cena": _cena(_potencias())}
    finally:
        eq.pos_x, eq.pos_y = ax, ay


# ---------------------------------------------------------------- modulos
def _valores_modulo(eq):
    if eq.tipo == "OLT":
        return list(N.TIPOS_PLACA_OLT)
    if eq.tipo == N.TIPO_ACOMODADOR:
        return list(N.TIPOS_SPLITTER)
    return list(N.TIPOS_GRUPO_ATIVO)


@acao
def ed_detalhe(eq_id):
    """Modulos e portas do equipamento (a arvore da barra lateral)."""
    eq = _eq(eq_id)
    rede = ED.rede
    mods = []
    for mod in eq.modulos.values():
        portas = []
        for n in sorted(mod.portas):
            usadas = len(rede.fusoes_na_porta(eq.id, mod.id, n))
            limite = rede.limite_porta(eq.id, mod.id, n)
            if eq.is_cabo():
                texto = "Fibra %d  ·  %s" % (n, N.cor_fibra(n, eq.fibras_por_tubo)[0])
            else:
                texto = "Porta %s" % rede.rotulo_porta(eq.id, mod.id, n)
            portas.append({"k": _k((eq.id, mod.id, n)), "texto": texto, "usadas": usadas,
                           "limite": limite})
        usadas_mod = sum(1 for p in portas if p["usadas"])
        mods.append({"id": mod.id, "nome": mod.nome, "tipo": mod.tipo, "usadas": usadas_mod,
                     "total": mod.num_portas, "portas": portas,
                     "aberto": eq.tem_lados() and len(eq.modulos) == 2
                     and mod.id == N.LADO_PADRAO.get(eq.tipo)})
    return {"id": eq.id, "nome": eq.nome, "tipo": eq.tipo, "tem_lados": eq.tem_lados(),
            "cabo": eq.is_cabo(), "dio": eq.is_dio(), "ativo": eq.tipo in N.TIPOS_ATIVOS,
            "modulos": mods, "tipos_modulo": [] if eq.tem_lados() else _valores_modulo(eq)}


@acao
def ed_info_modulo(eq_id, mod_id):
    eq = _eq(eq_id)
    mod = eq.modulos.get(mod_id)
    if mod is None:
        raise ErroPonte("Este módulo não existe mais.")
    return {"nome": mod.nome, "tipo": mod.tipo, "num_portas": mod.num_portas,
            "valores": _valores_modulo(eq), "com_portas": eq.tipo in ("SWITCH", "RB")}


@acao
def ed_novo_modulo(eq_id, tipo, nome=None, qtd=0):
    eq = _eq(eq_id)
    if eq.tem_lados():
        raise ErroPonte("%s não tem módulos. Use Editar para mudar a quantidade de %s."
                        % (eq.tipo, "fibras" if eq.is_cabo() else "portas"))

    def f():
        if eq.tipo == "OLT":
            eq.add_placa(tipo, nome or None)
        elif eq.tipo == N.TIPO_ACOMODADOR:
            eq.add_splitter(tipo, nome or None)
        else:
            eq.add_grupamento(tipo, int(qtd or 0), nome or None)
    return _alterar(f)


@acao
def ed_editar_modulo(eq_id, mod_id, tipo=None, num_portas=None, nome=None, conector=None):
    _eq(eq_id)

    def f():
        ED.rede.editar_modulo(eq_id, mod_id, tipo or None,
                              int(num_portas) if num_portas not in (None, "") else None,
                              nome or None)
        if conector and "/" in conector:
            ED.rede.definir_conector_em_lote(eq_id, mod_id, *conector.split("/"))
    return _alterar(f)


@acao
def ed_remover_modulo(eq_id, mod_id):
    _eq(eq_id)

    def f():
        ED.rede.remover_modulo(eq_id, mod_id)
        ED.limpar_selecao()
        ED.destaque, ED.arvore = set(), None
    return _alterar(f)


# ---------------------------------------------------------------- portas e fusoes
@acao
def ed_clique_porta(porta, shift=False):
    """Clique numa porta do diagrama, com as mesmas regras do Windows.
    Devolve o estado e, se precisar perguntar algo, 'pedir':
      {"tipo": "cheia", "nomes"}   porta cheia: remover as fusoes?
      {"tipo": "rotulo", "de", "para"}   criar fusao: pedir o rotulo
      {"tipo": "lote", "pares", "de", "ate"}   fusao em lote: pedir o rotulo
    """
    chave = _chave(porta)
    rede = ED.rede
    if chave[0] not in rede.equipamentos:
        raise ErroPonte("Porta inválida.")
    if shift and ED.sel is not None:
        origem = ED.sel
        if origem[:2] != chave[:2]:
            ED.limpar_selecao()
            return ed_clique_porta(porta)
        eq = rede.equipamentos[chave[0]]
        a, b = sorted((origem[2], chave[2]))
        ED.lote = [(chave[0], chave[1], n) for n in sorted(eq.modulos[chave[1]].portas)
                   if a <= n <= b]
        ED.sel = ED.lote[0]
        est = _estado()
        est["dica"] = "%s   →   clique na PRIMEIRA porta de destino   ·   Esc cancela" % \
            est["lote_texto"]
        return est
    fusoes = rede.fusoes_na_porta(*chave)
    limite = rede.limite_porta(*chave)
    if ED.sel is None:
        if len(fusoes) >= limite:
            est = _estado(com_cena=False)
            est["pedir"] = {"tipo": "cheia", "porta": _k(chave), "nome": rede.nome_porta(*chave),
                            "nomes": ", ".join(rede.nome_porta(*f.outra_ponta(*chave))
                                               for f in fusoes)}
            return est
        ED.sel = chave
        est = _estado()
        est["dica"] = "%s   →   clique na porta de destino   ·   Esc cancela" % \
            rede.nome_porta(*chave)
        return est
    origem = ED.sel
    if ED.lote:
        if chave in ED.lote:
            ED.limpar_selecao()
            return _estado()
        pares = _plano_lote(chave)
        est = _estado(com_cena=False)
        est["pedir"] = {"tipo": "lote", "destino": _k(chave), "n": len(pares),
                        "de": rede.nome_porta(*pares[0][1]), "ate": rede.nome_porta(*pares[-1][1])}
        return est
    if origem == chave:
        ED.limpar_selecao()
        return _estado()
    est = _estado(com_cena=False)
    est["pedir"] = {"tipo": "rotulo", "de": _k(origem), "para": _k(chave),
                    "nome_de": rede.nome_porta(*origem), "nome_para": rede.nome_porta(*chave)}
    return est


def _plano_lote(destino):
    rede = ED.rede
    eq = rede.equipamentos[destino[0]]
    numeros = [n for n in sorted(eq.modulos[destino[1]].portas) if n >= destino[2]]
    if len(numeros) < len(ED.lote):
        raise ErroPonte("A partir de %s só existem %s; foram marcadas %d."
                        % (rede.nome_porta(*destino), N.quantos(len(numeros), "porta"),
                           len(ED.lote)))
    pares = [(o, (destino[0], destino[1], n)) for o, n in zip(ED.lote, numeros)]
    ocupadas = []
    for o, d in pares:
        if o == d or d in ED.lote:
            raise ErroPonte("O destino se sobrepõe às portas marcadas.")
        for ponta in (o, d):
            if len(rede.fusoes_na_porta(*ponta)) >= rede.limite_porta(*ponta):
                ocupadas.append(rede.nome_porta(*ponta))
    if ocupadas:
        raise ErroPonte("Já estão ocupadas:\n- " + "\n- ".join(ocupadas[:12])
                        + ("\n... e mais %d" % (len(ocupadas) - 12) if len(ocupadas) > 12 else ""))
    return pares


@acao
def ed_cancelar_selecao():
    ED.limpar_selecao()
    return _estado()


@acao
def ed_criar_fusao(de, para, rotulo=""):
    a, b = _chave(de), _chave(para)
    ED.limpar_selecao()
    return _alterar(lambda: ED.rede.criar_fusao(a[0], a[1], a[2], b[0], b[1], b[2],
                                                (rotulo or "").strip()))


@acao
def ed_fundir_lote(destino, rotulo=""):
    pares = _plano_lote(_chave(destino))
    rotulo = (rotulo or "").strip()
    ED.limpar_selecao()

    def f():
        for i, (o, d) in enumerate(pares, 1):
            texto = N.formatar_nome_numerado(rotulo, i) if "#" in rotulo else rotulo
            ED.rede.criar_fusao(o[0], o[1], o[2], d[0], d[1], d[2], texto)
    est = _alterar(f)
    est["aviso"] = "%d fusões criadas de uma vez (%s ... %s). Ctrl+Z desfaz todas." % (
        len(pares), ED.rede.rotulo_porta(*pares[0][0]), ED.rede.rotulo_porta(*pares[-1][0]))
    return est


@acao
def ed_remover_fusoes_porta(porta):
    chave = _chave(porta)
    fusoes = ED.rede.fusoes_na_porta(*chave)
    if not fusoes:
        return _estado()

    def f():
        for fu in fusoes:
            ED.rede.remover_fusao(fu.id)
        ED.destaque, ED.arvore = set(), None
    est = _alterar(f)
    est["aviso"] = "%s de %s. Ctrl+Z desfaz." % (
        N.quantos(len(fusoes), "fusão removida", "fusões removidas"), ED.rede.nome_porta(*chave))
    return est


@acao
def ed_remover_fusao(fusao_id):
    return _alterar(lambda: ED.rede.remover_fusao(fusao_id))


@acao
def ed_info_porta(porta):
    """Tudo do dialogo da porta: conector, potencia, fusoes e destinos possiveis."""
    chave = _chave(porta)
    rede = ED.rede
    eq = _eq(chave[0])
    info = {"k": _k(chave), "nome": rede.nome_porta(*chave), "cabo": eq.is_cabo(),
            "dio": eq.is_dio(), "ativo": eq.tipo in N.TIPOS_ATIVOS,
            "limite": rede.limite_porta(*chave)}
    if not eq.is_cabo():
        mod = eq.modulos["F" if eq.is_dio() else chave[1]]
        p = mod.portas[chave[2]]
        info.update(gbic=p.tipo_gbic, conector=p.conector or "SC", polimento=p.polimento or "UPC",
                    gbic_fixo=mod.gbic_fixo, simplex=N.SIMPLEX, duplex=N.DUPLEX)
    if eq.tipo in N.TIPOS_ATIVOS:
        info["potencia"] = rede.potencia_da_porta(*chave)
    info["fusoes"] = [{"id": f.id, "texto": "→  %s%s" % (
        rede.nome_porta(*f.outra_ponta(*chave)), ("  ·  %s" % f.rotulo) if f.rotulo else "")}
        for f in rede.fusoes_na_porta(*chave)]
    destinos = []
    for e in sorted(rede.equipamentos.values(), key=lambda e: e.nome):
        mods = []
        for m in e.modulos.values():
            portas = []
            for n in sorted(m.portas):
                usadas = len(rede.fusoes_na_porta(e.id, m.id, n))
                limite = rede.limite_porta(e.id, m.id, n)
                portas.append([_k((e.id, m.id, n)), "%s (%d/%d)%s" % (
                    rede.rotulo_porta(e.id, m.id, n), usadas, limite,
                    "  [cheia]" if usadas >= limite else "")])
            mods.append({"id": m.id, "nome": m.nome, "portas": portas})
        destinos.append({"id": e.id, "nome": "%s [%s]" % (e.nome, e.id), "modulos": mods})
    info["destinos"] = destinos
    return info


@acao
def ed_porta_tipo(porta, gbic):
    chave = _chave(porta)
    return _alterar(lambda: ED.rede.definir_tipo_porta(*chave, gbic))


@acao
def ed_porta_conector(porta, conector, polimento):
    chave = _chave(porta)
    return _alterar(lambda: ED.rede.definir_conector(*chave, conector, polimento))


def _ler_dbm(texto):
    texto = str(texto if texto is not None else "").strip().replace("\u2212", "-") \
        .replace(",", ".").replace("+", "").replace("dBm", "").replace("dbm", "").strip()
    if not texto:
        return None
    try:
        valor = float(texto)
    except ValueError:
        raise ErroPonte("Digite só o número em dBm, ex.: 5 ou -1,5.")
    if not -40.0 <= valor <= 30.0:
        raise ErroPonte("Potência fora da faixa (-40 a +30 dBm).")
    return valor


@acao
def ed_potencia_porta(porta, texto):
    chave = _chave(porta)
    eq = _eq(chave[0])
    if eq.tipo not in N.TIPOS_ATIVOS:
        raise ErroPonte("Escolha uma porta de OLT (clique na porta ou use o botão direito "
                        "em cima dela).")
    valor = _ler_dbm(texto)
    ED.limpar_selecao()
    if valor is not None:
        ED.mostrar_potencia = True
    est = _alterar(lambda: ED.rede.definir_potencia(*chave, valor))
    est["aviso"] = "%s: %s" % (ED.rede.nome_porta(*chave),
                               N.formatar_dbm(valor) if valor is not None else "sem potência")
    return est


@acao
def ed_potencia_olt(eq_id, texto):
    eq = _eq(eq_id)
    placas = [m for m in eq.modulos.values() if m.tipo.startswith("GPON")]
    if not placas:
        raise ErroPonte("Esta OLT não tem placa GPON.")
    valor = _ler_dbm(texto)
    if valor is not None:
        ED.mostrar_potencia = True

    def f():
        for placa in placas:
            ED.rede.definir_potencia_em_lote(eq_id, placa.id, valor)
    return _alterar(f)


@acao
def ed_placas_gpon(eq_id):
    eq = _eq(eq_id)
    return len([m for m in eq.modulos.values() if m.tipo.startswith("GPON")])


@acao
def ed_alternar_potencia():
    ED.mostrar_potencia = not ED.mostrar_potencia
    est = _estado()
    if ED.mostrar_potencia and not N.calcular_potencias(_rede_para_sinal())["fontes"]:
        est["aviso"] = ("Nenhuma porta de OLT tem potência: clique com o botão direito numa "
                        "porta da OLT > Potência de saída.")
    else:
        est["aviso"] = "Potência no diagrama: %s." % ("ligada" if ED.mostrar_potencia
                                                      else "desligada")
    return est


# ---------------------------------------------------------------- local e cabos
@acao
def ed_definir_local(local):
    atual = L.normalizar_local(ED.rede.local)
    novo = dict(atual)
    novo.update(local or {})
    novo = L.normalizar_local(novo)
    if novo == atual:
        return _estado()
    est = _alterar(lambda: ED.rede.definir_local(novo))
    est["aviso"] = "Localização do diagrama: %s" % (L.resumo_local(ED.rede.local) or "removida")
    return est


@acao
def ed_links_google():
    local = ED.rede.local or {}
    if local.get("lat") is None:
        return None
    return {"maps": L.link_google_maps(local["lat"], local["lon"]),
            "earth": L.link_google_earth(local["lat"], local["lon"])}


@acao
def ed_cabos_iguais(conteudo, num_portas):
    """Cabos do outro local com o mesmo numero de fibras e ainda sem ligacao."""
    outra = N.Rede.from_dict(conteudo)
    return [{"id": e.id, "nome": e.nome} for e in outra.equipamentos.values()
            if e.is_cabo() and e.num_portas == int(num_portas) and not e.enlace]


def _ponta_livre(rede, eq_id, preferida):
    usa = {lado: len([f for f in rede.fusoes.values()
                      if (f.eq_a == eq_id and f.modulo_a == lado) or
                      (f.eq_b == eq_id and f.modulo_b == lado)]) for lado in ("A", "B")}
    if usa["A"] == 0 and usa["B"] > 0:
        return "A"
    if usa["B"] == 0 and usa["A"] > 0:
        return "B"
    return preferida


@acao
def ed_preparar_ligacao(eq_id, conteudo_outro, did_outro, titulo_outro, cabo_la, pontos):
    """Liga o cabo deste diagrama a um cabo do outro local (B0.48). Devolve o
    conteudo novo do OUTRO local (a tela salva la primeiro) e o enlace que
    entra aqui (ed_aplicar_enlace, depois que o outro salvou)."""
    eq = _eq(eq_id)
    outra = N.Rede.from_dict(conteudo_outro)
    metros = N.distancia_rota(pontos)
    if not cabo_la or cabo_la not in outra.equipamentos:
        cabo_la = outra.add_equipamento(eq.nome, N.TIPO_CABO, eq.num_portas,
                                        fibras_por_tubo=eq.fibras_por_tubo).id
    cl = outra.equipamentos[cabo_la]
    saida_aqui = (eq.enlace or {}).get("saida") or _ponta_livre(ED.rede, eq.id, "B")
    saida_la = (cl.enlace or {}).get("saida") or _ponta_livre(outra, cabo_la, "A")
    titulo_aqui = ED.rede.local.get("nome") or ED.did
    cl.enlace = {"diagrama": ED.did, "cabo": eq.id, "titulo": titulo_aqui,
                 "saida": saida_la, "saida_outro": saida_aqui,
                 "rota": [list(p) for p in reversed(pontos)], "metros": metros}
    enlace = {"diagrama": did_outro, "cabo": cabo_la,
              "titulo": outra.local.get("nome") or titulo_outro, "saida": saida_aqui,
              "saida_outro": saida_la, "rota": [list(p) for p in pontos], "metros": metros}
    return {"conteudo_outro": outra.to_dict(), "enlace": enlace,
            "msg": "%s ligado a %s (%.0f m, perda %.2f dB)." % (
                eq.nome, enlace["titulo"], metros, N.perda_do_enlace(metros))}


@acao
def ed_aplicar_enlace(eq_id, enlace):
    eq = _eq(eq_id)

    def f():
        eq.enlace = enlace or None
    ED.ligados = {}
    _alterar(f)
    # o outro local ja foi gravado: desfazer so deste lado deixaria o cabo pela metade
    ED.historico, ED.refazer = [], []
    return _estado()


@acao
def ed_desligar_no_outro(conteudo_outro, cabo_la):
    """Tira a ligacao do lado de la (se ainda aponta pra este diagrama)."""
    outra = N.Rede.from_dict(conteudo_outro)
    cl = outra.equipamentos.get(cabo_la)
    if cl is not None and cl.enlace and cl.enlace.get("diagrama") == ED.did:
        cl.enlace = None
        return outra.to_dict()
    return None


@acao
def ed_local_de(conteudo):
    return L.normalizar_local((conteudo or {}).get("local"))


# ---------------------------------------------------------------- busca, rastreio, pendencias
@acao
def ed_buscar(termo, limite=200):
    achados = N.buscar(ED.rede, termo or "", limite=int(limite))
    for a in achados:
        if a.get("chave"):
            a["chave"] = _k(a["chave"])
        eq = ED.rede.equipamentos.get(a.get("eq_id"))
        a["eq_tipo"] = eq.tipo if eq else ""
    return achados


@acao
def ed_ir_para(eq_id=None, chave=None):
    """Seleciona a porta achada (anel no diagrama). Devolve o estado e o ponto."""
    if chave:
        ch = _chave(chave)
        if ch[0] in ED.rede.equipamentos:
            ED.sel, ED.lote = ch, []
            est = _estado()
            est["aviso"] = "Encontrado: %s" % ED.rede.nome_porta(*ch)
            return est
    if eq_id and eq_id in ED.rede.equipamentos:
        est = _estado(com_cena=False)
        est["aviso"] = "Encontrado: %s" % ED.rede.equipamentos[eq_id].nome
        return est
    return _estado(com_cena=False)


@acao
def ed_rastrear(porta, potencia=None):
    """Arvore do caminho a partir da porta (atravessa os locais ligados)."""
    chave = _chave(porta)
    rede = _rede_para_sinal()
    pot = rede.potencia_da_porta(*chave) if potencia is None else _ler_dbm(potencia)
    if potencia is None and pot is None:
        pot = 5.0
    arvore = N.rastrear_caminho(rede, chave, pot)
    pontas = sorted(N.pontas_finais(arvore), key=lambda n: -n["perda_acum"])
    return {"nome": rede.nome_porta(*chave), "potencia": pot, "arvore": arvore,
            "pontas": pontas, "pior": max((p["perda_acum"] for p in pontas), default=0.0),
            "texto": "\n".join(N.rastreio_em_texto(arvore, mostrar_potencia=pot is not None)),
            "fusoes": sorted(N.fusoes_do_rastreio(arvore)),
            "aviso": ("Cabo ligado a outro local: entra a metragem da rota (%.2f dB/km). Cabo só "
                      "deste local: sem metragem. Perdas usadas: fusão %.1f dB, splitter %s; "
                      "desbalanceado (S1/S2) %s." % (
                          N.PERDA_CABO_DB_KM, N.PERDA_FUSAO_DB,
                          ", ".join("%s=%.1f" % (k, v) for k, v in N.PERDA_SPLITTER_DB.items()),
                          ", ".join("%s=%.1f/%.1f" % (k.split(" ")[1], a, b)
                                    for k, (a, b) in N.PERDA_SPLITTER_DESBAL_DB.items())))}


@acao
def ed_destacar(porta, potencia=None):
    r = ed_rastrear(porta, potencia)
    ED.destaque = set(r["fusoes"])
    ED.arvore = r["arvore"]
    est = _estado()
    est["aviso"] = "Caminho destacado: %s. Esc tira o destaque." % N.quantos(
        len(ED.destaque), "fusão", "fusões")
    return est


@acao
def ed_limpar_destaque():
    ED.destaque, ED.arvore = set(), None
    return _estado()


@acao
def ed_pendencias():
    itens = N.pendencias(ED.rede)
    for i in itens:
        if i.get("chave"):
            i["chave"] = _k(i["chave"])
    cap = N.resumo_capacidade(ED.rede)
    erros = sum(1 for i in itens if i["gravidade"] == "erro")
    avisos = sum(1 for i in itens if i["gravidade"] == "aviso")
    livres = sum(c["livres"] for c in cap)
    return {"itens": itens, "capacidade": cap,
            "resumo": "%s, %s, %s no total  |  %s na rede" % (
                N.quantos(erros, "erro"), N.quantos(avisos, "aviso"),
                N.quantos(len(itens), "item", "itens"),
                N.quantos(livres, "porta livre", "portas livres"))}


# ---------------------------------------------------------------- exportar
def _arquivo(gravar, sufixo):
    fd, caminho = tempfile.mkstemp(suffix=sufixo)
    os.close(fd)
    try:
        gravar(caminho)
        with open(caminho, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    finally:
        try:
            os.remove(caminho)
        except OSError:
            pass


@acao
def ed_exportar(formato, claro=False):
    """formato: svg | pdf | relatorio | csv_portas | csv_pendencias | csv_capacidade
    | json. Devolve {nome, tipo, b64}."""
    tema = N.TEMA_LINHO if claro else N.TEMA
    rede = ED.rede
    nome = (rede.local.get("nome") or "diagrama").strip() or "diagrama"
    pot = _potencias()
    if formato in ("svg", "pdf"):
        cena = N.montar_cena(rede, destaque=ED.destaque, tema=tema, potencias=pot)
        if formato == "svg":
            return {"nome": nome + ".svg", "tipo": "image/svg+xml",
                    "b64": _arquivo(lambda c: N.exportar_svg(cena, c), ".svg")}
        return {"nome": nome + ".pdf", "tipo": "application/pdf",
                "b64": _arquivo(lambda c: N.escrever_pdf([N.pagina_do_diagrama(cena)], c), ".pdf")}
    if formato == "relatorio":
        cena = N.montar_cena(rede, tema=tema, potencias=pot)
        return {"nome": nome + " - relatório.pdf", "tipo": "application/pdf",
                "b64": _arquivo(lambda c: N.exportar_relatorio_pdf(rede, cena, c, tema=tema),
                                ".pdf")}
    csvs = {"csv_portas": (N.exportar_relatorio_csv, "portas"),
            "csv_pendencias": (N.exportar_pendencias_csv, "pendências"),
            "csv_capacidade": (N.exportar_capacidade_csv, "capacidade")}
    if formato in csvs:
        funcao, sufixo = csvs[formato]
        return {"nome": "%s - %s.csv" % (nome, sufixo), "tipo": "text/csv",
                "b64": _arquivo(lambda c: funcao(rede, c), ".csv")}
    if formato == "json":
        return {"nome": nome + N.EXTENSAO, "tipo": "application/json",
                "b64": base64.b64encode(json.dumps(rede.to_dict(), ensure_ascii=False, indent=1)
                                        .encode("utf-8")).decode("ascii")}
    raise ErroPonte("Formato desconhecido: %s" % formato)


@acao
def ed_ler_coordenada(texto):
    """Coordenada colada (decimal, graus/minutos, link do Google Maps/Earth)
    -> {lat, lon, texto} ou None se nao der pra ler."""
    par = L.ler_coordenada(texto or "")
    if not par:
        return None
    return {"lat": par[0], "lon": par[1], "texto": L.formatar_coordenada(par[0], par[1])}


@acao
def ed_formatar_coordenada(lat, lon):
    return L.formatar_coordenada(float(lat), float(lon))
