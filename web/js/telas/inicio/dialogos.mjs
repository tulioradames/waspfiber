// W1.0: dialogos do mapa da cidade (os do programa de Windows): novo item,
// poste, fotos, observacao, importar KML/KMZ, tracados, escolher da lista e progresso.
import { el, icone, botao, dialogo, confirmar, avisar, limpar, quantos, semAcento, baixar,
  escolherArquivos } from "../../ui.mjs";
import { TIPOS_LOCAL, TIPOS_NO_POSTE, TIPOS_SEM_DIAGRAMA, COR_TRACADO, rotuloTipo, semDiagrama,
  comprimento, distanciaTexto } from "../../mapa.mjs";
import { nomeLocalSugerido, iconeTipo, textoErro, agoraTexto } from "./comum.mjs";

// ---------------------------------------------------------------- escolher da lista
/** opcoes: [{id, texto, sub?, tipo?}] -> id escolhido ou null */
export async function escolherDaLista(titulo, texto, opcoes, { textoOk = "Escolher" } = {}) {
  let escolhido = opcoes.length === 1 ? opcoes[0].id : null;
  const filtro = el("input", { class: "campo", type: "search", placeholder: "Procurar…" });
  const lista = el("div", { class: "lista-opcoes", role: "listbox" });
  let confirmar_ = null;
  function encher() {
    const termo = semAcento(filtro.value.trim());
    limpar(lista);
    for (const o of opcoes) {
      if (termo && !semAcento(o.texto + " " + (o.sub || "")).includes(termo)) continue;
      lista.append(el("button", { type: "button", role: "option",
        class: "item-opcao" + (o.id === escolhido ? " sel" : ""),
        onclick: () => { escolhido = o.id; encher(); },
        ondblclick: () => { escolhido = o.id; confirmar_ && confirmar_(); } },
      o.tipo ? iconeTipo(o.tipo) : null,
      el("span", { class: "meio" }, el("span", { class: "nome" }, o.texto), o.sub ? el("span", { class: "sub" }, o.sub) : null)));
    }
    if (!lista.children.length) lista.append(el("div", { class: "vazio" }, "Nada encontrado."));
  }
  filtro.addEventListener("input", encher);
  encher();
  const erro = el("div", { class: "erro-form" });
  const corpo = el("div", {}, el("p", {}, texto), opcoes.length > 8 ? filtro : null, lista, erro);
  const fim = dialogo({ titulo, corpo, classe: "largo",
    botoes: [{ texto: "Cancelar", valor: null }, { texto: textoOk, valor: "ok", primario: true }],
    antesDeFechar: () => { if (!escolhido) { erro.textContent = "Escolha um da lista."; return false; } return true; } });
  confirmar_ = () => corpo.closest(".dialogo")?.querySelector("[data-primario]")?.click();
  return (await fim) === "ok" ? escolhido : null;
}

// ---------------------------------------------------------------- progresso
/** janela de progresso com Cancelar (nao fecha sozinha). */
export function progresso(titulo, total) {
  const rotulo = el("div", { class: "progresso-texto" }, "Preparando…");
  const barra = el("div", { class: "progresso-barra" }, el("div", { class: "progresso-feito" }));
  const est = { cancelado: false };
  const bt = el("button", { type: "button", class: "bt", onclick: () => { est.cancelado = true; bt.disabled = true; bt.textContent = "Cancelando…"; } }, "Cancelar");
  const veu = el("div", { class: "veu" }, el("div", { class: "dialogo", role: "dialog", "aria-modal": "true" },
    el("div", { class: "dialogo-cab" }, el("h2", {}, titulo)),
    el("div", { class: "dialogo-corpo" }, rotulo, barra), el("div", { class: "dialogo-pe" }, bt)));
  document.body.append(veu);
  total = Math.max(1, total);
  est.passo = (feitos, texto) => {
    barra.firstChild.style.width = Math.round((feitos / total) * 100) + "%";
    rotulo.textContent = Math.min(feitos + 1, total) + " de " + total + "  ·  " + String(texto || "").slice(0, 70);
  };
  est.fechar = () => veu.remove();
  return est;
}

