// W1.0: dialogos do editor de diagrama - os mesmos campos e regras dos
// dialogos do programa de Windows (DialogNovoEquipamento, DialogLote,
// DialogPorta, DialogRastreio, DialogBusca, DialogPendencias, DialogLocal...).

import { el, icone, dialogo, formulario, mensagem, confirmar, avisar, quantos, limpar } from "../../ui.mjs";
import { mapaDeMarcar } from "./mapa-editor.mjs";

export const ICONE_TIPO = { CABO: "cable", DIO: "panel-top", ACOMODADOR: "split", OLT: "server",
  SWITCH: "network", RB: "router" };
const NOME_BASE_TIPO = { CABO: "Cabo", DIO: "DIO", ACOMODADOR: "Acomodador" };
export const OPCOES_CONECTOR = [["", "(manter como está)"], ["SC/APC", "SC/APC"], ["SC/UPC", "SC/UPC"],
  ["LC/APC", "LC/APC"], ["LC/UPC", "LC/UPC"]];
export const TIPOS_LOCAL = [["POP", "POP"], ["CEO", "CEO"], ["CTO", "CTO"], ["RESERVA", "Reserva Técnica"],
  ["FALHA", "Falha"], ["POSTE", "Poste"]];

export function nomeSugerido(tipo, existentes) {
  const base = NOME_BASE_TIPO[tipo] || tipo;
  const usados = new Set(existentes.map((n) => String(n).trim().toLowerCase()));
  let i = 1;
  while (usados.has((base + " " + i).toLowerCase())) i++;
  return base + " " + i;
}

const num = (v) => (v === null || v === undefined || v === "" ? NaN : Number(v));

// ---------------------------------------------------------------- equipamento
export async function dialogNovoEquipamento(K, tipos, existentes) {
  let sugestao = "";
  const inicial = tipos.includes(K.tipo_dio) ? K.tipo_dio : tipos[0];
  sugestao = nomeSugerido(inicial, existentes);
  const ajustar = (v, e) => {
    const tipo = v.tipo;
    const nome = e.nome.entrada;
    if (!nome.value.trim() || nome.value === sugestao) {
      sugestao = nomeSugerido(tipo, existentes);
      nome.value = sugestao;
    }
    const comQtd = [K.tipo_dio, K.tipo_cabo, K.tipo_acomodador].includes(tipo);
    e.qtd.entrada.disabled = !comQtd;
    e.qtd.entrada.closest(".linha-campo").querySelector(".rotulo").textContent =
      tipo === K.tipo_dio ? "Portas do DIO" : tipo === K.tipo_cabo ? "Fibras (FO)"
        : tipo === K.tipo_acomodador ? "Splitters iniciais" : "(portas vêm dos módulos)";
    e.fpt.entrada.disabled = tipo !== K.tipo_cabo;
    e.splitter.entrada.disabled = tipo !== K.tipo_acomodador;
    dica.textContent = {
      [K.tipo_dio]: "Cada porta tem dois lados: a traseira (fusão com a fibra do cabo, na bandeja) e a frente "
        + "(conector do cordão). Bandejas de 24 portas.",
      [K.tipo_cabo]: "Fibras e tubos no código de cores ABNT (verde, amarelo, branco, azul...). Cada fibra tem a "
        + "ponta A e a ponta B.",
      [K.tipo_acomodador]: "Cada splitter nasce com 1 entrada (ENT) e as saídas (S1, S2...). Dá para adicionar/trocar depois.",
    }[tipo] || "As portas de OLT/SWITCH/RB vêm das placas e grupamentos, cadastrados depois de criar o equipamento.";
  };
  const dica = el("p", { class: "ajuda" });
  const p = formulario("Novo equipamento", [
    { nome: "tipo", rotulo: "Tipo", tipo: "select", opcoes: tipos.map((t) => [t, t]), valor: inicial },
    { nome: "nome", rotulo: "Nome", valor: sugestao, obrigatorio: true },
    { nome: "qtd", rotulo: "Portas do DIO", tipo: "numero", valor: 24, min: 1, coluna: true },
    { nome: "fpt", rotulo: "Fibras por tubo", tipo: "numero", valor: K.fibras_por_tubo, min: 1, max: 24, coluna: true },
    { nome: "splitter", rotulo: "Tipo de splitter", tipo: "select", opcoes: K.splitters.map((s) => [s, s]), valor: "1x8" },
  ], {
    intro: dica, confirmar: "Criar",
    aoMudar: ajustar,
    validar: (v) => {
      const tipo = v.tipo;
      if (tipo === K.tipo_cabo && !(num(v.fpt) >= 1 && num(v.fpt) <= 24 && Number.isInteger(num(v.fpt)))) return "Informe de 1 a 24 fibras por tubo.";
      if ([K.tipo_dio, K.tipo_cabo, K.tipo_acomodador].includes(tipo)) {
        if (!Number.isInteger(num(v.qtd))) return "Informe um número inteiro.";
        if (num(v.qtd) < 1) return "Precisa ser pelo menos 1.";
        if (tipo === K.tipo_acomodador && num(v.qtd) > K.max_splitters) return `Máximo de ${K.max_splitters} splitters.`;
      }
      return null;
    },
  });
  disparar();
  const r = await p;
  if (!r) return null;
  return { nome: r.nome.trim(), tipo: r.tipo,
    qtd: [K.tipo_dio, K.tipo_cabo, K.tipo_acomodador].includes(r.tipo) ? num(r.qtd) : 0,
    fibras_por_tubo: r.tipo === K.tipo_cabo ? num(r.fpt) : null, splitter: r.splitter || "1x8" };
}
// formulario so chama aoMudar no input: um input sintetico logo depois de
// abrir ajusta os campos pro tipo inicial
function disparar() {
  setTimeout(() => {
    const c = document.querySelector(".veu:last-child .dialogo-corpo .campo");
    if (c) c.dispatchEvent(new Event("input", { bubbles: true }));
  }, 0);
}

