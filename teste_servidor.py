"""Testa o Servidor WaspFiber junto com o cliente (waspfiber_nuvem), sem
internet: sobe o servidor aqui mesmo numa porta livre.
Rodar:  python teste_servidor.py"""
import os
import sys
import tempfile
import threading
import time

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="waspfiber_appdata_")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "servidor"))
import waspfiber_servidor as ws
import waspfiber_nuvem as nuvem
from waspfiber import Rede, TIPO_DIO, TIPO_CABO

FALHAS = []


def checar(condicao, descricao, detalhe=""):
    print("  %s %s%s" % ("[ok]  " if condicao else "[FALHOU]", descricao,
                         ("  -> " + str(detalhe)) if detalhe else ""))
    if not condicao:
        FALHAS.append(descricao)


def erro_de(funcao):
    try:
        funcao()
    except nuvem.ErroServidor as erro:
        return erro
    return None


dados = tempfile.mkdtemp(prefix="waspfiber_dados_")
srv = ws.criar_servidor(dados, "127.0.0.1", 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
nuvem.SERVIDOR_PADRAO = url          # o endereco e fixo no programa; no teste, o local
arm = srv.RequestHandlerClass.armazem

print("== contas ==")
arm.criar_empresa("Junior Telecom", "Junior Telecom LTDA")
arm.definir_usuario("junior-telecom", "Tulio", "Tulio R.", "senha-forte-123", "admin")
arm.criar_empresa("outro-provedor", "Outro Provedor")
arm.definir_usuario("outro-provedor", "ana", "Ana", "outra-senha-456")
try:
    arm.definir_usuario("junior-telecom", "x", "X", "curta")
    checar(False, "senha curta recusada")
except ValueError:
    checar(True, "senha curta recusada")
usuarios = ws._ler_json(os.path.join(dados, "empresas", "junior-telecom", "usuarios.json"))
checar("senha-forte-123" not in str(usuarios) and usuarios["tulio"]["hash"],
       "senha guardada so como hash (PBKDF2)")
checar(nuvem.Conexao(url).saude()["servidor"] == "WaspFiber", "servidor responde /api/saude")
t0 = time.time()
e = erro_de(lambda: nuvem.Conexao.entrar(url, "junior-telecom", "tulio", "errada"))
checar(e and e.status == 401 and time.time() - t0 >= 0.9, "senha errada: 401 e espera 1 s")
c = nuvem.Conexao.entrar(url, "Junior Telecom", "TULIO", "senha-forte-123")
checar(c.token and c.info["empresa_nome"] == "Junior Telecom LTDA", "login (empresa e usuario sem diferenciar maiuscula)")
salvo = nuvem.ler_sessao()
checar(salvo.get("token") == c.token and "senha" not in str(salvo),
       "sessao lembrada no PC sem a senha")
checar(nuvem.Conexao.da_sessao_salva().conferir()["nome"] == "Tulio R.", "sessao salva continua valendo")
e = erro_de(lambda: nuvem.Conexao(url, "token-falso").cidades())
checar(e and e.status == 401, "sem login nao lista nada")

print("== cidades e diagramas ==")
checar(c.cidades() == [], "empresa nova sem cidades")
cid = c.criar_cidade("Santos", "sp")
checar(cid["id"] == "santos-sp" and cid["titulo"] == "Santos - SP", "cria cidade", cid)
e = erro_de(lambda: c.criar_cidade("Santos", "SP"))
checar(e and e.status == 409, "cidade repetida: 409")
e = erro_de(lambda: c.criar_cidade("X", "ZZ"))
checar(e and e.status == 400, "UF invalida: 400")
r = Rede()
r.definir_local({"tipo": "CTO", "nome": "CTO Gonzaga 03", "cidade": "Santos - SP"})
r.add_equipamento("Cabo", TIPO_CABO, 12)
novo = c.criar_diagrama("santos-sp", "CTO Gonzaga 03", r.to_dict())
checar(novo["id"] == "cto-gonzaga-03" and novo["versao"], "cria diagrama", novo)
novo2 = c.criar_diagrama("santos-sp", "CTO Gonzaga 03", r.to_dict())
checar(novo2["id"] == "cto-gonzaga-03-2", "nome repetido ganha -2")
lista = c.diagramas("santos-sp")
r_coord = Rede()
r_coord.definir_local({"tipo": "POP", "nome": "POP com ponto", "lat": -23.93, "lon": -46.33})
c.criar_diagrama("santos-sp", "POP com ponto", r_coord.to_dict())
pop = next(i for i in c.diagramas("santos-sp") if i["tipo"] == "POP")
checar(pop["lat"] == -23.93 and pop["lon"] == -46.33 and pop["tem_coordenada"],
       "lista de diagramas traz a coordenada (pro mapa da cidade)")
lista = [i for i in c.diagramas("santos-sp") if i["tipo"] == "CTO"]
checar("lat" not in lista[0], "sem coordenada: nao manda lat/lon")
checar(len(lista) == 2 and lista[0]["tipo"] == "CTO" and lista[0]["equipamentos"] == 1
       and lista[0]["alterado_por"] == "Tulio R.", "lista diagramas com resumo", lista[0])
aberto = c.abrir("santos-sp", "cto-gonzaga-03")
checar(Rede.from_dict(aberto["conteudo"]).local["nome"] == "CTO Gonzaga 03", "abre o diagrama")
c2 = nuvem.Conexao.entrar(url, "outro-provedor", "ana", "outra-senha-456")
checar(c2.cidades() == [] and erro_de(lambda: c2.diagramas("santos-sp")).status == 404,
       "outra empresa nao ve as cidades da Junior")

print("== salvar e conflito ==")
r2 = Rede.from_dict(aberto["conteudo"])
r2.add_equipamento("Cabo 2", TIPO_CABO, 24)
s1 = c.salvar("santos-sp", "cto-gonzaga-03", r2.to_dict(), aberto["versao"])
checar(s1["versao"] != aberto["versao"], "salva e ganha versao nova")
e = erro_de(lambda: c.salvar("santos-sp", "cto-gonzaga-03", r2.to_dict(), aberto["versao"]))
checar(e and e.status == 409 and e.extra.get("alterado_por") == "Tulio R.",
       "salvar em cima de versao velha: 409 com quem alterou", e and e.extra)
forcado = c.salvar("santos-sp", "cto-gonzaga-03", r2.to_dict(), aberto["versao"], forcar=True)
checar(forcado["versao"], "forcar salva mesmo assim")
hist = os.path.join(dados, "empresas", "junior-telecom", "cidades", "santos-sp", "historico",
                    "cto-gonzaga-03")
checar(os.path.isdir(hist) and len(os.listdir(hist)) >= 1, "guarda as versoes anteriores (historico)")
e = erro_de(lambda: c.salvar("santos-sp", "cto-gonzaga-03", {"nada": 1}, forcado["versao"]))
checar(e and e.status == 400, "recusa conteudo que nao e diagrama")
e = erro_de(lambda: c.abrir("santos-sp", "../../etc"))
checar(e and e.status in (404,), "nao deixa sair da pasta (..)")

print("== sem conexao: guarda e envia depois ==")
fora = nuvem.Conexao("http://127.0.0.1:9", c.token)
e = erro_de(lambda: fora.salvar("santos-sp", "cto-gonzaga-03", r2.to_dict(), forcado["versao"]))
checar(e and e.sem_conexao, "servidor fora: erro sem_conexao")
r2.add_equipamento("Cabo 3", TIPO_CABO, 12)
nuvem.enfileirar("santos-sp", "cto-gonzaga-03", r2.to_dict(), forcado["versao"], "CTO Gonzaga 03")
checar(len(nuvem.pendentes()) == 1 and nuvem.pendente_de("santos-sp", "cto-gonzaga-03"),
       "fica na fila de envio")
res = nuvem.enviar_pendentes(fora)
checar(res["falhou"] and len(nuvem.pendentes()) == 1, "sem servidor: continua na fila")
res = nuvem.enviar_pendentes(c)
checar(res["enviados"] == ["CTO Gonzaga 03"] and nuvem.pendentes() == [],
       "servidor voltou: envia e apaga a copia temporaria", res)
checar(len(c.abrir("santos-sp", "cto-gonzaga-03")["conteudo"]["equipamentos"]) == 3,
       "o que estava na fila chegou no servidor")
velho = c.abrir("santos-sp", "cto-gonzaga-03")["versao"]
nuvem.enfileirar("santos-sp", "cto-gonzaga-03", r.to_dict(), "versao-velha", "CTO Gonzaga 03")
res = nuvem.enviar_pendentes(c)
checar(len(res["copias"]) == 1 and c.abrir("santos-sp", "cto-gonzaga-03")["versao"] == velho
       and len(c.diagramas("santos-sp")) == 4,
       "conflito na fila: vira copia, nao apaga o trabalho de ninguem", res)
print("== e-mail, dominio e criar conta (B0.41) ==")
arm.definir_dominio("junior-telecom", "@JuniorTelecom.com.br")
try:
    arm.definir_dominio("outro-provedor", "juniortelecom.com.br")
    checar(False, "dominio de outra empresa recusado")
except ValueError:
    checar(True, "dominio de outra empresa recusado")
checar(nuvem.Conexao.empresa_do_email("x@juniortelecom.com.br", url) == "Junior Telecom LTDA",
       "empresa pelo dominio do e-mail")
checar(nuvem.Conexao.empresa_do_email("x@gmail.com", url) is None, "dominio sem empresa: None")
emps = nuvem.Conexao.empresas(url)
checar(emps == [{"id": "junior-telecom", "nome": "Junior Telecom LTDA", "dominios": ["juniortelecom.com.br"]}],
       "lista publica de empresas: so as com dominio, so nome e dominio", emps)
e = erro_de(lambda: nuvem.Conexao.criar_conta("Zé", "ze@gmail.com", "senha-do-ze-1", url))
checar(e and e.status == 400 and "dominio" in str(e), "criar conta com dominio de fora: recusa")
r = nuvem.Conexao.criar_conta("Zé Técnico", "Ze@JuniorTelecom.com.br", "senha-do-ze-1", url)
checar(r["status"] == "pendente" and r["empresa_nome"] == "Junior Telecom LTDA", "conta criada pendente")
r2 = nuvem.Conexao.criar_conta("Outro Zé", "ze@juniortelecom.com.br", "senha-do-intruso", url)
checar(r2 == r, "e-mail repetido: mesma resposta de conta nova (nao revela quem tem conta)", r2)
checar(ws._ler_json(os.path.join(dados, "empresas", "junior-telecom", "usuarios.json"))
       ["ze@juniortelecom.com.br"]["nome"] == "Zé Técnico", "e-mail repetido nao mexe na conta que existe")
e = erro_de(lambda: nuvem.Conexao.entrar_email("ze@juniortelecom.com.br", "senha-do-ze-1", url))
checar(e and e.status == 401 and "aprovacao" in str(e),
       "pendente nao entra (401 igual a senha errada: nao revela quem tem conta)", e and str(e))
arm.renomear_usuario("junior-telecom", "tulio", "tulio@juniortelecom.com.br")
adm = nuvem.Conexao.entrar_email("TULIO@juniortelecom.com.br", "senha-forte-123", url)
checar(adm.info["papel"] == "admin" and adm.info["empresa"] == "junior-telecom",
       "login por e-mail (renomeado, mantem a senha e o papel)")
checar([p["email"] for p in adm.pedidos()] == ["ze@juniortelecom.com.br"], "admin ve o pedido")
comum = nuvem.Conexao.entrar(url, "outro-provedor", "ana", "outra-senha-456")
e = erro_de(lambda: comum.pedidos())
checar(e and e.status == 403, "quem nao e admin nao ve pedidos")
adm.decidir_pedido("ze@juniortelecom.com.br", True)
ze = nuvem.Conexao.entrar_email("ze@juniortelecom.com.br", "senha-do-ze-1", url)
checar(ze.info["papel"] == "tecnico" and ze.cidades()[0]["id"] == "santos-sp",
       "aprovado como tecnico: entra e ve as cidades da empresa")
e = erro_de(lambda: ze.pedidos())
checar(e and e.status == 403, "tecnico nao libera acessos")
nuvem.Conexao.criar_conta("Gestora", "gestora@juniortelecom.com.br", "senha-gestora-1", url)
e = erro_de(lambda: adm.decidir_pedido("gestora@juniortelecom.com.br", True, "chefao"))
checar(e and e.status == 400, "papel desconhecido: recusa (B0.51)")
adm.decidir_pedido("gestora@juniortelecom.com.br", True, "gestor")
gestora = nuvem.Conexao.entrar_email("gestora@juniortelecom.com.br", "senha-gestora-1", url)
checar(gestora.info["papel"] == "gestor" and gestora.pedidos() == [],
       "liberado como gestor: ve os pedidos de acesso (B0.51)")
nuvem.Conexao.criar_conta("Intruso", "intruso@juniortelecom.com.br", "senha-intruso-1", url)
adm.decidir_pedido("intruso@juniortelecom.com.br", False)
e = erro_de(lambda: nuvem.Conexao.entrar_email("intruso@juniortelecom.com.br", "senha-intruso-1", url))
checar(e and e.status == 401 and adm.pedidos() == [], "recusado: conta apagada")
c = nuvem.Conexao.entrar(url, "junior-telecom", "tulio@juniortelecom.com.br", "senha-forte-123")

print("== renomear e excluir (B0.45) ==")
cid2 = c.criar_cidade("Cubatao", "SP")
ren = c.renomear_cidade(cid2["id"], "Bertioga", "SP")
checar(ren["id"] == cid2["id"] and ren["titulo"] == "Bertioga - SP", "renomeia a cidade (mesmo id)", ren)
e = erro_de(lambda: c.criar_cidade("Bertióga", "sp"))
checar(e and e.status == 409, "mesmo nome sem acento conta como repetido")
e = erro_de(lambda: c.renomear_cidade(cid2["id"], "Santos", "SP"))
checar(e and e.status == 409, "renomear pra nome de outra cidade: 409")
nova = c.criar_cidade("Cubatao", "SP")
checar(nova["id"] == "cubatao-sp-2", "criar com o nome antigo funciona (pasta -2)", nova["id"])
r_tmp = Rede()
r_tmp.definir_local({"tipo": "CTO", "nome": "CTO Velha"})
d_tmp = c.criar_diagrama(cid2["id"], "CTO Velha", r_tmp.to_dict())
c.renomear_diagrama(cid2["id"], d_tmp["id"], "CTO Nova 01")
lista_ren = c.diagramas(cid2["id"])
checar(lista_ren[0]["id"] == d_tmp["id"] and lista_ren[0]["titulo"] == "CTO Nova 01",
       "renomeia o diagrama (mesmo id, nome do local trocado)", lista_ren[0]["titulo"])
checar(c.abrir(cid2["id"], d_tmp["id"])["conteudo"]["local"]["nome"] == "CTO Nova 01",
       "o nome novo esta dentro do diagrama")
comum_e = nuvem.Conexao.criar_conta("Comum", "comum@juniortelecom.com.br", "senha-comum-1", url)
adm.decidir_pedido("comum@juniortelecom.com.br", True)
comum = nuvem.Conexao.entrar_email("comum@juniortelecom.com.br", "senha-comum-1", url)
checar(comum.renomear_diagrama(cid2["id"], d_tmp["id"], "CTO Nova 02")["titulo"] == "CTO Nova 02",
       "quem nao e admin renomeia")
comum.excluir_diagrama(cid2["id"], d_tmp["id"])     # B0.92: qualquer usuario exclui
checar(c.diagramas(cid2["id"]) == [] and erro_de(lambda: c.abrir(cid2["id"], d_tmp["id"])).status == 404,
       "diagrama excluido some")
lix_d = os.path.join(dados, "empresas", "junior-telecom", "cidades", cid2["id"], "lixeira")
checar(os.path.isdir(lix_d) and len(os.listdir(lix_d)) == 1, "diagrama vai pra lixeira (nao apaga)")
comum.excluir_cidade(cid2["id"])                     # B0.92: qualquer usuario exclui
checar(cid2["id"] not in [x["id"] for x in c.cidades()], "cidade excluida some da lista")
lix_c = os.path.join(dados, "empresas", "junior-telecom", "lixeira")
checar(os.path.isdir(lix_c) and any(n.startswith(cid2["id"]) for n in os.listdir(lix_c)),
       "cidade vai pra lixeira (com os diagramas dela)")

print("== lixeira: listar e restaurar (B1.12) ==")
def _lx(metodo, caminho, corpo=None, quem=None):
    return (quem or comum).pedir(metodo, "/api" + caminho, corpo)
_lc = [x for x in _lx("GET", "/lixeira")["cidades"] if x["lixo"].startswith(cid2["id"])]
checar(len(_lc) == 1 and _lc[0]["excluido_por"] == "Comum" and _lc[0]["excluido_em"], "lista a cidade excluida", _lc)
_volta = _lx("POST", "/lixeira/restaurar", {"lixo": _lc[0]["lixo"]})
_cj = ws._ler_json(os.path.join(dados, "empresas", "junior-telecom", "cidades", _volta["id"], "cidade.json"))
checar(_volta["id"] == cid2["id"] and cid2["id"] in [x["id"] for x in c.cidades()] and "excluida_por" not in _cj,
       "cidade volta com o mesmo id", _volta)
checar(erro_de(lambda: _lx("POST", "/lixeira/restaurar", {"lixo": _lc[0]["lixo"]})).status == 404, "restaurar de novo: 404")
_li = _lx("GET", "/cidades/%s/lixeira" % cid2["id"])["itens"]
checar(len(_li) == 1 and _li[0]["titulo"] == "CTO Nova 02" and _li[0]["excluido_por"] == "Comum", "lista o local excluido", _li)
_ocupa = c.criar_diagrama(cid2["id"], "CTO Velha", r_tmp.to_dict())
_r2 = _lx("POST", "/cidades/%s/lixeira/restaurar" % cid2["id"], {"lixo": _li[0]["lixo"]})
checar(_ocupa["id"] == d_tmp["id"] and _r2 == {"id": d_tmp["id"] + "-2", "mesmo_id": False}
       and len(c.diagramas(cid2["id"])) == 2, "id ocupado: volta com -2 e nao apaga o outro", _r2)
checar("excluido_por" not in c.abrir(cid2["id"], _r2["id"])["conteudo"].get("_servidor", {}), "restaurado sem a marca de excluido")
for _ruim in ("../../outra/cidades/x-20261210-153000-a1b2c3", "x", "", None, 5, ["a"], "..", "cto-20261210-153000-a1b2c3/../y"):
    for _rota in ("/lixeira/restaurar", "/cidades/%s/lixeira/restaurar" % cid2["id"]):
        _e = erro_de(lambda: _lx("POST", _rota, {"lixo": _ruim}))
        checar(_e and _e.status == 404, "lixo invalido em %s: 404" % _rota.split("/")[1], _ruim)
c.excluir_cidade(cid2["id"])
_mesma = c.criar_cidade(_cj["nome"], _cj.get("uf", ""))
_lc = [x for x in _lx("GET", "/lixeira")["cidades"] if x["titulo"] == _cj["titulo"]]
_e = erro_de(lambda: _lx("POST", "/lixeira/restaurar", {"lixo": _lc[0]["lixo"]}))
checar(_e and _e.status == 409 and "Renomeie" in str(_e), "ja existe cidade com esse nome: 409 claro", str(_e))
c.excluir_cidade(_mesma["id"])

print("== correcoes da revisao (B1.12) ==")
_ct = c.criar_cidade("Defeito", "PB")
_pt12 = os.path.join(dados, "empresas", "junior-telecom", "cidades", _ct["id"], "tracados.json")
open(_pt12, "w").write('{"tracados": [{"id": "t-1", "no')
_e = erro_de(lambda: c.adicionar_tracados(_ct["id"], [{"nome": "N", "pontos": [[-7, -35], [-7.1, -35]]}]))
checar(_e and _e.status == 500 and open(_pt12).read().startswith('{"tracados": [{"id": "t-1"'),
       "tracados.json com defeito: 500 e nada e gravado por cima", str(_e))
c.excluir_cidade(_ct["id"])
# senha trocada por OUTRO processo (linha de comando): a sessao de antes cai
nuvem.Conexao.criar_conta("Troca", "troca@juniortelecom.com.br", "senha-troca-1", url)
adm.decidir_pedido("troca@juniortelecom.com.br", True)
_tr = nuvem.Conexao.entrar_email("troca@juniortelecom.com.br", "senha-troca-1", url)
checar(_tr.cidades() is not None, "sessao vale antes da troca")
ws.Armazem(dados).definir_usuario("junior-telecom", "troca@juniortelecom.com.br", "Troca", "senha-troca-2")
_e = erro_de(lambda: _tr.cidades())
checar(_e and _e.status == 401, "senha trocada pela linha de comando derruba a sessao", str(_e))
checar(nuvem.Conexao.entrar_email("troca@juniortelecom.com.br", "senha-troca-2", url).cidades() is not None, "entra com a nova")
_e = erro_de(lambda: comum.pedir("POST", "/api/entrar", {"email": "x@x.com", "senha": "a" * 20000}))
checar(_e and _e.status == 413, "corpo grande sem login: 413", str(_e))

print("== prazo total de leitura (B1.13) ==")
import socket as _sk


def _pinga(inicio, segundos):
    """Manda um byte a cada 0,2 s; devolve em quanto tempo o servidor fechou (None = nao fechou)."""
    s = _sk.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1].split("/")[0])))
    t0 = time.time()
    try:
        s.sendall(inicio)
        s.settimeout(0.2)
        while time.time() - t0 < segundos:
            try:
                if s.recv(4096) == b"":
                    return time.time() - t0
            except TimeoutError:
                pass
            s.sendall(b"a")
    except OSError:
        return time.time() - t0
    finally:
        s.close()
    return None


