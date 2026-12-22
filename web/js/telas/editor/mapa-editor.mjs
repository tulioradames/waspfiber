// W1.0: os mapas que o editor usa - marcar a localizacao do diagrama e tracar
// a rota de um cabo ate outro local (como o DialogRotaCabo do Windows).
// Leaflet vem do proprio servidor (vendor/), sem CDN.

import { el, dialogo, quantos, icone } from "../../ui.mjs";

const BASE = new URL("../../../vendor/leaflet-1.9.4/", import.meta.url).href;
let leaflet = null;

export async function carregarLeaflet() {
  if (!leaflet) {
    if (!document.querySelector("link[data-leaflet]")) {
      document.head.append(el("link", { rel: "stylesheet", href: BASE + "leaflet.css", "data-leaflet": "1" }));
    }
    leaflet = import(BASE + "leaflet.mjs");
  }
  return leaflet;
}

const CAMADAS = {
  mapa: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom: 19, attribution: "© colaboradores do OpenStreetMap" }],
  satelite: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    { maxZoom: 19, maxNativeZoom: 18, attribution: "Imagens © Esri" }],
};

const COR_LOCAL = { POP: "#7c3aed", CEO: "#0b7285", CTO: "#2b8a3e", RESERVA: "#b7791f", FALHA: "#c92a2a", POSTE: "#5c677d" };

/** mapa com troca Mapa/Satelite. Devolve {mapa, L} */
async function novoMapa(caixa, centro, zoom) {
  const L = await carregarLeaflet();
  const mapa = L.map(caixa, { zoomControl: true, attributionControl: true }).setView(centro, zoom);
  const camadas = { "Mapa": L.tileLayer(...CAMADAS.mapa), "Satélite": L.tileLayer(...CAMADAS.satelite) };
  camadas["Mapa"].addTo(mapa);
  const controle = L.control.layers(camadas, null, { position: "topright" }).addTo(mapa);
  // o icone do Leaflet e um PNG que nao vem no vendor/: usa o da casa
  const botao = controle.getContainer().querySelector(".leaflet-control-layers-toggle");
  if (botao) { botao.classList.add("camadas-icone"); botao.append(icone("layers")); }
  return { mapa, L };
}

function pino(L, lat, lon, tipo, titulo) {
  const bolinha = el("div", { class: "pino-editor", style: { background: COR_LOCAL[tipo] || "#00776b" } });
  const m = L.marker([lat, lon], { icon: L.divIcon({ html: bolinha, className: "", iconSize: [16, 16], iconAnchor: [8, 8] }),
    keyboard: false });
  if (titulo) m.bindTooltip(el("span", {}, titulo), { direction: "top", offset: [0, -8] });
  return m;
}

export function distanciaRota(pontos) {
  let total = 0;
  const rad = (g) => g * Math.PI / 180;
  for (let i = 1; i < pontos.length; i++) {
    const [la1, lo1] = pontos[i - 1];
    const [la2, lo2] = pontos[i];
    const f1 = rad(la1);
    const f2 = rad(la2);
    const a = Math.sin((f2 - f1) / 2) ** 2 + Math.cos(f1) * Math.cos(f2) * Math.sin(rad(lo2 - lo1) / 2) ** 2;
    total += 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(a)));
  }
  return total;
}

/**
 * Mapa pra marcar um ponto (localizacao do diagrama). Monta dentro de 'caixa'.
 * aoMarcar(lat, lon) e chamado no clique. Devolve {marcar(lat, lon, centralizar), destruir()}.
 */
export async function mapaDeMarcar(caixa, inicial, aoMarcar) {
  const temPonto = inicial && inicial.lat !== null && inicial.lat !== undefined;
  const { mapa, L } = await novoMapa(caixa, temPonto ? [inicial.lat, inicial.lon] : [-7.23, -35.88],
    temPonto ? 17 : 5);
  let marcador = null;
  const marcar = (lat, lon, centralizar = false) => {
    if (marcador) marcador.remove();
    marcador = null;
    if (lat === null || lat === undefined) return;
    marcador = pino(L, lat, lon, inicial && inicial.tipo).addTo(mapa);
    if (centralizar) mapa.setView([lat, lon], Math.max(mapa.getZoom(), 16));
  };
  if (temPonto) marcar(inicial.lat, inicial.lon);
  mapa.on("click", (ev) => {
    const lat = +ev.latlng.lat.toFixed(7);
    const lon = +ev.latlng.lng.toFixed(7);
    marcar(lat, lon);
    aoMarcar(lat, lon);
  });
  setTimeout(() => mapa.invalidateSize(), 50);
  return { marcar, destruir: () => mapa.remove(), mapa };
}

/**
 * Tracar a rota do cabo: comeca na origem, cada clique e um poste/esquina e
 * termina no destino. Arrastar um ponto move, clicar na linha poe um ponto no
 * meio, botao direito num ponto tira. Resolve com {pontos, metros} ou null.
 */
