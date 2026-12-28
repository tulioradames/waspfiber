// W1.0: WaspFiber no navegador - sessao, rotas e a tela de acesso.
//
// Rotas (no #, o botao Voltar do navegador funciona):
//   #/                         inicio: cidades e backbones
//   #/cidade/<cid>             mapa e locais da cidade
//   #/cidade/<cid>/d/<did>     editor do diagrama
//
// Cada tela e um modulo com  montar(raiz, ctx, params) -> {desmontar?, podeSair?}
// podeSair() (pode ser async) devolve false pra ficar (ex.: alteracoes sem salvar).

import { Api, ErroServidor } from "./api.mjs";
import { nucleo } from "./nucleo.mjs";
import { el, limpar, icone, avisar, dialogo, mensagem, botao, creditos, quantos, confirmar, baixar } from "./ui.mjs";
import * as fila from "./fila.mjs";

export const VERSAO_WEB = "W1.2.1";
const api = new Api();
const raiz = document.getElementById("app");

const ctx = {
  api, nucleo, VERSAO_WEB,
  ir(hash, { trocar = false } = {}) {
    if (location.hash === hash) return rotear();
    if (trocar) { history.replaceState(null, "", hash); rotear(); } else location.hash = hash;
  },
  get eu() { return api.info || {}; },
  ehGestor() { return ["admin", "gestor"].includes(String((api.info || {}).papel || "")); },
  async sair() {
    if (!(await podeSairDaTela())) return;
    await api.sair();
    ctx.cidades = null;
    mostrarAcesso();          // desmonta a tela que estava aberta
    atualizarFila();
  },
  erro(e, titulo = "Algo deu errado") {
    if (e instanceof ErroServidor || (e && e.message)) return mensagem(titulo, e.message, "erro");
    return mensagem(titulo, String(e), "erro");
  },
  /** false = a pessoa ja foi pra outra tela (quem ainda esta montando deve parar) */
  rotaAtiva: (rota) => rota === rotaAtual,
  /** cidades em cache (a tela inicial e o editor usam) */
  cidades: null,
  async cidade(cid) {
    if (!ctx.cidades || !ctx.cidades.some((c) => c.id === cid)) ctx.cidades = await api.cidades();
    return ctx.cidades.find((c) => c.id === cid) || null;
  },
};

// ---------------------------------------------------------------- rotas
let telaAtual = null;
let rotaAtual = null;
const hashDaRota = (r) => "#/" + (r.cid ? "cidade/" + encodeURIComponent(r.cid) + (r.did ? "/d/" + encodeURIComponent(r.did) : "") : "");

function lerRota() {
  const partes = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (partes[0] === "cidade" && partes[1] && partes[2] === "d" && partes[3])
    return { tela: "editor", cid: partes[1], did: partes[3] };
  if (partes[0] === "cidade" && partes[1]) return { tela: "cidade", cid: partes[1] };
  return { tela: "inicio" };
}

const MODULOS = {
  inicio: () => import("./telas/inicio.mjs"),
  cidade: () => import("./telas/inicio.mjs"),
  editor: () => import("./telas/editor.mjs"),
};

async function podeSairDaTela() {
  if (!telaAtual || !telaAtual.podeSair) return true;
  try { return (await telaAtual.podeSair()) !== false; } catch { return true; }
}

