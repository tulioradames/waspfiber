// W1.0: editor de diagrama de fusao - o mesmo editor do programa de Windows.
//
// A rede aberta mora no nucleo Python (Worker com Pyodide, web/py/ponte_editor.py):
// cada acao vai pra la, que aplica as mesmas regras do Windows e devolve o
// estado (cena pronta pra desenhar, lista de equipamentos, desfazer...).
// Esta tela so desenha, conversa com o servidor (abrir, salvar, cabos entre
// locais) e guarda uma copia de recuperacao no navegador (IndexedDB).

import { el, limpar, icone, botaoIcone, botao, avisar, dialogo, mensagem, confirmar, perguntar,
  menu, menuDe, fecharMenu, dialogoAberto, baixar, base64ParaBytes, quantos, quando, semAcento, creditos } from "../ui.mjs";
import { Desenho } from "./editor/desenho.mjs";
import * as D from "./editor/dialogos.mjs";
import { tracarRota } from "./editor/mapa-editor.mjs";
import * as recuperacao from "./editor/recuperacao.mjs";
import * as fila from "../fila.mjs";
import { salvarOsDois } from "../enlace.mjs";

const PALETA_INICIAL = ["Novo equipamento", "Rastrear caminho da fibra", "Pendências e capacidade",
  "Exportar diagrama", "Salvar"];

