"""Testa modelo, rastreio, busca, lote, layout, pendencias e exportacoes
sem abrir janela nenhuma.  Rodar:  python teste_core.py"""
import os
import tempfile

# configuracao do programa (autosave, cache do mapa) numa
# pasta descartavel: o teste nao mexe no que a pessoa usa de verdade
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="waspfiber_appdata_")
import time
from waspfiber import *
import waspfiber_mapa as mapa

# pasta temporaria propria (antes era fixa no ambiente onde o programa nasceu)
PASTA_TESTE = tempfile.mkdtemp(prefix="waspfiber_teste_").replace("\\", "/")

FALHAS = []


def checar(condicao, descricao, detalhe=""):
    print("  %s %s%s" % ("[ok]  " if condicao else "[FALHOU]", descricao,
                         ("  -> " + str(detalhe)) if detalhe else ""))
    if not condicao:
        FALHAS.append(descricao)


print("== modelo ==")
r = rede_exemplo()
checar(len(r.equipamentos) == 7 and len(r.fusoes) == 25, "rede de exemplo",
       "%d eqs, %d fusoes" % (len(r.equipamentos), len(r.fusoes)))
cena = montar_cena(r)
checar(len(cena.portas) == len(r.todas_as_portas()), "cena com todas as portas",
       len(cena.portas))

print("== validacoes ==")


def bloqueia(fn, descricao):
    try:
        fn()
        checar(False, descricao + " (deixou passar!)")
    except ValueError as e:
        checar(True, descricao, str(e)[:52])


bloqueia(lambda: r.criar_fusao("DIO-01", None, 3, "DIO-02", None, 4), "porta de DIO ja usada")
bloqueia(lambda: r.criar_fusao("DIO-01", None, 2, "DIO-01", None, 2), "porta nela mesma")
bloqueia(lambda: r.definir_tipo_porta("OLT-01", "OLT-01-PLACA-01", 3, DUPLEX), "duplex em GPON")
bloqueia(lambda: r.editar_equipamento("DIO-01", novo_num_portas=2), "reduzir DIO ocupado")
bloqueia(lambda: r.editar_modulo("SW-01", "SW-01-GRP-01", novo_num_portas=1), "reduzir grupamento")
bloqueia(lambda: r.editar_equipamento("DIO-01", novo_id="DIO-02"), "ID duplicado")

print("== rastreio ==")
a = rastrear_caminho(r, ("OLT-01", "OLT-01-PLACA-01", 5), 5.0)
pontas = pontas_finais(a)
checar(len(pontas) == 8, "da OLT o 1x8 abre em 8 pontas", len(pontas))
# cordao 0,1 + conector do DIO 0,5 + 3 fusoes 0,3 + splitter 10,5 = 11,4
checar(abs(max(p["perda_acum"] for p in pontas) - 11.40) < 0.01,
       "pior perda 11,40 dB (com o conector do DIO)",
       max(p["perda_acum"] for p in pontas))
checar(len(fusoes_do_rastreio(a)) == 5, "5 fusoes no caminho destacado",
       len(fusoes_do_rastreio(a)))
b = rastrear_caminho(r, ("CABO-02", "A", 1), None)
pb = pontas_finais(b)
checar(len(pb) == 1 and "OLT" in pb[0]["nome"],
       "do cliente (ponta do C2) sobe ate a OLT sem espalhar", pb[0]["nome"])
texto = "\n".join(rastreio_em_texto(b))
checar("atravessa o DIO" in texto and "pelo cabo" in texto,
       "o caminho passa pelo cabo e atravessa o DIO")
d = rastrear_caminho(r, ("OLT-01", "OLT-01-PLACA-02", 2), 3.0)
checar(len(d["filhos"]) == 2, "porta duplex abre em TX e RX")
loop = rastrear_caminho(r, ("SW-01", "SW-01-GRP-01", 2), 5.0)
checar(len(pontas_finais(loop)) == 1, "loop interno nao trava o rastreio")
checar((classificar_potencia(2.0), classificar_potencia(-26.0),
        classificar_potencia(-30.0)) == ("ok", "alerta", "critico"), "faixas de potencia")

print("== busca (novo) ==")
checar(len(buscar(r, "cliente a")) == 1, "acha o cliente pelo rotulo da fusao")
checar(len(buscar(r, "CLIENTE A")) == 1, "busca sem diferenciar maiuscula")
checar(any("DIO-Centro" in x["titulo"] for x in buscar(r, "centro")),
       "acha equipamento por parte do nome")
checar(any(x["tipo"] == "modulo" for x in buscar(r, "splitter rua")), "acha modulo")
porta15 = [x["chave"] for x in buscar(r, "dio-centro-01 15") if x["tipo"] == "porta"]
checar(sorted(porta15) == [("DIO-01", "F", 15), ("DIO-01", "T", 15)],
       "acha porta por 'equipamento numero' (os dois lados do DIO)", porta15)
olt0 = [x["chave"] for x in buscar(r, "olt-central-01 0") if x["tipo"] == "porta"]
checar(("OLT-01", "OLT-01-PLACA-01", 1) in olt0, "OLT: 'porta 0' acha a primeira porta", olt0)
checar(buscar(r, "") == [], "busca vazia nao devolve nada")
checar(buscar(r, "zzzz") == [], "termo inexistente nao devolve nada")
r_acento = Rede()
r_acento.add_equipamento("CTO Jardim Paulista", TIPO_DIO, 8)
checar(len(buscar(r_acento, "jardim")) == 1, "busca ignora acento/caixa")

print("== duplicar e criar em lote (novo) ==")
antes = len(r.equipamentos)
copia = r.duplicar_equipamento("OLT-01")
checar(copia.nome == "OLT-Central-02", "copia recebe o proximo numero", copia.nome)
checar(len(copia.modulos) == 2, "copia leva os modulos junto")
checar(all(not r.fusoes_na_porta(*c) for c in r.todas_as_portas(copia)),
       "copia nasce sem fusao nenhuma")
checar(copia.total_portas() == r.equipamentos["OLT-01"].total_portas(),
       "copia com as mesmas portas")
lote = r.criar_em_lote("DIO-##", TIPO_DIO, 5, 1, 24)
checar([e.nome for e in lote] == ["DIO-01", "DIO-02", "DIO-03", "DIO-04", "DIO-05"],
       "lote numerado com ##", [e.nome for e in lote][:3])
lote2 = r.criar_em_lote("CTO Bairro", TIPO_ACOMODADOR, 2, 10, 0, "1x8", 2)
checar([e.nome for e in lote2] == ["CTO Bairro 10", "CTO Bairro 11"],
       "sem ## o numero vai no fim", [e.nome for e in lote2])
checar(all(len(e.modulos) == 2 for e in lote2), "lote ja vem com os modulos pedidos")
checar(len(r.equipamentos) == antes + 1 + 5 + 2, "total de equipamentos bate")
try:
    r.criar_em_lote("X", TIPO_DIO, 500)
    checar(False, "limite de 200 por lote (deixou passar!)")
except ValueError as e:
    checar(True, "limite de 200 por lote", str(e)[:40])

print("== organizar layout (novo) ==")
for eq in r.equipamentos.values():          # bagunca tudo de proposito
    eq.pos_x, eq.pos_y = 0.0, 0.0
r.organizar_layout()
caixas = list(r.equipamentos.values())
sobrepostas = 0
for i, p in enumerate(caixas):
    for q in caixas[i + 1:]:
        if p.pos_x == q.pos_x and \
           q.pos_y < p.pos_y + layout_equipamento(p)["altura"] and \
           p.pos_y < q.pos_y + layout_equipamento(q)["altura"]:
            sobrepostas += 1
checar(sobrepostas == 0, "nenhuma caixa sobreposta depois de organizar")
colunas = sorted(set(e.pos_x for e in caixas))
checar(len(colunas) == 5, "cinco colunas (cabos de cliente | CTO | cabos | DIO | ativos)", colunas)
x_de = lambda cond: {e.pos_x for e in caixas if cond(e)}
checar(max(x_de(lambda e: e.tipo == TIPO_ACOMODADOR)) < min(x_de(lambda e: e.is_dio()))
       < min(x_de(lambda e: e.tipo in TIPOS_ATIVOS)),
       "ordem do campo pra central: CTO, DIO, ativos")

print("== equipamentos reais: DIO com dois lados, cabo, OLT a partir de 0 (B0.25) ==")
x = Rede()
dio = x.add_equipamento("DIO X", TIPO_DIO, 48)
cabo = x.add_equipamento("Cabo X", TIPO_CABO, 36, fibras_por_tubo=12)
olt = x.add_equipamento("OLT X", "OLT")
placa = olt.add_placa("GPON-16")
checar(sorted(dio.modulos) == ["F", "T"] and dio.modulos["T"].num_portas == 48,
       "DIO nasce com traseira e frente de 48 portas")
x.criar_fusao(dio.id, "T", 1, cabo.id, "B", 1)
x.criar_fusao(dio.id, "F", 1, olt.id, placa.id, 1)
checar(x.porta_status(dio.id, "T", 1) == "completa" and x.porta_status(dio.id, "F", 1) == "completa",
       "a mesma porta aceita fusao atras e cordao na frente")
bloqueia(lambda: x.criar_fusao(dio.id, "T", 1, cabo.id, "B", 2), "traseira ja fundida")
checar(x.ocupacao(dio) == (1, 48), "ocupacao do DIO conta por posicao", x.ocupacao(dio))
checar(cor_fibra(1) == ("verde", "#2e9e44") and cor_fibra(12)[0] == "aqua"
       and cor_fibra(13)[0] == "verde", "cores ABNT recomecam a cada tubo")
checar(tubo_da_fibra(25)[:2] == (3, "branco"), "fibra 25 fica no tubo 3 (branco)")
checar(x.rotulo_porta(olt.id, placa.id, 1) == "0" and x.rotulo_porta(olt.id, placa.id, 16) == "15",
       "OLT numerada de 0 a 15")
checar("vermelho" in x.nome_porta(cabo.id, "A", 5) and "ponta A" in x.nome_porta(cabo.id, "A", 5),
       "fibra do cabo tem nome com a cor e a ponta", x.nome_porta(cabo.id, "A", 5))
bloqueia(lambda: x.remover_modulo(dio.id, "T"), "lado do DIO nao pode ser removido")
bloqueia(lambda: x.editar_equipamento(dio.id, novo_num_portas=0), "DIO sem porta")
x.editar_equipamento(dio.id, novo_num_portas=24)
checar(dio.modulos["F"].num_portas == 24 and x.porta_status(dio.id, "F", 1) == "completa",
       "reduzir o DIO refaz os lados e mantem as fusoes")
checar(dio.orientacao == "vertical", "DIO nasce em pe (vertical)")
checar(x.girar_dio(dio.id) == "horizontal", "girar o DIO deita ele")
info = layout_equipamento(dio)
checar(info["largura"] > 600 and 140 < info["altura"] < 170, "DIO 24 desenhado como painel 1U",
       (info["largura"], info["altura"]))
