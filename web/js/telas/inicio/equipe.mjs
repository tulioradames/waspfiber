// W1.0: a pessoa logada (menu do topo) e a equipe da empresa: pedidos de acesso,
// nivel (gestor/tecnico), desativar/ativar contas (so gestores - o servidor confere de novo).
import { el, icone, menuDe, dialogo, confirmar, perguntar, avisar, limpar } from "../../ui.mjs";
import { textoErro } from "./comum.mjs";

const PAPEL = { admin: "Administrador", gestor: "Gestor", tecnico: "Técnico", usuario: "Técnico" };
export function rotuloPapel(p) { return PAPEL[p] || p || "Técnico"; }

function iniciais(nome) {
  const partes = String(nome || "?").trim().split(/\s+/).filter(Boolean);
  return ((partes[0] || "?")[0] + (partes.length > 1 ? partes[partes.length - 1][0] : "")).toUpperCase();
}

/** botao com o nome de quem esta logado; abre o menu (Equipe, Sair) */
export function botaoUsuario(ctx, { aoMudarEquipe = null } = {}) {
  const eu = ctx.eu;
  const bt = el("button", { type: "button", class: "bt-usuario", title: eu.usuario || "",
    "aria-haspopup": "menu", onclick: () => menuDe(bt, [
      { titulo: eu.empresa_nome || eu.empresa || "" },
      { texto: (eu.nome || eu.usuario || "") + "  ·  " + rotuloPapel(eu.papel), icone: "user-check", desativado: true },
      ctx.ehGestor() ? { texto: "Equipe e pedidos de acesso…", icone: "users",
        acao: async () => { await dialogoEquipe(ctx); if (aoMudarEquipe) aoMudarEquipe(); } } : null,
      "-",
      { texto: "Sair", icone: "log-out", acao: () => ctx.sair() },
    ]) },
  el("span", { class: "avatar" }, iniciais(eu.nome || eu.usuario)),
  el("span", { class: "bt-usuario-nome" }, eu.nome || eu.usuario || ""),
  icone("chevron-down", "ic-14"));
  return bt;
}

/** quantos pedidos esperam (0 se nao for gestor ou der erro) */
export async function contarPedidos(ctx) {
  if (!ctx.ehGestor()) return 0;
  try { return (await ctx.api.pedidos()).length; } catch { return 0; }
}

