"""Testa a interface de verdade num display virtual: cliques, arraste, zoom,
desfazer, busca, lote, duplicar, organizar, pendencias e exportacoes.
Rodar:  xvfb-run -a python teste_gui.py"""
import os
import sys
import types
import tkinter.messagebox as mb
import tkinter.simpledialog as sd

import tempfile
import webbrowser

# configuracao do programa (autosave, cache do mapa) numa
# pasta descartavel: o teste nao mexe no que a pessoa usa de verdade
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="waspfiber_appdata_")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="waspfiber_localappdata_")   # B1.9: erros.log

import waspfiber as fttx
from waspfiber import App

PASTA = tempfile.mkdtemp(prefix="waspfiber_teste_").replace("\\", "/")
FALHAS = []


def checar(condicao, descricao, detalhe=""):
    print("  %s %s%s" % ("[ok]  " if condicao else "[FALHOU]", descricao,
                         ("  -> " + str(detalhe)) if detalhe else ""))
    if not condicao:
        FALHAS.append(descricao)


# nada pode abrir um dialogo modal esperando resposta humana
fttx.apagar_autosave()
_recuperar_original = App._oferecer_recuperacao
App._oferecer_recuperacao = lambda self: None
mb.askyesnocancel = lambda *a, **k: False      # "descartar" nos avisos de nao salvo
mb.askyesno = lambda *a, **k: True
mb.showinfo = lambda *a, **k: None
mb.showwarning = lambda *a, **k: None
mb.showerror = lambda *a, **k: None
fttx.perguntar_texto = lambda *a, **k: "TESTE"

# servidor WaspFiber de teste, aqui mesmo (sem internet)
import threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "servidor"))
import waspfiber_servidor as ws
# B1.9: sem SMTP configurado (aqui), conta nova fica pendente para o gestor aprovar
_dados_srv = tempfile.mkdtemp(prefix="waspfiber_dados_")
srv = ws.criar_servidor(_dados_srv, "127.0.0.1", 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL_SRV = "http://127.0.0.1:%d" % srv.server_address[1]
srv.RequestHandlerClass.armazem.criar_empresa("junior", "Junior Telecom")
srv.RequestHandlerClass.armazem.definir_dominio("junior", "junior.com.br")
srv.RequestHandlerClass.armazem.criar_empresa("beta", "Beta Fibra")
srv.RequestHandlerClass.armazem.definir_dominio("beta", "betafibra.com.br")
srv.RequestHandlerClass.armazem.definir_dominio("beta", "beta.net")
srv.RequestHandlerClass.armazem.definir_usuario("junior", "tulio@junior.com.br", "Tulio",
                                                "senha-teste-123", "admin")
srv.RequestHandlerClass.armazem.definir_usuario("junior", "ana@junior.com.br", "Ana",
                                                "senha-teste-456")
fttx.nuvem.SERVIDOR_PADRAO = URL_SRV      # o endereco e fixo no programa; no teste, o local

app = App()
app.update()
inicio_ao_abrir = app.tela_inicio.visivel()
login_ao_abrir = app.tela_inicio.login.winfo_ismapped()
app.acao_exemplo()
app.update()

print("== janela ==")
checar(len(app.rede.equipamentos) == 7 and len(app.canvas.find_all()) > 300,
       "exemplo desenhado", "%d itens no canvas" % len(app.canvas.find_all()))
primeiro = "DIO-01"
app._clicar_cartao(primeiro)
app.update()
lados = app.arvore.get_children()
checar(len(lados) == 2 and all(len(app.arvore.get_children(l)) == 24 for l in lados),
       "lista lateral mostra traseira e frente do DIO, 24 portas cada")

# B1.12: o cabecalho (nome, versao, contagens) volta a aparecer no diagrama da tela;
# so a legenda de sinal/polimento fica no painel fixo
_txts = [it["s"] for it in app.cena.itens if it["t"] == "texto"]
checar(any("DIAGRAMA DE FUSÕES" in x for x in _txts) and any("PORTAS" in x for x in _txts),
       "B1.12: cabecalho do diagrama aparece na tela", _txts[:4])
checar(not any(it["t"] == "fluxo" for it in app.cena.itens),
       "B1.12: a legenda continua so no painel (nao duplica no desenho)")

print("== fusao por clique ==")
livres = [k for k in app.cena.portas if not app.rede.fusoes_na_porta(*k)]
a, b = livres[0], livres[-1]
app._clique_porta(a)
app.update()
checar(app.porta_selecionada is not None, "1o clique seleciona a porta")
antes = len(app.rede.fusoes)
app._clique_porta(b)
app.update()
checar(len(app.rede.fusoes) == antes + 1 and app.porta_selecionada is None,
       "2o clique cria a fusao e limpa a selecao")
cheia = [k for k in app.cena.portas
         if len(app.rede.fusoes_na_porta(*k)) >= app.rede.limite_porta(*k)][0]
antes = len(app.rede.fusoes)
app._clique_porta(cheia)
app.update()
checar(len(app.rede.fusoes) < antes, "clicar em porta cheia oferece remover")

print("== desfazer / refazer ==")
antes = len(app.rede.equipamentos)
app._selecionar_equipamento(primeiro)
app.acao_remover_equipamento()
app.update()
removido = len(app.rede.equipamentos)
app.acao_desfazer()
app.update()
checar(removido == antes - 1 and len(app.rede.equipamentos) == antes,
       "remove e Ctrl+Z devolve")
app.acao_refazer()
app.update()
checar(len(app.rede.equipamentos) == removido, "Ctrl+Y refaz")
app.acao_desfazer()
app.update()

print("== aviso de nao salvo e autosave ==")
checar(app.alteracoes_pendentes and "(não salvo)" in app.title(), "titulo avisa")
rec, _ = fttx.ler_autosave()
checar(rec is not None, "autosave gravado a cada alteracao")
mb.askyesnocancel = lambda *a, **k: None
checar(app._confirmar_descarte("teste") is False, "cancelar bloqueia a acao")
mb.askyesnocancel = lambda *a, **k: False
# salvar agora vai pro servidor (B0.39): empresa de teste so pra isto
import waspfiber_nuvem as _nv
srv.RequestHandlerClass.armazem.criar_empresa("testes", "Testes")
srv.RequestHandlerClass.armazem.definir_usuario("testes", "gui", "GUI", "senha-teste-789")
app.conexao = _nv.Conexao.entrar(URL_SRV, "testes", "gui", "senha-teste-789")
_cid = app.conexao.criar_cidade("Teste", "SP")
_d = app.conexao.criar_diagrama(_cid["id"], "Rede GUI", app.rede.to_dict())
app.documento = {"cidade": _cid, "id": _d["id"], "versao": _d["versao"]}
app.acao_salvar()
app.update()
app.conexao.sair()
app.conexao = None
checar(not app.alteracoes_pendentes and fttx.ler_autosave()[0] is None,
       "salvar limpa o aviso e o autosave")

print("== criar em lote (novo) ==")
antes = len(app.rede.equipamentos)
dados = {"nome_base": "DIO-LOTE-##", "tipo": fttx.TIPO_DIO, "quantidade": 6,
         "inicio": 1, "num_portas": 24, "tipo_modulo": None, "qtd_modulos": 0}
fttx.DialogLote = type("FalsoDialogLote", (), {"__init__": lambda self, parent, *a: None,
                                               "resultado": dados})
app.acao_criar_lote()
app.update()
criados = [e for e in app.rede.equipamentos.values() if e.nome.startswith("DIO-LOTE-")]
checar(len(app.rede.equipamentos) == antes + 6 and len(criados) == 6,
       "criou 6 de uma vez pela interface", sorted(e.nome for e in criados)[:3])
checar(all(e.num_portas == 24 for e in criados), "todos com 24 portas")
app.acao_desfazer()
app.update()
checar(len(app.rede.equipamentos) == antes, "lote inteiro desfeito com um Ctrl+Z")

print("== duplicar (novo) ==")
alvo = [e for e in app.rede.equipamentos.values() if e.tipo == "OLT"][0]
app._selecionar_equipamento(alvo.id)
fttx.perguntar_texto = lambda *a, **k: "OLT-COPIA"
antes = len(app.rede.equipamentos)
app.acao_duplicar_equipamento()
app.update()
copia = [e for e in app.rede.equipamentos.values() if e.nome == "OLT-COPIA"]
checar(len(app.rede.equipamentos) == antes + 1 and copia, "duplicou pela interface")
checar(copia and len(copia[0].modulos) == len(alvo.modulos), "copia trouxe os modulos")
# nome repetido: pergunta como no cadastro; "nao" cancela a copia
fttx.perguntar_texto = lambda *a, **k: alvo.nome
_perguntas = []
mb.askyesno = lambda *a, **k: (_perguntas.append(a[0] if a else ""), False)[1]
antes = len(app.rede.equipamentos)
app.acao_duplicar_equipamento()
mb.askyesno = lambda *a, **k: True
checar(len(app.rede.equipamentos) == antes and "Nome repetido" in _perguntas,
       "duplicar com nome repetido pergunta e respeita o 'nao'", _perguntas)
fttx.perguntar_texto = lambda *a, **k: "TESTE"

print("== organizar layout (novo) ==")
for eq in app.rede.equipamentos.values():
    eq.pos_x, eq.pos_y = 0.0, 0.0
app.acao_organizar()
app.update()
posicoes = {(e.pos_x, e.pos_y) for e in app.rede.equipamentos.values()}
checar(len(posicoes) == len(app.rede.equipamentos), "cada caixa num lugar diferente")
app.acao_desfazer()
app.update()

print("== busca (novo) ==")
janela = fttx.DialogBusca(app, app.rede, app.ir_para)
janela.e_termo.insert(0, "cliente a")
janela._procurar()
janela.update()
checar(len(janela.achados) >= 1, "janela de busca lista o resultado", len(janela.achados))
checar(len(janela.lista.get_children()) == len(janela.achados), "tabela preenchida")
antes_scroll = app.canvas.xview()
janela._abrir_primeiro()
app.update()
checar(app.porta_selecionada is not None, "escolher o resultado seleciona a porta")
chave = (app.porta_selecionada["eq_id"], app.porta_selecionada["modulo_id"],
         app.porta_selecionada["porta_num"])
checar(chave in app.cena.portas, "porta existe no diagrama", chave)
janela.e_termo.delete(0, "end")
janela.e_termo.insert(0, "zzzz")
janela._procurar()
checar(janela.achados == [], "termo inexistente limpa a lista")
janela.destroy()

print("== centralizar no achado ==")
app.escala = 1.5
app.atualizar_tudo()
longe = sorted(app.cena.portas.items(), key=lambda kv: -kv[1]["y"])[0]
app.ir_para({"chave": longe[0], "eq_id": longe[0][0]})
app.update()
visivel_y = app.canvas.yview()
alvo_rel = ((longe[1]["y"] - app.cena.miny) * app.escala) / (app.cena.altura * app.escala)
checar(visivel_y[0] <= alvo_rel <= visivel_y[1] + 0.01,
       "a vista rolou ate a porta encontrada",
       "alvo %.2f, janela %.2f-%.2f" % (alvo_rel, visivel_y[0], visivel_y[1]))
app.atualizar_tudo(centralizar=True)

print("== pendencias (novo) ==")
quebrada = fttx.Rede()
dio = quebrada.add_equipamento("DIO P", fttx.TIPO_DIO, 4)
ac = quebrada.add_equipamento("CTO P", fttx.TIPO_ACOMODADOR)
sp = ac.add_splitter("1x2")
quebrada.criar_fusao(ac.id, sp.id, 2, dio.id, None, 1, "Cliente Y")
app.rede = quebrada
app.atualizar_tudo(centralizar=True)
painel = fttx.DialogPendencias(app, app.rede, app.ir_para, lambda: None)
painel.update()
checar(len(painel.tabela.get_children()) >= 1, "painel lista as pendencias",
       len(painel.tabela.get_children()))
checar(len(painel.tabela_cap.get_children()) == 2, "aba de capacidade preenchida")
painel.tabela.selection_set("0")
painel._abrir()
app.update()
checar(app.porta_selecionada is not None, "duplo clique leva ate a porta do problema")
painel.destroy()

print("== exportacoes pela interface ==")
app.rede = fttx.rede_exemplo()
app.atualizar_tudo(centralizar=True)
cena = fttx.montar_cena(app.rede)
fttx.escrever_pdf([fttx.pagina_do_diagrama(cena)], PASTA + "/gui_diagrama.pdf")
fttx.exportar_svg(cena, PASTA + "/gui_diagrama.svg")
fttx.exportar_relatorio_pdf(app.rede, cena, PASTA + "/gui_relatorio.pdf")
fttx.exportar_relatorio_csv(app.rede, PASTA + "/gui_portas.csv")
app.rede.salvar(PASTA + "/gui_rede.json")
larg = app.cena.largura * app.escala
alt = app.cena.altura * app.escala
app.canvas.postscript(file=PASTA + "/gui_diagrama.ps", colormode="color",
                      x=0, y=0, width=larg, height=alt)
checar(all(os.path.getsize(PASTA + "/" + n) > 1000 for n in
           ("gui_diagrama.pdf", "gui_diagrama.svg", "gui_relatorio.pdf",
            "gui_portas.csv", "gui_rede.json", "gui_diagrama.ps")),
       "gerou PDF, SVG, relatorio, CSV, JSON e PS")
bbox = [l for l in open(PASTA + "/gui_diagrama.ps").read().splitlines()
        if "BoundingBox" in l][0]
x0, y0, x1, y1 = [float(v) for v in bbox.split(":")[1].split()]
checar(abs((x1 - x0) / (y1 - y0) - larg / alt) < 0.05,
       "PS cobre o diagrama inteiro (proporcao bate)")

print("== rastreio pela interface ==")
chave = ("OLT-01", "OLT-01-PLACA-01", 5)
app.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1], "porta_num": chave[2]}
checar(app._porta_para_rastrear() == chave, "pega a porta selecionada")
arv = fttx.rastrear_caminho(app.rede, chave, 5.0)
app._aplicar_destaque(fttx.fusoes_do_rastreio(arv))
app.update()
checar(len(app.destaque) == 5, "caminho destacado no diagrama")
app.acao_limpar_destaque()
app.update()
checar(len(app.destaque) == 0, "destaque limpo")