// ---------------------------------------------------------------- novo item
/** {tipo, nome, marcar, obs, poste} ou null. postes = [{id, titulo}] */
export async function dialogoNovoItem(cidade, existentes, postes, posteFixo = "") {
  const tipos = TIPOS_LOCAL.filter(([k]) => !posteFixo || TIPOS_NO_POSTE.includes(k));
  const tipo = el("select", { class: "campo" }, tipos.map(([k, r]) => el("option", { value: k }, r)));
  tipo.value = "CTO";
  const nome = el("input", { class: "campo", spellcheck: "false" });
  const selPoste = el("select", { class: "campo" }, el("option", { value: "" }, "(nenhum - localização própria)"),
    postes.map((p) => el("option", { value: p.id }, p.titulo)));
  selPoste.value = posteFixo || "";
  const linhaPoste = el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "No poste"), selPoste);
  const marcar = el("input", { type: "checkbox", id: "novo-marcar", checked: true });
  const linhaMarcar = el("label", { class: "linha-check", for: "novo-marcar" }, marcar, "Marcar a localização no mapa em seguida");
  const obs = el("textarea", { class: "campo", rows: 3, placeholder: "Opcional" });
  const dica = el("div", { class: "ajuda dica-novo" });
  const erro = el("div", { class: "erro-form" });
  let sugestao = "";
  function atualizar() {
    const t = tipo.value;
    linhaPoste.hidden = !(TIPOS_NO_POSTE.includes(t) && postes.length);
    const comPoste = !linhaPoste.hidden && selPoste.value;
    linhaMarcar.hidden = !!comPoste;
    let texto;
    if (t === "POSTE") texto = "Sem diagrama de fusão: depois prenda nele as CEOs, CTOs e Reservas Técnicas (elas ficam na localização do poste).";
    else if (TIPOS_SEM_DIAGRAMA.includes(t)) texto = "Sem diagrama de fusão: só a observação e as fotos (o técnico completa pelo celular).";
    else texto = "Ex.: POP Centro, CEO-012, CTO Rua das Flores 03. Depois de criar, o diagrama abre.";
    if (comPoste) texto += "\nPreso no poste: a localização é a do poste.";
    dica.textContent = texto;
    const atual = nome.value.trim();
    if (!atual || atual === sugestao) {
      sugestao = nomeLocalSugerido(t, existentes);
      nome.value = sugestao;
    }
  }
  tipo.addEventListener("change", () => { atualizar(); nome.focus(); nome.select(); });
  selPoste.addEventListener("change", atualizar);
  atualizar();
  const corpo = el("div", {},
    el("div", { class: "grade-2" },
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Tipo"), tipo),
      el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Nome / identificação"), nome)),
    linhaPoste, linhaMarcar,
    el("div", { class: "linha-campo" }, el("label", { class: "rotulo" }, "Observação"), obs),
    dica, erro);
  const r = await dialogo({ titulo: "Adicionar ao mapa - " + cidade.titulo, corpo, foco: "input",
    botoes: [{ texto: "Cancelar", valor: null }, { texto: "Adicionar", valor: "ok", primario: true }],
    antesDeFechar: () => {
      if (!nome.value.trim()) { erro.textContent = "Informe o nome do local."; nome.focus(); return false; }
      return true;
    } });
  if (r !== "ok") return null;
  const poste = TIPOS_NO_POSTE.includes(tipo.value) && postes.length ? selPoste.value : "";
  return { tipo: tipo.value, nome: nome.value.trim(), marcar: marcar.checked && !poste, obs: obs.value.trim(), poste };
}