async function rotear() {
  if (!api.logado) return mostrarAcesso();
  const rota = lerRota();
  const mesmaTela = rotaAtual && telaAtual && rotaAtual.tela !== "editor" && rota.tela !== "editor"
    && telaAtual.trocarRota;
  if (rotaAtual && JSON.stringify(rota) !== JSON.stringify(rotaAtual) && !mesmaTela) {
    if (!(await podeSairDaTela())) {
      history.pushState(null, "", hashDaRota(rotaAtual));     // fica: o endereco volta a ser o desta tela
      return;
    }
  }
  const anterior = rotaAtual;
  rotaAtual = rota;
  if (mesmaTela) {                    // inicio <-> cidade: a mesma tela troca so o que mostra
    telaAtual.trocarRota(rota, anterior);
    return;
  }
  if (telaAtual && telaAtual.desmontar) { try { telaAtual.desmontar(); } catch (e) { console.error(e); } }
  telaAtual = null;
  limpar(raiz).append(el("div", { class: "tela-cheia" }, el("div", { class: "carregando" },
    icone("loader-circle", "girando"), "Carregando…")));
  try {
    const mod = await MODULOS[rota.tela]();
    if (rotaAtual !== rota) return;        // a pessoa ja foi pra outro lugar
    limpar(raiz);
    const tela = (await mod.montar(raiz, ctx, rota, anterior)) || {};
    if (rotaAtual !== rota) {              // saiu enquanto carregava: nao deixa atalhos vivos
      if (tela.desmontar) tela.desmontar();
      return;
    }
    telaAtual = tela;
  } catch (e) {
    console.error(e);
    if (rotaAtual !== rota) return;
    limpar(raiz).append(el("div", { class: "tela-cheia" },
      el("h2", {}, "Não foi possível abrir esta tela"), el("p", { class: "ajuda" }, String(e.message || e)),
      botao("Voltar ao início", () => ctx.ir("#/"), "primario")));
  }
}

window.addEventListener("hashchange", rotear);
window.addEventListener("beforeunload", (ev) => {
  if (!trocandoConta && telaAtual && telaAtual.alterado && telaAtual.alterado()) { ev.preventDefault(); ev.returnValue = ""; }
});

// ---------------------------------------------------------------- acesso
function marca(tamanho = 40) {
  return el("div", { class: "marca" },
    el("img", { src: "/site/icone.png?v=2", width: tamanho, height: tamanho, alt: "" }),
    el("div", {}, el("div", { class: "nome" }, "WaspFiber"),
      el("div", { class: "sub" }, "Diagramas de fusão FTTH")));
}

function formEntrar(aoEntrar, { emailInicial = "", compacto = false } = {}) {
  const email = el("input", { class: "campo", type: "email", autocomplete: "username", value: emailInicial,
    placeholder: "voce@provedor.com.br", required: true });
  const senha = el("input", { class: "campo", type: "password", autocomplete: "current-password", required: true });
  const manter = el("input", { type: "checkbox", id: "manter" });
  const empresa = el("div", { class: "ajuda" });
  const erro = el("div", { class: "erro-form", role: "alert" });
  const entrar = el("button", { class: "bt primario", type: "submit", style: { width: "100%" } }, "Entrar");
  let relogio = null;
  email.addEventListener("input", () => {
    clearTimeout(relogio);
    empresa.textContent = "";
    const v = email.value.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) return;
    relogio = setTimeout(async () => {
      try { empresa.textContent = "Empresa: " + (await api.empresaDoEmail(v)).empresa_nome; }
      catch { empresa.textContent = ""; }
    }, 350);
  });
  const form = el("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    erro.textContent = "";
    entrar.disabled = true;
    entrar.textContent = "Entrando…";
    try {
      await api.entrar(email.value.trim(), senha.value, manter.checked);
      await aoEntrar();
      atualizarFila();
      sincronizar();
    } catch (e) {
      erro.textContent = e.message;
      senha.select();
    } finally {
      entrar.disabled = false;
      entrar.textContent = "Entrar";
    }
  } },
  el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "E-mail"), email, empresa),
  el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Senha"), senha),
  compacto ? null : el("label", { class: "linha-check", for: "manter" }, manter, "Manter conectado neste computador"),
  entrar, erro);
  setTimeout(() => (emailInicial ? senha : email).focus(), 0);
  return form;
}