print("== recuperacao ==")
fttx.gravar_autosave(app.rede, "", {"cidade": {"id": "x-sp", "titulo": "X - SP"},
                                    "id": "perdido", "versao": "v1"})
app2 = App()
mb.askyesno = lambda *a, **k: True
_recuperar_original(app2)
app2.update()
checar(len(app2.rede.equipamentos) == len(app.rede.equipamentos)
       and (app2.documento or {}).get("id") == "perdido",
       "recupera o trabalho e lembra de qual diagrama do servidor era")
app2.destroy()
fttx.nix_ui.usar_janela(app)          # (so no teste existem duas janelas principais)
fttx.apagar_autosave()


print("== interface (B0.24/B0.25): sem menu nativo, cartoes, paleta, menu ... ==")
app.acao_exemplo()
app.update()
checar(str(app["menu"]) == "", "sem barra de menu nativa (a branca do Windows)")
checar(len(app.cartoes) == len(app.rede.equipamentos), "um cartao por equipamento")
app._clicar_cartao("OLT-01")
app.update()
checar(app._eq_selecionado().id == "OLT-01" and app.cartoes["OLT-01"].selecionado,
       "clicar no cartao seleciona o equipamento")
checar(app.painel_detalhe.winfo_ismapped() and len(app.arvore.get_children()) == 2,
       "painel de detalhe mostra os modulos da OLT")
ids_antes = {id(c) for c in app.cartoes.values()}
livres = [k for k in app.cena.portas if not app.rede.fusoes_na_porta(*k)]
app._clique_porta(livres[0])
app.update()
checar(app.lbl_dica.winfo_ismapped(), "dica flutuante aparece com a porta escolhida")
app._clique_porta(livres[1])
app.update()
checar({id(c) for c in app.cartoes.values()} == ids_antes,
       "nova fusao atualiza os cartoes sem recriar (sem piscar)")
checar(not app.lbl_dica.winfo_ismapped(), "dica some depois da fusao")
checar(app.lbl_alterado.cget("text") != "", "ponto de 'nao salvo' aceso")
app.acao_desfazer()
app.update()

app.abrir_paleta()
app.update()
checar(app.paleta is not None and app.paleta.winfo_ismapped(), "Ctrl+K abre a paleta")
checar(len(app._itens_paleta) == len(App.PALETA_INICIAL), "paleta vazia mostra sugestoes")
app.var_paleta.set("pend")
app.update()
checar(app._itens_paleta and app._itens_paleta[0][1] == "Pendências e capacidade",
       "digitar filtra os comandos", app._itens_paleta[0][1] if app._itens_paleta else None)
app.var_paleta.set("excel")
app.update()
checar(any("Excel" in i[1] for i in app._itens_paleta), "acha comando por palavra extra")
app.var_paleta.set("cliente a")
app.update()
nomes = [i[1] for i in app._itens_paleta]
checar("Cliente A" in nomes and any(n.startswith("Rastrear a partir") for n in nomes),
       "paleta tambem busca na rede e oferece rastrear", nomes)
indice = nomes.index("Cliente A")
app._mover_paleta(indice - app._indice_paleta)
app._executar_paleta()
import time
for _ in range(10):
    time.sleep(0.01)
    app.update()
checar(app.paleta is None, "Enter fecha a paleta")
checar(app.porta_selecionada is not None, "e leva ate a porta do cliente")
app._limpar_selecao()
app.var_paleta = None
app.abrir_paleta("zzzz")
app.update()
checar(app._itens_paleta == [], "nada encontrado nao quebra")
app._tecla_esc()
app.update()
checar(app.paleta is None, "Esc fecha a paleta")
chamado = []
app.abrir_paleta("organizar")
app.update()
app._itens_paleta[0] = app._itens_paleta[0][:3] + (lambda: chamado.append(1),) + app._itens_paleta[0][4:]
app._executar_paleta(0)
for _ in range(10):
    time.sleep(0.01)
    app.update()
checar(chamado == [1], "Enter executa o comando escolhido")

app.menu_principal.abrir()
app.update()
checar(app.menu_principal.aberto() and len(app.menu_principal.linhas) >= 12,
       "menu ... abre com os comandos do arquivo")
app._tecla_esc()
checar(not app.menu_principal.aberto(), "Esc fecha o menu")
todos = app._comandos()
checar(all(callable(c[3]) for c in todos) and
       all(fttx.nix_ui.icone(c[0]) is not None for c in todos),
       "todo comando tem funcao e icone", len(todos))

print("== conexoes visiveis (B0.25) ==")
app.acao_exemplo()
app.update()
f = [f for f in app.rede.fusoes.values() if f.rotulo == "PON 4"][0]
app._acender_fusoes([f.id])
acesas = app.canvas.find_withtag("acesa")
checar(len(acesas) >= 5 and all(app.canvas.itemcget(i, "state") == "disabled" for i in acesas),
       "passar o mouse acende a fibra e as duas portas (sem roubar o mouse)", len(acesas))
checar("DIO-Centro-01" in app.status.cget("text") and "\u2194" in app.status.cget("text"),
       "rodape mostra de qual porta pra qual porta", app.status.cget("text")[:60])
app._apagar_fusoes()
checar(not app.canvas.find_withtag("acesa"), "tirar o mouse apaga o realce")
saidas = [p["ay"] for k, p in app.cena.portas.items()
          if k[0] == "DIO-01" and k[1] == "F" and app.rede.fusoes_na_porta(*k)]
saidas.sort()
checar(all(b - a >= fttx.ESPACO_MIN_CONEXAO - 0.01 for a, b in zip(saidas, saidas[1:])),
       "saidas das fibras no DIO com espaco entre si", len(saidas))

print("== arrastar e girar (B0.27) ==")
import types as _t
app.acao_exemplo()
app.update()
eq = app.rede.equipamentos["DIO-02"]
antes = (eq.pos_x, eq.pos_y)
cv = app.canvas
meio = app.cena.portas[("DIO-02", "F", 6)]       # um ponto no meio da caixa (fora da porta)
px = int((meio["x"] - 60 - app.cena.minx) * app.escala - cv.canvasx(0))
py = int((meio["y"] - app.cena.miny) * app.escala - cv.canvasy(0))
# eventos de verdade (como o mouse manda): o arraste tem que acompanhar o
# mouse o caminho todo, mesmo com o diagrama sendo redesenhado no meio
cv.event_generate("<Motion>", x=px, y=py)
app.update()
cv.event_generate("<ButtonPress-1>", x=px, y=py)
app.update()
for k in range(1, 21):
    cv.event_generate("<Motion>", x=px + k * 8, y=py + k * 5, state=0x100)
    time.sleep(0.02)
    app.update()
cv.event_generate("<ButtonRelease-1>", x=px + 160, y=py + 100, state=0x100)
app.update()
esperado = (round((antes[0] + 160 / app.escala) / 10) * 10.0,
            round((antes[1] + 100 / app.escala) / 10) * 10.0)
checar(abs(eq.pos_x - esperado[0]) <= 10 and abs(eq.pos_y - esperado[1]) <= 10
       and eq.pos_x % 10 == 0 and eq.pos_y % 10 == 0,
       "arrasta o equipamento junto com o mouse ate o fim e encaixa na grade",
       ((eq.pos_x, eq.pos_y), esperado))
checar(app._arraste_eq is None, "soltar o botao termina o arraste")
antes_eqs = {e.id: (e.pos_x, e.pos_y) for e in app.rede.equipamentos.values()}
porta = app.cena.portas[("DIO-02", "F", 10)]
qx = int((porta["x"] - app.cena.minx) * app.escala - cv.canvasx(0))
qy = int((porta["y"] - app.cena.miny) * app.escala - cv.canvasy(0))
cv.event_generate("<Motion>", x=qx, y=qy)
app.update()
cv.event_generate("<ButtonPress-1>", x=qx, y=qy)
cv.event_generate("<ButtonRelease-1>", x=qx, y=qy)
app.update()
checar(app.porta_selecionada is not None and
       {e.id: (e.pos_x, e.pos_y) for e in app.rede.equipamentos.values()} == antes_eqs,
       "clicar na porta seleciona a porta e nao arrasta nada")
app._limpar_selecao()
checar(app.alteracoes_pendentes and app._eq_selecionado().id == "DIO-02",
       "arrastar marca alteracao e seleciona o equipamento")
app.acao_desfazer()
app.update()
eq = app.rede.equipamentos["DIO-02"]
checar((eq.pos_x, eq.pos_y) == antes, "Ctrl+Z volta pra onde estava")
app._selecionar_equipamento("DIO-01")
app.acao_girar_dio()
app.update()
checar(app.rede.equipamentos["DIO-01"].orientacao == "horizontal", "girar DIO pela interface")
app.acao_desfazer()
app.update()

print("== fundir varias fibras com Shift (B0.31) ==")
app.acao_exemplo()
app.update()
antes = len(app.rede.fusoes)
app._clique_porta(("CABO-01", "A", 13))
app._clique_porta_shift(("CABO-01", "A", 16))
app.update()
checar(len(app.selecao_lote) == 4 and app.lbl_dica.winfo_ismapped(),
       "Shift+clique marca as fibras 13 a 16", len(app.selecao_lote))
fttx.perguntar_texto = lambda *a, **k: "Cliente #"
app._clique_porta(("DIO-02", "T", 1))
app.update()
novas = [f for f in app.rede.fusoes.values() if f.rotulo.startswith("Cliente ") and
         f.eq_a == "CABO-01"]
checar(len(app.rede.fusoes) == antes + 4 and
       sorted((f.porta_a, f.porta_b, f.rotulo) for f in novas) ==
       [(13, 1, "Cliente 1"), (14, 2, "Cliente 2"), (15, 3, "Cliente 3"), (16, 4, "Cliente 4")],
       "um clique no destino funde 13->1, 14->2, 15->3, 16->4 com rotulo numerado",
       sorted((f.porta_a, f.porta_b) for f in novas))
checar(app.selecao_lote == [] and app.porta_selecionada is None, "selecao limpa depois")
app.acao_desfazer()
app.update()
checar(len(app.rede.fusoes) == antes, "um Ctrl+Z desfaz o lote inteiro")
erros = []
mb.showerror = lambda *a, **k: erros.append(a)
app._clique_porta(("CABO-01", "A", 13))
app._clique_porta_shift(("CABO-01", "A", 24))
app._clique_porta(("DIO-02", "T", 6))            # so sobram 7 portas no DIO-02
app.update()
checar(erros and len(app.rede.fusoes) == antes, "falta porta no destino: avisa e nao cria nada",
       erros[0][1][:50] if erros else None)
app._limpar_selecao()
app._clique_porta(("CABO-01", "A", 1))
app._clique_porta_shift(("CABO-02", "A", 3))      # outro equipamento: recomeca
checar(app.selecao_lote == [] and app.porta_selecionada["eq_id"] == "CABO-02",
       "Shift em outro equipamento recomeca a selecao")
app._limpar_selecao()
mb.showerror = lambda *a, **k: None
fttx.perguntar_texto = lambda *a, **k: "TESTE"

print("== botao direito, inverter e potencia (B0.33) ==")
import types as _t2
app.acao_exemplo()
app.update()
ev3 = _t2.SimpleNamespace(x_root=300, y_root=300)
app._menu_equipamento(ev3, "DIO-01")
app.update()
nomes = [i[1] for i in app.menu_contexto.itens if i]
checar(app.menu_contexto.aberto() and "Inverter lado" in nomes and "Girar (vertical / horizontal)" in nomes,
       "botao direito no equipamento abre o menu", nomes[:4])
lado_antes = app.rede.equipamentos["DIO-01"].lado_efetivo()
[i for i in app.menu_contexto.itens if i and i[1] == "Inverter lado"][0][3]()
app.update()
checar(app.rede.equipamentos["DIO-01"].lado_efetivo() != lado_antes, "Inverter lado pelo menu")
app.menu_contexto.fechar()
app._tecla_atalho(app.acao_inverter_lado)(_t2.SimpleNamespace(widget=app.canvas))
checar(app.rede.equipamentos["DIO-01"].lado_efetivo() == lado_antes, "tecla I inverte de novo")
app._menu_porta(ev3, ("OLT-01", "OLT-01-PLACA-01", 1))
nomes = [i[1] for i in app.menu_contexto.itens if i]
checar(any(n.startswith("Potência de saída") for n in nomes), "botao direito na porta da OLT oferece potencia")
app.menu_contexto.fechar()
fttx.perguntar_texto = lambda *a, **k: "+3,5"
app.acao_potencia_porta(("OLT-01", "OLT-01-PLACA-01", 1))
app.update()
checar(app.rede.potencia_da_porta("OLT-01", "OLT-01-PLACA-01", 1) == 3.5, "define a potencia digitando +3,5")
fttx.perguntar_texto = lambda *a, **k: "TESTE"
checar(app.cena.potencias and app.cena.potencias["fontes"], "diagrama recalcula a potencia")
app.acao_alternar_potencia()
checar(app.cena.potencias is None, "botao P desliga a camada de potencia")
app.acao_alternar_potencia()
checar(app.cena.potencias is not None, "e liga de novo")
app.acao_desfazer()
app.update()
checar(app.rede.potencia_da_porta("OLT-01", "OLT-01-PLACA-01", 1) is None, "Ctrl+Z desfaz a potencia")