_guarda = (ws.TEMPO_CORPO_S, ws.TEMPO_CABECALHOS_S, ws.Manipulador.timeout)
try:
    ws.TEMPO_CORPO_S = 1
    _t = _pinga(b"POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: 10000\r\n\r\n", 8)
    checar(_t is not None and 0.8 < _t < 5, "corpo pingado: fecha no prazo total", _t)
    ws.TEMPO_CORPO_S = 60
    ws.TEMPO_CABECALHOS_S, ws.Manipulador.timeout = 1, 1
    _t = _pinga(b"GET /api/saude HTTP/1.1\r\nX: ", 9)
    checar(_t is not None and 1.5 < _t < 6, "cabecalho pingado: fecha no prazo total", _t)
finally:
    ws.TEMPO_CORPO_S, ws.TEMPO_CABECALHOS_S, ws.Manipulador.timeout = _guarda
checar(adm.cidades() is not None, "pedido normal continua funcionando")

print("== bloqueio e backup (B0.40) ==")
checar(ws.TRAVA_LOGIN is True and ws.MAX_ERROS_LOGIN == 10 and ws.BLOQUEIO_S == 60,
       "B1.9: a trava vem ligada: 10 senhas erradas -> espera 1 minuto")
checar(ws._texto_espera(59.4) == "1 minuto" and ws._texto_espera(30) == "30 segundos"
       and ws._texto_espera(1) == "1 segundo", "B1.9: a mensagem diz quanto tempo esperar")
ws.BLOQUEIO_S = 2
for _ in range(ws.MAX_ERROS_LOGIN):
    erro_de(lambda: nuvem.Conexao.entrar(url, "outro-provedor", "ana", "errada"))
e = erro_de(lambda: nuvem.Conexao.entrar(url, "outro-provedor", "ana", "outra-senha-456"))
checar(e and e.status == 429 and "Muitas tentativas" in str(e) and "Aguarde" in str(e) and "segundo" in str(e),
       "10 senhas erradas: bloqueia ate a senha certa (e diz quanto esperar)", e and str(e))
checar(nuvem.Conexao.entrar_email("tulio@juniortelecom.com.br", "senha-forte-123", url).token,
       "o bloqueio e so daquele login (os outros entram)")
time.sleep(2.1)
checar(nuvem.Conexao.entrar(url, "outro-provedor", "ana", "outra-senha-456").token,
       "passado o tempo, entra de novo")
_respostas = []
_trava_r = threading.Lock()


def _tentar_errado():
    e = erro_de(lambda: nuvem.Conexao.entrar(url, "outro-provedor", "ana", "chute"))
    with _trava_r:
        _respostas.append(e.status if e else 200)


_ths = [threading.Thread(target=_tentar_errado) for _ in range(30)]
for _t in _ths:
    _t.start()
for _t in _ths:
    _t.join()
checar(_respostas.count(401) <= ws.MAX_ERROS_LOGIN and _respostas.count(429) >= 30 - ws.MAX_ERROS_LOGIN,
       "30 senhas em paralelo: so %d sao conferidas" % ws.MAX_ERROS_LOGIN,
       "401=%d 429=%d" % (_respostas.count(401), _respostas.count(429)))
time.sleep(2.1)
checar(nuvem.Conexao.entrar(url, "outro-provedor", "ana", "outra-senha-456").token,
       "depois do bloqueio em paralelo, entra de novo")

print("== travar a conta de proposito nao tira o dono (dispositivo) ==")
_ok = arm.entrar("outro-provedor", "ana", "outra-senha-456")
_disp = _ok["dispositivo"]
checar(isinstance(_disp, str) and len(_disp) > 20, "quem entra recebe um token de dispositivo")
with open(os.path.join(dados, "dispositivos.json"), encoding="utf-8") as _fp:
    _guardado = _fp.read()
checar(_disp not in _guardado and "ana" in _guardado, "servidor guarda so o hash do token de dispositivo")
for _ in range(ws.MAX_ERROS_LOGIN):
    erro_de_arm = None
    try:
        arm.entrar("outro-provedor", "ana", "chute-do-estranho")
    except ws.ErroApi as _e:
        erro_de_arm = _e
try:
    arm.entrar("outro-provedor", "ana", "outra-senha-456")
    _st = 200
except ws.ErroApi as _e:
    _st = _e.status
checar(_st == 429, "estranho errando 10x: sem dispositivo fica travado", _st)
_r = arm.entrar("outro-provedor", "ana", "outra-senha-456", _disp)
checar(_r["token"] and _r["dispositivo"] == _disp, "o dono, no aparelho de sempre, entra mesmo assim")
_falso = "x" * 43
for _ in range(ws.MAX_ERROS_LOGIN + 2):
    try:
        arm.entrar("outro-provedor", "ana", "chute", _falso)
    except ws.ErroApi as _e:
        _st = _e.status
checar(_st == 429, "token de dispositivo inventado nao ganha tentativas a mais", _st)
try:
    arm.entrar("junior-telecom", "tulio@juniortelecom.com.br", "senha-forte-123", _disp)
    _outra = True
except ws.ErroApi:
    _outra = False
for _ in range(ws.MAX_ERROS_LOGIN):
    try:
        arm.entrar("outro-provedor", "ana", "chute-com-disp", _disp)
    except ws.ErroApi as _e:
        _st = _e.status
try:
    arm.entrar("outro-provedor", "ana", "outra-senha-456", _disp)
    _st = 200
except ws.ErroApi as _e:
    _st = _e.status
checar(_outra and _st == 429, "dispositivo tambem trava com 10 erros (e vale so pra sua conta)", _st)
time.sleep(2.1)

print("== B1.9: reserva da vaga antes do PBKDF2 e limpeza dos erros ==")
arm.erros_login.clear()
_sts_par = []


def _chute_par():
    try:
        arm.entrar("outro-provedor", "ana", "chute-paralelo")
        _sts_par.append(200)
    except ws.ErroApi as _e:
        _sts_par.append(_e.status)


_ths = [threading.Thread(target=_chute_par) for _ in range(40)]
[_t.start() for _t in _ths]
[_t.join() for _t in _ths]
checar(_sts_par.count(401) == ws.MAX_ERROS_LOGIN and _sts_par.count(429) == 40 - ws.MAX_ERROS_LOGIN,
       "40 senhas em paralelo direto no armazem: exatamente %d conferidas" % ws.MAX_ERROS_LOGIN,
       "401=%d 429=%d" % (_sts_par.count(401), _sts_par.count(429)))
checar(not arm._tentando, "nenhuma vaga fica presa depois das tentativas", arm._tentando)
time.sleep(2.1)
arm.erros_login.clear()
_velho = time.time() - 2 * ws.JANELA_ERROS_S
for _i in range(50):
    arm.erros_login[("anon", "outro-provedor", "inventado-%d" % _i)] = [_velho]
arm._podado_em = 0
with arm.trava:
    arm._bloqueado(("anon", "outro-provedor", "qualquer"))
checar(not any(k[2].startswith("inventado-") for k in arm.erros_login),
       "erros de logins inventados (velhos) saem da memoria", len(arm.erros_login))
_max_antes = ws.MAX_CHAVES_ERROS
ws.MAX_CHAVES_ERROS = 5
for _i in range(20):
    arm.erros_login[("anon", "outro-provedor", "novo-%d" % _i)] = [time.time() - 20 + _i]
with arm.trava:
    arm._bloqueado(("anon", "outro-provedor", "qualquer"))
checar(len(arm.erros_login) <= 5 and ("anon", "outro-provedor", "novo-19") in arm.erros_login,
       "com logins inventados demais, os mais velhos saem (limite de memoria)", len(arm.erros_login))
ws.MAX_CHAVES_ERROS = _max_antes
arm.erros_login.clear()

print("== B1.5: sem a trava, senha errada nao bloqueia ==")
ws.TRAVA_LOGIN = False
_sts = []
for _ in range(ws.MAX_ERROS_LOGIN * 2):
    try:
        arm.entrar("outro-provedor", "ana", "chute-sem-trava")
        _sts.append(200)
    except ws.ErroApi as _e:
        _sts.append(_e.status)
checar(set(_sts) == {401}, "10 senhas erradas seguidas: todas so 'senha incorreta' (nenhum 429)", _sts)
checar(arm.entrar("outro-provedor", "ana", "outra-senha-456")["token"],
       "depois de errar 10x, a senha certa entra na hora")
ws.TRAVA_LOGIN = True        # B1.9: volta ao padrao

print("== tempo de resposta nao revela quem tem conta ==")


def _tempo(f):
    t = time.time()
    try:
        f()
    except ws.ErroApi:
        pass
    return time.time() - t


_existe = sorted(_tempo(lambda: arm.entrar_email("tulio@juniortelecom.com.br", "errada-%d" % i))
                 for i in range(3))[1]
_nao = sorted(_tempo(lambda: arm.entrar_email("ninguem-%d@juniortelecom.com.br" % i, "errada"))
              for i in range(3))[1]
_fora = sorted(_tempo(lambda: arm.entrar_email("x%d@dominio-qualquer.com" % i, "errada"))
               for i in range(3))[1]
checar(abs(_existe - _nao) < 0.1 and abs(_existe - _fora) < 0.1,
       "conta que existe, que nao existe e de outro dominio: mesmo tempo",
       "%.2f / %.2f / %.2f s" % (_existe, _nao, _fora))
arm.erros_login.clear()
import socket


def _pedido_cru(texto, espera=3.0):
    s = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=espera)
    s.sendall(texto.encode("latin-1"))
    recebido = b""
    try:
        while True:
            bloco = s.recv(65536)
            if not bloco:
                break
            recebido += bloco
    except socket.timeout:
        recebido += b"<<TIMEOUT>>"
    s.close()
    return recebido.decode("latin-1")


_r = _pedido_cru("POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: -1\r\n\r\n")
checar(" 400 " in _r.split("\r\n")[0] and "<<TIMEOUT>>" not in _r,
       "Content-Length negativo: 400 e fecha (nao fica lendo)", _r.split("\r\n")[0])
