// W1.0: mapa (Leaflet) da versao web - camadas Mapa/Satelite, pinos dos locais
// e o dialogo "Localizacao" (o DialogLocal do programa de Windows).
// Texto de fora nunca vira HTML: rotulos e pinos sao montados com el().
import { el, icone, avisar, dialogo } from "./ui.mjs";

const URL_LEAFLET = new URL("../vendor/leaflet-1.9.4/leaflet.mjs", import.meta.url).href;
const URL_LEAFLET_CSS = new URL("../vendor/leaflet-1.9.4/leaflet.css", import.meta.url).href;

// ---------------------------------------------------------------- tipos de local
export const TIPOS_LOCAL = [["POP", "POP"], ["CEO", "CEO"], ["CTO", "CTO"],
  ["RESERVA", "Reserva Técnica"], ["FALHA", "Falha"], ["POSTE", "Poste"]];
export const ROTULO_TIPO = Object.fromEntries(TIPOS_LOCAL);
export const TIPOS_SEM_DIAGRAMA = ["RESERVA", "FALHA", "POSTE"];
export const TIPOS_NO_POSTE = ["CEO", "CTO", "RESERVA"];
// as cores identificam o tipo no mapa e nas etiquetas (iguais as do programa)
export const COR_LOCAL = { POP: "#406695", CEO: "#925a23", CTO: "#236e62",
  RESERVA: "#6a4c9c", FALHA: "#b3362f", POSTE: "#5b6470" };
export const ICONE_LOCAL = { POP: "server", CEO: "caixa-emenda", CTO: "router", RESERVA: "circle-dashed",
  FALHA: "zap", POSTE: "utility-pole" };
export const COR_TRACADO = "#e2702a";
export const COR_CABO = "#00776b";
export const RAIO_POSTE_M = 3.0;

export function semDiagrama(item) { return TIPOS_SEM_DIAGRAMA.includes((item || {}).tipo); }
export function rotuloTipo(tipo) { return ROTULO_TIPO[tipo] || tipo || "Sem tipo"; }

// ---------------------------------------------------------------- Leaflet
let leaflet = null;
/** carrega o Leaflet (ESM) e o CSS dele uma vez so */
export function carregarLeaflet() {
  if (!leaflet) {
    if (!document.querySelector("link[data-leaflet]")) {
      document.head.append(el("link", { rel: "stylesheet", href: URL_LEAFLET_CSS, dados: { leaflet: "1" } }));
    }
    leaflet = import(URL_LEAFLET).catch((e) => { leaflet = null; throw e; });
  }
  return leaflet;
}

