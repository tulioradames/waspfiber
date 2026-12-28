// W1.0: mapa da cidade - os locais (POP, CEO, CTO, Reserva Tecnica, Falha, Poste)
// no mapa e na lista, a ficha do escolhido e tudo o que da pra fazer com eles
// (o que a TelaInicio do programa de Windows faz com a cidade escolhida).
import { el, icone, botao, botaoIcone, menu, menuDe, confirmar, perguntar, avisar, mensagem,
  limpar, quantos, semAcento, baixar, escolherArquivos, base64ParaBytes, bytesParaBase64, creditos } from "../../ui.mjs";
import { criarMapa, limitesDaArea, iconePino, rotuloPino, dialogoLocal, buscarEndereco, rotuloTipo,
  semDiagrama, TIPOS_NO_POSTE, TIPOS_SEM_DIAGRAMA, COR_LOCAL, COR_TRACADO, COR_CABO, comprimento,
  distanciaTexto, formatarCoordenada, linkGoogleMaps } from "../../mapa.mjs";
import { categoriaDe, nomeGrupo, resolverPostes, noLugarDoPoste, dataHora, seloTipo, iconeTipo,
  textoErro } from "./comum.mjs";
import { botaoUsuario } from "./equipe.mjs";
import { dialogoCidade } from "./cidades.mjs";
import { dialogoNovoItem, dialogoObservacao, dialogoPoste, dialogoFotos, anexarFotos, verFoto,
  dialogoImportarKml, dialogoTracados, escolherCor, escolherDaLista, progresso } from "./dialogos.mjs";
import { lixeiraDaCidade } from "./lixeira.mjs";
import * as fila from "../../fila.mjs";
import { tracarRota } from "../editor/mapa-editor.mjs";

const ORDEM_TIPOS = ["POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE"];
const MAX_FOTOS_FICHA = 4;