_r = _pedido_cru("POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: abc\r\n\r\n")
checar(" 400 " in _r.split("\r\n")[0], "Content-Length invalido: 400", _r.split("\r\n")[0])
_r = _pedido_cru("POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: 999999999\r\n\r\n"
                 "GET /api/saude HTTP/1.1\r\nHost: x\r\n\r\n")
checar(_r.count("HTTP/1.1 ") == 1 and " 413 " in _r and "<<TIMEOUT>>" not in _r,
       "corpo grande demais: 413 e fecha (o resto nao vira outro pedido)", _r.count("HTTP/1.1 "))
import tarfile
pasta_bk = tempfile.mkdtemp(prefix="waspfiber_bk_")
bk = ws.fazer_backup(dados, pasta_bk)
with tarfile.open(bk) as tar:
    nomes = tar.getnames()
checar(any(n.endswith("cto-gonzaga-03.wasp.json") for n in nomes) and
       any(n.endswith("usuarios.json") for n in nomes), "backup leva diagramas e contas")
ws.MAX_BACKUPS = 2
for _ in range(3):
    time.sleep(1.1)
    ws.fazer_backup(dados, pasta_bk)
checar(len(os.listdir(pasta_bk)) == 2, "guarda so os ultimos backups", os.listdir(pasta_bk))
print("== cabos entre locais no resumo (B0.48) ==")
rl = Rede()
rl.definir_local({"tipo": "CEO", "nome": "CEO Ligada", "cidade": "Santos - SP"})
cl = rl.add_equipamento("Cabo 24", TIPO_CABO, 24)
cl.enlace = {"diagrama": "cto-gonzaga-03", "cabo": "CABO-001", "titulo": "CTO Gonzaga 03",
             "saida": "B", "saida_outro": "A", "rota": [[-23.96, -46.33], [-23.97, -46.34]], "metros": 1500.0}
nl = c.criar_diagrama("santos-sp", "CEO Ligada", rl.to_dict())
item = next(i for i in c.diagramas("santos-sp") if i["id"] == nl["id"])
checar(len(item.get("cabos") or []) == 1 and item["cabos"][0]["enlace"]["metros"] == 1500.0
       and item["cabos"][0]["fibras"] == 24, "resumo da cidade traz o cabo ligado e a rota", item.get("cabos"))
checar(all(i.get("cabos") == [] for i in c.diagramas("santos-sp") if i["id"] != nl["id"]),
       "locais sem cabo ligado: lista vazia")
print("== mapas sem internet (B0.49) ==")
import json
import urllib.request as _ur
_arm = srv.RequestHandlerClass.armazem
_arm.pasta_mapas = tempfile.mkdtemp(prefix="waspfiber_mapas_")
_conteudo = os.urandom(3 * 1024 * 1024 + 123)
with open(os.path.join(_arm.pasta_mapas, "nordeste.map"), "wb") as _f:
    _f.write(_conteudo)
with open(os.path.join(_arm.pasta_mapas, "mapas.json"), "w") as _f:
    json.dump({"nordeste": {"titulo": "Nordeste", "descricao": "9 estados"}}, _f)
_lista = c.pedir("GET", "/api/mapas")["mapas"]
checar(len(_lista) == 1 and _lista[0]["id"] == "nordeste" and _lista[0]["titulo"] == "Nordeste"
       and _lista[0]["bytes"] == len(_conteudo), "lista de mapas com tamanho e titulo", _lista)
def _baixar(inicio=0):
    r = _ur.Request(url + "/api/mapas/nordeste", headers={"Authorization": "Bearer " + c.token,
                                                         **({"Range": "bytes=%d-" % inicio} if inicio else {})})
    with _ur.urlopen(r) as resp:
        return resp.status, resp.headers, resp.read()
_st, _h, _dados = _baixar()
checar(_st == 200 and _dados == _conteudo and _h.get("Accept-Ranges") == "bytes", "baixa o mapa inteiro")
_st, _h, _dados = _baixar(1000000)
checar(_st == 206 and _dados == _conteudo[1000000:] and
       _h.get("Content-Range") == "bytes 1000000-%d/%d" % (len(_conteudo) - 1, len(_conteudo)),
       "continua de onde parou (Range)")
# B0.91: faixas fechadas (o celular baixa em 4 conexoes)
def _faixa(cab):
    r = _ur.Request(url + "/api/mapas/nordeste", headers={"Authorization": "Bearer " + c.token, "Range": cab})
    try:
        with _ur.urlopen(r) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""
import urllib.error
_n = len(_conteudo)
_cortes = [0, _n // 4, _n // 2, 3 * _n // 4, _n]
_pedacos = [_faixa("bytes=%d-%d" % (a, b - 1)) for a, b in zip(_cortes, _cortes[1:])]
checar(all(p[0] == 206 for p in _pedacos[1:]) and b"".join(p[2] for p in _pedacos) == _conteudo
       and _pedacos[1][1].get("Content-Range") == "bytes %d-%d/%d" % (_cortes[1], _cortes[2] - 1, _n),
       "B0.91: 4 faixas fechadas juntas dao o mapa inteiro", [p[0] for p in _pedacos])
_st, _h, _dados = _faixa("bytes=10-%d" % (_n + 500))
checar(_st == 206 and _dados == _conteudo[10:], "B0.91: faixa alem do fim e cortada no fim")
checar(_faixa("bytes=%d-" % _n)[0] == 416 and _faixa("bytes=50-10")[0] == 416, "B0.91: faixa invalida = 416")
checar(erro_de(lambda: c.pedir("GET", "/api/mapas/..%2fsessoes")) is not None, "nome de mapa invalido: recusa")
_sem = nuvem.Conexao(url)
checar(erro_de(lambda: _sem.pedir("GET", "/api/mapas")) is not None, "sem login nao baixa mapa")
print("== estado e municipio ao criar a cidade (B0.51) ==")
ufs = c.ufs_municipios()
checar(ufs == ["BA", "CE", "PB", "PE", "RN"], "so os estados atendidos (B0.52)", ufs)
checar(c.municipios("AL") == [], "estado nao atendido: sem lista")
pb = c.municipios("pb")
nomes_pb = [m["nome"] for m in pb]
checar(len(pb) == 223 and "Campina Grande" in nomes_pb and nomes_pb == sorted(nomes_pb, key=ws.slug)
       and len(pb[0]["bbox"]) == 4, "municipios da PB em ordem", len(pb))
checar(c.municipios("SP") == [], "UF sem lista: vazio")
_jp = c.criar_cidade("João Pessoa", "PB")
_area = next(x for x in c.cidades() if x["id"] == _jp["id"])["area"]
checar(_area and _area[0] < -7.1 < _area[2] and _area[1] < -34.87 < _area[3],
       "cidade criada pelo municipio vem com a area (o mapa vai pra ela)", _area)
checar(next(x for x in c.cidades() if x["id"] == "santos-sp")["area"] is None, "fora da lista: sem area")
c.excluir_cidade(_jp["id"])

print("== tecnicos e mapa de cada cidade (B0.50) ==")
checar(ws.municipio("Campina Grande", "pb")["id"] == "pb-campina-grande" and
       ws.municipio("SAO JOSE DE PIRANHAS", "PB") is not None and ws.municipio("Campina Grande", "BA") is None,
       "tabela de municipios: acha pelo nome e UF (sem acento/maiuscula)")
checar(c.cidades()[0]["mapa"]["estado"] == "sem_area", "cidade fora do Nordeste: sem mapa", c.cidades()[0]["mapa"])
_cg0 = c.criar_cidade("Campina Grande", "PB")
checar(c.cidades()[0]["mapa"]["estado"] == "sem_gerador" if c.cidades()[0]["id"] == _cg0["id"] else
       next(x for x in c.cidades() if x["id"] == _cg0["id"])["mapa"]["estado"] == "sem_gerador",
       "servidor sem Java: avisa que nao prepara mapas (nao da erro)",
       next(x for x in c.cidades() if x["id"] == _cg0["id"])["mapa"])
_recortes = []
def _falso_recorte(bbox, saida):
    _recortes.append(bbox)
    time.sleep(0.3)
    if bbox[0] < -12:                       # Salvador: simula falha
        raise RuntimeError("deu ruim")
    with open(saida, "wb") as f:
        f.write(b"MAPA" * 1000)
dados2 = tempfile.mkdtemp(prefix="waspfiber_dados2_")
srv2 = ws.criar_servidor(dados2, "127.0.0.1", 0, tempfile.mkdtemp(prefix="waspfiber_mapas2_"), _falso_recorte)
threading.Thread(target=srv2.serve_forever, daemon=True).start()
url2 = "http://127.0.0.1:%d" % srv2.server_address[1]
a2 = srv2.RequestHandlerClass.armazem
a2.criar_empresa("zaaz", "Zaaz NE")
a2.definir_usuario("zaaz", "chefe@zaaz.com", "Chefe", "senha-chefe-123", "admin")
a2.definir_usuario("zaaz", "tec1@zaaz.com", "Tecnico Um", "senha-tec-1234")
a2.definir_usuario("zaaz", "tec2@zaaz.com", "Tecnico Dois", "senha-tec-1234")
a2.definir_usuario("zaaz", "novo@zaaz.com", "Pendente", "senha-tec-1234", status="pendente")
chefe = nuvem.Conexao.entrar(url2, "zaaz", "chefe@zaaz.com", "senha-chefe-123")
tec1 = nuvem.Conexao.entrar(url2, "zaaz", "tec1@zaaz.com", "senha-tec-1234")
us = chefe.pedir("GET", "/api/usuarios")["usuarios"]
checar([u["login"] for u in us] == ["chefe@zaaz.com", "tec2@zaaz.com", "tec1@zaaz.com"],
       "lista de usuarios ativos (sem pendentes) pra escolher tecnicos", us)
cg = chefe.pedir("POST", "/api/cidades", {"nome": "Campina Grande", "uf": "PB", "tecnicos": ["TEC1@zaaz.com"]})
checar(cg["tecnicos"] == ["tec1@zaaz.com"] and cg["mapa_id"] == "pb-campina-grande"
       and cg["mapa"]["estado"] == "gerando", "cria cidade com tecnico e o mapa comeca a ser recortado", cg)
e = erro_de(lambda: chefe.pedir("POST", "/api/cidades", {"nome": "Patos", "uf": "PB", "tecnicos": ["fulano@x.com"]}))
checar(e and e.status == 400, "tecnico desconhecido: recusa")
e = erro_de(lambda: tec1.pedir("POST", "/api/cidades", {"nome": "Patos", "uf": "PB", "tecnicos": ["tec1@zaaz.com"]}))
checar(e and e.status == 403, "so o admin escolhe tecnicos")
e = erro_de(lambda: tec1.pedir("GET", "/api/cidades/campina-grande-pb/mapa"))
checar(e and e.status == 404, "mapa ainda nao pronto: 404")
for _ in range(50):
    if tec1.cidades()[0]["mapa"]["estado"] == "pronto":
        break
    time.sleep(0.1)
cg2 = tec1.cidades()[0]
checar(cg2["mapa"]["estado"] == "pronto" and cg2["mapa"]["bytes"] == 4000, "mapa da cidade pronto", cg2["mapa"])
b = _recortes[0]
checar(abs(b[0] - (-7.38707 - 0.01)) < 1e-6 and abs(b[3] - (-35.70414 + 0.01)) < 1e-6,
       "recorte na area do municipio (com margem)", b)
_r = _ur.Request(url2 + "/api/cidades/campina-grande-pb/mapa", headers={"Authorization": "Bearer " + tec1.token})
with _ur.urlopen(_r) as resp:
    checar(resp.status == 200 and resp.read() == b"MAPA" * 1000, "tecnico baixa o mapa da cidade")
chefe.pedir("POST", "/api/cidades", {"nome": "Lagoa Seca", "uf": "PB"})
checar(len(_recortes) <= 2, "nao recorta duas vezes o mesmo municipio")
r = chefe.pedir("POST", "/api/cidades/lagoa-seca-pb/tecnicos", {"tecnicos": ["tec1@zaaz.com", "tec2@zaaz.com"]})
checar(r["tecnicos"] == ["tec1@zaaz.com", "tec2@zaaz.com"], "admin troca os tecnicos de uma cidade", r)
e = erro_de(lambda: tec1.pedir("POST", "/api/cidades/lagoa-seca-pb/tecnicos", {"tecnicos": []}))
checar(e and e.status == 403, "tecnico nao troca os tecnicos")
chefe.pedir("POST", "/api/cidades", {"nome": "Salvador", "uf": "BA"})
for _ in range(50):
    est = next(x for x in chefe.cidades() if x["id"] == "salvador-ba")["mapa"]
    if est["estado"] == "erro":
        break
    time.sleep(0.1)
checar(est["estado"] == "erro" and "deu ruim" in est.get("erro", ""), "falha no recorte aparece como erro", est)
outra = chefe.pedir("POST", "/api/cidades", {"nome": "Cidade Inventada", "uf": "PB"})
checar(outra["mapa"]["estado"] == "sem_area", "nome que nao e municipio: sem area (nao trava)", outra["mapa"])
# servidor reiniciado: o que faltava recortar volta pra fila
srv2.shutdown()
os.remove(a2.caminho_mapa_cidade("pb-campina-grande"))
_recortes.clear()
srv3 = ws.criar_servidor(dados2, "127.0.0.1", 0, a2.pasta_mapas, _falso_recorte)
time.sleep(1.5)
checar(os.path.isfile(a2.caminho_mapa_cidade("pb-campina-grande")), "ao ligar, recorta os mapas que faltam")
srv3.server_close()

c.sair()
checar(erro_de(lambda: c.cidades()) is not None and "token" not in nuvem.ler_sessao(),
       "sair encerra a sessao")
srv.shutdown()

print("== B0.85: abas Cidades / Backbone ==")
srv5 = ws.criar_servidor(tempfile.mkdtemp(prefix="waspfiber_dados5_"), "127.0.0.1", 0)
threading.Thread(target=srv5.serve_forever, daemon=True).start()
a5 = srv5.RequestHandlerClass.armazem
a5.criar_empresa("bb", "BB Telecom")
a5.definir_usuario("bb", "chefe", "Chefe", "senha-forte-123", "admin")
c5 = nuvem.Conexao.entrar("http://127.0.0.1:%d" % srv5.server_address[1], "bb", "chefe", "senha-forte-123")
cid5 = c5.criar_cidade("Campina Grande", "PB")
bb5 = c5.criar_cidade("Backbone Campina - JP", "PB", categoria="backbone")
checar(cid5.get("categoria") == "cidade" and bb5.get("categoria") == "backbone",
       "cidade e backbone saem com a categoria certa", (cid5.get("categoria"), bb5.get("categoria")))
checar(bb5["uf"] == "" and not bb5.get("mapa_id") and bb5["id"].startswith("backbone-"),
       "backbone nao tem estado nem mapa de municipio, e a pasta e separada", bb5["id"])
mesmo = c5.criar_cidade("Campina Grande", "", categoria="backbone")
checar(mesmo["categoria"] == "backbone" and mesmo["id"] == "backbone-campina-grande",
       "backbone pode ter o mesmo nome de uma cidade (pasta com prefixo backbone-)", mesmo["id"])
erro_dup = erro_de(lambda: c5.criar_cidade("Backbone Campina - JP", "", categoria="backbone"))
checar(erro_dup is not None and erro_dup.status == 409, "dois backbones com o mesmo nome: recusa")
lista5 = c5.cidades()
checar(sorted(c["categoria"] for c in lista5) == ["backbone", "backbone", "cidade"],
       "a lista traz a categoria de cada um", [c["categoria"] for c in lista5])
d5 = c5.criar_diagrama(bb5["id"], "POP Backbone", {"versao": "B0.85", "equipamentos": [], "fusoes": []})
checar([i["id"] for i in c5.diagramas(bb5["id"])] == [d5["id"]] and c5.diagramas(cid5["id"]) == [],
       "diagrama salvo no backbone nao aparece na cidade")
ren = c5.renomear_cidade(bb5["id"], "Backbone Litoral", "PB")
checar(ren["titulo"] == "Backbone Litoral" and ren.get("categoria") == "backbone",
       "renomear backbone mantem a categoria (e ignora UF)", ren["titulo"])
srv5.shutdown()

print("== B0.86: imagens nos equipamentos ==")
import struct as _st
import zlib as _zl


def png_teste(cor):
    """PNG 2x2 de verdade (sem PIL)."""
    def bloco(tipo, d):
        return _st.pack(">I", len(d)) + tipo + d + _st.pack(">I", _zl.crc32(tipo + d))
    linhas = b"".join(b"\0" + bytes(cor) * 2 for _ in range(2))
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", _st.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", _zl.compress(linhas)) + bloco(b"IEND", b""))