print("== localizacao no mapa (B0.34) ==")
# mapa sem internet nos testes: todo tile vira um quadrado PNG gerado aqui
_png = fttx.tk.PhotoImage(master=app, width=256, height=256)
_png.put("#3a6b4a", to=(0, 0, 256, 256))
_bytes_png = _png.tk.call(_png.name, "data", "-format", "png")   # .data() so no 3.13+
_bytes_png = _bytes_png if isinstance(_bytes_png, bytes) else __import__("base64").b64decode(_bytes_png)
tiles_pedidos = []
fttx.mapa.baixar_tile = lambda f, z, x, y, pasta=None: (tiles_pedidos.append((f, z, x, y)), _bytes_png)[1]
fttx.mapa.gravar_ultima_vista = lambda *a, **k: None
abertos = []
webbrowser.open = lambda url, *a, **k: abertos.append(url)
checar("POP Centro" in app.botao_local.cget("text"), "topo mostra o local da rede de exemplo",
       app.botao_local.cget("text"))
_body = fttx.DialogLocal.body
dialogos = []
fttx.DialogLocal.body = lambda self, master: (dialogos.append(self), _body(self, master))[1]
resultado = {}


def mexer_no_dialogo():
    d = dialogos[-1]
    for _ in range(40):          # deixa as threads entregarem os tiles
        d.update()
        __import__("time").sleep(0.02)
    resultado["tiles"] = len(d.mapa._imagens)
    resultado["pino_inicial"] = d.mapa.marcador
    d.var_coord.set("https://www.google.com/maps/place/x/@-22.9,-43.2,17z/data=!3d-22.9068!4d-43.1729")
    d.update()
    resultado["pino_link"] = d.mapa.marcador
    resultado["dms"] = d.lbl_coord.cget("text")
    d.var_coord.set("isso nao e coordenada")
    d.update()
    resultado["botao_desligado"] = str(d.bt_maps.cget("state"))
    ev = __import__("types").SimpleNamespace(x=320, y=235, delta=0)
    d.mapa._press(ev)
    d.mapa._release(ev)
    d.update()
    resultado["coord_clique"] = d.var_coord.get()
    resultado["ponto_clique"] = d.mapa.marcador
    zoom = d.mapa.zoom
    d.mapa._roda(__import__("types").SimpleNamespace(x=100, y=100, delta=120))
    resultado["zoom"] = (zoom, d.mapa.zoom)
    d.var_fonte.set("satelite")
    d.mapa.trocar_fonte("satelite")
    d.update()
    d.bt_maps.invoke()
    d.var_tipo.set("CTO")
    d.e_nome.delete(0, "end")
    d.e_nome.insert(0, "CTO-Bairro-01")
    d.ok()


app.after(50, mexer_no_dialogo)
app.acao_local()
app.update()
checar(resultado.get("tiles", 0) > 0, "mapa desenha os tiles", resultado.get("tiles"))
checar(resultado.get("pino_inicial") == (-23.55052, -46.633308), "mapa abre no local salvo")
checar(resultado.get("pino_link") == (-22.9068, -43.1729), "colar link do Google Maps move o pino")
checar("S" in resultado.get("dms", "") and "W" in resultado.get("dms", ""), "mostra em graus/min/seg",
       resultado.get("dms"))
checar(resultado.get("botao_desligado") == "disabled", "coordenada invalida desliga o Google Maps")
checar(resultado.get("coord_clique") and fttx.mapa.ler_coordenada(resultado["coord_clique"])
       == resultado.get("ponto_clique"), "clique no mapa marca o ponto", resultado.get("coord_clique"))
checar(resultado.get("zoom", (0, 0))[1] == resultado.get("zoom", (0, 0))[0] + 1, "roda do mouse da zoom")
checar(any(t[0] == "satelite" for t in tiles_pedidos), "troca pra satelite pede tiles de satelite")
checar(abertos and "google.com/maps" in abertos[-1], "botao abre o Google Maps no navegador")
checar(app.rede.local["tipo"] == "CTO" and app.rede.local["nome"] == "CTO-Bairro-01"
       and app.rede.local["lat"] == resultado.get("ponto_clique", (None,))[0],
       "OK grava o local na rede", app.rede.local)
checar("CTO" in app.botao_local.cget("text") and app.alteracoes_pendentes,
       "topo atualiza e marca alteracao", app.botao_local.cget("text"))
app.acao_google_earth()
checar(abertos[-1].startswith("https://earth.google.com/web/@"), "abre no Google Earth", abertos[-1])
app.acao_desfazer()
app.update()
checar(app.rede.local["tipo"] == "POP", "Ctrl+Z desfaz a localizacao")
nomes = [r[1] for r in app.resultados_paleta("google")]
checar("Abrir no Google Maps" in nomes and "Abrir no Google Earth" in nomes, "paleta acha 'google'", nomes)
checar(any("Localização" in r[1] for r in app.resultados_paleta("cto")), "paleta acha o local por 'cto'")
app.rede = fttx.Rede()
app.atualizar_tudo()
abertos.clear()
fttx.mb_askyesno_original = mb.askyesno
mb.askyesno = lambda *a, **k: False
app.acao_google_maps()
mb.askyesno = lambda *a, **k: True
checar(not abertos, "sem coordenada nao abre o navegador")
checar(app.botao_local.cget("text") == "Definir localização", "rede nova pede pra definir o local")

print("== mapa mais rapido (B0.35) ==")
res2 = {}


def dialogo_rapido():
    d = dialogos[-1]
    res2["radios"] = [w.cget("text") for w in d.quadro_fontes.winfo_children()]
    for _ in range(30):
        d.update()
        __import__("time").sleep(0.02)
    d.mapa._roda(__import__("types").SimpleNamespace(x=340, y=250, delta=120))
    chave = next(k for k in list(d.mapa._imagens) if k[1] == d.mapa.zoom - 1)
    filho = (chave[0], chave[1] + 1, chave[2] * 2, chave[3] * 2)
    d.mapa._imagens.pop(filho, None)
    previa = d.mapa._previa(filho)
    res2["previa"] = previa is not None and previa.width() == 256
    d.var_fonte.set("satelite")
    d._escolher_fonte()
    res2["config_fonte"] = fttx.mapa.ler_config().get("fonte")
    d.cancel()


app.after(50, dialogo_rapido)
app.acao_local()
app.update()
checar(res2.get("radios") == ["Mapa", "Mapa escuro", "Satélite"], "opcoes do mapa: Mapa, escuro e Satelite",
       res2.get("radios"))
checar(res2.get("previa"), "mostra a previa ampliada enquanto o tile carrega")
checar(res2.get("config_fonte") == "satelite", "lembra a escolha de fonte")
checar(not any("Chave do Google" in r[1] for r in app.resultados_paleta("chave")),
       "paleta sem chave do Google")

print("== tela inicial e servidor (B0.39) ==")
import waspfiber_nuvem as nuvem
checar(inicio_ao_abrir and login_ao_abrir, "programa abre na tela de login do servidor")
checar(not app.tela_inicio.visivel(), "abrir um diagrama sai da tela inicial")
app.mostrar_inicio()
app.update()
tela = app.tela_inicio
checar(tela.visivel() and tela.login.winfo_ismapped(), "sem login: mostra o login")
form = tela.form


def esperar_empresas(limite=5.0):
    fim = __import__("time").time() + limite
    while __import__("time").time() < fim:
        app.update()
        if form.empresas is not None:
            return True
        __import__("time").sleep(0.03)
    return False


checar(form.modo == "entrar" and set(form.campos) == {"empresa", "email", "senha"}
       and "Entrar no WaspFiber" in form.lbl_titulo.cget("text"),
       "tela 'Entrar no WaspFiber': empresa, e-mail e senha (sem servidor)")
checar(esperar_empresas(), "carrega a lista de empresas do servidor")
nomes = list(form.campos["empresa"].cget("values"))
checar(nomes == ["Beta Fibra", "Junior Telecom"], "lista so as empresas com dominio", nomes)
checar(form.empresa is None and form.var_empresa.get() == form.ESCOLHA,
       "mais de uma empresa: pede pra escolher")
form.var_empresa.set("Junior Telecom")
form._escolheu_empresa()
app.update()
checar(form.var_dominio.get() == "@junior.com.br" and form.lbl_dominio.winfo_ismapped(),
       "escolheu a empresa: o e-mail ja vem com @junior.com.br", form.var_dominio.get())
form.var_empresa.set("Beta Fibra")
form._escolheu_empresa()
app.update()
checar(form.cb_dominio.winfo_ismapped() and list(form.cb_dominio.cget("values")) ==
       ["@beta.net", "@betafibra.com.br"], "empresa com 2 dominios: escolhe o dominio na lista")
form.preencher("tulio@junior.com.br")
checar(form.empresa["nome"] == "Junior Telecom" and form.campos["email"].get() == "tulio"
       and form.email_completo() == "tulio@junior.com.br",
       "colar o e-mail inteiro escolhe a empresa e deixa so a parte antes do @")
form.campos["email"].delete(0, "end")
form.enviar()
checar("antes do @" in form.msg.cget("text"), "sem e-mail: avisa", form.msg.cget("text"))
form.campos["email"].insert(0, "tulio")
form.campos["senha"].insert(0, "errada")
form.enviar()
app.update()
checar(app.conexao is None and "incorretos" in form.msg.cget("text"),
       "senha errada: mensagem no login", form.msg.cget("text"))
form.campos["senha"].insert(0, "senha-teste-123")
form.enviar()
app.update()
checar(app.conexao is not None and not tela.login.winfo_ismapped() and form.campos["senha"].get() == "",
       "login certo: entra e limpa a senha")
checar(nuvem.ler_sessao().get("email") == "tulio@junior.com.br", "lembra o e-mail pro proximo login")
checar("Junior Telecom" in tela.lbl_empresa.cget("text"), "mostra a empresa e o usuario",
       tela.lbl_empresa.cget("text"))
checar(tela.aviso.winfo_ismapped() and "cidade" in tela.aviso_titulo.cget("text"),
       "empresa sem cidades: convite pra cadastrar")
app.abrir_paleta()
checar(app.paleta is None or not app.paleta.winfo_exists(), "Ctrl+K nao abre por cima do inicio")


class CidadeFalsa:
    def __init__(self, parent, cidade=None, buscar_municipios=None, ao_escolher=None, ufs=None):
        self.resultado = ("Santos", "SP")


_orig_cidade = fttx.DialogNovaCidade
fttx.DialogNovaCidade = CidadeFalsa
tela.nova_cidade()
fttx.DialogNovaCidade = _orig_cidade
app.update()
checar(list(tela.linhas_cidade) == ["santos-sp"] and tela.cidade["titulo"] == "Santos - SP",
       "nova cidade criada no servidor e escolhida")

print("== nova cidade: estado, lista de cidades e o mapa vai pra ela (B0.51) ==")
_visto = {}


class _NovaCidadeRoteiro(fttx.DialogNovaCidade):
    def wait_window(self, janela=None):
        # o dialogo de verdade, sem esperar o usuario: estado -> procurar -> escolher
        _visto["foco_no_estado"] = self.focus_get() is self.cb_uf or not self.var_uf.get()
        _visto["ufs"] = tuple(self.cb_uf.cget("values"))
        self.var_uf.set("PB")
        self._carregar_uf()
        _visto["qtd_pb"] = self.lista.size()
        self.var_nome.set("campina gr")
        _visto["filtrados"] = list(self.lista.get(0, "end"))
        self.lista.selection_set(0)
        self._escolheu()
        app.update()
        _visto["mapa"] = (tela.mapa_cidade.lat, tela.mapa_cidade.lon, tela.mapa_cidade.zoom)
        self.ok()


_orig_cidade = fttx.DialogNovaCidade
fttx.DialogNovaCidade = _NovaCidadeRoteiro
tela.nova_cidade()
fttx.DialogNovaCidade = _orig_cidade
app.update()
checar(_visto.get("foco_no_estado") and _visto.get("qtd_pb") == 223,
       "pergunta o estado primeiro e lista as cidades dele", _visto)
checar(_visto.get("filtrados") == ["Campina Grande"], "digitar procura na lista", _visto.get("filtrados"))
checar(_visto.get("ufs") == ("BA", "CE", "PB", "PE", "RN"), "so os estados atendidos (B0.52)", _visto.get("ufs"))
_lat, _lon, _z = _visto["mapa"]
checar(-7.4 < _lat < -7.1 and -36.1 < _lon < -35.8 and _z >= 10,
       "ao escolher, o mapa vai pra cidade", _visto["mapa"])
checar(tela.cidade["titulo"] == "Campina Grande - PB" and tela.cidade.get("area"),
       "cidade criada com o nome oficial e a area", tela.cidade.get("titulo"))
