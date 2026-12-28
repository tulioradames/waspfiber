// W1.0: conversa com o servidor do WaspFiber (a mesma API do programa de Windows
// e do celular). O token de sessao fica no sessionStorage; com "manter conectado"
// vai pro localStorage.

const CHAVE = "waspfiber.sessao";
const TEMPO_LIMITE_MS = 20000;

export class ErroServidor extends Error {
  constructor(mensagem, status = 0, extra = {}) {
    super(mensagem);
    this.status = status;
    this.extra = extra || {};
    this.semConexao = status === 0 || [429, 502, 503, 504].includes(status);
  }
}

const enc = encodeURIComponent;

export class Api {
  constructor() {
    const salvo = sessionStorage.getItem(CHAVE) || localStorage.getItem(CHAVE);
    let s = null;
    try { s = salvo ? JSON.parse(salvo) : null; } catch { s = null; }
    this.token = s && s.token ? s.token : null;
    this.info = (s && s.info) || {};
    // sessao vencida (401): a tela abre um login por cima e devolve true se a
    // pessoa entrou de novo - ai o pedido e repetido, sem perder o que estava aberto
    this.reautenticar = null;
  }

  get logado() { return !!this.token; }

  guardar(token, info, manter) {
    this.token = token;
    this.info = info || {};
    const dados = JSON.stringify({ token, info: this.info });
    sessionStorage.removeItem(CHAVE);
    localStorage.removeItem(CHAVE);
    (manter ? localStorage : sessionStorage).setItem(CHAVE, dados);
  }

  /** manterInfo: a sessao venceu mas a pessoa e a mesma (a fila e a recuperacao usam o dono) */
  esquecer(manterInfo = false) {
    this.token = null;
    if (!manterInfo) this.info = {};
    sessionStorage.removeItem(CHAVE);
    localStorage.removeItem(CHAVE);
  }

  async _fetch(metodo, caminho, init) {
    const ctrl = new AbortController();
    const relogio = setTimeout(() => ctrl.abort(), init.tempo || TEMPO_LIMITE_MS);
    const cab = Object.assign({}, init.headers || {});
    if (this.token) cab.Authorization = "Bearer " + this.token;
    let resp;
    try {
      resp = await fetch("/api" + caminho, { method: metodo, headers: cab, body: init.body,
        signal: ctrl.signal, cache: "no-store", credentials: "omit" });
    } catch (e) {
      throw new ErroServidor(ctrl.signal.aborted ? "O servidor demorou demais para responder."
        : "Sem conexão com o servidor. Confira a internet e tente de novo.", 0);
    } finally {
      clearTimeout(relogio);
    }
    if (!resp.ok) {
      let dados = {};
      try { dados = await resp.json(); } catch { dados = {}; }
      const msg = dados.erro || ("O servidor respondeu " + resp.status + ".");
      const extra = Object.assign({}, dados);
      delete extra.erro;
      const erro = new ErroServidor(msg, resp.status, extra);
      if (resp.status === 401 && !init.semAviso401 && !init.repetido && this.reautenticar) {
        this.esquecer(true);
        if (await this.reautenticar(erro)) {
          return this._fetch(metodo, caminho, Object.assign({}, init, { repetido: true }));
        }
      }
      throw erro;
    }
    return resp;
  }

  async pedir(metodo, caminho, dados, init = {}) {
    const corpo = dados === undefined ? undefined : JSON.stringify(dados);
    const headers = { Accept: "application/json" };
    if (corpo !== undefined) headers["Content-Type"] = "application/json; charset=utf-8";
    const resp = await this._fetch(metodo, caminho, Object.assign({}, init, { headers, body: corpo }));
    const texto = await resp.text();
    return texto ? JSON.parse(texto) : {};
  }

  /** bytes da resposta (imagens). corpo opcional: Blob/Uint8Array */
  async pedirBruto(metodo, caminho, corpo, tipo = "application/octet-stream") {
    const headers = corpo ? { "Content-Type": tipo } : {};
    const resp = await this._fetch(metodo, caminho, { headers, body: corpo, tempo: TEMPO_LIMITE_MS * 4 });
    return resp;
  }

  // ---------------- conta ----------------
  async entrar(email, senha, manter) {
    const r = await this.pedir("POST", "/entrar", { email, senha }, { semAviso401: true });
    const info = { usuario: r.usuario, nome: r.nome, papel: r.papel, empresa: r.empresa,
      empresa_nome: r.empresa_nome };
    this.guardar(r.token, info, manter);
    return r;
  }
  async eu() {
    const r = await this.pedir("GET", "/eu");
    const manter = !!localStorage.getItem(CHAVE);
    this.guardar(this.token, r, manter);
    return r;
  }
  async sair() {
    try { await this.pedir("POST", "/sair", {}, { semAviso401: true }); } catch { /* ja saiu */ }
    this.esquecer();
  }
  criarConta(nome, email, senha) { return this.pedir("POST", "/contas", { nome, email, senha }); }
  empresaDoEmail(email) { return this.pedir("GET", "/empresa-do-email?email=" + enc(email)); }
  versao() { return this.pedir("GET", "/versao"); }

  // ---------------- equipe (gestor) ----------------
  async pedidos() { return (await this.pedir("GET", "/pedidos")).pedidos; }
  decidirPedido(email, aprovar, papel = "tecnico") {
    return this.pedir("POST", "/pedidos/" + (aprovar ? "aprovar" : "recusar"), { email, papel });
  }
  async usuarios() { return (await this.pedir("GET", "/usuarios")).usuarios; }
  /** papel: "gestor" | "tecnico" */
  definirPapelUsuario(login, papel) { return this.pedir("POST", "/usuarios/papel", { login, papel }); }
  definirStatusUsuario(login, ativar) {
    return this.pedir("POST", "/usuarios/" + (ativar ? "ativar" : "desativar"), { login });
  }