export async function dialogLote(K, tipos, previa) {
  const inicial = tipos.includes(K.tipo_dio) ? K.tipo_dio : tipos[0];
  const textoPrevia = el("p", { class: "ajuda" });
  const ajustar = async (v, e) => {
    const tipo = v.tipo;
    const comLados = K.tipos_com_lados.includes(tipo);
    const rot = (n, t) => { e[n].entrada.closest(".linha-campo").querySelector(".rotulo").textContent = t; };
    if (comLados) {
      rot("portas", tipo === K.tipo_dio ? "Portas de cada DIO" : "Fibras de cada cabo");
      e.portas.entrada.disabled = false;
      e.qtd_mod.entrada.disabled = true;
      e.tipo_mod.entrada.disabled = true;
      rot("qtd_mod", `(${tipo} não tem módulos)`);
    } else {
      e.qtd_mod.entrada.disabled = false;
      e.tipo_mod.entrada.disabled = false;
      rot("qtd_mod", "Módulos em cada um");
      let valores;
      if (tipo === "OLT") { valores = Object.keys(K.placas_olt); e.portas.entrada.disabled = true; rot("portas", "(portas vêm das placas)"); }
      else if (tipo === K.tipo_acomodador) { valores = K.splitters; e.portas.entrada.disabled = true; rot("portas", "(portas vêm dos splitters)"); }
      else { valores = Object.keys(K.grupos_ativo); e.portas.entrada.disabled = false; rot("portas", "Portas de cada grupamento"); }
      const sel = e.tipo_mod.entrada;
      const atual = sel.value;
      if ([...sel.options].map((o) => o.value).join() !== valores.join()) {
        limpar(sel);
        for (const x of valores) sel.append(el("option", { value: x }, x));
        sel.value = valores.includes(atual) ? atual : valores[0];
      }
    }
    textoPrevia.textContent = await previa(v.nome_base, v.quantidade, v.inicio);
  };
  const p = formulario("Criar vários equipamentos", [
    { nome: "tipo", rotulo: "Tipo", tipo: "select", opcoes: tipos.map((t) => [t, t]), valor: inicial },
    { nome: "nome_base", rotulo: "Nome base", valor: "DIO-##", obrigatorio: true,
      ajuda: "Use ## no nome base para dizer onde entra o número (DIO-## vira DIO-01, DIO-02...)." },
    { nome: "quantidade", rotulo: "Quantidade", tipo: "numero", valor: 12, min: 1, max: 200, coluna: true },
    { nome: "inicio", rotulo: "Começar em", tipo: "numero", valor: 1, coluna: true },
    { nome: "portas", rotulo: "Portas de cada DIO", tipo: "numero", valor: 24, min: 1, coluna: true },
    { nome: "qtd_mod", rotulo: "Módulos em cada um", tipo: "numero", valor: 1, min: 0, coluna: true },
    { nome: "tipo_mod", rotulo: "Tipo de módulo", tipo: "select", opcoes: [["", "—"]], valor: "" },
  ], {
    intro: textoPrevia, confirmar: "Criar",
    aoMudar: ajustar,
    validar: (v) => {
      if (!Number.isInteger(num(v.quantidade)) || !Number.isInteger(num(v.inicio))) return "Quantidade e início precisam ser números inteiros.";
      if (num(v.quantidade) < 1 || num(v.quantidade) > 200) return "Informe de 1 a 200.";
      return null;
    },
  });
  disparar();
  const r = await p;
  if (!r) return null;
  const tipo = r.tipo;
  const comLados = K.tipos_com_lados.includes(tipo);
  const portasAtivas = comLados || (tipo !== "OLT" && tipo !== K.tipo_acomodador);
  if (portasAtivas && !(num(r.portas) >= 1)) { await mensagem("Portas inválidas", "Informe um número maior que zero.", "aviso"); return null; }
  return { nome_base: r.nome_base.trim(), tipo, quantidade: num(r.quantidade), inicio: num(r.inicio),
    num_portas: portasAtivas ? num(r.portas) : 0, tipo_modulo: comLados ? null : (r.tipo_mod || null),
    qtd_modulos: comLados ? 0 : Math.max(0, num(r.qtd_mod) || 0) };
}

