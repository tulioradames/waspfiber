# -*- coding: utf-8 -*-
"""Acoes da ponte usadas pela tela inicial e pelo mapa da cidade (W1.0):
importar/exportar KML e KMZ, coordenadas e o plano de importacao.

O mesmo codigo do programa de Windows (waspfiber_kml / waspfiber_local): aqui
so entra e sai JSON. Arquivos binarios passam como texto base64.
"""

import base64
import io
import os
import tempfile
import zipfile

import waspfiber_kml as kml
import waspfiber_local as local_

from ponte import acao, ErroPonte  # noqa: F401

PREFIXO_NOME_LOCAL = {"RESERVA": "Reserva", "FALHA": "Falha", "POSTE": "Poste"}
MAX_ARQUIVO = 60 * 1024 * 1024


def _nome_sugerido(tipo, usados):
    """"CTO 04" = proximo numero livre daquele tipo (usados: nomes em minusculas)."""
    base = PREFIXO_NOME_LOCAL.get(tipo, tipo)
    i = 1
    while ("%s %02d" % (base, i)).lower() in usados:
        i += 1
    return "%s %02d" % (base, i)


# ---------------------------------------------------------------- coordenadas
@acao
def coordenada(texto):
    """O que a pessoa colou -> {"ponto": [lat, lon] | None, "dms": "..."}."""
    ponto = local_.ler_coordenada(texto or "")
    if not ponto:
        return {"ponto": None, "dms": "", "texto": ""}
    return {"ponto": [ponto[0], ponto[1]], "dms": local_.formatar_dms(*ponto),
            "texto": local_.formatar_coordenada(*ponto)}


@acao
def normalizar_local(local):
    return local_.normalizar_local(local or {})


# ---------------------------------------------------------------- KML / KMZ
@acao
def kml_ler(dados_b64, nome="arquivo.kml"):
    """Le um KML ou KMZ (base64). Devolve o mesmo que waspfiber_kml.ler mais os
    grupos (pastas) com o tipo sugerido: [[pasta, qtd, sugerido, tipos]]."""
    try:
        bruto = base64.b64decode(dados_b64 or "", validate=False)
    except Exception:
        raise ErroPonte("Não consegui ler o arquivo.")
    if not bruto:
        raise ErroPonte("O arquivo está vazio.")
    if len(bruto) > MAX_ARQUIVO:
        raise ErroPonte("Arquivo grande demais.")
    ext = ".kmz" if bruto[:2] == b"PK" else ".kml"
    fd, caminho = tempfile.mkstemp(suffix=ext)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(bruto)
        try:
            dados = kml.ler(caminho)
        except kml.ErroKml as erro:
            raise ErroPonte(str(erro))
    finally:
        try:
            os.remove(caminho)
        except OSError:
            pass
    dados["grupos"] = [[pasta, len(pontos), sugerido, sorted({p["tipo"] for p in pontos if p["tipo"]})]
                       for pasta, pontos, sugerido in kml.grupos(dados["pontos"])]
    dados["arquivo"] = nome
    return dados


