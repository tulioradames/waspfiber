// W1.0: o nucleo do WaspFiber (Python) rodando no navegador, num Worker.
// Carrega o Pyodide e os .py do nucleo uma vez; depois atende mensagens
// {id, acao, args} -> {id, ok, r | erro}. Tudo passa como JSON (texto), pra
// nao vazar objetos Python pro lado do JavaScript.
import { loadPyodide } from "../vendor/pyodide-314.0.8/pyodide.mjs";

const ARQUIVOS = ["waspfiber_local.py", "waspfiber_nucleo.py", "waspfiber_kml.py", "ponte.py",
  "ponte_mapa.py", "ponte_editor.py"];
let ponte = null;

async function iniciar() {
  const py = await loadPyodide({
    indexURL: new URL("../vendor/pyodide-314.0.8/", import.meta.url).href,
  });
  py.FS.mkdirTree("/wasp");
  await Promise.all(ARQUIVOS.map(async (nome) => {
    const r = await fetch(new URL("../py/" + nome, import.meta.url), { cache: "no-cache" });
    if (!r.ok) throw new Error("Não consegui carregar " + nome + " (" + r.status + ")");
    py.FS.writeFile("/wasp/" + nome, await r.text());
  }));
  py.runPython("import sys\nsys.path.insert(0, '/wasp')\nsys.dont_write_bytecode = True");
  ponte = py.pyimport("ponte");
}

const pronto = iniciar();
pronto.then(() => postMessage({ id: 0, ok: true, r: "pronto" }),
            (e) => postMessage({ id: 0, ok: false, erro: String((e && e.message) || e) }));

onmessage = async (ev) => {
  const { id, acao, args } = ev.data || {};
  try {
    await pronto;
    const resposta = JSON.parse(ponte.chamar(String(acao), JSON.stringify(args || {})));
    postMessage({ id, ...resposta });
  } catch (e) {
    postMessage({ id, ok: false, erro: String((e && e.message) || e) });
  }
};
