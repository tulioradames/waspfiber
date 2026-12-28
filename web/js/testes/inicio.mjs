// W1.0: testes da tela inicial e do mapa da cidade (rodam no teste.html, contra o
// servidor de teste semeado pelo teste_web.py).
import { resolverPostes, nomeLocalSugerido, noLugarDoPoste } from "../telas/inicio/comum.mjs";
import { tipoDaImagem } from "../telas/inicio/dialogos.mjs";
import { dialogoEquipe } from "../telas/inicio/equipe.mjs";
import { comprimento, dialogoLocal } from "../mapa.mjs";

const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function ate(condicao, ms = 15000) {
  const fim = Date.now() + ms;
  while (Date.now() < fim) {
    try { const r = condicao(); if (r) return r; } catch { /* ainda nao */ }
    await esperar(50);
  }
  return null;
}

async function pngDeTeste(cor = "#00776b") {
  const c = new OffscreenCanvas(40, 30);
  const g = c.getContext("2d");
  g.fillStyle = cor;
  g.fillRect(0, 0, 40, 30);
  return new Uint8Array(await (await c.convertToBlob({ type: "image/png" })).arrayBuffer());
}

async function carregarCss() {
  // sem o CSS o mapa da janela de rota fica com altura zero
  await Promise.all(["app", "inicio", "editor"].map((n) => new Promise((ok) => {
    const l = document.createElement("link");
    Object.assign(l, { rel: "stylesheet", href: new URL(`../../css/${n}.css`, import.meta.url).href, onload: ok, onerror: ok });
    document.head.append(l);
  })));
}