@acao
def kml_plano(dados, escolha, itens, tracados_atuais, cidade):
    """O que a importacao vai criar, na ordem (postes primeiro).

    dados: o que kml_ler devolveu; escolha: {"grupos": {pasta: tipo|"AUTO"|""},
    "tracados": bool, "pular": bool}; itens: [{id, tipo, titulo, lat, lon}] da
    cidade; tracados_atuais: os tracados que ja existem.

    Devolve {"fila": [{"chave", "tipo", "nome", "local"}], "tracados": [...],
    "pulados": n}. local["poste"] pode ser o id de um poste que ja existe ou
    "novo:<chave>" (um poste desta mesma fila: troque pelo id depois de criar)."""
    grupos_escolhidos = (escolha or {}).get("grupos") or {}
    pular = bool((escolha or {}).get("pular"))
    usados = {str(i.get("titulo") or "").strip().lower() for i in itens or []}
    ja_na_cidade = frozenset(usados)      # nome repetido DENTRO do arquivo nao e "ja existia"
    fila, pulados = [], 0
    for pasta, pontos, _sug in kml.grupos(dados.get("pontos") or []):
        tipo_g = grupos_escolhidos.get(pasta)
        if not tipo_g:
            continue
        for p in pontos:
            tipo = (p.get("tipo") or "CTO") if tipo_g == "AUTO" else tipo_g
            if tipo not in kml.TIPOS:
                tipo = "CTO"
            nome = str(p.get("nome") or "").strip()[:80]
            if nome and pular and nome.lower() in ja_na_cidade:
                pulados += 1
                continue
            if not nome:
                nome = _nome_sugerido(tipo, usados)
            usados.add(nome.lower())
            fila.append((tipo, nome, p))
    # postes primeiro: CEO / CTO / Reserva do arquivo ja nascem presos neles
    fila.sort(key=lambda f: f[0] != "POSTE")
    postes = [{"id": i["id"], "nome": i.get("titulo"), "lat": i.get("lat"), "lon": i.get("lon")}
              for i in itens or [] if i.get("tipo") == "POSTE"]
    saida = []
    for k, (tipo, nome, p) in enumerate(fila):
        chave = "k%d" % k
        local = {"tipo": tipo, "nome": nome, "cidade": cidade or "", "lat": p["lat"], "lon": p["lon"],
                 "endereco": p.get("endereco") or "", "obs": (p.get("desc") or "")[:4000]}
        if tipo in kml.TIPOS_NO_POSTE:
            poste = kml.poste_do_ponto(p, postes)
            if poste:
                pp = next(x for x in postes if x["id"] == poste)
                local.update(poste=poste, lat=pp["lat"], lon=pp["lon"])
        if tipo == "POSTE":
            postes.append({"id": "novo:" + chave, "nome": nome, "lat": p["lat"], "lon": p["lon"],
                           "no_poste": p.get("no_poste") or []})
        saida.append({"chave": chave, "tipo": tipo, "nome": nome, "local": local})
    tracados = []
    if (escolha or {}).get("tracados"):
        tracados = [{"nome": l["nome"], "pontos": l["pontos"], "cor": l["cor"], "obs": l["desc"],
                     "pasta": l["pasta"]} for l in dados.get("linhas") or []]
        if pular:
            # o mesmo tracado (nome e pontos) importado de novo nao duplica
            def chave_tr(t):
                pts = t.get("pontos") or [[0, 0]]
                return (t.get("nome"), len(pts), tuple(round(x, 6) for x in pts[0]),
                        tuple(round(x, 6) for x in pts[-1]))
            ja = {chave_tr(t) for t in tracados_atuais or []}
            antes = len(tracados)
            tracados = [t for t in tracados if chave_tr(t) not in ja]
            pulados += antes - len(tracados)
    return {"fila": saida, "tracados": tracados, "pulados": pulados}


@acao
def kml_exportar(titulo, itens, tracados, formato="kmz"):
    """KMZ (ou KML) dos itens com coordenada e dos tracados, em base64.
    itens = [{tipo, nome, lat, lon, obs, endereco, poste, no_poste}]."""
    com_local = [i for i in itens or [] if i.get("lat") is not None and i.get("lon") is not None]
    dados = kml.montar_kml(titulo or "WaspFiber", com_local, tracados or [])
    if formato == "kmz":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("doc.kml", dados)
        dados = buf.getvalue()
    return {"dados": base64.b64encode(dados).decode("ascii"), "itens": len(com_local),
            "sem_local": len(itens or []) - len(com_local), "tracados": len(tracados or [])}


@acao
def distancia_m(pontos):
    """Comprimento de uma linha [[lat, lon], ...] em metros."""
    total = 0.0
    for a, b in zip(pontos or [], (pontos or [])[1:]):
        total += kml.distancia_m(a[0], a[1], b[0], b[1])
    return total
