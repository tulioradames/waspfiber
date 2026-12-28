// W1.0: tela inicial - as cidades e os backbones da empresa (abas), criar,
// editar, excluir e (gestor) os tecnicos de cada cidade e os pedidos de acesso.
import { el, icone, botao, botaoIcone, menu, menuDe, dialogo, confirmar, perguntar, avisar,
  limpar, quantos, semAcento, creditos } from "../../ui.mjs";
import { ABAS, categoriaDe, nomeGrupo, textoErro } from "./comum.mjs";
import { lixeiraCidades } from "./lixeira.mjs";
import { botaoUsuario, contarPedidos, dialogoEquipe } from "./equipe.mjs";

const CHAVE_ABA = "waspfiber.inicio.aba";
const cacheMunicipios = {};

export function montarInicio(area, ctx) {
  const api = ctx.api;
  let aba = localStorage.getItem(CHAVE_ABA) in ABAS ? localStorage.getItem(CHAVE_ABA) : "cidade";
  let todas = ctx.cidades || [];
  let nomes = {};                  // login -> nome (pros tecnicos)
  let carregando = true;
  let erro = null;
  let vivo = true;

  // ----- topo -----
  const btEquipe = el("button", { type: "button", class: "bt discreto", hidden: !ctx.ehGestor(),
    onclick: async () => { await dialogoEquipe(ctx); atualizarPedidos(); carregarNomes(); } },
  icone("users", "ic-16"), "Equipe", el("span", { class: "contador", hidden: true }));
  const topo = el("header", { class: "topo" },
    el("a", { class: "marca-topo", href: "#/", title: "WaspFiber " + (ctx.VERSAO_WEB || "") },
      el("img", { src: "/site/icone.png?v=2", width: 30, height: 30, alt: "" }),
      el("span", { class: "marca-nome" }, el("span", {}, "Wasp"), el("span", { class: "acento" }, "Fiber"))),
    el("span", { class: "separador-topo" }),
    el("div", { class: "sub" }, icone("building", "ic-16"), ctx.eu.empresa_nome || ctx.eu.empresa || ""),
    el("div", { class: "espaco" }), btEquipe,
    botaoUsuario(ctx, { aoMudarEquipe: () => { atualizarPedidos(); carregarNomes(); } }));

  // ----- abas, busca, criar -----
  const abas = {};
  const barraAbas = el("div", { class: "abas-inicio", role: "tablist" });
  for (const [chave, a] of Object.entries(ABAS)) {
    abas[chave] = el("button", { type: "button", class: "aba-inicio", role: "tab",
      onclick: () => trocarAba(chave) }, icone(a.icone, "ic-16"), el("span", {}, a.titulo),
    el("span", { class: "qtd" }));
    barraAbas.append(abas[chave]);
  }
  const busca = el("input", { class: "campo busca", type: "search", placeholder: "Procurar…",
    "aria-label": "Procurar", oninput: () => listar() });
  const btNovo = botao("", () => novo(), "primario", "plus");
  const btAtualizar = botaoIcone("rotate-cw", "Atualizar (buscar de novo no servidor)", () => carregar());
  const btLixeira = botaoIcone("trash-2", "Lixeira (cidades e backbones excluídos)", async () => {
    if (await lixeiraCidades(ctx) && vivo) carregar();
  });
  const avisoPedidos = el("div", { class: "faixa-aviso", hidden: true });
  const lista = el("div", { class: "lista-grupos", role: "list" });
  const rodape = el("footer", { class: "status" }, el("span", { class: "msg" }, ""),
    creditos(ctx.VERSAO_WEB));
  const conteudo = el("main", { class: "inicio-corpo" },
    el("div", { class: "inicio-conteudo" },
      el("div", { class: "inicio-cab" }, barraAbas, el("div", { class: "espaco" }),
        el("div", { class: "caixa-busca" }, icone("search", "ic-16"), busca), btLixeira, btAtualizar, btNovo),
      avisoPedidos, lista));
  area.append(topo, conteudo, rodape);
  document.title = "WaspFiber";

  function trocarAba(chave) {
    if (chave === aba) return;
    aba = chave;
    localStorage.setItem(CHAVE_ABA, chave);
    listar();
  }

  function pintarAbas() {
    for (const [chave, b] of Object.entries(abas)) {
      const qtd = todas.filter((c) => categoriaDe(c) === chave).length;
      b.classList.toggle("ativa", chave === aba);
      b.setAttribute("aria-selected", chave === aba ? "true" : "false");
      b.querySelector(".qtd").textContent = qtd ? String(qtd) : "";
    }
    btNovo.lastChild.textContent = ABAS[aba].novo;
  }

  function listar() {
    pintarAbas();
    limpar(lista);
    const msg = rodape.querySelector(".msg");
    if (carregando && !todas.length) {
      lista.append(el("div", { class: "carregando" }, icone("loader-circle", "girando"), "Carregando…"));
      return;
    }
    if (erro && !todas.length) {
      lista.append(el("div", { class: "estado-vazio" }, icone("cloud-off", "ic-24"),
        el("h3", {}, "Sem conexão com o servidor"), el("p", {}, erro + "\nConfira a internet e tente de novo."),
        botao("Tentar de novo", () => carregar(), "primario", "rotate-cw")));
      msg.textContent = "";
      return;
    }
    const doTipo = todas.filter((c) => categoriaDe(c) === aba);
    const termo = semAcento(busca.value.trim());
    const visiveis = termo ? doTipo.filter((c) => semAcento(c.titulo).includes(termo)) : doTipo;
    msg.textContent = quantos(doTipo.length, aba === "backbone" ? "backbone" : "cidade")
      + (termo ? "  ·  " + visiveis.length + " na busca" : "");
    if (!doTipo.length) {
      lista.append(aba === "backbone"
        ? estadoVazio("network", "Nenhum backbone ainda", "O backbone guarda os diagramas da rede que liga as "
          + "cidades (POPs e caixas de emenda do trecho), separados dos diagramas de cada cidade. Tudo fica no "
          + "servidor.", "Novo backbone")
        : estadoVazio("building-2", "Comece cadastrando uma cidade", "Cada cidade guarda os diagramas dos POPs, "
          + "caixas de emenda e CTOs dela. Tudo fica no servidor: a equipe toda vê as mesmas cidades.", "Nova cidade"));
      return;
    }
    if (!visiveis.length) {
      lista.append(el("div", { class: "vazio" }, "Nada encontrado com \"" + busca.value.trim() + "\"."));
      return;
    }
    for (const c of visiveis) lista.append(linha(c));
  }

  function estadoVazio(nomeIcone, titulo, texto, rotulo) {
    return el("div", { class: "estado-vazio" }, el("span", { class: "icone-grande" }, icone(nomeIcone, "ic-24")),
      el("h3", {}, titulo), el("p", {}, texto), botao(rotulo, () => novo(), "primario", "plus"));
  }

  function linha(c) {
    const qtd = c.diagramas || 0;
    const tecnicos = (c.tecnicos || []).map((t) => nomes[t] || t);
    const partes = [quantos(qtd, "item no mapa", "itens no mapa")];
    if (tecnicos.length) partes.push("técnicos: " + tecnicos.join(", "));
    const abrir = () => ctx.ir("#/cidade/" + encodeURIComponent(c.id));
    const mais = botaoIcone("ellipsis", "Ações de " + c.titulo, (ev) => { ev.stopPropagation(); menuDe(mais, acoes(c)); });
    const no = el("div", { class: "linha-grupo", role: "listitem" },
      el("button", { type: "button", class: "linha-grupo-abrir", onclick: abrir, title: "Abrir " + c.titulo,
        oncontextmenu: (ev) => { ev.preventDefault(); menu(ev.clientX, ev.clientY, acoes(c)); } },
      el("span", { class: "icone-grupo" }, icone(ABAS[categoriaDe(c)].icone, "ic-20")),
      el("span", { class: "meio" }, el("span", { class: "nome" }, c.titulo),
        el("span", { class: "sub" }, partes.join("  ·  "))),
      c.uf ? el("span", { class: "pilula" }, c.uf) : null,
      icone("chevron-right", "ic-16 seta")),
      mais);
    return no;
  }

  function acoes(c) {
    const backbone = categoriaDe(c) === "backbone";
    return [
      { texto: "Abrir", icone: "folder-open", acao: () => ctx.ir("#/cidade/" + encodeURIComponent(c.id)) },
      { texto: backbone ? "Renomear backbone…" : "Editar cidade…", icone: "pencil", acao: () => editar(c) },
      ctx.ehGestor() ? { texto: "Técnicos da " + (backbone ? "rota" : "cidade") + "…", icone: "users",
        acao: () => editarTecnicos(c) } : null,
      "-",
      { texto: "Excluir…", icone: "trash-2", perigo: true, acao: () => excluir(c) },
    ];
  }

  // ----- dados -----
  async function carregar() {
    carregando = true;
    erro = null;
    if (!todas.length) listar();
    try {
      todas = await api.cidades();
      ctx.cidades = todas;
    } catch (e) {
      erro = textoErro(e);
      if (todas.length) avisar(erro, "erro");
    } finally {
      carregando = false;
    }
    if (vivo) listar();
  }

  async function carregarNomes() {
    try {
      const us = await api.usuarios();
      nomes = Object.fromEntries(us.map((u) => [u.login, u.nome || u.login]));
      if (vivo) listar();
      return us;
    } catch { return []; }
  }

  async function atualizarPedidos() {
    const n = await contarPedidos(ctx);
    if (!vivo) return;
    const cont = btEquipe.querySelector(".contador");
    cont.hidden = !n;
    cont.textContent = String(n);
    avisoPedidos.hidden = !n;
    limpar(avisoPedidos);
    if (n) {
      avisoPedidos.append(icone("circle-alert", "ic-16"),
        el("span", {}, n === 1 ? "1 pedido de acesso aguardando liberação." : n + " pedidos de acesso aguardando liberação."),
        botao("Ver pedidos", async () => { await dialogoEquipe(ctx); atualizarPedidos(); carregarNomes(); }, "pequeno"));
    }
  }

  // ----- criar / editar / excluir -----
  async function novo() {
    if (aba === "backbone") {
      const nome = await perguntar("Novo backbone", "Nome do backbone:", "",
        { obrigatorio: true, dica: "Ex.: Backbone Campina Grande - João Pessoa" });
      if (!nome || !nome.trim()) return;
      try {
        const g = await api.criarCidade(nome.trim(), "", null, "backbone");
        avisar("Backbone " + g.titulo + " criado.", "ok");
        await carregar();
        ctx.ir("#/cidade/" + encodeURIComponent(g.id));
      } catch (e) { ctx.erro(e, "Novo backbone"); }
      return;
    }
    const r = await dialogoCidade(ctx, null);
    if (!r) return;
    try {
      const c = await api.criarCidade(r.nome, r.uf, r.tecnicos);
      avisar("Cidade " + c.titulo + " criada.", "ok");
      await carregar();
      ctx.ir("#/cidade/" + encodeURIComponent(c.id));
    } catch (e) { ctx.erro(e, "Nova cidade"); }
  }

  async function editar(c) {
    if (categoriaDe(c) === "backbone") {
      const nome = await perguntar("Renomear backbone", "Novo nome do backbone:", c.nome || c.titulo,
        { obrigatorio: true });
      if (!nome || !nome.trim() || nome.trim() === c.nome) return;
      try {
        await api.renomearCidade(c.id, nome.trim(), "");
        avisar("Backbone renomeado.", "ok");
        carregar();
      } catch (e) { ctx.erro(e, "Renomear backbone"); }
      return;
    }
    const r = await dialogoCidade(ctx, c);
    if (!r || (r.nome === c.nome && r.uf === c.uf)) return;
    try {
      await api.renomearCidade(c.id, r.nome, r.uf);
      avisar("Cidade alterada.", "ok");
      carregar();
    } catch (e) { ctx.erro(e, "Editar cidade"); }
  }

  async function excluir(c) {
    const qtd = c.diagramas || 0;
    const nome = nomeGrupo(c);
    const ele = nome.startsWith("o ");
    const texto = "Excluir " + nome + " " + c.titulo
      + (qtd ? " e " + (qtd === 1 ? "o 1 item" : "os " + qtd + " itens") + " do mapa " + (ele ? "dele" : "dela") : "")
      + "?\n\n" + (ele ? "Ele" : "Ela") + " sai da lista de todo mundo da empresa e vai pra lixeira do servidor "
      + "(dá pra restaurar pela Lixeira, na tela inicial).";
    if (!(await confirmar("Excluir", texto, { sim: "Excluir", perigo: true }))) return;
    try {
      await api.excluirCidade(c.id);
      avisar((ele ? "Backbone " : "Cidade ") + c.titulo + " foi pra lixeira.", "ok");
      carregar();
    } catch (e) { ctx.erro(e, "Excluir"); }
  }

  async function editarTecnicos(c) {
    const usuarios = await carregarNomes();
    if (!usuarios.length) { avisar("Não consegui buscar a equipe.", "erro"); return; }
    const marcados = new Set(c.tecnicos || []);
    const caixas = usuarios.map((u) => {
      const id = "t_" + Math.random().toString(36).slice(2, 8);
      const cx = el("input", { type: "checkbox", id, value: u.login, checked: marcados.has(u.login) });
      return { cx, no: el("label", { class: "linha-check", for: id }, cx,
        el("span", {}, u.nome || u.login, el("span", { class: "ajuda" }, "  " + u.login))) };
    });
    const r = await dialogo({ titulo: "Técnicos - " + c.titulo,
      corpo: el("div", {}, el("p", {}, "Quem vai documentar " + (categoriaDe(c) === "backbone" ? "este backbone" : "esta cidade")
        + ": o celular dessas pessoas baixa sozinho a cidade e o mapa dela e avisa com uma notificação."),
      el("div", { class: "lista-checks" }, caixas.map((x) => x.no))),
      botoes: [{ texto: "Cancelar", valor: null }, { texto: "Salvar", valor: "ok", primario: true }] });
    if (r !== "ok") return;
    const escolhidos = caixas.filter((x) => x.cx.checked).map((x) => x.cx.value);
    try {
      await api.definirTecnicos(c.id, escolhidos);
      avisar("Técnicos salvos.", "ok");
      carregar();
    } catch (e) { ctx.erro(e, "Técnicos"); }
  }

  // atalho: / procura
  function teclas(ev) {
    if (ev.key === "/" && document.activeElement === document.body) { ev.preventDefault(); busca.focus(); }
  }
  document.addEventListener("keydown", teclas);

  listar();
  carregar();
  carregarNomes();
  atualizarPedidos();

  return {
    desmontar() { vivo = false; document.removeEventListener("keydown", teclas); },
    atualizar: carregar,
  };
}