c = montar_cena(x)
checar((dio.id, "T", 1) in c.portas and (cabo.id, "B", 36) in c.portas,
       "cena tem os dois lados do DIO e as duas pontas do cabo")
checar(c.portas[(dio.id, "T", 1)]["ax"] < c.portas[(dio.id, "F", 1)]["ax"],
       "traseira a esquerda, frente a direita")
cores_linhas = {it["cor"] for it in c.itens if it["t"] == "linha" and
                any(tag.startswith("fusao:") for tag in it["tags"])}
checar("#2e9e44" in cores_linhas and TEMA["cordao"] in cores_linhas,
       "fibra do cabo na cor ABNT e cordao amarelo", cores_linhas)
antiga = {"versao": "B0.24", "equipamentos": [
    {"id": "D1", "nome": "DIO velho", "tipo": "DIO", "num_portas": 12, "pos_x": 0, "pos_y": 0},
    {"id": "D2", "nome": "DIO velho 2", "tipo": "DIO", "num_portas": 12, "pos_x": 0, "pos_y": 0}],
    "fusoes": [{"id": "FUS-0001", "eq_a": "D1", "modulo_a": None, "porta_a": 3,
                "eq_b": "D2", "modulo_b": None, "porta_b": 4, "rotulo": "x"}]}
velha = Rede.from_dict(antiga)
checar(velha.fusoes_na_porta("D1", "F", 3) and velha.fusoes_na_porta("D2", "F", 4),
       "rede antiga abre com as fusoes do DIO na frente")
checar(velha.equipamentos["D1"].pos_y != velha.equipamentos["D2"].pos_y,
       "rede antiga e reorganizada (caixas mudaram de tamanho)")
x.girar_dio(dio.id)
dio.pos_x, dio.pos_y = 400.0, 0.0
cabo.pos_x, cabo.pos_y = 0.0, 0.0
c = montar_cena(x)
checar(abs(c.portas[(dio.id, "T", 1)]["ay"] - c.portas[(cabo.id, "B", 1)]["ay"]) < 0.01 and
       abs(c.portas[(dio.id, "T", 13)]["ay"] - c.portas[(cabo.id, "B", 13)]["ay"]) < 0.01,
       "DIO vertical: a porta N fica na altura da fibra N do cabo (linha reta)")
checar(c.portas[(dio.id, "T", 1)]["ax"] < c.portas[(dio.id, "F", 1)]["ax"],
       "DIO vertical: traseira a esquerda, frente a direita")
ordem = [it.get("tags", ()) for it in c.itens]
i_linha = next(i for i, tg in enumerate(ordem) if any(t.startswith("fusao:") for t in tg))
i_caixa = next(i for i, tg in enumerate(ordem) if any(t.startswith("eq:") for t in tg))
checar(i_linha < i_caixa, "as fibras passam por baixo das caixas")
checar(olt.orientacao == "vertical" and orientacao_padrao("SWITCH") == "horizontal",
       "OLT nasce em pe; switch/RB deitados")
olt.pos_x, olt.pos_y = 800.0, 0.0
c = montar_cena(x)
checar(abs(c.portas[(olt.id, placa.id, 1)]["ay"] - c.portas[(dio.id, "F", 1)]["ay"]) < 0.01,
       "OLT em pe: a porta 0 da placa fica na altura da porta 1 do DIO")
checar(layout_equipamento(olt)["altura"] > 16 * ALT_FIBRA, "placa em pe: uma porta por linha")
sw = x.add_equipamento("SW X", "SWITCH")
sw.add_grupamento("SFP", 8)
checar(x.girar_dio(sw.id) == "vertical", "switch tambem gira")
c = montar_cena(x)
checar(all((sw.id, m, n) in c.portas for m in sw.modulos for n in range(1, 9)),
       "switch em pe desenha todas as portas")
velha2 = Rede.from_dict({"versao": "B0.27", "equipamentos": [
    {"id": "O1", "nome": "OLT", "tipo": "OLT", "orientacao": "vertical", "modulos": []},
    {"id": "S1", "nome": "SW", "tipo": "SWITCH", "orientacao": "vertical", "modulos": []},
    {"id": "D1", "nome": "DIO", "tipo": "DIO", "num_portas": 12, "orientacao": "horizontal"}],
    "fusoes": []})
checar((velha2.equipamentos["O1"].orientacao, velha2.equipamentos["S1"].orientacao,
        velha2.equipamentos["D1"].orientacao) == ("vertical", "horizontal", "horizontal"),
       "rede da B0.27: OLT em pe, switch deitado, DIO como o usuario deixou")
copia_cabo = x.duplicar_equipamento(cabo.id)
checar(copia_cabo.num_portas == 36 and copia_cabo.is_cabo(), "duplicar cabo")
r_ex = rede_exemplo()
c2 = r_ex.equipamentos["CABO-02"]
checar(c2.pos_x < r_ex.equipamentos["ACOMO-01"].pos_x,
       "cabo de cliente fica do lado dos clientes (antes da CTO)")
r_ex.salvar(PASTA_TESTE + "/t_real.json")
volta = Rede.carregar(PASTA_TESTE + "/t_real.json")
checar(volta.equipamentos["CABO-01"].fibras_por_tubo == 12 and len(volta.fusoes) == 25
       and volta.equipamentos["CABO-02"].pos_x == c2.pos_x,
       "salvar/abrir guarda cabo, lados e posicoes")

print("== nome novo: WaspFiber (B0.30) ==")
checar(APP_NOME == "WaspFiber" and EXTENSAO == ".wasp.json", "nome e extensao novos")
import json as _json
caminho_nix = PASTA_TESTE + "/rede_velha.nix.json"
rede_exemplo().salvar(caminho_nix)
checar(len(Rede.carregar(caminho_nix).equipamentos) == 7, "rede .nix.json da versao Nix continua abrindo")
checar(pasta_do_programa().endswith("WaspFiber") and
       any(p.endswith("Nix") for p in pastas_antigas()),
       "recuperacao nova em WaspFiber, procurando tambem na pasta do Nix")
import waspfiber_icones as _ic
checar(all(hasattr(_ic, n) for n in ("LOGO_64", "LOGO_32", "LOGO_EMBLEMA")), "logos da vespa embutidas")

print("== tipos de porta: SC/LC, APC/UPC, duplex (B0.31) ==")
y = Rede()
d = y.add_equipamento("DIO Y", TIPO_DIO, 12)
o = y.add_equipamento("OLT Y", "OLT")
gp = o.add_placa("GPON-16")
ct = o.add_placa("CONTROLE")
a2 = y.add_equipamento("CTO Y", TIPO_ACOMODADOR)
sp = a2.add_splitter("1x8")
sw = y.add_equipamento("SW Y", "SWITCH")
gr = sw.add_grupamento("SFP", 4)
cb = y.add_equipamento("C Y", TIPO_CABO, 12)
checar(y.conector_da_porta(d.id, "F", 1) == ("SC", "APC"), "DIO nasce SC/APC na frente")
checar(y.conector_da_porta(d.id, "T", 1) == (None, None), "traseira do DIO e fusao (sem conector)")
checar(y.conector_da_porta(cb.id, "A", 1) == (None, None), "fibra de cabo e fusao (sem conector)")
checar(y.conector_da_porta(a2.id, sp.id, 2) == ("SC", "APC"), "saida de splitter SC/APC")
checar(y.conector_da_porta(o.id, gp.id, 1) == ("SC", "UPC"), "placa GPON SC/UPC")
checar(y.conector_da_porta(o.id, ct.id, 1) == ("LC", "UPC") and
       y.conector_da_porta(sw.id, gr.id, 1) == ("LC", "UPC"), "controle e switch LC/UPC")
y.definir_conector(d.id, "F", 2, "LC", "UPC")
checar(y.conector_da_porta(d.id, "F", 2) == ("LC", "UPC"), "troca o conector de uma porta")
y.definir_tipo_porta(d.id, "F", 3, DUPLEX)
checar(y.conector_da_porta(d.id, "F", 3)[0] == "LC" and y.limite_porta(d.id, "T", 3) == 2
       and y.limite_porta(d.id, "F", 3) == 2, "DIO duplex: vira LC e aceita 2 fibras dos dois lados")
bloqueia(lambda: y.definir_conector(d.id, "F", 3, "SC"), "duplex nao aceita SC")
y.definir_tipo_porta(o.id, ct.id, 2, DUPLEX)
checar(y.conector_da_porta(o.id, ct.id, 2)[0] == "LC", "porta de ativo duplex vira LC")
bloqueia(lambda: y.definir_tipo_porta(o.id, gp.id, 1, DUPLEX), "GPON continua travada em simplex")
bloqueia(lambda: y.definir_conector(cb.id, "A", 1, "SC"), "fibra de cabo nao tem conector")
mudou = y.definir_conector_em_lote(d.id, None, "SC", "UPC")
checar(y.conector_da_porta(d.id, "F", 1) == ("SC", "UPC") and
       y.conector_da_porta(d.id, "F", 3) == ("LC", "UPC") and mudou >= 11,
       "conector em lote: todas viram SC/UPC, a duplex continua LC", mudou)
# rastreio no DIO duplex: TX de tras so segue pro TX da frente
c2 = y.add_equipamento("C2 Y", TIPO_CABO, 12)
y.criar_fusao(c2.id, "B", 1, d.id, "T", 3, "TX")
y.criar_fusao(c2.id, "B", 2, d.id, "T", 3, "RX")
y.criar_fusao(d.id, "F", 3, o.id, ct.id, 2, "TX")
y.criar_fusao(d.id, "F", 3, sw.id, gr.id, 1, "RX")
arv = rastrear_caminho(y, (c2.id, "A", 1), None)
nomes = [n["nome"] for n in pontas_finais(arv)]
checar(len(nomes) == 1 and "OLT" in nomes[0], "duplex no DIO: a fibra TX nao vaza pro RX", nomes)
z = Rede.from_dict(json.loads(json.dumps(y.to_dict())))
checar(z.conector_da_porta(d.id, "F", 3) == ("LC", "UPC") and
       z.tipo_gbic_porta(d.id, "T", 3) == DUPLEX and
       z.conector_da_porta(d.id, "F", 2) == ("SC", "UPC"),
       "salvar/abrir guarda conector, polimento e duplex do DIO")
velha3 = Rede.from_dict({"versao": "B0.30", "equipamentos": [
    {"id": "O", "nome": "O", "tipo": "OLT", "modulos": [{"id": "P", "nome": "P", "tipo": "GPON-8",
     "gbic_fixo": "SIMPLEX", "portas": {"1": {"numero": 1, "tipo_gbic": "SIMPLEX"}}}]}],
    "fusoes": []})