// ---------------------------------------------------------------- observacao
/** texto novo ou null (cancelou / nao mudou) */
/** rascunho: o que a pessoa ja tinha escrito quando outra salvou antes dela */
export async function dialogoObservacao(item, rascunho = null) {
  const caixa = el("textarea", { class: "campo", rows: 9 });
  caixa.value = rascunho === null ? item.observacao || "" : rascunho;
  const quem = [item.observacao_por, item.observacao_em].filter(Boolean).join(" em ");
  const r = await dialogo({ titulo: "Observação - " + rotuloTipo(item.tipo) + " " + item.titulo,
    classe: "largo",
    corpo: el("div", {}, el("p", {}, "O que o técnico precisa saber deste lugar (acesso, referência, o que "
      + "encontrou, o que falta fazer):"), caixa,
    rascunho === null ? null : el("div", {}, el("div", { class: "erro-form" }, "Outra pessoa mudou esta observação enquanto você "
      + "escrevia. O texto dela está abaixo: junte no seu o que for preciso. Salvar troca o texto dela pelo seu."),
    el("textarea", { class: "campo", rows: 5, readonly: true }, item.observacao || "(ela apagou o texto)")),
    quem ? el("div", { class: "ajuda" }, "Última alteração: " + quem) : null),
    botoes: [{ texto: "Cancelar", valor: null }, { texto: "Salvar", valor: "ok", primario: true }] });
  if (r !== "ok") return null;
  const texto = caixa.value.trim();
  return texto === (item.observacao || "").trim() ? null : texto;
}

// ---------------------------------------------------------------- poste
/** ("abrir", id) | ("tirar", id) | ("vincular", id) | ("novo") | null */
export async function dialogoPoste(poste, itens) {
  const porId = new Map(itens.map((i) => [i.id, i]));
  let resultado = null;
  let fechar = null;
  const fim = (acao) => { resultado = acao; fechar && fechar(); };
  const linhaEq = (e, vinculado) => el("div", { class: "linha-poste" }, iconeTipo(e.tipo),
    el("span", { class: "meio" }, el("span", { class: "nome" }, e.titulo),
      el("span", { class: "sub" }, rotuloTipo(e.tipo))),
    vinculado ? el("button", { type: "button", class: "bt pequeno", onclick: () => fim(["tirar", e.id]) }, "Tirar do poste")
      : TIPOS_NO_POSTE.includes(e.tipo) ? el("button", { type: "button", class: "bt pequeno",
        onclick: () => fim(["vincular", e.id]) }, "Prender no poste") : null,
    el("button", { type: "button", class: "bt pequeno", onclick: () => fim(["abrir", e.id]) },
      semDiagrama(e) ? "Abrir" : "Diagrama"));
  const presos = (poste.no_poste || []).map((e) => porId.get(e.id) || e);
  const juntos = (poste.no_local || []).map((e) => porId.get(e.id) || e);
  const corpo = el("div", { class: "dialogo-poste" },
    el("p", { class: "ajuda" }, poste.tem_coordenada ? (poste.lat.toFixed(6) + ", " + poste.lon.toFixed(6))
      : "Sem localização no mapa: marque o poste para os equipamentos aparecerem no mapa."),
    el("h3", { class: "secao" }, "Equipamentos neste poste (" + presos.length + ")"),
    presos.length ? el("div", { class: "lista-poste" }, presos.map((e) => linhaEq(e, true)))
      : el("p", { class: "ajuda" }, "Nenhum ainda. CEO, CTO e Reserva Técnica presos no poste ficam na localização "
        + "dele e aparecem no pino do poste."),
    juntos.length ? [el("h3", { class: "secao" }, "No mesmo lugar, sem vínculo (" + juntos.length + ")"),
      el("div", { class: "lista-poste" }, juntos.map((e) => linhaEq(e, false)))] : null,
    el("div", { class: "linha-acoes" },
      botao("Novo equipamento no poste", () => fim(["novo"]), "primario", "plus"),
      botao("Colocar um que já existe…", async () => {
        const opcoes = itens.filter((i) => TIPOS_NO_POSTE.includes(i.tipo) && i.poste !== poste.id)
          .map((i) => ({ id: i.id, tipo: i.tipo, texto: i.titulo,
            sub: rotuloTipo(i.tipo) + (i.poste ? "  ·  está no poste " + ((porId.get(i.poste) || {}).titulo || "?") : "") }));
        if (!opcoes.length) { avisar("Não há CEO, CTO nem Reserva Técnica fora deste poste."); return; }
        const id = await escolherDaLista("Colocar no poste " + poste.titulo,
          "Qual equipamento fica neste poste? (a localização dele passa a ser a do poste)", opcoes);
        if (id) fim(["vincular", id]);
      }, "", "link")));
  const promessa = dialogo({ titulo: "Poste - " + poste.titulo, corpo, classe: "largo",
    botoes: [{ texto: "Fechar", valor: null }] });
  fechar = () => corpo.closest(".dialogo")?.querySelector(".dialogo-cab .bi")?.click();
  await promessa;
  return resultado;
}