srv6 = ws.criar_servidor(tempfile.mkdtemp(prefix="waspfiber_dados6_"), "127.0.0.1", 0)
threading.Thread(target=srv6.serve_forever, daemon=True).start()
url6 = "http://127.0.0.1:%d" % srv6.server_address[1]
a6 = srv6.RequestHandlerClass.armazem
a6.criar_empresa("img", "Img Telecom")
a6.definir_usuario("img", "chefe", "Chefe", "senha-forte-123", "admin")
a6.criar_empresa("outra", "Outra")
a6.definir_usuario("outra", "ze", "Ze", "senha-forte-123", "admin")
c6 = nuvem.Conexao.entrar(url6, "img", "chefe", "senha-forte-123")
png1 = png_teste((0, 128, 120))
jpg1 = b"\xff\xd8\xff\xe0" + b"foto de teste" * 50 + b"\xff\xd9"
iid = c6.enviar_imagem(png1)
checar(iid == nuvem.id_da_imagem(png1) and iid.endswith(".png"),
       "sobe a imagem e o id e o sha256 (o programa sabe antes de enviar)", iid)
checar(c6.enviar_imagem(png1) == iid, "mesma imagem duas vezes: mesmo arquivo")
checar(c6.enviar_imagem(jpg1).endswith(".jpg"), "aceita JPG")
os.remove(nuvem.caminho_local_imagem(iid)) if os.path.exists(nuvem.caminho_local_imagem(iid) or "") else None
checar(c6.baixar_imagem(iid) == png1 and os.path.isfile(nuvem.caminho_local_imagem(iid)),
       "baixa a imagem e guarda no computador")
e = erro_de(lambda: c6.pedir_bruto("POST", "/api/imagens", b"MZ isto e um exe", "image/png"))
checar(e and e.status == 400, "recusa o que nao e JPG/PNG (confere os bytes)")
ze6 = nuvem.Conexao.entrar(url6, "outra", "ze", "senha-forte-123")
e = erro_de(lambda: ze6.pedir_bruto("GET", "/api/imagens/" + iid))
checar(e and e.status == 404, "outra empresa nao ve a imagem")
e = erro_de(lambda: nuvem.Conexao(url6).pedir_bruto("GET", "/api/imagens/" + iid))
checar(e and e.status == 401, "sem login nao baixa")
e = erro_de(lambda: c6.pedir_bruto("GET", "/api/imagens/..%2F..%2Fusuarios.json"))
checar(e and e.status == 404, "nao sai da pasta de imagens")

# programa antigo salvando nao apaga as imagens
cid6 = c6.criar_cidade("Patos", "PB")
anexo = {"id": iid, "mini": "", "nome": "caixa.png", "quando": "2026-12-04 10:00", "por": "Chefe"}
conteudo6 = {"versao": "B0.86", "equipamentos": [
    {"id": "EQ1", "nome": "CTO 01", "tipo": "ACOMODADOR", "imagens": [anexo]},
    {"id": "EQ2", "nome": "Cabo", "tipo": "CABO"}], "fusoes": []}
d6 = c6.criar_diagrama(cid6["id"], "CTO 01", conteudo6)
antigo = {"versao": "B0.85", "equipamentos": [{"id": "EQ1", "nome": "CTO 01 renomeada", "tipo": "ACOMODADOR"},
                                                {"id": "EQ2", "nome": "Cabo", "tipo": "CABO"}], "fusoes": []}
# o PC ate a B0.85 manda so conteudo/versao_base/forcar (sem "com_imagens")
s6 = c6.pedir("PUT", "/api/cidades/%s/diagramas/%s" % (cid6["id"], d6["id"]),
              {"conteudo": antigo, "versao_base": d6["versao"], "forcar": False})
eqs = c6.abrir(cid6["id"], d6["id"])["conteudo"]["equipamentos"]
checar(eqs[0]["nome"] == "CTO 01 renomeada" and eqs[0].get("imagens") == [anexo] and "imagens" not in eqs[1],
       "B0.85 salvando: o servidor devolve as imagens que ela nao conhece", eqs[0].get("imagens"))
# diagrama criado no celular continua com "versao": "M0.1" - quem decide e o pedido, nao o conteudo
c6.salvar(cid6["id"], d6["id"], dict(antigo, versao="M0.1"), s6["versao"])
eqs = c6.abrir(cid6["id"], d6["id"])["conteudo"]["equipamentos"]
checar("imagens" not in eqs[0], "programa novo removendo a imagem: remove de verdade")
r6 = Rede()
eq6 = r6.add_equipamento("CTO 02", TIPO_CABO, 12)
eq6.imagens = [anexo]
checar(Rede.from_dict(r6.to_dict()).equipamentos[eq6.id].imagens == [anexo],
       "o programa grava e le as imagens do equipamento")

# sem internet: guarda e sobe depois
png2 = png_teste((200, 40, 40))
iid2 = nuvem.guardar_imagem_local(png2, enviar_depois=True)
checar(nuvem.imagens_pendentes() == [iid2], "sem internet: imagem fica na fila")
res6 = nuvem.enviar_pendentes(c6)
checar(not res6["falhou"] and nuvem.imagens_pendentes() == [] and
       os.path.isfile(os.path.join(a6._p_empresa("img"), "imagens", iid2)),
       "quando a rede volta a imagem sobe antes dos diagramas")
bkp = ws.fazer_backup(a6.pasta, tempfile.mkdtemp(prefix="waspfiber_bkp6_"))
import tarfile as _tf
with _tf.open(bkp) as _t:
    checar(not any("/imagens/" in n for n in _t.getnames()), "backup diario nao copia as imagens")

print("== B0.87: fotos do local (tela inicial) ==")
lista = lambda: {i["id"]: i for i in c6.diagramas(cid6["id"])}
checar(lista()[d6["id"]]["imagens"] == [], "local sem foto: lista vazia no resumo")
versao_antes = c6.abrir(cid6["id"], d6["id"])["versao"]
fotos = c6.anexar_imagem_local(cid6["id"], d6["id"], {"id": iid, "mini": "", "nome": "poste.png"})
checar(len(fotos) == 1 and fotos[0]["nome"] == "poste.png" and fotos[0]["por"] == "Chefe" and fotos[0]["quando"],
       "anexa a foto ao local (o servidor poe quem e quando)", fotos)
c6.anexar_imagem_local(cid6["id"], d6["id"], {"id": iid, "nome": "de novo.png"})
checar([i["id"] for i in lista()[d6["id"]]["imagens"]] == [iid], "a mesma foto nao entra duas vezes e vem no resumo")
checar(c6.abrir(cid6["id"], d6["id"])["versao"] == versao_antes,
       "anexar foto nao muda a versao do diagrama (quem esta editando nao leva conflito)")
e = erro_de(lambda: c6.anexar_imagem_local(cid6["id"], d6["id"], {"id": "f" * 64 + ".jpg"}))
checar(e and e.status == 404, "recusa foto que nao foi enviada")
e = erro_de(lambda: ze6.anexar_imagem_local(cid6["id"], d6["id"], {"id": iid}))
checar(e and e.status == 404, "outra empresa nao mexe")
c6.salvar(cid6["id"], d6["id"], antigo, c6.abrir(cid6["id"], d6["id"])["versao"])
checar(len(lista()[d6["id"]]["imagens"]) == 1, "salvar o diagrama nao apaga as fotos do local")
checar(c6.remover_imagem_local(cid6["id"], d6["id"], iid) == [] and lista()[d6["id"]]["imagens"] == [],
       "remove a foto do local")
print("== B0.88: observacao do local, Reserva Tecnica e Falha ==")
checar(lista()[d6["id"]]["observacao"] == "", "sem observacao: vazio")
v0 = c6.abrir(cid6["id"], d6["id"])["versao"]
r = c6.observacao_local(cid6["id"], d6["id"], "  Caixa no poste 12, lado da padaria\r\nCadeado azul  ")
checar(r["observacao"] == "Caixa no poste 12, lado da padaria\nCadeado azul" and r["observacao_por"] == "Chefe",
       "grava a observacao (quem e quando)", r)
it6 = lista()[d6["id"]]
checar(it6["observacao"].startswith("Caixa no poste") and it6["observacao_em"], "observacao vem no resumo")
checar(c6.abrir(cid6["id"], d6["id"])["versao"] == v0, "observacao nao muda a versao do diagrama")
c6.anexar_imagem_local(cid6["id"], d6["id"], {"id": iid2})
it6 = lista()[d6["id"]]
checar(it6["observacao"].startswith("Caixa") and len(it6["imagens"]) == 1, "foto nova nao apaga a observacao")
e = erro_de(lambda: c6.observacao_local(cid6["id"], d6["id"], "x" * 5000))
checar(e and e.status == 413, "observacao grande demais e recusada")
antiga = c6.criar_diagrama(cid6["id"], "CTO velha", {"versao": "B0.80", "equipamentos": [], "fusoes": [],
                                                     "local": {"tipo": "CTO", "nome": "CTO velha", "obs": "obs antiga"}})
checar(lista()[antiga["id"]]["observacao"] == "obs antiga", "local antigo mostra a observacao de dentro do diagrama")
for tipo, nome in (("RESERVA", "Reserva 01"), ("FALHA", "Falha 01")):
    c6.criar_diagrama(cid6["id"], nome, {"versao": "B0.88", "equipamentos": [], "fusoes": [],
                                         "local": {"tipo": tipo, "nome": nome, "lat": -7.0, "lon": -37.2}})
tipos6 = [i["tipo"] for i in c6.diagramas(cid6["id"])]
checar([t for t in tipos6 if t] == ["CTO", "RESERVA", "FALHA"], "reserva tecnica e falha entram no mapa (depois de POP/CEO/CTO)", tipos6)
c6.excluir_diagrama(cid6["id"], d6["id"])
lixo = os.listdir(os.path.join(a6._p_cidade("img", cid6["id"]), "lixeira"))
checar(any(n.endswith(".imagens.json") for n in lixo), "excluir o local leva as fotos junto pra lixeira", lixo)
print("== B0.89: tracados da cidade (KML/KMZ) ==")
checar(c6.tracados(cid6["id"]) == [], "cidade nova sem tracados")
r = c6.adicionar_tracados(cid6["id"], [
    {"nome": "Cabo 36FO Rua A", "cor": "#FF0000", "pontos": [[-7.1, -35.9], [-7.11, -35.91], [-7.12, -35.9]],
     "obs": "aereo", "pasta": "Backbone"},
    {"nome": "", "pontos": [[-7.2, -35.8], [-7.21, -35.81], ["x", 1], [200, 0]]}])
tr = c6.tracados(cid6["id"])
checar(len(tr) == 2 and tr[0]["cor"] == "#ff0000" and tr[0]["por"] == "Chefe" and len(r["adicionados"]) == 2,
       "adiciona tracados (cor, quem)", [t["nome"] for t in tr])
checar(tr[1]["nome"] == "Traçado" and len(tr[1]["pontos"]) == 2, "pontos invalidos ficam de fora; nome padrao")
e = erro_de(lambda: c6.adicionar_tracados(cid6["id"], [{"nome": "x", "pontos": [[-7, -35]]}]))
checar(e and e.status == 400, "tracado com 1 ponto e recusado")
tr = c6.alterar_tracado(cid6["id"], tr[1]["id"], nome="Rota B", cor="#00aa00")
checar(tr[1]["nome"] == "Rota B" and tr[1]["cor"] == "#00aa00", "renomeia e troca a cor")
tr = c6.alterar_tracado(cid6["id"], tr[1]["id"], pontos=[[-7.2, -35.8], [-7.205, -35.805], [-7.21, -35.81]])
checar(len(tr[1]["pontos"]) == 3 and tr[1]["pontos"][1] == [-7.205, -35.805] and tr[1]["nome"] == "Rota B",
       "B0.90: altera o desenho (pontos) do tracado")
e = erro_de(lambda: c6.alterar_tracado(cid6["id"], tr[1]["id"], pontos=[[-7.2, -35.8]]))
checar(e and e.status == 400 and len(c6.tracados(cid6["id"])[1]["pontos"]) == 3,
       "B0.90: desenho com 1 ponto e recusado e nao estraga o tracado")
a6.definir_usuario("img", "tec", "Tecnico", "senha-tec-123456", "tecnico")
_ana6 = nuvem.Conexao.entrar(url6, "img", "tec", "senha-tec-123456")
tr = _ana6.remover_tracados(cid6["id"], [tr[0]["id"]])     # B0.92: tecnico tambem exclui
lixo_t = ws._ler_json(os.path.join(a6._p_cidade("img", cid6["id"]), "tracados-lixeira.json"), {})
checar(len(tr) == 1 and len(lixo_t["tracados"]) == 1 and lixo_t["tracados"][0]["removido_por"] == "Tecnico",
       "B0.92: tecnico exclui o tracado e ele vai pra lixeira da cidade")
srv6.shutdown()

print("== B0.84: site de download e atualizacao automatica ==")
import hashlib
import urllib.error
import urllib.request as _ur2
import waspfiber_atualizar as atu
import waspfiber_site as wsite
pasta_v = tempfile.mkdtemp(prefix="waspfiber_versoes_")
srv4 = ws.criar_servidor(tempfile.mkdtemp(prefix="waspfiber_dados4_"), "127.0.0.1", 0,
                         pasta_versoes=pasta_v)
threading.Thread(target=srv4.serve_forever, daemon=True).start()
url4 = "http://127.0.0.1:%d" % srv4.server_address[1]
vers = srv4.RequestHandlerClass.versoes
checar(atu.consultar(url4, "B0.84") is None, "sem nada publicado: nao ha versao nova")
pagina_html = _ur2.urlopen(url4 + "/").read().decode("utf-8")
checar("Em breve" in pagina_html and "<title>WaspFiber" in pagina_html, "site abre mesmo sem versao publicada")
origem = os.path.join(tempfile.mkdtemp(), "WaspFiber.exe")
conteudo_exe = os.urandom(700 * 1024)
open(origem, "wb").write(conteudo_exe)
info = vers.publicar("desktop", "B0.90", origem, "Novidade 1\nNovidade <2>")
checar(info["sha256"] == hashlib.sha256(conteudo_exe).hexdigest() and info["arquivo"] == "WaspFiber-B0.90.exe",
       "publicar guarda o arquivo com o SHA-256", info["arquivo"])
apk = os.path.join(tempfile.mkdtemp(), "app.apk")
open(apk, "wb").write(b"PK" + os.urandom(1000))
try:
    vers.publicar("android", "M0.40", apk)
    sem_codigo = False
except ValueError:
    sem_codigo = True
checar(sem_codigo, "android sem versionCode e recusado")
vers.publicar("android", "M0.40", apk, "App novo", codigo=40)
api = __import__("json").loads(_ur2.urlopen(url4 + "/api/versao").read().decode("utf-8"))
checar(api["android"]["version_code"] == 40 and api["desktop"]["url"] == "/baixar/WaspFiber-B0.90.exe",
       "GET /api/versao e publico e traz as duas plataformas", api.get("android"))
