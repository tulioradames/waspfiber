// W1.0: cliente do Worker que roda o nucleo Python (Pyodide).
// nucleo.chamar("acao", {args}) -> Promise com o resultado da ponte.

class ErroNucleo extends Error {
  constructor(mensagem, detalhe) { super(mensagem); this.detalhe = detalhe || ""; }
}

let worker = null;
let seq = 0;
const espera = new Map();
let prontoPromessa = null;

function iniciar() {
  if (prontoPromessa) return prontoPromessa;
  worker = new Worker(new URL("./nucleo-worker.mjs", import.meta.url), { type: "module" });
  prontoPromessa = new Promise((ok, erro) => espera.set(0, { ok, erro }));
  worker.onmessage = (ev) => {
    const m = ev.data || {};
    const p = espera.get(m.id);
    if (!p) return;
    espera.delete(m.id);
    if (m.ok) p.ok(m.r);
    else {
      if (m.detalhe) console.warn("ponte:", m.erro, "\n" + m.detalhe);
      p.erro(new ErroNucleo(m.erro, m.detalhe));
    }
  };
  worker.onerror = (ev) => {
    const msg = "O motor do diagrama não carregou (" + (ev.message || "erro no navegador") + ").";
    for (const p of espera.values()) p.erro(new ErroNucleo(msg));
    espera.clear();
  };
  return prontoPromessa;
}

export const nucleo = {
  /** resolve quando o Python terminou de carregar (comeca a carregar na 1a chamada) */
  get pronto() { return iniciar(); },
  chamar(acao, args = {}) {
    iniciar();
    return new Promise((ok, erro) => {
      const id = ++seq;
      espera.set(id, { ok, erro });
      worker.postMessage({ id, acao, args });
    });
  },
};