checar(velha3.conector_da_porta("O", "P", 1) == ("SC", "UPC"),
       "rede antiga ganha o tipo padrao nas portas")
linhas = linhas_relatorio(y)
checar(any(l[3] == "LC/UPC dx" for l in linhas) and any(l[3] == "fusao" for l in linhas),
       "relatorio mostra o conector de cada porta")

print("== potencia na porta da OLT (B0.33) ==")
rp = rede_exemplo()
calc = calcular_potencias(rp)
fonte = ("OLT-01", "OLT-01-PLACA-01", 5)
checar(calc["fontes"].get(fonte) == 5.0, "exemplo tem +5 dBm na PON 4")
cliente = calc["portas"].get(("CABO-02", "A", 1))
checar(cliente is not None and abs(cliente - (5.0 - 11.4)) < 0.01,
       "potencia chega no cliente: 5 - 11,4 = -6,4 dBm", cliente)
checar(abs(calc["portas"][("ACOMO-01", "ACOMO-01-SPLIT-01", 8)] - (5.0 - 0.1 - 0.5 - 0.1 - 0.1 - 10.5)) < 0.01,
       "saida livre do splitter tambem mostra o sinal disponivel")
f_pon = [f.id for f in rp.fusoes.values() if f.rotulo == "PON 4"][0]
checar(abs(calc["fusoes"][f_pon] - 4.9) < 0.01, "a fibra/cordao guarda o dBm que passa nela")
checar(("SW-01", "SW-01-GRP-01", 1) not in calc["portas"], "o que nao esta no caminho nao ganha valor")
rp.definir_potencia("OLT-01", "OLT-01-PLACA-01", 5, -20.0)
pior = calcular_potencias(rp)["portas"][("CABO-02", "A", 1)]
checar(classificar_potencia(pior) == "critico", "potencia baixa vira critico no cliente", pior)
bloqueia(lambda: rp.definir_potencia("DIO-01", "F", 1, 3.0), "DIO nao tem potencia de saida")
bloqueia(lambda: rp.definir_potencia("OLT-01", "OLT-01-PLACA-01", 1, 99), "potencia fora da faixa")
rp.definir_potencia("OLT-01", "OLT-01-PLACA-01", 5, 3.5)
volta = Rede.from_dict(json.loads(json.dumps(rp.to_dict())))
checar(volta.potencia_da_porta("OLT-01", "OLT-01-PLACA-01", 5) == 3.5, "salvar/abrir guarda a potencia")
rp.definir_potencia("OLT-01", "OLT-01-PLACA-01", 5, None)
rp.definir_potencia("OLT-01", "OLT-01-PLACA-01", 3, None)
checar(calcular_potencias(rp)["fontes"] == {}, "tirar a potencia limpa o calculo")
cp = montar_cena(rede_exemplo(), potencias=calcular_potencias(rede_exemplo()))
checar(any(it["t"] == "texto" and "dBm" in it["s"] for it in cp.itens),
       "diagrama mostra os valores em dBm")
checar(formatar_dbm(-6.4) == "-6,4 dBm" and formatar_dbm(5) == "+5,0 dBm", "formato com virgula")

print("== pendencias (novo) ==")
p = Rede()
dio = p.add_equipamento("DIO Teste", TIPO_DIO, 4)
ac = p.add_equipamento("CTO Teste", TIPO_ACOMODADOR)
sp = ac.add_splitter("1x2")
olt = p.add_equipamento("OLT Teste", "OLT")
placa = olt.add_placa("CONTROLE")
p.criar_fusao(ac.id, sp.id, 2, dio.id, None, 1, "Cliente X")   # saida ligada, ENT solta
p.definir_tipo_porta(olt.id, placa.id, 1, DUPLEX)
p.criar_fusao(olt.id, placa.id, 1, dio.id, None, 2, "")        # duplex com 1 fibra so
p.add_equipamento("DIO Teste", TIPO_DIO, 2)                    # nome repetido
tipos = {x["tipo"] for x in pendencias(p)}
checar("Splitter sem entrada" in tipos, "aponta splitter sem alimentacao")
checar("Duplex pela metade" in tipos, "aponta duplex com 1 fibra so")
checar("Nome repetido" in tipos, "aponta nomes repetidos")
checar("Sem conexão" in tipos, "aponta equipamento sem nenhuma fusao")
checar("Fusão sem rótulo" in tipos, "aponta fusao sem rotulo")
erros = [x for x in pendencias(p) if x["gravidade"] == "erro"]
checar(len(erros) >= 2 and pendencias(p)[0]["gravidade"] == "erro",
       "erros vem primeiro na lista", "%d erro(s)" % len(erros))
checar(all(x["chave"] is None or len(x["chave"]) == 3 for x in pendencias(p)),
       "cada pendencia aponta pra uma porta (pra busca levar ate la)")
checar(pendencias(rede_exemplo()) == [], "rede de exemplo nao tem pendencia")

cap = resumo_capacidade(p)
checar(len(cap) == 4 and all("livres" in c for c in cap), "resumo de capacidade")
total_livres = sum(c["livres"] for c in cap)
checar(total_livres == sum(c["total"] - c["usadas"] for c in cap), "contas de capacidade batem")

print("== exportacoes ==")
pasta = PASTA_TESTE
r2 = rede_exemplo()
cena2 = montar_cena(r2)
exportar_svg(cena2, pasta + "/t_diagrama.svg")
escrever_pdf([pagina_do_diagrama(cena2)], pasta + "/t_diagrama.pdf")
exportar_relatorio_pdf(r2, cena2, pasta + "/t_relatorio.pdf")
exportar_relatorio_csv(r2, pasta + "/t_portas.csv")
exportar_pendencias_csv(p, pasta + "/t_pendencias.csv")
exportar_capacidade_csv(r2, pasta + "/t_capacidade.csv")
for nome, minimo in (("t_diagrama.svg", 2000), ("t_diagrama.pdf", 2000),
                     ("t_relatorio.pdf", 5000), ("t_portas.csv", 1000),
                     ("t_pendencias.csv", 100), ("t_capacidade.csv", 100)):
    tam = os.path.getsize(os.path.join(pasta, nome))
    checar(tam >= minimo, "gerou %s" % nome, "%d bytes" % tam)
linhas_csv = open(pasta + "/t_portas.csv", encoding="utf-8-sig").read().splitlines()
checar(len(linhas_csv) == len(linhas_relatorio(r2)) + 1, "CSV com cabecalho + todas as linhas")
pdf = open(pasta + "/t_relatorio.pdf", "rb").read()
checar(pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF"), "PDF bem formado")
checar(b"/Type /Pages" in pdf and b"startxref" in pdf, "PDF com catalogo e xref")

print("== persistencia ==")
r2.salvar(pasta + "/t_rede.json")
r3 = Rede.carregar(pasta + "/t_rede.json")
checar(len(r3.equipamentos) == len(r2.equipamentos) and len(r3.fusoes) == len(r2.fusoes),
       "roundtrip do json")
checar(len(r3.fusoes_na_porta("DIO-01", None, 3)) == 1, "indice reconstruido ao abrir")
checar(gravar_autosave(r2, "x.json") and ler_autosave()[0] is not None, "autosave")
apagar_autosave()
checar(ler_autosave()[0] is None, "autosave apagado")

print("== localizacao (B0.34) ==")
lc = mapa.ler_coordenada
checar(lc("-23.550520, -46.633308") == (-23.55052, -46.633308), "coordenada decimal com ponto")
checar(lc("-23.550520 -46.633308") == (-23.55052, -46.633308), "separada por espaco")
checar(lc("-23,550520 -46,633308") == (-23.55052, -46.633308), "virgula decimal (pt-BR)")
checar(lc("-23,55; -46,63") == (-23.55, -46.63), "virgula decimal com ponto e virgula")
checar(lc("https://www.google.com/maps/@-23.5505199,-46.6333094,17z") == (-23.5505199, -46.6333094),
       "link do Google Maps (@)")
checar(lc("https://www.google.com/maps/place/Pra%C3%A7a+da+S%C3%A9/@-23.55,-46.64,17z/"
          "data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d-23.5505199!4d-46.6333094") == (-23.5505199, -46.6333094),
       "link do Google Maps (!3d!4d vale mais que o centro)")
checar(lc("https://maps.google.com/?q=-23.55,-46.63") == (-23.55, -46.63), "link com ?q=")
ponto = lc("23°33'01.9\"S 46°38'00.0\"W")
checar(ponto and abs(ponto[0] + 23.550528) < 1e-5 and abs(ponto[1] + 46.633333) < 1e-5,
       "graus/minutos/segundos do Google Earth", ponto)
ponto = lc("23 33 1.9 S 46 38 0 O")
checar(ponto and ponto[0] < 0 and ponto[1] < 0, "DMS sem simbolos e O de oeste", ponto)
checar(lc("23.5505 S 46.6333 W") == (-23.5505, -46.6333), "graus decimais com hemisferio")
checar(lc("abc") is None and lc("") is None and lc("123, 456") is None, "texto invalido / fora do mundo")
checar(mapa.formatar_dms(-23.550528, -46.633333) == "23°33'01.9\"S  46°38'00.0\"W",
       "formata em graus/minutos/segundos", mapa.formatar_dms(-23.550528, -46.633333))
ida = mapa.ler_coordenada(mapa.formatar_dms(-12.9714, -38.5014))
checar(ida and abs(ida[0] + 12.9714) < 1e-4 and abs(ida[1] + 38.5014) < 1e-4, "DMS vai e volta")
checar("query=-23.5505200,-46.6333080" in mapa.link_google_maps(-23.55052, -46.633308),
       "link do Google Maps")
checar(mapa.link_google_earth(-23.55052, -46.633308).startswith(
       "https://earth.google.com/web/@-23.5505200,-46.6333080,"), "link do Google Earth")
px = mapa.latlon_para_pixel(-23.55052, -46.633308, 17)
volta = mapa.pixel_para_latlon(px[0], px[1], 17)
checar(abs(volta[0] + 23.55052) < 1e-7 and abs(volta[1] + 46.633308) < 1e-7, "projecao vai e volta")
checar(mapa.bbox_do_tile(0, 0, 0).startswith("-20037508.343,-20037508.343"), "recorte do tile 0/0/0")
checar(mapa.url_do_tile("mapa", 15, 12139, 18603) ==
       "https://tile.openstreetmap.org/15/12139/18603.png", "url do tile de ruas")
checar("format=png" in mapa.url_do_tile("satelite", 15, 12139, 18603), "satelite pedido em PNG")

rl = rede_exemplo()
checar(rl.local["tipo"] == "POP" and rl.local["lat"] is not None, "rede de exemplo tem local")
rl.definir_local({"tipo": "CTO", "nome": "CTO-Bairro-01", "lat": "-23.5", "lon": -46.6,
                  "endereco": " Rua A, 10 ", "cidade": "Santos - SP"})
volta = Rede.from_dict(json.loads(json.dumps(rl.to_dict())))
checar(volta.local == rl.local and volta.local["lat"] == -23.5 and volta.local["endereco"] == "Rua A, 10",
       "local salvo e aberto de novo", volta.local)
antiga = rl.to_dict()
del antiga["local"]
checar(Rede.from_dict(antiga).local == mapa.local_vazio(), "rede antiga (sem local) abre sem local")
checar(mapa.normalizar_local({"tipo": "XYZ", "lat": 200, "lon": 0})["lat"] is None
       and mapa.normalizar_local({"tipo": "XYZ"})["tipo"] == "", "local invalido e limpo")
checar(not mapa.local_preenchido(None) and mapa.local_preenchido({"nome": "x"}), "local preenchido?")
checar(mapa.resumo_local(rl.local) == "CTO  ·  CTO-Bairro-01  ·  Santos - SP  ·  -23.500000, -46.600000",
       "resumo do local", mapa.resumo_local(rl.local))
pdf_local = os.path.join(PASTA_TESTE, "local.svg")
exportar_svg(montar_cena(rl), pdf_local)
checar("CTO-BAIRRO-01" in open(pdf_local, encoding="utf-8").read(), "cabecalho do diagrama mostra o local")
vista_pasta = os.path.join(PASTA_TESTE, "vista")
mapa.gravar_ultima_vista(-10.0, -40.0, 12, pasta=vista_pasta)
checar(mapa.ler_ultima_vista(pasta=vista_pasta) == (-10.0, -40.0, 12), "mapa lembra a ultima vista")
checar(mapa.ler_ultima_vista(pasta=os.path.join(PASTA_TESTE, "nada")) == mapa.VISTA_PADRAO,
       "sem vista guardada abre no Brasil")

print("== fontes do mapa (B0.35) ==")
checar(mapa.fontes_disponiveis() == ("mapa", "escuro", "satelite"), "fontes: mapa, escuro e satelite, sem chave")
# mapa escuro: troca so a paleta do PNG do OSM (e o RGB, pixel a pixel)
import zlib as _z
def _png(tipo, corpo_idat, plte=None):
    def ch(t, c):
        return len(c).to_bytes(4, "big") + t + c + _z.crc32(t + c).to_bytes(4, "big")
    ihdr = (2).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes((8, tipo, 0, 0, 0))
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", ihdr) + (ch(b"PLTE", plte) if plte else b"")
            + ch(b"IDAT", _z.compress(corpo_idat)) + ch(b"IEND", b""))
