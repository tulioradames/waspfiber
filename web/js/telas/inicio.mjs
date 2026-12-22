// W1.0: tela inicial (#/ - cidades e backbones) e mapa da cidade (#/cidade/<cid>).
// As duas rotas usam este modulo: o roteador chama trocarRota() ao ir de uma pra
// outra, sem remontar a pagina inteira.
import { el, limpar, icone } from "../ui.mjs";
import { montarInicio } from "./inicio/cidades.mjs";
import { montarCidade } from "./inicio/cidade.mjs";
import { carregarLeaflet } from "../mapa.mjs";

export async function montar(raiz, ctx, rota, anterior) {
  const area = el("div", { class: "tela-inicio" });
  raiz.append(area);
  let vista = null;           // {desmontar, podeSair?, ...}
  let rotaAtual = null;
  let vez = 0;

  async function mostrar(rota_, anterior_) {
    const minha = ++vez;
    if (vista && vista.desmontar) { try { vista.desmontar(); } catch (e) { console.error(e); } }
    vista = null;
    rotaAtual = rota_;
    limpar(area);
    if (rota_.tela === "cidade") {
      area.className = "tela-inicio tela-cidade";
      // a vista ja entra na pagina: o Leaflet mede o container ao nascer
      const destino = el("div", { class: "vista" });
      const espera = el("div", { class: "tela-cheia cobre" }, el("div", { class: "carregando" },
        icone("loader-circle", "girando"), "Abrindo o mapa…"));
      area.append(destino, espera);
      let v;
      try {
        v = await montarCidade(destino, ctx, rota_, anterior_);
      } catch (e) {
        if (minha !== vez) return;
        console.error(e);
        limpar(area).append(el("div", { class: "tela-cheia" }, el("h2", {}, "Não foi possível abrir o mapa"),
          el("p", { class: "ajuda" }, String((e && e.message) || e))));
        return;
      }
      if (minha !== vez) { try { v.desmontar(); } catch { /* */ } return; }
      espera.remove();
      vista = v;
      window.dispatchEvent(new Event("resize"));
    } else {
      area.className = "tela-inicio";
      const destino = el("div", { class: "vista" });
      area.append(destino);
      vista = montarInicio(destino, ctx);
      carregarLeaflet().catch(() => {});      // o mapa da cidade abre mais rapido
    }
  }

  await mostrar(rota, anterior);

  return {
    desmontar() {
      vez++;
      if (vista && vista.desmontar) vista.desmontar();
      vista = null;
    },
    trocarRota(nova, ant) {
      if (rotaAtual && nova.tela === rotaAtual.tela && nova.cid === rotaAtual.cid) return;
      mostrar(nova, ant);
    },
    podeSair() {
      return vista && vista.podeSair ? vista.podeSair() : true;
    },
    // usado pelos testes
    get vista() { return vista; },
  };
}