export async function dialogEditarEquipamento(info) {
  const campos = [
    { nome: "nome", rotulo: "Nome", valor: info.nome },
    { nome: "id", rotulo: "ID", valor: info.id },
  ];
  if (info.tem_lados) campos.push({ nome: "qtd", rotulo: info.cabo ? "Fibras" : "Portas", tipo: "numero", valor: info.num_portas, min: 1 });
  else campos.push({ tipo: "info", rotulo: `(${quantos(info.modulos, "módulo", "módulos")}, ${quantos(info.portas, "porta")})` });
  if (info.dio) campos.push({ nome: "conector", rotulo: "Conector da frente (todas)", tipo: "select", opcoes: OPCOES_CONECTOR, valor: "",
    ajuda: "Porta duplex continua LC (muda só o polimento)." });
  const r = await formulario("Editar equipamento", campos, {
    validar: (v) => (info.tem_lados && !Number.isInteger(num(v.qtd)) ? "Informe um número inteiro." : null) });
  if (!r) return null;
  return { nome: r.nome.trim() || null, novo_id: r.id.trim() || null,
    num_portas: info.tem_lados ? num(r.qtd) : null, conector: r.conector || null };
}

// ---------------------------------------------------------------- modulos
function textoModulo(K, eqTipo, tipo) {
  if (eqTipo === "OLT") {
    const i = K.placas_olt[tipo];
    return i ? `${i.rotulo} - ${i.portas} portas, GBIC ${i.gbic_fixo || "livre (simplex ou duplex)"}.` : "";
  }
  if (eqTipo === K.tipo_acomodador) {
    const s = K.splitters_info[tipo];
    if (s && s.pct) {
      return `Splitter desbalanceado ${tipo}: porta 1 = entrada (ENT), S1 = ${s.pct[0]}% (derivação, ${s.perda[0].toFixed(1)} dB), `
        + `S2 = ${s.pct[1]}% (passagem, ${s.perda[1].toFixed(1)} dB).`;
    }
    return s ? `Splitter ${tipo}: porta 1 = entrada (ENT), ${s.saidas} saídas.` : "";
  }
  return `${K.grupos_ativo[tipo] || tipo} - informe quantas portas. GBIC livre por porta.`;
}

export async function dialogNovoModulo(K, det) {
  const valores = det.tipos_modulo;
  const rotulo = det.tipo === "OLT" ? "Tipo de placa" : det.tipo === K.tipo_acomodador ? "Tipo de splitter" : "Tipo de grupamento";
  const info = el("p", { class: "ajuda" }, textoModulo(K, det.tipo, valores[0]));
  const comPortas = det.tipo === "SWITCH" || det.tipo === "RB";
  const campos = [
    { nome: "tipo", rotulo, tipo: "select", opcoes: valores.map((v) => [v, v]), valor: valores[0] },
    { nome: "nome", rotulo: "Nome (opcional)" },
  ];
  if (comPortas) campos.push({ nome: "qtd", rotulo: "Portas", tipo: "numero", valor: 24, min: 1 });
  const r = await formulario("Nova placa / grupamento / splitter", campos, {
    intro: info, confirmar: "Adicionar",
    aoMudar: (v) => { info.textContent = textoModulo(K, det.tipo, v.tipo); },
    validar: (v) => (comPortas && !(Number.isInteger(num(v.qtd)) && num(v.qtd) >= 1) ? "Informe um número inteiro maior que zero." : null),
  });
  if (!r) return null;
  return { tipo: r.tipo, nome: r.nome.trim() || null, qtd: comPortas ? num(r.qtd) : 0 };
}