_pal = mapa.escurecer_png(_png(3, b"\0\0\1", bytes((0xf2, 0xef, 0xe9, 0, 0, 0))))
_i = _pal.index(b"PLTE") + 4
checar(max(_pal[_i:_i + 3]) < 40 and min(_pal[_i + 3:_i + 6]) > 180,
       "escuro: fundo claro do OSM vira escuro e texto preto vira claro", _pal[_i:_i + 6])
_rgb = mapa.escurecer_png(_png(2, b"\1\xf2\xef\xe9\x0e\x11\x16"))
checar(_rgb[:4] == b"\x89PNG" and _rgb != _png(2, b"\1\xf2\xef\xe9\x0e\x11\x16"),
       "escuro: PNG RGB (com filtro) tambem e convertido")
checar(mapa.fonte_inicial() == "mapa", "abre no mapa de ruas")
checar(mapa.fonte_inicial(True) == "escuro", "B0.57: tema escuro sem escolha abre no mapa escuro")
mapa.gravar_config({"fonte": "satelite"})
checar(mapa.fonte_inicial() == "satelite", "lembra a fonte escolhida")
checar(mapa.fonte_inicial(True) == "satelite", "B0.57: a escolha da pessoa vale mais que o tema")
mapa.gravar_config({"fonte": "google_hibrido"})
checar(mapa.fonte_inicial() == "mapa", "fonte desconhecida (versao antiga) volta pro mapa")
checar(not hasattr(mapa, "chave_google") and not hasattr(mapa, "URL_GOOGLE"),
       "sem integracao com a API do Google")

print("== satelite ate o zoom 18 (B0.43) ==")
import io, urllib.error
checar(mapa.FONTES["satelite"]["zoom_max"] == 18 and mapa.FONTES["mapa"]["zoom_max"] == 19,
       "satelite vai ate o zoom 18, ruas ate o 19")
_pedir_original = mapa._pedir
mapa._pedir = lambda url, dados=None, tempo=15: (_ for _ in ()).throw(
    urllib.error.HTTPError(url, 500, "erro", {}, io.BytesIO(b"")))
try:
    mapa.baixar_tile("satelite", 19, 1, 1, pasta=tempfile.mkdtemp())
    checar(False, "servidor sem foto: erro 'sem imagem'")
except mapa.ErroMapa as erro:
    checar(erro.sem_imagem, "servidor sem foto: erro 'sem imagem' (nao e falta de conexao)")
mapa._pedir = lambda url, dados=None, tempo=15: (_ for _ in ()).throw(
    urllib.error.URLError("sem rede"))
try:
    mapa.baixar_tile("satelite", 17, 1, 1, pasta=tempfile.mkdtemp())
    checar(False, "sem internet continua sendo erro de conexao")
except mapa.ErroMapa:
    checar(False, "sem internet continua sendo erro de conexao")
except urllib.error.URLError:
    checar(True, "sem internet continua sendo erro de conexao")
mapa._pedir = _pedir_original

print("== limites ==")
montar_cena(Rede())
checar(True, "rede vazia nao quebra o desenho")
grande = Rede()
for i in range(12):
    grande.add_equipamento("DIO %d" % i, TIPO_DIO, 48)
t0 = time.time()
cg = montar_cena(grande)
t1 = time.time()
checar(t1 - t0 < 2.0, "rede grande (576 portas) desenha rapido", "%.2fs" % (t1 - t0))
t0 = time.time()
buscar(grande, "10")
checar(time.time() - t0 < 2.0, "busca rapida em rede grande")

print("== splitters de CTO (B0.46) ==")
rs = Rede()
ac = rs.add_equipamento("Acomodador 01", TIPO_ACOMODADOR)
s16 = ac.add_splitter("1x16 - CTO")
s8 = ac.add_splitter("1x8 - CTO")
checar(s16.num_portas == 17 and s8.num_portas == 9, "1x16 - CTO e 1x8 - CTO com ENT + saidas")
checar(rs.rotulo_porta(ac.id, s16.id, 1) == "ENT" and rs.rotulo_porta(ac.id, s16.id, 17) == "S16",
       "portas ENT / S1..S16")
checar(conector_padrao(TIPO_ACOMODADOR, "1x8 - CTO") == ("SC", "APC"), "splitter de CTO nasce SC/APC")
rs2 = Rede.from_dict(rs.to_dict())
checar(rs2.equipamentos[ac.id].modulos[s16.id].eh_splitter(), "tipo de CTO sobrevive salvar/abrir")
import waspfiber as _wf
checar(_wf._subtitulo(rs, ac).startswith("ACOMODADOR"), "subtitulo do desenho diz ACOMODADOR",
       _wf._subtitulo(rs, ac))
montar_cena(rs)

print("== CEO / CTO so com cabo e acomodador (B0.47) ==")
for tipo_local in ("CEO", "CTO"):
    rl = Rede()
    rl.definir_local({"tipo": tipo_local, "nome": "X"})
    checar(rl.tipos_permitidos() == [TIPO_CABO, TIPO_ACOMODADOR], "%s aceita cabo e acomodador" % tipo_local)
    rl.add_equipamento("C1", TIPO_CABO, 12)
    rl.add_equipamento("A1", TIPO_ACOMODADOR)
    for proibido in (TIPO_DIO, "OLT", "SWITCH", "RB"):
        try:
            rl.add_equipamento("x", proibido, 12)
            checar(False, "%s recusa %s" % (tipo_local, proibido))
        except ValueError:
            checar(True, "%s recusa %s" % (tipo_local, proibido))
print("== cabo entre locais (B0.48) ==")
pop = Rede()
pop.definir_local({"tipo": "POP", "nome": "POP Centro"})
olt = pop.add_equipamento("OLT", "OLT")
pl = olt.add_placa("GPON-16")
dio = pop.add_equipamento("DIO", TIPO_DIO, 12)
c_pop = pop.add_equipamento("Cabo Rua A", TIPO_CABO, 12)
pop.criar_fusao(olt.id, pl.id, 1, dio.id, "F", 1)
pop.criar_fusao(dio.id, "T", 1, c_pop.id, "A", 1)
pop.definir_potencia(olt.id, pl.id, 1, 5.0)
cto = Rede()
cto.definir_local({"tipo": "CTO", "nome": "CTO Prata 01"})
c_cto = cto.add_equipamento("Cabo Rua A", TIPO_CABO, 12)
aco = cto.add_equipamento("Acomodador", TIPO_ACOMODADOR)
spl = aco.add_splitter("1x8 - CTO")
cto.criar_fusao(c_cto.id, "B", 1, aco.id, spl.id, 1)
rota = [[-7.2245, -35.8790], [-7.2210, -35.8830], [-7.2170, -35.8905]]
metros = distancia_rota(rota)
c_pop.enlace = {"diagrama": "cto-prata-01", "cabo": c_cto.id, "titulo": "CTO Prata 01",
                "saida": "B", "saida_outro": "A", "rota": rota, "metros": metros}
c_cto.enlace = {"diagrama": "pop-centro", "cabo": c_pop.id, "titulo": "POP Centro",
                "saida": "A", "saida_outro": "B", "rota": rota[::-1], "metros": metros}
checar(Rede.from_dict(pop.to_dict()).equipamentos[c_pop.id].enlace["metros"] == metros,
       "enlace do cabo sobrevive salvar/abrir")
checar(800 < metros < 2000, "metragem da rota pela rua", "%.0f m" % metros)
banco = {"pop-centro": pop.to_dict(), "cto-prata-01": cto.to_dict()}
comp, titulos = montar_rede_composta(cto.to_dict(), "cto-prata-01", banco.get)
pot = calcular_potencias(comp)
esperado = 5.0 - 0.1 - 0.5 - 0.1 - perda_do_enlace(metros) - 0.1
checar(abs(pot["portas"][(aco.id, spl.id, 1)] - esperado) < 1e-9,
       "sinal da OLT do POP chega na CTO (com a perda do cabo)",
       formatar_dbm(pot["portas"][(aco.id, spl.id, 1)]))
checar(abs(pot["portas"][(aco.id, spl.id, 9)] - (esperado - 10.5)) < 1e-9, "e sai no S8 do splitter")
checar(titulos == {"cto-prata-01": "CTO Prata 01", "pop-centro": "POP Centro"}, "achou o POP pelo cabo")
checar(any(n.startswith("POP Centro · ") for n in (e.nome for e in comp.equipamentos.values())),
       "equipamentos do outro local com o nome do local")