export async function tracarRota(origem, destino, inicial = [], perdaKm = 0.35) {
  const ini = (inicial || []).map((p) => [p[0], p[1]]);
  let meio = ini.length > 2 ? ini.slice(1, -1) : [];
  const historico = [];
  const caixaMapa = el("div", { class: "mapa-rota" });
  const info = el("span", { class: "ajuda" });
  const corpo = el("div", {},
    el("p", { class: "ajuda" }, `Clique nos postes / esquinas por onde o cabo passa, na ordem, de ${origem.titulo} até ${destino.titulo}. `
      + "Arraste um ponto para movê-lo, clique em cima da linha para pôr um ponto no meio e clique com o botão direito "
      + "num ponto para tirá-lo. Arrastar o mapa move; a roda do mouse dá zoom."),
    caixaMapa,
    el("div", { class: "barra-rota" }, info,
      el("span", { style: { flex: 1 } }),
      el("button", { class: "bt pequeno", type: "button", onclick: () => desfazer() }, "Desfazer"),
      el("button", { class: "bt pequeno", type: "button", onclick: () => limpar() }, "Limpar")));
  let mapa = null;
  let L = null;
  let linha = null;
  let vertices = [];
  const pontos = () => [[origem.lat, origem.lon], ...meio, [destino.lat, destino.lon]];
  const guardar = () => { historico.push(meio.map((p) => [...p])); if (historico.length > 200) historico.shift(); };
  function atualizar() {
    const pts = pontos();
    const metros = distanciaRota(pts);
    info.textContent = [(metros >= 1000 ? (metros / 1000).toFixed(2) + " km" : metros.toFixed(0) + " m"),
      quantos(meio.length, "ponto"), "perda do cabo " + (metros * perdaKm / 1000).toFixed(2) + " dB"]
      .join("  |  ").replace(/\./g, ",");
    if (!mapa) return;
    if (linha) linha.remove();
    for (const v of vertices) v.remove();
    vertices = [];
    linha = L.polyline(pts, { color: "#e8590c", weight: 4 }).addTo(mapa);
    linha.on("click", (ev) => {
      L.DomEvent.stop(ev);
      // poe o ponto no trecho mais perto do clique
      const alvo = ev.latlng;
      let melhor = 0;
      let menor = Infinity;
      for (let i = 1; i < pts.length; i++) {
        const d = distSeg(mapa, alvo, pts[i - 1], pts[i]);
        if (d < menor) { menor = d; melhor = i - 1; }
      }
      guardar();
      meio.splice(melhor, 0, [+alvo.lat.toFixed(7), +alvo.lng.toFixed(7)]);
      atualizar();
    });
    meio.forEach((p, i) => {
      const v = L.marker(p, { draggable: true, keyboard: false,
        icon: L.divIcon({ html: el("div", { class: "vertice-rota" }), className: "", iconSize: [12, 12], iconAnchor: [6, 6] }) })
        .addTo(mapa);
      v.on("dragstart", guardar);
      v.on("drag", (ev) => { meio[i] = [ev.latlng.lat, ev.latlng.lng]; linha.setLatLngs(pontos()); });
      v.on("dragend", () => { meio[i] = meio[i].map((x) => +x.toFixed(7)); atualizar(); });
      v.on("contextmenu", (ev) => { L.DomEvent.stop(ev); guardar(); meio.splice(i, 1); atualizar(); });
      vertices.push(v);
    });
  }
  function desfazer() { if (historico.length) { meio = historico.pop(); atualizar(); } }
  function limpar() { if (meio.length) { guardar(); meio = []; atualizar(); } }
  const promessa = dialogo({ titulo: `Rota do cabo: ${origem.titulo} → ${destino.titulo}`, corpo, classe: "muito-largo",
    botoes: [{ texto: "Cancelar", valor: null }, { texto: "OK", valor: "ok", primario: true }] });
  ({ mapa, L } = await novoMapa(caixaMapa, [origem.lat, origem.lon], 16));
  pino(L, origem.lat, origem.lon, origem.tipo, origem.titulo).addTo(mapa);
  pino(L, destino.lat, destino.lon, destino.tipo, destino.titulo).addTo(mapa);
  mapa.on("click", (ev) => { guardar(); meio.push([+ev.latlng.lat.toFixed(7), +ev.latlng.lng.toFixed(7)]); atualizar(); });
  setTimeout(() => {
    mapa.invalidateSize();
    mapa.fitBounds(L.latLngBounds(pontos()), { padding: [60, 60], maxZoom: 18 });
  }, 60);
  atualizar();
  const r = await promessa;
  mapa.remove();
  if (r !== "ok") return null;
  const pts = pontos();
  return { pontos: pts, metros: distanciaRota(pts) };
}

function distSeg(mapa, p, a, b) {
  const P = mapa.latLngToLayerPoint(p);
  const A = mapa.latLngToLayerPoint(a);
  const B = mapa.latLngToLayerPoint(b);
  const dx = B.x - A.x;
  const dy = B.y - A.y;
  const t = dx || dy ? Math.max(0, Math.min(1, ((P.x - A.x) * dx + (P.y - A.y) * dy) / (dx * dx + dy * dy))) : 0;
  return Math.hypot(P.x - (A.x + t * dx), P.y - (A.y + t * dy));
}