pagina_html = _ur2.urlopen(url4 + "/baixar").read().decode("utf-8")
checar("B0.90" in pagina_html and "M0.40" in pagina_html and "Novidade &lt;2&gt;" in pagina_html,
       "site mostra as versoes e escapa as notas")
checar(_ur2.urlopen(url4 + "/site/logo.png").headers["Content-Type"] == "image/png", "logo do site")
try:
    _ur2.urlopen(url4 + "/baixar/..%2Fversoes.json")
    travessia = False
except urllib.error.HTTPError as e:
    travessia = e.code == 404
checar(travessia, "nao entrega arquivo fora da lista")
checar(atu.consultar(url4, "B0.84")["versao"] == "B0.90", "PC na B0.84 ve a B0.90")
checar(atu.consultar(url4, "B0.90") is None and atu.consultar(url4, "B0.91") is None,
       "PC na mesma versao (ou mais nova) nao ve atualizacao")
pasta_baixa = tempfile.mkdtemp(prefix="waspfiber_baixa_")
nova = atu.consultar(url4, "B0.84")
# simula download que caiu no meio: retoma do ponto
open(os.path.join(pasta_baixa, nova["arquivo"] + ".parcial"), "wb").write(conteudo_exe[:300 * 1024])
vistos = []
caminho = atu.baixar(url4, nova, lambda f, t: vistos.append(f), pasta=pasta_baixa)
checar(open(caminho, "rb").read() == conteudo_exe and vistos[0] > 300 * 1024,
       "download retoma de onde parou e confere o SHA-256")
ruim = dict(nova, sha256="0" * 64, arquivo="outro.exe")
try:
    atu.baixar(url4, ruim, pasta=pasta_baixa)
    pegou = False
except atu.ErroAtualizacao:
    pegou = True
checar(pegou and not os.path.exists(os.path.join(pasta_baixa, "outro.exe")),
       "arquivo que nao confere e descartado")
for n in (91, 92, 93):
    vers.publicar("desktop", "B0.%d" % n, origem)
sobrou = sorted(f for f in os.listdir(pasta_v) if f.endswith(".exe"))
checar(sobrou == ["WaspFiber-B0.91.exe", "WaspFiber-B0.92.exe", "WaspFiber-B0.93.exe"],
       "guarda so as 2 versoes anteriores", sobrou)