comp2, _ = montar_rede_composta(pop.to_dict(), "pop-centro", banco.get)
arv = rastrear_caminho(comp2, (olt.id, pl.id, 1), 5.0)
checar(any(no["chave"] == ("cto-prata-01::" + aco.id, spl.id, 9) for no in pontas_finais(arv)),
       "rastreio do POP segue o cabo ate as saidas da CTO")
comp3, t3 = montar_rede_composta(cto.to_dict(), "cto-prata-01", lambda d: None)
checar(len(t3) == 1 and not calcular_potencias(comp3)["fontes"], "sem o outro lado: so o local")

rp = Rede()
rp.definir_local({"tipo": "POP", "nome": "P"})
checar(rp.tipos_permitidos() == TODOS_TIPOS and Rede().tipos_permitidos() == TODOS_TIPOS,
       "POP e diagrama sem local aceitam tudo")

print("== B0.56: nomes sugeridos, jumper em angulo, legenda fora do desenho ==")
checar(nome_sugerido(TIPO_CABO, ["Cabo 1", "cabo 2"]) == "Cabo 3", "proximo cabo livre")
checar(nome_sugerido("OLT", []) == "OLT 1", "OLT sem nenhum")
checar(nome_local_sugerido("CTO", ["CTO 01", "CEO 01"]) == "CTO 02", "proxima CTO livre")
import waspfiber as _wf
_o = _wf._ortogonal((0, 0), (100, 50), 50)
checar(_o[0] == (0, 0) and _o[-1] == (100, 50) and all(abs(p[0] - 50) < 8 or p[1] in (0, 50) for p in _o),
       "jumper em angulo reto passa pela descida em x=50")
_rx = rede_exemplo()
_c1 = montar_cena(_rx)
_c2 = montar_cena(_rx, legenda_no_desenho=False)
checar(any(i["t"] == "fluxo" for i in _c1.itens) and not any(i["t"] == "fluxo" for i in _c2.itens),
       "na tela a legenda sai do desenho (exportacao continua com ela)")

print("== B0.59: tema Prancheta e pulso de luz no rastreio ==")
import waspfiber as _wf
checar(set(_wf.TEMA_PRANCHETA) >= set(_wf.TEMA_GRAFITE) and not _wf.TEMA_PRANCHETA["escuro"],
       "Prancheta tem todas as cores do Grafite e e clara")
checar(_wf.aplicar_tema("xyz") is _wf.TEMA_PRANCHETA and _wf.aplicar_tema("grafite") is _wf.TEMA_GRAFITE,
       "tema desconhecido volta pra Prancheta")
_wf.aplicar_tema("prancheta")
_cp = montar_cena(_rx, tema=_wf.TEMA_PRANCHETA)
_cg = montar_cena(_rx, tema=_wf.TEMA_GRAFITE)
checar(any("grade" in i["tags"] for i in _cp.itens) and not any("grade" in i["tags"] for i in _cg.itens),
       "grade de prancheta so no tema Prancheta")
_olt = [e for e in _rx.equipamentos.values() if e.tipo == "OLT"][0]
_cands = [(_olt.id, m.id, n) for m in _olt.modulos.values() for n in sorted(m.portas)
          if _rx.fusoes_na_porta(_olt.id, m.id, n)]
_arvs = [_wf.rastrear_caminho(_rx, k, 5.0) for k in _cands]
_trs = [_wf.trajetos_do_pulso(a, _cp.portas, _cp.caminhos) for a in _arvs]
_maior = max(_trs, key=len)
checar(len(_maior) >= 2, "pulso se divide no splitter (um trajeto por ponta final)", len(_maior))
_pts = _maior[0]
checar(_pts[0][2] == 0.0 and _pts[-1][2] > 10.0, "a perda cresce ao longo do trajeto", (_pts[0][2], _pts[-1][2]))
checar(_wf.ponto_do_trajeto(_pts, 0.0)[:2] == _pts[0][:2] and _wf.ponto_do_trajeto(_pts, 1.0)[:2] == _pts[-1][:2],
       "o ponto do pulso vai do inicio ao fim do trajeto")

print("== B0.84: atualizacao do PC ==")
import waspfiber_atualizar as _atu
checar(_atu.e_mais_nova("B0.84", "B0.83") and _atu.e_mais_nova("B1.0", "B0.99")
       and not _atu.e_mais_nova("B0.83", "B0.83") and not _atu.e_mais_nova("B0.9", "B0.84"),
       "compara versoes pelo numero (B0.9 < B0.84)")
checar(_atu.destino_da_troca(r"C:\WF\WaspFiber-B0.84.exe", "WaspFiber-B0.85.exe")
       == r"C:\WF\WaspFiber-B0.85.exe", "exe com versao no nome ganha o nome novo")
checar(_atu.destino_da_troca(r"C:\WF\WaspFiber.exe", "WaspFiber-B0.85.exe") == r"C:\WF\WaspFiber.exe",
       "exe sem versao no nome e trocado no mesmo lugar (atalhos continuam)")
_bat = _atu.script_de_troca(r"C:\tmp\novo.exe", r"C:\WF\WaspFiber.exe", r"C:\WF\WaspFiber.exe")
checar('(>>"C:\\WF\\WaspFiber.exe" (call ))' in _bat and _bat.index(":fechou") < _bat.index(":troca")
       and 'start "" "C:\\WF\\WaspFiber.exe"' in _bat and "timeout" not in _bat and "find" not in _bat,
       "o .bat espera o .exe ser liberado antes de trocar")
_amb = _atu.ambiente_limpo()
checar("PYINSTALLER_RESET_ENVIRONMENT" not in _amb, "fora do .exe o ambiente fica igual")


print("== ids de fusao e de modulo nao repetem (arquivo sem contador) ==")
z = Rede()
zd1 = z.add_equipamento("DIO Z1", TIPO_DIO, 12)
zd2 = z.add_equipamento("DIO Z2", TIPO_DIO, 12)
for _n in (1, 2, 3):
    z.criar_fusao(zd1.id, "T", _n, zd2.id, "T", _n)
z.remover_fusao("FUS-0001")
_dz = z.to_dict()
del _dz["_contador_fusao"]                 # arquivo antigo / editado a mao
z2 = Rede.from_dict(_dz)
_fz = z2.criar_fusao(zd1.id, "T", 4, zd2.id, "T", 4)
checar(len(z2.fusoes) == 3 and _fz.id not in ("FUS-0002", "FUS-0003"),
       "fusao nova nao sobrescreve uma que ja existe", sorted(z2.fusoes))
_dz2 = z2.to_dict()
_dz2["_contador_fusao"] = 1                # contador defasado
z3 = Rede.from_dict(_dz2)
checar(len(z3.fusoes) == 3 and z3.criar_fusao(zd1.id, "T", 5, zd2.id, "T", 5).id not in _dz2["fusoes"]
       and len(z3.fusoes) == 4, "contador defasado tambem nao repete id")
za = z.add_equipamento("CTO Z", TIPO_ACOMODADOR)
_s1 = za.add_splitter("1x8")
_s2 = za.add_splitter("1x8")
_s3 = za.add_splitter("1x8")
z.remover_modulo(za.id, _s1.id)
_dz = z.to_dict()
for _e in _dz["equipamentos"]:
    _e.pop("_contador_modulo", None)
z4 = Rede.from_dict(_dz)
_za4 = z4.equipamentos[za.id]
_novo = _za4.add_splitter("1x2")
checar(len(_za4.modulos) == 3 and _za4.modulos[_s3.id].num_portas == _s3.num_portas
       and _novo.id not in (_s2.id, _s3.id),
       "splitter novo nao substitui um que ja existe", sorted(_za4.modulos))

print("== PDF: linha maior que a pagina nao some ==")
import waspfiber as _wf
_pgs = _wf._paginas_de_tabela("T", COLUNAS_PENDENCIAS,
                              [["AVISO", "Gigante", "Z" * 6000, "fim"], ["INFO", "Seguinte", "b", "c"]])
_txt = "\n".join("\n".join(p.ops) for p in _pgs)
checar("Gigante" in _txt and "..." in _txt and "Seguinte" in _txt,
       "linha alta demais sai cortada com '...', e a seguinte tambem sai", len(_pgs))
_rr = Rede()
for _i in range(250):
    _rr.add_equipamento("CTO", TIPO_ACOMODADOR)
_rep = [l for l in linhas_pendencias(_rr) if l[1] == "Nome repetido"]
checar(_rep and "+240" in _rep[0][3] and _rep[0][3].count(",") == 9,
       "'Nome repetido' lista so 10 ids + o resto", _rep and _rep[0][3][-40:])
_txt = "\n".join("\n".join(p.ops) for p in
                 _wf._paginas_de_tabela("P", COLUNAS_PENDENCIAS, linhas_pendencias(_rr)))
checar("Nome repetido" in _txt, "'Nome repetido' aparece no PDF")

print("== duplicar copia tudo de cada porta ==")
_rd = Rede()
_d = _rd.add_equipamento("DIO-01", TIPO_DIO, 4)
_rd.definir_tipo_porta(_d.id, "F", 2, DUPLEX)
_rd.definir_conector(_d.id, "F", 3, "LC", "UPC")
_a = _rd.add_equipamento("CTO-01", TIPO_ACOMODADOR)
_sp = _a.add_splitter("1x8")
_rd.definir_conector(_a.id, _sp.id, 2, "LC", "UPC")
_o = _rd.add_equipamento("OLT-01", "OLT")
_pl = _o.add_placa("GPON-16")
_rd.definir_conector(_o.id, _pl.id, 1, "SC", "APC")
_pl.portas[2].potencia = 5.0
_dif = []
for _eq in (_d, _a, _o):
    _cp = _rd.duplicar_equipamento(_eq.id)
    for _m0, _m1 in zip(_eq.modulos.values(), _cp.modulos.values()):
        for _n, _p0 in _m0.portas.items():
            for _at in ("tipo_gbic", "conector", "polimento", "potencia"):
                if getattr(_p0, _at) != getattr(_m1.portas[_n], _at):
                    _dif.append((_eq.nome, _m0.nome, _n, _at))
checar(not _dif, "copia leva duplex, conector, polimento e potencia de todas as portas", _dif[:5])

print("== coordenadas: links e formatos que faltavam ==")
lc = mapa.ler_coordenada
checar(lc("https://www.google.com/maps/place/-23.5505,-46.6333/@-23.5480,-46.6400,15z")
       == (-23.5505, -46.6333), "link /place/lat,lon vale mais que o centro (@)")
_p = lc("https://www.google.com/maps/place/23%C2%B033'01.8%22S+46%C2%B038'00.0%22W/@-23.6,-46.7,17z")
checar(_p and abs(_p[0] + 23.5505) < 1e-4 and abs(_p[1] + 46.633333) < 1e-4,
       "link /place/ com DMS vale mais que o @", _p)