checar(-7.4 < tela.mapa_cidade.lat < -7.1 and -36.1 < tela.mapa_cidade.lon < -35.8,
       "cidade nova (sem equipamentos) abre no mapa dela",
       (tela.mapa_cidade.lat, tela.mapa_cidade.lon))
_c = tela.conexao
_c.excluir_cidade(tela.cidade["id"])
tela.cidade = next(x for x in _c.cidades() if x["id"] == "santos-sp")
tela.atualizar()
app.update()


class DiagramaFalso:
    def __init__(self, parent, cidade, existentes=()):
        self.resultado = ("CTO", "CTO Rua A 01", False, "")


_orig_diag = fttx.DialogNovoDiagrama
fttx.DialogNovoDiagrama = DiagramaFalso
did = app.novo_diagrama(tela.cidade)
fttx.DialogNovoDiagrama = _orig_diag
app.update()
checar(did == "cto-rua-a-01" and not tela.visivel() and app.documento["id"] == did,
       "novo diagrama criado no servidor e aberto", app.documento)
checar(not os.listdir(os.environ["APPDATA"] + "/WaspFiber") or
       not any(n.endswith(".wasp.json") for n in os.listdir(os.environ["APPDATA"] + "/WaspFiber")),
       "nada de .wasp.json salvo no computador")
checar("Santos - SP" in app.lbl_arquivo.cget("text") and "CTO Rua A 01" in app.lbl_arquivo.cget("text"),
       "topo mostra cidade > diagrama", app.lbl_arquivo.cget("text"))
app.rede.add_equipamento("Cabo X", fttx.TIPO_CABO, 12)
app._marcar_alterado()
checar(app.acao_salvar() and not app.alteracoes_pendentes, "salvar grava no servidor")
outra = nuvem.Conexao.entrar_email("ana@junior.com.br", "senha-teste-456")
nuvem.gravar_sessao(dict(app.conexao.info, url=app.conexao.url, token=app.conexao.token))
checar(len(outra.abrir("santos-sp", did)["conteudo"]["equipamentos"]) == 1,
       "outra pessoa ve o que foi salvo")
dados_ana = outra.abrir("santos-sp", did)
from waspfiber import Rede
r_ana = Rede.from_dict(dados_ana["conteudo"])
r_ana.add_equipamento("Cabo da Ana", fttx.TIPO_CABO, 12)
outra.salvar("santos-sp", did, r_ana.to_dict(), dados_ana["versao"])
app.rede.add_equipamento("Cabo Y", fttx.TIPO_CABO, 12)
app._marcar_alterado()
perguntas = []
mb.askyesnocancel = lambda *a, **k: (perguntas.append(a), True)[1]   # salvar por cima
checar(app.acao_salvar() and perguntas and "Ana" in perguntas[0][1],
       "conflito: avisa que a Ana salvou e deixa salvar por cima", perguntas[:1])
mb.askyesnocancel = lambda *a, **k: False

print("== sem conexao: guarda e envia depois ==")
url_boa = app.conexao.url
app.conexao.url = "http://127.0.0.1:9"
app.rede.add_equipamento("Cabo offline", fttx.TIPO_CABO, 12)
app._marcar_alterado()
checar(app.acao_salvar() and not app.alteracoes_pendentes and len(nuvem.pendentes()) == 1,
       "servidor fora: guarda na fila e nao perde nada")
app.update()
checar("aguardando envio" in app.lbl_alterado.cget("text"), "topo avisa 'aguardando envio'",
       app.lbl_alterado.cget("text"))
app.conexao.url = url_boa
for _ in range(200):
    if not app._sincronizando and nuvem.pendentes():
        app._sincronizar()          # (a automatica pode estar rodando: espera e tenta)
    app.update()
    if not app._sincronizando and not nuvem.pendentes():
        break
    __import__("time").sleep(0.05)
checar(nuvem.pendentes() == [] and
       len(outra.abrir("santos-sp", did)["conteudo"]["equipamentos"]) == 3,
       "servidor voltou: envia sozinho e apaga a copia temporaria",
       (len(nuvem.pendentes()), len(outra.abrir("santos-sp", did)["conteudo"]["equipamentos"]),
        app._sincronizando))
app.rede.add_equipamento("Cabo depois", fttx.TIPO_CABO, 12)
app._marcar_alterado()
perguntas.clear()
mb.askyesnocancel = lambda *a, **k: (perguntas.append(a), None)[1]
checar(app.acao_salvar() and not perguntas, "depois do envio, salvar de novo nao da conflito")
mb.askyesnocancel = lambda *a, **k: False

app.mostrar_inicio()
app.update()
linhas = tela.linhas_diagrama
checar(list(linhas) == [did] and "4 equipamentos" in linhas[did].lbl_detalhe.cget("text").replace(" ", " "),
       "volta pro inicio e a lista mostra o que esta no servidor", linhas[did].lbl_detalhe.cget("text"))
checar("por Tulio" in linhas[did].lbl_detalhe.cget("text"), "lista mostra quem alterou",
       linhas[did].lbl_detalhe.cget("text"))
tela._escolher_diagrama({"id": did})
tela.abrir_escolhido()
app.update()
checar(not tela.visivel() and len(app.rede.equipamentos) == 4, "abre o diagrama do servidor")
mb.askyesnocancel = lambda *a, **k: None
app.rede.add_equipamento("Cabo Z", fttx.TIPO_CABO, 12)
app._marcar_alterado()
app.mostrar_inicio()
checar(not tela.visivel(), "alteracao nao salva: cancelar fica no editor")
mb.askyesnocancel = lambda *a, **k: False
app.mostrar_inicio()
checar(tela.visivel(), "descartar volta pro inicio")

print("== mapa da cidade (B0.44) ==")
checar(tela.mapa_cidade.marcadores == [] and "Nenhum equipamento" in tela.mapa_cidade.aviso,
       "cidade sem coordenadas: mapa avisa", tela.mapa_cidade.aviso)
from waspfiber import Rede as _Rede
for _tipo, _nome, _lat, _lon in (("POP", "POP Centro", -23.9350, -46.3280),
                                 ("CEO", "CEO-012", -23.9600, -46.3300)):
    _r = _Rede()
    _r.definir_local({"tipo": _tipo, "nome": _nome, "lat": _lat, "lon": _lon})
    outra.criar_diagrama("santos-sp", _nome, _r.to_dict())
tela.listar_diagramas()
app.update()
_ms = tela.mapa_cidade.marcadores
checar(sorted(m["tipo"] for m in _ms) == ["CEO", "POP"] and not tela.mapa_cidade.aviso,
       "mapa da cidade mostra os equipamentos com coordenada", [m["titulo"] for m in _ms])
_w, _h = tela.mapa_cidade._tamanho()
checar(not tela.faixa_fotos.winfo_ismapped(), "sem local selecionado, a lista ocupa toda a coluna")
_xs = [tela.mapa_cidade.tela_do_ponto(m["lat"], m["lon"]) for m in _ms]
checar(all(0 < x < _w and 0 < y < _h for x, y in _xs), "o mapa se enquadra nos equipamentos", _xs)
_pop = next(m for m in _ms if m["tipo"] == "POP")
_x, _y = tela.mapa_cidade.tela_do_ponto(_pop["lat"], _pop["lon"])
checar(tela.mapa_cidade.marcador_em(_x, _y)["id"] == _pop["id"],
       "achar o ícone do equipamento na coordenada do mapa")
_ev = __import__("types").SimpleNamespace(x=_x, y=_y, delta=0)
tela.mapa_cidade._press(_ev)
tela.mapa_cidade._release(_ev)
app.update()
checar(tela.diagrama_escolhido == _pop["id"] and tela.linhas_diagrama[_pop["id"]].selecionado,
       "clicar no pino escolhe o equipamento na lista")
checar(tela.faixa_fotos.winfo_ismapped() and tela.mapa_cidade._tamanho() == (_w, _h),
       "a ficha do local aparece sem redimensionar o mapa")
tela.linhas_diagrama[_pop["id"]].mais.event_generate("<ButtonRelease-1>")
app.update()
checar(app.menu_contexto.aberto() and [nome for nome, _ in app.menu_contexto.linhas] ==
       ["Fotos e observação", "Renomear", "Excluir"], "os três pontos abrem as ações do POP")
app._tecla_esc()
checar(not app.menu_contexto.aberto(), "Esc fecha o menu do local sem sair do mapa")
_ceo = next(i for i in tela.itens if i["tipo"] == "CEO")
tela._escolher_diagrama(_ceo, no_mapa=True)
checar(tela.mapa_cidade.escolhido == _ceo["id"], "clicar na lista destaca o pino no mapa")
checar(tela.linhas_diagrama[_ceo["id"]].cor_icone == fttx.cor_do_local("CEO"),
       "icone do CEO usa a cor do tipo no tema ativo")
# B1.11: clique na lista - a ficha so aparece depois do tempo do duplo clique
tela._mostrar_faixa_fotos(None)
app.update()
_linha_ceo = tela.linhas_diagrama[_ceo["id"]]
_linha_ceo.lbl_titulo.event_generate("<ButtonRelease-1>")
app.update()
checar(tela.diagrama_escolhido == _ceo["id"] and not tela.faixa_fotos.winfo_ismapped(),
       "B1.11: 1o clique na lista escolhe, mas a ficha espera o duplo clique")
_abriu_l = []
_orig_ai = tela.abrir_item
tela.abrir_item = lambda did: _abriu_l.append(did)
tela._abrir_da_lista(_ceo)
tela.abrir_item = _orig_ai
time.sleep(fttx.tempo_duplo_clique_ms() / 1000 + 0.1)
app.update()
checar(_abriu_l == [_ceo["id"]] and not tela.faixa_fotos.winfo_ismapped(),
       "B1.11: duplo clique na lista abre o diagrama e a ficha nao aparece")
_linha_ceo.lbl_titulo.event_generate("<ButtonRelease-1>")
time.sleep(fttx.tempo_duplo_clique_ms() / 1000 + 0.1)
app.update()
checar(tela.faixa_fotos.winfo_ismapped(), "B1.11: clique simples mostra a ficha depois da espera")
abriu = []
_orig_abrir = app.abrir_diagrama
app.abrir_diagrama = lambda c, d: abriu.append(d)
tela.mapa_cidade._duplo(_ev)
app.abrir_diagrama = _orig_abrir
checar(abriu == [_pop["id"]], "duplo clique no pino abre o diagrama")
_f = tela.mapa_cidade.fonte
tela._trocar_fonte_mapa()
_seq = [tela.mapa_cidade.fonte]
for _ in range(2):
    tela._trocar_fonte_mapa()
    _seq.append(tela.mapa_cidade.fonte)
# B0.57: no tema grafite, sem escolha anterior, o mapa ja abre escuro;
# B0.59: na Prancheta (clara, o padrao) abre no mapa de ruas
_ordem = ["mapa", "escuro", "satelite"]
_esperado_f = "escuro" if fttx.TEMA.get("escuro") else "mapa"
_i = _ordem.index(_esperado_f)
checar(_f == _esperado_f and _seq == [_ordem[(_i + k) % 3] for k in (1, 2, 3)],
       "mapa abre conforme o tema e o botao roda mapa -> escuro -> satelite",
       (_f, _seq, tela.bt_fonte_mapa.cget("text")))
tela._trocar_fonte_mapa()
checar(fttx.mapa.TIPOS_LOCAL[1] == ("CEO", "CEO"), "tipo 'CEO' (sem 'Caixa de emenda')")
print("== editar e excluir (B0.45) ==")
checar(tela.bt_editar_cidade.winfo_ismapped() and tela.bt_excluir_cidade.winfo_ismapped(),
       "lapis e lixeira ao lado do nome da cidade (admin)")
_l = tela.linhas_diagrama[_pop["id"]]
checar([b.nome_icone for b in _l.botoes_acao] == ["image", "pencil", "trash-2"],
       "cada cartao tem fotos, lapis e lixeira (admin)")

print("== Reserva Tecnica e Falha + observacao (B0.88) ==")
checar([k for k, _ in fttx.mapa.TIPOS_LOCAL][3:5] == ["RESERVA", "FALHA"]
       and fttx.mapa.ROTULO_TIPO_LOCAL["RESERVA"] == "Reserva Técnica",
       "tipos novos: Reserva Técnica e Falha")
checar(fttx.nome_local_sugerido("RESERVA", ["Reserva 01"]) == "Reserva 02"
       and fttx.nome_local_sugerido("FALHA", []) == "Falha 01", "nome sugerido: Reserva 02 / Falha 01")


class _NovaReserva:
    def __init__(self, parent, cidade, existentes=()):
        self.resultado = ("RESERVA", "Reserva 01", False, "50 m de cabo enrolado no poste")


_orig_nd = fttx.DialogNovoDiagrama
fttx.DialogNovoDiagrama = _NovaReserva
_did_r = app.novo_diagrama(tela.cidade)
fttx.DialogNovoDiagrama = _orig_nd
app.update()
_ir = next((i for i in tela.itens if i["id"] == _did_r), None)
checar(_ir is not None and tela.visivel() and tela.diagrama_escolhido == _did_r,
       "reserva criada: nao abre diagrama, fica escolhida na tela inicial", _did_r)
checar(_ir and _ir.get("observacao") == "50 m de cabo enrolado no poste",
       "observacao do cadastro gravada no servidor", _ir and _ir.get("observacao"))