/** Nova cidade / editar: 1. estado, 2. cidade da lista de municipios dele (+ tecnicos, gestor) */
export async function dialogoCidade(ctx, c) {
  const api = ctx.api;
  let ufs = null;
  try { ufs = await api.ufs(); } catch { ufs = null; }
  const selUf = el("select", { class: "campo" }, el("option", { value: "" }, "Escolha…"));
  for (const uf of ufs || []) selUf.append(el("option", { value: uf }, uf));
  if (c && c.uf && !(ufs || []).includes(c.uf)) selUf.append(el("option", { value: c.uf }, c.uf));
  selUf.value = (c && c.uf) || "";
  const nome = el("input", { class: "campo", value: (c && c.nome) || "", placeholder: "Digite para procurar",
    autocomplete: "off", spellcheck: "false" });
  const listaMun = el("div", { class: "lista-municipios", role: "listbox" });
  const dica = el("div", { class: "ajuda" });
  const erroForm = el("div", { class: "erro-form", role: "alert" });
  let municipios = [];
  let usuarios = [];
  const checks = el("div", { class: "lista-checks" });
  const caixasTec = [];
  const blocoTec = !c && ctx.ehGestor() ? el("div", { class: "linha-campo" },
    el("span", { class: "rotulo" }, "Técnicos da cidade (opcional)"), checks,
    el("div", { class: "ajuda" }, "O celular deles baixa a cidade e o mapa sozinho.")) : null;
  if (blocoTec) {
    api.usuarios().catch(() => []).then((us) => {
      usuarios = us;
      for (const u of usuarios) {
        const id = "tn_" + Math.random().toString(36).slice(2, 8);
        const cx = el("input", { type: "checkbox", id, value: u.login });
        caixasTec.push(cx);
        checks.append(el("label", { class: "linha-check", for: id }, cx, u.nome || u.login));
      }
      if (!usuarios.length) checks.append(el("div", { class: "ajuda" }, "Ninguém na equipe ainda."));
    });
  }
  function chave(s) { return semAcento(String(s || "").trim()); }
  function achar(n) { return municipios.find((m) => chave(m.nome) === chave(n)) || null; }
  function filtrar() {
    const termo = chave(nome.value);
    const vis = municipios.filter((m) => chave(m.nome).includes(termo)).slice(0, 300);
    limpar(listaMun);
    for (const m of vis) {
      const b = el("button", { type: "button", class: "item-mun" + (chave(m.nome) === termo ? " sel" : ""),
        role: "option", onclick: () => { nome.value = m.nome; filtrar(); nome.focus(); },
        ondblclick: () => { nome.value = m.nome; fim.confirmar(); } }, m.nome);
      listaMun.append(b);
    }
    listaMun.hidden = !municipios.length;
    const sel = listaMun.querySelector(".sel");
    if (sel) sel.scrollIntoView({ block: "nearest" });
  }
  async function carregarUf(manter) {
    const uf = selUf.value;
    municipios = [];
    if (uf) {
      dica.textContent = "Carregando as cidades de " + uf + "…";
      try {
        municipios = cacheMunicipios[uf] || (cacheMunicipios[uf] = await api.municipios(uf));
      } catch { municipios = []; }
    }
    dica.textContent = !uf ? "Escolha o estado: aparecem as cidades dele."
      : municipios.length ? municipios.length + " cidades. Digite para procurar e escolha na lista."
        : "Sem a lista de cidades deste estado: digite o nome.";
    if (!manter) nome.value = "";
    filtrar();
  }
  selUf.addEventListener("change", () => { carregarUf(false); nome.focus(); });
  nome.addEventListener("input", filtrar);
  nome.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      const itens = [...listaMun.children];
      const i = itens.findIndex((b) => b.classList.contains("sel"));
      const prox = itens[Math.min(itens.length - 1, i + 1)];
      if (prox) { nome.value = prox.textContent; filtrar(); }
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault();
      const itens = [...listaMun.children];
      const i = itens.findIndex((b) => b.classList.contains("sel"));
      const ant = itens[Math.max(0, i - 1)];
      if (ant) { nome.value = ant.textContent; filtrar(); }
    }
  });
  const corpo = el("div", { class: "dialogo-cidade" },
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "1. Estado"), selUf),
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "2. Cidade"), nome, listaMun, dica),
    blocoTec, erroForm);
  const fim = {};
  const promessa = dialogo({ titulo: c ? "Editar cidade" : "Nova cidade", corpo,
    botoes: [{ texto: "Cancelar", valor: null }, { texto: c ? "Salvar" : "Criar cidade", valor: "ok", primario: true }],
    foco: c ? "input" : "select",
    antesDeFechar: () => {
      erroForm.textContent = "";
      if (!selUf.value) { erroForm.textContent = "Escolha primeiro o estado."; selUf.focus(); return false; }
      if (!nome.value.trim()) { erroForm.textContent = "Escolha a cidade na lista."; nome.focus(); return false; }
      if (municipios.length && !achar(nome.value)) {
        erroForm.textContent = nome.value.trim() + " não está na lista de cidades de " + selUf.value
          + ". Escolha uma cidade da lista.";
        nome.focus();
        return false;
      }
      return true;
    } });
  fim.confirmar = () => corpo.closest(".dialogo")?.querySelector("[data-primario]")?.click();
  if (selUf.value) carregarUf(true); else { dica.textContent = "Escolha o estado: aparecem as cidades dele."; listaMun.hidden = true; }
  const r = await promessa;
  if (r !== "ok") return null;
  const m = achar(nome.value);
  return { nome: m ? m.nome : nome.value.trim(), uf: selUf.value,
    tecnicos: caixasTec.filter((x) => x.checked).map((x) => x.value) };
}