function formCriarConta(aoVoltar) {
  const nome = el("input", { class: "campo", autocomplete: "name", required: true });
  const email = el("input", { class: "campo", type: "email", autocomplete: "email", required: true });
  const senha = el("input", { class: "campo", type: "password", autocomplete: "new-password", required: true });
  const senha2 = el("input", { class: "campo", type: "password", autocomplete: "new-password", required: true });
  const erro = el("div", { class: "erro-form", role: "alert" });
  const enviar = el("button", { class: "bt primario", type: "submit", style: { width: "100%" } }, "Criar conta");
  const form = el("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    erro.textContent = "";
    if (senha.value !== senha2.value) { erro.textContent = "As duas senhas não são iguais."; return; }
    enviar.disabled = true;
    try {
      const r = await api.criarConta(nome.value.trim(), email.value.trim(), senha.value);
      await mensagem("Conta criada", r.mensagem || "Enviamos um link de confirmação para o seu e-mail. "
        + "Abra o link para liberar a conta e depois entre aqui.", "ok");
      aoVoltar(email.value.trim());
    } catch (e) {
      erro.textContent = e.message;
    } finally {
      enviar.disabled = false;
    }
  } },
  el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Seu nome"), nome),
  el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "E-mail da empresa"), email,
    el("div", { class: "ajuda" }, "Use o e-mail com o domínio do seu provedor.")),
  el("div", { class: "grade-2" },
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Senha"), senha),
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Repita a senha"), senha2)),
  el("div", { class: "ajuda", style: { marginBottom: "14px" } }, "A senha precisa ter pelo menos 8 caracteres."),
  enviar, erro);
  setTimeout(() => nome.focus(), 0);
  return form;
}

function mostrarAcesso(modo = "entrar", emailInicial = "") {
  if (telaAtual && telaAtual.desmontar) { try { telaAtual.desmontar(); } catch { /* */ } }
  telaAtual = null;
  rotaAtual = null;
  document.title = "WaspFiber";
  const lado = el("div", { class: "acesso-lado" },
    el("img", { class: "vespa", src: "/site/logo.png?v=2", alt: "" }),
    el("div", {}, el("h2", {}, "A rede de fibra da sua empresa, documentada e no mesmo lugar."),
      el("p", {}, "Cidades, mapas, CEOs, CTOs e diagramas de fusão, os mesmos do aplicativo de campo.")));
  const caixa = el("div", { class: "acesso-form" }, marca(44));
  if (modo === "entrar") {
    caixa.append(el("h1", {}, "Entrar"), el("p", { class: "intro" }, "Use o e-mail e a senha da sua conta WaspFiber."),
      formEntrar(async () => { limpar(raiz); rotear(); }, { emailInicial }),
      el("div", { class: "troca" }, "Ainda não tem conta? ",
        el("button", { type: "button", onclick: () => mostrarAcesso("criar") }, "Criar conta")));
  } else {
    caixa.append(el("h1", {}, "Criar conta"),
      el("p", { class: "intro" }, "Depois de criar, abra o link que chega no seu e-mail e confirme com esta mesma senha."),
      formCriarConta((e) => mostrarAcesso("entrar", e)),
      el("div", { class: "troca" }, "Já tem conta? ",
        el("button", { type: "button", onclick: () => mostrarAcesso("entrar") }, "Entrar")));
  }
  caixa.append(el("div", { class: "creditos-acesso" }, creditos(VERSAO_WEB)));
  limpar(raiz).append(el("div", { class: "acesso" }, caixa, lado));
}

// sessao vencida no meio do trabalho: login por cima, sem sair da tela
let reentrando = null;
let trocandoConta = false;
api.reautenticar = () => {
  if (reentrando) return reentrando;
  if (!rotaAtual) return Promise.resolve(false);
  const { usuario: emailAntes = "", empresa: empresaAntes = "" } = api.info || {};
  reentrando = new Promise((resolver) => {
    let entrou = false;
    const corpo = el("div", {}, el("p", {}, "Sua sessão venceu. Entre de novo para continuar: nada do que está aberto foi perdido."));
    const fim = dialogo({ titulo: "Entrar de novo", corpo, botoes: [] });
    corpo.append(formEntrar(async () => {
      if (emailAntes && (api.info.usuario !== emailAntes || api.info.empresa !== empresaAntes)) {
        // outra conta: o que esta aberto e da conta de antes (fica na recuperacao dela)
        trocandoConta = true;
        location.reload();
        return;
      }
      entrou = true;
      corpo.closest(".dialogo").querySelector(".dialogo-cab .bi").click();
    }, { emailInicial: emailAntes.includes("@") ? emailAntes : "", compacto: true }));
    fim.then(() => { reentrando = null; resolver(entrou); });
  });
  return reentrando;
};

