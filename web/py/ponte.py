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



# ---------------------------------------------------------------- locais (tela da cidade)
@acao
def rede_nova(local):
    """Conteudo de um diagrama novo (vazio) ja com o local (tipo, nome, cidade, lat/lon, poste)."""
    r = N.Rede()
    r.definir_local(local or {})
    return r.to_dict()


@acao
def definir_local(conteudo, local):
    """Troca o local de um conteudo de diagrama (mescla com o que ja tinha e
    normaliza como o programa de Windows). Devolve o conteudo novo."""
    if not isinstance(conteudo, dict):
        raise ErroPonte("Conteúdo do diagrama inválido.")
    novo = dict(conteudo)
    atual = N.mapa.normalizar_local(conteudo.get("local"))
    atual.update(local or {})
    novo["local"] = N.mapa.normalizar_local(atual)
    return novo


@acao
def importar_rede(texto):
    """Le um arquivo .wasp.json (ou das versoes Nix/FTTX) e devolve o conteudo
    atualizado (formato de hoje). Erro claro se nao for um diagrama."""
    try:
        dados = json.loads(texto)
        if not isinstance(dados, dict) or not isinstance(dados.get("equipamentos"), list):
            raise ValueError
        return N.Rede.from_dict(dados).to_dict()
    except Exception:
        raise ErroPonte("Este arquivo não é um diagrama do WaspFiber.")

# acoes do mapa da cidade (KML/KMZ, importar arquivo): ficam em ponte_mapa.py
import ponte_mapa  # noqa: E402,F401
# acoes do editor de diagrama: ponte_editor.py
import ponte_editor  # noqa: E402,F401
