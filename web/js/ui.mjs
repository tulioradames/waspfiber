// W1.0: componentes da interface (dialogos, menus, avisos, icones).
// Nada de innerHTML com texto de fora: tudo e montado com el(), que usa
// textContent - nome de cidade ou equipamento nunca vira HTML.

// fora de vendor/ (que o servidor guarda por 1 ano): muda quando um icone muda
export const URL_ICONES = new URL("../icones.svg", import.meta.url).href;
const SVG = "http://www.w3.org/2000/svg";

/** el("div", {class: "x", onclick: f}, "texto", outroNo, [lista]) */
export function el(tag, attrs, ...filhos) {
  const no = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") no.addEventListener(k.slice(2), v);
    else if (k === "class") no.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(no.style, v);
    else if (k === "dados") for (const [dk, dv] of Object.entries(v)) no.dataset[dk] = dv;
    else if (k in no && typeof v !== "string") no[k] = v;
    else no.setAttribute(k, v === true ? "" : String(v));
  }
  anexar(no, filhos);
  return no;
}

export function anexar(no, filhos) {
  for (const f of filhos.flat(Infinity)) {
    if (f === null || f === undefined || f === false) continue;
    no.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return no;
}

export function limpar(no) {
  while (no.firstChild) no.firstChild.remove();
  return no;
}

export function icone(nome, classe = "") {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", ("ic " + classe).trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG, "use");
  use.setAttribute("href", URL_ICONES + "#" + nome);
  svg.append(use);
  return svg;
}

/** botao com icone (e dica). opcoes: {titulo, classe, onclick, atalho} */
export function botaoIcone(nome, titulo, onclick, classe = "") {
  return el("button", { class: ("bi " + classe).trim(), type: "button", title: titulo,
    "aria-label": titulo, onclick }, icone(nome));
}

export function botao(texto, onclick, classe = "", nomeIcone = null) {
  return el("button", { class: ("bt " + classe).trim(), type: "button", onclick },
    nomeIcone ? icone(nomeIcone, "ic-16") : null, texto);
}

// ---------------------------------------------------------------- avisos
let caixaAvisos = null;
/** aviso rapido no rodape. tipo: "info" | "ok" | "erro" */
export function avisar(texto, tipo = "info", ms = 4200) {
  if (!caixaAvisos) caixaAvisos = document.body.appendChild(el("div", { class: "avisos", role: "status" }));
  const nomes = { ok: "circle-check", erro: "circle-alert", info: "info" };
  const a = el("div", { class: "aviso " + tipo }, icone(nomes[tipo] || "info"), el("span", {}, texto));
  caixaAvisos.append(a);
  setTimeout(() => a.remove(), tipo === "erro" ? Math.max(ms, 7000) : ms);
}

// ---------------------------------------------------------------- dialogos
const pilhaDialogos = [];

export function dialogoAberto() {
  return pilhaDialogos.length > 0 || !!document.querySelector(".menu");
}

/**
 * Dialogo modal. Resolve com o valor do botao escolhido (null = fechou).
 * botoes: [{texto, valor, primario, perigo, esquerda}]
 * antesDeFechar(valor) pode devolver false (ou Promise<false>) pra nao fechar.
 */
export function dialogo({ titulo, corpo, botoes = [{ texto: "OK", valor: true, primario: true }],
                          classe = "", antesDeFechar = null, foco = null }) {
  return new Promise((resolver) => {
    const anterior = document.activeElement;
    const pe = el("div", { class: "dialogo-pe" });
    const caixa = el("div", { class: ("dialogo " + classe).trim(), role: "dialog", "aria-modal": "true" },
      el("div", { class: "dialogo-cab" }, el("h2", {}, titulo),
        botaoIcone("x", "Fechar (Esc)", () => fechar(null))),
      el("div", { class: "dialogo-corpo" }, corpo || null), pe);
    const veu = el("div", { class: "veu" }, caixa);
    let fechando = false;
    async function fechar(valor) {
      if (fechando) return;
      if (antesDeFechar && valor !== null) {
        fechando = true;
        let ok;
        try { ok = await antesDeFechar(valor); } finally { fechando = false; }
        if (ok === false) return;
      }
      fechando = true;
      veu.remove();
      document.removeEventListener("keydown", teclas, true);
      pilhaDialogos.splice(pilhaDialogos.indexOf(veu), 1);
      if (anterior && anterior.focus) anterior.focus();
      resolver(valor);
    }
    for (const b of botoes) {
      const bt = el("button", { type: "button",
        class: "bt" + (b.primario ? " primario" : "") + (b.perigo ? " perigo" : "") + (b.esquerda ? " esquerda" : ""),
        onclick: () => fechar(b.valor) }, b.texto);
      if (b.primario) bt.dataset.primario = "1";
      pe.append(bt);
    }
    function teclas(ev) {
      if (pilhaDialogos[pilhaDialogos.length - 1] !== veu) return;
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); fechar(null); }
      else if (ev.key === "Enter" && !ev.shiftKey && ev.target.tagName !== "TEXTAREA"
               && ev.target.tagName !== "BUTTON") {
        const p = pe.querySelector("[data-primario]");
        if (p) { ev.preventDefault(); ev.stopPropagation(); p.click(); }
      } else if (ev.key === "Tab") {
        const focaveis = [...caixa.querySelectorAll("button, input, select, textarea, [tabindex]")]
          .filter((n) => !n.disabled && n.offsetParent !== null);
        if (!focaveis.length) return;
        const i = focaveis.indexOf(document.activeElement);
        if (ev.shiftKey && i <= 0) { ev.preventDefault(); focaveis[focaveis.length - 1].focus(); }
        else if (!ev.shiftKey && i === focaveis.length - 1) { ev.preventDefault(); focaveis[0].focus(); }
      }
    }
    veu.addEventListener("mousedown", (ev) => { if (ev.target === veu) veu.dataset.fora = "1"; });
    document.addEventListener("keydown", teclas, true);
    pilhaDialogos.push(veu);
    document.body.append(veu);
    const alvo = (foco && caixa.querySelector(foco)) || caixa.querySelector("input, select, textarea")
      || pe.querySelector("[data-primario]") || pe.querySelector("button");
    if (alvo) setTimeout(() => { alvo.focus(); if (alvo.select && alvo.type === "text") alvo.select(); }, 0);
  });
}

