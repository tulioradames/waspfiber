// W1.0: testes do editor de diagrama (rodam no teste.html contra o servidor de
// teste). Monta a tela de verdade numa caixa escondida e mexe nela.
import { montar } from "../telas/editor.mjs";
import * as recuperacao from "../telas/editor/recuperacao.mjs";

const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function ate(condicao, ms = 15000) {
  const fim = Date.now() + ms;
  while (Date.now() < fim) {
    try { const r = condicao(); if (r) return r; } catch { /* ainda nao */ }
    await esperar(40);
  }
  return null;
}
/** clica no botao de texto `texto` do dialogo de cima, quando ele aparecer */
async function responder(texto, ms = 8000) {
  const b = await ate(() => [...document.querySelectorAll(".veu:last-child .dialogo button")]
    .find((x) => x.textContent.trim() === texto), ms);
  if (b) b.click();
  return !!b;
}

export async function rodar({ checar, nucleo, api, dados }) {
  const cid = dados.cidade;
  const pop = dados.diagramas["POP Centro"];

  // ------------------------------------------------ nucleo (ponte_editor) direto
  const K = await nucleo.chamar("ed_constantes");
  checar(K.todos_tipos && K.todos_tipos.includes("OLT") && K.max_composta > 1, "editor: constantes do núcleo", K.todos_tipos);
  const original = await api.abrir(cid, pop);
  let e = await nucleo.chamar("ed_abrir", { conteudo: original.conteudo, did: pop });
  checar(e.eqs.length === 7 && e.cena && Object.keys(e.cena.portas).length > 100 && !e.alterado,
    "editor: abre o POP de exemplo (7 equipamentos, cena com portas)", { eqs: e.eqs.length, resumo: e.resumo });
  e = await nucleo.chamar("ed_novo_equipamento", { nome: "CEO Teste", tipo: K.tipo_acomodador, qtd: 0 });
  checar(e.alterado && e.desfazer && e.eqs.some((q) => q.nome === "CEO Teste"), "editor: novo equipamento marca alterado e dá desfazer");
  e = await nucleo.chamar("ed_desfazer");
  checar(!e.alterado && !e.eqs.some((q) => q.nome === "CEO Teste") && e.refazer, "editor: desfazer volta ao salvo");
  e = await nucleo.chamar("ed_refazer");
  checar(e.eqs.some((q) => q.nome === "CEO Teste"), "editor: refazer");
  let falhou = null;
  try { await nucleo.chamar("ed_remover_equipamento", { eq_id: "nao-existe" }); } catch (x) { falhou = x; }
  checar(falhou && /n[ãa]o/i.test(falhou.message) || falhou, "editor: erro de regra volta como exceção", falhou && falhou.message);
  const achados = await nucleo.chamar("ed_buscar", { termo: "cliente a" });
  checar(achados.length && achados[0].chave, "editor: busca acha o Cliente A", achados[0]);
  const rast = await nucleo.chamar("ed_rastrear", { porta: achados[0].chave, potencia: "5" });
  checar(rast.pontas && rast.pontas.length >= 1 && rast.arvore, "editor: rastreia a partir do cliente", rast.texto);
  for (const formato of ["svg", "pdf", "relatorio", "csv_portas", "json"]) {
    const x = await nucleo.chamar("ed_exportar", { formato, claro: formato === "pdf" });
    const ini = atob(x.b64.slice(0, 12));
    const ok = formato === "pdf" || formato === "relatorio" ? ini.startsWith("%PDF") : x.b64.length > 100;
    checar(ok && x.nome, "editor: exporta " + formato, { nome: x.nome, ini });
  }
  const coord = await nucleo.chamar("ed_ler_coordenada", { texto: "-7.2307, -35.8811" });
  checar(coord && Math.abs(coord.lat + 7.2307) < 1e-6, "editor: lê coordenada", coord);

  // achados da revisao de 28/12
  let trocado = null;
  try { await nucleo.chamar("ed_conteudo", { did: "outro" }); } catch (x) { trocado = x; }
  checar(trocado, "editor: o núcleo não entrega o conteúdo se a tela é de outro diagrama");
  e = await nucleo.chamar("ed_desfazer");
  const eq0 = e.eqs[0];
  await nucleo.chamar("ed_editar_equipamento", { eq_id: eq0.id, nome: eq0.nome });
  e = await nucleo.chamar("ed_estado");
  checar(e.refazer, "editor: ação sem efeito não apaga o refazer");
  let idRuim = null;
  try { await nucleo.chamar("ed_editar_equipamento", { eq_id: eq0.id, novo_id: "a|b" }); } catch (x) { idRuim = x; }
  checar(idRuim && idRuim.message.includes("ID"), "editor: ID com | é recusado", idRuim && idRuim.message);
  let naoDiagrama = null;
  try { await nucleo.chamar("importar_rede", { texto: '{"foo":1}' }); } catch (x) { naoDiagrama = x; }
  checar(naoDiagrama, "importar: JSON que não é diagrama é recusado");

  // ------------------------------------------------ a tela de verdade
  const caixa = document.createElement("div");
  caixa.style.cssText = "position:fixed;left:0;top:0;width:1300px;height:800px;display:flex;flex-direction:column;z-index:-1";
  document.body.append(caixa);
  const idas = [];
  const ctx = { api, nucleo, VERSAO_WEB: "W1.0", ir: (h) => idas.push(h), eu: api.info, ehGestor: () => true,
    sair() {}, erro: (x, t) => { throw new Error(t + ": " + x.message); },
    cidade: async () => ({ id: cid, titulo: "Campina Grande - PB" }) };
  const chave = [api.info.empresa || "", api.info.usuario || "", cid, pop].join("|");
  await recuperacao.apagar(chave);
  let tela = await montar(caixa, ctx, { tela: "editor", cid, did: pop });
  const T = tela._teste;
  checar(caixa.querySelectorAll(".ed-cartao").length === 7, "tela: lista os 7 equipamentos");
  checar(caixa.querySelectorAll("[data-p]").length > 100, "tela: desenha as portas (SVG)", caixa.querySelectorAll("[data-p]").length);
  checar(caixa.querySelector(".ed-caminho").textContent.includes("POP Centro"), "tela: título com cidade e nome");

  // fusao por clique em duas portas livres do mesmo DIO (traseira 13 -> frente 13)
  const det = await nucleo.chamar("ed_detalhe", { eq_id: T.est.eqs.find((q) => q.nome === "DIO-Centro-01").id });
  const livres = det.modulos.map((m) => m.portas.find((p) => !p.usadas && Number(p.texto.replace(/\D/g, "")) > 12)).filter(Boolean);
  const [pa, pb] = livres;
  const nFus = Object.keys(T.est.cena.fusoes).length;
  await T.cliquePorta(pa.k, false);
  checar(T.est.sel === pa.k && !caixa.querySelector(".ed-dica").hidden, "tela: 1º clique escolhe a porta e mostra a dica", T.est.dica);
  const clique2 = T.cliquePorta(pb.k, false);
  checar(await ate(() => document.querySelector(".veu .dialogo")), "tela: 2º clique pede o rótulo");
  const campo = document.querySelector(".veu:last-child .dialogo input");
  if (campo) campo.value = "TESTE";
  await responder("OK") || await responder("Confirmar");
  await clique2;
  checar(Object.keys(T.est.cena.fusoes).length === nFus + 1 && T.est.alterado, "tela: cria a fusão", Object.keys(T.est.cena.fusoes).length);
  checar(!caixa.querySelector(".ed-alterado").hidden, "tela: mostra o ponto de alterado");

  // copia de recuperacao no navegador
  let g = null;
  for (let i = 0; i < 60 && !g; i++) { await esperar(100); g = await recuperacao.ler(chave); }
  checar(g && g.conteudo && JSON.stringify(g.conteudo).includes("TESTE"), "tela: guarda cópia de recuperação (IndexedDB)",
    { g: !!g, alterado: T.est.alterado, veus: [...document.querySelectorAll(".veu h2")].map((h) => h.textContent) });

  // salvar
  checar(await T.salvar(), "tela: salva no servidor");
  const depois = await api.abrir(cid, pop);
  checar(JSON.stringify(depois.conteudo).includes("TESTE") && !T.est.alterado, "tela: o servidor tem a fusão nova");
  checar(!(await recuperacao.ler(chave)), "tela: apaga a cópia de recuperação depois de salvar");

  // conflito: outra pessoa salva no meio
  const deOutro = JSON.parse(JSON.stringify(depois.conteudo));
  deOutro.local = Object.assign({}, deOutro.local, { endereco: "Mudado por outra pessoa" });
  await api.salvar(cid, pop, deOutro, depois.versao);
  await T.acao("ed_novo_equipamento", { nome: "Conflito", tipo: K.tipo_acomodador, qtd: 0 });
  const s409 = T.salvar();
  checar(await ate(() => document.querySelector(".veu .dialogo h2") &&
    document.querySelector(".veu .dialogo h2").textContent.includes("Outra pessoa")), "tela: 409 pergunta o que fazer",
    { veus: [...document.querySelectorAll(".veu h2")].map((h) => h.textContent), status: caixa.querySelector(".status").textContent });
  await responder("Salvar a minha por cima");
  const r409 = await s409;
  checar(r409 && !T.est.alterado, "tela: salva por cima (forçar)", { r409, alterado: T.est.alterado,
    veus: [...document.querySelectorAll(".veu h2")].map((h) => h.textContent + ": " + h.closest(".dialogo").textContent.slice(0, 200)) });
  checar(JSON.stringify((await api.abrir(cid, pop)).conteudo).includes("Conflito"), "tela: servidor tem a versão forçada");

  // saiu enquanto carregava: a tela velha nao troca o diagrama do nucleo nem deixa atalho
  const cx2 = document.createElement("div");
  document.body.append(cx2);
  const velha = await montar(cx2, Object.assign({}, ctx, { rotaAtiva: () => false }), { tela: "editor", cid, did: dados.diagramas["CEO-01"] });
  checar(!velha._teste && (await nucleo.chamar("ed_conteudo", { did: pop })), "tela: montagem abandonada não troca o diagrama aberto");
  cx2.remove();
  // Salvar antes de carregar nao faz nada
  const cx3 = document.createElement("div");
  document.body.append(cx3);
  const abrindo = montar(cx3, ctx, { tela: "editor", cid, did: pop });
  checar(cx3.querySelector(".topo .bt.primario").disabled, "tela: Salvar só liga depois de carregar");
  (await abrindo).desmontar();
  cx3.remove();
  // o nucleo so tem um diagrama aberto: remonta a tela dos testes
  tela.desmontar();
  caixa.replaceChildren();
  tela = await montar(caixa, ctx, { tela: "editor", cid, did: pop });

  // ligacao de cabo: os dois locais ou nenhum
  const { salvarOsDois } = await import("../enlace.mjs");
  const erroDe = (status) => Object.assign(new Error("falha " + status), { status, semConexao: status === 0 });
  const doc = (enlace, extra = {}) => Object.assign({ equipamentos: [{ id: "c1", enlace }] }, extra);
  const LIGADO = { diagrama: "A", cabo: "ca" };
  // servidor de mentira: falhas = {"did:n": status} na n-esima gravacao do diagrama
  function cenario(falhas = {}, aoSalvar = null) {
    const banco = { A: { conteudo: { a: 0 }, versao: "a0" }, B: { conteudo: doc(null), versao: "b0" } };
    const vezes = { A: 0, B: 0 };
    const guardados = {};
    const f = { guardar: async (_, x) => { guardados[x.did] = x; }, tirar: async (_a, _c, d) => { delete guardados[d]; } };
    const p = {
      abrir: async (_c, d) => { if (falhas["abrir" + d]) throw erroDe(falhas["abrir" + d] - 1); return JSON.parse(JSON.stringify(banco[d])); },
      salvar: async (_c, d, conteudo, base) => {
        const n = ++vezes[d];
        if (aoSalvar) aoSalvar(banco, d, n);
        const status = falhas[d + ":" + n];
        if (status !== undefined && status !== "perdida") throw erroDe(status);
        if (base !== banco[d].versao) throw erroDe(409);
        banco[d] = { conteudo: JSON.parse(JSON.stringify(conteudo)), versao: d.toLowerCase() + n };
        if (status === "perdida") throw erroDe(0);
        return { versao: banco[d].versao };
      } };
    const rodar = () => salvarOsDois(p, f, "x", { did: "B", titulo: "B", cabo: "c1", antes: doc(null), novo: doc(LIGADO), versao: "b0" },
      { did: "A", titulo: "A", conteudo: { a: 1 }, versao: "a0" }).then((r) => ({ r }), (e) => ({ e }));
    return { banco, guardados, rodar, la: () => banco.B.conteudo.equipamentos[0].enlace };
  }
  let cn = cenario();
  let rs = await cn.rodar();
  checar(rs.r && rs.r.versao === "a1" && !rs.r.naFila && cn.la(), "ligação: grava os dois locais", rs);
  cn = cenario({ "A:1": 409 });
  rs = await cn.rodar();
  checar(rs.e && rs.e.desfeito === true && cn.la() === null && cn.banco.A.conteudo.a === 0, "ligação: o segundo falhou, o primeiro volta ao que era");
  cn = cenario({ "A:1": 500 }, (b, d, n) => { if (d === "B" && n === 2) b.B = { conteudo: doc(LIGADO, { novidade: 1 }), versao: "bx" }; });
  rs = await cn.rodar();
  checar(rs.e && rs.e.desfeito === true && cn.la() === null && cn.banco.B.conteudo.novidade === 1,
    "ligação: ao desfazer, mantém o que outra pessoa salvou no meio", cn.banco.B);
  cn = cenario({ "A:1": 500, "B:2": 500 });
  rs = await cn.rodar();
  checar(rs.e && rs.e.desfeito === false, "ligação: avisa se não conseguiu desfazer");
  cn = cenario({ "A:1": "perdida" });
  rs = await cn.rodar();
  checar(rs.r && rs.r.naFila && cn.guardados.A && cn.la(), "ligação: sem conexão no segundo, termina pela fila");
  cn = cenario({ "B:1": "perdida" });
  rs = await cn.rodar();
  checar(rs.r && !rs.r.naFila && cn.la() && cn.banco.A.conteudo.a === 1, "ligação: resposta perdida no primeiro, continua");
  cn = cenario({ "B:1": 0, "A:1": 0, abrirB: 1 });
  rs = await cn.rodar();
  checar(rs.r && rs.r.naFila && cn.guardados.A && cn.guardados.B, "ligação: sem servidor, os dois vão para a fila");
  cn = cenario({ "B:1": 409 });
  rs = await cn.rodar();
  checar(rs.e && rs.e.desfeito && cn.la() === null && cn.banco.A.conteudo.a === 0, "ligação: o primeiro falhou, nada muda");

  // a mesma coisa na tela, com o servidor de verdade: o outro local recusa
  await tela._teste.salvar();
  await tela._teste.acao("ed_novo_equipamento", { nome: "Cabo da ligacao", tipo: K.tipo_cabo || "Cabo Óptico", qtd: 12 });
  const caboTela = tela._teste.est.eqs.find((q) => q.nome === "Cabo da ligacao");
  await tela._teste.salvar();
  const didLa = dados.diagramas["CEO-01"];
  const antesLa = await api.abrir(cid, didLa);
  const prepLa = await nucleo.chamar("ed_preparar_ligacao", { eq_id: caboTela.id, conteudo_outro: antesLa.conteudo, did_outro: didLa,
    titulo_outro: "CEO-01", cabo_la: null, pontos: [[-7.2, -35.8], [-7.21, -35.81]] });
  const outroLa = { did: didLa, titulo: "CEO-01", cabo: prepLa.enlace.cabo, antes: antesLa.conteudo, novo: prepLa.conteudo_outro, versao: antesLa.versao };
  const salvarReal = api.salvar;
  api.salvar = function (c, d, ...r) { return d === pop ? Promise.reject(erroDe(409)) : salvarReal.call(this, c, d, ...r); };
  const ligando = tela._teste.gravarLigacao("Ligar", caboTela.id, prepLa.enlace, outroLa);
  const avisoLig = await ate(() => document.querySelector(".veu .dialogo"));
  checar(avisoLig && avisoLig.textContent.includes("Nada mudou"), "tela: ligação recusada avisa que nada mudou", avisoLig && avisoLig.textContent);
  document.querySelector(".veu .dialogo-pe [data-primario]").click();
  const ligou = await ligando;
  api.salvar = salvarReal;
  const temLa = async () => (await api.abrir(cid, didLa)).conteudo.equipamentos.some((q) => q.enlace && q.enlace.diagrama === pop && q.enlace.cabo === caboTela.id);
  checar(ligou === false && !(await temLa()) && !tela._teste.est.eqs.find((q) => q.id === caboTela.id).enlace && !tela.alterado(),
    "tela: ligação recusada não fica em nenhum dos dois locais");
  outroLa.versao = (await api.abrir(cid, didLa)).versao;
  checar(await tela._teste.gravarLigacao("Ligar", caboTela.id, prepLa.enlace, outroLa) && await temLa()
    && (await api.abrir(cid, pop)).conteudo.equipamentos.find((q) => q.id === caboTela.id).enlace, "tela: ligação grava nos dois locais");
  await api.salvar(cid, didLa, antesLa.conteudo, (await api.abrir(cid, didLa)).versao);     // devolve pros outros testes

  // sair com alteracao pede confirmacao
  await tela._teste.acao("ed_novo_equipamento", { nome: "Rascunho", tipo: K.tipo_acomodador, qtd: 0 });
  checar(tela.alterado(), "tela: alterado() = true com mudança");
  const sair = tela.podeSair();
  await responder("Cancelar");
  checar((await sair) === false, "tela: cancelar não sai");
  await esperar(1000);  // deixa a copia de recuperacao ser gravada
  tela.desmontar();
  caixa.replaceChildren();

  // reabrir oferece recuperar
  const reabrir = montar(caixa, ctx, { tela: "editor", cid, did: pop });
  checar(await ate(() => document.querySelector(".veu .dialogo h2") &&
    document.querySelector(".veu .dialogo h2").textContent.includes("não salvas")), "tela: reabrir oferece recuperar");
  await responder("Recuperar");
  tela = await reabrir;
  checar(tela._teste.est.alterado && tela._teste.est.eqs.some((q) => q.nome === "Rascunho"), "tela: recupera o rascunho");
  const sair2 = tela.podeSair();
  await responder("Descartar");
  checar(await sair2, "tela: descartar deixa sair");
  checar(!(await recuperacao.ler(chave)), "tela: descartar apaga a cópia");
  tela.desmontar();
  caixa.remove();
  // devolve o POP como era (os outros testes usam)
  const agora = await api.abrir(cid, pop);
  await api.salvar(cid, pop, original.conteudo, agora.versao);
}