// ---------------------------------------------------------------- fotos
const ASSINATURAS = { jpg: [0xff, 0xd8, 0xff], png: [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a] };
const TAMANHO_MAX = 15 * 1024 * 1024;
const LADO_MINIATURA = 320;

export function tipoDaImagem(bytes) {
  for (const [ext, ass] of Object.entries(ASSINATURAS)) {
    if (ass.every((b, i) => bytes[i] === b)) return ext;
  }
  return null;
}

/** PNG pequeno (lado maior 320 px), girado pelo EXIF como no celular; null se nao der */
async function miniatura(blob) {
  try {
    const img = await createImageBitmap(blob, { imageOrientation: "from-image" });
    const f = Math.min(1, LADO_MINIATURA / Math.max(img.width, img.height));
    const w = Math.max(1, Math.round(img.width * f)), h = Math.max(1, Math.round(img.height * f));
    const tela = el("canvas", { width: w, height: h });
    const g = tela.getContext("2d");
    g.imageSmoothingQuality = "high";
    g.drawImage(img, 0, 0, w, h);
    img.close();
    const png = await new Promise((ok) => tela.toBlob(ok, "image/png"));
    return png ? new Uint8Array(await png.arrayBuffer()) : null;
  } catch {
    return null;
  }
}

/** envia as fotos escolhidas e anexa ao local. Devolve a lista nova de imagens (ou null). */
export async function anexarFotos(api, cid, did, arquivos, aoProgresso = () => {}) {
  let imagens = null;
  const recusadas = [];
  let k = 0;
  for (const arq of arquivos) {
    k++;
    const bytes = new Uint8Array(await arq.arrayBuffer());
    const tipo = tipoDaImagem(bytes);
    if (!tipo) { recusadas.push(arq.name + ": não é uma imagem JPG ou PNG."); continue; }
    if (bytes.length > TAMANHO_MAX) { recusadas.push(arq.name + ": grande demais (máximo 15 MB)."); continue; }
    aoProgresso("Enviando " + arq.name + " (" + k + " de " + arquivos.length + ")…");
    const mime = tipo === "png" ? "image/png" : "image/jpeg";
    const mini = await miniatura(new Blob([bytes], { type: mime }));
    const enviada = await api.enviarImagem(bytes, mime);
    const pequena = mini ? await api.enviarImagem(mini, "image/png") : null;
    imagens = await api.anexarImagemLocal(cid, did, { id: enviada.id, mini: pequena ? pequena.id : "",
      nome: arq.name.slice(0, 120), quando: agoraTexto() });
  }
  if (recusadas.length) avisar(recusadas.join("\n"), "erro");
  return imagens;
}