export function mensagem(titulo, texto, tipo = "info") {
  const nomes = { erro: "circle-alert", aviso: "triangle-alert", info: "info", ok: "circle-check" };
  const cores = { erro: "var(--erro)", aviso: "var(--aviso)", info: "var(--acento)", ok: "var(--ok)" };
  const ic = icone(nomes[tipo] || "info", "ic-20");
  ic.style.color = cores[tipo] || cores.info;
  return dialogo({ titulo, corpo: el("div", { style: { display: "flex", gap: "12px" } },
    ic, el("p", { style: { margin: 0 } }, texto)) });
}

export async function confirmar(titulo, texto, { sim = "Sim", nao = "Cancelar", perigo = false } = {}) {
  const r = await dialogo({ titulo, corpo: el("p", {}, texto),
    botoes: [{ texto: nao, valor: false }, { texto: sim, valor: true, primario: true, perigo }] });
  return r === true;
}

/** pergunta um texto. Resolve com a string (pode ser "") ou null se cancelou. */
export async function perguntar(titulo, pergunta, inicial = "", { obrigatorio = false, dica = "" } = {}) {
  const r = await formulario(titulo, [{ nome: "v", rotulo: pergunta, valor: inicial, obrigatorio, ajuda: dica }]);
  return r ? r.v : null;
}

/**
 * Formulario generico. campos: [{nome, rotulo, tipo: texto|numero|senha|email|area|select|check|
 * radio|info, opcoes: [[valor, rotulo]], valor, obrigatorio, ajuda, min, max, passo, coluna}]
 * validar(valores) -> texto de erro (ou Promise) | null. Resolve com {nome: valor} ou null.
 */