print("== B1.2: correcoes da 2a revisao ==")
import http.client as _hc
import json as _js
# servidor proprio (o principal ja foi desligado la em cima)
dados = tempfile.mkdtemp(prefix="waspfiber_dados_r2_")
srv = ws.criar_servidor(dados, "127.0.0.1", 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
nuvem.SERVIDOR_PADRAO = url
arm = srv.RequestHandlerClass.armazem
arm.criar_empresa("rodada2", "Rodada Dois")
arm.definir_dominio("rodada2", "rodada2.com")
arm.definir_usuario("rodada2", "chefe@rodada2.com", "Chefe R2", "senha-chefe-r2", "admin")
r2 = nuvem.Conexao.entrar_email("chefe@rodada2.com", "senha-chefe-r2", url)


def _cru(metodo, caminho, corpo=b"", cab=None, token=None):
    """Pedido HTTP direto (status, dict)."""
    con = _hc.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
    h = dict(cab or {})
    if token:
        h["Authorization"] = "Bearer " + token
    con.request(metodo, caminho, body=corpo, headers=h)
    resp = con.getresponse()
    bruto = resp.read()
    con.close()
    try:
        return resp.status, _js.loads(bruto.decode("utf-8") or "{}")
    except ValueError:
        return resp.status, {}


# --- criar conta: PBKDF2 fora da trava ---
_esperas = []
_parar = []


def _medir_trava():
    while not _parar:
        t = time.time()
        with arm.trava:
            pass
        _esperas.append(time.time() - t)
        time.sleep(0.01)


_med = threading.Thread(target=_medir_trava)
_med.start()
_ths = [threading.Thread(target=lambda: arm.criar_conta("Xis Teste", "chefe@rodada2.com", "senha-qualquer-1"))
        for _ in range(8)]
for _t in _ths:
    _t.start()
for _t in _ths:
    _t.join()
_parar.append(1)
_med.join()
checar(max(_esperas) < 0.15, "criar conta (e-mail existente) nao segura a trava do servidor",
       "%.3f s" % max(_esperas))

# --- limite de 50 pendentes antes de olhar se o e-mail existe ---
_h = ws.hash_senha("senha-pendente-1")
for _i in range(50):
    arm.definir_usuario("rodada2", "p%02d@rodada2.com" % _i, "P", "senha-pendente-1", "usuario",
                        "pendente", _hash=_h)
_st_novo = _cru("POST", "/api/contas", _js.dumps({"nome": "Novo", "email": "novo@rodada2.com",
                                                   "senha": "senha-nova-123"}).encode())[0]
_st_exist = _cru("POST", "/api/contas", _js.dumps({"nome": "Velho", "email": "chefe@rodada2.com",
                                                    "senha": "senha-nova-123"}).encode())[0]
checar(_st_novo == _st_exist == 429, "com 50 pendentes, e-mail novo e existente respondem igual",
       (_st_novo, _st_exist))
for _i in range(50):
    arm.decidir_pedido("rodada2", "p%02d@rodada2.com" % _i, False)

# --- criar conta + entrar nao revela quem ja tinha conta ---
arm.criar_conta("Atacante", "alvo-novo@rodada2.com", "senha-do-atacante")
arm.criar_conta("Atacante", "chefe@rodada2.com", "senha-do-atacante")
_e1 = erro_de(lambda: nuvem.Conexao.entrar_email("alvo-novo@rodada2.com", "senha-do-atacante", url))
_e2 = erro_de(lambda: nuvem.Conexao.entrar_email("chefe@rodada2.com", "senha-do-atacante", url))
checar(_e1 and _e2 and _e1.status == _e2.status == 401 and str(_e1) == str(_e2),
       "pendente (senha certa) e conta de outro (senha errada): mesma resposta", (str(_e1), str(_e2)))

# --- dominio inexistente nao gasta PBKDF2 ---
ws._esperar_como_hash()
_pb = ws.hashlib.pbkdf2_hmac
_contagem = []
ws.hashlib.pbkdf2_hmac = lambda *a, **k: (_contagem.append(1), _pb(*a, **k))[1]
try:
    arm.entrar_email("x@dominio-que-nao-existe.com", "qualquer")
except ws.ErroApi:
    pass
ws.hashlib.pbkdf2_hmac = _pb
checar(not _contagem, "dominio inexistente: so espera, nao gasta CPU com PBKDF2")

# --- login do dono nao devolve as tentativas do estranho ---
_okr = arm.entrar("rodada2", "chefe@rodada2.com", "senha-chefe-r2")
for _ in range(ws.MAX_ERROS_LOGIN):
    try:
        arm.entrar("rodada2", "chefe@rodada2.com", "chute")
    except ws.ErroApi:
        pass
arm.entrar("rodada2", "chefe@rodada2.com", "senha-chefe-r2", _okr["dispositivo"])
try:
    arm.entrar("rodada2", "chefe@rodada2.com", "outro-chute")
    _st = 200
except ws.ErroApi as _e:
    _st = _e.status
checar(_st == 429, "o dono entrar pelo aparelho dele nao destrava o estranho", _st)
arm.erros_login.clear()

# --- senha nova derruba sessoes e dispositivos ---
_ses = arm.entrar("rodada2", "chefe@rodada2.com", "senha-chefe-r2", _okr["dispositivo"])
arm.definir_usuario("rodada2", "chefe@rodada2.com", "Chefe R2", "senha-nova-r2-xyz", "admin")
_st_tok = _cru("GET", "/api/eu", token=_ses["token"])[0]
checar(_st_tok == 401 and arm._dispositivo_da_conta(_okr["dispositivo"], "rodada2",
                                                    "chefe@rodada2.com") is None,
       "senha nova: sessoes e dispositivos antigos deixam de valer", _st_tok)
r2 = nuvem.Conexao.entrar_email("chefe@rodada2.com", "senha-nova-r2-xyz", url)

# --- corpo nao lido nao vira outro pedido ---
_r = _pedido_cru("POST /api/cidades HTTP/1.1\r\nHost: x\r\nContent-Length: 37\r\n\r\n"
                 "GET /api/saude HTTP/1.1\r\nHost: x\r\n\r\n")
checar(_r.count("HTTP/1.1 ") == 1 and " 401 " in _r, "401 antes de ler o corpo: o corpo nao vira pedido",
       _r.count("HTTP/1.1 "))
_r = _pedido_cru("GET /api/nada HTTP/1.1\r\nHost: x\r\nContent-Length: 37\r\n\r\n"
                 "GET /api/saude HTTP/1.1\r\nHost: x\r\n\r\n")
checar(_r.count("HTTP/1.1 ") == 1, "404 com corpo: o corpo nao vira pedido", _r.count("HTTP/1.1 "))
_r = _pedido_cru("POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: 1_0\r\n\r\n{}")
checar(" 400 " in _r.split("\r\n")[0], "Content-Length '1_0': 400", _r.split("\r\n")[0])
_r = _pedido_cru("POST /api/entrar HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\nContent-Length: 40\r\n\r\n{}")
checar(" 400 " in _r.split("\r\n")[0], "Content-Length repetido: 400", _r.split("\r\n")[0])
_st413 = _cru("POST", "/api/imagens", b"\xff" * (ws.MAX_IMAGEM + 1), token=r2.token)[0]
checar(_st413 == 413, "imagem grande demais: o cliente recebe o 413 (e nao conexao cortada)", _st413)

# --- HEAD ---
checar(_cru("HEAD", "/api/saude")[0] == 200, "HEAD /api/saude: 200 (como o GET)")

# --- backbone com nome longo continua acessivel ---
_bb = r2.criar_cidade("b" * 70, categoria="backbone")
checar(len(_bb["id"]) <= 60 and r2.diagramas(_bb["id"]) == [], "backbone de nome longo: id cabe e abre",
       len(_bb["id"]))
_bb2 = r2.criar_cidade("Backbone " + "z" * 51, "")
_bb3 = r2.criar_cidade("Backbone " + "z" * 51, categoria="backbone")
checar(len(_bb3["id"]) <= 60 and r2.diagramas(_bb3["id"]) == [], "backbone com sufixo -2: id cabe e abre",
       _bb3["id"])
r2.excluir_cidade(_bb["id"])
r2.excluir_cidade(_bb3["id"])

# --- excluir a mesma cidade ao mesmo tempo ---
_cx = r2.criar_cidade("Dupla", "PB")
_sts = []


def _excluir():
    _sts.append(_cru("DELETE", "/api/cidades/" + _cx["id"], token=r2.token)[0])


_ths = [threading.Thread(target=_excluir) for _ in range(8)]
for _t in _ths:
    _t.start()
for _t in _ths:
    _t.join()
checar(sorted(_sts) == [200] + [404] * 7 and all(c["id"] != _cx["id"] for c in r2.cidades()),
       "8 exclusoes ao mesmo tempo: uma exclui, as outras 404, a cidade nao volta", sorted(_sts))
_cx = r2.criar_cidade("Dupla", "PB")
r2.excluir_cidade(_cx["id"])
_cx = r2.criar_cidade("Dupla", "PB")
checar(erro_de(lambda: r2.excluir_cidade(_cx["id"])) is None,
       "excluir de novo no mesmo segundo funciona (nome unico na lixeira)")

# --- criar diagrama enquanto a cidade e excluida ---
_vazio = {"equipamentos": [], "fusoes": [], "local": {}}
_orfas = 0
for _i in range(10):
    _cr = r2.criar_cidade("Corrida %d" % _i, "PB")
    _res = []
    _t1 = threading.Thread(target=lambda: _res.append(
        _cru("POST", "/api/cidades/%s/diagramas" % _cr["id"],
             _js.dumps({"nome": "perdido", "conteudo": _vazio}).encode(), token=r2.token)[0]))
    _t2 = threading.Thread(target=lambda: r2.excluir_cidade(_cr["id"]))
    _t1.start()
    _t2.start()
    _t1.join()
    _t2.join()
    if os.path.isdir(os.path.join(dados, "empresas", "rodada2", "cidades", _cr["id"])):
        _orfas += 1
checar(_orfas == 0, "criar diagrama x excluir cidade: nada fica orfao", _orfas)

# --- lixeira de diagramas no mesmo segundo ---
_cl = r2.criar_cidade("Lixeira", "PB")
for _v in ("PRIMEIRA", "SEGUNDA"):
    _d = r2.criar_diagrama(_cl["id"], "cto", dict(_vazio, v=_v))
    r2.excluir_diagrama(_cl["id"], _d["id"])
_lx = [n for n in os.listdir(os.path.join(arm._p_cidade("rodada2", _cl["id"]), "lixeira"))
       if n.endswith(".wasp.json")]
checar(len(_lx) == 2, "2 exclusoes no mesmo segundo: as 2 copias ficam na lixeira", _lx)

# --- JSON invalido: NaN, infinito, surrogate, aninhado, tipos errados ---
_cam = "/api/cidades/%s/diagramas" % _cl["id"]
for _corpo, _desc in (
        (b'{"nome":"n","conteudo":{"equipamentos":[],"local":{"lat":NaN,"lon":1}}}', "NaN"),
        (b'{"nome":"n","conteudo":{"equipamentos":[],"local":{"lat":1e999,"lon":1}}}', "1e999 (infinito)"),
        (b'{"nome":"Sur\\ud800ro","conteudo":{"equipamentos":[]}}', "surrogate solto"),
        (b'{"nome":"n","conteudo":{"equipamentos":[],"x":' + b"[" * 100 + b"]" * 100 + b"}}",
         "100 niveis de aninhamento"),
        (b'{"nome":"n","conteudo":{"equipamentos":[],"x":' + b"[" * 3000 + b"]" * 3000 + b"}}",
         "3000 niveis de aninhamento"),
        (b'[1,2]', "corpo que nao e objeto"),
        (b'{"nome":5,"conteudo":{"equipamentos":[]}}', "nome numerico"),
        (b'{"nome":"n","conteudo":{"equipamentos":5}}', "equipamentos que nao e lista")):
    _st = _cru("POST", _cam, _corpo, token=r2.token)[0]
    checar(_st == 400, "diagrama com %s: 400" % _desc, _st)
_st = _cru("POST", "/api/cidades", b'{"nome":"Sur\\ud800ro","uf":"PB"}', token=r2.token)[0]
_sobras = [n for _r, _ds, _fs in os.walk(os.path.join(dados, "empresas", "rodada2"))
           for n in _ds + _fs if n.endswith(".tmp") or n.startswith("sur")]
checar(_st == 400 and not _sobras, "cidade com surrogate: 400 sem pasta nem .tmp sobrando", (_st, _sobras))
for _corpo, _desc in ((b'{"empresa":"rodada2","usuario":123,"senha":"x"}', "usuario numerico"),
                      (b'{"email":123}', "email numerico"),
                      (b'{"email":"chefe@rodada2.com","senha":12345678}', "senha numerica")):
    checar(_cru("POST", "/api/entrar", _corpo)[0] == 400, "entrar com %s: 400" % _desc)
for _corpo, _desc in ((b'{"nome":5,"uf":"PB"}', "nome numerico"),
                      (b'{"nome":"X","uf":"PB","tecnicos":"tec"}', "tecnicos como texto")):
    checar(_cru("POST", "/api/cidades", _corpo, token=r2.token)[0] == 400, "cidade com %s: 400" % _desc)
checar(_cru("POST", "/api/cidades/%s/tracados/remover" % _cl["id"], b'{"ids":5}', token=r2.token)[0] == 400,
       "remover tracados com ids=5: 400")
_dl = r2.criar_diagrama(_cl["id"], "obs", _vazio)
checar(_cru("PUT", "/api/cidades/%s/diagramas/%s/observacao" % (_cl["id"], _dl["id"]),
            b'{"texto":{"a":1}}', token=r2.token)[0] == 400, "observacao que nao e texto: 400")

# --- tracados: nada de "consertar" ponto ---
_rt = r2.adicionar_tracados(_cl["id"], [{"nome": "T", "pontos": [[-7.2, -35.8], [-7.21, -35.81], "12",
                                                                  [True, False], ["1", "2"]]}])
_pt = _rt["tracados"][-1]["pontos"]
checar(_pt == [[-7.2, -35.8], [-7.21, -35.81]] and _rt["pontos_descartados"] == 3,
       "tracado: texto e booleano nao viram ponto (e a resposta conta os descartados)",
       (_pt, _rt.get("pontos_descartados")))
e = erro_de(lambda: r2.alterar_tracado(_cl["id"], _rt["tracados"][-1]["id"],
                                       pontos=[[-7.2, -35.8], [-7.21, -35.81], "12"]))
checar(e and e.status == 400, "alterar o desenho com ponto invalido: 400")

# --- download: ETag forte e If-Range ---
_con = _hc.HTTPConnection("127.0.0.1", srv4.server_address[1], timeout=20)
_con.request("GET", "/baixar/WaspFiber-B0.93.exe", headers={"Range": "bytes=0-9"})
_rs = _con.getresponse()
_et = _rs.getheader("ETag")
_rs.read()
_con.request("GET", "/baixar/WaspFiber-B0.93.exe", headers={"Range": "bytes=10-19", "If-Range": _et})
_rs2 = _con.getresponse()
_rs2.read()
_con.request("GET", "/baixar/WaspFiber-B0.93.exe", headers={"Range": "bytes=10-19", "If-Range": '"outra"'})
_rs3 = _con.getresponse()
_rs3.read()
_con.close()
# B1.12: erro no meio do arquivo nao pode virar JSON dentro do download
import io as _io
_rand = os.urandom(200000)
_open_real = open
class _Quebra(_io.BytesIO):
    def read(self, n=-1):
        if self.tell() >= 65536:
            raise OSError(22, "Invalid argument")
        return super().read(n)
_arq_q = os.path.join(tempfile.mkdtemp(), "WaspFiber-B0.93.exe")
_open_real(_arq_q, "wb").write(_rand)
_cam_real = ws.Versoes.caminho if hasattr(ws, "Versoes") else None
_h = srv4.RequestHandlerClass
_vs_antes = _h.versoes
class _VersoesQ:
    def caminho(self, nome):
        return _arq_q
_h.versoes = _VersoesQ()
ws.open = lambda p, *a, **k: _Quebra(_rand) if p == _arq_q else _open_real(p, *a, **k)
try:
    _cq = _hc.HTTPConnection("127.0.0.1", srv4.server_address[1], timeout=10)
    _cq.request("GET", "/baixar/WaspFiber-B0.93.exe")
    _rq = _cq.getresponse()
    try:
        _veio = _rq.read()
    except _hc.IncompleteRead as _inc:
        _veio = _inc.partial
    checar(_veio == _rand[:65536], "erro no meio do download: corta a conexao, sem JSON no arquivo", len(_veio))
finally:
    del ws.open
    _h.versoes = _vs_antes
checar(_rs.status == 206 and _rs2.status == 206 and _rs3.status == 200,
       "If-Range: mesmo arquivo continua (206); arquivo trocado vem inteiro (200)",
       (_rs.status, _rs2.status, _rs3.status))
# B1.10: cliente que fecha no meio do download nao vira "ERRO" nem 500 no log
_logs, _orig_log, _orig_env = [], ws.Manipulador.log_message, ws.Manipulador._enviar_arquivo
ws.Manipulador.log_message = lambda self, f, *a: _logs.append(f % a)
def _cortado(self, *a, **k):
    raise BrokenPipeError(32, "Broken pipe")
ws.Manipulador._enviar_arquivo = _cortado
try:
    _con = _hc.HTTPConnection("127.0.0.1", srv4.server_address[1], timeout=20)
    _con.request("GET", "/baixar/WaspFiber-B0.93.exe")
    try:
        _con.getresponse().read()
    except Exception:
        pass
    _con.close()
    time.sleep(0.3)
finally:
    ws.Manipulador.log_message, ws.Manipulador._enviar_arquivo = _orig_log, _orig_env
checar(not any("ERRO" in l or " 500 " in l for l in _logs),
       "B1.10: download cortado pelo cliente nao suja o log com ERRO/500", _logs)
srv.shutdown()

print("== B1.3: confirmacao do e-mail no Criar conta ==")
checar(ws.EXIGIR_CONFIRMAR_EMAIL is True, "B1.9: a confirmacao do e-mail vem ligada")
checar(not hasattr(ws, "LIBERAR_NA_HORA"), "B1.9: conta liberada sem confirmar nada (B1.7) foi retirada")
import re as _re
import urllib.parse as _up
dados = tempfile.mkdtemp(prefix="waspfiber_dados_email_")
_cfg_email = os.path.join(tempfile.mkdtemp(prefix="waspfiber_email_"), "email.json")
with open(_cfg_email, "w", encoding="utf-8") as _f:
    _js.dump({"host": "smtp.exemplo", "remetente": "WaspFiber <wf@exemplo>",
              "url_publica": "https://wasp.exemplo"}, _f)
srv = ws.criar_servidor(dados, "127.0.0.1", 0, config_email=_cfg_email)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
nuvem.SERVIDOR_PADRAO = url
arm = srv.RequestHandlerClass.armazem
_caixa = []
arm.correio.enviar_agora = lambda cfg, msg: _caixa.append(msg)
arm.correio.em_segundo_plano = False
arm.criar_empresa("correio", "Correio SA")
arm.definir_dominio("correio", "correio.com")
arm.definir_usuario("correio", "chefe@correio.com", "Chefe", "senha-do-chefe", "admin")
arm.definir_usuario("correio", "velho@correio.com", "Velho", "senha-do-velho", "tecnico")
chefe = nuvem.Conexao.entrar_email("chefe@correio.com", "senha-do-chefe", url)


def _pagina(metodo, caminho, corpo=None):
    con = _hc.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
    cab = {"Content-Type": "application/x-www-form-urlencoded"} if corpo is not None else {}
    con.request(metodo, caminho, body=corpo, headers=cab)
    r = con.getresponse()
    texto = r.read().decode("utf-8")
    con.close()
    return r.status, texto


def _link(msg):
    m = _re.search(r"https://wasp\.exemplo/confirmar\?t=([A-Za-z0-9_-]+)", msg.get_content())
    return m.group(1) if m else ""


def _confirmar(token, senha="senha-da-nova-2"):
    return _pagina("POST", "/confirmar", _up.urlencode({"t": token, "senha": senha}))


checar(ws.Correio(None).config() is None, "sem arquivo de configuracao o e-mail fica desligado")
_ruim = os.path.join(os.path.dirname(_cfg_email), "ruim.json")
with open(_ruim, "w", encoding="utf-8") as _f:
    _js.dump({"host": "smtp.exemplo", "remetente": "x@y"}, _f)
checar(ws.Correio(_ruim).config() is None, "configuracao sem url_publica fica desligada")

r = nuvem.Conexao.criar_conta("Nova Pessoa", "nova@correio.com", "senha-da-nova", url)
checar(r.get("confirmar_email") is True and "nova@correio.com" in r.get("mensagem", ""),
       "Criar conta avisa que o link foi enviado", r)
checar("confirme o link" in r.get("empresa_nome", ""),
       "programas antigos tambem mostram o aviso (no nome da empresa)", r.get("empresa_nome"))
checar(len(_caixa) == 1 and _caixa[0]["To"] == "nova@correio.com"
       and "Confirme" in _caixa[0]["Subject"] and _link(_caixa[0]),
       "o e-mail de confirmacao sai com o link", [m["Subject"] for m in _caixa])
_tok1 = _link(_caixa[0]) if _caixa else ""
checar("nova@correio.com" not in [p["email"] for p in chefe.pedidos()],
       "pedido sem o e-mail confirmado nao aparece para o gestor")
checar(erro_de(lambda: chefe.decidir_pedido("nova@correio.com", True)) is not None,
       "pedido sem o e-mail confirmado nao pode ser aprovado")
_e9 = erro_de(lambda: nuvem.Conexao.entrar_email("nova@correio.com", "senha-da-nova", url))
checar(_e9 is not None and _e9.status == 401 and "confirme o seu e-mail pelo link" in str(_e9),
       "conta sem confirmar nao entra (e a mensagem pede para confirmar o e-mail)", _e9 and str(_e9))
_e9b = erro_de(lambda: nuvem.Conexao.entrar_email("chefe@correio.com", "senha-errada-9", url))
checar(_e9b and str(_e9b) == str(_e9), "senha errada: a mesma mensagem (nao revela quem tem conta)")

_st, _txt = _pagina("GET", "/confirmar?t=" + _tok1)
checar(_st == 200 and 'method="post"' in _txt and _tok1 in _txt,
       "abrir o link so mostra o botao Confirmar", _st)
checar("nova@correio.com" not in [p["email"] for p in chefe.pedidos()],
       "so abrir o link (antivirus do e-mail) nao confirma")
_st, _txt = _pagina("GET", "/confirmar?t=<script>")
checar(_st == 200 and "<script>" not in _txt, "link quebrado mostra aviso, sem refletir o texto")
_st, _txt = _confirmar("x" * 43)
checar(_st == 200 and "inválido" in _txt, "token errado nao confirma", _st)

# pedir de novo antes de confirmar: link novo, o antigo deixa de valer
nuvem.Conexao.criar_conta("Nova Pessoa", "nova@correio.com", "senha-da-nova-2", url)
_tok2 = _link(_caixa[-1])
checar(len(_caixa) == 2 and _tok2 and _tok2 != _tok1, "pedir de novo manda outro link")
_st, _txt = _confirmar(_tok1)
checar("inválido" in _txt, "o link antigo deixa de valer")
checar('type="password"' in _pagina("GET", "/confirmar?t=" + _tok2)[1], "B1.13: a pagina do link pede a senha")
for _s in ("senha-da-nova", ""):
    _st, _txt = _confirmar(_tok2, _s)
    checar("Senha diferente" in _txt and _tok2 in _txt
           and erro_de(lambda: nuvem.Conexao.entrar_email("nova@correio.com", "senha-da-nova-2", url)) is not None,
           "B1.13: sem a senha do ultimo pedido o link nao libera a conta", _s)
_st, _txt = _confirmar(_tok2)
checar(_st == 200 and "E-mail confirmado" in _txt and "Correio SA" in _txt and "liberada" in _txt
       and "administrador" not in _txt, "o link novo confirma e a conta ja fica liberada", _txt[-300:])
checar("nova@correio.com" not in [p["email"] for p in chefe.pedidos()],
       "B1.9: confirmado, nao vira pedido para o gestor")
_st, _txt = _confirmar(_tok2)
checar("inválido" in _txt, "o mesmo link nao serve duas vezes")
_nova9 = nuvem.Conexao.entrar_email("nova@correio.com", "senha-da-nova-2", url)
checar(_nova9 is not None and _nova9.info.get("papel") == "tecnico",
       "B1.9: confirmou o e-mail, entra na hora como tecnico (sem o gestor), com a senha do ultimo pedido")
checar("administrador" not in _caixa[1].get_content() and "liberada" in _caixa[1].get_content()
       and "administrador" not in r.get("mensagem", ""),
       "B1.9: e-mail e resposta nao falam mais em esperar o administrador", r.get("mensagem"))

# e-mail que ja tem conta: mesma resposta, a conta fica como esta, o dono e avisado
_antes = len(_caixa)
r2 = nuvem.Conexao.criar_conta("Intruso", "velho@correio.com", "senha-do-intruso", url)
checar(set(r2) == set(r) and r2["empresa_nome"] == r["empresa_nome"],
       "e-mail que ja tem conta recebe a mesma resposta", r2)
checar(len(_caixa) == _antes + 1 and "Pedido de acesso" in _caixa[-1]["Subject"]
       and not _link(_caixa[-1]) and "já tem uma conta" in _caixa[-1].get_content(),
       "o dono da conta recebe so um aviso, sem link")
checar(nuvem.Conexao.entrar_email("velho@correio.com", "senha-do-velho", url) is not None
       and erro_de(lambda: nuvem.Conexao.entrar_email("velho@correio.com", "senha-do-intruso", url)),
       "a conta que ja existia continua com a senha dela")

# limite de envios por endereco (3 por hora)
_antes = len(_caixa)
for _ in range(4):
    nuvem.Conexao.criar_conta("Spam", "alvo@correio.com", "senha-qualquer", url)
checar(len(_caixa) - _antes == 3, "no maximo 3 e-mails por hora para o mesmo endereco",
       len(_caixa) - _antes)

# link vencido
_tok3 = _link(_caixa[-1])
_arq = os.path.join(dados, "empresas", "correio", "usuarios.json")
with open(_arq, encoding="utf-8") as _f:
    _us = _js.load(_f)
_us["alvo@correio.com"]["confirmar_ate"] = time.time() - 1
with open(_arq, "w", encoding="utf-8") as _f:
    _js.dump(_us, _f)
_st, _txt = _confirmar(_tok3)
checar("inválido" in _txt, "link com mais de 48 h nao vale")
nuvem.Conexao.criar_conta("Outro", "outro@correio.com", "senha-qualquer", url)
with open(_arq, encoding="utf-8") as _f:
    checar("alvo@correio.com" not in _js.load(_f), "pedido vencido sem confirmar e apagado")

# o envio nao segura a resposta
arm.correio.em_segundo_plano = True
arm.correio.enviar_agora = lambda cfg, msg: (time.sleep(3), _caixa.append(msg))
_t = time.time()
nuvem.Conexao.criar_conta("Lenta", "lenta@correio.com", "senha-qualquer", url)
checar(time.time() - _t < 2.5, "a resposta nao espera o e-mail sair", round(time.time() - _t, 2))
arm.correio.enviar_agora = lambda cfg, msg: (_ for _ in ()).throw(OSError("smtp fora do ar"))
checar(nuvem.Conexao.criar_conta("Falha", "falha@correio.com", "senha-qualquer", url).get("status")
       == "pendente", "SMTP fora do ar nao quebra o Criar conta")

print("== B1.6: sem exigir a confirmacao do e-mail ==")
ws.EXIGIR_CONFIRMAR_EMAIL = False
arm.correio.enviar_agora = lambda cfg, msg: _caixa.append(msg)
_antes = len(_caixa)
r6 = nuvem.Conexao.criar_conta("Sem Link", "semlink@correio.com", "senha-sem-link", url)
checar("confirmar_email" not in r6 and r6["empresa_nome"] == "Correio SA" and len(_caixa) == _antes,
       "com o SMTP configurado, Criar conta nao manda link nenhum", r6)
_pend6 = [p["email"] for p in chefe.pedidos()]
checar("semlink@correio.com" in _pend6 and "lenta@correio.com" in _pend6,
       "o pedido novo e o antigo sem confirmar aparecem para o gestor", _pend6)
chefe.decidir_pedido("lenta@correio.com", True)
_u6 = arm._usuarios("correio")["lenta@correio.com"]
checar(_u6["status"] == "ativo" and "confirmar_hash" not in _u6,
       "pedido antigo sem confirmar pode ser aprovado (o link dele deixa de valer)")
chefe.decidir_pedido("semlink@correio.com", True)
checar(nuvem.Conexao.entrar_email("semlink@correio.com", "senha-sem-link", url) is not None,
       "aprovado, entra sem nunca ter confirmado o e-mail")

# sem e-mail configurado continua como antes (pedido direto para o gestor)
os.remove(_cfg_email)
r3 = nuvem.Conexao.criar_conta("Sem Email", "semmail@correio.com", "senha-qualquer", url)
checar("confirmar_email" not in r3 and r3["empresa_nome"] == "Correio SA"
       and "semmail@correio.com" in [p["email"] for p in chefe.pedidos()],
       "sem configuracao de e-mail, o pedido vai direto para o gestor", r3)
srv.shutdown()

print("== B1.4: trava por empresa e sha256 dos mapas ==")
import hashlib as _hl
dados = tempfile.mkdtemp(prefix="waspfiber_dados_b14_")
_mapas = tempfile.mkdtemp(prefix="waspfiber_mapas_b14_")
with open(os.path.join(_mapas, "regiao.map"), "wb") as _f:
    _f.write(os.urandom(3 * 1024 * 1024))
srv = ws.criar_servidor(dados, "127.0.0.1", 0, pasta_mapas=_mapas)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
arm = srv.RequestHandlerClass.armazem
for _e in ("empa", "empb"):
    arm.criar_empresa(_e, _e.upper())
    arm.definir_usuario(_e, "chefe", "Chefe", "senha-do-chefe", "admin")
_ca = nuvem.Conexao.entrar(url, "empa", "chefe", "senha-do-chefe")
_cb = nuvem.Conexao.entrar(url, "empb", "chefe", "senha-do-chefe")
_cida = _ca.criar_cidade("Alfa", "PB")["id"]
_cidb = _cb.criar_cidade("Beta", "PB")["id"]
_da = _ca.criar_diagrama(_cida, "a", {"equipamentos": [], "local": {}})
_db = _cb.criar_diagrama(_cidb, "b", {"equipamentos": [], "local": {}})


def _segurar(trava, segundos, pronto):
    with trava:
        pronto.set()
        time.sleep(segundos)


def _salvar(con, cid, d):
    t = time.time()
    con.salvar(cid, d["id"], {"equipamentos": [], "local": {}}, None, forcar=True)
    return time.time() - t


_pronto = threading.Event()
_th = threading.Thread(target=_segurar, args=(arm.trava_empresa("empa"), 2.0, _pronto))
_th.start()
_pronto.wait()
_tb = _salvar(_cb, _cidb, _db)
_ta = _salvar(_ca, _cida, _da)
_th.join()
checar(_tb < 1.0, "empresa B salva enquanto a empresa A esta ocupada", round(_tb, 2))
checar(_ta > 1.0, "a propria empresa A espera a vez (os dados dela continuam protegidos)", round(_ta, 2))

_pronto = threading.Event()
_th = threading.Thread(target=_segurar, args=(arm.trava, 2.0, _pronto))
_th.start()
_pronto.wait()
_tb = _salvar(_cb, _cidb, _db)
_th.join()
checar(_tb < 1.0, "salvar diagrama nao espera a trava dos logins", round(_tb, 2))

checar(arm.trava_empresa("empa") is arm.trava_empresa("empa")
       and arm.trava_empresa("empa") is not arm.trava_empresa("empb"), "uma trava por empresa")

# concorrencia dentro da mesma empresa continua segura
_res = []
_ths = [threading.Thread(target=lambda: _res.append(erro_de(lambda: _cb.excluir_cidade(_cidb)))) for _ in range(6)]
[t.start() for t in _ths]
[t.join() for t in _ths]
checar(sum(1 for r in _res if r is None) == 1, "6 exclusoes ao mesmo tempo: so uma vale", _res)

# sha256 dos mapas
_esperado = _hl.sha256(open(os.path.join(_mapas, "regiao.map"), "rb").read()).hexdigest()
_sha = ""
for _ in range(50):
    _l = _ca.pedir("GET", "/api/mapas")["mapas"]
    _sha = (_l[0].get("sha256") or "") if _l else ""
    if _sha:
        break
    time.sleep(0.1)
checar(_sha == _esperado, "a lista de mapas traz o sha256 do arquivo", _sha[:12])
checar(os.path.isfile(os.path.join(_mapas, "regiao.map.sha256")), "o sha256 fica guardado ao lado do mapa")
arm2 = ws.Armazem(tempfile.mkdtemp(), _mapas)
checar(arm2.listar_mapas()[0].get("sha256") == _esperado, "servidor reiniciado le o sha256 guardado")
time.sleep(0.05)
with open(os.path.join(_mapas, "regiao.map"), "ab") as _f:
    _f.write(b"novo")
_novo = _hl.sha256(open(os.path.join(_mapas, "regiao.map"), "rb").read()).hexdigest()
_sha = "x"
for _ in range(50):
    _sha = arm.listar_mapas()[0].get("sha256") or ""
    if _sha == _novo:
        break
    time.sleep(0.1)
checar(_sha == _novo, "mapa trocado: o sha256 e recalculado", _sha[:12])
srv.shutdown()
srv4.shutdown()

print("== B1.9: sem SMTP, Criar conta fica para o gestor (nada de liberar sem confirmar) ==")
ws.EXIGIR_CONFIRMAR_EMAIL = True
dados = tempfile.mkdtemp(prefix="waspfiber_dados_b17_")
srv = ws.criar_servidor(dados, "127.0.0.1", 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
arm = srv.RequestHandlerClass.armazem
arm.criar_empresa("direta", "Direta Net")
arm.definir_dominio("direta", "direta.net")
arm.definir_usuario("direta", "chefe@direta.net", "Chefe", "senha-do-chefe", "admin")
arm.definir_usuario("direta", "velho@direta.net", "Velho", "senha-do-velho", "tecnico")
r7 = nuvem.Conexao.criar_conta("Nova Tec", "nova@direta.net", "senha-da-nova", url)
checar(r7.get("status") == "pendente" and "pode entrar" not in str(r7),
       "B1.9: sem SMTP a conta NAO e liberada na hora (fica pendente)", r7)
_e7 = erro_de(lambda: nuvem.Conexao.entrar_email("nova@direta.net", "senha-da-nova", url))
checar(_e7 and _e7.status == 401 and "aprovacao" in str(_e7), "pendente nao entra", _e7 and str(_e7))
_chefe7 = nuvem.Conexao.entrar_email("chefe@direta.net", "senha-do-chefe", url)
checar([p["email"] for p in _chefe7.pedidos()] == ["nova@direta.net"], "o pedido fica para o gestor")
_chefe7.decidir_pedido("nova@direta.net", True)
_c7 = nuvem.Conexao.entrar_email("nova@direta.net", "senha-da-nova", url)
checar(_c7 is not None and _c7.info.get("papel") == "tecnico", "aprovado pelo gestor, entra")
r7b = nuvem.Conexao.criar_conta("Intruso", "velho@direta.net", "senha-do-intruso", url)
checar(r7b == r7, "e-mail que ja tem conta: mesma resposta (nao revela quem tem conta)", r7b)
checar(nuvem.Conexao.entrar_email("velho@direta.net", "senha-do-velho", url) is not None
       and erro_de(lambda: nuvem.Conexao.entrar_email("velho@direta.net", "senha-do-intruso", url)),
       "a conta que ja existia continua com a senha dela")
checar(erro_de(lambda: nuvem.Conexao.criar_conta("Fora", "fora@outro.com", "senha-de-fora", url)),
       "e-mail de fora do dominio continua recusado")

print("== B1.8: poste com CEO, CTO e Reserva Tecnica ==")
c6 = _chefe7          # o servidor de antes ja foi desligado
cid6 = c6.criar_cidade("Postes", "PB")


def novo8(tipo, nome, lat=None, lon=None, poste=""):
    return c6.criar_diagrama(cid6["id"], nome, {"versao": "B1.8", "equipamentos": [], "fusoes": [],
                                                "local": {"tipo": tipo, "nome": nome, "lat": lat, "lon": lon,
                                                          "poste": poste}})["id"]


p8 = novo8("POSTE", "Poste 12", -7.2301, -35.8811)
c8 = novo8("CTO", "CTO do poste", -7.0, -35.0, poste=p8)          # coordenada velha: vale a do poste
r8 = novo8("RESERVA", "Reserva do poste", poste=p8)               # sem coordenada: ganha a do poste
f8 = novo8("FALHA", "Falha no poste", -7.1, -35.1, poste=p8)      # falha nao vai em poste
s8 = novo8("CEO", "CEO solta", -7.3, -35.3, poste="nao-existe")   # poste que nao existe
l8 = {i["id"]: i for i in c6.diagramas(cid6["id"])}
checar(l8[p8]["tipo"] == "POSTE" and sorted(e["titulo"] for e in l8[p8]["no_poste"]) == ["CTO do poste", "Reserva do poste"],
       "o poste lista o que esta preso nele", l8[p8].get("no_poste"))
checar((l8[c8]["lat"], l8[c8]["lon"]) == (-7.2301, -35.8811) and l8[c8]["poste"] == p8,
       "CTO presa fica na coordenada do poste", (l8[c8].get("lat"), l8[c8].get("lon")))
checar(l8[r8]["tem_coordenada"] and l8[r8]["lat"] == -7.2301, "reserva sem coordenada ganha a do poste")
checar(l8[f8]["poste"] == "" and l8[f8]["lat"] == -7.1, "falha nao fica presa em poste")
checar(l8[s8]["poste"] == "" and l8[s8]["lat"] == -7.3, "poste que nao existe: fica com a propria coordenada")
checar([i["tipo"] for i in c6.diagramas(cid6["id"])][-1] == "POSTE", "postes no fim da lista")
d8 = c6.abrir(cid6["id"], p8)
d8["conteudo"]["local"].update(lat=-7.25, lon=-35.9)
c6.salvar(cid6["id"], p8, d8["conteudo"], d8["versao"])
l8 = {i["id"]: i for i in c6.diagramas(cid6["id"])}
checar((l8[c8]["lat"], l8[c8]["lon"]) == (-7.25, -35.9), "mexeu o poste: a CTO vai junto")
for d in (p8, c8, r8, f8, s8):
    c6.excluir_diagrama(cid6["id"], d)
srv.shutdown()



def _cru_em(servidor, metodo, caminho, dados=None, token=None, bruto=False):
    """B1.9: pedido HTTP direto num servidor (status, dict)."""
    con = _hc.HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=20)
    h = {"Authorization": "Bearer " + token} if token else {}
    corpo = None
    if dados is not None:
        corpo = dados if bruto else _js.dumps(dados).encode("utf-8")
    con.request(metodo, caminho, body=corpo, headers=h)
    resp = con.getresponse()
    texto = resp.read()
    con.close()
    try:
        return resp.status, _js.loads(texto.decode("utf-8") or "{}")
    except ValueError:
        return resp.status, {}


print("== B1.9: revisao de seguranca e dados do servidor ==")
import socket as _so
dados9 = tempfile.mkdtemp(prefix="waspfiber_dados_b19_")
srv9 = ws.criar_servidor(dados9, "127.0.0.1", 0)
threading.Thread(target=srv9.serve_forever, daemon=True).start()
url9 = "http://127.0.0.1:%d" % srv9.server_address[1]
a9 = srv9.RequestHandlerClass.armazem
a9.criar_empresa("nove", "Nove Net")
a9.definir_usuario("nove", "admin9", "Admin Nove", "senha-admin-9", "admin")
a9.definir_usuario("nove", "gestor9", "Gestor Nove", "senha-gestor-9", "gestor")
a9.definir_usuario("nove", "tec9", "Tec Nove", "senha-tec-999", "tecnico")
_adm9 = nuvem.Conexao.entrar(url9, "nove", "admin9", "senha-admin-9")
_ges9 = nuvem.Conexao.entrar(url9, "nove", "gestor9", "senha-gestor-9")
_tec9 = nuvem.Conexao.entrar(url9, "nove", "tec9", "senha-tec-999")


def _st9(f):
    e = erro_de(f)
    return e.status if e else 200


# --- 2. sessoes so com o hash ---
with open(os.path.join(dados9, "sessoes.json"), encoding="utf-8") as _f:
    _ses_txt = _f.read()
checar(_tec9.token not in _ses_txt and ws._hash_token(_tec9.token) in _ses_txt,
       "sessoes.json guarda so o hash do token (o backup nao leva tokens)")
_d_mig = tempfile.mkdtemp(prefix="waspfiber_mig_")
_tok_velho = "token-antigo-em-texto-puro-0123456789abcdef"
ws._gravar_json(os.path.join(_d_mig, "sessoes.json"), {_tok_velho: {
    "empresa": "x", "usuario": "y", "papel": "tecnico", "nome": "Y", "expira": time.time() + 999}})
_a_mig = ws.Armazem(_d_mig)
with open(os.path.join(_d_mig, "sessoes.json"), encoding="utf-8") as _f:
    _mig_txt = _f.read()
checar(_tok_velho not in _mig_txt and ws._hash_token(_tok_velho) in _a_mig.sessoes,
       "sessoes.json antigo (token em texto puro) vira hash ao ligar, sem deslogar ninguem")

# --- 1. tirar o acesso vale na hora; papel de agora ---
_us9 = os.path.join(dados9, "empresas", "nove", "usuarios.json")
with open(_us9, encoding="utf-8") as _f:
    _u = _js.load(_f)
_u["tec9"]["papel"] = "gestor"
time.sleep(0.02)
ws._gravar_json(_us9, _u)
checar(_tec9.pedir("GET", "/api/eu")["papel"] == "gestor" and _tec9.pedidos() == [],
       "papel trocado no usuarios.json vale na hora (a sessao nao guarda o papel)")
_u["tec9"]["papel"] = "tecnico"
time.sleep(0.02)
ws._gravar_json(_us9, _u)
checar(_st9(lambda: _tec9.pedidos()) == 403, "e voltou a tecnico: 403 de novo")
checar(_st9(lambda: _tec9.pedir("POST", "/api/usuarios/desativar", {"login": "gestor9"})) == 403,
       "tecnico nao desativa ninguem")
checar(_st9(lambda: _ges9.pedir("POST", "/api/usuarios/desativar", {"login": "gestor9"})) == 400,
       "gestor nao desativa a propria conta")
checar(_st9(lambda: _ges9.pedir("POST", "/api/usuarios/desativar", {"login": "admin9"})) == 403,
       "gestor nao desativa o administrador")
# B1.14: administrador e gestor definem o nivel
def _nivel(con, login, papel):
    return _st9(lambda: con.pedir("POST", "/api/usuarios/papel", {"login": login, "papel": papel}))
checar(_nivel(_tec9, "gestor9", "tecnico") == 403 and _nivel(_tec9, "tec9", "gestor") == 403,
       "tecnico nao muda o nivel de ninguem, nem o dele")
_r9 = _ges9.pedir("POST", "/api/usuarios/papel", {"login": "tec9", "papel": "gestor"})
checar(_r9.get("papel") == "gestor" and _tec9.pedidos() == [], "gestor promove o tecnico: vale na hora, sem sair", _r9)
_adm9.pedir("POST", "/api/usuarios/papel", {"login": "tec9", "papel": "tecnico"})
checar(_st9(lambda: _tec9.pedidos()) == 403, "administrador volta a tecnico: vale na hora")
checar(_nivel(_ges9, "gestor9", "tecnico") == 400 and _nivel(_adm9, "admin9", "tecnico") == 400,
       "ninguem muda o proprio nivel")
checar(_nivel(_ges9, "admin9", "tecnico") == 403, "gestor nao muda o nivel do administrador")
checar(_nivel(_ges9, "tec9", "admin") == 400 and _nivel(_adm9, "tec9", "admin") == 400,
       "ninguem vira administrador pela API")
checar(_nivel(_ges9, "ninguem", "gestor") == 404, "nivel de quem nao existe: 404")
_r9 = _ges9.pedir("POST", "/api/usuarios/desativar", {"login": "tec9"})
checar(_nivel(_ges9, "tec9", "gestor") == 409, "conta desativada nao muda de nivel")
checar(_r9.get("status") == "inativo" and _st9(lambda: _tec9.cidades()) == 401,
       "gestor desativa o tecnico: a sessao dele cai na hora", _r9)
_e9 = erro_de(lambda: nuvem.Conexao.entrar(url9, "nove", "tec9", "senha-tec-999"))
checar(_e9 and _e9.status == 403 and "desativada" in str(_e9), "conta desativada nao entra (senha certa: 403)",
       _e9 and str(_e9))
checar("tec9" not in [u["login"] for u in _adm9.pedir("GET", "/api/usuarios")["usuarios"]],
       "desativado sai da lista de tecnicos")
_ges9.pedir("POST", "/api/usuarios/ativar", {"login": "tec9"})
checar(_st9(lambda: _tec9.cidades()) == 401, "reativado: a sessao antiga continua encerrada")
_tec9 = nuvem.Conexao.entrar(url9, "nove", "tec9", "senha-tec-999")
checar(_tec9.cidades() == [], "reativado: entra de novo")
# pela linha de comando (com o servidor rodando)
ws.main(["desativar-usuario", "--dados", dados9, "nove", "tec9"])
checar(_st9(lambda: _tec9.cidades()) == 401 and a9._usuarios("nove")["tec9"]["status"] == "inativo",
       "linha de comando desativar-usuario: o acesso cai na hora")
ws.main(["ativar-usuario", "--dados", dados9, "nove", "tec9"])
_tec9 = nuvem.Conexao.entrar(url9, "nove", "tec9", "senha-tec-999")
checar(_tec9.cidades() == [], "linha de comando ativar-usuario: entra de novo")
try:
    ws.main(["desativar-usuario", "--dados", dados9, "nove", "ninguem"])
    _saiu = None
except SystemExit as _x:
    _saiu = str(_x.code)
checar(_saiu and "encontrado" in _saiu, "desativar quem nao existe: mensagem (sem traceback)", _saiu)

# --- 11. renomear usuario ---
try:
    a9.renomear_usuario("nove", "tec9", "Nome Com Espaco!")
    _ok11 = False
except ValueError:
    _ok11 = True
checar(_ok11 and "tec9" in a9._usuarios("nove"), "renomear para login invalido: recusa")
_cid9 = _tec9.criar_cidade("Nove Cidade", "PB")
_adm9.pedir("POST", "/api/cidades/%s/tecnicos" % _cid9["id"], {"tecnicos": ["tec9"]})
a9.renomear_usuario("nove", "tec9", "tec9@nove.net")
_eu = _tec9.pedir("GET", "/api/eu")
checar(_eu["usuario"] == "tec9@nove.net", "renomear leva a sessao junto (continua logado)", _eu)
checar(next(c for c in _tec9.cidades() if c["id"] == _cid9["id"])["tecnicos"] == ["tec9@nove.net"],
       "renomear troca o login nas cidades em que a pessoa e tecnica")

# --- 3. criar diagrama sem repetir (fila offline) ---
_vz = {"equipamentos": [], "fusoes": [], "local": {"tipo": "CTO", "nome": "CTO Fila"}}
_cam9 = "/api/cidades/%s/diagramas" % _cid9["id"]
_s1, _r1 = _cru_em(srv9, "POST", _cam9, {"nome": "CTO Fila", "conteudo": _vz, "id_cliente": "app-123.abc_X"}, _tec9.token)
_s2, _r2 = _cru_em(srv9, "POST", _cam9, {"nome": "CTO Fila", "conteudo": _vz, "id_cliente": "app-123.abc_X"}, _tec9.token)
checar(_s1 == 201 and _s2 == 200 and _r2.get("repetido") is True and _r2["id"] == _r1["id"]
       and _r2["versao"] == _r1["versao"], "mesmo id_cliente de novo: 200 com o mesmo diagrama", (_s1, _s2, _r2))
checar(len(_tec9.diagramas(_cid9["id"])) == 1, "nao criou copia")
_s3, _r3 = _cru_em(srv9, "POST", _cam9, {"nome": "CTO Fila", "conteudo": _vz}, _tec9.token)
checar(_s3 == 201 and _r3["id"] != _r1["id"] and "repetido" not in _r3, "sem id_cliente: cria como antes (201)")
for _ruim in ("a" * 101, "com espaco", 5, "x/y"):
    checar(_cru_em(srv9, "POST", _cam9, {"nome": "n", "conteudo": _vz, "id_cliente": _ruim}, _tec9.token)[0] == 400,
           "id_cliente invalido (%r): 400" % (_ruim if not isinstance(_ruim, str) else _ruim[:12]))
_tec9.excluir_diagrama(_cid9["id"], _r1["id"])
_s4, _r4 = _cru_em(srv9, "POST", _cam9, {"nome": "CTO Fila", "conteudo": _vz, "id_cliente": "app-123.abc_X"}, _tec9.token)
checar(_s4 == 201 and not _r4.get("repetido"), "id_cliente de um diagrama ja excluido: cria de novo")

# --- 10. excluir com versao_base ---
_v4 = _tec9.abrir(_cid9["id"], _r4["id"])["versao"]
_s, _r = _cru_em(srv9, "DELETE", "%s/%s?versao_base=versao-velha" % (_cam9, _r4["id"]), None, _tec9.token)
checar(_s == 409 and _r.get("versao_atual") == _v4 and _tec9.abrir(_cid9["id"], _r4["id"]),
       "excluir com versao_base velha: 409 e o diagrama fica", (_s, _r))
_s, _r = _cru_em(srv9, "DELETE", "%s/%s?versao_base=%s" % (_cam9, _r4["id"], _v4), None, _tec9.token)
checar(_s == 200 and _st9(lambda: _tec9.abrir(_cid9["id"], _r4["id"])) == 404,
       "excluir com a versao_base certa: exclui")

# --- 13. observacao com versao_base ---
_d13 = _tec9.criar_diagrama(_cid9["id"], "Obs", _vz)
_ve = next(i for i in _tec9.diagramas(_cid9["id"]) if i["id"] == _d13["id"])["versao_extra"]
_o1 = _tec9.pedir("PUT", "%s/%s/observacao" % (_cam9, _d13["id"]), {"texto": "primeira", "versao_base": _ve})
_s, _r = _cru_em(srv9, "PUT", "%s/%s/observacao" % (_cam9, _d13["id"]), {"texto": "segunda", "versao_base": _ve},
                 _tec9.token)
checar(_ve == "" and _o1["versao_extra"] and _s == 409 and _r.get("observacao") == "primeira",
       "observacao com versao_base velha: 409 (nao apaga o texto de outra pessoa)", (_s, _r))
_o2 = _tec9.pedir("PUT", "%s/%s/observacao" % (_cam9, _d13["id"]),
                  {"texto": "segunda", "versao_base": _o1["versao_extra"]})
checar(_o2["observacao"] == "segunda" and _tec9.observacao_local(_cid9["id"], _d13["id"], "sem versao")["observacao"]
       == "sem versao", "com a versao certa (ou sem versao_base, como antes): grava")

# --- 9. arquivos com defeito ---
_p_d = os.path.join(a9._p_cidade("nove", _cid9["id"]), "diagramas", _d13["id"] + ".wasp.json")
with open(_p_d, "w", encoding="utf-8") as _f:
    _f.write("{quebrado")
_s, _r = _cru_em(srv9, "GET", "%s/%s" % (_cam9, _d13["id"]), None, _tec9.token)
checar(_s == 500 and "defeito" in _r.get("erro", ""), "abrir diagrama com defeito: 500 com mensagem clara", _r)
_s, _r = _cru_em(srv9, "POST", "%s/%s/renomear" % (_cam9, _d13["id"]), {"nome": "X"}, _tec9.token)
checar(_s == 409 and "defeito" in _r.get("erro", ""), "renomear diagrama com defeito: 409 com mensagem", _r)
_l9 = {i["id"]: i for i in _tec9.diagramas(_cid9["id"])}
checar(_l9[_d13["id"]]["erro"] and len(_l9) >= 2, "a lista continua (o com defeito vem marcado com erro)")
_cid_ruim = _tec9.criar_cidade("Cidade Ruim", "PB")
ws._gravar_json(os.path.join(a9._p_empresa("nove"), "cidades", _cid_ruim["id"], "cidade.json"), [1, 2])
checar([c["id"] for c in _tec9.cidades()] == [_cid9["id"]], "cidade.json que nao e objeto fica de fora da lista")
with open(_us9, encoding="utf-8") as _f:
    _us_bom = _f.read()
with open(_us9, "w", encoding="utf-8") as _f:
    _f.write('{"admin9": {"nome": "corta')
try:
    a9.definir_usuario("nove", "novo9", "Novo", "senha-novo-999")
    _st_c = 200
except ws.ErroApi as _e:
    _st_c = _e.status
with open(_us9, encoding="utf-8") as _f:
    _depois = _f.read()
checar(_st_c == 500 and _depois == '{"admin9": {"nome": "corta', "usuarios.json com defeito: 500 e NAO grava por cima",
       _st_c)
checar(_st9(lambda: _tec9.cidades()) == 500, "com o arquivo de usuarios quebrado o pedido da 500 (nao entra ninguem)")
with open(_us9, "w", encoding="utf-8") as _f:
    _f.write(_us_bom)

# --- 7. fsync ---
_fsyncs = []
_fs = ws.os.fsync
ws.os.fsync = lambda fd: (_fsyncs.append(fd), _fs(fd))[1]
try:
    _tec9.salvar(_cid9["id"], _r3["id"], _vz, None, forcar=True)
finally:
    ws.os.fsync = _fs
checar(len(_fsyncs) >= 1, "salvar diagrama faz fsync antes do os.replace", len(_fsyncs))

# --- 12. auditoria ---
with open(os.path.join(dados9, "auditoria.log"), encoding="utf-8") as _f:
    _aud = [_js.loads(l) for l in _f if l.strip()]
_acoes = {l["acao"] for l in _aud}
checar({"papel_gestor", "papel_tecnico", "desativar_usuario", "ativar_usuario", "excluir_diagrama", "forcar_salvar", "renomear_usuario"} <= _acoes,
       "auditoria.log registra exclusao, salvar forcado e (des)ativacao", sorted(_acoes))
_l_des = next(l for l in _aud if l["acao"] == "desativar_usuario")
checar(_l_des["empresa"] == "nove" and _l_des["usuario"] == "gestor9" and _l_des["alvo"] == "tec9"
       and _l_des["quando"], "linha da auditoria: quando, empresa, quem, acao e alvo", _l_des)

# --- 5. cota de imagens e limite por hora ---
_cota_antes, _hora_antes = ws.COTA_IMAGENS_EMPRESA, ws.IMAGENS_POR_HORA
import struct as _st         # o nome _st foi reaproveitado mais acima (status)
_img_a = png_teste((1, 2, 3))
checar(_tec9.enviar_imagem(_img_a), "imagem dentro da cota: sobe")
ws.COTA_IMAGENS_EMPRESA = len(_img_a) + 10
_s, _r = _cru_em(srv9, "POST", "/api/imagens", png_teste((9, 9, 9)), _tec9.token, bruto=True)
checar(_s == 413 and "limite de espaço" in _r.get("erro", ""), "passou da cota da empresa: 413 com mensagem", _r)
checar(_cru_em(srv9, "POST", "/api/imagens", _img_a, _tec9.token, bruto=True)[0] == 201,
       "a mesma imagem de novo (ja guardada) nao gasta cota")
ws.COTA_IMAGENS_EMPRESA = _cota_antes
ws.IMAGENS_POR_HORA = 3
_sts_img = [_cru_em(srv9, "POST", "/api/imagens", png_teste((i, 0, 0)), _adm9.token, bruto=True)[0] for i in range(5)]
checar(_sts_img[-1] == 429 and _sts_img.count(429) == 2, "mais imagens que o limite por hora: 429", _sts_img)
ws.IMAGENS_POR_HORA = _hora_antes

# --- 6. backup: imagens, status e limpeza ---
_bk9 = tempfile.mkdtemp(prefix="waspfiber_bk9_")
_cid_p = a9._p_cidade("nove", _cid9["id"])
_lix9 = os.path.join(_cid_p, "lixeira")
os.makedirs(_lix9, exist_ok=True)
_velho_n = "cto-velha-20200101-120000-abc123.wasp.json"
_novo_n = "cto-nova-%s-abc123.wasp.json" % time.strftime("%Y%m%d-%H%M%S")
for _n in (_velho_n, _novo_n):
    open(os.path.join(_lix9, _n), "w").write("{}")
_hist9 = os.path.join(_cid_p, "historico", "x")
os.makedirs(_hist9, exist_ok=True)
open(os.path.join(_hist9, "20200101-120000-abc123.wasp.json"), "w").write("{}")
_lix_emp = os.path.join(a9._p_empresa("nove"), "lixeira", "cidade-20200101-120000-abc123")
os.makedirs(_lix_emp)
_st_bk = ws.rodar_backup(dados9, _bk9)
_img_bk = os.path.join(_bk9, "imagens", "nove")
_status = ws._ler_json(os.path.join(_bk9, "ultimo-status.json"))
checar(_st_bk["ok"] and _status["ok"] and _status["ultimo_ok_em"] and os.path.isfile(_status["arquivo"]),
       "backup grava ultimo-status.json com o resultado", _status)
checar(os.path.isdir(_img_bk) and nuvem.id_da_imagem(_img_a) in os.listdir(_img_bk),
       "backup das imagens: copia em backups/imagens/<empresa>/")
checar(ws.rodar_backup(dados9, _bk9)["imagens_copiadas"] == 0, "imagens ja copiadas nao sao copiadas de novo")
checar(not os.path.exists(os.path.join(_lix9, _velho_n)) and os.path.exists(os.path.join(_lix9, _novo_n))
       and not os.listdir(_hist9) and not os.path.exists(_lix_emp) and os.path.isfile(_p_d),
       "lixeira e historico com mais de 180 dias saem; o recente e os dados em uso ficam")
try:
    ws.rodar_backup(os.path.join(dados9, "nao-existe"), _bk9)
    _falhou = False
except Exception:
    _falhou = True
_status = ws._ler_json(os.path.join(_bk9, "ultimo-status.json"))
checar(_falhou and _status["ok"] is False and _status.get("erro") and _status["ultimo_ok_em"],
       "backup que falha fica visivel no ultimo-status.json (com a data do ultimo que deu certo)", _status)

# --- 8. so no localhost ---
_svc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "servidor", "waspfiber.service"),
            encoding="utf-8").read()