export async function montarCidade(area, ctx, rota, anterior) {
  const api = ctx.api;
  const nucleo = ctx.nucleo;
  const cid = rota.cid;
  let vivo = true;
  let cidade = null;
  try { cidade = await ctx.cidade(cid); } catch (e) {
    area.append(telaErro("Não consegui abrir a cidade", textoErro(e), () => ctx.ir("#/")));
    return { desmontar() {} };
  }
  if (!cidade) {
    area.append(telaErro("Cidade não encontrada", "Ela pode ter sido excluída ou renomeada por outra pessoa.",
      () => ctx.ir("#/")));
    return { desmontar() {} };
  }
  const backbone = categoriaDe(cidade) === "backbone";
  document.title = cidade.titulo + " - WaspFiber";

  let itens = [];
  let tracados = [];
  let naFila = new Set();       // ids salvos sem conexao, aguardando envio
  let selId = null;
  let filtroTipo = "";
  let marcando = null;          // {item}: o proximo clique no mapa marca a localizacao
  let ocupado = 0;
  let primeiraVez = true;

  // ---------------------------------------------------------------- topo
  const tituloCidade = el("h1", { class: "titulo" }, cidade.titulo);
  const btEditar = botaoIcone("ellipsis", "Mais ações " + (backbone ? "do backbone" : "da cidade"),
    () => menuDe(btEditar, [
      { texto: backbone ? "Renomear backbone…" : "Editar cidade…", icone: "pencil", acao: () => editarGrupo() },
      { texto: "Atualizar (buscar de novo no servidor)", icone: "rotate-cw", acao: () => recarregar() },
      "-",
      { texto: "Importar diagrama (.wasp.json)…", icone: "file-plus", acao: () => importar(".json,.wasp.json") },
      { texto: "Importar KML/KMZ…", icone: "download", acao: () => importar(".kml,.kmz") },
      { texto: "Exportar KMZ", icone: "upload", acao: () => exportarKmz() },
      "-",
      { texto: "Lixeira…", icone: "trash-2", acao: async () => { if (await lixeiraDaCidade(ctx, cidade) && vivo) recarregar(); } },
      { texto: "Excluir " + (backbone ? "o backbone" : "a cidade") + "…", icone: "trash-2", perigo: true,
        acao: () => excluirGrupo() },
    ]));
  const topo = el("header", { class: "topo" },
    botaoIcone("arrow-left", "Voltar para as cidades", () => ctx.ir("#/")),
    el("a", { class: "marca-topo so-icone", href: "#/", title: "Início" },
      el("img", { src: "/site/icone.png?v=2", width: 28, height: 28, alt: "" })),
    el("nav", { class: "migalhas", "aria-label": "Caminho" },
      el("a", { href: "#/" }, backbone ? "Backbone" : "Cidades"), icone("chevron-right", "ic-14"),
      tituloCidade),
    btEditar,
    el("div", { class: "espaco" }),
    botao("Importar", () => importar(), "discreto", "download"),
    botao("Exportar KMZ", () => exportarKmz(), "discreto", "upload"),
    botao("Adicionar ao mapa", () => novoItem(), "primario", "plus"),
    botaoUsuario(ctx));
  topo.querySelector(".bt.discreto").title = "Importar KML, KMZ ou um diagrama .wasp.json";
  topo.querySelectorAll(".bt.discreto")[1].title = "Exportar locais e traçados para o Google Earth ou My Maps";

  // ---------------------------------------------------------------- mapa
  const noMapa = el("div", { class: "mapa-cidade" });
  const faixaMarcar = el("div", { class: "faixa-marcar", hidden: true });
  const avisoMapa = el("div", { class: "aviso-mapa", hidden: true });
  const btTracados = el("button", { type: "button", class: "bt-mapa", hidden: true, title: "Linhas importadas de KML ou KMZ",
    onclick: () => abrirTracados() }, icone("spline", "ic-16"), el("span", {}, "Traçados"));
  const btEnquadrar = el("button", { type: "button", class: "bt-mapa", title: "Enquadrar todos no mapa",
    onclick: () => enquadrar() }, icone("maximize-2", "ic-16"));
  const btBuscaEnd = el("button", { type: "button", class: "bt-mapa", title: "Procurar um endereço no mapa",
    onclick: () => procurarEndereco() }, icone("search", "ic-16"));
  const colunaMapa = el("section", { class: "coluna-mapa" }, noMapa, faixaMarcar, avisoMapa);

  // ---------------------------------------------------------------- lista
  const tituloLista = el("h2", {}, "Locais");
  const resumo = el("div", { class: "resumo-tipos" });
  const busca = el("input", { class: "campo busca", type: "search", placeholder: "Procurar nome, endereço, observação…",
    "aria-label": "Procurar nos locais", oninput: () => listar() });
  const lista = el("div", { class: "lista-locais", role: "listbox", tabindex: "0", "aria-label": "Locais da cidade" });
  const ficha = el("div", { class: "ficha", hidden: true });
  const painel = el("aside", { class: "painel-locais" },
    el("div", { class: "painel-cab" }, tituloLista, el("div", { class: "espaco" }),
      botaoIcone("folder-open", "Abrir o local escolhido (Enter)", () => selId && abrirItem(selId))),
    resumo,
    el("div", { class: "caixa-busca" }, icone("search", "ic-16"), busca),
    lista, ficha);
  const msgStatus = el("span", { class: "msg" }, "Carregando…");
  const rodape = el("footer", { class: "status" }, msgStatus,
    el("span", {}, "Duplo clique abre  ·  botão direito: ações  ·  ", el("kbd", {}, "/"), " procura"), creditos(ctx.VERSAO_WEB));
  area.append(topo, el("div", { class: "cidade-corpo" }, colunaMapa, painel), rodape);

  const { L, mapa, canto } = await criarMapa(noMapa);
  canto.prepend(btTracados, btBuscaEnd, btEnquadrar);
  const grupoLinhas = L.layerGroup().addTo(mapa);
  const grupoPinos = L.layerGroup().addTo(mapa);
  const pinos = new Map();          // id -> marker
  const CHAVE_VISTA = "waspfiber.vista." + cid;
  mapa.on("moveend", () => {
    const c = mapa.getCenter();
    sessionStorage.setItem(CHAVE_VISTA, JSON.stringify([c.lat, c.lng, mapa.getZoom()]));
  });
  mapa.on("click", (ev) => {
    if (marcando) { marcarAqui(ev.latlng.lat, ev.latlng.lng); return; }
  });
  mapa.on("contextmenu", (ev) => {
    if (marcando) return;
    const { lat, lng } = ev.latlng;
    menu(ev.originalEvent.clientX, ev.originalEvent.clientY, [
      { titulo: formatarCoordenada(lat, lng) },
      { texto: "Adicionar ao mapa aqui…", icone: "plus", acao: () => novoItem({ lat, lon: lng }) },
      { texto: "Copiar coordenada", icone: "copy", acao: () => copiar(formatarCoordenada(lat, lng)) },
      { texto: "Abrir no Google Maps", icone: "external-link", acao: () => window.open(linkGoogleMaps(lat, lng), "_blank", "noopener") },
    ]);
  });

  // ---------------------------------------------------------------- dados
  function item(id) { return itens.find((i) => i.id === id) || null; }
  function status(texto) { msgStatus.textContent = texto; }

  async function recarregar({ manterVista = true } = {}) {
    ocupado++;
    status("Carregando…");
    try {
      const [lista_, trs, guardados] = await Promise.all([api.diagramas(cid),
        api.tracados(cid).catch(() => []), fila.itens(api)]);
      if (!vivo) return;
      naFila = new Set(guardados.filter((g) => g.cid === cid).map((g) => g.did));
      itens = resolverPostes(lista_);
      tracados = trs || [];
      cidade.diagramas = itens.length;
    } catch (e) {
      if (!vivo) return;
      status("");
      if (!itens.length) {
        limpar(lista).append(el("div", { class: "estado-vazio pequeno" }, icone("cloud-off", "ic-24"),
          el("h3", {}, "Sem conexão com o servidor"), el("p", {}, textoErro(e)),
          botao("Tentar de novo", () => recarregar(), "primario", "rotate-cw")));
      } else avisar(textoErro(e), "erro");
      return;
    } finally {
      ocupado--;
    }
    if (selId && !item(selId)) selId = null;
    desenhar();
    listar();
    mostrarFicha();
    if (primeiraVez) {
      primeiraVez = false;
      vistaInicial();
    } else if (!manterVista) enquadrar();
    statusPadrao();
  }

  function statusPadrao() {
    const semGps = itens.filter((i) => !i.tem_coordenada && !i.erro).length;
    status(quantos(itens.length, "local", "locais") + (tracados.length ? "  ·  " + quantos(tracados.length, "traçado") : "")
      + (semGps ? "  ·  " + semGps + " sem localização no mapa" : ""));
  }

  function vistaInicial() {
    const voltouDoEditor = anterior && anterior.tela === "editor" && anterior.cid === cid;
    const guardada = sessionStorage.getItem(CHAVE_VISTA);
    if (voltouDoEditor && guardada) {
      try {
        const [lat, lon, z] = JSON.parse(guardada);
        mapa.setView([lat, lon], z, { animate: false });
      } catch { enquadrar(); }
    } else {
      enquadrar();
    }
    if (voltouDoEditor && anterior.did && item(anterior.did)) selecionar(anterior.did, { centralizar: true, rolar: true });
  }

  // ---------------------------------------------------------------- desenho do mapa
  function desenhar() {
    grupoPinos.clearLayers();
    grupoLinhas.clearLayers();
    pinos.clear();
    // tracados do KML (por baixo dos cabos entre locais)
    for (const tr of tracados) {
      const pts = (tr.pontos || []).map((p) => [p[0], p[1]]);
      if (pts.length < 2) continue;
      const cor = tr.cor || COR_TRACADO;
      L.polyline(pts, { color: "#0b0f14", weight: 6, opacity: 0.35, interactive: false }).addTo(grupoLinhas);
      const linha = L.polyline(pts, { color: cor, weight: 3, opacity: 0.95 }).addTo(grupoLinhas);
      linha.bindTooltip(el("span", {}, (tr.nome || "Traçado") + "  ·  " + distanciaTexto(comprimento(pts))),
        { sticky: true, className: "rotulo-pino" });
      linha.on("click", (ev) => { L.DomEvent.stop(ev); if (!marcando) menuTracado(tr, ev.originalEvent); });
      linha.on("contextmenu", (ev) => { L.DomEvent.stop(ev); menuTracado(tr, ev.originalEvent); });
    }
    // cabos entre locais (cada um uma vez)
    const titulos = new Map(itens.map((i) => [i.id, i.titulo]));
    const feitos = new Set();
    for (const i of itens) {
      for (const c of i.cabos || []) {
        const enl = c.enlace || {};
        const chave = [[i.id, c.id], [enl.diagrama, enl.cabo]].map((x) => x.join("|")).sort().join("~");
        if (feitos.has(chave) || (enl.rota || []).length < 2) continue;
        feitos.add(chave);
        const pts = enl.rota.map((p) => [p[0], p[1]]);
        L.polyline(pts, { color: "#0b0f14", weight: 7, opacity: 0.45, interactive: false }).addTo(grupoLinhas);
        const linha = L.polyline(pts, { color: COR_CABO, weight: 4, opacity: 1 }).addTo(grupoLinhas);
        const outro = titulos.get(enl.diagrama) || enl.titulo || "?";
        const metros = Number(enl.metros) || comprimento(pts);
        linha.bindTooltip(el("span", {}, (c.nome || "Cabo") + "  ·  " + (c.fibras || "?") + " fibras  ·  "
          + distanciaTexto(metros)), { sticky: true, className: "rotulo-pino" });
        const abrirCabo = (ev) => {
          L.DomEvent.stop(ev);
          if (marcando) return;
          menu(ev.originalEvent.clientX, ev.originalEvent.clientY, [
            { titulo: (c.nome || "Cabo") + "  ·  " + (c.fibras || "?") + " fibras  ·  " + distanciaTexto(metros) },
            { texto: "Abrir " + i.titulo, icone: "folder-open", acao: () => abrirItem(i.id) },
            { texto: "Abrir " + outro, icone: "folder-open", desativado: !item(enl.diagrama), acao: () => abrirItem(enl.diagrama) },
            "-",
            { texto: "Alterar traçado…", icone: "route", desativado: !item(enl.diagrama), acao: () => alterarRotaCabo(i, c) },
          ]);
        };
        linha.on("click", abrirCabo);
        linha.on("contextmenu", abrirCabo);
      }
    }
    // pinos: o que esta preso num poste (ou no mesmo lugar dele) e mostrado pelo pino do poste
    for (const i of itens) {
      if (i.poste || i.junto_de || !i.tem_coordenada || i.lat === null || i.lat === undefined) continue;
      const qtd = i.tipo === "POSTE" ? noLugarDoPoste(i).length : 0;
      const m = L.marker([i.lat, i.lon], { icon: iconePino(L, i.tipo, { qtd, escolhido: i.id === selId }),
        keyboard: false, riseOnHover: true, zIndexOffset: i.tipo === "POP" ? 500 : i.tipo === "POSTE" ? -200 : 0 });
      m.bindTooltip(rotuloDoPino(i), { direction: "right", className: "rotulo-pino", permanent: i.id === selId });
      m.on("click", (ev) => {
        L.DomEvent.stop(ev);
        if (marcando) { marcarAqui(i.lat, i.lon); return; }
        selecionar(i.id, { rolar: true });
      });
      m.on("dblclick", (ev) => { L.DomEvent.stop(ev); if (!marcando) abrirItem(i.id); });
      m.on("contextmenu", (ev) => {
        L.DomEvent.stop(ev);
        if (marcando) return;
        selecionar(i.id, { rolar: true });
        menu(ev.originalEvent.clientX, ev.originalEvent.clientY, acoesDoItem(i, true));
      });
      m.addTo(grupoPinos);
      pinos.set(i.id, m);
    }
    btTracados.hidden = !tracados.length;
    btTracados.lastChild.textContent = "Traçados (" + tracados.length + ")";
    const comLugar = itens.some((i) => i.tem_coordenada);
    avisoMapa.hidden = comLugar || !itens.length;
    limpar(avisoMapa).append(icone("map-pin", "ic-16"), el("span", {}, "Nenhum equipamento " + (backbone ? "deste backbone" : "desta cidade")
      + " tem localização ainda: escolha um na lista e use Marcar no mapa."));
  }

  function rotuloDoPino(i) {
    const no = rotuloPino(i.titulo, i.tipo);
    const qtd = i.tipo === "POSTE" ? noLugarDoPoste(i) : [];
    if (qtd.length) {
      no.append(el("span", { class: "rotulo-extra" }, qtd.slice(0, 4).map((e) => e.titulo).join(", ")
        + (qtd.length > 4 ? ", …" : "")));
    }
    return no;
  }

  function pinoDoItem(id) {
    const i = item(id);
    if (!i) return null;
    return pinos.get(i.poste || i.junto_de || i.id) || null;
  }

  function enquadrar() {
    const pts = [];
    for (const i of itens) if (i.tem_coordenada && i.lat !== null && i.lat !== undefined) pts.push([i.lat, i.lon]);
    for (const tr of tracados) for (const p of tr.pontos || []) pts.push([p[0], p[1]]);
    for (const i of itens) for (const c of i.cabos || []) for (const p of (c.enlace || {}).rota || []) pts.push([p[0], p[1]]);
    if (pts.length === 1) { mapa.setView(pts[0], 17); return; }
    if (pts.length) { mapa.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 17 }); return; }
    if (backbone) { mapa.setView([-14.2, -51.9], 4); return; }
    if (cidade.area) { mapa.fitBounds(limitesDaArea(L, cidade.area)); return; }
    // sem nenhum ponto: centraliza na propria cidade (busca pelo nome)
    buscarEndereco(cidade.titulo, 1).then((r) => {
      if (vivo && r.length && !itens.some((i) => i.tem_coordenada)) mapa.setView([r[0].lat, r[0].lon], 13);
    }).catch(() => {});
  }

  // ---------------------------------------------------------------- lista
  function partesDoItem(i) {
    const partes = [];
    if (i.poste && !i.erro) partes.push("no poste " + ((item(i.poste) || {}).titulo || "?"));
    else if (i.junto_de && !i.erro) partes.push("no mesmo lugar do poste " + ((item(i.junto_de) || {}).titulo || "?"));
    if (naFila.has(i.id)) partes.push("aguardando envio");
    if (i.erro) partes.push(i.erro);
    else if (i.tipo === "POSTE") {
      const no = noLugarDoPoste(i);
      partes.push(no.length ? quantos(no.length, "equipamento") + ": " + no.slice(0, 4).map((e) => e.titulo).join(", ")
        + (no.length > 4 ? ", …" : "") : "nenhum equipamento no poste");
      if (!i.tem_coordenada) partes.push("sem localização no mapa");
      if ((i.imagens || []).length) partes.push(quantos(i.imagens.length, "foto"));
    } else if (semDiagrama(i)) {
      const obs = String(i.observacao || "").trim().split(/\r?\n/);
      partes.push(obs[0] ? obs[0].slice(0, 60) + (obs[0].length > 60 || obs.length > 1 ? "…" : "") : "sem observação");
      if (!i.tem_coordenada && !i.poste) partes.push("sem localização no mapa");
      if ((i.imagens || []).length) partes.push(quantos(i.imagens.length, "foto"));
    } else {
      if (i.endereco) partes.push(i.endereco);
      partes.push(quantos(i.equipamentos || 0, "equipamento") + "  ·  " + quantos(i.fusoes || 0, "fusão", "fusões"));
      if (!i.tem_coordenada) partes.push("sem localização no mapa");
      if ((i.imagens || []).length) partes.push(quantos(i.imagens.length, "foto"));
    }
    return partes;
  }

  function visiveis() {
    const termo = semAcento(busca.value.trim());
    return itens.filter((i) => {
      if (filtroTipo === "SEMGPS") { if (i.tem_coordenada || i.erro) return false; }
      else if (filtroTipo && i.tipo !== filtroTipo) return false;
      if (!termo) return true;
      return semAcento([i.titulo, i.endereco, i.observacao, rotuloTipo(i.tipo)].join(" ")).includes(termo);
    });
  }

  function listar() {
    // resumo por tipo (clicar filtra a lista)
    limpar(resumo);
    const chip = (chave, rotulo, qtd, cor, aviso = false) => el("button", { type: "button",
      class: "chip" + (filtroTipo === chave ? " ativo" : "") + (aviso ? " aviso" : ""),
      title: chave ? "Mostrar só " + rotulo : "Mostrar todos",
      onclick: () => { filtroTipo = filtroTipo === chave ? "" : chave; listar(); } },
    cor ? el("span", { class: "ponto", style: { background: cor } }) : null, rotulo, el("b", {}, String(qtd)));
    if (itens.length) {
      resumo.append(chip("", "Todos", itens.length));
      for (const t of ORDEM_TIPOS) {
        const n = itens.filter((i) => i.tipo === t).length;
        if (n) resumo.append(chip(t, t === "RESERVA" ? "Reserva" : t === "FALHA" ? "Falha" : t === "POSTE" ? "Poste" : t, n, COR_LOCAL[t]));
      }
      const semGps = itens.filter((i) => !i.tem_coordenada && !i.erro).length;
      if (semGps) resumo.append(chip("SEMGPS", "Sem GPS", semGps, null, true));
    }
    tituloLista.textContent = "Locais";
    tituloLista.append(el("span", { class: "qtd" }, String(itens.length)));
    limpar(lista);
    if (!itens.length) {
      lista.append(el("div", { class: "estado-vazio pequeno" },
        el("span", { class: "icone-grande" }, icone("map-pin", "ic-24")),
        el("h3", {}, "Nenhum item " + (backbone ? "neste backbone" : "nesta cidade") + " ainda"),
        el("p", {}, "Adicione o POP, uma CEO ou uma CTO, ou importe um KML/KMZ do Google Earth."),
        botao("Adicionar ao mapa", () => novoItem(), "primario", "plus"),
        botao("Importar KML / KMZ", () => importar(".kml,.kmz"), "", "download")));
      return;
    }
    const vis = visiveis();
    if (!vis.length) {
      lista.append(el("div", { class: "vazio" }, "Nenhum local com esse filtro."));
      return;
    }
    const frag = document.createDocumentFragment();
    for (const i of vis) {
      const partes = partesDoItem(i);
      const quando = dataHora(i.modificado) + (i.alterado_por ? "  ·  por " + i.alterado_por : "");
      const mais = botaoIcone("ellipsis", "Ações de " + i.titulo, (ev) => {
        ev.stopPropagation();
        selecionar(i.id);
        menuDe(mais, acoesDoItem(i));
      });
      mais.tabIndex = -1;
      frag.append(el("div", { class: "item-local" + (i.id === selId ? " sel" : "") + (i.erro ? " com-erro" : ""),
        role: "option", "aria-selected": i.id === selId ? "true" : "false", dados: { id: i.id },
        onclick: () => selecionar(i.id, { centralizar: true }),
        ondblclick: (ev) => { if (!ev.target.closest(".bi")) abrirItem(i.id); },
        oncontextmenu: (ev) => { ev.preventDefault(); selecionar(i.id); menu(ev.clientX, ev.clientY, acoesDoItem(i)); } },
      iconeTipo(i.tipo),
      el("div", { class: "meio" },
        el("div", { class: "linha-nome" }, el("span", { class: "nome" }, i.titulo), seloTipo(i.tipo)),
        el("div", { class: "sub" }, partes.join("  ·  ")),
        el("div", { class: "sub fraco" }, quando)),
      mais));
    }
    lista.append(frag);
  }

  lista.addEventListener("keydown", (ev) => {
    const vis = visiveis();
    if (!vis.length) return;
    const k = vis.findIndex((i) => i.id === selId);
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      const prox = vis[Math.max(0, Math.min(vis.length - 1, k + (ev.key === "ArrowDown" ? 1 : -1)))] || vis[0];
      selecionar(prox.id, { centralizar: true, rolar: true });
    } else if (ev.key === "Enter" && selId) {
      ev.preventDefault();
      abrirItem(selId);
    } else if (ev.key === "Home" || ev.key === "End") {
      ev.preventDefault();
      selecionar(vis[ev.key === "Home" ? 0 : vis.length - 1].id, { centralizar: true, rolar: true });
    } else if ((ev.key === "F10" && ev.shiftKey) || ev.key === "ContextMenu") {
      ev.preventDefault();
      const linha = lista.querySelector(".item-local.sel");
      const i = item(selId);
      if (linha && i) { const r = linha.getBoundingClientRect(); menu(r.left + 40, r.bottom, acoesDoItem(i)); }
    }
  });

  // ---------------------------------------------------------------- escolher
  function selecionar(id, { centralizar = false, rolar = false } = {}) {
    const antes = selId;
    selId = id;
    for (const linha of lista.querySelectorAll(".item-local")) {
      const sim = linha.dataset.id === id;
      linha.classList.toggle("sel", sim);
      linha.setAttribute("aria-selected", sim ? "true" : "false");
      if (sim && rolar) linha.scrollIntoView({ block: "nearest" });
    }
    // pino: o escolhido fica com o nome sempre a mostra
    for (const pid of new Set([antes && (pinoId(antes)), id && pinoId(id)])) {
      if (!pid) continue;
      const m = pinos.get(pid);
      const p = item(pid);
      if (!m || !p) continue;
      const escolhido = pid === pinoId(id);
      m.setIcon(iconePino(L, p.tipo, { qtd: p.tipo === "POSTE" ? noLugarDoPoste(p).length : 0, escolhido }));
      m.unbindTooltip();
      m.bindTooltip(rotuloDoPino(p), { direction: "right", className: "rotulo-pino", permanent: escolhido });
      m.setZIndexOffset(escolhido ? 2000 : p.tipo === "POP" ? 500 : p.tipo === "POSTE" ? -200 : 0);
    }
    if (centralizar) {
      const m = pinoDoItem(id);
      if (m) {
        const ll = m.getLatLng();
        const dentro = mapa.getBounds().pad(-0.12).contains(ll);
        if (!dentro) mapa.panTo(ll);
      }
    }
    mostrarFicha();
  }

  function pinoId(id) {
    const i = item(id);
    return i ? (i.poste || i.junto_de || i.id) : null;
  }

  // ---------------------------------------------------------------- ficha
  function mostrarFicha() {
    const i = item(selId);
    limpar(ficha);
    ficha.hidden = !i;
    if (!i) return;
    const linhas = [];
    const linhaFicha = (rotulo, ...valor) => el("div", { class: "ficha-linha" }, el("span", { class: "rotulo-ficha" }, rotulo),
      el("span", { class: "valor-ficha" }, ...valor));
    if (i.endereco) linhas.push(linhaFicha("Endereço", i.endereco));
    if (i.tem_coordenada && i.lat !== null && i.lat !== undefined) {
      linhas.push(linhaFicha("Coordenada", el("span", { class: "mono" }, formatarCoordenada(i.lat, i.lon)),
        botaoIcone("copy", "Copiar coordenada", () => copiar(formatarCoordenada(i.lat, i.lon)), "mini"),
        botaoIcone("external-link", "Abrir no Google Maps", () => window.open(linkGoogleMaps(i.lat, i.lon), "_blank", "noopener"), "mini")));
    } else if (!i.poste) {
      linhas.push(linhaFicha("Coordenada", el("button", { type: "button", class: "link", onclick: () => marcarNoMapa(i) },
        "Sem localização: marcar no mapa")));
    }
    if (!semDiagrama(i) && !i.erro) {
      linhas.push(linhaFicha("Diagrama", quantos(i.equipamentos || 0, "equipamento") + "  ·  "
        + quantos(i.fusoes || 0, "fusão", "fusões") + ((i.cabos || []).length ? "  ·  " + quantos(i.cabos.length, "cabo") + " para outros locais" : "")));
    }
    if (i.poste || i.junto_de) {
      const p = item(i.poste || i.junto_de);
      if (p) {
        linhas.push(linhaFicha("Poste", el("button", { type: "button", class: "link", onclick: () => abrirPoste(p) },
          p.titulo), i.poste ? " (a localização é a do poste)" : " (mesmo lugar, sem vínculo)"));
      }
    }
    if (i.tipo === "POSTE") {
      const no = noLugarDoPoste(i);
      linhas.push(linhaFicha("No poste", no.length ? el("span", { class: "lista-no-poste" }, no.map((e) =>
        el("button", { type: "button", class: "chip pequeno", onclick: () => selecionar(e.id, { rolar: true }),
          ondblclick: () => abrirItem(e.id) }, el("span", { class: "ponto", style: { background: COR_LOCAL[e.tipo] } }), e.titulo)))
        : "nenhum equipamento"));
    }
    if (i.erro) linhas.push(linhaFicha("Problema", el("span", { class: "texto-erro" }, i.erro)));
    linhas.push(linhaFicha("Alterado", dataHora(i.modificado) + (i.alterado_por ? "  ·  por " + i.alterado_por : "")));
    const obs = String(i.observacao || "").trim();
    const imagens = i.imagens || [];
    const fotos = el("div", { class: "ficha-fotos" });
    imagens.slice(0, MAX_FOTOS_FICHA).forEach((im, k) => {
      const img = el("img", { alt: im.nome || "foto", hidden: true });
      fotos.append(el("button", { type: "button", class: "foto-mini", title: (im.nome || "foto") + " (clique abre)",
        onclick: () => verFoto(api, imagens, k) }, img));
      api.urlDaImagem(im.mini || im.id).then((u) => { img.src = u; img.hidden = false; }).catch(() => {});
    });
    if (imagens.length > MAX_FOTOS_FICHA) {
      fotos.append(el("button", { type: "button", class: "foto-mini mais", onclick: () => abrirFotos(i) }, "+" + (imagens.length - MAX_FOTOS_FICHA)));
    }
    fotos.append(el("button", { type: "button", class: "foto-mini anexar", title: "Anexar foto",
      onclick: () => anexarRapido(i) }, icone("image-plus", "ic-20")));
    const principal = i.tipo === "POSTE" ? botao("Equipamentos do poste", () => abrirPoste(i), "primario", "utility-pole")
      : semDiagrama(i) ? botao("Fotos e observação", () => abrirFotos(i), "primario", "image")
        : botao("Abrir diagrama", () => abrirItem(i.id), "primario", "folder-open");
    const mais = botaoIcone("ellipsis", "Mais ações", () => menuDe(mais, acoesDoItem(i)));
    ficha.append(
      el("div", { class: "ficha-cab" }, iconeTipo(i.tipo),
        el("div", { class: "meio" }, el("div", { class: "nome" }, i.titulo), el("div", { class: "sub" }, rotuloTipo(i.tipo))),
        botaoIcone("x", "Fechar a ficha", () => { selecionar(null); })),
      el("div", { class: "ficha-linhas" }, linhas),
      el("div", { class: "ficha-obs" },
        el("div", { class: "ficha-sub" }, "Observação",
          botaoIcone("pencil", "Editar observação", () => editarObservacao(i), "mini")),
        obs ? el("div", { class: "texto-obs", title: obs }, obs)
          : el("button", { type: "button", class: "link", onclick: () => editarObservacao(i) }, "Adicionar observação")),
      el("div", { class: "ficha-sub" }, "Fotos" + (imagens.length ? " (" + imagens.length + ")" : ""),
        imagens.length ? el("button", { type: "button", class: "link", onclick: () => abrirFotos(i) }, "ver todas") : null),
      fotos,
      el("div", { class: "ficha-acoes" }, principal,
        botao(i.tem_coordenada && !i.poste ? "Mover no mapa" : "Marcar no mapa", () => marcarNoMapa(i), "", "map-pin"),
        mais));
  }

  // ---------------------------------------------------------------- acoes
  function acoesDoItem(i, doMapa = false) {
    const temPostes = itens.some((x) => x.tipo === "POSTE");
    return [
      { titulo: rotuloTipo(i.tipo) + "  ·  " + i.titulo },
      i.tipo === "POSTE" ? { texto: "Equipamentos do poste…", icone: "utility-pole", acao: () => abrirPoste(i) }
        : semDiagrama(i) ? null : { texto: "Abrir diagrama", icone: "folder-open", atalho: "Enter", acao: () => abrirItem(i.id) },
      { texto: "Fotos e observação…", icone: "image", acao: () => abrirFotos(i) },
      { texto: "Editar observação…", icone: "message-square-text", acao: () => editarObservacao(i) },
      "-",
      { texto: i.tem_coordenada && !i.poste ? "Mover no mapa" : "Marcar no mapa", icone: "map-pin", acao: () => marcarNoMapa(i) },
      { texto: "Editar localização e endereço…", icone: "map", acao: () => editarLocal(i) },
      i.poste ? { texto: "Tirar do poste", icone: "unlink", acao: () => tirarDoPoste(i) }
        : TIPOS_NO_POSTE.includes(i.tipo) && i.junto_de ? { texto: "Prender no poste " + ((item(i.junto_de) || {}).titulo || ""),
          icone: "link", acao: () => colocarNoPoste(i, item(i.junto_de)) }
          : TIPOS_NO_POSTE.includes(i.tipo) && temPostes ? { texto: "Colocar num poste…", icone: "utility-pole",
            acao: () => colocarNoPoste(i) } : null,
      i.tem_coordenada && !doMapa ? { texto: "Mostrar no mapa", icone: "locate-fixed", acao: () => mostrarNoMapa(i) } : null,
      "-",
      { texto: "Renomear…", icone: "pencil", acao: () => renomearItem(i) },
      { texto: "Excluir…", icone: "trash-2", perigo: true, acao: () => excluirItem(i) },
    ];
  }

  function mostrarNoMapa(i) {
    const m = pinoDoItem(i.id);
    if (m) mapa.setView(m.getLatLng(), Math.max(mapa.getZoom(), 17));
  }

  function abrirItem(id) {
    const i = item(id);
    if (!i) return;
    if (i.tipo === "POSTE") return abrirPoste(i);
    if (semDiagrama(i)) return abrirFotos(i);
    ctx.ir("#/cidade/" + encodeURIComponent(cid) + "/d/" + encodeURIComponent(id));
  }

  async function abrirFotos(i, anexarAgora = false) {
    if (selId !== i.id) selecionar(i.id, { centralizar: true, rolar: true });
    await dialogoFotos(api, cid, i, { anexarAgora, aoMudar: (imgs) => itemMudou(i.id, { imagens: imgs }) });
  }

  async function anexarRapido(i) {
    const arquivos = await escolherArquivos("image/jpeg,image/png,.jpg,.jpeg,.png", true);
    if (!arquivos.length) return;
    status("Enviando " + quantos(arquivos.length, "foto") + "…");
    try {
      const imgs = await anexarFotos(api, cid, i.id, arquivos, status);
      if (imgs) { itemMudou(i.id, { imagens: imgs }); avisar("Foto anexada. Já está no servidor para todos verem.", "ok"); }
    } catch (e) {
      avisar("Não deu para anexar: " + textoErro(e), "erro");
    }
    statusPadrao();
  }

  function itemMudou(id, campos) {
    const i = item(id);
    if (!i) return;
    Object.assign(i, campos);
    const rolagem = lista.scrollTop;
    listar();
    lista.scrollTop = rolagem;
    if (selId === id) mostrarFicha();
  }

  async function editarObservacao(i) {
    let vista = Object.assign({}, i);        // a observacao que a pessoa esta vendo
    let rascunho = null;
    for (;;) {
      const texto = await dialogoObservacao(vista, rascunho);
      if (texto === null) return;
      try {
        let r;
        try { r = await api.observacaoLocal(cid, i.id, texto, vista.versao_extra ?? null); } catch (e) {
          // o arquivo e o mesmo das fotos: se so uma foto mudou, o texto que ela viu ainda vale
          if (e.status !== 409 || (e.extra.observacao || "") !== (vista.observacao || "")) throw e;
          r = await api.observacaoLocal(cid, i.id, texto, e.extra.versao_atual);
        }
        itemMudou(i.id, { observacao: r.observacao, observacao_por: r.observacao_por, observacao_em: r.observacao_em, versao_extra: r.versao_extra });
        avisar("Observação salva.", "ok");
        return;
      } catch (e) {
        if (e.status !== 409) { ctx.erro(e, "Observação"); return; }
        rascunho = texto;
        vista = Object.assign({}, vista, { observacao: e.extra.observacao, observacao_por: e.extra.observacao_por,
          observacao_em: e.extra.observacao_em, versao_extra: e.extra.versao_atual });
      }
    }
  }

  async function renomearItem(i) {
    const nome = await perguntar("Renomear", "Novo nome " + (i.tipo === "POSTE" ? "do poste" : "do " + rotuloTipo(i.tipo)) + ":",
      i.titulo, { obrigatorio: true });
    if (!nome || !nome.trim() || nome.trim() === i.titulo) return;
    try {
      await api.renomearDiagrama(cid, i.id, nome.trim());
      avisar("Renomeado para " + nome.trim() + ".", "ok");
      await recarregar();
    } catch (e) { ctx.erro(e, "Renomear"); }
  }

  async function excluirItem(i) {
    const noPoste = i.tipo === "POSTE" ? (i.no_poste || []) : [];
    const avisoPoste = noPoste.length ? "\n\n" + quantos(noPoste.length, "equipamento preso nele", "equipamentos presos nele")
      + " ficam no lugar onde o poste está, sem o vínculo." : "";
    if (!(await confirmar("Excluir", "Excluir " + (i.tipo === "FALHA" ? "a " : "o ") + rotuloTipo(i.tipo) + " \"" + i.titulo
        + "\"?\n\nVai pra lixeira do servidor (dá pra restaurar em ⋯ > Lixeira)." + avisoPoste,
    { sim: "Excluir", perigo: true }))) return;
    try {
      try {
        await api.excluirDiagrama(cid, i.id, i.versao || null);
      } catch (e) {
        if (e.status !== 409) throw e;
        const quem = (e.extra || {}).alterado_por;
        if (!(await confirmar("Excluir", "Outra pessoa" + (quem ? " (" + quem + ")" : "") + " alterou \"" + i.titulo
            + "\" depois que a lista foi carregada.\n\nExcluir mesmo assim?", { sim: "Excluir", perigo: true }))) {
          await recarregar();
          return;
        }
        await api.excluirDiagrama(cid, i.id, null);
      }
      // solta depois (se a exclusao for cancelada, nada mudou), na coordenada do poste
      for (const e of noPoste) {
        const preso = item(e.id);
        if (preso) await gravarLocal(preso.id, (l) => (l.poste && l.poste !== i.id ? l : Object.assign(l, { poste: "" },
          preso.lat !== null && preso.lat !== undefined ? { lat: preso.lat, lon: preso.lon } : {})));
      }
      await fila.comTrava(() => fila.tirar(api, cid, i.id));
      if (selId === i.id) selId = null;
      avisar(rotuloTipo(i.tipo) + " " + i.titulo + " foi pra lixeira.", "ok");
    } catch (e) {
      ctx.erro(e, "Excluir");
    }
    await recarregar();
  }

  /** abre o diagrama no servidor, muda o "local" e salva (409: tenta de novo com o que esta la) */
  async function gravarLocal(did, mudar) {
    let ultimo = null;
    for (let tentativa = 0; tentativa < 3; tentativa++) {
      const d = await api.abrir(cid, did);
      const atual = await nucleo.chamar("normalizar_local", { local: (d.conteudo || {}).local || {} });
      const novo = mudar(Object.assign({}, atual)) || atual;
      const conteudo = await nucleo.chamar("definir_local", { conteudo: d.conteudo, local: novo });
      try {
        return await api.salvar(cid, did, conteudo, d.versao);
      } catch (e) {
        ultimo = e;
        if (e.status !== 409) throw e;
      }
    }
    const quem = ((ultimo || {}).extra || {}).alterado_por;
    throw new Error("Outra pessoa" + (quem ? " (" + quem + ")" : "") + " está salvando este diagrama agora. "
      + "Tente de novo em alguns segundos.");
  }

  async function moverPosteJunto(poste, lat, lon) {
    // o servidor ja mostra os equipamentos na coordenada nova do poste; grava nela
    // tambem, pra quem usa programa antigo / KML
    for (const e of poste.no_poste || []) {
      try { await gravarLocal(e.id, (l) => Object.assign(l, { lat, lon })); } catch (erro) { console.warn(erro); }
    }
  }

  async function marcarNoMapa(i) {
    if (i.poste) {
      const p = item(i.poste);
      if (!(await confirmar("Localização", "Este equipamento está preso no poste " + (p ? p.titulo : "?")
          + ": a localização dele é a do poste (mexa o poste para mudar).\n\nTirar do poste para marcar outro lugar?",
      { sim: "Tirar do poste e marcar" }))) return;
    }
    marcando = { item: i };
    noMapa.classList.add("marcando");
    limpar(faixaMarcar).append(icone("crosshair", "ic-16"),
      el("span", {}, "Clique no mapa para marcar a localização de ", el("b", {}, i.titulo), "."),
      el("kbd", {}, "Esc"), el("span", { class: "fraco" }, " cancela"),
      botao("Cancelar", () => pararDeMarcar(), "pequeno"));
    faixaMarcar.hidden = false;
    if (i.tem_coordenada && i.lat !== null && i.lat !== undefined && !i.poste) {
      if (!mapa.getBounds().contains([i.lat, i.lon])) mapa.panTo([i.lat, i.lon]);
    }
    noMapa.focus();
  }

  function pararDeMarcar() {
    marcando = null;
    noMapa.classList.remove("marcando");
    faixaMarcar.hidden = true;
  }

  async function marcarAqui(lat, lon) {
    const i = marcando && item(marcando.item.id);
    pararDeMarcar();
    if (!i) return;
    status("Gravando a localização de " + i.titulo + "…");
    try {
      await gravarLocal(i.id, (l) => Object.assign(l, { lat, lon, poste: "" }));
      if (i.tipo === "POSTE") await moverPosteJunto(i, lat, lon);
      avisar("Localização de " + i.titulo + " gravada.", "ok");
    } catch (e) {
      ctx.erro(e, "Marcar no mapa");
    }
    await recarregar();
    selecionar(i.id, { centralizar: true, rolar: true });
  }

  function referencias(menos) {
    return itens.filter((x) => x.id !== menos && x.tem_coordenada && !x.poste && !x.junto_de)
      .map((x) => ({ lat: x.lat, lon: x.lon, tipo: x.tipo, titulo: x.titulo }));
  }

  async function editarLocal(i) {
    let d;
    status("Abrindo a localização de " + i.titulo + "…");
    try { d = await api.abrir(cid, i.id); } catch (e) { statusPadrao(); ctx.erro(e, "Localização"); return; }
    const local = Object.assign({}, (d.conteudo || {}).local || {});
    if (!local.cidade) local.cidade = cidade.titulo;
    if (local.poste) {
      const p = item(local.poste);
      if (!(await confirmar("Localização", "Este equipamento está preso no poste " + (p ? p.titulo : "?")
          + ": a localização dele é a do poste.\n\nTirar do poste para escolher outro lugar?",
      { sim: "Tirar do poste", nao: "Manter no poste" }))) return;
      local.poste = "";
    }
    let novo;
    try {
      novo = await dialogoLocal(local, { nucleo, titulo: "Localização - " + i.titulo,
        marcadores: referencias(i.id), area: cidade.area });
    } catch (e) { ctx.erro(e, "Localização"); return; } finally { statusPadrao(); }
    if (!novo) return;
    try {
      // a versao lida antes do dialogo: se alguem salvou nesse meio tempo, grava por cima so o local
      await gravarLocal(i.id, (l) => Object.assign(l, novo));
      if (i.tipo === "POSTE" && novo.lat !== null) await moverPosteJunto(i, novo.lat, novo.lon);
      avisar("Localização de " + novo.nome + " gravada.", "ok");
    } catch (e) { ctx.erro(e, "Localização"); }
    await recarregar();
    selecionar(i.id, { centralizar: true, rolar: true });
  }

  async function colocarNoPoste(i, poste = null) {
    if (!i || !TIPOS_NO_POSTE.includes(i.tipo)) return false;
    if (!poste) {
      const postes = itens.filter((x) => x.tipo === "POSTE").map((p) => ({ id: p.id, tipo: "POSTE", texto: p.titulo,
        sub: p.tem_coordenada ? quantos(noLugarDoPoste(p).length, "equipamento") : "sem localização" }));
      if (!postes.length) { avisar("Esta cidade ainda não tem nenhum poste."); return false; }
      const id = await escolherDaLista("Colocar num poste", "Em qual poste fica " + rotuloTipo(i.tipo) + " " + i.titulo + "?", postes);
      poste = id ? item(id) : null;
      if (!poste) return false;
    }
    try {
      await gravarLocal(i.id, (l) => Object.assign(l, { poste: poste.id },
        poste.tem_coordenada ? { lat: poste.lat, lon: poste.lon } : {}));
      avisar(i.titulo + " está no poste " + poste.titulo + ".", "ok");
    } catch (e) { ctx.erro(e, "Colocar num poste"); return false; }
    await recarregar();
    selecionar(i.id, { centralizar: true, rolar: true });
    return true;
  }

  async function tirarDoPoste(i, { listar: relistar = true } = {}) {
    if (!i || !i.poste) return false;
    try {
      await gravarLocal(i.id, (l) => Object.assign(l, { poste: "" },
        i.lat !== null && i.lat !== undefined ? { lat: i.lat, lon: i.lon } : {}));
      avisar(i.titulo + " saiu do poste (ficou no mesmo lugar).", "ok");
    } catch (e) { ctx.erro(e, "Tirar do poste"); return false; }
    if (relistar) await recarregar();
    return true;
  }

  async function abrirPoste(poste) {
    for (;;) {
      poste = item(poste.id) || poste;
      if (selId !== poste.id) selecionar(poste.id, { centralizar: true, rolar: true });
      const acao = await dialogoPoste(poste, itens);
      if (!acao) return;
      if (acao[0] === "abrir") return abrirItem(acao[1]);
      if (acao[0] === "novo") return novoItem(null, poste.id);
      if (acao[0] === "vincular") await colocarNoPoste(item(acao[1]), poste);
      else if (acao[0] === "tirar") await tirarDoPoste(item(acao[1]));
    }
  }

  // ---------------------------------------------------------------- novo item
  async function novoItem(ponto = null, posteFixo = "") {
    const postes = itens.filter((i) => i.tipo === "POSTE").map((p) => ({ id: p.id, titulo: p.titulo }));
    const r = await dialogoNovoItem(cidade, itens.map((i) => i.titulo), postes, posteFixo);
    if (!r) return;
    let local = { tipo: r.tipo, nome: r.nome, cidade: cidade.titulo };
    const poste = r.poste ? item(r.poste) : null;
    if (poste) {
      local.poste = poste.id;
      if (poste.tem_coordenada) Object.assign(local, { lat: poste.lat, lon: poste.lon });
    } else if (ponto) {
      Object.assign(local, { lat: ponto.lat, lon: ponto.lon });
    }
    if (r.marcar && !poste) {
      const marcado = await dialogoLocal(local, { nucleo, titulo: "Localização - " + r.nome,
        marcadores: referencias(null), area: cidade.area, textoOk: "Usar esta localização" });
      if (marcado) local = marcado;
    }
    let criado;
    try {
      const conteudo = await nucleo.chamar("rede_nova", { local });
      criado = await api.criarDiagrama(cid, local.nome || r.nome, conteudo);
    } catch (e) {
      ctx.erro(e, "Adicionar ao mapa");
      return;
    }
    if (r.obs) {
      try { await api.observacaoLocal(cid, criado.id, r.obs); } catch (e) {
        mensagem("Observação", "O item foi criado, mas a observação não foi gravada:\n" + textoErro(e), "aviso");
      }
    }
    if (TIPOS_SEM_DIAGRAMA.includes(r.tipo)) {
      // sem diagrama de fusao: fica no mapa, ja escolhido
      avisar(rotuloTipo(r.tipo) + " " + (local.nome || r.nome) + " criado.", "ok");
      await recarregar();
      selecionar(criado.id, { centralizar: true, rolar: true });
      return;
    }
    ctx.ir("#/cidade/" + encodeURIComponent(cid) + "/d/" + encodeURIComponent(criado.id));
  }

  // ---------------------------------------------------------------- importar
  async function importar(aceitar = ".kml,.kmz,.json") {
    const [arq] = await escolherArquivos(aceitar);
    if (!arq) return;
    const nome = arq.name.toLowerCase();
    if (nome.endsWith(".kml") || nome.endsWith(".kmz")) return importarKml(arq);
    return importarDiagrama(arq);
  }

  async function importarDiagrama(arq) {
    let conteudo;
    try {
      conteudo = await nucleo.chamar("importar_rede", { texto: await arq.text() });
    } catch (e) {
      mensagem("Importar diagrama", arq.name + "\n\n" + textoErro(e), "erro");
      return;
    }
    const local = Object.assign({}, conteudo.local || {});
    const nome = String(local.nome || "").trim() || arq.name.split(".")[0];
    if (!local.cidade) {
      local.cidade = cidade.titulo;
      conteudo = await nucleo.chamar("definir_local", { conteudo, local });
    }
    try {
      const criado = await api.criarDiagrama(cid, nome, conteudo);
      avisar("Importado: " + nome, "ok");
      ctx.ir("#/cidade/" + encodeURIComponent(cid) + "/d/" + encodeURIComponent(criado.id));
    } catch (e) { ctx.erro(e, "Importar diagrama"); }
  }

  let importando = false;
  async function importarKml(arq) {
    let dados;
    status("Lendo " + arq.name + "…");
    try {
      const bytes = new Uint8Array(await arq.arrayBuffer());
      dados = await nucleo.chamar("kml_ler", { dados_b64: bytesParaBase64(bytes), nome: arq.name });
    } catch (e) {
      statusPadrao();
      mensagem("Importar KML/KMZ", arq.name + "\n\n" + textoErro(e), "erro");
      return null;
    }
    statusPadrao();
    if (!dados.pontos.length && !dados.linhas.length) {
      mensagem("Importar KML/KMZ", "Não há pontos nem linhas neste arquivo"
        + (dados.poligonos ? " (só " + quantos(dados.poligonos, "área") + ", que o WaspFiber não usa)" : "") + ".", "info");
      return null;
    }
    const usados = new Set(itens.map((i) => String(i.titulo || "").trim().toLowerCase()));
    const escolha = await dialogoImportarKml(dados, usados);
    if (!escolha) return null;
    const plano = await nucleo.chamar("kml_plano", { dados, escolha,
      itens: itens.map((i) => ({ id: i.id, tipo: i.tipo, titulo: i.titulo, lat: i.lat ?? null, lon: i.lon ?? null })),
      tracados_atuais: tracados, cidade: cidade.titulo });
    const r = await executarImportacao(arq.name, plano);
    return r;
  }

  async function executarImportacao(nomeArquivo, plano) {
    const fila = plano.fila;
    const novos = {};                // "novo:<chave>" -> id criado
    const prog = progresso("Importando " + nomeArquivo, fila.length + (plano.tracados.length ? 1 : 0));
    importando = true;
    let criados = 0, nPostes = 0, nTr = 0, parou = "";
    const falhas = [];
    try {
      for (let k = 0; k < fila.length; k++) {
        if (prog.cancelado) { parou = "Cancelado no meio: o que já foi criado ficou."; break; }
        const f = fila[k];
        prog.passo(k, rotuloTipo(f.tipo) + "  ·  " + f.nome);
        const local = Object.assign({}, f.local);
        if (String(local.poste || "").startsWith("novo:")) {
          local.poste = novos[local.poste] || "";
          if (!local.poste) delete local.poste;
        }
        try {
          const conteudo = await nucleo.chamar("rede_nova", { local });
          const criado = await api.criarDiagrama(cid, f.nome, conteudo);
          criados++;
          if (f.tipo === "POSTE") novos["novo:" + f.chave] = criado.id;
          else if (local.poste) nPostes++;
        } catch (e) {
          if (e.semConexao || e.status === 401) { parou = textoErro(e); break; }
          falhas.push(f.nome + ": " + textoErro(e));
        }
      }
      if (plano.tracados.length && !parou && !prog.cancelado) {
        prog.passo(fila.length, "Traçados (" + plano.tracados.length + ")");
        try {
          for (let i = 0; i < plano.tracados.length; i += 200) {
            const r = await api.adicionarTracados(cid, plano.tracados.slice(i, i + 200));
            nTr += (r.adicionados || []).length;
          }
        } catch (e) { falhas.push("Traçados: " + textoErro(e)); }
      }
    } finally {
      prog.fechar();
      importando = false;
    }
    await recarregar({ manterVista: false });
    const partes = [quantos(criados, "item criado", "itens criados") + " no mapa"];
    if (nPostes) partes.push(quantos(nPostes, "equipamento") + " presos em postes");
    if (plano.tracados.length) partes.push(quantos(nTr, "traçado"));
    if (plano.pulados) partes.push(plano.pulados + " pulados (nome que já existia)");
    let texto = partes.join("\n");
    if (parou) texto += "\n\nParou: " + parou;
    if (falhas.length) texto += "\n\nNão entraram (" + falhas.length + "):\n" + falhas.slice(0, 12).join("\n");
    mensagem("Importar KML/KMZ", texto, falhas.length || parou ? "aviso" : "ok");
    return { criados, tracados: nTr, pulados: plano.pulados, falhas };
  }

  // ---------------------------------------------------------------- exportar
  async function exportarKmz() {
    const titulos = new Map(itens.map((i) => [i.id, i.titulo]));
    const lista_ = itens.map((i) => ({ tipo: i.tipo, nome: i.titulo, lat: i.tem_coordenada ? i.lat : null,
      lon: i.tem_coordenada ? i.lon : null, obs: i.observacao || "", endereco: i.endereco || "",
      poste: titulos.get(i.poste || "") || "", no_poste: (i.no_poste || []).map((e) => e.titulo) }));
    let r;
    try {
      r = await nucleo.chamar("kml_exportar", { titulo: cidade.titulo, itens: lista_, tracados, formato: "kmz" });
    } catch (e) { ctx.erro(e, "Exportar KMZ"); return; }
    const nomeArq = (cidade.titulo.replace(/[\\/:*?"<>|]+/g, "-").trim() || "WaspFiber") + ".kmz";
    baixar(nomeArq, base64ParaBytes(r.dados), "application/vnd.google-earth.kmz");
    let texto = quantos(r.itens, "item", "itens") + " e " + quantos(r.tracados, "traçado") + " em " + nomeArq + ".";
    if (r.sem_local) texto += "\n\n" + r.sem_local + " sem localização no mapa ficaram de fora.";
    mensagem("Exportar KMZ", texto + "\n\nAbre no Google Earth, no My Maps e no geoGRID.", "ok");
  }

  // ---------------------------------------------------------------- tracados
  function menuTracado(tr, ev) {
    menu(ev.clientX, ev.clientY, [
      { titulo: (tr.nome || "Traçado") + "  ·  " + distanciaTexto(comprimento(tr.pontos)) },
      tr.pasta ? { texto: tr.pasta, icone: "folder-open", desativado: true } : null,
      tr.obs ? { texto: tr.obs.split("\n")[0].slice(0, 70), icone: "message-square-text", desativado: true } : null,
      "-",
      { texto: "Alterar traçado…", icone: "route", acao: () => alterarTracado(tr) },
      { texto: "Renomear…", icone: "pencil", acao: () => renomearTracado(tr) },
      { texto: "Mudar a cor…", icone: "layers", acao: () => corTracados([tr]) },
      { texto: "Todos os traçados…", icone: "list", acao: () => abrirTracados() },
      "-",
      { texto: "Excluir traçado", icone: "trash-2", perigo: true, acao: () => excluirTracados([tr]) },
    ]);
  }

  /** os locais da cidade, pra servir de referencia ao mexer numa linha */
  function locaisDeReferencia(menos = []) {
    return itens.filter((i) => !menos.includes(i.id) && !i.poste && !i.junto_de && i.tem_coordenada && i.lat !== null && i.lat !== undefined)
      .map((i) => ({ lat: i.lat, lon: i.lon, tipo: i.tipo, titulo: i.titulo }));
  }

  async function alterarTracado(tr) {
    try {
      const r = await tracarRota(null, null, tr.pontos, undefined, { titulo: "Alterar traçado: " + (tr.nome || "Traçado"),
        cor: tr.cor || COR_TRACADO, outros: locaisDeReferencia() });
      if (!r || JSON.stringify(r.pontos) === JSON.stringify(tr.pontos.map((p) => [p[0], p[1]]))) return false;
      tracados = await api.alterarTracado(cid, tr.id, { pontos: r.pontos });
      if (!vivo) return true;
      desenhar();
      avisar("Traçado alterado.", "ok");
      return true;
    } catch (e) { ctx.erro(e, "Alterar traçado"); return false; }
  }

  /** mexe na rota de um cabo entre locais e grava (com a metragem) nos dois diagramas */
  async function alterarRotaCabo(i, c) {
    const TITULO = "Alterar traçado";
    const idB = c.enlace.diagrama;
    const enlaceDe = (doc, cabo, outroDid, outroCabo) => {
      const enl = ((doc.conteudo.equipamentos || []).find((e) => e.id === cabo) || {}).enlace;
      return enl && enl.diagrama === outroDid && enl.cabo === outroCabo ? enl : null;
    };
    const naoLigado = () => mensagem(TITULO, "Este cabo não está mais ligado nos dois locais. "
      + "Abra o diagrama e ligue o cabo de novo.", "aviso");
    // so o enlace muda: se alguem salvou o diagrama no meio, poe a rota na versao nova
    async function gravar(did, doc, cabo, outroDid, outroCabo, pontos, metros) {
      for (let vez = 0; ; vez++) {
        const enl = enlaceDe(doc, cabo, outroDid, outroCabo);
        if (!enl) return false;
        Object.assign(enl, { rota: pontos, metros });
        try { await api.salvar(cid, did, doc.conteudo, doc.versao); return true; } catch (e) {
          if (e.status !== 409 || vez >= 2) throw e;
          doc = await api.abrir(cid, did);
        }
      }
    }
    let gravou = false;
    try {
      const [docA, docB] = await Promise.all([api.abrir(cid, i.id), api.abrir(cid, idB)]);
      const enlA = enlaceDe(docA, c.id, idB, c.enlace.cabo);
      const enlB = enlaceDe(docB, c.enlace.cabo, i.id, c.id);
      if (!enlA || !enlB) { naoLigado(); return false; }
      const antesB = { rota: enlB.rota || [], metros: enlB.metros };
      const ponta = (did, doc) => {
        const noMapa = item(did) || {};
        const local = doc.conteudo.local || {};
        const temLugar = noMapa.lat !== null && noMapa.lat !== undefined;
        return { lat: temLugar ? noMapa.lat : local.lat, lon: temLugar ? noMapa.lon : local.lon,
          tipo: noMapa.tipo || local.tipo, titulo: noMapa.titulo || local.nome || did };
      };
      const origem = ponta(i.id, docA);
      const destino = ponta(idB, docB);
      if ([origem.lat, destino.lat].some((v) => v === null || v === undefined)) {
        mensagem(TITULO, "Os dois locais precisam estar marcados no mapa.", "aviso");
        return false;
      }
      const rotaA = (enlA.rota || []).map((p) => [p[0], p[1]]);
      // a rota de A comeca em A; se veio ao contrario (dado antigo), desvira
      const aqui = [origem.lat, origem.lon];
      if (rotaA.length >= 2 && comprimento([rotaA[0], aqui]) > comprimento([rotaA[rotaA.length - 1], aqui])) rotaA.reverse();
      const r = await tracarRota(origem, destino, rotaA, undefined, {
        titulo: TITULO + ": " + (c.nome || "cabo") + " (" + origem.titulo + " → " + destino.titulo + ")",
        outros: locaisDeReferencia([i.id, idB]) });
      const mesma = (x, y) => JSON.stringify(x) === JSON.stringify(y);
      // sem mudanca, so grava se os dois locais estiverem com rotas diferentes (conserta)
      if (!r || (mesma(r.pontos, rotaA) && (mesma(antesB.rota, rotaA) || mesma([...antesB.rota].reverse(), rotaA)))) return false;
      const okB = await gravar(idB, docB, c.enlace.cabo, i.id, c.id, [...r.pontos].reverse(), r.metros);
      gravou = okB;
      if (!okB) { naoLigado(); return false; }
      let okA = false;
      let falha = null;
      try { okA = await gravar(i.id, docA, c.id, idB, c.enlace.cabo, r.pontos, r.metros); } catch (e) {
        falha = e;
        // a resposta pode ter se perdido depois de gravar
        const agora = e.semConexao ? await api.abrir(cid, i.id).catch(() => null) : null;
        okA = !!agora && mesma((enlaceDe(agora, c.id, idB, c.enlace.cabo) || {}).rota, r.pontos);
      }
      if (!okA) {
        // o segundo local nao gravou: o primeiro volta ao tracado de antes
        try {
          await gravar(idB, await api.abrir(cid, idB), c.enlace.cabo, i.id, c.id, antesB.rota, antesB.metros);
        } catch {
          mensagem(TITULO, "O traçado novo foi gravado só em " + destino.titulo + ". Quando a conexão voltar, "
            + "abra Alterar traçado neste cabo de novo e confirme.", "aviso");
          return false;
        }
        if (falha) throw falha;
        naoLigado();
        return false;
      }
      avisar("Traçado alterado: " + distanciaTexto(r.metros) + ".", "ok");
      return true;
    } catch (e) { ctx.erro(e, TITULO); return false; } finally {
      if (gravou && vivo) await recarregar();
    }
  }

  async function renomearTracado(tr) {
    const nome = await perguntar("Renomear traçado", "Nome do traçado:", tr.nome || "", { obrigatorio: true });
    if (!nome || nome.trim() === tr.nome) return false;
    try {
      tracados = await api.alterarTracado(cid, tr.id, { nome: nome.trim() });
      desenhar();
      return true;
    } catch (e) { ctx.erro(e, "Renomear traçado"); return false; }
  }

  async function corTracados(lista_) {
    const cor = await escolherCor(lista_.length === 1 ? "Cor do traçado " + (lista_[0].nome || "") : "Cor de " + quantos(lista_.length, "traçado"),
      lista_[0].cor || COR_TRACADO);
    if (!cor) return false;
    try {
      for (const tr of lista_) tracados = await api.alterarTracado(cid, tr.id, { cor });
      desenhar();
      return true;
    } catch (e) { ctx.erro(e, "Cor do traçado"); return false; }
  }

  async function excluirTracados(lista_) {
    if (!lista_.length) return false;
    const texto = lista_.length === 1 ? "Excluir o traçado \"" + (lista_[0].nome || "") + "\"?" : "Excluir " + lista_.length + " traçados?";
    if (!(await confirmar("Excluir traçado", texto + "\n\n(vai pra Lixeira: dá pra restaurar)", { sim: "Excluir", perigo: true }))) return false;
    try {
      tracados = await api.removerTracados(cid, lista_.map((t) => t.id));
      desenhar();
      statusPadrao();
      return true;
    } catch (e) { ctx.erro(e, "Excluir traçado"); return false; }
  }

  function abrirTracados() {
    return dialogoTracados(cidade, () => tracados, {
      ver: (lista_) => {
        const pts = lista_.flatMap((t) => t.pontos.map((p) => [p[0], p[1]]));
        if (pts.length) mapa.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 18 });
      },
      renomear: renomearTracado,
      cor: corTracados,
      excluir: excluirTracados,
    });
  }

  // ---------------------------------------------------------------- cidade
  async function editarGrupo() {
    // o mesmo dialogo da tela inicial (estado + municipio); aqui so o nome se for backbone
    if (backbone) {
      const nome = await perguntar("Renomear backbone", "Novo nome do backbone:", cidade.nome || cidade.titulo, { obrigatorio: true });
      if (!nome || !nome.trim() || nome.trim() === cidade.nome) return;
      try {
        const g = await api.renomearCidade(cid, nome.trim(), "");
        aplicarGrupo(g);
      } catch (e) { ctx.erro(e, "Renomear backbone"); }
      return;
    }
    const r = await dialogoCidade(ctx, cidade);
    if (!r || (r.nome === cidade.nome && r.uf === cidade.uf)) return;
    try {
      const g = await api.renomearCidade(cid, r.nome, r.uf);
      aplicarGrupo(g);
    } catch (e) { ctx.erro(e, "Editar cidade"); }
  }

  function aplicarGrupo(g) {
    Object.assign(cidade, g || {});
    tituloCidade.textContent = cidade.titulo;
    document.title = cidade.titulo + " - WaspFiber";
    ctx.cidades = null;
    avisar("Nome alterado.", "ok");
  }

  async function excluirGrupo() {
    const qtd = itens.length;
    const nome = nomeGrupo(cidade);
    const ele = nome.startsWith("o ");
    if (!(await confirmar("Excluir", "Excluir " + nome + " " + cidade.titulo
        + (qtd ? " e " + (qtd === 1 ? "o 1 item" : "os " + qtd + " itens") + " do mapa " + (ele ? "dele" : "dela") : "")
        + "?\n\n" + (ele ? "Ele" : "Ela") + " sai da lista de todo mundo da empresa e vai pra lixeira do servidor "
        + "(dá pra restaurar pela Lixeira, na tela inicial).", { sim: "Excluir", perigo: true }))) return;
    try {
      await api.excluirCidade(cid);
      ctx.cidades = null;
      avisar(cidade.titulo + " foi pra lixeira.", "ok");
      ctx.ir("#/");
    } catch (e) { ctx.erro(e, "Excluir"); }
  }

  async function procurarEndereco() {
    const texto = await perguntar("Procurar no mapa", "Endereço ou lugar:", "", { obrigatorio: true,
      dica: "Ex.: Rua Maciel Pinheiro, 100" });
    if (!texto || !texto.trim()) return;
    const consulta = backbone || semAcento(texto).includes(semAcento(cidade.nome || "")) ? texto : texto + ", " + cidade.titulo;
    try {
      const r = await buscarEndereco(consulta, 6);
      if (!r.length) { avisar("Nenhum lugar encontrado com esse endereço."); return; }
      let escolhido = r[0];
      if (r.length > 1) {
        const id = await escolherDaLista("Procurar no mapa", r.length + " lugares encontrados:",
          r.map((x, k) => ({ id: String(k), texto: x.descricao })), { textoOk: "Ir" });
        if (id === null) return;
        escolhido = r[Number(id)];
      }
      mapa.setView([escolhido.lat, escolhido.lon], 18);
      const alvo = L.circleMarker([escolhido.lat, escolhido.lon], { radius: 10, color: "#e8590c", weight: 3, fillOpacity: 0.15 }).addTo(mapa);
      setTimeout(() => alvo.remove(), 6000);
    } catch (e) { avisar(textoErro(e), "erro"); }
  }

  function copiar(texto) {
    navigator.clipboard.writeText(texto).then(() => avisar("Copiado: " + texto, "ok"),
      () => avisar("Não consegui copiar.", "erro"));
  }

  // ---------------------------------------------------------------- teclado
  function teclas(ev) {
    if (document.querySelector(".veu, .menu")) return;
    if (ev.key === "Escape" && marcando) { ev.preventDefault(); pararDeMarcar(); return; }
    const emCampo = /^(INPUT|TEXTAREA|SELECT)$/.test((ev.target || {}).tagName || "");
    if (ev.key === "/" && !emCampo) { ev.preventDefault(); busca.focus(); busca.select(); }
    else if (ev.key === "Escape" && emCampo && ev.target === busca && busca.value) { busca.value = ""; listar(); }
  }
  document.addEventListener("keydown", teclas);
  const aoEnviar = (ev) => { if (vivo && !importando && ev.detail && ev.detail.cid === cid) recarregar(); };
  fila.eventos.addEventListener("enviado", aoEnviar);

  noMapa.tabIndex = 0;
  await recarregar();

  return {
    desmontar() {
      vivo = false;
      document.removeEventListener("keydown", teclas);
      fila.eventos.removeEventListener("enviado", aoEnviar);
      try { mapa.remove(); } catch { /* ja foi */ }
    },
    podeSair() {
      if (!importando) return true;
      return confirmar("Importando", "A importação ainda está em andamento. Sair agora para no meio (o que já foi criado fica).",
        { sim: "Sair mesmo assim" });
    },
    selecionar(did) { if (item(did)) selecionar(did, { centralizar: true, rolar: true }); },
    // usado pelos testes
    _estado: () => ({ itens, tracados, selId, pinos: pinos.size }),
    _importar: executarImportacao,
    _alterarTracado: alterarTracado,
    _editarObservacao: editarObservacao,
    _alterarRotaCabo: alterarRotaCabo,
  };
}

function telaErro(titulo, texto, voltar) {
  return el("div", { class: "tela-cheia" }, el("h2", {}, titulo), el("p", { class: "ajuda" }, texto),
    botao("Voltar ao início", voltar, "primario", "arrow-left"));
}
