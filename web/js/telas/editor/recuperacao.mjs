// W1.0: copia de recuperacao do diagrama no navegador (IndexedDB), como a
// recuperacao automatica do Windows: o que foi alterado e ainda nao chegou no
// servidor fica guardado aqui (aba fechada, queda de conexao, navegador que
// travou) e e oferecido na proxima vez que o diagrama abrir.

const BANCO = "waspfiber";
const LOJA = "recuperacao";
let conexao = null;

function abrir() {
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
  const db = await abrir();
  return new Promise((ok, erro) => {
    const tx = db.transaction(LOJA, modo);
    const r = fn(tx.objectStore(LOJA));
    tx.oncomplete = () => ok(r && "result" in r ? r.result : undefined);
    tx.onerror = () => erro(tx.error);
    tx.onabort = () => erro(tx.error);
  });
}

/** {conteudo, versao, quando, nome} ou undefined */
export function ler(chave) { return transacao("readonly", (s) => s.get(chave)); }
export function guardar(chave, dados) { return transacao("readwrite", (s) => s.put(dados, chave)); }
export async function apagar(chave) {
  try { await transacao("readwrite", (s) => s.delete(chave)); } catch { /* sem IndexedDB */ }
}