/** foto grande, com anterior/proxima e salvar uma copia */
export async function verFoto(api, imagens, indice) {
  let i = indice;
  const img = el("img", { class: "foto-grande", alt: "" });
  const legenda = el("div", { class: "ajuda legenda-foto" });
  const carregando = el("div", { class: "carregando" }, icone("loader-circle", "girando"), "Baixando a foto…");
  const caixa = el("div", { class: "caixa-foto" }, carregando, img);
  const anterior = el("button", { type: "button", class: "bi seta-foto esq", title: "Anterior (←)", onclick: () => ir(-1) }, icone("chevron-left"));
  const proxima = el("button", { type: "button", class: "bi seta-foto dir", title: "Próxima (→)", onclick: () => ir(1) }, icone("chevron-right"));
  async function mostrar() {
    const info = imagens[i];
    img.hidden = true;
    carregando.hidden = false;
    anterior.hidden = proxima.hidden = imagens.length < 2;
    legenda.textContent = [info.nome, info.quando, info.por].filter(Boolean).join("   ·   ")
      + (imagens.length > 1 ? "   ·   " + (i + 1) + " de " + imagens.length : "");
    try {
      img.src = await api.urlDaImagem(info.id);
      img.hidden = false;
    } catch (e) {
      carregando.textContent = "Não deu para pegar a foto: " + textoErro(e);
      return;
    }
    carregando.hidden = true;
  }
  function ir(d) { i = (i + d + imagens.length) % imagens.length; mostrar(); }
  const teclas = (ev) => {
    if (ev.key === "ArrowLeft") { ev.preventDefault(); ir(-1); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); ir(1); }
  };
  document.addEventListener("keydown", teclas);
  const salvar = async () => {
    const info = imagens[i];
    try {
      const url = await api.urlDaImagem(info.id);
      const blob = await (await fetch(url)).blob();
      baixar(info.nome || info.id, blob);
    } catch (e) { avisar(textoErro(e), "erro"); }
  };
  const corpo = el("div", { class: "visor-foto" }, caixa, anterior, proxima, legenda);
  const fim = dialogo({ titulo: "Foto", corpo, classe: "muito-largo",
    botoes: [{ texto: "Salvar uma cópia", valor: "salvar", esquerda: true }, { texto: "Fechar", valor: true, primario: true }],
    antesDeFechar: (v) => { if (v === "salvar") { salvar(); return false; } return true; } });
  mostrar();
  await fim;
  document.removeEventListener("keydown", teclas);
}

/** Fotos do local: miniaturas, anexar, ver grande, salvar copia, remover.
 *  aoMudar(imagens) e chamado a cada mudanca (ja gravada no servidor). */