export async function dialogEditarModulo(mod) {
  const campos = [
    { nome: "nome", rotulo: "Nome", valor: mod.nome },
    { nome: "tipo", rotulo: "Tipo", tipo: "select", opcoes: mod.valores.map((v) => [v, v]),
      valor: mod.valores.includes(mod.tipo) ? mod.tipo : mod.valores[0] },
  ];
  if (mod.com_portas) campos.push({ nome: "qtd", rotulo: "Portas", tipo: "numero", valor: mod.num_portas, min: 1 });
  campos.push({ tipo: "info", rotulo: "Reduzir portas só funciona se as portas removidas estiverem livres." });
  campos.push({ nome: "conector", rotulo: "Conector de todas as portas", tipo: "select", opcoes: OPCOES_CONECTOR, valor: "",
    ajuda: "Porta duplex continua LC (muda só o polimento)." });
  const r = await formulario("Editar módulo", campos, {
    validar: (v) => (mod.com_portas && !Number.isInteger(num(v.qtd)) ? "Informe um número inteiro." : null) });
  if (!r) return null;
  return { tipo: r.tipo, num_portas: mod.com_portas ? num(r.qtd) : null, nome: r.nome.trim() || null, conector: r.conector || null };
}

// ---------------------------------------------------------------- porta
/**
 * Dialogo da porta: conector, simplex/duplex, potencia e fusoes. Cada mudanca
 * vai direto pro nucleo (como no Windows). ed.acao(nome, args) aplica e
 * devolve o estado; ed.chamar(nome, args) so consulta.
 */
export async function dialogPorta(ed, k, aoRastrear) {
  let info = await ed.chamar("ed_info_porta", { porta: k });
  const corpo = el("div", { class: "dlg-porta" });
  const erro = (e) => avisar(e.message || String(e), "erro");
  async function aplicar(acao, args) {
    try { await ed.acao(acao, args); } catch (e) { erro(e); }
    info = await ed.chamar("ed_info_porta", { porta: k });
    montar();
  }
  function grupo(titulo, ...filhos) {
    return el("fieldset", { class: "grupo" }, el("legend", {}, titulo), ...filhos);
  }
  function radios(nome, opcoes, valor, desativar, aoMudar) {
    return el("div", { class: "radios" }, opcoes.map(([v, r, off]) => el("label", { class: "linha-check" },
      el("input", { type: "radio", name: nome, value: v, checked: v === valor, disabled: !!(desativar || off),
        onchange: () => aoMudar(v) }), r)));
  }
  function montar() {
    limpar(corpo);
    corpo.append(el("div", { class: "dlg-porta-nome" }, info.nome));
    if (!info.cabo) {
      const duplex = info.gbic === info.duplex;
      corpo.append(grupo(info.dio ? `Adaptador da porta (frente e traseira)` : "Conector",
        el("div", { class: "grade-rotulo" },
          el("span", { class: "rotulo" }, "Tipo"),
          radios("gbic", [[info.simplex, "Simplex"], [info.duplex, "Duplex (sempre LC)"]], info.gbic, !!info.gbic_fixo,
            (v) => aplicar("ed_porta_tipo", { porta: k, gbic: v })),
          el("span", { class: "rotulo" }, "Conector"),
          radios("con", [["SC", "SC", duplex], ["LC", "LC"]], duplex ? "LC" : info.conector, false,
            (v) => aplicar("ed_porta_conector", { porta: k, conector: v, polimento: info.polimento })),
          el("span", { class: "rotulo" }, "Polimento"),
          radios("pol", [["APC", "APC (verde)"], ["UPC", "UPC (azul)"]], info.polimento, false,
            (v) => aplicar("ed_porta_conector", { porta: k, conector: duplex ? "LC" : info.conector, polimento: v }))),
        info.gbic_fixo ? el("div", { class: "ajuda" }, `Simplex/duplex travado em ${info.gbic_fixo} pelo tipo do módulo.`) : null));
    }
    if (info.ativo) {
      const pot = el("input", { class: "campo", style: { width: "110px" },
        value: info.potencia === null || info.potencia === undefined ? "" : String(info.potencia).replace(".", ",") });
      corpo.append(grupo("Potência de saída (dBm)", el("div", { class: "linha-inline" }, pot,
        el("button", { class: "bt pequeno", type: "button", onclick: () => aplicar("ed_potencia_porta", { porta: k, texto: pot.value }) }, "Aplicar"),
        el("span", { class: "ajuda" }, "vazio = sem potência. O caminho aparece marcado no diagrama."))));
    }
    const lista = el("div", { class: "lista-fusoes" });
    if (!info.fusoes.length) lista.append(el("div", { class: "ajuda" }, `Nenhuma fusão (esta porta aceita ${quantos(info.limite, "fusão", "fusões")}).`));
    for (const f of info.fusoes) {
      lista.append(el("div", { class: "linha-fusao" }, el("span", {}, f.texto),
        el("button", { class: "bt pequeno perigo", type: "button", onclick: () => aplicar("ed_remover_fusao", { fusao_id: f.id }) }, "Remover")));
    }
    corpo.append(grupo("Fusões desta porta", lista));
    // conectar a...
    const selEq = el("select", { class: "campo" });
    const selMod = el("select", { class: "campo" });
    const selPorta = el("select", { class: "campo" });
    const rotulo = el("input", { class: "campo", placeholder: "Ex.: TX, RX, Cliente 12" });
    for (const [i, d] of info.destinos.entries()) selEq.append(el("option", { value: i }, d.nome));
    const encherMod = () => {
      limpar(selMod);
      const d = info.destinos[selEq.value];
      for (const [i, m] of (d ? d.modulos : []).entries()) selMod.append(el("option", { value: i }, m.nome));
      encherPorta();
    };
    const encherPorta = () => {
      limpar(selPorta);
      const d = info.destinos[selEq.value];
      const m = d && d.modulos[selMod.value];
      for (const [pk, txt] of (m ? m.portas : [])) selPorta.append(el("option", { value: pk }, txt));
    };
    selEq.addEventListener("change", encherMod);
    selMod.addEventListener("change", encherPorta);
    encherMod();
    corpo.append(grupo("Conectar esta porta a...",
      el("div", { class: "grade-rotulo" },
        el("span", { class: "rotulo" }, "Equipamento"), selEq,
        el("span", { class: "rotulo" }, "Módulo"), selMod,
        el("span", { class: "rotulo" }, "Porta"), selPorta,
        el("span", { class: "rotulo" }, "Rótulo"), rotulo),
      el("div", { style: { textAlign: "right", marginTop: "8px" } },
        el("button", { class: "bt", type: "button", onclick: () => {
          if (!selPorta.value) { avisar("Selecione o equipamento, o módulo e a porta.", "erro"); return; }
          aplicar("ed_criar_fusao", { de: k, para: selPorta.value, rotulo: rotulo.value });
        } }, "Adicionar fusão"))));
  }
  montar();
  const r = await dialogo({ titulo: info.nome.slice(0, 60), corpo, classe: "largo",
    botoes: [{ texto: "Rastrear caminho da fibra", valor: "rastrear", esquerda: true }, { texto: "Fechar", valor: true, primario: true }] });
  if (r === "rastrear") aoRastrear(k);
}

