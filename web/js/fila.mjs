// W1.1: fila de envio (como a do programa de Windows). O diagrama salvo sem
// conexao fica guardado neste navegador (IndexedDB) e sobe sozinho quando o
// servidor volta. Se alguem salvou o mesmo diagrama nesse meio tempo NADA se
// perde: o que estava guardado vira uma copia "<nome> (enviado depois ...)".
//
// Cada item e da empresa E do usuario que salvou: outra conta no mesmo navegador
// nao ve nem envia. A trava (Web Locks) vale entre abas: ninguem envia duas vezes
// nem regrava um item no meio do envio.

const BANCO = "waspfiber-fila";
const LOJA = "fila";
let conexao = null;

function abrirBanco() {
  if (!conexao) {
    conexao = new Promise((ok, erro) => {
      const pedido = indexedDB.open(BANCO, 1);
      pedido.onupgradeneeded = () => pedido.result.createObjectStore(LOJA);
      pedido.onsuccess = () => ok(pedido.result);
      pedido.onerror = () => { conexao = null; erro(pedido.error); };
    });
  }
  return conexao;
}

async function transacao(modo, fn) {
  const db = await abrirBanco();
  return new Promise((ok, erro) => {
    const tx = db.transaction(LOJA, modo);
    const r = fn(tx.objectStore(LOJA));
    tx.oncomplete = () => ok(r ? r.result : undefined);
    tx.onerror = () => erro(tx.error);
    tx.onabort = () => erro(tx.error);
  });
}

// ---------------------------------------------------------------- avisos
// "mudou" (entrou/saiu item) e "enviado" ({cid, did, versaoBase, versao, copia})
export const eventos = new EventTarget();
const canal = "BroadcastChannel" in window ? new BroadcastChannel("waspfiber-fila") : null;
function anunciar(tipo, detail = {}) {
  eventos.dispatchEvent(new CustomEvent(tipo, { detail }));
  if (canal) canal.postMessage({ tipo, detail });
}
if (canal) canal.onmessage = (ev) => eventos.dispatchEvent(new CustomEvent(ev.data.tipo, { detail: ev.data.detail }));

/** roda fn sozinha: nenhum envio da fila acontece ao mesmo tempo, nem em outra aba */
export function comTrava(fn) {
  return navigator.locks ? navigator.locks.request("waspfiber-fila", fn) : fn();
}

// ---------------------------------------------------------------- itens
const dono = (api) => [(api.info || {}).empresa || "", (api.info || {}).usuario || ""];
const chaveDe = (api, cid, did) => JSON.stringify([...dono(api), cid, did]);

/** o que este usuario tem guardado, do mais antigo pro mais novo */
export async function itens(api) {
  try {
    const [empresa, usuario] = dono(api);
    const todos = (await transacao("readonly", (s) => s.getAll())) || [];
    return todos.filter((i) => i.empresa === empresa && i.usuario === usuario).sort((a, b) => a.quando - b.quando);
  } catch { return []; }              // sem IndexedDB (navegacao privada)
}

export async function pendente(api, cid, did) {
  try { return (await transacao("readonly", (s) => s.get(chaveDe(api, cid, did)))) || null; } catch { return null; }
}

/** guarda (dentro de comTrava). Levanta erro se o navegador nao deixar gravar. */
export async function guardar(api, { cid, did, conteudo, versaoBase, titulo, cidade, forcar = false }) {
  const chave = chaveDe(api, cid, did);
  const antes = await transacao("readonly", (s) => s.get(chave));
  const [empresa, usuario] = dono(api);
  await transacao("readwrite", (s) => s.put({ chave, empresa, usuario, cid, did, conteudo, versaoBase, titulo, cidade,
    forcar: forcar || !!(antes && antes.forcar && antes.versaoBase === versaoBase),
    idCopia: crypto.randomUUID(), quando: Date.now(), erro: "" }, chave));
  anunciar("mudou");
}

export async function tirar(api, cid, did) {
  if (!(await pendente(api, cid, did))) return;
  await transacao("readwrite", (s) => s.delete(chaveDe(api, cid, did)));
  anunciar("mudou");
}

// ---------------------------------------------------------------- envio
/** texto igual pra conteudo igual, seja qual for a ordem dos campos */
function canonico(v) {
  if (Array.isArray(v)) return "[" + v.map(canonico).join(",") + "]";
  if (v && typeof v === "object") {
    return "{" + Object.keys(v).filter((k) => k !== "_servidor" && v[k] !== undefined).sort()
      .map((k) => JSON.stringify(k) + ":" + canonico(v[k])).join(",") + "}";
  }
  return JSON.stringify(v);
}

async function enviarItem(api, item) {
  const { cid, did, conteudo } = item;
  try {
    return { versao: (await api.salvar(cid, did, conteudo, item.versaoBase, item.forcar)).versao };
  } catch (e) {
    if (e.status !== 409 && e.status !== 404) throw e;
    if (e.status === 409) {
      // o envio de antes pode ter chegado e so a resposta se perdeu
      const la = await api.abrir(cid, did);
      if (canonico(la.conteudo) === canonico(conteudo)) return { versao: la.versao };
    }
    const d = new Date();
    const dois = (n) => String(n).padStart(2, "0");
    const nome = `${item.titulo || did} (enviado depois ${dois(d.getDate())}-${dois(d.getMonth() + 1)} ${dois(d.getHours())}${dois(d.getMinutes())})`;
    const copia = Object.assign({}, conteudo, { local: Object.assign({}, conteudo.local, { nome }) });
    // idCopia: se a resposta se perder, repetir nao cria outra copia
    await api.criarDiagrama(cid, nome, copia, item.idCopia);
    return { copia: nome };
  }
}

let enviando = null;
/** Tenta mandar tudo. {enviados: [titulo], copias: [nome], erros: [texto], semServidor} */
export function enviar(api) {
  if (!enviando) enviando = enviarTudo(api).finally(() => { enviando = null; });
  return enviando;
}

async function enviarTudo(api) {
  const r = { enviados: [], copias: [], erros: [], semServidor: false };
  for (const { cid, did, chave } of await itens(api)) {
    if (!api.logado) { r.semServidor = true; break; }
    const parar = await comTrava(async () => {
      const item = await pendente(api, cid, did);       // outra aba pode ter enviado
      if (!item || item.chave !== chave) return false;
      try {
        const x = await enviarItem(api, item);
        await transacao("readwrite", (s) => s.delete(chave));
        if (x.copia) r.copias.push(x.copia); else r.enviados.push(item.titulo || did);
        anunciar("enviado", { cid, did, versaoBase: item.versaoBase, versao: x.versao || null, copia: x.copia || "" });
        anunciar("mudou");
        return false;
      } catch (e) {
        if (e.semConexao || e.status === 401) { r.semServidor = true; return true; }
        // recusado (ex.: a cidade foi excluida): fica guardado e nao segura os outros
        r.erros.push((item.titulo || did) + ": " + e.message);
        await transacao("readwrite", (s) => s.put(Object.assign({}, item, { erro: e.message }), chave));
        anunciar("mudou");
        return false;
      }
    });
    if (parar) break;
  }
  return r;
}