/** Equipe: pedidos de acesso (se houver) + pessoas ativas (desativar) + reativar */
export async function dialogoEquipe(ctx) {
  const api = ctx.api;
  const corpo = el("div", { class: "equipe" });
  const status = el("div", { class: "ajuda", role: "status" });
  let mudou = false;

  async function encher() {
    limpar(corpo).append(el("div", { class: "carregando" }, icone("loader-circle", "girando"), "Carregando…"));
    let pedidos = [], usuarios = [];
    try {
      [pedidos, usuarios] = await Promise.all([api.pedidos(), api.usuarios()]);
    } catch (e) {
      limpar(corpo).append(el("p", { class: "erro-form" }, textoErro(e)));
      return;
    }
    limpar(corpo);
    if (pedidos.length) {
      corpo.append(el("h3", { class: "secao" }, "Pedidos de acesso (" + pedidos.length + ")"),
        el("p", { class: "ajuda" }, "Contas criadas com o e-mail da empresa. Gestor: cuida da empresa "
          + "(libera acessos). Técnico: documenta e também exclui."));
      const lista = el("div", { class: "cartoes" });
      for (const p of pedidos) {
        lista.append(el("div", { class: "cartao-pessoa" },
          el("div", { class: "meio" }, el("div", { class: "nome" }, p.nome || p.email),
            el("div", { class: "sub" }, p.email + (p.criado_em ? "  ·  pediu em " + p.criado_em : ""))),
          el("button", { type: "button", class: "bt pequeno primario", onclick: () => decidir(p, true, "tecnico") },
            icone("check", "ic-14"), "Liberar técnico"),
          el("button", { type: "button", class: "bt pequeno", onclick: () => decidir(p, true, "gestor") },
            icone("check", "ic-14"), "Liberar gestor"),
          el("button", { type: "button", class: "bt pequeno perigo", onclick: () => decidir(p, false) },
            icone("x", "ic-14"), "Recusar")));
      }
      corpo.append(lista);
    }
    corpo.append(el("h3", { class: "secao" }, "Pessoas com acesso (" + usuarios.length + ")"),
      el("p", { class: "ajuda" }, "Gestor: cuida da equipe (libera acessos, define o nível e desativa contas). "
        + "Técnico: usa todas as ferramentas, sem mexer na equipe."));
    const tabela = el("div", { class: "cartoes" });
    for (const u of usuarios) {
      const souEu = u.login === ctx.eu.usuario;
      tabela.append(el("div", { class: "cartao-pessoa" },
        el("span", { class: "avatar pequeno" }, iniciais(u.nome || u.login)),
        el("div", { class: "meio" }, el("div", { class: "nome" }, (u.nome || u.login) + (souEu ? "  (você)" : "")),
          el("div", { class: "sub" }, u.login)),
        souEu || u.papel === "admin"
          ? el("span", { class: "pilula" + (u.papel === "admin" || u.papel === "gestor" ? " ok-p" : "") }, rotuloPapel(u.papel))
          : seletorPapel(u),
        souEu ? el("span", { style: { width: "104px" } }) : el("button", { type: "button", class: "bt pequeno perigo",
          title: "Tira o acesso na hora (as sessões dessa pessoa são encerradas)",
          onclick: () => desativar(u) }, icone("user-x", "ic-14"), "Desativar")));
    }
    if (!usuarios.length) tabela.append(el("div", { class: "vazio" }, "Ninguém com acesso ativo."));
    corpo.append(tabela,
      el("div", { class: "linha-acoes" },
        el("button", { type: "button", class: "bt pequeno", onclick: reativar }, icone("user-check", "ic-14"),
          "Reativar uma conta desativada…")),
      status);
  }

  function seletorPapel(u) {
    const atual = u.papel === "gestor" ? "gestor" : "tecnico";
    const campo = el("select", { class: "campo nivel", title: "Nível de acesso", "aria-label": "Nível de " + (u.nome || u.login),
      onchange: () => mudarPapel(u, campo, atual) },
    ["tecnico", "gestor"].map((p) => el("option", { value: p }, rotuloPapel(p))));
    campo.value = atual;
    return campo;
  }

  async function mudarPapel(u, campo, atual) {
    const papel = campo.value;
    const nome = u.nome || u.login;
    if (!(await confirmar("Mudar nível", nome + " (" + u.login + ") passa a ser " + rotuloPapel(papel).toLowerCase() + ".\n\n"
        + (papel === "gestor" ? "Vai poder liberar acessos, definir o nível das pessoas e desativar contas."
          : "Deixa de poder liberar acessos, definir níveis e desativar contas."), { sim: "Mudar para " + rotuloPapel(papel).toLowerCase() }))) {
      campo.value = atual;
      return;
    }
    try {
      await api.definirPapelUsuario(u.login, papel);
      mudou = true;
      avisar(nome + " agora é " + rotuloPapel(papel).toLowerCase() + ".", "ok");
    } catch (e) {
      avisar(textoErro(e), "erro");
    }
    encher();
  }

  async function decidir(p, aprovar, papel = "tecnico") {
    if (!aprovar && !(await confirmar("Recusar pedido", "Recusar o acesso de " + p.email
        + "? A conta pedida é apagada.", { sim: "Recusar", perigo: true }))) return;
    try {
      await api.decidirPedido(p.email, aprovar, papel);
      mudou = true;
      avisar(aprovar ? p.email + " liberado como " + rotuloPapel(papel).toLowerCase() + "." : "Pedido recusado.", "ok");
    } catch (e) {
      avisar(textoErro(e), "erro");
    }
    encher();
  }

  async function desativar(u) {
    if (!(await confirmar("Desativar conta", "Desativar a conta de " + (u.nome || u.login) + " (" + u.login
        + ")?\n\nO acesso sai na hora, em todos os aparelhos. Dá para reativar depois.",
    { sim: "Desativar", perigo: true }))) return;
    try {
      await api.definirStatusUsuario(u.login, false);
      mudou = true;
      avisar("Conta de " + (u.nome || u.login) + " desativada.", "ok");
    } catch (e) {
      avisar(textoErro(e), "erro");
    }
    encher();
  }

  async function reativar() {
    const login = await perguntar("Reativar conta", "E-mail (login) da conta desativada:", "",
      { obrigatorio: true });
    if (!login || !login.trim()) return;
    try {
      await api.definirStatusUsuario(login.trim().toLowerCase(), true);
      mudou = true;
      avisar("Conta " + login.trim() + " reativada.", "ok");
    } catch (e) {
      avisar(textoErro(e), "erro");
    }
    encher();
  }

  const fim = dialogo({ titulo: "Equipe e pedidos de acesso", corpo, classe: "largo",
    botoes: [{ texto: "Fechar", valor: true, primario: true }] });
  encher();
  await fim;
  return mudou;
}