// ---------------------------------------------------------------- rastreio
const VIA = { inicio: "início", fusao: "fusão", splitter: "splitter", dio: "conector do DIO", cabo: "pelo cabo" };
const n2 = (v) => v.toFixed(2).replace(".", ",");
function corNivel(dbm) {
  if (dbm === null || dbm === undefined) return "";
  if (dbm < -28) return "nivel-critico";
  if (dbm < -25) return "nivel-alerta";
  return "nivel-ok";
}

export async function dialogRastreio(ed, k, aoDestacar) {
  const pot = el("input", { class: "campo", style: { width: "90px" } });
  const arvoreBox = el("div", { class: "rastreio" });
  const resumo = el("p", { class: "ajuda" });
  let dados = null;
  async function calcular() {
    try {
      dados = await ed.chamar("ed_rastrear", { porta: k, potencia: pot.value.trim() === "" && dados === null ? null : pot.value });
    } catch (e) { avisar(e.message, "erro"); return; }
    if (pot.value === "" && dados.potencia !== null) pot.value = dados.potencia.toFixed(1).replace(".", ",");
    desenhar();
  }
  function desenhar() {
    limpar(arvoreBox);
    const mostrar = dados.potencia !== null && dados.potencia !== undefined;
    const direita = (no) => (mostrar && no.potencia !== null
      ? el("span", { class: "valor " + corNivel(no.potencia) }, n2(no.potencia) + " dBm")
      : el("span", { class: "valor fraco" }, "-" + n2(no.perda_acum) + " dB"));
    const via = (no) => {
      let v = VIA[no.via] || no.via;
      if (no.rotulo) v = no.via === "dio" ? no.rotulo : v + " " + no.rotulo;
      if (no.perda) v += "  ·  -" + n2(no.perda) + " dB";
      return v;
    };
    const lista = el("div", { class: "degraus" });
    const andar = (no, nivel, raiz) => {
      const folha = !no.filhos.length;
      lista.append(el("div", { class: "degrau" + (raiz ? " raiz" : "") + (folha ? " folha" : ""), style: { paddingLeft: (8 + Math.min(nivel, 12) * 18) + "px" } },
        el("span", { class: "bolinha" }),
        el("div", { class: "meio" }, el("div", { class: "nome" }, no.nome), el("div", { class: "via" }, via(no))),
        direita(no)));
      if (no.truncado) lista.append(el("div", { class: "ajuda aviso-t", style: { paddingLeft: (40 + nivel * 18) + "px" } }, "rastreio interrompido: caminho muito longo"));
      const prox = no.filhos.length === 1 ? nivel : nivel + 1;
      for (const f of no.filhos) andar(f, prox, false);
    };
    andar(dados.arvore, 0, true);
    arvoreBox.append(lista, el("div", { class: "pontas-titulo" }, "PONTAS FINAIS · " + dados.pontas.length));
    for (const p of dados.pontas) arvoreBox.append(el("div", { class: "ponta" }, el("span", {}, p.nome), direita(p)));
    resumo.textContent = `${quantos(dados.pontas.length, "ponta final", "pontas finais")} | pior perda: ${n2(dados.pior)} dB\n${dados.aviso}`;
  }
  const corpo = el("div", {},
    el("div", { class: "dlg-porta-nome" }, "…"),
    el("div", { class: "linha-inline" }, el("label", { class: "rotulo", style: { margin: 0 } }, "Potência de saída (dBm)"), pot,
      el("button", { class: "bt pequeno", type: "button", onclick: calcular }, "Recalcular"),
      el("span", { style: { flex: 1 } }),
      el("button", { class: "bt pequeno primario", type: "button", onclick: async () => {
        await aoDestacar(k, pot.value);
      } }, "Destacar no diagrama")),
    arvoreBox, resumo);
  pot.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); calcular(); } });
  const fim = dialogo({ titulo: "Rastrear caminho da fibra", corpo, classe: "muito-largo",
    botoes: [{ texto: "Copiar texto", valor: "copiar", esquerda: true }, { texto: "Fechar", valor: true, primario: true }],
    antesDeFechar: async (v) => {
      if (v !== "copiar") return true;
      try { await navigator.clipboard.writeText(dados ? dados.texto : ""); avisar("Caminho copiado para a área de transferência.", "ok"); }
      catch { avisar("O navegador não deixou copiar.", "erro"); }
      return false;
    } });
  await calcular();
  if (dados) corpo.querySelector(".dlg-porta-nome").textContent = dados.nome;
  return fim;
}