export const CAMADAS = {
  mapa: { rotulo: "Mapa", icone: "map",
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    opcoes: { maxZoom: 19, maxNativeZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>' } },
  // as mesmas ruas do OSM com as cores trocadas aqui no navegador (CSS): sem outro servico
  escuro: { rotulo: "Escuro", icone: "moon",
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    opcoes: { maxZoom: 19, maxNativeZoom: 19, className: "ruas-escuras",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>' } },
  satelite: { rotulo: "Satélite", icone: "satellite",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    opcoes: { maxZoom: 20, maxNativeZoom: 18,
      attribution: 'Imagens &copy; <a href="https://www.esri.com/" target="_blank" rel="noopener">Esri</a>, Maxar, Earthstar Geographics' } },
};
const CHAVE_CAMADA = "waspfiber.mapa.camada";

export function camadaPreferida() {
  const c = localStorage.getItem(CHAVE_CAMADA);
  return CAMADAS[c] ? c : "mapa";
}

/** mapa Leaflet no no. Devolve {L, mapa, camada(nome), trocar(nome), controle} */
export async function criarMapa(no, { centro = [-14.2, -51.9], zoom = 4, camada = null } = {}) {
  const L = await carregarLeaflet();
  const mapa = L.map(no, { zoomControl: true, attributionControl: true, minZoom: 3, maxZoom: 20,
    worldCopyJump: true, zoomSnap: 0.5, wheelPxPerZoomLevel: 90 });
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
  mapa.setView(centro, zoom);
  let base = null;
  let atual = null;
  const botoes = {};
  const controle = el("div", { class: "mapa-camadas", role: "group", "aria-label": "Tipo de mapa" });
  for (const [chave, c] of Object.entries(CAMADAS)) {
    botoes[chave] = el("button", { type: "button", class: "mapa-camada", title: c.rotulo,
      onclick: (ev) => { ev.stopPropagation(); trocar(chave, true); } }, icone(c.icone, "ic-16"), c.rotulo);
    controle.append(botoes[chave]);
  }
  L.DomEvent.disableClickPropagation(controle);
  L.DomEvent.disableScrollPropagation(controle);
  function trocar(nome, guardar = false) {
    if (!CAMADAS[nome] || nome === atual) return;
    if (base) mapa.removeLayer(base);
    const c = CAMADAS[nome];
    base = L.tileLayer(c.url, Object.assign({ crossOrigin: false, detectRetina: false }, c.opcoes)).addTo(mapa);
    base.bringToBack();
    atual = nome;
    for (const [k, b] of Object.entries(botoes)) b.classList.toggle("ativa", k === nome);
    no.classList.toggle("satelite", nome === "satelite");
    no.classList.toggle("escuro", nome === "escuro");
    if (guardar) localStorage.setItem(CHAVE_CAMADA, nome);
  }
  trocar(camada || camadaPreferida());
  const canto = el("div", { class: "mapa-canto" }, controle);
  no.append(canto);
  L.DomEvent.disableClickPropagation(canto);
  L.DomEvent.disableScrollPropagation(canto);
  // o mapa nasce num container que pode mudar de tamanho (dialogo, painel)
  const obs = new ResizeObserver(() => mapa.invalidateSize({ pan: false }));
  obs.observe(no);
  mapa.on("unload", () => obs.disconnect());
  return { L, mapa, canto, camada: () => atual, trocar };
}

/** bbox [sul, oeste, norte, leste] -> limites do Leaflet */
export function limitesDaArea(L, bbox) {
  const [s, o, n, l] = bbox;
  return L.latLngBounds([s, o], [n, l]);
}

// ---------------------------------------------------------------- pinos
/** elemento do pino de um local (quadrado colorido com o icone do tipo) */
export function elementoPino(tipo, { qtd = 0, escolhido = false, fraco = false } = {}) {
  const cor = COR_LOCAL[tipo] || "#526560";
  return el("div", { class: "pino" + (escolhido ? " escolhido" : "") + (fraco ? " fraco" : ""),
    style: { background: cor } },
  icone(ICONE_LOCAL[tipo] || "map-pin", "ic-16"),
  qtd ? el("span", { class: "pino-qtd" }, qtd < 100 ? String(qtd) : "99+") : null);
}

export function iconePino(L, tipo, opcoes = {}) {
  return L.divIcon({ html: elementoPino(tipo, opcoes), className: "pino-caixa",
    iconSize: [30, 30], iconAnchor: [15, 15], tooltipAnchor: [14, 0] });
}

export function rotuloPino(texto, tipo) {
  return el("span", { class: "rotulo-pino-texto" },
    tipo ? el("b", { style: { color: COR_LOCAL[tipo] || "inherit" } }, tipo === "RESERVA" ? "RES" : tipo) : null,
    texto);
}

// ---------------------------------------------------------------- distancias
export function distanciaM(lat1, lon1, lat2, lon2) {
  const r = 6371000;
  const rad = Math.PI / 180;
  const f1 = lat1 * rad, f2 = lat2 * rad;
  const df = f2 - f1, dl = (lon2 - lon1) * rad;
  const a = Math.sin(df / 2) ** 2 + Math.cos(f1) * Math.cos(f2) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function comprimento(pontos) {
  let total = 0;
  for (let i = 1; i < (pontos || []).length; i++) {
    total += distanciaM(pontos[i - 1][0], pontos[i - 1][1], pontos[i][0], pontos[i][1]);
  }
  return total;
}

export function distanciaTexto(metros) {
  return metros >= 1000 ? (metros / 1000).toFixed(2).replace(".", ",") + " km" : Math.round(metros) + " m";
}

export function formatarCoordenada(lat, lon) {
  return lat.toFixed(6) + ", " + lon.toFixed(6);
}

export function linkGoogleMaps(lat, lon) {
  return "https://www.google.com/maps/search/?api=1&query=" + lat.toFixed(7) + "," + lon.toFixed(7);
}

export function linkGoogleEarth(lat, lon) {
  return "https://earth.google.com/web/@" + lat.toFixed(7) + "," + lon.toFixed(7) + ",0a,300d,35y,0h,0t,0r";
}

// ---------------------------------------------------------------- Nominatim
async function nominatim(caminho, params) {
  const url = "https://nominatim.openstreetmap.org/" + caminho + "?" + new URLSearchParams(params);
  const ctrl = new AbortController();
  const relogio = setTimeout(() => ctrl.abort(), 12000);
  try {
    const r = await fetch(url, { signal: ctrl.signal, headers: { Accept: "application/json" },
      credentials: "omit", referrerPolicy: "origin" });
    if (!r.ok) throw new Error("O serviço de endereços respondeu " + r.status + ".");
    return await r.json();
  } catch (e) {
    throw new Error(ctrl.signal.aborted ? "O serviço de endereços demorou demais."
      : "Não consegui procurar (sem internet?).");
  } finally {
    clearTimeout(relogio);
  }
}

/** [{descricao, lat, lon}] - prioriza o Brasil */
export async function buscarEndereco(texto, limite = 6) {
  const dados = await nominatim("search", { q: texto, format: "jsonv2", limit: limite,
    countrycodes: "br", addressdetails: 0, "accept-language": "pt-BR" });
  return (dados || []).map((d) => ({ descricao: d.display_name || "", lat: Number(d.lat), lon: Number(d.lon) }));
}

/** {endereco, cidade} do ponto (geocodificacao reversa) */
export async function enderecoDoPonto(lat, lon) {
  const d = await nominatim("reverse", { lat: lat.toFixed(7), lon: lon.toFixed(7), format: "jsonv2",
    zoom: 18, addressdetails: 1, "accept-language": "pt-BR" });
  const a = d.address || {};
  const rua = a.road || a.pedestrian || a.highway || "";
  const numero = a.house_number || "";
  const bairro = a.suburb || a.neighbourhood || a.quarter || "";
  const cidade = a.city || a.town || a.village || a.municipality || "";
  const uf = String(a["ISO3166-2-lvl4"] || "").replace("BR-", "") || a.state || "";
  const endereco = [rua + (numero ? ", " + numero : ""), bairro].filter(Boolean).join(", ");
  return { endereco: endereco || d.display_name || "", cidade: cidade + (cidade && uf ? " - " + uf : "") };
}

// ---------------------------------------------------------------- dialogo Localizacao
/**
 * Localizacao de um local (ficha a esquerda, mapa a direita): clique no mapa marca o
 * ponto; colar a coordenada (ou o link do Google Maps) tambem marca.
 * opcoes: {nucleo, titulo, marcadores: [{lat, lon, tipo, titulo}], area: bbox, tipoFixo}
 * Resolve com o local normalizado (pela ponte) ou null.
 */
export async function dialogoLocal(local, { nucleo, titulo = "Localização", marcadores = [], area = null,
                                            textoOk = "OK" } = {}) {
  const L = await carregarLeaflet();
  const inicial = await nucleo.chamar("normalizar_local", { local: local || {} });
  const tipo = el("select", { class: "campo" });
  for (const [k, r] of TIPOS_LOCAL) tipo.append(el("option", { value: k }, r));
  tipo.value = inicial.tipo || "CTO";
  const nome = el("input", { class: "campo", value: inicial.nome, spellcheck: "false" });
  const endereco = el("input", { class: "campo", value: inicial.endereco, placeholder: "Rua, número, bairro" });
  const btBuscar = el("button", { type: "button", class: "bt", onclick: () => buscar() }, icone("search", "ic-16"));
  btBuscar.title = "Procurar o endereço no mapa (Enter)";
  const resultados = el("div", { class: "lista-busca", hidden: true });
  const cidade = el("input", { class: "campo", value: inicial.cidade });
  const coord = el("input", { class: "campo mono", spellcheck: "false",
    placeholder: "-7.230700, -35.881100 ou link do Google Maps",
    value: inicial.lat === null ? "" : formatarCoordenada(inicial.lat, inicial.lon) });
  const dms = el("div", { class: "ajuda" });
  const status = el("div", { class: "ajuda status-local", role: "status" });
  const btMaps = el("button", { type: "button", class: "bt pequeno", onclick: () => abrirLink(linkGoogleMaps) },
    icone("external-link", "ic-14"), "Google Maps");
  const btEarth = el("button", { type: "button", class: "bt pequeno", onclick: () => abrirLink(linkGoogleEarth) },
    icone("globe", "ic-14"), "Google Earth");
  const btEnd = el("button", { type: "button", class: "bt pequeno", onclick: () => preencherEndereco() },
    icone("map-pin", "ic-14"), "Endereço pelo ponto");
  const btLimpar = el("button", { type: "button", class: "bt pequeno", onclick: () => { coord.value = ""; lerCoord(); } },
    icone("x", "ic-14"), "Limpar coordenada");
  const caixaMapa = el("div", { class: "mapa-dialogo" });
  const ficha = el("div", { class: "local-ficha" },
    el("div", { class: "grade-2" },
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Tipo"), tipo),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Nome / identificação"), nome)),
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Endereço (Enter procura no mapa)"),
      el("div", { class: "campo-com-botao" }, endereco, btBuscar), resultados),
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Cidade"), cidade),
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Coordenada (cole do Google Maps ou Earth)"),
      coord, dms),
    el("div", { class: "botoes-local" }, btMaps, btEarth, btEnd, btLimpar),
    status);
  const corpo = el("div", { class: "dialogo-local" }, ficha,
    el("div", { class: "local-lado" },
      el("div", { class: "ajuda", style: { margin: "0 0 6px" } },
        "Clique no mapa para marcar o local. Arraste o pino para ajustar."),
      caixaMapa));

  let ponto = inicial.lat === null ? null : [inicial.lat, inicial.lon];
  let leituraVez = 0;
  let pino = null;
  let resultadosBusca = [];

  const fim = dialogo({ titulo, corpo, classe: "local",
    botoes: [{ texto: "Cancelar", valor: null }, { texto: textoOk, valor: "ok", primario: true }],
    antesDeFechar: async () => {
      const ativo = document.activeElement;
      if (ativo === endereco) { buscar(); return false; }
      if (ativo === coord) {
        const p = await lerCoord(true);
        if (p || !coord.value.trim()) { coord.blur(); }
        return false;
      }
      const p = await lerCoord();
      if (coord.value.trim() && !p) {
        status.textContent = "Não entendi a coordenada. Exemplos que funcionam: -23.550520, -46.633308  "
          + "·  23°33'01.9\"S 46°38'00.0\"W  ·  ou o link do Google Maps.";
        status.classList.add("erro");
        coord.focus();
        return false;
      }
      if (!nome.value.trim()) {
        status.textContent = "Informe o nome do local.";
        status.classList.add("erro");
        nome.focus();
        return false;
      }
      return true;
    } });

  // o mapa so pode nascer com o dialogo ja na pagina
  const { mapa } = await criarMapa(caixaMapa);
  const referencias = L.layerGroup().addTo(mapa);
  for (const m of marcadores || []) {
    if (m.lat === null || m.lat === undefined) continue;
    L.marker([m.lat, m.lon], { icon: iconePino(L, m.tipo, { fraco: true }), interactive: true, keyboard: false })
      .bindTooltip(rotuloPino(m.titulo || "", m.tipo), { direction: "right", className: "rotulo-pino" })
      .addTo(referencias);
  }
  function marcar(lat, lon, { centralizar = false, escrever = false } = {}) {
    if (lat === null || lat === undefined) {
      ponto = null;
      if (pino) { mapa.removeLayer(pino); pino = null; }
      atualizarBotoes();
      return;
    }
    ponto = [lat, lon];
    if (!pino) {
      pino = L.marker(ponto, { icon: iconePino(L, tipo.value, { escolhido: true }), draggable: true,
        autoPan: true, zIndexOffset: 1000 }).addTo(mapa);
      pino.on("dragend", () => {
        const p = pino.getLatLng();
        marcar(p.lat, p.lng, { escrever: true });
      });
    } else {
      pino.setLatLng(ponto);
    }
    if (escrever) coord.value = formatarCoordenada(lat, lon);
    if (centralizar) mapa.setView(ponto, Math.max(mapa.getZoom(), 17));
    atualizarBotoes();
  }
  function atualizarBotoes() {
    for (const b of [btMaps, btEarth, btEnd]) b.disabled = !ponto;
    if (ponto) {
      nucleo.chamar("coordenada", { texto: formatarCoordenada(ponto[0], ponto[1]) })
        .then((r) => { if (ponto) dms.textContent = r.dms; }).catch(() => {});
    } else {
      dms.textContent = coord.value.trim() ? "Coordenada não reconhecida." : "Sem coordenada: clique no mapa ou cole aqui.";
    }
  }
  async function lerCoord(centralizar = false) {
    const texto = coord.value.trim();
    const vez = ++leituraVez;
    if (!texto) { marcar(null); return null; }
    let r;
    try { r = await nucleo.chamar("coordenada", { texto }); } catch { r = { ponto: null }; }
    if (vez !== leituraVez) return r.ponto;
    if (r.ponto) {
      marcar(r.ponto[0], r.ponto[1], { centralizar: centralizar || !pino });
      dms.textContent = r.dms;
    } else {
      dms.textContent = "Coordenada não reconhecida.";
      for (const b of [btMaps, btEarth, btEnd]) b.disabled = true;
    }
    return r.ponto;
  }
  function abrirLink(gerar) {
    if (ponto) window.open(gerar(ponto[0], ponto[1]), "_blank", "noopener");
  }
  async function buscar() {
    const texto = endereco.value.trim();
    const cid = cidade.value.trim();
    status.classList.remove("erro");
    if (!texto) { status.textContent = "Digite o endereço para procurar."; return; }
    const consulta = !cid || texto.toLowerCase().includes(cid.toLowerCase()) ? texto : texto + ", " + cid;
    status.textContent = "Procurando \"" + consulta + "\"…";
    resultados.hidden = true;
    try {
      resultadosBusca = await buscarEndereco(consulta);
    } catch (e) {
      status.textContent = e.message + " Cole a coordenada ou clique no mapa.";
      return;
    }
    if (!resultadosBusca.length) { status.textContent = "Nenhum lugar encontrado com esse endereço."; return; }
    escolherResultado(0);
    if (resultadosBusca.length > 1) {
      resultados.replaceChildren(...resultadosBusca.map((r, i) => el("button", { type: "button",
        class: "item-busca" + (i === 0 ? " sel" : ""), onclick: () => escolherResultado(i) }, r.descricao)));
      resultados.hidden = false;
      status.textContent = resultadosBusca.length + " lugares encontrados: escolha na lista e confira o ponto no mapa.";
    } else {
      status.textContent = "Achei. Confira o ponto no mapa (clique para ajustar).";
    }
  }
  function escolherResultado(i) {
    const r = resultadosBusca[i];
    if (!r) return;
    [...resultados.children].forEach((b, k) => b.classList.toggle("sel", k === i));
    marcar(r.lat, r.lon, { centralizar: true, escrever: true });
  }
  async function preencherEndereco() {
    if (!ponto) return;
    status.classList.remove("erro");
    status.textContent = "Buscando o endereço do ponto…";
    try {
      const r = await enderecoDoPonto(ponto[0], ponto[1]);
      if (r.endereco) endereco.value = r.endereco;
      if (r.cidade) cidade.value = r.cidade;
      status.textContent = "Endereço preenchido. Confira o número.";
    } catch (e) {
      status.textContent = e.message;
    }
  }
  mapa.on("click", (ev) => {
    status.classList.remove("erro");
    marcar(ev.latlng.lat, ev.latlng.lng, { escrever: true });
  });
  tipo.addEventListener("change", () => {
    if (pino) pino.setIcon(iconePino(L, tipo.value, { escolhido: true }));
  });
  let relogio = null;
  coord.addEventListener("input", () => { clearTimeout(relogio); relogio = setTimeout(() => lerCoord(), 250); });
  coord.addEventListener("paste", () => setTimeout(() => lerCoord(true), 0));

  // enquadramento inicial: o ponto; senao as referencias; senao a area da cidade
  if (ponto) {
    marcar(ponto[0], ponto[1]);
    mapa.setView(ponto, 17);
  } else {
    const refs = (marcadores || []).filter((m) => m.lat !== null && m.lat !== undefined);
    if (refs.length) mapa.fitBounds(L.latLngBounds(refs.map((m) => [m.lat, m.lon])).pad(0.15), { maxZoom: 17 });
    else if (area) mapa.fitBounds(limitesDaArea(L, area));
    atualizarBotoes();
  }

  const r = await fim;
  mapa.remove();
  if (r !== "ok") return null;
  const ok = await lerCoord();
  try {
    return await nucleo.chamar("normalizar_local", { local: Object.assign({}, inicial, {
      tipo: tipo.value, nome: nome.value, endereco: endereco.value, cidade: cidade.value,
      lat: ok ? ok[0] : null, lon: ok ? ok[1] : null }) });
  } catch (e) {
    avisar(String(e.message || e), "erro");
    return null;
  }
}
