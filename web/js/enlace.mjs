// Ligacao de cabo entre dois locais: grava os dois diagramas, ou nenhum.
// O servidor so grava um diagrama por vez; aqui fica o que fazer quando o segundo falha.

const caboDe = (conteudo, id) => (conteudo.equipamentos || []).find((e) => e.id === id);
const igual = (a, b) => JSON.stringify(a || null) === JSON.stringify(b || null);

/** Devolve o outro local ao que era. true = devolvido (ou guardado na fila pra devolver). */
async function devolver(api, fila, cid, outro, didAqui, versao) {
  const enlaceAntes = (caboDe(outro.antes, outro.cabo) || {}).enlace || null;
  let conteudo = outro.antes;
  for (let vez = 0; vez < 3; vez++) {
    try { await api.salvar(cid, outro.did, conteudo, versao); return true; } catch (e) {
      try {
        if (e.semConexao) {
          await fila.guardar(api, { cid, did: outro.did, conteudo, versaoBase: versao, titulo: outro.titulo, cidade: outro.cidade });
          return true;
        }
        if (e.status !== 409) return false;
        // alguem salvou o outro local no meio: mexe so na ligacao, na versao nova
        const la = await api.abrir(cid, outro.did);
        const cabo = caboDe(la.conteudo, outro.cabo);
        if (!cabo || igual(cabo.enlace, enlaceAntes)) return true;
        if (cabo.enlace && cabo.enlace.diagrama !== didAqui) return true;     // ja e outra ligacao
        cabo.enlace = enlaceAntes;
        conteudo = la.conteudo;
        versao = la.versao;
      } catch { return false; }
    }
  }
  return false;
}

/**
 * Chamar dentro de fila.comTrava.
 * outro: {did, titulo, cidade, cabo, antes, novo, versao} (novo null = la nao muda)
 * aqui:  {did, titulo, cidade, conteudo, versao}
 * Devolve {versao, naFila}. Se falhar, levanta o erro com e.desfeito (false = ficou so de um lado).
 */
export async function salvarOsDois(api, fila, cid, outro, aqui) {
  const guardar = (x, conteudo, versaoBase) => fila.guardar(api, { cid, did: x.did, conteudo, versaoBase, titulo: x.titulo, cidade: x.cidade });
  let versaoOutro = null;       // null = o outro nao foi gravado
  let outroNaFila = false;
  if (outro.novo) {
    try { versaoOutro = (await api.salvar(cid, outro.did, outro.novo, outro.versao)).versao; } catch (e) {
      if (!e.semConexao) { e.desfeito = true; throw e; }
      // a resposta se perdeu: gravou ou nao?
      let la = null;
      try { la = await api.abrir(cid, outro.did); } catch { /* continua sem servidor */ }
      if (!la) {
        try { await guardar(outro, outro.novo, outro.versao); } catch { e.desfeito = false; throw e; }
        outroNaFila = true;
      } else if (la.versao !== outro.versao && igual((caboDe(la.conteudo, outro.cabo) || {}).enlace, (caboDe(outro.novo, outro.cabo) || {}).enlace)) {
        versaoOutro = la.versao;
      } else { e.desfeito = true; throw e; }
    }
  }
  try {
    return { versao: (await api.salvar(cid, aqui.did, aqui.conteudo, aqui.versao)).versao, naFila: outroNaFila };
  } catch (e) {
    if (e.semConexao) {
      // pode ter gravado: nao desfaz, termina quando o servidor voltar
      try { await guardar(aqui, aqui.conteudo, aqui.versao); return { versao: aqui.versao, naFila: true }; } catch { /* navegador nao guarda */ }
    }
    if (outroNaFila) { await fila.tirar(api, cid, outro.did); e.desfeito = false; }     // nao da pra saber se chegou
    else e.desfeito = versaoOutro === null || await devolver(api, fila, cid, outro, aqui.did, versaoOutro);
    throw e;
  }
}
