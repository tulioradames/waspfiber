// W1.1: testes da fila de envio (salvar sem conexao) com a tela do editor de verdade.
import { montar } from "../telas/editor.mjs";
import * as fila from "../fila.mjs";
import * as recuperacao from "../telas/editor/recuperacao.mjs";
import { ErroServidor } from "../api.mjs";

export async function rodar({ checar, nucleo, api, dados }) {
  const cid = dados.cidade;
  const did = dados.diagramas["CTO-02"];
  const K = await nucleo.chamar("ed_constantes");
  const caixa = document.createElement("div");
  caixa.style.cssText = "position:fixed;left:0;top:0;width:1300px;height:800px;display:flex;flex-direction:column;z-index:-1";
  document.body.append(caixa);
  const ctx = { api, nucleo, VERSAO_WEB: "W1.1", ir() {}, eu: api.info, ehGestor: () => true, sair() {},
    erro: (x, t) => { throw new Error(t + ": " + x.message); }, cidade: async () => ({ id: cid, titulo: "Campina Grande - PB" }) };
  const abrir = () => montar(caixa, ctx, { tela: "editor", cid, did });
  const novo = (tela, nome) => tela._teste.acao("ed_novo_equipamento", { nome, tipo: K.tipo_acomodador, qtd: 0 });
  const noServidor = async (id = did) => JSON.stringify((await api.abrir(cid, id)).conteudo);
  // "derruba" o servidor so pra esta API (os metodos da instancia escondem os da classe)
  const cair = () => { api._fetch = async () => { throw new ErroServidor("Sem conexão", 0); }; };
  const voltar = () => { delete api._fetch; };

  for (const i of await fila.itens(api)) await fila.tirar(api, i.cid, i.did);
  let tela = await abrir();
  await novo(tela, "SemRede1");
  cair();
  checar(await tela._teste.salvar(), "fila: salvar sem conexão guarda no navegador");
  checar(!tela.alterado() && (await fila.itens(api)).length === 1, "fila: o diagrama conta como salvo e fica aguardando envio");
  checar(!(await recuperacao.ler([api.info.empresa || "", api.info.usuario || "", cid, did].join("|"))), "fila: não fica cópia de recuperação sobrando");
  checar((await fila.enviar(api)).semServidor && (await fila.itens(api)).length === 1, "fila: sem servidor, continua guardado");
  tela.desmontar();
  caixa.replaceChildren();
  tela = await abrir();
  checar(tela._teste.est.eqs.some((q) => q.nome === "SemRede1") && !tela.alterado(), "fila: sem conexão, reabre o que está guardado");
  await novo(tela, "SemRede2");
  await tela._teste.salvar();
  checar((await fila.itens(api)).length === 1, "fila: salvar de novo troca o guardado, não duplica");

  const info = api.info;
  api.info = Object.assign({}, info, { usuario: "outra@testeweb.com.br" });
  checar(!(await fila.itens(api)).length, "fila: outra conta no mesmo navegador não vê nem envia");
  api.info = info;

  voltar();
  let r = await fila.enviar(api);
  const la = await noServidor();
  checar(r.enviados.length === 1 && la.includes("SemRede1") && la.includes("SemRede2") && !(await fila.itens(api)).length,
    "fila: a conexão volta e sobe sozinho", r);
  await novo(tela, "DepoisDoEnvio");
  checar(await tela._teste.salvar() && (await noServidor()).includes("DepoisDoEnvio"),
    "fila: o editor aberto continua salvando, sem conflito com ele mesmo");

  // a resposta se perdeu, mas o servidor gravou: nao vira copia
  await novo(tela, "RespostaPerdida");
  api._fetch = async (...a) => { await Object.getPrototypeOf(api)._fetch.apply(api, a); throw new ErroServidor("Demorou", 0); };
  await tela._teste.salvar();
  voltar();
  r = await fila.enviar(api);
  checar(r.enviados.length === 1 && !r.copias.length, "fila: se só a resposta se perdeu, não cria cópia", r);

  // alguem salvou no meio: vira copia e o do outro fica
  await novo(tela, "MeuSemRede");
  cair();
  await tela._teste.salvar();
  voltar();
  const outro = await api.abrir(cid, did);
  outro.conteudo.local.endereco = "Mudado por outra pessoa";
  await api.salvar(cid, did, outro.conteudo, outro.versao);
  r = await fila.enviar(api);
  const copia = (await api.diagramas(cid)).find((i) => i.titulo === r.copias[0]);
  checar(copia && (await noServidor(copia.id)).includes("MeuSemRede") && (await noServidor()).includes("Mudado por outra pessoa")
    && !(await noServidor()).includes("MeuSemRede"), "fila: se alguém salvou antes, o seu vira cópia e nada se perde", r);
  if (copia) await api.excluirDiagrama(cid, copia.id);

  // recusado pelo servidor: fica guardado, com o motivo, e nao segura os outros
  const bom = await api.abrir(cid, did);
  await fila.guardar(api, { cid: "cidade-que-nao-existe", did: "x", conteudo: bom.conteudo, versaoBase: "v", titulo: "Ruim", cidade: "?" });
  await fila.guardar(api, { cid, did, conteudo: bom.conteudo, versaoBase: bom.versao, titulo: "Bom", cidade: "CG" });
  r = await fila.enviar(api);
  const sobra = await fila.itens(api);
  checar(r.enviados.join() === "Bom" && r.erros.length === 1 && sobra.length === 1 && sobra[0].erro,
    "fila: item recusado fica guardado e não segura os outros", { r, erro: sobra[0] && sobra[0].erro });
  await fila.tirar(api, "cidade-que-nao-existe", "x");

  tela.desmontar();
  caixa.remove();
}