checar(lc("https://www.google.com/maps/dir/-23.0,-46.0/-23.5505,-46.6333/@-23.3,-46.3,10z") is None,
       "link de rota (/maps/dir/) nao devolve o centro da tela")
checar(lc("https://www.google.com/maps?q=loc:-23.5505,-46.6333") == (-23.5505, -46.6333), "?q=loc:")
checar(lc("geo:-23.5505,-46.6333") == (-23.5505, -46.6333), "geo:lat,lon")
checar(lc("\u221223.5505, \u221246.6333") == (-23.5505, -46.6333), "sinal de menos U+2212")
checar(lc("-23.550520°, -46.633308°") == (-23.55052, -46.633308), "decimal com ° no fim")
checar(lc("-23,5505, -46,6333") == (-23.5505, -46.6333), "virgula decimal separada por virgula")
checar(lc("-23,5505 -46,6333") == (-23.5505, -46.6333), "virgula decimal separada por espaco")
_p = lc("23°33.03'S 46°38.0'W")
checar(_p and abs(_p[0] + 23.5505) < 1e-6 and abs(_p[1] + 46.633333) < 1e-5, "DMS com minutos decimais", _p)
_p = lc("S 23° 33' 01.8\" W 46° 38' 00.0\"")
checar(_p and abs(_p[0] + 23.5505) < 1e-6 and abs(_p[1] + 46.633333) < 1e-5, "hemisferio antes do numero", _p)
checar(lc("23 75 99 S 46 38 0 W") is None and lc("23°33'75\"S 46°38'00\"W") is None,
       "minutos/segundos >= 60 nao valem")
checar(lc("-95, 10") is None and lc("10, 190") is None, "lat/lon fora da faixa nao valem")

print("== potencia: entrada, formato e perdas ==")
import types as _types
_ler_pot = lambda txt: DialogRastreio._potencia_informada(
    _types.SimpleNamespace(e_potencia=_types.SimpleNamespace(get=lambda: txt)))
checar([_ler_pot(t) for t in ("nan", "inf", "-inf", "99", "-41")] == [None] * 5,
       "potencia: nan, inf e fora de -40..+30 nao valem")
checar(_ler_pot("\u22123,5") == -3.5 and _ler_pot("+5 DBM") == 5.0 and _ler_pot("2,5dBm") == 2.5,
       "potencia: aceita U+2212, virgula e 'dBm' em qualquer caixa")
checar(formatar_dbm(-0.04) == "+0,0 dBm" and formatar_dbm(-6.44) == "-6,4 dBm",
       "formatar_dbm nao mostra '-0,0'", formatar_dbm(-0.04))
checar(classificar_potencia(float("nan")) is None, "nan nao e classificado como ok")
checar(PERDA_SPLITTER_DB["1x2"] == 3.7 and PERDA_SPLITTER_DB["1x4"] == 7.3
       and PERDA_SPLITTER_DB.get("1x32") == 17.1 and PERDA_SPLITTER_DB.get("1x64") == 20.5,
       "perdas tipicas de splitter, com 1x32 e 1x64")
_ac = Rede().add_equipamento("CTO-32", TIPO_ACOMODADOR)
try:
    _ok32 = _ac.add_splitter("1x32").num_portas == 33 and _ac.add_splitter("1x64").num_portas == 65
except ValueError as _erro:
    _ok32 = False
checar(_ok32, "splitter 1x32 e 1x64 com ENT + saidas")

print("== SVG com caractere de controle no nome ==")
import xml.etree.ElementTree as _ET
_rs = Rede()
_rs.add_equipamento("Cabo\x0bvt\x01", TIPO_CABO, 2)
exportar_svg(montar_cena(_rs), PASTA_TESTE + "/t_controle.svg")
try:
    _ET.parse(PASTA_TESTE + "/t_controle.svg")
    _ok_svg = True
except _ET.ParseError as _erro:
    _ok_svg = _erro
checar(_ok_svg is True, "SVG continua XML valido com \\x0b no nome", _ok_svg)

print("== cores ABNT com mais de 12 fibras por tubo / 12 tubos ==")
checar(cor_fibra(13, 24)[0] == "verde (anel)" and cor_fibra(1, 24)[0] == "verde"
       and cor_fibra(13, 24)[1] == cor_fibra(1, 24)[1], "fibra 13 de tubo de 24 = verde (anel)",
       cor_fibra(13, 24))
checar(tubo_da_fibra(145)[:2] == (13, "verde (anel)") and tubo_da_fibra(1)[1] == "verde",
       "tubo 13 = verde (anel)", tubo_da_fibra(145))
_rc = Rede()
_cb = _rc.add_equipamento("CABO-48", TIPO_CABO, 48, fibras_por_tubo=24)
checar(_rc.nome_porta(_cb.id, "A", 37) == "CABO-48 fibra 37 (tubo 2 amarelo, verde (anel)) ponta A",
       "nome da fibra diz o tubo e o anel", _rc.nome_porta(_cb.id, "A", 37))
_cb12 = _rc.add_equipamento("CABO-12", TIPO_CABO, 12)
checar(_rc.nome_porta(_cb12.id, "A", 5) == "CABO-12 fibra 5 (vermelho) ponta A",
       "cabo de um tubo so continua com o nome curto", _rc.nome_porta(_cb12.id, "A", 5))

print("== splitters desbalanceados 1x2 ==")
_esperado = {"1x2 1/99": (20.0, 0.3), "1x2 5/95": (13.7, 0.4), "1x2 10/90": (10.5, 0.6),
             "1x2 15/85": (8.7, 0.9), "1x2 20/80": (7.4, 1.1), "1x2 25/75": (6.4, 1.4),
             "1x2 30/70": (5.6, 1.7), "1x2 35/65": (4.9, 2.1), "1x2 40/60": (4.3, 2.5),
             "1x2 45/55": (3.8, 2.9)}
_tipos = list(TIPOS_SPLITTER)
checar(_tipos[:8] == ["1x2", "1x4", "1x8", "1x16", "1x32", "1x64", "1x8 - CTO", "1x16 - CTO"]
       and _tipos[8:] == list(_esperado), "lista: balanceados primeiro, depois os desbalanceados",
       _tipos)
_ok_todos = True
for _tipo, (_p1, _p2) in _esperado.items():
    _rd = Rede()
    _ad = _rd.add_equipamento("Acomodador", TIPO_ACOMODADOR)
    _sd = _ad.add_splitter(_tipo)
    _a, _b = PERCENTUAIS_SPLITTER[_tipo]
    _ok_todos = _ok_todos and (
        _sd.eh_splitter() and _sd.num_portas == 3 and _a < _b and _a + _b == 100
        and _rd.rotulo_porta(_ad.id, _sd.id, 1) == "ENT"
        and _rd.rotulo_porta(_ad.id, _sd.id, 2) == "S1 %d%%" % _a
        and _rd.rotulo_porta(_ad.id, _sd.id, 3) == "S2 %d%%" % _b
        and perda_splitter(_tipo, 2) == _p1 and perda_splitter(_tipo, 3) == _p2
        and conector_padrao(TIPO_ACOMODADOR, _tipo) == ("SC", "APC"))
checar(_ok_todos, "os 10 desbalanceados: ENT + 2 saidas, rotulos S1 x% / S2 y%, perda por saida")
checar(perda_splitter("1x8", 5) == 10.5 and perda_splitter("1x2", 2) == 3.7
       and perda_splitter("tipo-novo", 2) == 0.0 and perda_splitter("1x2 10/90", 1) == 0.0,
       "perda_splitter: balanceado igual em toda saida, tipo desconhecido 0")
checar(all(k in PERDA_SPLITTER_DB for k in ("1x2", "1x4", "1x8", "1x16", "1x32", "1x64"))
       and not any(k in PERDA_SPLITTER_DB for k in _esperado),
       "PERDA_SPLITTER_DB continua so com os balanceados")

# rastreio: OLT 5 dBm -> DIO -> cabo -> 1x2 10/90; S1 (10%) e S2 (90%) perdem diferente
_rd = Rede()
_olt = _rd.add_equipamento("OLT", "OLT")
_pl = _olt.add_placa("GPON-16")
_cab = _rd.add_equipamento("Cabo", TIPO_CABO, 12)
_ad = _rd.add_equipamento("Acomodador", TIPO_ACOMODADOR)
_sd = _ad.add_splitter("1x2 10/90")
_s8 = _ad.add_splitter("1x8")
_rd.criar_fusao(_olt.id, _pl.id, 1, _cab.id, "A", 1)
_rd.criar_fusao(_cab.id, "B", 1, _ad.id, _sd.id, 1)
_rd.criar_fusao(_ad.id, _sd.id, 3, _ad.id, _s8.id, 1)        # passagem alimenta um 1x8
_rd.definir_potencia(_olt.id, _pl.id, 1, 5.0)
_arv = rastrear_caminho(_rd, (_olt.id, _pl.id, 1), 5.0)
_por_chave = {}
_pilha = [_arv]
while _pilha:
    _no = _pilha.pop()
    _por_chave[_no["chave"]] = _no
    _pilha.extend(_no["filhos"])
_n1 = _por_chave.get((_ad.id, _sd.id, 2))
_n2 = _por_chave.get((_ad.id, _sd.id, 3))
checar(_n1 is not None and abs(_n1["perda"] - 10.5) < 1e-9 and abs(_n1["perda_acum"] - 10.7) < 1e-9,
       "rastreio pela S1 (10%) perde 10,5 dB", _n1 and (_n1["perda"], _n1["perda_acum"]))
checar(_n2 is not None and abs(_n2["perda"] - 0.6) < 1e-9 and abs(_n2["perda_acum"] - 0.8) < 1e-9,
       "rastreio pela S2 (90%) perde 0,6 dB", _n2 and (_n2["perda"], _n2["perda_acum"]))
_n8 = _por_chave.get((_ad.id, _s8.id, 9))
checar(_n8 is not None and abs(_n8["perda_acum"] - (0.1 * 3 + 0.6 + 10.5)) < 1e-9,
       "S2 -> 1x8 soma 0,6 + 10,5 dB", _n8 and _n8["perda_acum"])
checar("S1 10%" in _n1["nome"] and "S2 90%" in _n2["nome"], "nome da porta no rastreio diz o %",
       (_n1["nome"], _n2["nome"]))
_pot = calcular_potencias(_rd)["portas"]
checar(abs(_pot[(_ad.id, _sd.id, 2)] - (5.0 - 10.7)) < 1e-9
       and abs(_pot[(_ad.id, _sd.id, 3)] - (5.0 - 0.8)) < 1e-9, "potencias calculadas por saida")