export async function dialogoFotos(api, cid, item, { aoMudar = () => {}, anexarAgora = false } = {}) {
  let imagens = [...(item.imagens || [])];
  let sel = null;
  let ocupado = false;
  const grade = el("div", { class: "grade-fotos" });
  const info = el("div", { class: "ajuda" });
  const status = el("div", { class: "ajuda", role: "status" });
  const btAnexar = botao("Anexar fotos", () => anexar(), "primario", "image-plus");
  const btVer = botao("Ver", () => ver(), "", "eye");
  const btSalvar = botao("Salvar uma cópia", () => salvarCopia(), "", "download");
  const btRemover = botao("Remover", () => remover(), "perigo", "trash-2");
  function marcar() {
    for (const q of grade.querySelectorAll(".quadro-foto")) q.classList.toggle("sel", q.dataset.id === sel);
    for (const b of [btVer, btSalvar, btRemover]) b.disabled = !sel || ocupado;
    btAnexar.disabled = ocupado;
  }
  function encher() {
    info.textContent = imagens.length ? quantos(imagens.length, "foto") + "   ·   duplo clique abre a foto grande"
      : "Fotos da caixa, do poste, da etiqueta ou do lugar (JPG ou PNG).";
    limpar(grade);
    if (!imagens.length) {
      grade.append(el("div", { class: "estado-vazio pequeno" }, icone("image", "ic-24"),
        el("h3", {}, "Nenhuma foto deste local."), el("p", {}, "Clique em Anexar fotos para escolher fotos do computador.")));
    }
    imagens.forEach((im, k) => {
      const foto = el("img", { alt: "", loading: "lazy", hidden: true });
      const espera = el("span", { class: "ajuda" }, "carregando…");
      const quadro = el("button", { type: "button", class: "quadro-foto", dados: { id: im.id },
        onclick: () => { sel = im.id; marcar(); }, ondblclick: () => { sel = im.id; marcar(); verFoto(api, imagens, k); } },
      el("span", { class: "miniatura" }, espera, foto),
      el("span", { class: "nome" }, im.nome || "foto"),
      el("span", { class: "sub" }, [String(im.quando || "").slice(0, 16), im.por].filter(Boolean).join("  ·  ")));
      grade.append(quadro);
      api.urlDaImagem(im.mini || im.id).then((u) => { foto.src = u; foto.hidden = false; espera.remove(); })
        .catch(() => { espera.textContent = "sem prévia"; });
    });
    if (sel && !imagens.some((x) => x.id === sel)) sel = null;
    marcar();
  }
  async function anexar() {
    if (ocupado) return;
    const arquivos = await escolherArquivos("image/jpeg,image/png,.jpg,.jpeg,.png", true);
    if (!arquivos.length) return;
    ocupado = true;
    marcar();
    try {
      const novas = await anexarFotos(api, cid, item.id, arquivos, (t) => { status.textContent = t; });
      if (novas) {
        imagens = novas;
        sel = imagens.length ? imagens[imagens.length - 1].id : null;
        aoMudar(imagens);
        status.textContent = "Anexada. Já está no servidor para todos verem.";
      } else status.textContent = "";
    } catch (e) {
      status.textContent = "";
      avisar("Não deu para anexar: " + textoErro(e), "erro");
    } finally {
      ocupado = false;
      encher();
    }
  }
  function ver() {
    const k = imagens.findIndex((x) => x.id === sel);
    if (k >= 0) verFoto(api, imagens, k);
  }
  async function salvarCopia() {
    const im = imagens.find((x) => x.id === sel);
    if (!im) return;
    try {
      const url = await api.urlDaImagem(im.id);
      baixar(im.nome || im.id, await (await fetch(url)).blob());
    } catch (e) { avisar(textoErro(e), "erro"); }
  }
  async function remover() {
    const im = imagens.find((x) => x.id === sel);
    if (!im || ocupado) return;
    if (!(await confirmar("Remover foto", "Remover \"" + (im.nome || "foto") + "\" de " + item.titulo
        + "?\n\nTodos deixam de ver esta foto.", { sim: "Remover", perigo: true }))) return;
    ocupado = true;
    marcar();
    try {
      imagens = await api.removerImagemLocal(cid, item.id, im.id);
      sel = null;
      aoMudar(imagens);
      status.textContent = "Foto removida.";
    } catch (e) {
      avisar("Não deu para remover: " + textoErro(e), "erro");
    } finally {
      ocupado = false;
      encher();
    }
  }
  const teclas = (ev) => {
    if (ev.key === "Delete" && sel && !ocupado && !document.querySelector(".veu ~ .veu")) { ev.preventDefault(); remover(); }
  };
  document.addEventListener("keydown", teclas);
  const corpo = el("div", { class: "dialogo-fotos" },
    el("div", { class: "cab-fotos" }, el("div", { class: "meio" }, el("div", { class: "nome" }, item.titulo,
      el("span", { class: "ajuda" }, "  " + rotuloTipo(item.tipo))), info), btAnexar),
    grade, el("div", { class: "linha-acoes" }, btVer, btSalvar, btRemover, el("span", { class: "espaco" }), status));
  const fim = dialogo({ titulo: "Fotos - " + item.titulo, corpo, classe: "muito-largo",
    botoes: [{ texto: "Fechar", valor: true, primario: true }] });
  encher();
  if (anexarAgora) setTimeout(anexar, 50);
  await fim;
  document.removeEventListener("keydown", teclas);
  return imagens;
}