export function formulario(titulo, campos, { validar = null, confirmar: textoOk = "OK", classe = "",
                                              intro = null, aoMudar = null } = {}) {
  const entradas = {};
  const corpo = el("div", {});
  if (intro) corpo.append(typeof intro === "string" ? el("p", {}, intro) : intro);
  let linhaAtual = null;
  for (const c of campos) {
    const id = "f" + Math.random().toString(36).slice(2, 9);
    let entrada, linha;
    if (c.tipo === "info") {
      linha = el("div", { class: "linha-campo ajuda" }, c.rotulo);
    } else if (c.tipo === "check") {
      entrada = el("input", { type: "checkbox", id, checked: !!c.valor });
      linha = el("label", { class: "linha-check", for: id }, entrada, c.rotulo);
    } else if (c.tipo === "radio") {
      entrada = el("div", { role: "radiogroup" });
      for (const [v, r] of c.opcoes) {
        const rid = id + "_" + v;
        entrada.append(el("label", { class: "linha-check", for: rid },
          el("input", { type: "radio", name: id, id: rid, value: v, checked: String(c.valor) === String(v) }), r));
      }
      linha = el("div", { class: "linha-campo" }, el("span", { class: "rotulo" }, c.rotulo), entrada);
    } else {
      if (c.tipo === "select") {
        entrada = el("select", { class: "campo", id });
        for (const [v, r] of c.opcoes) entrada.append(el("option", { value: v }, r));
        entrada.value = c.valor === undefined || c.valor === null ? (c.opcoes[0] || [""])[0] : c.valor;
      } else if (c.tipo === "area") {
        entrada = el("textarea", { class: "campo", id, rows: c.linhas || 5 });
        entrada.value = c.valor || "";
      } else {
        const tipos = { numero: "number", senha: "password", email: "email" };
        entrada = el("input", { class: "campo", id, type: tipos[c.tipo] || "text",
          autocomplete: c.autocomplete || "off", spellcheck: "false" });
        if (c.tipo === "numero") {
          if (c.min !== undefined) entrada.min = c.min;
          if (c.max !== undefined) entrada.max = c.max;
          entrada.step = c.passo || "any";
        }
        if (c.placeholder) entrada.placeholder = c.placeholder;
        entrada.value = c.valor === undefined || c.valor === null ? "" : c.valor;
      }
      linha = el("div", { class: "linha-campo" }, el("label", { class: "rotulo", for: id }, c.rotulo),
        entrada, c.ajuda ? el("div", { class: "ajuda" }, c.ajuda) : null);
    }
    if (entrada) entradas[c.nome] = { c, entrada };
    if (c.coluna) {
      if (!linhaAtual) { linhaAtual = el("div", { class: "grade-2" }); corpo.append(linhaAtual); }
      linhaAtual.append(linha);
      if (linhaAtual.children.length === 2) linhaAtual = null;
    } else {
      linhaAtual = null;
      corpo.append(linha);
    }
  }
  const erro = el("div", { class: "erro-form", role: "alert" });
  corpo.append(erro);
  const valores = () => {
    const v = {};
    for (const [nome, { c, entrada }] of Object.entries(entradas)) {
      if (c.tipo === "check") v[nome] = entrada.checked;
      else if (c.tipo === "radio") v[nome] = (entrada.querySelector("input:checked") || {}).value ?? null;
      else if (c.tipo === "numero") v[nome] = entrada.value === "" ? null : Number(entrada.value);
      else v[nome] = entrada.value;
    }
    return v;
  };
  if (aoMudar) corpo.addEventListener("input", () => aoMudar(valores(), entradas));
  return dialogo({ titulo, corpo, classe,
    botoes: [{ texto: "Cancelar", valor: null }, { texto: textoOk, valor: "ok", primario: true }],
    antesDeFechar: async () => {
      erro.textContent = "";
      const v = valores();
      for (const [nome, { c }] of Object.entries(entradas)) {
        if (c.obrigatorio && (v[nome] === null || String(v[nome]).trim() === "")) {
          erro.textContent = "Preencha: " + c.rotulo.replace(/:$/, "");
          entradas[nome].entrada.focus();
          return false;
        }
      }
      if (validar) {
        const msg = await validar(v);
        if (msg) { erro.textContent = msg; return false; }
      }
      return true;
    } }).then((r) => (r ? valores() : null));
}

// ---------------------------------------------------------------- menus
let menuAberto = null;
export function fecharMenu() {
  if (menuAberto) { menuAberto.fechar(); menuAberto = null; }
}