# subindo: da S1 ate a ENT tambem vale a perda da S1
_sobe = rastrear_caminho(_rd, (_ad.id, _sd.id, 2), None)
_ent = [f for f in _sobe["filhos"] if f["chave"] == (_ad.id, _sd.id, 1)]
checar(_ent and abs(_ent[0]["perda"] - 10.5) < 1e-9, "subindo pela S1 ate a ENT: 10,5 dB")
checar(any(a.get("chave") == (_ad.id, _sd.id, 2) for a in buscar(_rd, "Acomodador 1")),
       "busca 'Acomodador 1' acha a S1 do desbalanceado")

# trocar o tipo: balanceado <-> desbalanceado (mesma regra de portas)
_rd.editar_modulo(_ad.id, _sd.id, novo_tipo="1x2 30/70")
checar(_sd.tipo == "1x2 30/70" and _sd.num_portas == 3
       and _rd.rotulo_porta(_ad.id, _sd.id, 3) == "S2 70%" and len(_rd.fusoes) == 3,
       "1x2 10/90 -> 1x2 30/70 mantem as fusoes")
_rd.editar_modulo(_ad.id, _sd.id, novo_tipo="1x2")
checar(_sd.tipo == "1x2" and _rd.rotulo_porta(_ad.id, _sd.id, 2) == "S1",
       "desbalanceado -> 1x2 balanceado volta pro rotulo S1")
_rd.editar_modulo(_ad.id, _s8.id, novo_tipo="1x2 20/80")      # so a ENT tem fusao
checar(_s8.num_portas == 3 and _rd.rotulo_porta(_ad.id, _s8.id, 2) == "S1 20%",
       "1x8 (so ENT fundida) -> 1x2 20/80")
_rd.editar_modulo(_ad.id, _s8.id, novo_tipo="1x8")
checar(_s8.num_portas == 9 and _rd.rotulo_porta(_ad.id, _s8.id, 9) == "S8", "e volta pra 1x8")
_r4 = Rede()
_a4 = _r4.add_equipamento("Acomodador", TIPO_ACOMODADOR)
_x4 = _a4.add_splitter("1x4")
_c4 = _r4.add_equipamento("Cabo", TIPO_CABO, 12)
_r4.criar_fusao(_a4.id, _x4.id, 5, _c4.id, "A", 1)          # S4 ocupada
try:
    _r4.editar_modulo(_a4.id, _x4.id, novo_tipo="1x2 5/95")
    checar(False, "1x4 com S4 fundida nao pode virar 1x2 5/95")
except ValueError:
    checar(True, "1x4 com S4 fundida nao pode virar 1x2 5/95")
_rd.editar_modulo(_ad.id, _sd.id, novo_tipo="1x2 1/99")

# salvar/abrir e exportacoes
_rd.salvar(PASTA_TESTE + "/t_desbal.json")
_volta = Rede.carregar(PASTA_TESTE + "/t_desbal.json")
_m = _volta.equipamentos[_ad.id].modulos[_sd.id]
checar(_m.tipo == "1x2 1/99" and _m.num_portas == 3 and _m.eh_splitter()
       and _volta.rotulo_porta(_ad.id, _sd.id, 2) == "S1 1%", "desbalanceado sobrevive salvar/abrir")
_cd = montar_cena(_volta)
checar(any(i.get("s") == "S2 99%" for i in _cd.itens if i.get("t") == "texto"),
       "desenho mostra 'S2 99%' na saida")
exportar_svg(_cd, PASTA_TESTE + "/t_desbal.svg")
_ET.parse(PASTA_TESTE + "/t_desbal.svg")
escrever_pdf([pagina_do_diagrama(_cd)], PASTA_TESTE + "/t_desbal.pdf")
exportar_relatorio_pdf(_volta, _cd, PASTA_TESTE + "/t_desbal_rel.pdf")
exportar_relatorio_csv(_volta, PASTA_TESTE + "/t_desbal.csv")
checar(os.path.getsize(PASTA_TESTE + "/t_desbal.pdf") > 1000
       and os.path.getsize(PASTA_TESTE + "/t_desbal_rel.pdf") > 1000
       and "S1 1%" in open(PASTA_TESTE + "/t_desbal.csv", encoding="utf-8-sig").read(),
       "SVG, PDF, relatorio e CSV com desbalanceado")
pendencias(_volta)

print("== poste (B1.8) ==")
import waspfiber_kml as kml
checar(mapa.normalizar_local({"tipo": "CTO", "poste": " poste-1 "})["poste"] == "poste-1"
       and mapa.normalizar_local({"tipo": "POP", "poste": "poste-1"})["poste"] == ""
       and mapa.normalizar_local({"tipo": "FALHA", "poste": "poste-1"})["poste"] == "",
       "so CEO, CTO e Reserva ficam presas em poste")
_postes = [{"id": "p1", "nome": "Poste 12", "lat": -7.0, "lon": -35.0},
           {"id": "p2", "nome": "Poste 13", "lat": -7.001, "lon": -35.0}]
checar(kml.poste_do_ponto({"poste": "poste 13", "lat": -7.0, "lon": -35.0}, _postes) == "p2",
       "KMZ: o nome do poste (wasp_poste) vale primeiro")
checar(kml.poste_do_ponto({"lat": -7.00001, "lon": -35.00001}, _postes) == "p1"
       and kml.poste_do_ponto({"lat": -7.0005, "lon": -35.0}, _postes) == "",
       "KMZ: sem nome, so o poste a ate 3 m")
checar([kml.adivinhar_tipo(n) for n in ("Poste 33", "PST-12", "CTO Poste 33", "Reserva poste 4")]
       == ["POSTE", "POSTE", "CTO", "RESERVA"], "adivinha Poste pelo nome sem roubar CTO/Reserva")
_it = [{"id": "p", "tipo": "POSTE", "titulo": "P", "lat": -7.0, "lon": -35.0, "tem_coordenada": True},
       {"id": "c", "tipo": "CTO", "titulo": "C", "poste": "p", "tem_coordenada": False},
       {"id": "x", "tipo": "POP", "titulo": "X", "poste": "p", "tem_coordenada": False}]
resolver_postes(_it)
checar(_it[1]["lat"] == -7.0 and _it[2]["poste"] == "" and [e["id"] for e in _it[0]["no_poste"]] == ["c"],
       "resolver_postes no programa (servidor antigo)")
_it = [{"id": "p", "tipo": "POSTE", "titulo": "P", "lat": -7.0, "lon": -35.0, "tem_coordenada": True},
       {"id": "c", "tipo": "CTO", "titulo": "C", "lat": -7.00001, "lon": -35.00001, "tem_coordenada": True},
       {"id": "f", "tipo": "FALHA", "titulo": "F", "lat": -7.0, "lon": -35.0, "tem_coordenada": True},
       {"id": "l", "tipo": "CEO", "titulo": "L", "lat": -7.001, "lon": -35.0, "tem_coordenada": True}]
resolver_postes(_it)
checar([e["id"] for e in _it[0]["no_local"]] == ["c", "f"] and _it[1]["junto_de"] == "p"
       and _it[3]["junto_de"] == "" and _it[1]["poste"] == "" and len(no_lugar_do_poste(_it[0])) == 2,
       "sem vinculo mas no mesmo lugar do poste: o poste conta e lista (longe nao)")

print("== B1.9: KML (virgula com espaco, controle, wasp_equipamentos) ==")
_kml_txt = ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2">'
            '<Document><name>T</name><Placemark><name>CTO 1</name><Point>'
            '<coordinates>-35.5, -7.25, 0</coordinates></Point></Placemark>'
            '<Placemark><name>L</name><LineString><coordinates>-35.1 , -7.1  -35.2, -7.2</coordinates>'
            '</LineString></Placemark></Document></kml>')
with open(PASTA_TESTE + "/b19_espaco.kml", "w", encoding="utf-8") as _fp:
    _fp.write(_kml_txt)
_lido = kml.ler(PASTA_TESTE + "/b19_espaco.kml")
checar(len(_lido["pontos"]) == 1 and _lido["pontos"][0]["lat"] == -7.25 and _lido["pontos"][0]["lon"] == -35.5
       and len(_lido["linhas"]) == 1 and _lido["linhas"][0]["pontos"] == [[-7.1, -35.1], [-7.2, -35.2]],
       "KML: 'lon, lat' com espaco depois da virgula", _lido["pontos"][:1])
# <kml><Document/> vazio (Element sem filhos e 'falso'): o titulo vem do Document mesmo assim
with open(PASTA_TESTE + "/b19_vazio.kml", "w", encoding="utf-8") as _fp:
    _fp.write('<kml xmlns="http://www.opengis.net/kml/2.2"><Folder><name>Pasta</name></Folder></kml>')
checar(kml.ler(PASTA_TESTE + "/b19_vazio.kml")["titulo"] == "Pasta", "KML: Folder sem filhos e achado (is not None)")
_itens = [{"tipo": "POSTE", "nome": "Poste\x01 7\x0b", "lat": -7.0, "lon": -35.0, "obs": "a\x00b",
           "no_poste": ["CTO 77", "Reserva 3"]},
          {"tipo": "CTO", "nome": "CTO 77", "lat": -7.0, "lon": -35.0}]
kml.escrever(PASTA_TESTE + "/b19_ida.kmz", "Ida\x02", _itens, [])
_volta = kml.ler(PASTA_TESTE + "/b19_ida.kmz")      # leria com ParseError se tivesse controle
_pst = [p for p in _volta["pontos"] if p["tipo"] == "POSTE"][0]
_cto = [p for p in _volta["pontos"] if p["tipo"] == "CTO"][0]
checar(_pst["nome"] == "Poste 7" and _volta["titulo"] == "Ida", "KML: caracteres de controle saem na exportacao",
       _pst["nome"])
checar(_pst["no_poste"] == ["CTO 77", "Reserva 3"] and _cto["no_poste"] == [],
       "KML: wasp_equipamentos volta no import", _pst["no_poste"])
_postes19 = [{"id": "pp", "nome": _pst["nome"], "lat": 1.0, "lon": 1.0, "no_poste": _pst["no_poste"]}]
checar(kml.poste_do_ponto(dict(_cto, poste=""), _postes19) == "pp",
       "KML: ida e volta mantem a CTO presa no poste (pela lista do poste)")

print("== B1.9: servidor fora (5xx/429) conta como sem conexao ==")
import io as _io
import threading as _th
import urllib.error as _ue
import waspfiber_nuvem as nv
for _cod in (502, 503, 504, 429):
    _e = nv._erro_http(_ue.HTTPError("http://x", _cod, "x", {}, _io.BytesIO(b"<html>bad gateway</html>")))
    checar(_e.sem_conexao and _e.temporario and _e.status == _cod, "HTTP %d -> temporario" % _cod)
_e = nv._erro_http(_ue.HTTPError("http://x", 500, "x", {}, _io.BytesIO(b'{"erro": "falhou"}')))
checar(not _e.sem_conexao and _e.status == 500, "500 continua erro (nao prende a fila)")
_e = nv._erro_http(_ue.HTTPError("http://x", 409, "x", {}, _io.BytesIO(b'{"erro": "conflito"}')))
checar(not _e.sem_conexao and str(_e) == "conflito", "409 continua sendo erro de verdade")