export async function rodar({ checar, nucleo, api, dados }) {
  await carregarCss();
  const cid = dados.cidade;

  // ------------------------------------------------ ponte_mapa: coordenadas
  const c1 = await nucleo.chamar("coordenada", { texto: "-7.2307, -35.8811" });
  checar(c1.ponto && Math.abs(c1.ponto[0] + 7.2307) < 1e-6, "ponte_mapa: lê coordenada decimal", c1);
  const c2 = await nucleo.chamar("coordenada", { texto: "7°13'50.5\"S 35°52'52.0\"W" });
  checar(c2.ponto && Math.abs(c2.ponto[1] + 35.8811) < 1e-3 && c2.dms.includes("S"), "ponte_mapa: lê DMS do Google Earth", c2);
  const c3 = await nucleo.chamar("coordenada", { texto: "https://www.google.com/maps/place/x/@-7.1,-35.2,17z/data=!3d-7.2307!4d-35.8811" });
  checar(c3.ponto && Math.abs(c3.ponto[0] + 7.2307) < 1e-6, "ponte_mapa: lê link do Google Maps (ponto, não o centro)", c3);
  const c4 = await nucleo.chamar("coordenada", { texto: "rua sem número" });
  checar(c4.ponto === null, "ponte_mapa: texto que não é coordenada -> null");
  const loc = await nucleo.chamar("normalizar_local", { local: { tipo: "POP", poste: "x", lat: "-7.1", lon: "-35" } });
  checar(loc.poste === "" && loc.lat === -7.1, "ponte_mapa: normalizar_local (POP não vai em poste)", loc);

  // ------------------------------------------------ ponte_mapa: KMZ ida e volta
  const itensKml = [
    { tipo: "POSTE", nome: "Poste K1", lat: -7.24, lon: -35.89, no_poste: ["CTO K1"] },
    { tipo: "CTO", nome: "CTO K1", lat: -7.24, lon: -35.89, poste: "Poste K1", obs: "na esquina" },
    { tipo: "CEO", nome: "CEO K1", lat: -7.241, lon: -35.891, endereco: "Rua A, 1" },
    { tipo: "FALHA", nome: "Sem lugar", lat: null, lon: null },
  ];
  const trsKml = [{ nome: "Rota K", pontos: [[-7.24, -35.89], [-7.25, -35.9], [-7.26, -35.9]], cor: "#d62f2f", pasta: "Backbone" }];
  const exp = await nucleo.chamar("kml_exportar", { titulo: "Teste & <KML>", itens: itensKml, tracados: trsKml, formato: "kmz" });
  checar(exp.itens === 3 && exp.sem_local === 1 && exp.tracados === 1 && atob(exp.dados).startsWith("PK"),
    "ponte_mapa: kml_exportar gera KMZ (zip) e conta o que ficou de fora", { itens: exp.itens, sem_local: exp.sem_local });
  const lido = await nucleo.chamar("kml_ler", { dados_b64: exp.dados, nome: "teste.kmz" });
  const cto = lido.pontos.find((p) => p.nome === "CTO K1");
  checar(lido.titulo === "Teste & <KML>" && lido.pontos.length === 3 && lido.linhas.length === 1,
    "ponte_mapa: kml_ler lê de volta o KMZ exportado", { titulo: lido.titulo, pontos: lido.pontos.length });
  checar(cto && cto.tipo === "CTO" && cto.poste === "Poste K1" && cto.desc === "na esquina",
    "ponte_mapa: KMZ guarda tipo, poste e observação", cto);
  checar(lido.linhas[0].cor === "#d62f2f" && lido.linhas[0].pontos.length === 3, "ponte_mapa: KMZ guarda a cor e os pontos do traçado", lido.linhas[0]);
  checar(lido.grupos.length === 3 && lido.grupos.every((g) => g.length === 4), "ponte_mapa: kml_ler agrupa por pasta", lido.grupos);
  const kmlTexto = await nucleo.chamar("kml_exportar", { titulo: "T", itens: itensKml, tracados: [], formato: "kml" });
  checar(atob(kmlTexto.dados).startsWith("<?xml"), "ponte_mapa: kml_exportar também gera KML puro");
  let erroKml = "";
  try { await nucleo.chamar("kml_ler", { dados_b64: btoa("isto nao e kml"), nome: "x.kml" }); } catch (e) { erroKml = e.message; }
  checar(erroKml.length > 0 && !erroKml.includes("interno"), "ponte_mapa: arquivo que não é KML dá erro claro", erroKml);

  const repetidos = { pontos: [1, 2, 3].map((n) => ({ nome: "CTO", lat: -7 - n / 100, lon: -35, pasta: "P", tipo: "CTO", endereco: "", desc: "", poste: "", no_poste: [] })), linhas: [] };
  const planoRep = await nucleo.chamar("kml_plano", { dados: repetidos, escolha: { grupos: { P: "CTO" }, pular: true }, itens: [],
    tracados_atuais: [], cidade: "" });
  checar(planoRep.fila.length === 3 && planoRep.pulados === 0, "ponte_mapa: nome repetido dentro do arquivo não é pulado", planoRep.pulados);

  // plano de importacao: postes primeiro, CTO presa no poste novo, pular repetidos
  const escolha = { grupos: Object.fromEntries(lido.grupos.map((g) => [g[0], "AUTO"])), tracados: true, pular: true };
  const plano = await nucleo.chamar("kml_plano", { dados: lido, escolha, itens: [{ id: "x", tipo: "CEO", titulo: "CEO K1" }],
    tracados_atuais: [], cidade: "Campina Grande - PB" });
  checar(plano.fila.length === 2 && plano.fila[0].tipo === "POSTE" && plano.fila[1].local.poste === "novo:" + plano.fila[0].chave,
    "ponte_mapa: kml_plano cria o poste antes e prende a CTO nele", plano.fila.map((f) => [f.tipo, f.nome, f.local.poste || ""]));
  checar(plano.pulados === 1 && plano.tracados.length === 1, "ponte_mapa: kml_plano pula nome que já existe", { pulados: plano.pulados });
  const plano2 = await nucleo.chamar("kml_plano", { dados: lido, escolha, itens: [], tracados_atuais: plano.tracados, cidade: "" });
  checar(plano2.tracados.length === 0 && plano2.pulados === 1, "ponte_mapa: o mesmo traçado importado de novo não duplica");

  // ------------------------------------------------ regras da tela (JS)
  const fake = resolverPostes([
    { id: "p", tipo: "POSTE", titulo: "Poste 1", lat: -7, lon: -35, tem_coordenada: true },
    { id: "a", tipo: "CTO", titulo: "A", poste: "p", lat: -8, lon: -36, tem_coordenada: true },
    { id: "b", tipo: "CEO", titulo: "B", lat: -7.000001, lon: -35.000001, tem_coordenada: true },
    { id: "c", tipo: "POP", titulo: "C", poste: "p", lat: -7.1, lon: -35, tem_coordenada: true },
  ]);
  checar(fake[1].lat === -7 && fake[0].no_poste.length === 1 && fake[2].junto_de === "p" && fake[3].poste === "",
    "resolverPostes: preso fica no lugar do poste, perto vira junto_de, POP não vai em poste");
  checar(noLugarDoPoste(fake[0]).length === 2, "noLugarDoPoste: presos + no mesmo lugar");
  checar(nomeLocalSugerido("CTO", ["CTO 01", "cto 02"]) === "CTO 03" && nomeLocalSugerido("RESERVA", []) === "Reserva 01",
    "nomeLocalSugerido: próximo número livre");
  checar(Math.round(comprimento([[0, 0], [0, 1]])) === 111195, "comprimento: haversine");

  // ------------------------------------------------ API: cidades, municipios, equipe
  const cidades = await api.cidades();
  const cg = cidades.find((c) => c.id === cid);
  checar(cg && cg.diagramas === 7 && cidades.some((c) => c.categoria === "backbone"), "API: cidades (com o backbone)", cidades.map((c) => c.titulo));
  const ufs = await api.ufs();
  checar(Array.isArray(ufs) && ufs.includes("PB"), "API: estados atendidos", ufs.length);
  const muns = await api.municipios("PB");
  checar(muns.some((m) => m.nome === "Campina Grande" && m.bbox && m.bbox.length === 4), "API: municípios da PB com bbox", muns.length);
  const pedidos = await api.pedidos();
  checar(pedidos.some((p) => p.email === "nova@testeweb.com.br"), "API: pedidos de acesso (gestor)", pedidos.map((p) => p.email));
  const usuarios = await api.usuarios();
  checar(usuarios.some((u) => u.login === "tecnico@testeweb.com.br"), "API: equipe", usuarios.map((u) => u.login));
  const comTec = await api.definirTecnicos(cid, ["tecnico@testeweb.com.br"]);
  checar((comTec.tecnicos || []).includes("tecnico@testeweb.com.br"), "API: técnicos da cidade");
  await api.definirTecnicos(cid, []);

  // ------------------------------------------------ API: itens do mapa
  const lista = resolverPostes(await api.diagramas(cid));
  const poste = lista.find((i) => i.tipo === "POSTE");
  checar(lista.length === 7 && poste && poste.no_poste.some((e) => e.titulo === "CTO-01"),
    "API: itens da cidade com o poste e a CTO presa nele", lista.map((i) => i.tipo + ":" + i.titulo));
  const conteudo = await nucleo.chamar("rede_nova", { local: { tipo: "RESERVA", nome: "Reserva Teste Web", cidade: "Campina Grande - PB",
    lat: -7.235, lon: -35.885 } });
  const criado = await api.criarDiagrama(cid, "Reserva Teste Web", conteudo);
  checar(criado && criado.id && criado.versao, "API: cria item no mapa com rede_nova", criado);
  const obs = await api.observacaoLocal(cid, criado.id, "Sobra de 30 m no poste");
  checar(obs.observacao === "Sobra de 30 m no poste" && obs.observacao_por, "API: observação do local", obs);
  const aberto = await api.abrir(cid, criado.id);
  const movido = await nucleo.chamar("definir_local", { conteudo: aberto.conteudo, local: { lat: -7.2361, lon: -35.8862, endereco: "Rua B, 2" } });
  const salvo = await api.salvar(cid, criado.id, movido, aberto.versao);
  let conflito = 0;
  try { await api.salvar(cid, criado.id, movido, aberto.versao); } catch (e) { conflito = e.status; }
  checar(salvo.versao && conflito === 409, "API: salvar o local e 409 com versão velha", { conflito });
  const aberto2 = await api.abrir(cid, criado.id);
  const noPoste = await nucleo.chamar("definir_local", { conteudo: aberto2.conteudo, local: { poste: poste.id } });
  await api.salvar(cid, criado.id, noPoste, aberto2.versao);
  const depois = resolverPostes(await api.diagramas(cid));
  const reserva = depois.find((i) => i.id === criado.id);
  const posteDepois = depois.find((i) => i.id === poste.id);
  checar(reserva.poste === poste.id && reserva.lat === posteDepois.lat && reserva.endereco === "Rua B, 2"
    && posteDepois.no_poste.some((e) => e.id === criado.id), "API: reserva presa no poste fica no lugar dele",
  { poste: reserva.poste, lat: reserva.lat });
  const png = await pngDeTeste();
  checar(tipoDaImagem(png) === "png" && tipoDaImagem(new Uint8Array([0xff, 0xd8, 0xff, 0])) === "jpg"
    && tipoDaImagem(new Uint8Array([1, 2, 3])) === null, "fotos: reconhece JPG e PNG pela assinatura");
  const enviada = await api.enviarImagem(png, "image/png");
  const mini = await api.enviarImagem(await pngDeTeste("#e2702a"), "image/png");
  const imgs = await api.anexarImagemLocal(cid, criado.id, { id: enviada.id, mini: mini.id, nome: "teste.png", quando: "2026-12-22 10:00" });
  checar(imgs.length === 1 && imgs[0].mini === mini.id && imgs[0].por, "API: anexa foto ao local", imgs);
  const url = await api.urlDaImagem(mini.id);
  checar(url.startsWith("blob:"), "API: imagem com o token vira blob:");
  const semImgs = await api.removerImagemLocal(cid, criado.id, enviada.id);
  checar(semImgs.length === 0, "API: remove a foto");
  await api.renomearDiagrama(cid, criado.id, "Reserva Renomeada");
  const ren = (await api.diagramas(cid)).find((i) => i.id === criado.id);
  checar(ren.titulo === "Reserva Renomeada", "API: renomear item");
  let conflitoExcluir = 0;
  try { await api.excluirDiagrama(cid, criado.id, "versao-velha"); } catch (e) { conflitoExcluir = e.status; }
  await api.excluirDiagrama(cid, criado.id, ren.versao);
  const semEle = await api.diagramas(cid);
  checar(conflitoExcluir === 409 && !semEle.some((i) => i.id === criado.id), "API: excluir com versao_base (409 se mudou)");

  const add = await api.adicionarTracados(cid, [{ nome: "Rota Teste", pontos: [[-7.23, -35.88], [-7.24, -35.89]], cor: "#1e88e5", obs: "", pasta: "" }]);
  const tid = add.adicionados[0];
  let trs = await api.alterarTracado(cid, tid, { nome: "Rota Nova", cor: "#43a047" });
  const tr = trs.find((t) => t.id === tid);
  checar(tr && tr.nome === "Rota Nova" && tr.cor === "#43a047", "API: traçado renomeado e com cor nova", tr);
  trs = await api.removerTracados(cid, [tid]);
  checar(!trs.some((t) => t.id === tid), "API: remove traçado");

  // ------------------------------------------------ dialogo Localizacao
  let erroLocal = "";
  const prom = dialogoLocal({ tipo: "CTO", nome: "CTO X", cidade: "Campina Grande - PB", lat: -7.23, lon: -35.88, obs: "o",
    poste: "" }, { nucleo, titulo: "Localização - CTO X", marcadores: [{ lat: -7.231, lon: -35.881, tipo: "POP", titulo: "POP" }] })
    .catch((e) => { erroLocal = String(e && e.stack || e); return "erro"; });
  const dlg = await ate(() => document.querySelector(".dialogo.local .leaflet-container .pino") || (erroLocal ? "erro" : null));
  checar(dlg && dlg !== "erro", "dialogo Localização abre com o mapa e o pino", erroLocal);
  if (dlg && dlg !== "erro") {
    const coord = document.querySelector(".dialogo.local input.mono");
    coord.value = "-7.2401, -35.8902";
    coord.dispatchEvent(new Event("input"));
    await esperar(600);
    document.querySelector(".dialogo.local .dialogo-pe [data-primario]").click();
  }
  const resLocal = await prom;
  checar(resLocal && resLocal.lat === -7.2401 && resLocal.obs === "o" && resLocal.nome === "CTO X",
    "dialogo Localização devolve o local com a coordenada colada", resLocal);

  // ------------------------------------------------ a tela de verdade
  const mod = await import("../telas/inicio.mjs");
  const raiz = document.createElement("div");
  Object.assign(raiz.style, { position: "fixed", left: "0", top: "0", width: "1280px", height: "800px", display: "flex",
    flexDirection: "column", background: "#fff", zIndex: "1" });
  document.body.append(raiz);
  const erros = [];
  let destino = "";
  const ctx = {
    api, nucleo, VERSAO_WEB: "W1.0",
    ir(h) { destino = h; },
    get eu() { return api.info || {}; },
    ehGestor: () => true,
    sair() {},
    erro(e) { erros.push(String((e && e.message) || e)); },
    cidades: null,
    async cidade(id) {
      if (!ctx.cidades || !ctx.cidades.some((c) => c.id === id)) ctx.cidades = await api.cidades();
      return ctx.cidades.find((c) => c.id === id) || null;
    },
  };
  let tela = null;
  try {
    localStorage.setItem("waspfiber.inicio.aba", "cidade");
    tela = await mod.montar(raiz, ctx, { tela: "inicio" }, null);
    const linhas = await ate(() => raiz.querySelectorAll(".linha-grupo").length ? raiz.querySelectorAll(".linha-grupo") : null);
    checar(linhas && [...linhas].some((l) => l.textContent.includes("Campina Grande")), "tela inicial: lista a cidade");
    const pedidosBanner = await ate(() => !raiz.querySelector(".faixa-aviso").hidden);
    checar(pedidosBanner, "tela inicial: gestor vê o aviso de pedidos de acesso");
    raiz.querySelectorAll(".aba-inicio")[1].click();
    checar(raiz.querySelector(".linha-grupo") && raiz.querySelector(".lista-grupos").textContent.includes("Queimadas"),
      "tela inicial: aba Backbone");
    raiz.querySelectorAll(".aba-inicio")[0].click();
    raiz.querySelector(".linha-grupo-abrir").click();
    checar(destino.startsWith("#/cidade/"), "tela inicial: clicar abre a cidade", destino);

    tela.trocarRota({ tela: "cidade", cid }, { tela: "inicio" });
    const itensNaLista = await ate(() => raiz.querySelectorAll(".item-local").length >= 7 ? raiz.querySelectorAll(".item-local") : null, 30000);
    checar(itensNaLista && itensNaLista.length === 7, "mapa da cidade: lista os 7 locais", itensNaLista && itensNaLista.length);
    const pinos = raiz.querySelectorAll(".leaflet-marker-icon .pino");
    checar(pinos.length === 6, "mapa da cidade: pinos no mapa (o que está no poste vai no pino dele)", pinos.length);
    checar(raiz.querySelector(".pino .pino-qtd") && raiz.querySelector(".pino .pino-qtd").textContent === "1",
      "mapa da cidade: o pino do poste mostra quantos equipamentos tem");
    const linhaCto = [...itensNaLista].find((l) => l.textContent.includes("CTO-01"));
    linhaCto.click();
    await ate(() => !raiz.querySelector(".ficha").hidden);
    checar(raiz.querySelector(".ficha").textContent.includes("Poste 12"), "mapa da cidade: a ficha mostra o poste da CTO");
    linhaCto.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    checar(destino.includes("/d/" + dados.diagramas["CTO-01"]), "mapa da cidade: duplo clique abre o diagrama", destino);
    raiz.querySelector(".painel-locais .busca").value = "rompimento";
    raiz.querySelector(".painel-locais .busca").dispatchEvent(new Event("input"));
    checar(raiz.querySelectorAll(".item-local").length === 1, "mapa da cidade: a busca filtra a lista");
    raiz.querySelector(".painel-locais .busca").value = "";
    raiz.querySelector(".painel-locais .busca").dispatchEvent(new Event("input"));
    const camadas = raiz.querySelectorAll(".mapa-camada");
    camadas[1].click();
    const ruas = raiz.querySelector(".leaflet-tile-pane .ruas-escuras");
    checar(camadas[1].classList.contains("ativa") && ruas && getComputedStyle(ruas).filter.includes("invert"),
      "mapa da cidade: camada escura");
    camadas[2].click();
    checar(camadas[2].classList.contains("ativa") && !raiz.querySelector(".ruas-escuras"), "mapa da cidade: troca para satélite");
    camadas[0].click();

    const vista = tela.vista;
    // Adicionar ao mapa com "marcar a localizacao" (cidade que ja tem itens)
    [...raiz.querySelectorAll(".topo button")].find((b) => b.textContent.includes("Adicionar ao mapa")).click();
    await ate(() => document.querySelector(".veu .dialogo"));
    document.querySelector(".veu .dialogo-pe [data-primario]").click();
    checar(await ate(() => document.querySelector(".dialogo.local .leaflet-container")), "adicionar ao mapa: abre a janela de localização",
      [...document.querySelectorAll(".veu h2")].map((h) => h.textContent));
    document.querySelector(".dialogo.local .dialogo-cab .bi")?.click();
    await ate(() => !document.querySelector(".veu"), 3000);
    const planoTela = await nucleo.chamar("kml_plano", { dados: lido, escolha: { grupos: escolha.grupos, tracados: true, pular: true },
      itens: vista._estado().itens.map((i) => ({ id: i.id, tipo: i.tipo, titulo: i.titulo, lat: i.lat ?? null, lon: i.lon ?? null })),
      tracados_atuais: vista._estado().tracados, cidade: "Campina Grande - PB" });
    const imp = vista._importar("teste.kmz", planoTela);
    const fechou = await ate(() => {
      const veu = [...document.querySelectorAll(".veu")].find((v) => v.textContent.includes("criad"));
      const bt = veu && veu.querySelector(".dialogo-pe [data-primario]");
      if (bt) { bt.click(); return true; }
      return false;
    }, 30000);
    const r = await imp;
    checar(fechou && r.criados === 3 && r.tracados === 1 && !r.falhas.length, "importar KMZ: cria os itens e o traçado", r);
    const est = vista._estado();
    const posteK = est.itens.find((i) => i.titulo === "Poste K1");
    const ctoK = est.itens.find((i) => i.titulo === "CTO K1");
    checar(posteK && ctoK && ctoK.poste === posteK.id, "importar KMZ: a CTO nasce presa no poste do arquivo",
      { poste: ctoK && ctoK.poste });
    checar(raiz.querySelectorAll(".leaflet-overlay-pane path").length >= 2, "mapa da cidade: desenha o traçado importado");

    // ---------------------------------------------- alterar a forma das linhas
    const abrirRota = () => ate(() => document.querySelector(".dialogo .mapa-rota .leaflet-overlay-pane path")
      && document.querySelector(".dialogo .mapa-rota"));
    const okRota = () => document.querySelector(".dialogo .dialogo-pe [data-primario]").click();
    const clicarNoMapa = (caixa, dx, dy) => {
      const q = caixa.getBoundingClientRect();
      const op = { bubbles: true, cancelable: true, view: window, clientX: q.left + dx, clientY: q.top + dy };
      for (const tipo of ["mousedown", "mouseup", "click"]) caixa.dispatchEvent(new MouseEvent(tipo, op));
    };
    const trK = est.tracados[0];
    let pend = vista._alterarTracado(trK);
    let caixaRota = await abrirRota();
    await esperar(500);
    let nv = caixaRota.querySelectorAll(".vertice-rota").length;
    checar(nv === trK.pontos.length, "alterar traçado: todos os pontos se mexem, inclusive as pontas", nv);
    caixaRota.querySelector(".vertice-rota").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, view: window }));
    checar(caixaRota.querySelectorAll(".vertice-rota").length === nv - 1, "alterar traçado: botão direito tira o ponto");
    clicarNoMapa(caixaRota, 90, 90);
    await esperar(400);
    checar(caixaRota.querySelectorAll(".vertice-rota").length === nv, "alterar traçado: clicar no mapa continua a linha");
    okRota();
    const mudouTr = await pend;
    const trServ = (await api.tracados(cid)).find((t) => t.id === trK.id);
    checar(mudouTr && trServ.pontos.length === nv && JSON.stringify(trServ.pontos[0]) === JSON.stringify(trK.pontos[1]),
      "alterar traçado: grava os pontos no servidor", trServ.pontos);
    pend = vista._alterarTracado(trServ);
    caixaRota = await abrirRota();
    await esperar(300);
    okRota();
    checar((await pend) === false, "alterar traçado: OK sem mexer não grava");

    const [idA, idB] = [dados.diagramas["CEO-01"], dados.diagramas["CTO-02"]];
    const cabo = (id, outro, caboOutro) => ({ id, nome: "Cabo Rota", tipo: "CABO", num_portas: 12, fibras_por_tubo: 12,
      enlace: { diagrama: outro, cabo: caboOutro, titulo: "x", saida: "A", saida_outro: "A", rota: [], metros: 1 } });
    const pontaDe = (id) => { const x = est.itens.find((k) => k.id === id); return [x.lat, x.lon]; };
    const rotaIni = [pontaDe(idA), [-7.2290, -35.8800], pontaDe(idB)];
    for (const [did, c, rt] of [[idA, cabo("rotaA", idB, "rotaB"), rotaIni], [idB, cabo("rotaB", idA, "rotaA"), [...rotaIni].reverse()]]) {
      const doc = await api.abrir(cid, did);
      c.enlace.rota = rt;
      doc.conteudo.equipamentos = [...(doc.conteudo.equipamentos || []), c];
      await api.salvar(cid, did, doc.conteudo, doc.versao);
    }
    const itA = (await api.diagramas(cid)).find((k) => k.id === idA);
    const caboA = (itA.cabos || []).find((k) => k.id === "rotaA");
    checar(caboA && caboA.enlace.rota.length === 3, "alterar rota do cabo: preparo do teste", itA.cabos);
    pend = vista._alterarRotaCabo(itA, caboA);
    caixaRota = await abrirRota();
    await esperar(500);
    checar(caixaRota.querySelectorAll(".vertice-rota").length === 1, "alterar rota do cabo: só o meio se mexe");
    clicarNoMapa(caixaRota, 80, 80);
    // alguem salva um dos diagramas com a janela aberta
    const meioTempo = await api.abrir(cid, idA);
    await api.salvar(cid, idA, meioTempo.conteudo, meioTempo.versao);
    await esperar(400);
    okRota();
    const mudouCabo = await pend;
    const enlDe = async (did, id) => (await api.abrir(cid, did)).conteudo.equipamentos.find((e) => e.id === id).enlace;
    const [eA, eB] = [await enlDe(idA, "rotaA"), await enlDe(idB, "rotaB")];
    checar(mudouCabo && eA.rota.length === 4 && JSON.stringify(eA.rota) === JSON.stringify([...eB.rota].reverse())
      && eA.metros === eB.metros && Math.abs(eA.metros - comprimento(eA.rota)) < 0.5,
    "alterar rota do cabo: grava nos dois locais, mesmo se alguém salvou no meio", { a: eA.rota, metros: eA.metros });
    checar(!erros.length, "mapa da cidade: nenhum erro mostrado", erros);

    // o segundo local recusa: o primeiro volta ao tracado de antes
    const itA2 = (await api.diagramas(cid)).find((k) => k.id === idA);
    const salvarReal = api.salvar;
    api.salvar = function (cc, d, ...r) {
      return d === idA ? Promise.reject(Object.assign(new Error("recusado"), { status: 500, semConexao: false })) : salvarReal.call(this, cc, d, ...r);
    };
    pend = vista._alterarRotaCabo(itA2, itA2.cabos.find((k) => k.id === "rotaA"));
    caixaRota = await abrirRota();
    await esperar(500);
    clicarNoMapa(caixaRota, 120, 60);
    await esperar(400);
    okRota();
    const mudouMeio = await pend;
    api.salvar = salvarReal;
    checar(mudouMeio === false && erros.length === 1 && JSON.stringify((await enlDe(idB, "rotaB")).rota) === JSON.stringify(eB.rota)
      && JSON.stringify((await enlDe(idA, "rotaA")).rota) === JSON.stringify(eA.rota),
    "alterar rota do cabo: se um local recusa, os dois ficam como estavam", erros);
    erros.length = 0;

    // ---------------------------------------------- equipe: nivel (gestor / tecnico)
    const TEC = "tecnico@testeweb.com.br";
    const papelDe = async (l) => (await api.usuarios()).find((u) => u.login === l).papel;
    const eq = dialogoEquipe(Object.assign({}, ctx, { api, eu: api.info }));
    const cartaoDe = (l) => [...document.querySelectorAll(".equipe .cartao-pessoa")].find((c) => c.textContent.includes(l));
    const escolher = async (papel, sim) => {
      const s = await ate(() => cartaoDe(TEC).querySelector("select.nivel"));
      const de = s.value;
      s.value = papel;
      s.dispatchEvent(new Event("change"));
      const jan = await ate(() => [...document.querySelectorAll(".veu .dialogo")].find((d) => d.textContent.includes("passa a ser")));
      if (!sim) { jan.querySelector(".dialogo-cab .bi").click(); await ate(() => s.value === de); return s.value; }
      jan.querySelector(".dialogo-pe [data-primario]").click();
      await ate(() => !s.isConnected && cartaoDe(TEC).querySelector("select.nivel"));
      return cartaoDe(TEC).querySelector("select.nivel").value;
    };
    checar(await ate(() => cartaoDe(TEC)) && !cartaoDe(api.info.usuario).querySelector("select"), "equipe: ninguém muda o próprio nível");
    checar(await escolher("gestor", false) === "tecnico" && await papelDe(TEC) === "tecnico", "equipe: cancelar não muda o nível");
    checar(await escolher("gestor", true) === "gestor" && await papelDe(TEC) === "gestor", "equipe: técnico vira gestor");
    checar(await escolher("tecnico", true) === "tecnico" && await papelDe(TEC) === "tecnico", "equipe: gestor volta a técnico");
    document.querySelector(".veu .dialogo-pe [data-primario]").click();
    checar((await eq) === true, "equipe: avisa a tela que mudou");

    // ---------------------------------------------- observacao: outra pessoa salvou antes
    const idObs = dados.diagramas["CTO-02"];
    await api.observacaoLocal(cid, idObs, "texto do tecnico");      // a tela ainda nao sabe
    const linhaObs = [...raiz.querySelectorAll(".item-local")].find((l) => l.textContent.includes("CTO-02"));
    linhaObs.click();
    const pObs = vista._editarObservacao(vista._estado().itens.find((x) => x.id === idObs));
    const salvarObs = async (t) => {
      const cx = await ate(() => document.querySelector(".veu .dialogo textarea:not([readonly])"));
      cx.value = t;
      document.querySelector(".veu .dialogo-pe [data-primario]").click();
    };
    await salvarObs("texto do escritorio");
    const dela = await ate(() => document.querySelector(".veu .dialogo textarea[readonly]"));
    checar(dela && dela.value === "texto do tecnico", "observação: mostra o texto de quem salvou antes, sem apagar", dela && dela.value);
    await salvarObs("os dois");
    await pObs;
    checar((await api.diagramas(cid)).find((x) => x.id === idObs).observacao === "os dois", "observação: salva depois de juntar");

    // ---------------------------------------------- lixeira
    const naLixeira = (t) => [...document.querySelectorAll(".dialogo .lista-lixeira .fila-item")].find((x) => x.textContent.includes(t));
    const fecharLixeira = () => [...document.querySelectorAll(".dialogo")].pop().querySelector(".dialogo-pe [data-primario]").click();
    const { lixeiraDaCidade, lixeiraCidades } = await import("../telas/inicio/lixeira.mjs");
    const ceoK = est.itens.find((x) => x.titulo === "CEO K1");
    await api.excluirDiagrama(cid, ceoK.id);
    await api.removerTracados(cid, [trK.id]);
    let lix = lixeiraDaCidade(ctx, { id: cid, titulo: "CG" });
    const linhaCeo = await ate(() => naLixeira("CEO K1"));
    checar(linhaCeo && linhaCeo.textContent.includes("Gestora Web") && naLixeira(trK.nome), "lixeira: mostra o local e o traçado, com quem excluiu",
      linhaCeo && linhaCeo.textContent);
    linhaCeo.querySelector("button").click();
    checar(await ate(() => !naLixeira("CEO K1")), "lixeira: restaurado sai da lista");
    naLixeira(trK.nome).querySelector("button").click();
    await ate(() => !naLixeira(trK.nome));
    fecharLixeira();
    checar((await lix) === true && (await api.diagramas(cid)).some((x) => x.id === ceoK.id) && (await api.tracados(cid)).some((t) => t.id === trK.id),
      "lixeira: local (mesmo id) e traçado voltam");
    const tmp = await api.criarCidade("Trecho Lixeira", "", null, "backbone");
    await api.excluirCidade(tmp.id);
    lix = lixeiraCidades(ctx);
    (await ate(() => naLixeira("Trecho Lixeira"))).querySelector("button").click();
    await ate(() => !naLixeira("Trecho Lixeira"));
    fecharLixeira();
    checar((await lix) === true && (await api.cidades()).some((c) => c.id === tmp.id), "lixeira: backbone volta");
    await api.excluirCidade(tmp.id);
    for (const i of est.itens.filter((x) => ["Poste K1", "CTO K1", "CEO K1"].includes(x.titulo))) await api.excluirDiagrama(cid, i.id);
    const trsFim = await api.tracados(cid);
    if (trsFim.length) await api.removerTracados(cid, trsFim.map((t) => t.id));
  } finally {
    if (tela) tela.desmontar();
    raiz.remove();
    for (const v of document.querySelectorAll(".veu, .menu")) v.remove();
  }
}