// ---------------------------------------------------------------- importar KML/KMZ
const OPCOES_KML = [["AUTO", "Pelo nome (POP, CEO, CTO…)"], ...TIPOS_LOCAL, ["", "Não importar"]];

/** escolha {grupos: {pasta: tipo}, tracados, pular} ou null */
export async function dialogoImportarKml(dados, usados) {
  const escolhas = {};
  for (const [pasta, , sugerido, tipos] of dados.grupos) escolhas[pasta] = tipos.length > 1 ? "AUTO" : sugerido;
  let resumo = dados.arquivo + ": " + quantos(dados.pontos.length, "ponto") + " e " + quantos(dados.linhas.length, "linha");
  if (dados.poligonos) resumo += " (" + quantos(dados.poligonos, "área") + " fora: o WaspFiber não usa áreas)";
  const linhas = dados.grupos.map(([pasta, qtd]) => {
    const pontos = dados.pontos.filter((p) => p.pasta === pasta);
    const novos = pontos.filter((p) => !usados.has(String(p.nome || "").trim().toLowerCase())).length;
    const sel = el("select", { class: "campo pequeno", onchange: () => { escolhas[pasta] = sel.value; } },
      OPCOES_KML.map(([v, r]) => el("option", { value: v }, r)));
    sel.value = escolhas[pasta];
    return el("tr", {}, el("td", {}, pasta || "(sem pasta)"),
      el("td", { class: "num" }, novos === qtd ? String(qtd) : qtd + " (" + (qtd - novos) + " já existe" + (qtd - novos > 1 ? "m" : "") + ")"),
      el("td", {}, sel));
  });
  const cxTracados = el("input", { type: "checkbox", id: "kml-tr", checked: dados.linhas.length > 0 });
  const cxPular = el("input", { type: "checkbox", id: "kml-pular", checked: true });
  const erro = el("div", { class: "erro-form" });
  const corpo = el("div", {},
    el("p", { class: "resumo-kml" }, resumo),
    dados.grupos.length ? [el("p", { class: "ajuda" }, "Cada pasta do arquivo entra como:"),
      el("div", { class: "tabela-rolavel" }, el("table", { class: "tabela" },
        el("thead", {}, el("tr", {}, el("th", {}, "Pasta"), el("th", { class: "num" }, "Pontos"), el("th", {}, "Entra como"))),
        el("tbody", {}, linhas)))] : null,
    dados.linhas.length ? el("label", { class: "linha-check", for: "kml-tr", style: { marginTop: "12px" } }, cxTracados,
      "Importar as " + quantos(dados.linhas.length, "linha") + " como traçados (aparecem no mapa)") : null,
    dados.grupos.length ? el("label", { class: "linha-check", for: "kml-pular" }, cxPular,
      "Pular pontos com nome que já existe nesta cidade") : null,
    el("p", { class: "ajuda" }, "A descrição de cada ponto vira a observação do item. Nada é apagado nem alterado no que já existe."),
    erro);
  const r = await dialogo({ titulo: "Importar KML/KMZ", corpo, classe: "largo",
    botoes: [{ texto: "Cancelar", valor: null }, { texto: "Importar", valor: "ok", primario: true }],
    antesDeFechar: () => {
      if (!Object.values(escolhas).some(Boolean) && !cxTracados.checked) {
        erro.textContent = "Nada escolhido para importar.";
        return false;
      }
      return true;
    } });
  if (r !== "ok") return null;
  return { grupos: escolhas, tracados: cxTracados.checked && dados.linhas.length > 0, pular: cxPular.checked };
}

// ---------------------------------------------------------------- tracados
export const CORES_TRACADO = ["#e2702a", "#d62f2f", "#c2185b", "#7b1fa2", "#3949ab", "#1e88e5",
  "#00897b", "#43a047", "#f9a825", "#6d4c41", "#546e7a", "#212121"];