class _ConexaoFalsa:
    def __init__(self, erros):
        self.erros, self.enviadas, self.salvos = list(erros), [], []
        self.antes_de_salvar = None

    def enviar_imagem(self, bruto):
        if self.erros:
            raise self.erros.pop(0)
        self.enviadas.append(bruto)

    def salvar(self, cid, did, conteudo, versao_base, forcar=False):
        if self.antes_de_salvar:
            self.antes_de_salvar()
        self.salvos.append((did, versao_base))
        return {"versao": "v-nova"}


_png = b"\x89PNG\r\n\x1a\n" + b"b19" * 50
_iid = nv.guardar_imagem_local(_png, enviar_depois=True)
for _err in (nv.ErroServidor("x", 503, temporario=True), nv.ErroServidor("x", 429, temporario=True),
             nv.ErroServidor("timeout", sem_conexao=True)):
    checar(nv.enviar_imagens_pendentes(_ConexaoFalsa([_err])) is False and _iid in nv.imagens_pendentes(),
           "imagem: %s deixa a marca pra tentar de novo" % (_err.status or "timeout"))
_av = []
checar(nv.enviar_imagens_pendentes(_ConexaoFalsa([nv.ErroServidor("grande", 413)]), _av)
       and _iid in nv.imagens_pendentes() and _av and "grande demais" in _av[0],
       "imagem: 413 avisa e deixa a marca", _av)
checar(nv.enviar_imagens_pendentes(_ConexaoFalsa([nv.ErroServidor("invalida", 400)]))
       and _iid in nv.imagens_pendentes(), "imagem: 4xx com a copia boa nao perde a marca")
_cf = _ConexaoFalsa([])
checar(nv.enviar_imagens_pendentes(_cf) and _iid not in nv.imagens_pendentes() and _cf.enviadas == [_png],
       "imagem: so sai da fila depois de subir")

print("== B1.9: fila x sincronizacao (nao apaga o que foi regravado) ==")
nv.enfileirar("cid", "d1", {"n": 1}, "v1", "D1")
_cf = _ConexaoFalsa([])
_cf.antes_de_salvar = lambda: nv.enfileirar("cid", "d1", {"n": 2}, "v1", "D1")   # salvou de novo no meio
_res = nv.enviar_pendentes(_cf)
_fila = nv.pendentes()
checar(len(_fila) == 1 and _fila[0]["conteudo"] == {"n": 2} and _fila[0]["versao_base"] == "v-nova",
       "regravado durante o envio: fica na fila, partindo da versao que acabou de subir",
       [(_i["conteudo"], _i["versao_base"]) for _i in _fila])
_cf.antes_de_salvar = None
nv.enviar_pendentes(_cf)
checar(nv.pendentes() == [] and _cf.salvos[-1] == ("d1", "v-nova"), "na proxima rodada sobe e sai da fila")
checar(isinstance(nv.TRAVA_FILA, type(_th.Lock())), "a fila tem trava compartilhada")

print("== B1.9: token da sessao protegido (DPAPI) ==")
import json as _js
import sys as _sys
_arq_sessao = os.path.join(nv._pasta_programa(), "servidor.json")
with open(_arq_sessao, "w", encoding="utf-8") as _fp:       # formato antigo: texto puro
    _js.dump({"usuario": "u", "token": "TOKEN-SECRETO-123", "dispositivos": {"http://s": "DISP-456"}}, _fp)
_ss = nv.ler_sessao()
checar(_ss.get("token") == "TOKEN-SECRETO-123" and _ss["dispositivos"]["http://s"] == "DISP-456",
       "token antigo em texto puro continua valendo")
_bruto = open(_arq_sessao, encoding="utf-8").read()
if _sys.platform == "win32":
    checar("TOKEN-SECRETO-123" not in _bruto and "DISP-456" not in _bruto and nv.PREFIXO_DPAPI in _bruto,
           "e foi regravado cifrado (DPAPI)")
    checar(nv.ler_sessao().get("token") == "TOKEN-SECRETO-123", "cifrado le de volta")
    _bag = _js.load(open(_arq_sessao, encoding="utf-8"))
    _bag["token"] = nv.PREFIXO_DPAPI + "bGl4bw=="              # de outro usuario/PC
    with open(_arq_sessao, "w", encoding="utf-8") as _fp:
        _js.dump(_bag, _fp)
    checar("token" not in nv.ler_sessao(), "token que nao decifra some (pede login)")
else:
    checar("TOKEN-SECRETO-123" in _bruto, "fora do Windows fica em texto puro")
os.remove(_arq_sessao)

print("== B1.9: recuperacao atomica, .bak e uma por janela ==")
import waspfiber as _wf19
_r19 = rede_exemplo()
checar(gravar_autosave(_r19, "a") and gravar_autosave(_r19, "b"), "grava duas vezes")
_cam = caminho_autosave()
checar(os.path.exists(_cam + ".bak") and not os.path.exists(_cam + ".tmp"), "guarda a anterior em .bak")
with open(_cam, "w", encoding="utf-8") as _fp:
    _fp.write('{"equipamentos": [')                         # cortado no meio
_rr19, _info19 = ler_autosave()
checar(_rr19 is not None and len(_rr19.equipamentos) == 7 and _info19.get("arquivo") == "a",
       "principal estragada: le a .bak", _info19)
apagar_autosave()
checar(not os.path.exists(_cam) and not os.path.exists(_cam + ".bak"), "apagar leva a .bak junto")
_orfao = os.path.join(pasta_do_programa(), "recuperacao-999999.json")
_vivo = os.path.join(pasta_do_programa(), "recuperacao-%d.json" % os.getpid())
for _c in (_orfao, _vivo):
    with open(_c, "w", encoding="utf-8") as _fp:
        _js.dump(_r19.to_dict(), _fp)
_orf = autosaves_orfaos()
checar(_orfao in _orf and _vivo not in _orf, "recuperacao de janela que fechou e oferecida; a de janela viva nao",
       _orf)
checar(processo_vivo(os.getpid()) and not processo_vivo(999999), "confere se o processo existe")
_wf19._ARQUIVO_AUTOSAVE = "recuperacao-%d.json" % os.getpid()   # como a 2a janela
gravar_autosave(_r19, "seg")
checar(caminho_autosave() == _vivo and os.path.exists(os.path.join(pasta_do_programa(), "recuperacao-999999.json")),
       "segunda janela grava no arquivo dela")
apagar_autosave()
checar(not os.path.exists(_vivo) and os.path.exists(_orfao), "e apaga so o dela")
_wf19._ARQUIVO_AUTOSAVE = "recuperacao.json"
apagar_autosave(_orfao)
checar(instancia_unica("Local\\WaspFiber-Teste-%d" % os.getpid()) is True
       and caminho_autosave().endswith("recuperacao.json"), "primeira instancia fica com recuperacao.json")
liberar_instancia()

print("== B1.9: erros inesperados no erros.log ==")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="waspfiber_local_")
try:
    raise ValueError("erro de teste b19")
except ValueError:
    import sys as _s2
    _cl = registrar_erro(*_s2.exc_info(), onde="teste")
checar(_cl and "erro de teste b19" in open(_cl, encoding="utf-8").read() and _cl.endswith("erros.log"),
       "traceback gravado em erros.log", _cl)
with open(_cl, "a", encoding="utf-8") as _fp:
    _fp.write("x" * (LIMITE_LOG_ERROS + 10))
registrar_erro(RuntimeError, RuntimeError("depois"), None)
checar(os.path.exists(_cl + ".1") and os.path.getsize(_cl) < 10000, "erros.log gira em ~1 MB")

print("== B1.9: atualizacao so do mesmo servidor, por HTTPS, com tamanho ==")
import waspfiber_atualizar as _atu19
checar(_atu19.url_do_download("https://srv.exemplo.net", {"url": "/versoes/W.exe"})
       == "https://srv.exemplo.net/versoes/W.exe", "caminho relativo no servidor HTTPS")
for _u, _why in (("https://outro.net/W.exe", "outro host"), ("http://srv.exemplo.net/W.exe", "sem https"),
                 ("//outro.net/W.exe", "host escondido"), ("versoes/W.exe", "sem barra")):
    try:
        _atu19.url_do_download("https://srv.exemplo.net", {"url": _u})
        checar(False, "recusa %s" % _why)
    except _atu19.ErroAtualizacao:
        checar(True, "recusa %s" % _why)
try:
    _atu19.url_do_download("http://srv.exemplo.net:8765", {"url": "/v/W.exe"})
    checar(False, "servidor http fora do computador e recusado")
except _atu19.ErroAtualizacao:
    checar(True, "servidor http fora do computador e recusado")
checar(_atu19.url_do_download("http://127.0.0.1:8765", {"url": "/v/W.exe"}) == "http://127.0.0.1:8765/v/W.exe",
       "http so no proprio computador (testes)")
try:
    _atu19.baixar("https://srv.exemplo.net", {"arquivo": "W.exe", "url": "/W.exe", "sha256": "0" * 64},
                  pasta=PASTA_TESTE)
    checar(False, "sem tamanho nao baixa")
except _atu19.ErroAtualizacao:
    checar(True, "sem tamanho nao baixa")
_bat19 = _atu19.script_de_troca(r"C:\tmp\novo.exe", r"C:\WF\WaspFiber.exe", r"C:\WF\WaspFiber.exe")
_desiste = _bat19[_bat19.index(":preso"):]
checar("geq 180" in _bat19 and "troca-falhou.txt" in _desiste and "MessageBox" in _desiste
       and 'start "" "C:\\WF\\WaspFiber.exe"' not in _desiste.split(":desiste")[0],
       "o .bat espera mais e, se o .exe continua preso, avisa em vez de reabrir calado")
_pasta_falha = tempfile.mkdtemp(prefix="waspfiber_atu_")
checar(_atu19.falha_da_ultima_troca(_pasta_falha) is None, "sem marca, sem aviso")
open(os.path.join(_pasta_falha, _atu19.NOME_FALHA_TROCA), "w").close()
checar(_atu19.falha_da_ultima_troca(_pasta_falha) and _atu19.falha_da_ultima_troca(_pasta_falha) is None,
       "a marca da troca que falhou vira aviso uma vez so")
checar("--noupx" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_windows.bat"),
                          encoding="utf-8").read(), "exe sem UPX (antivirus)")
checar(VERSAO == "B1.12", "versao B1.12")
checar(_atu19.e_mais_nova(VERSAO, "B1.11") and not _atu19.e_mais_nova("B1.11", VERSAO),
       "o atualizador reconhece B1.12 como mais nova que B1.11")

print()
if FALHAS:
    print("!! %d FALHA(S): %s" % (len(FALHAS), "; ".join(FALHAS)))
    raise SystemExit(1)
print("TODOS OS TESTES PASSARAM")