/** menu suspenso em (x, y). itens: [{texto, icone, acao, perigo, desativado, atalho}] | "-" | {titulo} */
export function menu(x, y, itens) {
  fecharMenu();
  const caixa = el("div", { class: "menu", role: "menu" });
  const botoes = [];
  for (const it of itens) {
    if (!it) continue;
    if (it === "-") { caixa.append(el("div", { class: "menu-sep" })); continue; }
    if (it.titulo) { caixa.append(el("div", { class: "menu-titulo" }, it.titulo)); continue; }
    const b = el("button", { class: "menu-item" + (it.perigo ? " perigo" : ""), type: "button",
      role: "menuitem", disabled: !!it.desativado,
      onclick: () => { fecharMenu(); it.acao && it.acao(); } },
    it.icone ? icone(it.icone, "ic-16") : el("span", { class: "ic ic-16" }), it.texto,
    it.atalho ? el("span", { class: "atalho" }, it.atalho) : null);
    botoes.push(b);
    caixa.append(b);
  }
  document.body.append(caixa);
  const r = caixa.getBoundingClientRect();
  caixa.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + "px";
  caixa.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + "px";
  let foco = -1;
  const teclas = (ev) => {
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); fecharMenu(); }
    else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      const ativos = botoes.filter((b) => !b.disabled);
      if (!ativos.length) return;
      foco = (foco + (ev.key === "ArrowDown" ? 1 : -1) + ativos.length) % ativos.length;
      ativos[foco].focus();
    }
  };
  const fora = (ev) => { if (!caixa.contains(ev.target)) fecharMenu(); };
  setTimeout(() => { document.addEventListener("mousedown", fora, true); }, 0);
  document.addEventListener("keydown", teclas, true);
  window.addEventListener("blur", fecharMenu);
  menuAberto = { fechar() {
    caixa.remove();
    document.removeEventListener("mousedown", fora, true);
    document.removeEventListener("keydown", teclas, true);
    window.removeEventListener("blur", fecharMenu);
  } };
}

/** menu ancorado embaixo de um botao */
export function menuDe(botaoNo, itens) {
  const r = botaoNo.getBoundingClientRect();
  menu(r.left, r.bottom + 4, itens);
}

// ---------------------------------------------------------------- arquivos
export function baixar(nome, conteudo, tipo = "application/octet-stream") {
  const blob = conteudo instanceof Blob ? conteudo : new Blob([conteudo], { type: tipo });
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: nome });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export function base64ParaBytes(b64) {
  const s = atob(b64);
  const bytes = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) bytes[i] = s.charCodeAt(i);
  return bytes;
}

export function bytesParaBase64(bytes) {
  let s = "";
  const passo = 0x8000;
  for (let i = 0; i < bytes.length; i += passo) s += String.fromCharCode.apply(null, bytes.subarray(i, i + passo));
  return btoa(s);
}

/** abre o seletor de arquivos. Resolve com [File] (vazio se cancelou). */
export function escolherArquivos(aceitar = "", multiplo = false) {
  return new Promise((resolver) => {
    const inp = el("input", { type: "file", accept: aceitar, multiple: multiplo, style: { display: "none" } });
    let feito = false;
    inp.addEventListener("change", () => { feito = true; resolver([...inp.files]); inp.remove(); });
    inp.addEventListener("cancel", () => { if (!feito) resolver([]); inp.remove(); });
    document.body.append(inp);
    inp.click();
  });
}

// ---------------------------------------------------------------- textos
export function quantos(n, singular, plural) {
  return n + " " + (n === 1 ? singular : (plural || singular + "s"));
}

export function quando(segundos) {
  if (!segundos) return "";
  const d = new Date(segundos * 1000);
  const hoje = new Date();
  const mesmoDia = d.toDateString() === hoje.toDateString();
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return mesmoDia ? "hoje às " + hora : d.toLocaleDateString("pt-BR") + " " + hora;
}

/** credito no rodape de todas as telas, como no Atlas */
export function creditos(versao = "") {
  return el("span", { class: "creditos" },
    "WaspFiber · Diagramas de fusão FTTH · Criado por Túlio Radamés" + (versao ? " · " + versao : ""));
}

export function semAcento(s) {
  return String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}
