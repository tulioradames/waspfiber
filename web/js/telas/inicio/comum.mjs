// W1.0: o que a tela inicial e o mapa da cidade usam juntos (regras do programa
// de Windows: postes, nomes sugeridos, categorias, textos).
import { el, icone } from "../../ui.mjs";
import { COR_LOCAL, ICONE_LOCAL, TIPOS_NO_POSTE, RAIO_POSTE_M, distanciaM, rotuloTipo } from "../../mapa.mjs";

export const ABAS = {
  cidade: { titulo: "Cidades", novo: "Nova cidade", icone: "building-2", vazio: "Nenhuma cidade ainda" },
  backbone: { titulo: "Backbone", novo: "Novo backbone", icone: "network", vazio: "Nenhum backbone ainda" },
};

export function categoriaDe(grupo) {
  return (grupo || {}).categoria === "backbone" ? "backbone" : "cidade";
}

/** "a cidade" / "o backbone" (pras mensagens) */
export function nomeGrupo(grupo) {
  return categoriaDe(grupo) === "backbone" ? "o backbone" : "a cidade";
}

const PREFIXO_NOME_LOCAL = { RESERVA: "Reserva", FALHA: "Falha", POSTE: "Poste" };

/** "CTO 04" = proximo numero livre daquele tipo de local na cidade */
export function nomeLocalSugerido(tipo, existentes) {
  const base = PREFIXO_NOME_LOCAL[tipo] || tipo;
  const usados = new Set([...existentes].map((n) => String(n || "").trim().toLowerCase()));
  let i = 1;
  const nome = (k) => base + " " + String(k).padStart(2, "0");
  while (usados.has(nome(i).toLowerCase())) i++;
  return nome(i);
}

/**
 * O mesmo que o programa de Windows faz (resolver_postes): o que esta preso num
 * poste fica na coordenada dele e o poste ganha no_poste = [{id, tipo, titulo}];
 * o que so esta no mesmo lugar (ate 3 m) ganha junto_de e entra em no_local.
 */
export function resolverPostes(itens) {
  const postes = new Map(itens.filter((i) => i.tipo === "POSTE").map((i) => [i.id, i]));
  for (const p of postes.values()) { p.no_poste = []; p.no_local = []; }
  for (const i of itens) {
    const p = postes.get(i.poste || "");
    if (!p || !TIPOS_NO_POSTE.includes(i.tipo)) { i.poste = ""; continue; }
    p.no_poste.push({ id: i.id, tipo: i.tipo, titulo: i.titulo });
    if (p.tem_coordenada && p.lat !== null && p.lat !== undefined) {
      Object.assign(i, { lat: p.lat, lon: p.lon, tem_coordenada: true });
    }
  }
  const comLugar = [...postes.values()].filter((p) => p.tem_coordenada && p.lat !== null && p.lat !== undefined);
  for (const i of itens) {
    i.junto_de = "";
    if (i.tipo === "POSTE" || i.poste || i.lat === null || i.lat === undefined || !i.tem_coordenada
        || !comLugar.length) continue;
    let perto = null, menor = Infinity;
    for (const p of comLugar) {
      const d = distanciaM(i.lat, i.lon, p.lat, p.lon);
      if (d < menor) { menor = d; perto = p; }
    }
    if (perto && menor <= RAIO_POSTE_M) {
      i.junto_de = perto.id;
      perto.no_local.push({ id: i.id, tipo: i.tipo, titulo: i.titulo });
    }
  }
  return itens;
}

/** tudo o que aparece no poste - preso nele e so no mesmo lugar */
export function noLugarDoPoste(poste) {
  return [...((poste || {}).no_poste || []), ...((poste || {}).no_local || [])];
}

/** "22/12/2026  14:05" (segundos desde 1970) */
export function dataHora(segundos) {
  if (!segundos) return "";
  const d = new Date(segundos * 1000);
  return d.toLocaleDateString("pt-BR") + "  " + d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

export function seloTipo(tipo) {
  const cor = COR_LOCAL[tipo];
  if (!cor) return null;
  return el("span", { class: "selo", style: { color: cor, background: cor + "1f" } },
    tipo === "RESERVA" ? "RES" : tipo);
}

export function iconeTipo(tipo, classe = "") {
  const i = icone(ICONE_LOCAL[tipo] || "file-text", ("ic-16 " + classe).trim());
  return el("span", { class: "quadro-tipo", style: { background: COR_LOCAL[tipo] || "#7d8f8d" } }, i);
}

/** "CTO  ·  CTO-01" */
export function tipoENome(e) {
  return rotuloTipo(e.tipo) + "  ·  " + (e.titulo || e.nome || "");
}

/** texto de erro amigavel de um ErroServidor */
export function textoErro(e) {
  return String((e && e.message) || e || "Erro desconhecido.");
}

export function agoraTexto() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
}