/** escolhe uma cor (#rrggbb) ou null */
export async function escolherCor(titulo, atual) {
  let cor = (atual || COR_TRACADO).toLowerCase();
  const livre = el("input", { type: "color", class: "cor-livre", value: cor, oninput: () => { cor = livre.value; pintar(); } });
  const amostras = el("div", { class: "amostras" });
  function pintar() {
    limpar(amostras);
    for (const c of CORES_TRACADO) {
      amostras.append(el("button", { type: "button", class: "amostra" + (c === cor ? " sel" : ""), title: c,
        style: { background: c }, onclick: () => { cor = c; livre.value = c; pintar(); } }));
    }
  }
  pintar();
  const r = await dialogo({ titulo, corpo: el("div", {}, amostras,
    el("label", { class: "linha-check" }, livre, "Outra cor…")),
  botoes: [{ texto: "Cancelar", valor: null }, { texto: "OK", valor: "ok", primario: true }] });
  return r === "ok" ? cor : null;
}

/** lista dos tracados: ver no mapa, renomear, cor, excluir. acoes = {ver(lista), renomear(tr), cor(tr), excluir(lista)} */
export async function dialogoTracados(cidade, obterTracados, acoes) {
  const lista = el("div", { class: "lista-tracados" });
  const marcados = new Set();
  const btVer = botao("Ver no mapa", () => { const s = escolhidos(); if (s.length) { acoes.ver(s); fechar(); } }, "", "locate-fixed");
  const btRen = botao("Renomear", async () => { const s = escolhidos(); if (s.length === 1 && await acoes.renomear(s[0])) encher(); }, "", "pencil");
  const btCor = botao("Cor", async () => { const s = escolhidos(); if (s.length && await acoes.cor(s)) encher(); }, "", "layers");
  const btExc = botao("Excluir", async () => { const s = escolhidos(); if (s.length && await acoes.excluir(s)) encher(); }, "perigo", "trash-2");
  function escolhidos() { return obterTracados().filter((t) => marcados.has(t.id)); }
  function botoes() {
    const n = escolhidos().length;
    btVer.disabled = btCor.disabled = btExc.disabled = !n;
    btRen.disabled = n !== 1;
  }
  function encher() {
    limpar(lista);
    const trs = obterTracados();
    for (const id of [...marcados]) if (!trs.some((t) => t.id === id)) marcados.delete(id);
    if (!trs.length) lista.append(el("div", { class: "vazio" }, "Nenhum traçado nesta cidade."));
    for (const tr of trs) {
      const id = "tr_" + tr.id;
      const cx = el("input", { type: "checkbox", id, checked: marcados.has(tr.id),
        onchange: () => { if (cx.checked) marcados.add(tr.id); else marcados.delete(tr.id); botoes(); } });
      lista.append(el("label", { class: "linha-tracado", for: id }, cx,
        el("span", { class: "amostra-linha", style: { background: tr.cor || COR_TRACADO } }),
        el("span", { class: "meio" }, el("span", { class: "nome" }, tr.nome || "(sem nome)"),
          el("span", { class: "sub" }, [distanciaTexto(comprimento(tr.pontos)), tr.pasta, tr.por].filter(Boolean).join("   ·   ")))));
    }
    botoes();
  }
  const corpo = el("div", {}, el("p", { class: "ajuda" }, "Linhas importadas de KML/KMZ. Clique numa linha no mapa para ver o nome."),
    lista, el("div", { class: "linha-acoes" }, btVer, btRen, btCor, btExc));
  const promessa = dialogo({ titulo: "Traçados - " + cidade.titulo, corpo, classe: "largo",
    botoes: [{ texto: "Fechar", valor: true, primario: true }] });
  const fechar = () => corpo.closest(".dialogo")?.querySelector(".dialogo-cab .bi")?.click();
  encher();
  await promessa;
}
