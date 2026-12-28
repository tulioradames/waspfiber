// W1.2: lixeira - o que foi excluido (cidades e backbones na tela inicial; locais e
// tracados em cada cidade) e o botao de restaurar.
import { el, icone, botao, dialogo, avisar, limpar, quantos } from "../../ui.mjs";
import { rotuloTipo } from "../../mapa.mjs";
import { textoErro } from "./comum.mjs";

/** "2026-12-28 14:30" -> "28/12/2026 14:30" */
const data = (t) => String(t || "").replace(/^(\d{4})-(\d\d)-(\d\d)/, "$3/$2/$1");
const excluido = (i) => "excluído em " + data(i.excluido_em) + (i.excluido_por ? " por " + i.excluido_por : "");

/** buscar() -> {linhas: [{nome, sub, restaurar()}], dias}. Resolve true se algo voltou. */
async function janela(titulo, vazio, buscar) {
  let mudou = false;
  let ocupado = false;
  const ajuda = el("p", { class: "ajuda" }, "Carregando…");
  const lista = el("div", { class: "lista-lixeira" });
  async function encher() {
    try {
      const { linhas, dias } = await buscar();
      ajuda.textContent = "O que foi excluído fica aqui por " + dias + " dias. Restaurar traz de volta para toda a empresa.";
      limpar(lista);
      if (!linhas.length) lista.append(el("div", { class: "vazio" }, vazio));
      for (const l of linhas) {
        const bt = botao("Restaurar", async () => {
          if (ocupado) return;
          ocupado = true;
          bt.disabled = true;
          try {
            avisar(await l.restaurar(), "ok");
            mudou = true;
            await encher();
          } catch (e) {
            avisar(textoErro(e), "erro");
            if (e.status === 404) await encher();     // outra pessoa ja restaurou
          } finally { ocupado = false; bt.disabled = false; }
        }, "pequeno", "undo-2");
        lista.append(el("div", { class: "fila-item" }, el("div", {}, el("b", {}, l.nome), el("div", { class: "ajuda" }, l.sub)), bt));
      }
    } catch (e) {
      ajuda.textContent = "";
      limpar(lista).append(el("div", { class: "vazio" }, icone("cloud-off", "ic-16"), " " + textoErro(e)));
    }
  }
  const fim = dialogo({ titulo, corpo: el("div", {}, ajuda, lista), classe: "largo",
    botoes: [{ texto: "Fechar", valor: true, primario: true }] });
  encher();
  await fim;
  return mudou;
}

export function lixeiraCidades(ctx) {
  return janela("Lixeira", "Nenhuma cidade ou backbone na lixeira.", async () => {
    const r = await ctx.api.lixeiraCidades();
    return { dias: r.dias, linhas: r.cidades.map((c) => ({
      nome: c.titulo,
      sub: [c.categoria === "backbone" ? "Backbone" : "Cidade", quantos(c.diagramas, "item no mapa", "itens no mapa"), excluido(c)].join("  ·  "),
      restaurar: async () => {
        const volta = await ctx.api.restaurarCidade(c.lixo);
        ctx.cidades = null;
        return volta.titulo + " voltou.";
      } })) };
  });
}

export function lixeiraDaCidade(ctx, cidade) {
  return janela("Lixeira - " + cidade.titulo, "Nenhum local ou traçado na lixeira.", async () => {
    const r = await ctx.api.lixeiraDaCidade(cidade.id);
    return { dias: r.dias, linhas: [...r.itens.map((i) => ({
      quando: i.excluido_em,
      nome: i.titulo,
      sub: [rotuloTipo(i.tipo), i.equipamentos ? quantos(i.equipamentos, "equipamento") : "", i.fusoes ? quantos(i.fusoes, "fusão", "fusões") : "",
        i.fotos ? quantos(i.fotos, "foto") : "", i.erro, excluido(i)].filter(Boolean).join("  ·  "),
      restaurar: async () => {
        const volta = await ctx.api.restaurarDiagrama(cidade.id, i.lixo);
        return i.titulo + " voltou para o mapa." + (volta.mesmo_id ? "" : " Confira as ligações de cabo dele: o lugar já estava ocupado por outro.");
      } })), ...r.tracados.map((t) => ({
      quando: t.excluido_em,
      nome: t.nome || "(sem nome)",
      sub: ["Traçado", quantos(t.pontos, "ponto"), excluido(t)].join("  ·  "),
      restaurar: async () => { await ctx.api.restaurarTracados(cidade.id, [t.id]); return "Traçado " + (t.nome || "") + " voltou."; } }))]
      .sort((a, b) => (a.quando < b.quando ? 1 : a.quando > b.quando ? -1 : 0)) };
  });
}