// ---------------------------------------------------------------- busca avancada
const TIPO_ACHADO = { equipamento: ["Equipamento", "box"], modulo: ["Módulo", "layers"], fusao: ["Fusão", "cable"], porta: ["Porta", "locate-fixed"] };

export function dialogBusca(ed, aoEscolher) {
  const termo = el("input", { class: "campo", placeholder: "Nome do equipamento, do cliente ou número da porta" });
  const tabela = el("tbody");
  const status = el("p", { class: "ajuda" });
  const vazio = el("div", { class: "vazio" }, "Digite acima o que procura: nome do equipamento, do cliente ou o número da porta.");
  let achados = [];
  let relogio = null;
  async function procurar() {
    achados = await ed.chamar("ed_buscar", { termo: termo.value });
    limpar(tabela);
    for (const a of achados) {
      const [tipo, ic] = TIPO_ACHADO[a.tipo] || [a.tipo, "box"];
      tabela.append(el("tr", { class: "clicavel", onclick: () => aoEscolher(a) },
        el("td", {}, icone(ic, "ic-14"), " ", tipo), el("td", {}, a.titulo), el("td", {}, a.detalhe)));
    }
    const t = termo.value.trim();
    vazio.hidden = !!achados.length;
    vazio.textContent = !t ? "Digite acima o que procura: nome do equipamento, do cliente ou o número da porta."
      : `Nada encontrado para '${t}'. Confira a grafia ou tente só uma parte do nome.`;
    status.textContent = t ? `${quantos(achados.length, "resultado")} para '${t}'.` : "";
  }
  termo.addEventListener("input", () => { clearTimeout(relogio); relogio = setTimeout(procurar, 120); });
  termo.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && achados.length) { ev.preventDefault(); ev.stopPropagation(); aoEscolher(achados[0]); }
  });
  const corpo = el("div", {}, termo,
    el("p", { class: "ajuda" }, "Clique num resultado para ir até ele no diagrama (a busca continua aberta)."),
    el("div", { class: "caixa-tabela" }, el("table", { class: "tabela" },
      el("thead", {}, el("tr", {}, el("th", {}, "Tipo"), el("th", {}, "Item"), el("th", {}, "Detalhe"))), tabela), vazio),
    status);
  return dialogo({ titulo: "Buscar na rede", corpo, classe: "muito-largo", botoes: [{ texto: "Fechar", valor: true, primario: true }] });
}