// ---------------------------------------------------------------- fila de envio
const lblFila = el("span", {});
const faixaFila = el("div", { class: "fila-envio", hidden: true, role: "status" }, icone("cloud-off", "ic-16"), lblFila,
  el("button", { type: "button", class: "bt pequeno", onclick: () => verFila() }, "Ver"),
  el("button", { type: "button", class: "bt pequeno primario", onclick: () => sincronizar(true) }, "Enviar"));
document.body.append(faixaFila);

async function atualizarFila() {
  const n = api.logado ? (await fila.itens(api)).length : 0;
  faixaFila.hidden = !n;
  lblFila.textContent = quantos(n, "diagrama") + " aguardando envio";
}

/** manda o que ficou guardado sem conexao (sozinho a cada minuto e quando a internet volta) */
async function sincronizar(pedido = false) {
  if (!api.logado || !(await fila.itens(api)).length) return;
  const r = await fila.enviar(api);
  if (r.enviados.length) avisar("Enviado ao servidor: " + r.enviados.join(", ") + ".", "ok");
  if (r.copias.length) {
    mensagem("Enviado como cópia", "Alguém salvou o mesmo diagrama (ou ele foi excluído) enquanto você estava sem conexão. "
      + "Nada se perdeu: o que você salvou virou uma cópia na mesma cidade:\n\n" + r.copias.join("\n"), "aviso");
  }
  if (pedido && r.erros.length) mensagem("Fila de envio", "O servidor recusou:\n\n" + r.erros.join("\n"), "erro");
  else if (pedido && r.semServidor) avisar("O servidor ainda não respondeu. Tento de novo sozinho a cada minuto.");
}

async function verFila() {
  const lista = el("div", {});
  async function encher() {
    const itens = await fila.itens(api);
    limpar(lista).append(...itens.map((i) => el("div", { class: "fila-item" },
      el("div", {}, el("b", {}, i.titulo || i.did), el("div", { class: "ajuda" },
        [i.cidade, "salvo em " + new Date(i.quando).toLocaleString("pt-BR")].filter(Boolean).join("  ·  ")),
      i.erro ? el("div", { class: "erro-form" }, i.erro) : null),
      el("button", { type: "button", class: "bt pequeno", title: "Guardar um arquivo .wasp.json neste computador",
        onclick: () => baixar((i.titulo || i.did).replace(/[\\/:*?"<>|]+/g, "-") + ".wasp.json",
          new TextEncoder().encode(JSON.stringify(i.conteudo, null, 1)), "application/json") }, "Baixar"),
      el("button", { type: "button", class: "bt pequeno perigo", onclick: async () => {
        if (await confirmar("Descartar", `Descartar o que você salvou em "${i.titulo || i.did}" e ainda não chegou no servidor?\n\nNão dá para desfazer.`,
          { sim: "Descartar", perigo: true })) { await fila.comTrava(() => fila.tirar(api, i.cid, i.did)); await encher(); }
      } }, "Descartar"))));
    if (!itens.length) lista.append(el("p", { class: "ajuda" }, "Nada aguardando envio."));
  }
  await encher();
  if (await dialogo({ titulo: "Aguardando envio", corpo: el("div", {}, el("p", { class: "ajuda" },
    "Salvos sem conexão e guardados neste navegador. Sobem sozinhos quando o servidor responder."), lista),
  botoes: [{ texto: "Fechar", valor: null }, { texto: "Enviar agora", valor: "enviar", primario: true }] }) === "enviar") sincronizar(true);
}

fila.eventos.addEventListener("mudou", atualizarFila);
window.addEventListener("online", () => sincronizar());
setInterval(() => sincronizar(), 60000);

// ---------------------------------------------------------------- inicio
async function iniciar() {
  nucleo.pronto.catch(() => { /* o editor mostra o erro se precisar */ });
  if (api.logado) {
    try {
      await api.eu();
    } catch (e) {
      if (e.status === 401) api.esquecer();
      else if (e.status === 410) { await mensagem("WaspFiber", e.message, "aviso"); }
    }
  }
  rotear();
  atualizarFila();
  sincronizar();
}

iniciar();