  // ---------------- municipios ----------------
  async ufs() { return (await this.pedir("GET", "/municipios")).ufs; }
  async municipios(uf) { return (await this.pedir("GET", "/municipios/" + enc(uf))).municipios; }

  // ---------------- cidades ----------------
  async cidades() {
    const lista = (await this.pedir("GET", "/cidades")).cidades;
    for (const c of lista) if (!c.titulo) c.titulo = c.nome || c.id;
    return lista;
  }
  criarCidade(nome, uf = "", tecnicos = null, categoria = "cidade") {
    const corpo = { nome, uf, categoria };
    if (tecnicos && tecnicos.length) corpo.tecnicos = tecnicos;
    return this.pedir("POST", "/cidades", corpo);
  }
  definirTecnicos(cid, tecnicos) { return this.pedir("POST", `/cidades/${enc(cid)}/tecnicos`, { tecnicos }); }
  renomearCidade(cid, nome, uf = "") { return this.pedir("POST", `/cidades/${enc(cid)}/renomear`, { nome, uf }); }
  excluirCidade(cid) { return this.pedir("DELETE", `/cidades/${enc(cid)}`); }

  // ---------------- diagramas / itens do mapa ----------------
  async diagramas(cid) { return (await this.pedir("GET", `/cidades/${enc(cid)}/diagramas`)).diagramas; }
  /** idCliente: o servidor devolve o que ja criou em vez de criar outro igual. Se a
   *  resposta se perder, tenta mais uma vez com o mesmo id (nao duplica). */
  async criarDiagrama(cid, nome, conteudo, idCliente = crypto.randomUUID()) {
    const corpo = { nome, conteudo, id_cliente: idCliente };
    const criar = () => this.pedir("POST", `/cidades/${enc(cid)}/diagramas`, corpo);
    try { return await criar(); } catch (e) {
      if (e.status !== 0) throw e;
      return criar();
    }
  }
  abrir(cid, did) { return this.pedir("GET", `/cidades/${enc(cid)}/diagramas/${enc(did)}`); }
  salvar(cid, did, conteudo, versaoBase, forcar = false) {
    return this.pedir("PUT", `/cidades/${enc(cid)}/diagramas/${enc(did)}`,
      { conteudo, versao_base: versaoBase, forcar, com_imagens: true });
  }
  renomearDiagrama(cid, did, nome) {
    return this.pedir("POST", `/cidades/${enc(cid)}/diagramas/${enc(did)}/renomear`, { nome });
  }
  excluirDiagrama(cid, did, versaoBase = null) {
    const q = versaoBase ? "?versao_base=" + enc(versaoBase) : "";
    return this.pedir("DELETE", `/cidades/${enc(cid)}/diagramas/${enc(did)}${q}`);
  }
  /** versaoBase (versao_extra da lista): 409 se outra pessoa mexeu depois */
  observacaoLocal(cid, did, texto, versaoBase = null) {
    return this.pedir("PUT", `/cidades/${enc(cid)}/diagramas/${enc(did)}/observacao`, { texto, versao_base: versaoBase });
  }
  async anexarImagemLocal(cid, did, info) {
    return (await this.pedir("POST", `/cidades/${enc(cid)}/diagramas/${enc(did)}/imagens`, { imagem: info })).imagens;
  }
  async removerImagemLocal(cid, did, iid) {
    return (await this.pedir("DELETE", `/cidades/${enc(cid)}/diagramas/${enc(did)}/imagens/${enc(iid)}`)).imagens;
  }

  // ---------------- tracados (linhas do KML/KMZ) ----------------
  async tracados(cid) { return (await this.pedir("GET", `/cidades/${enc(cid)}/tracados`)).tracados; }
  adicionarTracados(cid, lista) { return this.pedir("POST", `/cidades/${enc(cid)}/tracados`, { tracados: lista }); }
  async alterarTracado(cid, tid, campos) {
    return (await this.pedir("PUT", `/cidades/${enc(cid)}/tracados/${enc(tid)}`, campos)).tracados;
  }
  async removerTracados(cid, ids) {
    return (await this.pedir("POST", `/cidades/${enc(cid)}/tracados/remover`, { ids })).tracados;
  }

  // ---------------- lixeira ----------------
  lixeiraCidades() { return this.pedir("GET", "/lixeira"); }
  restaurarCidade(lixo) { return this.pedir("POST", "/lixeira/restaurar", { lixo }); }
  lixeiraDaCidade(cid) { return this.pedir("GET", `/cidades/${enc(cid)}/lixeira`); }
  restaurarDiagrama(cid, lixo) { return this.pedir("POST", `/cidades/${enc(cid)}/lixeira/restaurar`, { lixo }); }
  restaurarTracados(cid, ids) { return this.pedir("POST", `/cidades/${enc(cid)}/lixeira/restaurar`, { tracados: ids }); }

  // ---------------- imagens ----------------
  /** envia JPG/PNG; devolve {id, ...} */
  async enviarImagem(bytes, tipo) {
    const resp = await this.pedirBruto("POST", "/imagens", bytes, tipo);
    return resp.json();
  }
  /** URL local (blob:) da imagem - /api/imagens pede o token, entao <img src> direto nao serve */
  async urlDaImagem(iid) {
    if (!cacheImagens.has(iid)) {
      cacheImagens.set(iid, this.pedirBruto("GET", "/imagens/" + enc(iid))
        .then((r) => r.blob()).then((b) => URL.createObjectURL(b))
        .catch((e) => { cacheImagens.delete(iid); throw e; }));
    }
    return cacheImagens.get(iid);
  }
}

const cacheImagens = new Map();