// ---------------------------------------------------------------- pendencias
export async function dialogPendencias(ed, aoEscolher, aoExportar) {
  const corpo = el("div", {});
  const abas = el("div", { class: "abas" });
  const painel = el("div", { class: "caixa-tabela alta" });
  const resumo = el("span", { class: "ajuda" });
  let aba = "pend";
  let dados = null;
  async function atualizar() {
    dados = await ed.chamar("ed_pendencias");
    resumo.textContent = dados.resumo;
    mostrar();
  }
  function mostrar() {
    limpar(abas).append(
      el("button", { class: "aba" + (aba === "pend" ? " sel" : ""), type: "button", onclick: () => { aba = "pend"; mostrar(); } }, "Pendências"),
      el("button", { class: "aba" + (aba === "cap" ? " sel" : ""), type: "button", onclick: () => { aba = "cap"; mostrar(); } }, "Capacidade (portas livres)"));
    limpar(painel);
    if (aba === "pend") {
      if (!dados.itens.length) { painel.append(el("div", { class: "vazio" }, "Nenhuma pendência — tudo certo neste diagrama.")); return; }
      painel.append(el("p", { class: "ajuda" }, "Clique numa linha para ir até o item no diagrama."));
      const tb = el("tbody");
      for (const it of dados.itens) {
        tb.append(el("tr", { class: (it.chave ? "clicavel " : "") + "grav-" + it.gravidade,
          onclick: () => it.chave && aoEscolher({ chave: it.chave, eq_id: it.chave.split("|")[0] }) },
        el("td", { class: "grav" }, it.gravidade.toUpperCase()), el("td", {}, it.tipo), el("td", {}, it.item), el("td", {}, it.detalhe)));
      }
      painel.append(el("table", { class: "tabela" }, el("thead", {}, el("tr", {}, el("th", {}, "Gravidade"), el("th", {}, "Tipo"),
        el("th", {}, "Item"), el("th", {}, "Detalhe"))), tb));
    } else {
      if (!dados.capacidade.length) { painel.append(el("div", { class: "vazio" }, "Nenhuma porta neste diagrama ainda.")); return; }
      const tb = el("tbody");
      for (const l of dados.capacidade) {
        tb.append(el("tr", {}, el("td", {}, l.equipamento), el("td", {}, l.tipo), el("td", { class: "num" }, l.total),
          el("td", { class: "num" }, l.usadas), el("td", { class: "num" }, l.livres), el("td", { class: "num" }, l.ocupacao.toFixed(1).replace(".", ",") + "%")));
      }
      painel.append(el("table", { class: "tabela" }, el("thead", {}, el("tr", {}, el("th", {}, "Equipamento"), el("th", {}, "Tipo"),
        el("th", {}, "Total"), el("th", {}, "Em uso"), el("th", {}, "Livres"), el("th", {}, "Ocupação"))), tb));
    }
  }
  corpo.append(abas, painel, resumo);
  await atualizar();
  return dialogo({ titulo: "Pendências e capacidade", corpo, classe: "muito-largo",
    botoes: [{ texto: "Atualizar", valor: "atualizar", esquerda: true }, { texto: "Exportar CSV", valor: "csv" },
      { texto: "Fechar", valor: true, primario: true }],
    antesDeFechar: async (v) => {
      if (v === "atualizar") { await atualizar(); return false; }
      if (v === "csv") { await aoExportar(aba === "cap" ? "csv_capacidade" : "csv_pendencias"); return false; }
      return true;
    } });
}

// ---------------------------------------------------------------- formatos
export async function escolherFormato(titulo, opcoes) {
  const r = await formulario(titulo, [{ nome: "f", rotulo: "Formato do arquivo", tipo: "radio", opcoes, valor: opcoes[0][0] }],
    { confirmar: "Baixar" });
  return r ? r.f : null;
}

