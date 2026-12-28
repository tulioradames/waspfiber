// W1.0: testes da versao web no navegador. Escreve no console "WASPTESTE ..." uma
// linha por checagem e "WASPTESTE-FIM <falhas>" no final (o teste_web.py le).
//
// teste.html#ir=/cidade/x  -> entra com o usuario de teste e abre essa tela (prints).
import { Api } from "./api.mjs";
import { nucleo } from "./nucleo.mjs";

const saida = document.getElementById("resultado");
const dados = await (await fetch("teste-dados.json", { cache: "no-store" })).json();

if (location.hash.startsWith("#ir=")) {
  const destino = location.hash.slice(4);
  const api = new Api();
  await api.entrar(dados.email, dados.senha, false);
  location.replace("./#" + destino);
} else {
  let falhas = 0;
  const checar = (ok, nome, extra) => {
    if (!ok) falhas++;
    const linha = (ok ? "[ok]   " : "[FALHA] ") + nome
      + (extra !== undefined ? "  -> " + JSON.stringify(extra).slice(0, 400) : "");
    saida.textContent += "\n" + linha;
    console.log("WASPTESTE " + linha);
  };
  const api = new Api();
  try {
    const t0 = performance.now();
    await nucleo.pronto;
    checar(true, "Pyodide e o nucleo carregaram", Math.round(performance.now() - t0) + " ms");
    await api.entrar(dados.email, dados.senha, false);
    checar(!!api.token, "entra no servidor de teste");
    // cada tela tem o seu arquivo de testes em js/testes/
    const so = location.hash.startsWith("#so=") ? location.hash.slice(4) : "";
    for (const nome of so ? [so] : ["ponte", "editor", "inicio", "fila"]) {
      let mod = null;
      try { mod = await import("./testes/" + nome + ".mjs"); } catch (e) {
        if (!String(e).includes("Failed to fetch") && !String(e).includes("404")) checar(false, "testes/" + nome + ".mjs carrega", String(e));
        continue;
      }
      try { await mod.rodar({ checar, nucleo, api, dados }); }
      catch (e) { checar(false, "testes/" + nome + ": erro inesperado", String(e && e.stack || e)); }
    }
  } catch (e) {
    checar(false, "erro inesperado", String(e && e.stack || e));
  }
  console.log("WASPTESTE-FIM " + falhas);
}
