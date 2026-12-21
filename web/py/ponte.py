# -*- coding: utf-8 -*-
"""Ponte entre as telas da versao web (JavaScript) e o nucleo do WaspFiber (W1.0).

Roda no navegador, dentro do Pyodide. O JavaScript chama chamar(acao, json) e
recebe JSON de volta: {"ok": true, "r": ...} ou {"ok": false, "erro": "..."}.
"""

import json
import traceback

import waspfiber_nucleo as N

ACOES = {}


def acao(funcao):
    ACOES[funcao.__name__] = funcao
    return funcao


class ErroPonte(Exception):
    """Erro pra mostrar pra pessoa (texto pronto)."""


def chamar(nome, args_json):
    try:
        funcao = ACOES.get(nome)
        if funcao is None:
            raise ErroPonte("Ação desconhecida: %s" % nome)
        args = json.loads(args_json) if args_json else {}
        return json.dumps({"ok": True, "r": funcao(**args)}, ensure_ascii=False)
    except (ErroPonte, ValueError, KeyError) as erro:
        return json.dumps({"ok": False, "erro": str(erro),
                           "detalhe": traceback.format_exc(limit=4)}, ensure_ascii=False)
    except Exception as erro:       # nunca deixa a tela sem resposta
        return json.dumps({"ok": False, "erro": "Erro interno (%s)." % type(erro).__name__,
                           "detalhe": traceback.format_exc(limit=8)}, ensure_ascii=False)


@acao
def saude():
    import sys
    cena = N.montar_cena(N.rede_exemplo())
    return {"versao": N.VERSAO, "python": sys.version.split()[0], "itens": len(cena.itens)}


# acoes do mapa da cidade (KML/KMZ, importar arquivo): ficam em ponte_mapa.py
import ponte_mapa  # noqa: E402,F401