_lr = tela.linhas_diagrama[_did_r]
checar([b.nome_icone for b in _lr.botoes_acao] == ["image", "map-pin", "pencil", "trash-2"],
       "cartao da reserva: fotos, marcar no mapa, lapis, lixeira",
       [b.nome_icone for b in _lr.botoes_acao])
_abertos = []
_orig_af, _orig_ad = tela.abrir_fotos, app.abrir_diagrama
tela.abrir_fotos = lambda item, anexar=False: _abertos.append(("fotos", item["id"]))
app.abrir_diagrama = lambda cid, did: _abertos.append(("diagrama", did))
tela.abrir_item(_did_r)
tela.abrir_item(_pop["id"])
tela.abrir_fotos, app.abrir_diagrama = _orig_af, _orig_ad
checar(_abertos == [("fotos", _did_r), ("diagrama", _pop["id"])],
       "clique duplo: reserva abre fotos/observacao, POP abre o diagrama", _abertos)


class _ObsFalsa:
    def __init__(self, parent, item):
        self.resultado = "Cabo rompido\nperto do poste 12"


_v0 = app.conexao.abrir(tela.cidade["id"], _pop["id"])["versao"]
_orig_do = fttx.DialogObservacao
fttx.DialogObservacao = _ObsFalsa
tela.editar_observacao(_pop)
fttx.DialogObservacao = _orig_do
app.update()
_ip = next(i for i in tela.itens if i["id"] == _pop["id"])
checar(_ip.get("observacao") == "Cabo rompido\nperto do poste 12" and _ip.get("observacao_por"),
       "observacao vale pra todos (POP tambem) e guarda quem escreveu", _ip.get("observacao_por"))
checar(app.conexao.abrir(tela.cidade["id"], _pop["id"])["versao"] == _v0,
       "observacao nao muda a versao do diagrama")


class _LocalFalso:
    def __init__(self, parent, local):
        self.resultado = fttx.mapa.normalizar_local(dict(local, lat=-23.95, lon=-46.33))


_orig_dl = fttx.DialogLocal
fttx.DialogLocal = _LocalFalso
tela.marcar_no_mapa(_ir)
fttx.DialogLocal = _orig_dl
app.update()
_ir2 = next(i for i in tela.itens if i["id"] == _did_r)
checar(_ir2["tem_coordenada"] and _ir2.get("observacao") == "50 m de cabo enrolado no poste"
       and _ir2["tipo"] == "RESERVA", "marcar no mapa grava a localizacao e mantem tipo e observacao")
app.conexao.excluir_diagrama(tela.cidade["id"], _did_r)
tela.listar_diagramas()
app.update()

print("== importar e exportar KML/KMZ (B0.89) ==")
import zipfile as _zip
_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Projeto Santos</name>
<Style id="linha-azul"><LineStyle><color>ffff0000</color><width>3</width></LineStyle></Style>
<StyleMap id="mapa-azul"><Pair><key>normal</key><styleUrl>#linha-azul</styleUrl></Pair></StyleMap>
<Folder><name>Caixas</name>
 <Placemark><name>CTO-101</name><description><![CDATA[Poste 33<br>Rua &amp; Praia]]></description>
  <Point><coordinates>-46.3301,-23.9601,0</coordinates></Point></Placemark>
 <Placemark><name>CEO 07 emenda</name><Point><coordinates>-46.3311,-23.9611</coordinates></Point></Placemark>
 <Placemark><name>POP Centro</name><Point><coordinates>-46.3321,-23.9621</coordinates></Point></Placemark>
</Folder>
<Folder><name>Ocorrencias</name>
 <Placemark><name>Rompimento Av. Ana Costa</name><Point><coordinates>-46.3331,-23.9631</coordinates></Point></Placemark>
</Folder>
<Folder><name>Rede</name>
 <Placemark><name>Cabo 48FO</name><styleUrl>#mapa-azul</styleUrl><MultiGeometry>
  <LineString><coordinates>-46.3301,-23.9601,0 -46.3311,-23.9611,0 -46.3321,-23.9621,0</coordinates></LineString>
  <LineString><coordinates>-46.34,-23.97 -46.341,-23.971</coordinates></LineString></MultiGeometry></Placemark>
 <Placemark><name>Bairro</name><Polygon><outerBoundaryIs><LinearRing><coordinates>-46.3,-23.9 -46.31,-23.9 -46.31,-23.91 -46.3,-23.9</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
</Folder></Document></kml>"""
_pasta_k = tempfile.mkdtemp(prefix="wf_kml_")
_arq_kmz = os.path.join(_pasta_k, "projeto.kmz")
with _zip.ZipFile(_arq_kmz, "w") as _z:
    _z.writestr("doc.kml", _KML)
_lido = fttx.kml.ler(_arq_kmz)
checar(len(_lido["pontos"]) == 4 and len(_lido["linhas"]) == 2 and _lido["poligonos"] == 1,
       "le KMZ: pontos, linhas (MultiGeometry) e areas ficam de fora",
       (len(_lido["pontos"]), len(_lido["linhas"]), _lido["poligonos"]))
checar([p["tipo"] for p in _lido["pontos"]] == ["CTO", "CEO", "POP", "FALHA"],
       "adivinha o tipo pelo nome (CTO, CEO emenda, POP, rompimento = falha)",
       [p["tipo"] for p in _lido["pontos"]])
checar(_lido["pontos"][0]["desc"] == "Poste 33\nRua & Praia" and _lido["linhas"][0]["cor"] == "#0000ff",
       "descricao sem HTML e cor da linha pelo StyleMap", (_lido["pontos"][0]["desc"], _lido["linhas"][0]["cor"]))
_e_kml = None
_ruim = os.path.join(_pasta_k, "ruim.kml")
open(_ruim, "w", encoding="utf-8").write('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><kml>&a;</kml>')
try:
    fttx.kml.ler(_ruim)
except fttx.kml.ErroKml as _e:
    _e_kml = _e
checar(_e_kml is not None, "KML com entidade XML e recusado")


class _ImportarFalso:
    def __init__(self, parent, nome, dados, usados):
        self.resultado = {"grupos": {"Caixas": "AUTO", "Ocorrencias": "FALHA"}, "tracados": True, "pular": True}


_msgs = []
_orig = (fttx.DialogImportarKml, mb.showinfo, mb.showwarning)
fttx.DialogImportarKml = _ImportarFalso
mb.showinfo = lambda *a, **k: _msgs.append(a)
mb.showwarning = lambda *a, **k: _msgs.append(a)
_antes = len(tela.itens)
_r = tela.importar_kml(_arq_kmz)
app.update()
_r2 = tela.importar_kml(_arq_kmz)          # de novo: tudo pulado (nomes iguais)
fttx.DialogImportarKml = _orig[0]
app.update()
_por_nome = {i["titulo"]: i for i in tela.itens}
checar(_r["criados"] == 3 and _r["pulados"] == 1 and _r["tracados"] == 2 and len(tela.itens) == _antes + 3,
       "importa 3 itens e 2 tracados (o POP Centro ja existia: pulado)", _r)
checar(_por_nome["CTO-101"]["tipo"] == "CTO" and _por_nome["CEO 07 emenda"]["tipo"] == "CEO"
       and _por_nome["Rompimento Av. Ana Costa"]["tipo"] == "FALHA" and _por_nome["CTO-101"]["tem_coordenada"],
       "tipos certos e com localizacao")
checar(_por_nome["CTO-101"]["observacao"] == "Poste 33\nRua & Praia", "descricao vira a observacao")
checar(_r2["criados"] == 0 and _r2["tracados"] == 0 and _r2["pulados"] == 6,
       "importar de novo nao duplica itens nem tracados", _r2)
checar(len(tela.tracados) == 2 and any(l["id"].startswith("tr|") for l in tela.mapa_cidade.linhas)
       and tela.bt_tracados.winfo_manager() == "pack", "tracados aparecem no mapa e o botao Tracados",
       tela.bt_tracados.cget("text"))
_tr_id = "tr|" + tela.tracados[0]["id"]
checar(tela.mapa_cidade.linhas[0].get("cor") == "#0000ff", "tracado com a cor do KML")
_saida = os.path.join(_pasta_k, "exportado.kmz")
tela.exportar_kml(_saida)
_volta = fttx.kml.ler(_saida)
_nomes_v = {p["nome"]: p["tipo"] for p in _volta["pontos"]}
checar(_zip.is_zipfile(_saida) and _nomes_v.get("CTO-101") == "CTO" and _nomes_v.get("Rompimento Av. Ana Costa") == "FALHA"
       and len(_volta["linhas"]) == 2, "exporta KMZ e le de volta com os tipos (wasp_tipo) e os tracados",
       (len(_volta["pontos"]), len(_volta["linhas"])))
_sem_loc = len([i for i in tela.itens if not i["tem_coordenada"]])
checar(len(_volta["pontos"]) == len(tela.itens) - _sem_loc, "sem localizacao fica de fora do KMZ")

print("== poste com CEO, CTO e Reserva Tecnica (B1.8) ==")
checar(fttx.mapa.ROTULO_TIPO_LOCAL.get("POSTE") == "Poste" and "POSTE" in fttx.TIPOS_SEM_DIAGRAMA
       and fttx.nix_ui.icone("local-poste", "#ffffff", 32) is not None, "tipo Poste, sem diagrama, com icone")
_cid8 = tela.cidade["id"]
_p8 = app.conexao.criar_diagrama(_cid8, "Poste 01", {"versao": "B1.8", "equipamentos": [], "fusoes": [],
                                                    "local": {"tipo": "POSTE", "nome": "Poste 01",
                                                              "lat": -23.9701, "lon": -46.3401}})["id"]
tela.listar_diagramas()


class _NovaNoPoste:
    def __init__(self, parent, cidade, existentes=(), postes=(), poste=""):
        _visto8["postes"], _visto8["poste"] = list(postes), poste
        self.resultado = ("RESERVA", "Reserva no poste", True, "", poste)


_visto8 = {}
_orig_nd8 = fttx.DialogNovoDiagrama
fttx.DialogNovoDiagrama = _NovaNoPoste
_r8 = app.novo_diagrama(tela.cidade, poste=_p8)
fttx.DialogNovoDiagrama = _orig_nd8
app.update()
checar(_visto8.get("poste") == _p8 and (_p8, "Poste 01") in _visto8.get("postes", []),
       "janela de novo item recebe os postes e o poste escolhido", _visto8)
_i8 = tela._item(_r8)
checar(_i8 and _i8["poste"] == _p8 and (_i8["lat"], _i8["lon"]) == (-23.9701, -46.3401),
       "reserva criada presa no poste, na coordenada dele", _i8 and (_i8.get("poste"), _i8.get("lat")))
_cto8 = next(i for i in tela.itens if i["titulo"] == "CTO-101")
checar(tela.colocar_no_poste(_cto8, tela._item(_p8)), "coloca uma CTO que ja existia no poste")
_cto8 = tela._item(_cto8["id"])
checar(_cto8["poste"] == _p8 and _cto8["lat"] == -23.9701, "CTO passa para a coordenada do poste")
_marc8 = {m["id"]: m for m in tela.mapa_cidade.marcadores}
checar(_r8 not in _marc8 and _cto8["id"] not in _marc8 and _marc8[_p8]["qtd"] == 2,
       "no mapa: so o pino do poste, com o numero 2", _marc8.get(_p8))
_po8 = tela._item(_p8)
checar(sorted(e["titulo"] for e in _po8["no_poste"]) == ["CTO-101", "Reserva no poste"],
       "o poste sabe o que esta nele", _po8["no_poste"])
checar([b.nome_icone for b in tela.linhas_diagrama[_p8].botoes_acao][:2] == ["box", "image"]
       and "map-pin" in [b.nome_icone for b in tela.linhas_diagrama[_p8].botoes_acao],
       "cartao do poste: equipamentos, fotos, marcar no mapa",
       [b.nome_icone for b in tela.linhas_diagrama[_p8].botoes_acao])
_ac8 = [b.nome_icone for b in tela.linhas_diagrama[_r8].botoes_acao]
checar("x" in _ac8 and "map-pin" not in _ac8, "reserva presa: tirar do poste, sem marcar no mapa", _ac8)
# sem vinculo, no mesmo lugar do poste (servidor antigo / KMZ): o poste conta e mostra
_j8 = app.conexao.criar_diagrama(_cid8, "CEO junto", {"versao": "B1.8", "equipamentos": [], "fusoes": [],
                                                     "local": {"tipo": "CEO", "nome": "CEO junto",
                                                               "lat": -23.97011, "lon": -46.34011}})["id"]
tela.listar_diagramas()
_marc8 = {m["id"]: m for m in tela.mapa_cidade.marcadores}
checar(_j8 not in _marc8 and _marc8[_p8]["qtd"] == 3 and tela._item(_j8)["junto_de"] == _p8
       and tela._item(_j8)["poste"] == "", "item no mesmo lugar some sob o poste: o pino conta 3", _marc8.get(_p8))
_menu8 = tela._menu_do_poste(tela._item(_p8))
_rot8 = [_menu8.entrycget(k, "label") for k in range(_menu8.index("end") + 1)
         if _menu8.type(k) == "command"]
checar(any("CTO-101" in r for r in _rot8) and any("CEO junto" in r for r in _rot8)
       and "No mesmo lugar (sem vínculo)" in _rot8 and _rot8[-1] == "Equipamentos do poste...",
       "clique no pino do poste: lista presos e os do mesmo lugar", _rot8)
_menu8.destroy()
checar(tela.colocar_no_poste(tela._item(_j8), tela._item(_p8)) and tela._item(_j8)["poste"] == _p8,
       "prender no poste o que ja estava no mesmo lugar")
app.conexao.excluir_diagrama(_cid8, _j8)
tela.listar_diagramas()
_cto8 = tela._item(_cto8["id"])
tela._escolher_diagrama(_cto8, no_mapa=True)
checar(tela.mapa_cidade.escolhido == _p8, "escolher a CTO destaca o pino do poste", tela.mapa_cidade.escolhido)
_vistos_dp = {}


class _PosteRoteiro(fttx.DialogPoste):
    def body(self, master):
        r = super().body(master)
        _vistos_dp["texto"] = [w.cget("text") for w in master.winfo_children() if isinstance(w, fttx.ttk.Label)]
        self.after(200, lambda: self._fim(("abrir", _r8)))
        return r


_abertos8 = []
_orig_dp, _orig_af8 = fttx.DialogPoste, tela.abrir_fotos
fttx.DialogPoste = _PosteRoteiro
tela.abrir_fotos = lambda item, anexar=False: _abertos8.append(item["id"])
tela.abrir_item(_p8)
fttx.DialogPoste, tela.abrir_fotos = _orig_dp, _orig_af8
checar(any("(2)" in t for t in _vistos_dp.get("texto", [])) and _abertos8 == [_r8],
       "duplo clique no poste abre a janela dele; dali abre a reserva", (_vistos_dp, _abertos8))
_saida8 = os.path.join(_pasta_k, "postes.kmz")
tela.exportar_kml(_saida8)
_v8 = {p["nome"]: p for p in fttx.kml.ler(_saida8)["pontos"]}
checar(_v8["Poste 01"]["tipo"] == "POSTE" and _v8["CTO-101"]["poste"] == "Poste 01"
       and _v8["Reserva no poste"]["poste"] == "Poste 01" and _v8["CTO-101"]["desc"] == "Poste 33\nRua & Praia",
       "KMZ leva o poste e o vinculo (e a observacao nao ganha lixo)", (_v8["CTO-101"]["poste"], _v8["CTO-101"]["desc"]))
_KML8 = """<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Folder><name>Rede B</name>
 <Placemark><name>Poste 77</name><Point><coordinates>-46.3501,-23.9801,0</coordinates></Point></Placemark>
 <Placemark><name>CTO-77</name><Point><coordinates>-46.35011,-23.98011,0</coordinates></Point></Placemark>
 <Placemark><name>CEO-78</name><ExtendedData><Data name="wasp_poste"><value>Poste 77</value></Data></ExtendedData>
  <Point><coordinates>-46.36,-23.99,0</coordinates></Point></Placemark>
 <Placemark><name>CTO-79</name><Point><coordinates>-46.37,-23.99,0</coordinates></Point></Placemark>