export async function montar(raiz, ctx, rota) {
  const { api, nucleo } = ctx;
  const cid = rota.cid;
  let did = rota.did;
  let versao = null;
  let cidade = null;
  let K = null;               // constantes do nucleo (tipos, splitters...)
  let est = null;             // ultimo estado do nucleo
  let selEq = null;           // equipamento escolhido na lateral
  let selArvore = null;       // {tipo: "modulo"|"porta", eq, mod, k}
  let desmontado = false;
  let ocupado = false;        // salvando
  let carregado = false;      // antes disso o nucleo ainda tem outro diagrama (ou nenhum)
  let relogioRecuperacao = null;

  // ------------------------------------------------------------ layout
  const lblCaminho = el("div", { class: "titulo ed-caminho" });
  const lblAlterado = el("span", { class: "ed-alterado", title: "Alterações não salvas (Ctrl+S)" });
  const btLocal = el("button", { class: "bt ed-local", type: "button", onclick: () => acaoLocal() }, icone("map-pin", "ic-16"),
    el("span", {}, "Definir localização"));
  const campoComando = el("button", { class: "ed-comando", type: "button", onclick: () => abrirPaleta() },
    icone("search", "ic-16"), el("span", {}, "Buscar comandos e na rede"), el("kbd", {}, "Ctrl+K"));
  const btDesfazer = botaoIcone("undo-2", "Desfazer (Ctrl+Z)", () => desfazer());
  const btRefazer = botaoIcone("redo-2", "Refazer (Ctrl+Y)", () => refazer());
  const btSalvar = botao("Salvar", () => salvar(), "primario", "save");
  btSalvar.disabled = true;
  btSalvar.title = "Salvar (Ctrl+S)";
  const btMenu = botaoIcone("ellipsis", "Menu", () => menuDe(btMenu, itensMenu()));
  const topo = el("header", { class: "topo" },
    botaoIcone("arrow-left", "Voltar para a cidade", () => ctx.ir("#/cidade/" + encodeURIComponent(cid))),
    el("img", { src: "/site/icone.png?v=2", width: 30, height: 30, alt: "", title: "WaspFiber " + ctx.VERSAO_WEB }),
    lblCaminho, lblAlterado, btLocal, el("div", { class: "espaco" }), campoComando, el("div", { class: "espaco" }),
    btDesfazer, btRefazer, btSalvar, btMenu);

  const lblQtd = el("div", { class: "ed-lateral-titulo" }, "Equipamentos");
  const listaEqs = el("div", { class: "ed-cartoes lista" });
  const detalhe = el("div", { class: "ed-detalhe", hidden: true });
  const lateral = el("aside", { class: "ed-lateral" },
    el("div", { class: "ed-lateral-topo" }, lblQtd, el("span", { style: { flex: 1 } }),
      botaoIcone("layers", "Criar vários", () => acaoLote()),
      botaoIcone("plus", "Novo equipamento", () => acaoNovoEquipamento(), "acento")),
    listaEqs, detalhe);

  const caixaDesenho = el("div", { class: "ed-desenho" });
  const dica = el("div", { class: "ed-dica", hidden: true });
  const lblZoom = el("span", { class: "ed-zoom" }, "100%");
  const btPotencia = botaoIcone("activity", "Mostrar / ocultar a potência (dBm)  (P)", () => acao("ed_alternar_potencia"));
  const flutuante = el("div", { class: "ed-flutuante" },
    botaoIcone("zoom-out", "Afastar", () => desenho.zoom(1 / 1.2)), lblZoom,
    botaoIcone("zoom-in", "Aproximar", () => desenho.zoom(1.2)), el("span", { class: "sep" }),
    botaoIcone("maximize-2", "Centralizar", () => desenho.enquadrar()), btPotencia,
    botaoIcone("layout-grid", "Organizar layout", () => acao("ed_organizar", {}, { enquadrar: true })));
  const legenda = el("div", { class: "ed-legenda", hidden: true });
  const vazio = el("div", { class: "ed-vazio", hidden: true },
    el("img", { src: "/site/icone.png?v=2", width: 64, height: 64, alt: "" }),
    el("h2", {}, "Adicione o primeiro equipamento"),
    el("p", {}, "Selecione + na barra lateral para começar."),
    botao("Novo equipamento", () => acaoNovoEquipamento(), "primario", "plus"));
  const area = el("main", { class: "ed-area" }, caixaDesenho, dica, vazio, legenda, flutuante);

  const lblStatus = el("span", { class: "msg" }, "Carregando o diagrama…");
  const status = el("footer", { class: "status" }, lblStatus,
    el("span", {}, el("kbd", {}, "Ctrl+K"), " Comandos   ", el("kbd", {}, "F1"), " Ajuda"), creditos(ctx.VERSAO_WEB));

  raiz.append(el("div", { class: "editor" }, topo, el("div", { class: "ed-corpo" }, lateral, area), status));

  const statusMsg = (t) => { lblStatus.textContent = t || ""; };
  const erroNucleo = (titulo) => (e) => mensagem(titulo, e.message || String(e), "erro");

  // ------------------------------------------------------------ desenho
  let arrasteSeq = 0;
  let arrasteFila = null;
  let arrasteOcupado = false;
  const desenho = new Desenho(caixaDesenho, {
    porta: (k, ev) => cliquePorta(k, ev.shiftKey),
    menuPorta: (k, ev) => menuPorta(k, ev),
    menuEq: (id, ev) => { selecionar(id); menu(ev.clientX, ev.clientY, itensMenuEq(id)); },
    cliqueEq: (id) => selecionar(id),
    fundo: () => {},
    fusaoSobre: (ids) => {
      if (!ids || !est || !est.cena) { statusMsg(est ? est.resumo : ""); return; }
      statusMsg(ids.map((i) => (est.cena.fusoes[i] || {}).txt).filter(Boolean).join("   |   "));
    },
    arrastar: (id, x, y, fim) => {
      if (fim) {
        arrasteSeq++;
        arrasteFila = null;
        acao("ed_mover", { eq_id: id, x, y }).then(() => selecionar(id));
        return;
      }
      arrasteFila = { id, x, y, seq: arrasteSeq };
      if (!arrasteOcupado) puxarArraste();
    },
    zoom: (e) => { lblZoom.textContent = Math.round(e * 100) + "%"; },
  });
  async function puxarArraste() {
    if (!arrasteFila) return;
    const pedido = arrasteFila;
    arrasteFila = null;
    arrasteOcupado = true;
    try {
      const r = await nucleo.chamar("ed_cena_arraste", { eq_id: pedido.id, x: pedido.x, y: pedido.y });
      if (pedido.seq === arrasteSeq && !desmontado) desenho.desenhar(r.cena);
    } catch { /* o fim do arraste redesenha */ }
    arrasteOcupado = false;
    if (arrasteFila) requestAnimationFrame(puxarArraste);
  }

  // ------------------------------------------------------------ estado
  function aplicar(novo, { enquadrar = false } = {}) {
    if (!novo || desmontado) return;
    const tinhaCena = !!(est && est.cena);
    if (novo.cena === undefined && est) novo.cena = est.cena;   // consulta sem cena: mantem o desenho
    est = novo;
    vazio.hidden = !!est.cena;
    caixaDesenho.hidden = !est.cena;
    legenda.hidden = !est.cena;
    flutuante.hidden = !est.cena;
    desenho.desenhar(est.cena);
    if (est.cena && (enquadrar || !tinhaCena)) desenho.enquadrar();
    if (est.cena && est.cena.pulso && est.destaque.length) desenho.iniciarPulso(est.cena.pulso);
    else desenho.pararPulso();
    btDesfazer.disabled = !est.desfazer;
    btRefazer.disabled = !est.refazer;
    btPotencia.classList.toggle("ativo", !!est.potencia);
    mostrarLegenda();
    mostrarCabecalho();
    mostrarDica(est.dica || (est.sel ? null : ""));
    listar();
    statusMsg(est.aviso || est.resumo);
    guardarRecuperacaoDepois();
  }

  function mostrarDica(texto) {
    if (texto === null) return;
    dica.hidden = !texto;
    dica.textContent = texto || "";
  }

  function mostrarLegenda() {
    limpar(legenda);
    const linhas = [["Polimento", [["APC", "#1f8a4c"], ["UPC", "#1d5fbf"]]]];
    if (est.com_sinal) linhas.unshift(["Sinal", [["OK", "#1f7a4d"], ["< -25 dBm", "#935610"], ["< -28 dBm", "#b42318"]]]);
    for (const [titulo, itens] of linhas) {
      legenda.append(el("div", { class: "leg-linha" }, el("span", { class: "leg-titulo" }, titulo),
        itens.map(([t, cor]) => el("span", { class: "leg-item" }, el("i", { style: { background: cor } }), t))));
    }
  }

  function nomeDocumento() {
    return (est && est.local && est.local.nome) || did;
  }

  function mostrarCabecalho() {
    const nome = nomeDocumento();
    limpar(lblCaminho).append(
      el("a", { href: "#/cidade/" + encodeURIComponent(cid), class: "ed-cidade" }, cidade ? cidade.titulo : "Cidade"),
      el("span", { class: "sep" }, " › "), el("span", {}, nome));
    document.title = nome + " - WaspFiber";
    lblAlterado.textContent = est.alterado ? "•" : "";
    lblAlterado.hidden = !est.alterado;
    const local = est.local || {};
    let texto = "Definir localização";
    let dicaLocal = "Localização do diagrama no mapa";
    if (local.tipo || local.nome || local.lat !== null) {
      const tipo = local.tipo || "";
      texto = tipo || "Localização";
      dicaLocal = [tipo, local.nome, local.endereco].filter(Boolean).join("  ·  ")
        + (local.lat !== null && local.lat !== undefined ? "\nClique para ver no mapa" : "\nSem coordenada - clique para marcar no mapa");
      if (local.lat === null || local.lat === undefined) texto += " (sem mapa)";
    }
    btLocal.querySelector("span").textContent = texto;
    btLocal.title = dicaLocal;
  }

  // ------------------------------------------------------------ lateral
  function listar() {
    const eqs = est.eqs;
    if (selEq && !eqs.some((e) => e.id === selEq)) { selEq = null; selArvore = null; }
    lblQtd.textContent = eqs.length ? "Equipamentos   " + eqs.length : "Equipamentos";
    limpar(listaEqs);
    if (!eqs.length) {
      listaEqs.append(el("div", { class: "vazio" }, "Nenhum equipamento ainda."));
    }
    for (const e of eqs) {
      const pct = e.total ? Math.round(e.usadas * 100 / e.total) : 0;
      listaEqs.append(el("button", { type: "button", class: "ed-cartao" + (e.id === selEq ? " sel" : ""), dados: { id: e.id },
        onclick: () => { selecionar(e.id); irParaEq(e.id); },
        ondblclick: () => acaoEditarEquipamento(e.id),
        oncontextmenu: (ev) => { ev.preventDefault(); selecionar(e.id); menu(ev.clientX, ev.clientY, itensMenuEq(e.id)); } },
      icone(D.ICONE_TIPO[e.tipo] || "box", "ic-16"),
      el("div", { class: "meio" }, el("div", { class: "nome" }, e.nome),
        el("div", { class: "barra" }, el("i", { style: { width: pct + "%" } }))),
      el("span", { class: "ocup" }, e.cabo ? quantos(e.num_portas, "FO", "FO") : `${e.usadas}/${e.total}`),
      e.enlace ? el("span", { class: "enlace", title: "Ligado a " + (e.enlace.titulo || e.enlace.diagrama) }, icone("link", "ic-14")) : null));
    }
    mostrarDetalhe();
  }

  function selecionar(id) {
    if (selEq !== id) selArvore = null;
    selEq = id;
    for (const c of listaEqs.querySelectorAll(".ed-cartao")) c.classList.toggle("sel", c.dataset.id === id);
    const c = listaEqs.querySelector(`.ed-cartao[data-id="${CSS.escape(id)}"]`);
    if (c) c.scrollIntoView({ block: "nearest" });
    mostrarDetalhe();
  }

  function irParaEq(id) {
    const cx = est && est.cena && est.cena.caixas[id];
    if (cx) desenho.centralizarEm(cx[0] + cx[2] / 2, cx[1] + Math.min(cx[3], 300) / 2);
  }

  const abertos = new Set();
  let detalheSeq = 0;
  async function mostrarDetalhe() {
    if (!selEq) { detalhe.hidden = true; return; }
    const seq = ++detalheSeq;
    let det;
    try { det = await nucleo.chamar("ed_detalhe", { eq_id: selEq }); } catch { detalhe.hidden = true; return; }
    if (seq !== detalheSeq || desmontado) return;
    detalhe.hidden = false;
    const eq = est.eqs.find((e) => e.id === selEq) || {};
    const acoes = el("div", { class: "ed-det-acoes" },
      botaoIcone("pencil", "Editar equipamento", () => acaoEditarEquipamento(selEq)),
      botaoIcone("copy", "Duplicar  (Ctrl+D)", () => acaoDuplicar(selEq)),
      botaoIcone("arrow-left-right", "Inverter lado das portas", () => acao("ed_inverter", { eq_id: selEq })),
      (eq.dio || eq.ativo) ? botaoIcone("rotate-cw", "Girar (vertical / horizontal)", () => acaoGirar(selEq)) : null,
      botaoIcone("route", "Rastrear a porta escolhida  (Ctrl+R)", () => acaoRastrear()),
      botaoIcone("trash-2", "Excluir equipamento", () => acaoRemoverEquipamento(selEq)));
    const titulo = el("div", { class: "ed-det-sub" },
      el("span", {}, det.tem_lados ? (det.cabo ? "FIBRAS" : "PORTAS") : "MÓDULOS"),
      el("span", { style: { flex: 1 } }),
      det.tem_lados ? null : [
        botaoIcone("plus", "Novo módulo", () => acaoNovoModulo(selEq)),
        botaoIcone("pencil", "Editar o módulo escolhido", () => acaoEditarModulo()),
        botaoIcone("trash-2", "Excluir o módulo escolhido", () => acaoRemoverModulo())]);
    const arvore = el("div", { class: "ed-arvore", role: "tree" });
    for (const m of det.modulos) {
      const chaveAberto = det.id + "|" + m.id;
      const aberto = abertos.has(chaveAberto) || (m.aberto && !abertos.has("!" + chaveAberto));
      const sel = selArvore && selArvore.tipo === "modulo" && selArvore.mod === m.id;
      const linhaMod = el("div", { class: "no-mod" + (sel ? " sel" : ""), role: "treeitem",
        onclick: () => { selArvore = { tipo: "modulo", eq: det.id, mod: m.id }; marcarArvore(); },
        ondblclick: () => { if (!det.tem_lados) acaoEditarModulo(); } },
      el("button", { type: "button", class: "bi seta", "aria-label": aberto ? "Fechar" : "Abrir", onclick: (ev) => {
        ev.stopPropagation();
        if (aberto) { abertos.delete(chaveAberto); abertos.add("!" + chaveAberto); }
        else { abertos.add(chaveAberto); abertos.delete("!" + chaveAberto); }
        mostrarDetalhe();
      } }, icone(aberto ? "chevron-down" : "chevron-right", "ic-14")),
      el("span", { class: "nome" }, m.nome), el("span", { class: "info" }, `${m.usadas}/${m.total}`));
      linhaMod.dataset.mod = m.id;
      arvore.append(linhaMod);
      if (!aberto) continue;
      for (const p of m.portas) {
        const selP = selArvore && selArvore.tipo === "porta" && selArvore.k === p.k;
        const linha = el("div", { class: "no-porta" + (p.usadas ? " uso" : " livre") + (selP ? " sel" : ""), role: "treeitem",
          onclick: () => { selArvore = { tipo: "porta", eq: det.id, mod: m.id, k: p.k }; marcarArvore(); },
          ondblclick: () => abrirPorta(p.k),
          oncontextmenu: (ev) => { ev.preventDefault(); menuPorta(p.k, ev); } },
        el("span", { class: "nome" }, p.texto), el("span", { class: "info" }, `${p.usadas}/${p.limite}`));
        linha.dataset.k = p.k;
        arvore.append(linha);
      }
    }
    limpar(detalhe).append(
      el("div", { class: "ed-det-cab" }, icone(D.ICONE_TIPO[det.tipo] || "box", "ic-16"), el("span", { class: "nome" }, det.nome)),
      acoes, titulo, arvore);
  }
  function marcarArvore() {
    for (const n of detalhe.querySelectorAll(".no-mod, .no-porta")) {
      n.classList.toggle("sel", !!selArvore && ((selArvore.tipo === "modulo" && n.dataset.mod === selArvore.mod && n.classList.contains("no-mod"))
        || (selArvore.tipo === "porta" && n.dataset.k === selArvore.k)));
    }
  }

  // ------------------------------------------------------------ acoes no nucleo
  /** aplica uma acao no nucleo e redesenha. Erro de regra vira mensagem. */
  async function acao(nome, args = {}, opcoes = {}) {
    if (!carregado || desmontado) return null;
    try {
      const r = await nucleo.chamar(nome, args);
      aplicar(r, opcoes);
      return r;
    } catch (e) {
      await mensagem(opcoes.tituloErro || "Não foi possível", e.message || String(e), "erro");
      return null;
    }
  }
  const ed = {
    chamar: (n, a) => nucleo.chamar(n, a),
    acao: async (n, a) => { const r = await nucleo.chamar(n, a); aplicar(r); return r; },
  };

  async function desfazer() { await acao("ed_desfazer"); }
  async function refazer() { await acao("ed_refazer"); }

  async function nomeLivre(nome, menos = null) {
    const igual = await nucleo.chamar("ed_nome_repetido", { nome, menos });
    if (!igual) return true;
    return confirmar("Nome repetido", `Já existe um equipamento chamado '${igual.nome}' (${igual.id}).\n\n`
      + "Nomes iguais ficam difíceis de distinguir no relatório e no diagrama.\n\nContinuar assim?", { sim: "Continuar" });
  }

  async function acaoNovoEquipamento() {
    const s = await nucleo.chamar("ed_sugestoes");
    const r = await D.dialogNovoEquipamento(K, s.tipos, s.nomes);
    if (!r || !(await nomeLivre(r.nome))) return;
    const novo = await acao("ed_novo_equipamento", r, { enquadrar: true, tituloErro: "Não foi possível criar" });
    if (novo && novo.novo) selecionar(novo.novo);
  }

  async function acaoLote() {
    const s = await nucleo.chamar("ed_sugestoes");
    const r = await D.dialogLote(K, s.tipos, (nome_base, quantidade, inicio) =>
      nucleo.chamar("ed_previa_lote", { nome_base, quantidade, inicio }));
    if (r) await acao("ed_criar_lote", r, { enquadrar: true, tituloErro: "Não foi possível criar" });
  }

  async function acaoDuplicar(id) {
    if (!id) { mensagem("Selecione", "Escolha na lista o equipamento a duplicar.", "info"); return; }
    const s = await nucleo.chamar("ed_sugestoes", { eq_id: id });
    const eq = est.eqs.find((e) => e.id === id);
    const nome = await perguntar("Duplicar equipamento", `Nome da cópia de '${eq.nome}'`, s.copia, { obrigatorio: true });
    if (!nome || !nome.trim() || !(await nomeLivre(nome.trim()))) return;
    const r = await acao("ed_duplicar", { eq_id: id, nome: nome.trim() }, { tituloErro: "Não foi possível duplicar" });
    if (r && r.novo) selecionar(r.novo);
  }

  async function acaoEditarEquipamento(id) {
    if (!id) { mensagem("Selecione", "Escolha um equipamento na barra lateral.", "info"); return; }
    const info = await nucleo.chamar("ed_info_equipamento", { eq_id: id });
    const r = await D.dialogEditarEquipamento(info);
    if (!r) return;
    if (r.nome && r.nome !== info.nome && !(await nomeLivre(r.nome, id))) return;
    const novo = await acao("ed_editar_equipamento", { eq_id: id, ...r }, { tituloErro: "Não foi possível editar" });
    if (novo && novo.novo) selecionar(novo.novo);
  }

  async function acaoRemoverEquipamento(id) {
    if (!id) return;
    const eq = est.eqs.find((e) => e.id === id);
    if (!(await confirmar("Remover", `Remover '${eq.nome}' e todas as fusões dele?\n\n(dá para desfazer com Ctrl+Z)`, { sim: "Remover", perigo: true }))) return;
    await acao("ed_remover_equipamento", { eq_id: id });
  }

  async function acaoGirar(id) {
    const eq = est.eqs.find((e) => e.id === id);
    if (!eq || !(eq.dio || eq.ativo)) { mensagem("Girar", "Escolha um DIO, OLT, switch ou RB na barra lateral.", "info"); return; }
    await acao("ed_girar", { eq_id: id });
    irParaEq(id);
  }

  async function acaoNovoModulo(id) {
    if (!id) { mensagem("Selecione", "Escolha o equipamento na barra lateral.", "info"); return; }
    const det = await nucleo.chamar("ed_detalhe", { eq_id: id });
    if (det.tem_lados) {
      mensagem(det.tipo, `${det.tipo} não tem módulos. Use Editar para mudar a quantidade de ${det.cabo ? "fibras" : "portas"}.`, "info");
      return;
    }
    const r = await D.dialogNovoModulo(K, det);
    if (r) await acao("ed_novo_modulo", { eq_id: id, ...r }, { tituloErro: "Não foi possível adicionar" });
  }

  function moduloEscolhido() {
    const eq = est.eqs.find((e) => e.id === (selArvore && selArvore.eq));
    if (selArvore && selArvore.tipo === "modulo" && eq && eq.tem_lados) {
      mensagem("Lados", "Os dois lados de um DIO/cabo são fixos. Para mudar a quantidade, edite o equipamento.", "info");
      return null;
    }
    if (!selArvore || selArvore.tipo !== "modulo") {
      mensagem("Selecione", "Escolha um módulo na lista da barra lateral.", "info");
      return null;
    }
    return selArvore;
  }

  async function acaoEditarModulo() {
    const s = moduloEscolhido();
    if (!s) return;
    const mod = await nucleo.chamar("ed_info_modulo", { eq_id: s.eq, mod_id: s.mod });
    const r = await D.dialogEditarModulo(mod);
    if (r) await acao("ed_editar_modulo", { eq_id: s.eq, mod_id: s.mod, ...r }, { tituloErro: "Não foi possível editar" });
  }

  async function acaoRemoverModulo() {
    const s = moduloEscolhido();
    if (!s) return;
    const mod = await nucleo.chamar("ed_info_modulo", { eq_id: s.eq, mod_id: s.mod });
    if (!(await confirmar("Remover módulo", `Remover '${mod.nome}' e as fusões dele?\n\n(dá para desfazer com Ctrl+Z)`, { sim: "Remover", perigo: true }))) return;
    selArvore = null;
    await acao("ed_remover_modulo", { eq_id: s.eq, mod_id: s.mod });
  }

  // ------------------------------------------------------------ portas e fusoes
  async function cliquePorta(k, shift) {
    let r;
    try { r = await nucleo.chamar("ed_clique_porta", { porta: k, shift }); }
    catch (e) { await mensagem("Não dá para fundir em lote", e.message, "erro"); return; }
    aplicar(r);
    const p = r.pedir;
    if (!p) return;
    if (p.tipo === "cheia") {
      if (await confirmar("Porta cheia", `${p.nome}\n\nJá conectada a: ${p.nomes}\n\nRemover as fusões desta porta?  (dá para desfazer com Ctrl+Z)`,
        { sim: "Remover", perigo: true })) {
        await acao("ed_remover_fusoes_porta", { porta: p.porta });
      }
    } else if (p.tipo === "rotulo") {
      const rotulo = await perguntar("Rótulo da fusão", `${p.nome_de}  →  ${p.nome_para}\n\nRótulo (opcional, ex.: TX, RX, Cliente 12)`, "");
      if (rotulo === null) { await acao("ed_cancelar_selecao"); return; }
      await acao("ed_criar_fusao", { de: p.de, para: p.para, rotulo }, { tituloErro: "Não foi possível conectar" });
    } else if (p.tipo === "lote") {
      const rotulo = await perguntar(`Fundir ${p.n} fibras`,
        `${p.n} fusões: ${p.de} ... até ${p.ate}.\n\nRótulo (opcional). Use # para numerar: 'Cliente #' vira Cliente 1, Cliente 2...`, "");
      if (rotulo === null) { await acao("ed_cancelar_selecao"); return; }
      await acao("ed_fundir_lote", { destino: p.destino, rotulo }, { tituloErro: "Não foi possível fundir em lote" });
    }
  }

  async function abrirPorta(k) {
    await D.dialogPorta(ed, k, (kk) => rastrear(kk));
  }

  function menuPorta(k, ev) {
    const eqId = k.split("|")[0];
    const eq = est.eqs.find((e) => e.id === eqId);
    const fus = est.cena && est.cena.portas[k] ? est.cena.portas[k].f : [];
    const itens = [{ texto: "Editar porta (conector, duplex, fusões)", icone: "pencil", acao: () => abrirPorta(k) }];
    if (eq && eq.ativo) itens.push({ texto: "Potência de saída…", icone: "activity", acao: () => acaoPotenciaPorta(k) });
    itens.push({ texto: "Rastrear a partir daqui", icone: "route", acao: () => rastrear(k) });
    if (fus.length) itens.push({ texto: "Remover as fusões desta porta", icone: "x", acao: () => acao("ed_remover_fusoes_porta", { porta: k }) });
    selecionar(eqId);
    menu(ev.clientX, ev.clientY, [...itens, "-", ...itensMenuEq(eqId)]);
  }

  function itensMenuEq(id) {
    const eq = est.eqs.find((e) => e.id === id);
    if (!eq) return [];
    const itens = [{ texto: "Inverter lado", icone: "arrow-left-right", acao: () => acao("ed_inverter", { eq_id: id }) }];
    if (eq.dio || eq.ativo) itens.push({ texto: "Girar (vertical / horizontal)", icone: "rotate-cw", acao: () => acaoGirar(id) });
    itens.push({ texto: "Editar", icone: "pencil", acao: () => acaoEditarEquipamento(id) });
    if (!eq.tem_lados) itens.push({ texto: "Novo módulo", icone: "box", acao: () => acaoNovoModulo(id) });
    itens.push({ texto: "Duplicar", icone: "copy", atalho: "Ctrl+D", acao: () => acaoDuplicar(id) });
    if (eq.cabo) {
      if (eq.enlace) {
        const outro = eq.enlace.titulo || eq.enlace.diagrama;
        itens.push("-",
          { texto: "Abrir " + outro, icone: "external-link", acao: () => ctx.ir(`#/cidade/${encodeURIComponent(cid)}/d/${encodeURIComponent(eq.enlace.diagrama)}`) },
          { texto: "Refazer a rota no mapa…", icone: "route", acao: () => acaoRotaCabo(id) },
          { texto: "Desligar de " + outro, icone: "unlink", acao: () => acaoDesligarCabo(id) });
      } else {
        itens.push({ texto: "Ligar a outro local…", icone: "link", acao: () => acaoLigarCabo(id) });
      }
    }
    if (eq.tipo === "OLT") itens.push({ texto: "Potência em todas as portas PON…", icone: "activity", acao: () => acaoPotenciaOlt(id) });
    itens.push("-", { texto: "Excluir", icone: "trash-2", perigo: true, acao: () => acaoRemoverEquipamento(id) });
    return itens;
  }

  async function acaoPotenciaPorta(k) {
    k = k || portaParaRastrear();
    const eq = k && est.eqs.find((e) => e.id === k.split("|")[0]);
    if (!k || !eq || !eq.ativo) {
      mensagem("Potência", "Escolha uma porta de OLT (clique na porta ou use o botão direito em cima dela).", "info");
      return;
    }
    const info = await nucleo.chamar("ed_info_porta", { porta: k });
    const atual = info.potencia === null || info.potencia === undefined ? "" : String(info.potencia).replace(".", ",");
    const t = await perguntar("Potência de saída", `${info.nome}\n\nPotência de saída em dBm (ex.: 3, 5, 7 ou -1,5). Deixe vazio para tirar.`, atual);
    if (t === null) return;
    await acao("ed_potencia_porta", { porta: k, texto: t }, { tituloErro: "Potência inválida" });
  }

  async function acaoPotenciaOlt(id) {
    const n = await nucleo.chamar("ed_placas_gpon", { eq_id: id });
    if (!n) { mensagem("Potência", "Esta OLT não tem placa GPON.", "info"); return; }
    const eq = est.eqs.find((e) => e.id === id);
    const t = await perguntar("Potência nas portas PON", `${eq.nome} - ${quantos(n, "placa GPON", "placas GPON")}.\n\n`
      + "Potência de saída em dBm para TODAS as portas PON (ex.: 3, 5, 7). Deixe vazio para tirar.", "");
    if (t === null) return;
    await acao("ed_potencia_olt", { eq_id: id, texto: t }, { tituloErro: "Potência inválida" });
  }

  // ------------------------------------------------------------ rastreio, busca, pendencias
  function portaParaRastrear() {
    if (est && est.sel) return est.sel;
    if (selArvore && selArvore.tipo === "porta") return selArvore.k;
    return null;
  }

  async function acaoRastrear() {
    const k = portaParaRastrear();
    if (!k) {
      mensagem("Escolha uma porta", "Selecione uma porta antes de rastrear:\n\n- clique numa porta livre no diagrama, ou\n"
        + "- escolha a porta na lista de portas da barra lateral, ou\n- ache pela busca (Ctrl+K) digitando o cliente ou a porta.", "info");
      return;
    }
    await rastrear(k);
  }

  async function rastrear(k) {
    await carregarLigados();
    await D.dialogRastreio(ed, k, async (kk, pot) => {
      await acao("ed_destacar", { porta: kk, potencia: pot === "" ? null : pot });
      fecharDialogoDeCima();
    });
  }

  function fecharDialogoDeCima() {
    const b = document.querySelector(".veu:last-child .dialogo-cab .bi");
    if (b) b.click();
  }

  async function irPara(achado) {
    const r = await nucleo.chamar("ed_ir_para", { eq_id: achado.eq_id || null, chave: achado.chave || null });
    aplicar(r);
    if (achado.eq_id) selecionar(achado.eq_id);
    if (achado.chave && est.cena && est.cena.portas[achado.chave]) {
      const p = est.cena.portas[achado.chave];
      desenho.centralizarEm(p.x, p.y);
    } else if (achado.eq_id) irParaEq(achado.eq_id);
  }

  // ------------------------------------------------------------ local
  async function acaoLocal() {
    let local = Object.assign({}, est.local);
    if (local.poste) {
      if (!(await confirmar("Localização", "Este equipamento está preso num poste: a localização dele é a do poste "
        + "(mexa o poste para mudar).\n\nTirar do poste para marcar outro lugar?", { sim: "Tirar do poste" }))) return;
      local = Object.assign(local, { poste: "" });
    }
    const r = await D.dialogLocal(ed, local, cidade && cidade.titulo);
    if (!r) return;
    if (est.local.poste && !local.poste) r.poste = "";
    await acao("ed_definir_local", { local: r });
  }

  async function abrirGoogle(qual) {
    const links = await nucleo.chamar("ed_links_google");
    if (!links) { mensagem("Localização", "Marque a localização do diagrama no mapa primeiro.", "info"); return; }
    window.open(links[qual], "_blank", "noopener");
  }

  // ------------------------------------------------------------ cabos entre locais (B0.48)
  async function carregarLigados() {
    const ids = await nucleo.chamar("ed_enlaces");
    if (!ids.length) return;
    const conteudos = {};
    const fila = [...ids];
    const vistos = new Set([did]);
    while (fila.length && Object.keys(conteudos).length < K.max_composta - 1) {
      const outro = fila.shift();
      if (vistos.has(outro)) continue;
      vistos.add(outro);
      try {
        const c = (await api.abrir(cid, outro)).conteudo;
        conteudos[outro] = c;
        for (const e of c.equipamentos || []) {
          const d = e && e.enlace && e.enlace.diagrama;
          if (d && !vistos.has(d)) fila.push(d);
        }
      } catch { /* local apagado ou sem acesso: fica de fora */ }
    }
    aplicar(await nucleo.chamar("ed_definir_ligados", { ligados: conteudos }));
  }

  async function precisaServidor(titulo, outroDid) {
    if (est.alterado) {
      if (!(await confirmar(titulo, "Para ligar cabos entre locais o diagrama é salvo no servidor. Salvar agora?", { sim: "Salvar" }))) return false;
      if (!(await salvar())) return false;
    }
    if (await fila.pendente(api, cid, did)) {
      await fila.enviar(api);
      if (await fila.pendente(api, cid, did)) {
        mensagem(titulo, "Este diagrama ainda está aguardando envio: sem conexão não dá para mexer no cabo dos dois locais.", "aviso");
        return false;
      }
    }
    if (await fila.pendente(api, cid, outroDid)) {
      await fila.enviar(api);
      if (await fila.pendente(api, cid, outroDid)) {
        mensagem(titulo, "O outro local ainda está aguardando envio: sem conexão não dá para mexer no cabo dos dois locais.", "aviso");
        return false;
      }
    }
    // o outro local e gravado primeiro: confere antes que este tambem vai poder gravar
    try {
      if ((await api.abrir(cid, did)).versao !== versao) {
        mensagem(titulo, "Outra pessoa salvou este diagrama depois que você abriu. Volte para a cidade, abra de novo e refaça a ligação.", "aviso");
        return false;
      }
    } catch (e) { ctx.erro(e, titulo); return false; }
    return true;
  }

  /** Muda a ligacao do cabo nos dois locais, ou em nenhum. outro: {did, titulo, cabo, antes, novo, versao} */
  async function gravarLigacao(titulo, id, enlace, outro) {
    if (ocupado) return false;
    const eq = est.eqs.find((e) => e.id === id);
    const enlaceAntes = eq.enlace ? JSON.parse(JSON.stringify(eq.enlace)) : null;
    if (!(await acao("ed_aplicar_enlace", { eq_id: id, enlace }))) return false;
    ocupado = true;
    btSalvar.disabled = true;
    const nomeCidade = cidade ? cidade.titulo : cid;
    try {
      const conteudo = await nucleo.chamar("ed_conteudo", { did });
      const r = await fila.comTrava(() => salvarOsDois(api, fila, cid, Object.assign({ cidade: nomeCidade }, outro),
        { did, titulo: nomeDocumento(), cidade: nomeCidade, conteudo, versao }));
      versao = r.versao;
      if (!desmontado) aplicar(Object.assign(est, await nucleo.chamar("ed_marcar_salvo", { conteudo, did })));
      if (desmontado || !est.alterado) await recuperacao.apagar(chaveRecuperacao());
      avisar(r.naFila ? "Sem conexão: a ligação ficou guardada neste navegador. Envio sozinho quando o servidor voltar."
        : "Salvo no servidor.", r.naFila ? "info" : "ok", r.naFila ? 6000 : 2500);
      return true;
    } catch (e) {
      await acao("ed_aplicar_enlace", { eq_id: id, enlace: enlaceAntes });
      mensagem(titulo, (e.status === 409 ? "Outra pessoa salvou um dos dois locais agora há pouco." : e.message || String(e)) + "\n\n"
        + (e.desfeito === false ? `Não consegui devolver ${outro.titulo} ao que era: abra esse local e confira o cabo.`
          : "Nada mudou em nenhum dos dois locais. Volte para a cidade, abra de novo e tente outra vez."), "aviso");
      return false;
    } finally {
      ocupado = false;
      btSalvar.disabled = false;
    }
  }

  async function acaoLigarCabo(id) {
    const eq = est.eqs.find((e) => e.id === id);
    let itens;
    try { itens = (await api.diagramas(cid)).filter((i) => i.id !== did); } catch (e) { ctx.erro(e, "Ligar a outro local"); return; }
    if (!itens.length) { mensagem("Ligar a outro local", "Não há outro local nesta cidade.", "info"); return; }
    const escolhido = await D.escolherLista("Ligar a outro local", `${eq.nome} vai para qual local?`,
      itens.map((i) => [i.id, `${(i.tipo || "").padEnd(4)} ${i.titulo || i.nome || i.id}${i.lat !== null && i.lat !== undefined ? "" : "   (sem localização)"}`]));
    if (!escolhido) return;
    const destino = itens.find((i) => i.id === escolhido);
    let dados;
    try { dados = await api.abrir(cid, destino.id); } catch (e) { ctx.erro(e, "Ligar a outro local"); return; }
    const cands = await nucleo.chamar("ed_cabos_iguais", { conteudo: dados.conteudo, num_portas: eq.num_portas });
    const cabo = await D.escolherLista(`Cabo em ${destino.titulo || destino.id}`, `É o mesmo cabo de ${eq.num_portas} fibras. Já existe lá?`,
      [...cands.map((c) => [c.id, "É este: " + c.nome]), ["__novo__", `Criar o cabo lá (${eq.num_portas} fibras)`]]);
    if (!cabo) return;
    await tracarELigar(id, destino, dados, cabo === "__novo__" ? null : cabo, []);
  }

  async function tracarELigar(id, destino, dados, caboLa, inicial) {
    const aqui = est.local;
    const la = await nucleo.chamar("ed_local_de", { conteudo: dados.conteudo });
    if (aqui.lat === null || aqui.lat === undefined || la.lat === null || la.lat === undefined) {
      mensagem("Falta a localização", `Marque no mapa a localização de ${aqui.lat === null || aqui.lat === undefined
        ? (aqui.nome || "este local") : (destino.titulo || la.nome)} antes de traçar o cabo.`, "aviso");
      return;
    }
    let rota;
    try {
      rota = await tracarRota({ lat: aqui.lat, lon: aqui.lon, tipo: aqui.tipo, titulo: aqui.nome || "Este local" },
        { lat: la.lat, lon: la.lon, tipo: la.tipo, titulo: la.nome || destino.titulo }, inicial, K.perda_cabo_km);
    } catch (e) { ctx.erro(e, "Rota do cabo"); return; }
    if (!rota) return;
    if (!(await precisaServidor("Ligar a outro local", destino.id))) return;
    const prep = await nucleo.chamar("ed_preparar_ligacao", { eq_id: id, conteudo_outro: dados.conteudo, did_outro: destino.id,
      titulo_outro: destino.titulo || destino.id, cabo_la: caboLa, pontos: rota.pontos });
    if (await gravarLigacao("Ligar a outro local", id, prep.enlace, { did: destino.id, titulo: destino.titulo || destino.id,
      cabo: prep.enlace.cabo, antes: dados.conteudo, novo: prep.conteudo_outro, versao: dados.versao })) statusMsg(prep.msg);
    carregarLigados();
  }

  async function acaoRotaCabo(id) {
    const eq = est.eqs.find((e) => e.id === id);
    if (!eq || !eq.enlace) return;
    let dados;
    try { dados = await api.abrir(cid, eq.enlace.diagrama); } catch (e) { ctx.erro(e, "Rota do cabo"); return; }
    await tracarELigar(id, { id: eq.enlace.diagrama, titulo: eq.enlace.titulo }, dados, eq.enlace.cabo, eq.enlace.rota || []);
  }

  async function acaoDesligarCabo(id) {
    const eq = est.eqs.find((e) => e.id === id);
    if (!eq || !eq.enlace) return;
    const titulo = eq.enlace.titulo || eq.enlace.diagrama;
    if (!(await confirmar("Desligar o cabo", `Desligar ${eq.nome} de ${titulo}?\n\nA rota no mapa e a ligação saem; as fusões de cada local continuam.`,
      { sim: "Desligar", perigo: true }))) return;
    if (!(await precisaServidor("Desligar o cabo", eq.enlace.diagrama))) return;
    const outro = { did: eq.enlace.diagrama, titulo, cabo: eq.enlace.cabo, antes: null, novo: null, versao: null };
    try {
      const dados = await api.abrir(cid, outro.did);
      outro.novo = await nucleo.chamar("ed_desligar_no_outro", { conteudo_outro: dados.conteudo, cabo_la: outro.cabo });
      Object.assign(outro, { antes: dados.conteudo, versao: dados.versao });
    } catch (e) {
      if (e.status !== 404) { ctx.erro(e, "Desligar o cabo"); return; }
    }
    await gravarLigacao("Desligar o cabo", id, null, outro);
  }

  // ------------------------------------------------------------ exportar
  async function exportar(formato, claro = false) {
    try {
      statusMsg("Gerando o arquivo…");
      const r = await nucleo.chamar("ed_exportar", { formato, claro });
      baixar(r.nome.replace(/[\\/:*?"<>|]+/g, "-"), base64ParaBytes(r.b64), r.tipo);
      statusMsg("Arquivo gerado: " + r.nome);
    } catch (e) {
      mensagem("Erro ao exportar", e.message, "erro");
    }
  }

  async function acaoExportar() {
    const f = await D.escolherFormato("Exportar diagrama", [["pdf", "PDF - tema da tela (Prancheta)"],
      ["pdf_claro", "PDF - fundo claro, para imprimir"], ["svg", "SVG - tema da tela (abre no navegador, dá para editar)"],
      ["svg_claro", "SVG - fundo claro"], ["json", "Arquivo do WaspFiber (.wasp.json)"]]);
    if (f) await exportar(f.replace("_claro", ""), f.endsWith("_claro"));
  }

  async function acaoRelatorio() {
    const f = await D.escolherFormato("Relatório PDF", [["claro", "Fundo claro - para imprimir (recomendado)"], ["tema", "Tema da tela (Prancheta)"]]);
    if (f) await exportar("relatorio", f === "claro");
  }

  async function acaoCsv() {
    const f = await D.escolherFormato("Exportar para Excel", [["csv_portas", "Portas e fusões (tabela completa)"],
      ["csv_pendencias", "Pendências (o que merece atenção)"], ["csv_capacidade", "Capacidade (portas livres por equipamento)"]]);
    if (f) await exportar(f);
  }

  // ------------------------------------------------------------ salvar
  async function salvar({ forcar = false } = {}) {
    if (ocupado || !carregado || desmontado) return false;
    ocupado = true;
    btSalvar.disabled = true;
    let conteudo;
    try {
      conteudo = await nucleo.chamar("ed_conteudo", { did });
      await fila.comTrava(async () => {
        versao = (await api.salvar(cid, did, conteudo, versao, forcar)).versao;
        await fila.tirar(api, cid, did);
      });
      if (desmontado) { await recuperacao.apagar(chaveRecuperacao()); return true; }
      aplicar(Object.assign(est, await nucleo.chamar("ed_marcar_salvo", { conteudo, did })));
      if (!est.alterado) await recuperacao.apagar(chaveRecuperacao());
      statusMsg(`Salvo no servidor: ${cidade ? cidade.titulo : cid} / ${nomeDocumento()}`);
      avisar("Salvo no servidor.", "ok", 2500);
      return true;
    } catch (e) {
      if (e.status === 409) {
        ocupado = false;
        const quem = (e.extra && e.extra.alterado_por) || "outra pessoa";
        const em = e.extra && e.extra.alterado_em ? " em " + e.extra.alterado_em : "";
        const r = await dialogo({ titulo: "Outra pessoa salvou este diagrama",
          corpo: el("p", {}, `${quem} salvou este diagrama no servidor${em}, depois que você abriu.`),
          botoes: [{ texto: "Cancelar", valor: null, esquerda: true }, { texto: "Salvar como cópia", valor: "copia" },
            { texto: "Salvar a minha por cima", valor: "forcar", primario: true }] });
        if (r === "forcar") {
          // por cima da versao que a pessoa viu no aviso: se mudar de novo, pergunta de novo
          const vista = e.extra && e.extra.versao_atual;
          if (!vista) return salvar({ forcar: true });
          versao = vista;
          return salvar();
        }
        if (r === "copia") return salvarComoCopia();
        return false;
      }
      if (e.semConexao) {
        try {
          await fila.comTrava(() => fila.guardar(api, { cid, did, conteudo, versaoBase: versao,
            titulo: nomeDocumento(), cidade: cidade ? cidade.titulo : cid }));
        } catch {
          await guardarRecuperacao();
          mensagem("Salvar", "O servidor não respondeu e este navegador não deixou guardar o diagrama. "
            + "Deixe esta tela aberta e salve de novo quando a conexão voltar.", "aviso");
          return false;
        }
        aplicar(Object.assign(est, await nucleo.chamar("ed_marcar_salvo", { conteudo, did })));
        if (!est.alterado) await recuperacao.apagar(chaveRecuperacao());
        statusMsg("Sem conexão com o servidor: guardado neste navegador e enviado assim que o servidor voltar.");
        avisar("Sem conexão: guardado neste navegador. Envio sozinho quando o servidor voltar.", "info", 6000);
        return true;
      }
      ctx.erro(e, "Salvar");
      return false;
    } finally {
      ocupado = false;
      btSalvar.disabled = false;
    }
  }

  async function salvarComoCopia() {
    const atual = nomeDocumento() || "Diagrama";
    const nome = await perguntar("Salvar como cópia", `Nome da cópia (fica em ${cidade ? cidade.titulo : "esta cidade"}, no servidor)`,
      atual + " (cópia)", { obrigatorio: true });
    if (!nome || !nome.trim()) return false;
    const conteudo = await nucleo.chamar("ed_conteudo", { did });
    conteudo.local = Object.assign({}, conteudo.local, { nome: nome.trim() });
    let criado;
    try { criado = await api.criarDiagrama(cid, nome.trim(), conteudo); } catch (e) { ctx.erro(e, "Salvar como cópia"); return false; }
    await recuperacao.apagar(chaveRecuperacao());
    await fila.comTrava(() => fila.tirar(api, cid, did));      // a copia ja leva o que estava guardado
    did = criado.id;
    rota.did = did;
    versao = criado.versao;
    aplicar(await nucleo.chamar("ed_abrir", { conteudo, did }));
    history.replaceState(null, "", `#/cidade/${encodeURIComponent(cid)}/d/${encodeURIComponent(did)}`);
    statusMsg(`Cópia salva no servidor: ${cidade ? cidade.titulo : cid} / ${nome.trim()}`);
    return true;
  }

  // ------------------------------------------------------------ recuperacao (navegador)
  const chaveRecuperacao = () => [api.info.empresa || "", api.info.usuario || "", cid, did].join("|");
  const chaveAntiga = () => [api.info.empresa || "", cid, did].join("|");      // ate a W1.1
  function guardarRecuperacaoDepois() {
    clearTimeout(relogioRecuperacao);
    if (!est || !est.alterado) return;
    relogioRecuperacao = setTimeout(guardarRecuperacao, 800);
  }
  async function guardarRecuperacao() {
    if (!est || !est.alterado || desmontado) return;
    try {
      const conteudo = await nucleo.chamar("ed_conteudo", { did });
      await recuperacao.guardar(chaveRecuperacao(), { conteudo, versao, quando: Date.now() / 1000, nome: nomeDocumento() });
    } catch { /* sem IndexedDB (navegacao privada): segue sem a copia */ }
  }

  // ------------------------------------------------------------ paleta (Ctrl+K)
  function comandos() {
    return [
      ["map", "Voltar para a cidade", "", () => ctx.ir("#/cidade/" + encodeURIComponent(cid)), "voltar cidade inicio mapa"],
      ["house", "Início (cidades)", "", () => ctx.ir("#/"), "voltar cidades pasta inicio"],
      ["plus", "Novo equipamento", "", acaoNovoEquipamento, "criar cadastrar dio olt switch rb acomodador cto cabo fibra"],
      ["layers", "Criar vários equipamentos", "", acaoLote, "lote leva serie"],
      ["copy", "Duplicar equipamento", "Ctrl+D", () => acaoDuplicar(selEq), "copiar repetir"],
      ["pencil", "Editar equipamento", "", () => acaoEditarEquipamento(selEq), "renomear nome portas"],
      ["box", "Novo módulo", "", () => acaoNovoModulo(selEq), "placa gpon controle grupamento sfp qsfp splitter"],
      ["arrow-left-right", "Inverter lado das portas", "I", () => selEq && acao("ed_inverter", { eq_id: selEq }), "espelhar lado"],
      ["activity", "Mostrar / ocultar potência (dBm)", "P", () => acao("ed_alternar_potencia"), "sinal dbm nivel atenuacao camada"],
      ["activity", "Potência de saída da porta da OLT", "", () => acaoPotenciaPorta(), "dbm sinal transmissao tx laser"],
      ["rotate-cw", "Girar (vertical / horizontal)", "", () => acaoGirar(selEq), "virar deitar em pe orientacao"],
      ["trash-2", "Excluir equipamento", "", () => acaoRemoverEquipamento(selEq), "remover apagar deletar"],
      ["map-pin", "Localização do diagrama (mapa)", "", acaoLocal, "mapa local gps coordenada endereco pop cto ceo caixa emenda onde fica"],
      ["map", "Abrir no Google Maps", "", () => abrirGoogle("maps"), "mapa google maps navegador rota como chegar"],
      ["globe", "Abrir no Google Earth", "", () => abrirGoogle("earth"), "google earth satelite 3d navegador"],
      ["route", "Rastrear caminho da fibra", "Ctrl+R", acaoRastrear, "perda potencia db sinal caminho"],
      ["x", "Limpar destaque do rastreio", "Esc", () => acao("ed_limpar_destaque"), "tirar"],
      ["triangle-alert", "Pendências e capacidade", "F5", acaoPendencias, "erros problemas portas livres ocupacao"],
      ["search", "Busca avançada (tabela)", "", acaoBusca, "procurar cliente porta"],
      ["layout-grid", "Organizar layout", "", () => acao("ed_organizar", {}, { enquadrar: true }), "arrumar colunas alinhar"],
      ["maximize-2", "Centralizar o diagrama", "", () => desenho.enquadrar(), "enquadrar ajustar tela zoom"],
      ["zoom-in", "Aproximar", "+", () => desenho.zoom(1.2), "zoom mais"],
      ["zoom-out", "Afastar", "-", () => desenho.zoom(1 / 1.2), "zoom menos"],
      ["undo-2", "Desfazer", "Ctrl+Z", desfazer, "voltar"],
      ["redo-2", "Refazer", "Ctrl+Y", refazer, ""],
      ["save", "Salvar", "Ctrl+S", () => salvar(), "gravar enviar servidor"],
      ["save", "Salvar como cópia", "", salvarComoCopia, "gravar copia duplicar servidor"],
      ["download", "Exportar diagrama", "", acaoExportar, "pdf svg imagem imprimir json arquivo"],
      ["file-text", "Relatório PDF completo", "", acaoRelatorio, "exportar imprimir tabela"],
      ["file-spreadsheet", "Planilha para o Excel (CSV)", "", acaoCsv, "exportar csv excel tabela"],
      ["circle-help", "Como usar", "F1", acaoAjuda, "ajuda manual atalhos"],
      ["log-out", "Sair do WaspFiber", "", () => ctx.sair(), "fechar sair conta"],
    ];
  }

  function itensMenu() {
    const pega = (nome) => comandos().find((c) => c[1] === nome);
    const item = (nome) => { const c = pega(nome); return { texto: c[1], icone: c[0], atalho: c[2], acao: c[3] }; };
    return [item("Novo equipamento"), item("Criar vários equipamentos"), "-",
      item("Rastrear caminho da fibra"), item("Pendências e capacidade"), item("Busca avançada (tabela)"), "-",
      item("Localização do diagrama (mapa)"), item("Abrir no Google Maps"), item("Abrir no Google Earth"), "-",
      item("Salvar como cópia"), item("Exportar diagrama"), item("Relatório PDF completo"), item("Planilha para o Excel (CSV)"), "-",
      item("Como usar"), item("Voltar para a cidade"), item("Sair do WaspFiber")];
  }

  let paleta = null;
  async function abrirPaleta(texto = "") {
    if (paleta) { paleta.fechar(); return; }
    fecharMenu();
    const campo = el("input", { class: "paleta-campo", value: texto, placeholder: "Digite um comando, equipamento, cliente ou porta",
      spellcheck: "false", autocomplete: "off" });
    const lista = el("div", { class: "paleta-lista", role: "listbox" });
    const caixa = el("div", { class: "paleta" }, el("div", { class: "paleta-linha" }, icone("search"), campo), lista,
      el("div", { class: "paleta-pe" }, "ENTER executa   ·   setas escolhem   ·   ESC fecha"));
    const veu = el("div", { class: "paleta-veu", onmousedown: (ev) => { if (ev.target === veu) fechar(); } }, caixa);
    document.body.append(veu);
    let itens = [];
    let indice = 0;
    let seq = 0;
    function fechar() { veu.remove(); paleta = null; desenho.svg.focus({ preventScroll: true }); }
    paleta = { fechar };
    async function filtrar() {
      const minha = ++seq;
      const termo = semAcento(campo.value).trim();
      const cmds = comandos();
      let saida = [];
      if (!termo) {
        saida = PALETA_INICIAL.map((n) => cmds.find((c) => c[1] === n)).filter(Boolean)
          .map((c) => ({ ic: c[0], titulo: c[1], det: c[2], fn: c[3], secao: "SUGESTÕES" }));
      } else {
        const palavras = termo.split(/\s+/);
        const noTitulo = [];
        const nasExtras = [];
        for (const c of cmds) {
          const t = semAcento(c[1]);
          const tudo = t + " " + semAcento(c[4]);
          const item = { ic: c[0], titulo: c[1], det: c[2], fn: c[3], secao: "COMANDOS" };
          if (palavras.every((p) => t.includes(p))) noTitulo.push(item);
          else if (palavras.every((p) => tudo.includes(p))) nasExtras.push(item);
        }
        saida = noTitulo.slice(0, 6);
        const achados = await nucleo.chamar("ed_buscar", { termo: campo.value, limite: 40 });
        if (minha !== seq) return;
        const icones = { modulo: "box", fusao: "cable", porta: "activity" };
        let primeiraPorta = null;
        for (const a of achados.slice(0, 8)) {
          const ic = a.tipo === "equipamento" ? (D.ICONE_TIPO[a.eq_tipo] || "box") : (icones[a.tipo] || "box");
          saida.push({ ic, titulo: a.titulo, det: a.detalhe.length > 46 ? a.detalhe.slice(0, 45) + "…" : a.detalhe,
            fn: () => irPara(a), secao: "NA REDE" });
          if (!primeiraPorta && a.chave && (a.tipo === "porta" || a.tipo === "fusao")) primeiraPorta = a;
        }
        if (primeiraPorta) {
          saida.push({ ic: "route", titulo: "Rastrear a partir de " + primeiraPorta.titulo, det: "",
            fn: () => rastrear(primeiraPorta.chave), secao: "NA REDE" });
        }
        saida.push(...nasExtras.slice(0, Math.max(0, 6 - noTitulo.length)));
      }
      if (minha !== seq) return;
      itens = saida;
      indice = 0;
      desenharLista();
    }
    function desenharLista() {
      limpar(lista);
      if (!itens.length) { lista.append(el("div", { class: "paleta-nada" }, "Nada encontrado.")); return; }
      let secao = null;
      itens.forEach((it, i) => {
        if (it.secao !== secao) { secao = it.secao; lista.append(el("div", { class: "paleta-secao" }, secao)); }
        lista.append(el("button", { type: "button", class: "paleta-item" + (i === indice ? " sel" : ""), role: "option",
          onmouseenter: () => marcar(i), onclick: () => executar(i) },
        icone(it.ic, "ic-16"), el("span", { class: "t" }, it.titulo), el("span", { class: "d" }, it.det || "")));
      });
    }
    function marcar(i) {
      indice = (i + itens.length) % itens.length;
      lista.querySelectorAll(".paleta-item").forEach((b, j) => b.classList.toggle("sel", j === indice));
      const b = lista.querySelectorAll(".paleta-item")[indice];
      if (b) b.scrollIntoView({ block: "nearest" });
    }
    function executar(i = indice) {
      const it = itens[i];
      fechar();
      if (it) setTimeout(() => it.fn(), 10);
    }
    campo.addEventListener("input", filtrar);
    campo.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") { ev.preventDefault(); marcar(indice + 1); }
      else if (ev.key === "ArrowUp") { ev.preventDefault(); marcar(indice - 1); }
      else if (ev.key === "Enter") { ev.preventDefault(); executar(); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); fechar(); }
    });
    campo.focus();
    filtrar();
  }

  async function acaoPendencias() {
    await D.dialogPendencias(ed, (a) => { fecharDialogoDeCima(); irPara(a); }, (f) => exportar(f));
  }

  async function acaoBusca() {
    await D.dialogBusca(ed, (a) => irPara(a));
  }

  function acaoAjuda() {
    dialogo({ titulo: "Como usar", classe: "largo", corpo: el("div", { class: "ajuda-texto" },
      el("p", {}, "Ctrl+K abre a busca: digite o que quer fazer (\"rastrear\", \"exportar\", \"novo\") ou o que procura na rede "
        + "(cliente, equipamento, porta) e Enter."),
      el("p", {}, "Para fundir: clique numa porta e depois na porta de destino. Com Shift+clique você marca várias portas "
        + "seguidas de um módulo; o próximo clique funde todas em sequência (1→1, 2→2...)."),
      el("p", {}, "Arraste um equipamento pelo título ou pelo corpo para mudar de lugar. Arraste o fundo para mover a vista; a "
        + "roda do mouse dá zoom. Botão direito numa porta ou num equipamento abre o menu dele."),
      el("table", { class: "tabela" }, el("tbody", {},
        [["Ctrl+S", "Salvar no servidor"], ["Ctrl+Z / Ctrl+Y", "Desfazer / refazer"], ["Ctrl+K ou Ctrl+F", "Buscar comandos e na rede"],
          ["Ctrl+R", "Rastrear a porta escolhida"], ["Ctrl+D", "Duplicar o equipamento escolhido"], ["F5", "Pendências e capacidade"],
          ["P", "Mostrar / ocultar a potência"], ["I", "Inverter lado do equipamento escolhido"], ["+ / -", "Aproximar / afastar"],
          ["Esc", "Cancela a fusão em andamento e tira o destaque do rastreio"]]
          .map(([a, b]) => el("tr", {}, el("td", {}, el("kbd", {}, a)), el("td", {}, b)))))) });
  }

  // ------------------------------------------------------------ teclado
  function teclas(ev) {
    if (desmontado || !carregado || dialogoAberto() || paleta) return;
    const emCampo = /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) || ev.target.isContentEditable;
    const ctrl = ev.ctrlKey || ev.metaKey;
    const tecla = ev.key.toLowerCase();
    const atalho = (fn) => { ev.preventDefault(); fn(); };
    if (ctrl && tecla === "s") return atalho(() => salvar());
    if (ctrl && (tecla === "k" || tecla === "f" || tecla === "l")) return atalho(() => abrirPaleta());
    if (emCampo) return;
    if (ctrl && tecla === "z" && !ev.shiftKey) return atalho(desfazer);
    if (ctrl && (tecla === "y" || (tecla === "z" && ev.shiftKey))) return atalho(refazer);
    if (ctrl && tecla === "r") return atalho(acaoRastrear);
    if (ctrl && tecla === "d") return atalho(() => acaoDuplicar(selEq));
    if (ctrl) return;
    if (ev.key === "F5") return atalho(acaoPendencias);
    if (ev.key === "F1") return atalho(acaoAjuda);
    if (ev.key === "Escape") {
      if (est && (est.sel || est.lote.length)) return atalho(() => acao("ed_cancelar_selecao"));
      if (est && est.destaque.length) return atalho(() => acao("ed_limpar_destaque"));
      return;
    }
    if (tecla === "p") return atalho(() => acao("ed_alternar_potencia"));
    if (tecla === "i" && selEq) return atalho(() => acao("ed_inverter", { eq_id: selEq }));
    if (ev.key === "+" || ev.key === "=") return atalho(() => desenho.zoom(1.2));
    if (ev.key === "-") return atalho(() => desenho.zoom(1 / 1.2));
  }
  document.addEventListener("keydown", teclas);

  // ------------------------------------------------------------ fila de envio
  /** o que estava guardado subiu: o proximo salvar parte da versao nova */
  function aoEnviar(ev) {
    const d = ev.detail || {};
    if (desmontado || d.cid !== cid || d.did !== did) return;
    if (d.copia) { statusMsg("Alguém salvou este diagrama antes: o seu virou a cópia \"" + d.copia + "\"."); return; }
    if (!d.versao || d.versaoBase !== versao) return;
    versao = d.versao;
    statusMsg("Enviado ao servidor.");
    guardarRecuperacaoDepois();
  }
  fila.eventos.addEventListener("enviado", aoEnviar);

  /** o que ficou guardado aqui sem chegar no servidor vale mais: abre ele */
  async function abrirDados() {
    if (await fila.pendente(api, cid, did)) {
      await Promise.race([fila.enviar(api), new Promise((ok) => setTimeout(ok, 5000))]);
      const p = await fila.pendente(api, cid, did);
      if (p) return { conteudo: p.conteudo, versao: p.versaoBase, naFila: true };
    }
    return api.abrir(cid, did);
  }

  function desmontar() {
    if (desmontado) return;
    desmontado = true;
    clearTimeout(relogioRecuperacao);
    document.removeEventListener("keydown", teclas);
    fila.eventos.removeEventListener("enviado", aoEnviar);
    if (paleta) paleta.fechar();
    desenho.destruir();
  }

  // ------------------------------------------------------------ abrir
  try {
    const dados = await abrirDados();
    versao = dados.versao;
    const [c, k] = await Promise.all([dados.naFila ? ctx.cidade(cid).catch(() => null) : ctx.cidade(cid), nucleo.chamar("ed_constantes")]);
    cidade = c || { id: cid, titulo: cid };
    K = k;
    let conteudo = dados.conteudo;
    let alterado = false;
    let guardado = null;
    try {
      guardado = await recuperacao.ler(chaveRecuperacao());
      if (!guardado && (guardado = await recuperacao.ler(chaveAntiga()))) {
        await recuperacao.guardar(chaveRecuperacao(), guardado);
        await recuperacao.apagar(chaveAntiga());
      }
    } catch { guardado = null; }
    if (guardado && JSON.stringify(guardado.conteudo) !== JSON.stringify(conteudo)) {
      const outroSalvou = guardado.versao !== dados.versao;
      const r = await dialogo({ titulo: "Alterações não salvas",
        corpo: el("p", {}, `Este navegador guardou alterações deste diagrama que não chegaram no servidor (${quando(guardado.quando)}).`
          + (outroSalvou ? "\n\nAtenção: depois disso alguém salvou este diagrama no servidor. Se recuperar, ao salvar você escolhe "
            + "entre salvar por cima ou como cópia." : "") + "\n\nRecuperar essas alterações?"),
        botoes: [{ texto: "Descartar", valor: "descartar", perigo: true, esquerda: true }, { texto: "Recuperar", valor: "recuperar", primario: true }] });
      if (r === "recuperar") {
        conteudo = guardado.conteudo;
        alterado = true;
        versao = guardado.versao;
      } else if (r === "descartar") {
        await recuperacao.apagar(chaveRecuperacao());
      }
    } else if (guardado) {
      await recuperacao.apagar(chaveRecuperacao());
    }
    if (ctx.rotaAtiva && !ctx.rotaAtiva(rota)) {     // foi pra outra tela: nao troca o que esta no nucleo
      desmontar();
      return {};
    }
    aplicar(await nucleo.chamar("ed_abrir", { conteudo, did, alterado }), { enquadrar: true });
    carregado = true;
    btSalvar.disabled = false;
    if (dados.naFila) statusMsg("Este diagrama tem alterações guardadas neste navegador, aguardando envio ao servidor.");
    if (alterado) statusMsg("Alterações recuperadas deste navegador: salve para enviar ao servidor.");
    carregarLigados().catch(() => {});
  } catch (e) {
    desmontar();
    throw e;
  }

  return {
    alterado: () => !!(est && est.alterado),
    async podeSair() {
      if (!est || !est.alterado) return true;
      const r = await dialogo({ titulo: "Sair do diagrama",
        corpo: el("p", {}, "Você tem alterações que ainda não foram salvas.\n\nSalvar antes de sair?"),
        botoes: [{ texto: "Descartar", valor: "descartar", perigo: true, esquerda: true }, { texto: "Cancelar", valor: null },
          { texto: "Salvar", valor: "salvar", primario: true }] });
      if (r === "salvar") return salvar();
      if (r === "descartar") { await recuperacao.apagar(chaveRecuperacao()); return true; }
      return false;
    },
    desmontar,
    // para os testes
    _teste: { acao, salvar, gravarLigacao, get est() { return est; }, desenho, cliquePorta, irPara },
  };
}