// ---------------------------------------------------------------- localizacao
export async function dialogLocal(ed, local, cidadeTitulo) {
  const tipo = el("select", { class: "campo" }, TIPOS_LOCAL.map(([v, r]) => el("option", { value: v }, r)));
  tipo.value = local.tipo || "";
  if (!local.tipo) tipo.prepend(el("option", { value: "" }, "—"));
  tipo.value = local.tipo || "";
  const nome = el("input", { class: "campo", value: local.nome || "" });
  const endereco = el("input", { class: "campo", value: local.endereco || "" });
  const cidade = el("input", { class: "campo", value: local.cidade || cidadeTitulo || "" });
  const coord = el("input", { class: "campo", placeholder: "-7.230700, -35.881100 ou link do Google Maps" });
  const avisoCoord = el("div", { class: "ajuda" });
  let lat = local.lat ?? null;
  let lon = local.lon ?? null;
  if (lat !== null) coord.value = await ed.chamar("ed_formatar_coordenada", { lat, lon });
  const caixaMapa = el("div", { class: "mapa-local" });
  let mapa = null;
  const lerCoord = async (centralizar) => {
    const t = coord.value.trim();
    if (!t) { lat = lon = null; avisoCoord.textContent = "Sem coordenada."; if (mapa) mapa.marcar(null); return true; }
    const r = await ed.chamar("ed_ler_coordenada", { texto: t });
    if (!r) { avisoCoord.textContent = "Não consegui ler esta coordenada."; return false; }
    lat = r.lat; lon = r.lon; coord.value = r.texto; avisoCoord.textContent = "";
    if (mapa) mapa.marcar(lat, lon, centralizar);
    return true;
  };
  coord.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); lerCoord(true); } });
  coord.addEventListener("change", () => lerCoord(true));
  const corpo = el("div", { class: "dlg-local" },
    el("div", { class: "ed-ficha" },
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Este diagrama é de um"), tipo),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Nome / identificação do local"), nome),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Endereço"), endereco),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Cidade"), cidade),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Coordenada (cole do Google Maps ou Earth)"), coord, avisoCoord),
      el("p", { class: "ajuda" }, "Clique no mapa para marcar o ponto.")),
    caixaMapa);
  const fim = dialogo({ titulo: "Localização do diagrama", corpo, classe: "muito-largo",
    botoes: [{ texto: "Tirar a localização", valor: "tirar", esquerda: true, perigo: true }, { texto: "Cancelar", valor: null },
      { texto: "OK", valor: "ok", primario: true }],
    antesDeFechar: async (v) => (v === "ok" ? lerCoord(false) : true) });
  mapaDeMarcar(caixaMapa, { lat, lon, tipo: local.tipo }, async (la, lo) => {
    lat = la; lon = lo;
    coord.value = await ed.chamar("ed_formatar_coordenada", { lat: la, lon: lo });
    avisoCoord.textContent = "";
  }).then((m) => { mapa = m; }).catch(() => { caixaMapa.textContent = "O mapa não carregou (sem internet?). Cole a coordenada ao lado."; });
  const r = await fim;
  if (mapa) mapa.destruir();
  if (r === "tirar") {
    if (!(await confirmar("Tirar a localização", "Tirar a localização deste diagrama (o ponto no mapa)?", { sim: "Tirar", perigo: true }))) return null;
    return { lat: null, lon: null };
  }
  if (r !== "ok") return null;
  return { tipo: tipo.value, nome: nome.value.trim(), endereco: endereco.value.trim(), cidade: cidade.value.trim(), lat, lon };
}

// ---------------------------------------------------------------- escolher de uma lista
export function escolherLista(titulo, pergunta, opcoes) {
  return new Promise((resolver) => {
    let escolhido = opcoes.length ? opcoes[0][0] : null;
    const lista = el("div", { class: "lista-escolha", role: "listbox", tabindex: "0" });
    const botoes = [];
    for (const [v, texto] of opcoes) {
      const b = el("button", { type: "button", class: "item-escolha" + (v === escolhido ? " sel" : ""),
        onclick: () => { escolhido = v; botoes.forEach((x) => x.classList.toggle("sel", x === b)); },
        ondblclick: () => { escolhido = v; document.querySelector(".veu:last-child [data-primario]").click(); } }, texto);
      botoes.push(b);
      lista.append(b);
    }
    dialogo({ titulo, corpo: el("div", {}, el("p", {}, pergunta), lista),
      botoes: [{ texto: "Cancelar", valor: null }, { texto: "OK", valor: "ok", primario: true }] })
      .then((r) => resolver(r === "ok" ? escolhido : null));
  });
}