</Folder></Document></kml>"""
_arq8 = os.path.join(_pasta_k, "postes-b.kml")
open(_arq8, "w", encoding="utf-8").write(_KML8)


class _Importar8:
    def __init__(self, parent, nome, dados, usados):
        self.resultado = {"grupos": {"Rede B": "AUTO"}, "tracados": False, "pular": True}


fttx.DialogImportarKml = _Importar8
_ri8 = tela.importar_kml(_arq8)
fttx.DialogImportarKml = _orig[0]
app.update()
_n8 = {i["titulo"]: i for i in tela.itens}
checar(_ri8["criados"] == 4 and _n8["Poste 77"]["tipo"] == "POSTE"
       and _n8["CTO-77"]["poste"] == _n8["Poste 77"]["id"] and _n8["CEO-78"]["poste"] == _n8["Poste 77"]["id"]
       and _n8["CTO-79"]["poste"] == "", "importar: poste reconhecido; CTO no mesmo lugar e CEO com wasp_poste presos nele",
       {k: _n8[k].get("poste") for k in ("CTO-77", "CEO-78", "CTO-79")})
checar(_n8["CEO-78"]["lat"] == _n8["Poste 77"]["lat"], "CEO presa vai para a coordenada do poste")
checar(tela.tirar_do_poste(tela._item(_r8)) and tela._item(_r8)["poste"] == ""
       and tela._item(_r8)["tem_coordenada"], "tirar do poste: fica onde o poste estava")
mb.askyesno = lambda *a, **k: True
tela.excluir_diagrama(tela._item(_p8))
app.update()
_cto8 = tela._item(_cto8["id"])
checar(tela._item(_p8) is None and _cto8["poste"] == "" and _cto8["lat"] == -23.9701,
       "excluir o poste solta a CTO no lugar dele", _cto8 and _cto8.get("poste"))
for _t8 in ("Poste 77", "CTO-77", "CEO-78", "CTO-79", "Reserva no poste"):
    app.conexao.excluir_diagrama(_cid8, _n8[_t8]["id"] if _t8 in _n8 else _r8)
tela.listar_diagramas()
app.update()
mb.askyesno = lambda *a, **k: True
checar(tela.excluir_tracados(tela.tracados[:1]) and len(tela.tracados) == 1, "admin exclui tracados")

print("== alterar o tracado no mapa (B0.90) ==")
_ev_at = lambda x, y: type("E", (), {"x": int(x), "y": int(y), "x_root": 0, "y_root": 0})()
_roteiro = {}


class _RotaRoteiro(fttx.DialogRotaCabo):
    """O dialogo de verdade, mexido com eventos de mouse falsos e OK no fim."""

    def body(self, master):
        r = super().body(master)
        self.after(300, self._roteiro)
        return r

    def _roteiro(self):
        m = self.mapa
        n0 = len(self.meio)
        _roteiro["inicial"] = list(self.meio)
        x0, y0 = m.tela_do_ponto(*self.meio[0])
        m._press(_ev_at(x0, y0))                       # arrasta o 1o ponto 40 px pra direita
        m._motion(_ev_at(x0 + 20, y0))
        m._motion(_ev_at(x0 + 40, y0))
        m._release(_ev_at(x0 + 40, y0))
        _roteiro["movido"] = self.meio[0]
        xa, ya = m.tela_do_ponto(*self.meio[0])
        xb, yb = m.tela_do_ponto(*self.meio[1])
        m._press(_ev_at((xa + xb) / 2, (ya + yb) / 2))  # clique no meio da linha: ponto novo
        m._release(_ev_at((xa + xb) / 2, (ya + yb) / 2))
        _roteiro["inserido"] = len(self.meio) == n0 + 1
        xi, yi = m.tela_do_ponto(*self.meio[1])
        m._direito(_ev_at(xi, yi))                     # botao direito tira o ponto
        _roteiro["tirado"] = len(self.meio) == n0
        m._press(_ev_at(4, 4))                         # clique longe da linha: continua
        m._release(_ev_at(4, 4))
        _roteiro["continuou"] = len(self.meio) == n0 + 1
        self._desfazer()                               # desfaz o ultimo
        _roteiro["desfez"] = len(self.meio) == n0
        self.ok()


_orig_rc = fttx.DialogRotaCabo
fttx.DialogRotaCabo = _RotaRoteiro
_tr0 = dict(tela.tracados[0])
_ok_tr = tela.alterar_tracado(_tr0)
fttx.DialogRotaCabo = _orig_rc
app.update()
_tr1 = next(t for t in app.conexao.tracados(tela.cidade["id"]) if t["id"] == _tr0["id"])
checar(_roteiro.get("inserido") and _roteiro.get("tirado") and _roteiro.get("continuou") and _roteiro.get("desfez"),
       "dialogo: clique na linha poe ponto, direito tira, fora continua, desfazer volta", _roteiro)
checar(_ok_tr and len(_tr1["pontos"]) == len(_tr0["pontos"]) and _tr1["pontos"][0][1] > _tr0["pontos"][0][1]
       and _tr1["pontos"][1:] == _tr0["pontos"][1:] and _tr1["nome"] == _tr0["nome"],
       "arrastar o ponto altera o tracado no servidor (resto igual)", (_tr0["pontos"], _tr1["pontos"]))
checar(tela.tracados[0]["pontos"] == _tr1["pontos"] and
       next(l for l in tela.mapa_cidade.linhas if l["id"] == "tr|" + _tr0["id"])["pontos"][0] == tuple(_tr1["pontos"][0]),
       "mapa da cidade redesenha o tracado alterado")
_menu_tr = []
_orig_menu = fttx.tk.Menu.add_command
fttx.tk.Menu.add_command = lambda self, **k: _menu_tr.append(k.get("label"))
_orig_popup = fttx.tk.Menu.tk_popup
fttx.tk.Menu.tk_popup = lambda self, *a: None
tela._escolheu_cabo("tr|" + _tr0["id"], 0, 0)
fttx.tk.Menu.add_command, fttx.tk.Menu.tk_popup = _orig_menu, _orig_popup
checar("Alterar traçado..." in _menu_tr, "clicar no tracado mostra Alterar traçado", _menu_tr)
fttx.DialogRotaCabo = type("Cancela", (), {"__init__": lambda self, *a, **k: setattr(self, "resultado", None)})
checar(tela.alterar_tracado(tela.tracados[0]) is False, "cancelar nao muda nada")
fttx.DialogRotaCabo = _orig_rc
fttx.DialogImportarKml, mb.showinfo, mb.showwarning = _orig
for _n in ("CTO-101", "CEO 07 emenda", "POP Centro", "Rompimento Av. Ana Costa"):
    if _n in _por_nome and _por_nome[_n]["id"] != _pop["id"]:
        app.conexao.excluir_diagrama(tela.cidade["id"], _por_nome[_n]["id"])
app.conexao.remover_tracados(tela.cidade["id"], [t["id"] for t in tela.tracados])
tela.listar_diagramas()
app.update()
checar(tela.bt_tracados.winfo_manager() == "", "sem tracados: botao some")


class _CidadeEditada:
    def __init__(self, parent, cidade=None, buscar_municipios=None, ao_escolher=None, ufs=None):
        self.cidade = cidade
        self.resultado = ("Santos Novo", "SP")


_orig_dc = fttx.DialogNovaCidade
fttx.DialogNovaCidade = _CidadeEditada
tela.editar_cidade()
fttx.DialogNovaCidade = _orig_dc
app.update()
checar(tela.lbl_cidade.cget("text") == "Santos Novo - SP" and tela.cidade["id"] == "santos-sp",
       "editar o nome da cidade", tela.lbl_cidade.cget("text"))
_orig_pt = fttx.perguntar_texto
fttx.perguntar_texto = lambda *a, **k: "POP Central"
tela.renomear_diagrama(next(i for i in tela.itens if i["id"] == _pop["id"]))
fttx.perguntar_texto = _orig_pt
app.update()
checar(next(i for i in tela.itens if i["id"] == _pop["id"])["titulo"] == "POP Central",
       "renomear o equipamento pelo lapis do cartao")
_qtd = len(tela.itens)
tela.excluir_diagrama(next(i for i in tela.itens if i["id"] == _ceo["id"]))
app.update()
checar(len(tela.itens) == _qtd - 1 and _ceo["id"] not in tela.linhas_diagrama,
       "excluir o equipamento pela lixeira do cartao (com confirmacao)")

print("== cabo entre locais (B0.48) ==")
_rp = fttx.Rede()
_rp.definir_local({"tipo": "POP", "nome": "POP Enlace", "lat": -23.960, "lon": -46.330})
_olt = _rp.add_equipamento("OLT", "OLT")
_pl = _olt.add_placa("GPON-16")
_dio = _rp.add_equipamento("DIO", fttx.TIPO_DIO, 12)
_cb = _rp.add_equipamento("Cabo Av. Ana Costa", fttx.TIPO_CABO, 12)
_rp.criar_fusao(_olt.id, _pl.id, 1, _dio.id, "F", 1)
_rp.criar_fusao(_dio.id, "T", 1, _cb.id, "A", 1)
_rp.definir_potencia(_olt.id, _pl.id, 1, 5.0)
_rc = fttx.Rede()
_rc.definir_local({"tipo": "CTO", "nome": "CTO Enlace", "lat": -23.966, "lon": -46.336})
_pop_e = app.conexao.criar_diagrama("santos-sp", "POP Enlace", _rp.to_dict())
_cto_e = app.conexao.criar_diagrama("santos-sp", "CTO Enlace", _rc.to_dict())
app.alteracoes_pendentes = False
app.abrir_diagrama(tela.cidade, _pop_e["id"])
app.update()
_respostas = [_cto_e["id"], "__novo__"]
_orig_lista, _orig_rota = fttx.DialogEscolherLista, fttx.DialogRotaCabo
fttx.DialogEscolherLista = type("FalsaLista", (), {"__init__": lambda self, *a, **k:
                                                   setattr(self, "resultado", _respostas.pop(0))})
_pts = [[-23.960, -46.330], [-23.963, -46.331], [-23.966, -46.336]]
fttx.DialogRotaCabo = type("FalsaRota", (), {"__init__": lambda self, *a, **k:
                                             setattr(self, "resultado", (_pts, fttx.distancia_rota(_pts)))})
_itens_menu = [i[1] for i in app._itens_menu_equipamento(_cb.id) if i]
checar("Ligar a outro local..." in _itens_menu, "menu do cabo: Ligar a outro local")
app.acao_ligar_cabo(_cb.id)
fttx.DialogEscolherLista, fttx.DialogRotaCabo = _orig_lista, _orig_rota
app.update()
_enl = app.rede.equipamentos[_cb.id].enlace
checar(_enl and _enl["diagrama"] == _cto_e["id"] and not app.alteracoes_pendentes,
       "cabo ligado e salvo deste lado", _enl)
_cto_srv = fttx.Rede.from_dict(app.conexao.abrir("santos-sp", _cto_e["id"])["conteudo"])
_cabo_la = [e for e in _cto_srv.equipamentos.values() if e.is_cabo()]
checar(len(_cabo_la) == 1 and _cabo_la[0].enlace["diagrama"] == _pop_e["id"]
       and _cabo_la[0].enlace["rota"][0] == _pts[-1], "o cabo foi criado do outro lado, com a rota ao contrario")
_comp = app._rede_para_sinal()
_pc = fttx.calcular_potencias(_comp)["portas"]
checar(any(k[0].startswith(_cto_e["id"] + "::") for k in _pc),
       "sinal da OLT segue pelo cabo ate o outro local")
checar("Abrir CTO Enlace" in [i[1] for i in app._itens_menu_equipamento(_cb.id) if i],
       "menu do cabo ligado: abrir o outro lado")
checar("CTO Enlace" in fttx._subtitulo(app.rede, app.rede.equipamentos[_cb.id]),
       "desenho do cabo mostra pra onde vai", fttx._subtitulo(app.rede, app.rede.equipamentos[_cb.id]))
app.acao_abrir_outro_lado(_cb.id)
app.update()
checar(app.documento["id"] == _cto_e["id"], "abrir o outro lado abre o diagrama do outro local")
_aco = app.rede.add_equipamento("Acomodador", fttx.TIPO_ACOMODADOR)
_sp = _aco.add_splitter("1x8 - CTO")
_cl = [e for e in app.rede.equipamentos.values() if e.is_cabo()][0]
app.rede.criar_fusao(_cl.id, "B", 1, _aco.id, _sp.id, 1)
app.mostrar_potencia = True
_pot = app._potencias()
checar(_pot and (_aco.id, _sp.id, 1) in _pot["portas"],
       "na CTO, o splitter recebe o sinal da OLT do POP", _pot and _pot["portas"].get((_aco.id, _sp.id, 1)))
app.acao_salvar()
app.mostrar_inicio()
tela.atualizar()
app.update()
checar(len(tela.mapa_cidade.linhas) == 1 and len(tela.mapa_cidade.linhas[0]["pontos"]) == 3,
       "mapa da cidade desenha o cabo pela rota", tela.mapa_cidade.linhas)
# B0.90: alterar o tracado do cabo direto do mapa da cidade
_lid = tela.mapa_cidade.linhas[0]["id"]
_novos = [[-23.960, -46.330], [-23.962, -46.333], [-23.965, -46.334], [-23.966, -46.336]]
_rota_args = {}


class _RotaNova:
    def __init__(self, parent, origem, destino, inicial=None, **k):
        _rota_args.update(origem=origem, destino=destino, inicial=inicial, titulo=k.get("titulo"))
        self.resultado = (_novos, fttx.distancia_rota(_novos))


_orig_rc = fttx.DialogRotaCabo
fttx.DialogRotaCabo = _RotaNova
_ok_rc = tela.alterar_rota_cabo(_lid)
fttx.DialogRotaCabo = _orig_rc
app.update()
_ea = [e for e in fttx.Rede.from_dict(app.conexao.abrir("santos-sp", _pop_e["id"])["conteudo"]).equipamentos.values()
       if e.enlace][0].enlace
_eb = [e for e in fttx.Rede.from_dict(app.conexao.abrir("santos-sp", _cto_e["id"])["conteudo"]).equipamentos.values()
       if e.enlace][0].enlace
_ini_pop = _rota_args.get("origem", {}).get("titulo") == "POP Enlace"
checar(_ok_rc and [list(p) for p in _rota_args["inicial"]] == _pts and _rota_args["destino"]["titulo"] == "CTO Enlace"
       if _ini_pop else _ok_rc and [list(p) for p in _rota_args["inicial"]] == _pts[::-1],
       "alterar tracado do cabo abre com a rota atual", _rota_args)
_esperado_a = _novos if _ini_pop else _novos[::-1]
checar([list(p) for p in _ea["rota"]] == _esperado_a and [list(p) for p in _eb["rota"]] == _esperado_a[::-1]
       and abs(_ea["metros"] - fttx.distancia_rota(_novos)) < 0.01 and abs(_eb["metros"] - _ea["metros"]) < 0.01,
       "rota e metragem novas gravadas nos dois locais", (_ea["rota"], _eb["rota"]))
checar(len(tela.mapa_cidade.linhas) == 1 and len(tela.mapa_cidade.linhas[0]["pontos"]) == 4,
       "mapa da cidade mostra o cabo com o tracado novo", tela.mapa_cidade.linhas)
_orig_ask = fttx.messagebox.askyesno
fttx.messagebox.askyesno = lambda *a, **k: True
app.abrir_diagrama(tela.cidade, _pop_e["id"])
app.acao_desligar_cabo(_cb.id)
fttx.messagebox.askyesno = _orig_ask
_cto_srv = fttx.Rede.from_dict(app.conexao.abrir("santos-sp", _cto_e["id"])["conteudo"])
checar(app.rede.equipamentos[_cb.id].enlace is None and
       not any(e.enlace for e in _cto_srv.equipamentos.values()), "desligar tira dos dois lados")
_mt = fttx.tk.Toplevel(app)
_pts_clicados = []
_mr = fttx.mapa.MapaWidget(_mt, fttx.TEMA, largura=300, altura=200, modo="rota",
                           ao_marcar=lambda la, lo: _pts_clicados.append((la, lo)), centro=(-23.96, -46.33),
                           baixador=lambda *a: (_ for _ in ()).throw(OSError("sem rede")))
_mr.pack()
_mt.update()
_ev = type("E", (), {"x": 150, "y": 100, "x_root": 0, "y_root": 0})()
_mr._press(_ev)
_mr._release(_ev)
checar(len(_pts_clicados) == 1 and _mr.marcador is None, "mapa da rota: clique vira ponto, sem pino")
_mr.definir_linhas([{"id": "x", "pontos": [(-23.96, -46.331), (-23.96, -46.329)]}])
checar(_mr.linha_em(150, 100) and _mr.linha_em(150, 160) is None, "acha o cabo perto do clique")
_mt.destroy()
app.alteracoes_pendentes = False
app.mostrar_inicio()
tela.atualizar()
app.update()

print("== criar conta e pedidos de acesso (B0.41) ==")
checar(tela.bt_pedidos.winfo_ismapped() and tela.bt_pedidos.cget("text") == "Pedidos de acesso",
       "administrador ve o botao de pedidos de acesso")
tela.sair()
app.update()
checar(app.conexao is None and tela.login.winfo_ismapped() and "token" not in nuvem.ler_sessao(),
       "sair volta pro login e esquece a sessao")
app.update()
checar(form.empresa and form.empresa["nome"] == "Junior Telecom" and form.campos["email"].get() == "tulio",
       "proximo login: empresa e e-mail ja vem preenchidos")
form.trocar_modo()
checar(form.modo == "criar" and set(form.campos) == {"empresa", "nome", "email", "senha", "senha2"}
       and form.var_dominio.get() == "@junior.com.br",
       "criar conta: empresa, nome, e-mail (com o dominio) e senha 2x")
for k, v in (("nome", "Bruno"), ("email", "bruno"), ("senha", "senha-bruno-1"),
             ("senha2", "outra-coisa")):
    form.campos[k].delete(0, "end")
    form.campos[k].insert(0, v)
form.enviar()
checar("não conferem" in form.msg.cget("text"), "senhas diferentes: avisa")
form.campos["senha2"].insert(0, "senha-bruno-1")
form.enviar()
app.update()
checar(form.modo == "entrar" and "Pedido enviado" in form.msg.cget("text")
       and "Junior Telecom" in form.msg.cget("text"), "pedido enviado e volta pro Entrar",
       form.msg.cget("text"))
form.campos["email"].delete(0, "end")
form.campos["email"].insert(0, "bruno")
form.campos["senha"].insert(0, "senha-bruno-1")
form.enviar()
checar(app.conexao is None and "aguarda a aprovacao" in form.msg.cget("text"),
       "conta pendente nao entra ate aprovar", form.msg.cget("text"))
form.trocar_modo()
for k, v in (("nome", "Carla"), ("email", "carla"), ("senha", "senha-carla-1"),
             ("senha2", "senha-carla-1")):
    form.campos[k].delete(0, "end")
    form.campos[k].insert(0, v)
form.enviar()
app.update()
checar(form.modo == "entrar" and "Já pode entrar" not in form.msg.cget("text"),
       "B1.9: Criar conta nao entra mais na hora (precisa confirmar o e-mail)", form.msg.cget("text"))
try:
    nuvem.Conexao.entrar_email("carla@junior.com.br", "senha-carla-1")
    _carla_entrou = True
except nuvem.ErroServidor:
    _carla_entrou = False
checar(not _carla_entrou,
       "B1.9: a conta nova nao entra antes de confirmar/aprovar")
_arm = srv.RequestHandlerClass.armazem
_emp_c, _ = _arm.empresa_do_email("carla@junior.com.br")
_arm.decidir_pedido(_emp_c, "carla@junior.com.br", False)   # o resto do teste conta 1 pedido (o do Bruno)
# B1.9: conta nova que precisa confirmar o e-mail: a mensagem do servidor aparece como veio
_criar_conta_orig = nuvem.Conexao.criar_conta
_msg_srv = ("Enviamos um link para dani@junior.com.br. Abra o e-mail e confirme; depois "
            "é só entrar com o seu e-mail e a senha.")
nuvem.Conexao.criar_conta = classmethod(lambda cls, *a, **k: {
    "status": "pendente", "confirmar_email": True, "empresa_nome": "Junior Telecom", "mensagem": _msg_srv})
form.trocar_modo()
for k, v in (("nome", "Dani"), ("email", "dani"), ("senha", "senha-dani-12"),
             ("senha2", "senha-dani-12")):
    form.campos[k].delete(0, "end")
    form.campos[k].insert(0, v)
form.enviar()
app.update()
nuvem.Conexao.criar_conta = _criar_conta_orig
checar(form.modo == "entrar" and form.msg.cget("text") == _msg_srv,
       "B1.9: Criar conta mostra a mensagem do servidor (confirmar o e-mail)", form.msg.cget("text"))
_tmp_c = nuvem.Conexao.entrar_email("ana@junior.com.br", "senha-teste-456")
checar(_tmp_c.info.get("papel") == "usuario", "(a Ana e usuaria comum)")
_salva = app.conexao
app.conexao = _tmp_c
tela.escolher_cidade(_tmp_c.cidades()[0])
app.update()
_l2 = next(iter(tela.linhas_diagrama.values()))
checar(tela.bt_excluir_cidade.winfo_manager() == "pack" and tela.bt_editar_cidade.winfo_manager() == "pack"
       and [b.nome_icone for b in _l2.botoes_acao] == ["image", "pencil", "trash-2"],
       "B0.92: usuaria comum tambem exclui (fotos, lapis e lixeira)")
app.conexao = _salva
tela.cidade = None
form.campos["senha"].insert(0, "senha-teste-123")
form.campos["email"].delete(0, "end")
form.campos["email"].insert(0, "tulio")
form.enviar()
app.update()
checar(tela.bt_pedidos.cget("text") == "Pedidos de acesso (1)", "admin ve 1 pedido aguardando",
       tela.bt_pedidos.cget("text"))
janela = fttx.DialogPedidos(app)
app.update()
_textos = [w.cget("text") for w in janela.lista.corpo.winfo_children()[0].winfo_children()
           if isinstance(w, fttx.nix_ui.BotaoIcone)]
checar("Liberar gestor" in _textos and "Liberar t\u00e9cnico" in _textos,
       "pedido: liberar como gestor ou como tecnico (B0.51)", _textos)
janela.decidir("bruno@junior.com.br", True, "gestor")
app.update()
janela.destroy()
checar(tela.bt_pedidos.cget("text") == "Pedidos de acesso", "aprovado: some da lista")
_bruno = nuvem.Conexao.entrar_email("bruno@junior.com.br", "senha-bruno-1")
checar(_bruno.info["nome"] == "Bruno" and _bruno.info["papel"] == "gestor",
       "depois de liberado como gestor, entra como gestor", _bruno.info.get("papel"))
nuvem.gravar_sessao(dict(app.conexao.info, url=app.conexao.url, token=app.conexao.token))
tela.sair()
app.update()
app.acao_exemplo()
app.update()

print("== satelite ate o zoom 18 (B0.43) ==")
_t = fttx.tk.Toplevel(app)
_m = fttx.mapa.MapaWidget(_t, fttx.TEMA, fonte="satelite", centro=(-7.23, -35.88), zoom=19,
                          baixador=lambda f, z, x, y: (_ for _ in ()).throw(
                              fttx.mapa.ErroMapa("sem imagem neste zoom (500)", sem_imagem=True)))
_m.pack()
checar(_m.zoom == 18, "satelite abre no maximo no zoom 18", _m.zoom)
_m._roda(__import__("types").SimpleNamespace(x=100, y=100, delta=120))
checar(_m.zoom == 18, "roda do mouse nao passa do 18 no satelite")
for _ in range(30):
    _t.update()
    __import__("time").sleep(0.02)
checar(_m._falhas and _m.erro_rede is None, "falta de foto nao vira aviso de 'sem conexao'")
_m.trocar_fonte("mapa")
_m.aplicar_zoom(+1)
checar(_m.zoom == 19, "no mapa de ruas da pra ir ate o 19")
_m.trocar_fonte("satelite")
checar(_m.zoom == 18, "voltando pro satelite, o zoom desce pro 18")
_t.destroy()

print("== atalhos com Ctrl valem na busca avancada e nas pendencias ==")
app.acao_exemplo()
app.update()
app.acao_busca_avancada()
app.update()
_jb = app._janela_busca
_jb.focus_force()
_jb.update()
_ev = types.SimpleNamespace(widget=_jb.e_termo)
checar(app._evento_na_principal(_ev, True) and not app._evento_na_principal(_ev),
       "na busca avancada valem os atalhos com Ctrl, nao os de uma letra")
app.rede.equipamentos["DIO-02"].pos_x += 5
app._snapshot()
app.rede.equipamentos["DIO-02"].pos_x += 5
_rede_antes = app.rede
_jb.event_generate("<Control-z>")
_jb.update()
checar(app.rede is not _rede_antes and _jb.rede is app.rede,
       "Ctrl+Z na busca avancada desfaz e a busca passa a olhar a rede nova")
_eqs = len(app.rede.equipamentos)
app._sel_eq_id = "DIO-01"
_jb.event_generate("<Delete>")
_jb.event_generate("<KeyPress-p>")
_jb.update()
checar(len(app.rede.equipamentos) == _eqs, "Delete/letras na busca continuam sem mexer no diagrama")
_jb.destroy()
app._sel_eq_id = None
app.update()
app.acao_pendencias()
app.update()
_jp = app._janela_pendencias
_rede_antes = app.rede
app._snapshot()
app.rede.equipamentos["DIO-02"].pos_x += 5
_jp.focus_force()
_jp.update()
_jp.event_generate("<Control-z>")
_jp.update()
checar(app.rede is not _rede_antes and _jp.rede is app.rede,
       "Ctrl+Z nas pendencias desfaz e a lista passa a olhar a rede nova")
_outra = fttx.tk.Toplevel(app)
checar(not app._evento_na_principal(types.SimpleNamespace(widget=_outra), True),
       "outras janelas continuam sem os atalhos do editor")
_outra.destroy()
_jp.destroy()
app.update()

print("== atalhos globais nao vazam pros dialogos ==")
app.acao_exemplo()
app.update()
app._snapshot()                                   # um passo anterior no historico
app.rede.equipamentos["DIO-02"].pos_x += 5
app._marcar_alterado()
_passos0 = len(app._historico)
_eqs0 = len(app.rede.equipamentos)
app._sel_eq_id = "DIO-01"
_dlg_res = {}


def _dentro_da_porta():
    dlg = [x for x in app.winfo_children() if isinstance(x, fttx.DialogPorta)][0]
    dlg.lista.focus_force()
    dlg.update()
    dlg.lista.event_generate("<Control-z>")
    dlg.update()
    _dlg_res["rede_trocada"] = dlg.rede is not app.rede
    dlg.rede.criar_fusao("DIO-02", "T", 1, "DIO-02", "T", 2, "NOVA")
    for tecla in ("<KeyPress-i>", "<KeyPress-p>"):
        dlg.lista.event_generate(tecla)
    dlg.lista.event_generate("<Control-d>")
    dlg.update()
    _dlg_res["eqs_ctrl_d"] = len(app.rede.equipamentos)
    dlg.lista.event_generate("<Delete>")
    dlg.update()
    _dlg_res["eqs_delete"] = len(app.rede.equipamentos)
    _sel = {"eq_id": "DIO-01", "modulo_id": "T", "porta_num": 1}
    app.porta_selecionada = _sel
    app._tecla_esc(types.SimpleNamespace(widget=dlg.lista))
    _dlg_res["sel_depois_esc"] = app.porta_selecionada is _sel
    app.porta_selecionada = None
    _dlg_res["potencia"] = app.mostrar_potencia
    dlg.ok()


_pot0 = app.mostrar_potencia
app.after(300, _dentro_da_porta)
app.abrir_porta(("DIO-02", "T", 1))
app.update()
checar(_dlg_res.get("rede_trocada") is False, "Ctrl+Z num dialogo nao troca a rede por tras dele")
checar(any(f.rotulo == "NOVA" for f in app.rede.fusoes.values()),
       "fusao feita no dialogo fica na rede")
checar(_dlg_res.get("eqs_ctrl_d") == _eqs0, "Ctrl+D no dialogo nao duplica por tras",
       _dlg_res.get("eqs_ctrl_d"))
checar(_dlg_res.get("eqs_delete") == _dlg_res.get("eqs_ctrl_d"),
       "Delete no dialogo nao exclui o equipamento", _dlg_res.get("eqs_delete"))
checar(_dlg_res.get("potencia") == _pot0, "P no dialogo nao liga a potencia")
checar(_dlg_res.get("sel_depois_esc") is True, "Esc do dialogo nao limpa a selecao")
checar(len(app._historico) == _passos0 + 1, "abrir a porta guarda so um passo", len(app._historico))
# Delete nas fotos para ali: nao chega no 'excluir equipamento'
_fotos = fttx.DialogImagens(types.SimpleNamespace(app=app, cidade={"id": "x"}),
                            {"id": "d", "tipo": "CTO", "titulo": "t", "imagens": []})
_fotos.update()
app._selecionar_equipamento("DIO-01")
_fotos.focus_force()
_fotos.event_generate("<Delete>")
_fotos.update()
checar(len(app.rede.equipamentos) == _eqs0, "Delete nas fotos nao apaga equipamento")
_fotos.destroy()

print("== Ctrl+K / Ctrl+O num campo nao editam o texto ==")
_cidade_orig = fttx.App._cidade_em_uso
fttx.App._cidade_em_uso = lambda self: None
_campo = fttx.tk.Entry(app)
_campo.place(x=0, y=0)
_campo.insert(0, "texto importante")
_campo.icursor(5)
_txt = fttx.tk.Text(app, height=2)
_txt.place(x=0, y=30)
_txt.insert("1.0", "linha um")
_txt.mark_set("insert", "1.2")
app.update()
if app.paleta is not None:
    app.fechar_paleta()
_campo.focus_force()
app.update()
_campo.event_generate("<Control-k>")
app.update()
checar(_campo.get() == "texto importante", "Ctrl+K no campo nao apaga o texto", repr(_campo.get()))
checar(app.paleta is not None, "Ctrl+K no campo abre a paleta")
app.fechar_paleta()
_txt.focus_force()
app.update()
_txt.event_generate("<Control-o>")
_txt.event_generate("<Control-k>")
app.update()
checar(_txt.get("1.0", "end-1c") == "linha um", "Ctrl+O / Ctrl+K no texto nao mexem nele",
       repr(_txt.get("1.0", "end-1c")))
if app.paleta is not None:
    app.fechar_paleta()
_campo.destroy()
_txt.destroy()
fttx.App._cidade_em_uso = _cidade_orig

print("== rede vazia ==")
app.rede = fttx.Rede()
app.atualizar_tudo(centralizar=True)
app.update()
checar(app.vazio.winfo_ismapped() and not app.painel_detalhe.winfo_ismapped(),
       "rede vazia mostra o convite pra comecar")

print("== splitter desbalanceado nos dialogos ==")
_visto_sp = {}
_rede_sp = fttx.Rede()
_aco_sp = _rede_sp.add_equipamento("Acomodador", fttx.TIPO_ACOMODADOR)


class _NovoSplitterRoteiro(fttx.DialogNovoModulo):
    def wait_window(self, janela=None):
        valores = list(self.nametowidget(self.initial_focus).cget("values"))
        _visto_sp["valores"] = valores
        self.var_tipo.set("1x2 10/90")
        self._atualiza()
        _visto_sp["info"] = self.info.cget("text")
        self.var_tipo.set("1x8")
        self._atualiza()
        _visto_sp["info_bal"] = self.info.cget("text")
        self.var_tipo.set("1x2 10/90")
        self.ok()


_dlg_sp = _NovoSplitterRoteiro(app, _aco_sp)
_vals = _visto_sp.get("valores") or []
checar(_vals[:1] == ["1x2"] and _vals[-1] == "1x2 45/55" and _vals.index("1x16 - CTO") < _vals.index("1x2 1/99"),
       "combo de splitter: balanceados primeiro, desbalanceados no fim", _vals)
checar("S1 = 10%" in _visto_sp.get("info", "") and "S2 = 90%" in _visto_sp.get("info", "")
       and "10.5 dB" in _visto_sp.get("info", ""), "dialogo explica S1 10% / S2 90%", _visto_sp.get("info"))
checar(_visto_sp.get("info_bal") == "Splitter 1x8: porta 1 = entrada (ENT), 8 saídas.",
       "texto do balanceado nao mudou", _visto_sp.get("info_bal"))
checar(_dlg_sp.resultado and _dlg_sp.resultado[0] == "1x2 10/90", "dialogo devolve o tipo desbalanceado",
       _dlg_sp.resultado)

print("== B1.9: desfazer ate o salvo, 5xx vai pra fila, disco cheio, erros ==")
import http.server as _hs
import waspfiber_nuvem as _nv19


class _Responde502(_hs.BaseHTTPRequestHandler):
    def _502(self):
        self.send_response(502)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html>Bad Gateway</html>")
    do_GET = do_PUT = do_POST = _502

    def log_message(self, *a):
        pass


_srv502 = _hs.HTTPServer(("127.0.0.1", 0), _Responde502)
threading.Thread(target=_srv502.serve_forever, daemon=True).start()
app.acao_exemplo()
app.update()
app.documento = {"cidade": {"id": "c19", "titulo": "C19"}, "id": "d19", "versao": "v1"}
_conexao_antes = app.conexao
app.conexao = _nv19.Conexao("http://127.0.0.1:%d" % _srv502.server_address[1], "tok")
_sync = app._sincronizar
app._sincronizar = lambda avisar=False: None      # (a automatica nao entra no meio)
checar(app.acao_salvar() and not app.alteracoes_pendentes and _nv19.pendente_de("c19", "d19"),
       "servidor com 502: o Salvar guarda na fila (nao so avisa)")
app._snapshot()
app.rede.add_equipamento("Cabo B19", fttx.TIPO_CABO, 12)
app._marcar_alterado()
checar(app.alteracoes_pendentes, "alterou: pendente")
app.acao_desfazer()
app.update()
checar(not app.alteracoes_pendentes and "(não salvo)" not in app.title(),
       "desfazer ate o estado salvo limpa o 'nao salvo'", app.title())
app.acao_refazer()
app.update()
checar(app.alteracoes_pendentes, "refazer volta a ficar pendente")
# disco cheio na fila: nada some, avisa e nao fecha
_enf = _nv19.enfileirar
_avisos19 = []
mb.showwarning = lambda *a, **k: _avisos19.append(a)


def _disco_cheio(*a, **k):
    raise OSError(28, "No space left on device")


_nv19.enfileirar = _disco_cheio
fttx.nuvem.enfileirar = _disco_cheio
checar(app.acao_salvar() is False and app.alteracoes_pendentes and fttx.ler_autosave()[0] is not None
       and _avisos19 and "espaço" in _avisos19[-1][1],
       "fila sem espaco: avisa, continua pendente e a recuperacao fica", _avisos19[-1:])
mb.askyesnocancel = lambda *a, **k: True          # Sair -> "Sim, salvar" (e o salvar falha)
_destruiu = []
_destroy = app.destroy
app.destroy = lambda: _destruiu.append(1)
app.acao_sair()
checar(not _destruiu and fttx.ler_autosave()[0] is not None,
       "sair com o salvar falhando: nao fecha nem apaga a recuperacao")
mb.askyesnocancel = lambda *a, **k: False         # agora "descartar": ai pode apagar
app.acao_sair()
checar(_destruiu and fttx.ler_autosave()[0] is None, "descartar de proposito apaga a recuperacao")
app.destroy = _destroy
_nv19.enfileirar = fttx.nuvem.enfileirar = _enf
mb.showwarning = lambda *a, **k: None
_nv19.tirar_da_fila("c19", "d19")
app.conexao = _conexao_antes
app._sincronizar = _sync
_srv502.shutdown()
# erro num clique: erros.log + um aviso so (sem enxurrada)
_erros_vistos = []
mb.showerror = lambda *a, **k: _erros_vistos.append(a)
fttx._ULTIMO_AVISO_ERRO[0] = 0.0
try:
    raise ZeroDivisionError("clique b19")
except ZeroDivisionError:
    _ei = sys.exc_info()
app.report_callback_exception(*_ei)
app.report_callback_exception(*_ei)
mb.showerror = lambda *a, **k: None
_log19 = fttx.caminho_log_erros()
checar(len(_erros_vistos) == 1 and "erros.log" in _erros_vistos[0][1]
       and open(_log19, encoding="utf-8").read().count("ZeroDivisionError: clique b19") == 2,
       "erro de interface: grava no erros.log e avisa uma vez", _erros_vistos)

app.acao_exemplo()
app.update()
app.update_idletasks()
os.system("import -window root %s/gui_b024.png 2>/dev/null" % PASTA)
app.destroy()
srv.shutdown()

print()
if FALHAS:
    print("!! %d FALHA(S): %s" % (len(FALHAS), "; ".join(FALHAS)))
    raise SystemExit(1)
print("TODOS OS TESTES DE INTERFACE PASSARAM")