checar("--endereco 127.0.0.1" in _svc, "waspfiber.service escuta so no 127.0.0.1 (o Funnel chega por la)")

# --- 4. conexao parada e limite de conexoes ---
srv9.RequestHandlerClass.timeout = 1
_sk = _so.create_connection(("127.0.0.1", srv9.server_address[1]), timeout=10)
_sk.sendall(b"GET /api/saude HTTP/1.1\r\n")      # e para no meio (slowloris)
_t0 = time.time()
try:
    _fim = _sk.recv(100)
except OSError:
    _fim = b""
checar(time.time() - _t0 < 5 and b"200" not in _fim, "conexao parada e fechada pelo servidor (timeout)",
       round(time.time() - _t0, 2))
_sk.close()
srv9.RequestHandlerClass.timeout = 5
srv9._vagas = threading.BoundedSemaphore(2)
_presos = []
for _ in range(2):
    _presos.append(_so.create_connection(("127.0.0.1", srv9.server_address[1]), timeout=10))
    time.sleep(0.2)
_sk = _so.create_connection(("127.0.0.1", srv9.server_address[1]), timeout=5)
_resp = b""             # o 503 vem logo ao conectar (sem nem ler o pedido)
try:
    while True:
        _b = _sk.recv(4096)
        if not _b:
            break
        _resp += _b
except OSError:
    pass
_sk.close()
checar(b" 503 " in _resp.split(b"\r\n")[0] and b"ocupado" in _resp, "conexoes demais: 503 na hora",
       _resp[:40])
for _p in _presos:
    _p.close()
time.sleep(0.3)
checar(nuvem.Conexao(url9).saude()["versao"] == ws.VERSAO_SERVIDOR, "liberou as vagas: atende de novo")
srv9.shutdown()

print()
if FALHAS:
    print("!! %d FALHA(S): %s" % (len(FALHAS), "; ".join(FALHAS)))
    raise SystemExit(1)
print("TODOS OS TESTES DO SERVIDOR PASSARAM")
