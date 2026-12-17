"""KML / KMZ (Google Earth, My Maps, geoGRID...) <-> WaspFiber (B0.89).

Sem dependencias: zipfile + ElementTree.

ler(caminho) -> {"titulo", "pontos": [...], "linhas": [...], "poligonos": n}
    ponto = {"nome", "lat", "lon", "desc", "pasta", "tipo", "poste"}  (tipo: o que
            o arquivo diz - ExtendedData wasp_tipo - ou o adivinhado pelo nome;
            poste: o nome do poste onde o item fica - wasp_poste, B1.8)
    linha = {"nome", "pontos": [[lat, lon], ...], "cor": "#rrggbb", "desc", "pasta"}

escrever(caminho, titulo, itens, tracados)  (.kmz = zip com doc.kml; .kml = texto)
    item = {"tipo", "nome", "lat", "lon", "obs", "endereco", "poste"?, "no_poste"?}
           (poste: nome do poste do item; no_poste: nomes do que esta no poste)

poste_do_ponto(ponto, postes) -> id do poste onde o ponto fica (pelo nome de
    wasp_poste ou, sem ele, um poste a ate RAIO_POSTE_M metros) ou ""
    tracado = {"nome", "pontos", "cor", "obs", "pasta"}
"""
import html
import io
import math
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

MAX_KML = 100 * 1024 * 1024          # doc.kml de dentro do KMZ (contra zip bomba)
TIPOS = ("POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE")
ROTULO = {"POP": "POP", "CEO": "CEO", "CTO": "CTO", "RESERVA": "Reserva Técnica", "FALHA": "Falha",
          "POSTE": "Postes"}
# cores dos pinos no Google Earth (iguais as do programa)
COR_TIPO = {"POP": "#406695", "CEO": "#925a23", "CTO": "#236e62", "RESERVA": "#6a4c9c", "FALHA": "#b3362f",
            "POSTE": "#5b6470"}
# B1.8: o que fica preso num poste, e a distancia em que um ponto do KMZ sem
# wasp_poste ainda conta como "no poste" (o geoGRID/Google Earth poe a caixa
# em cima do poste, com a mesma coordenada ou quase)
TIPOS_NO_POSTE = ("CEO", "CTO", "RESERVA")
RAIO_POSTE_M = 3.0
COR_TRACADO = "#e2702a"


class ErroKml(Exception):
    pass


# ---------------------------------------------------------------- adivinhar
def _sem_acento(s):
    s = unicodedata.normalize("NFD", str(s or ""))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


_REGRAS = (
    ("FALHA", r"\bfalha|\brompimento|\brompid|\bavaria"),
    ("RESERVA", r"\breserva|\bsobra\b"),
    ("POP", r"\bpops?\b|\bpop[-_ ]|\bcpd\b|\bolt\b"),
    ("CEO", r"\bceos?\b|\bceo[-_ 0-9]|\bemenda|\bcx\.? ?emenda"),
    ("CTO", r"\bctos?\b|\bcto[-_ 0-9]|\bnaps?\b|\bcaixa de atendimento|\bterminal"),
    # B1.8: depois das caixas - "CTO Poste 33" e CTO
    ("POSTE", r"\bpostes?\b|\bposte[-_ 0-9]|\bpst[-_ ]?[0-9]"),
)


def adivinhar_tipo(*textos):
    """O tipo pelo nome (e depois pela pasta): 'CTO-012' -> CTO. '' se nao der."""
    for texto in textos:
        t = _sem_acento(texto)
        for tipo, regra in _REGRAS:
            if re.search(regra, t):
                return tipo
    return ""


# ---------------------------------------------------------------- ler
def _tag(no):
    return no.tag.rsplit("}", 1)[-1] if isinstance(no.tag, str) else ""


def _filho(no, nome):
    for f in no:
        if _tag(f) == nome:
            return f
    return None


def _texto(no, nome):
    f = _filho(no, nome)
    return (f.text or "").strip() if f is not None and f.text else ""


def _cor_kml(abgr):
    """KML guarda aabbggrr; devolve #rrggbb (ou '')."""
    abgr = (abgr or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{8}", abgr):
        return ""
    return ("#" + abgr[6:8] + abgr[4:6] + abgr[2:4]).lower()


def _para_kml(cor):
    cor = (cor or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cor):
        return "ff2a70e2"
    return ("ff" + cor[4:6] + cor[2:4] + cor[0:2]).lower()


def _coordenadas(texto):
    pts = []
    # B1.9: "lon, lat" (espaco depois da virgula, comum em KML feito a mao/planilha)
    texto = re.sub(r"\s*,\s*", ",", texto or "")
    for trio in texto.split():
        partes = trio.split(",")
        try:
            lon, lat = float(partes[0]), float(partes[1])
        except (ValueError, IndexError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            pts.append([lat, lon])
    return pts


def limpar_descricao(texto):
    """HTML do Google Earth/My Maps -> texto simples."""
    t = str(texto or "")
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t).replace("\r", "")
    linhas = [re.sub(r"[ \t ]+", " ", l).strip() for l in t.split("\n")]
    saida = []
    for l in linhas:
        if l or (saida and saida[-1]):
            saida.append(l)
    return "\n".join(saida).strip()


def _bytes_do_arquivo(caminho):
    with open(caminho, "rb") as fp:
        inicio = fp.read(4)
    if inicio[:2] == b"PK":
        try:
            z = zipfile.ZipFile(caminho)
        except zipfile.BadZipFile:
            raise ErroKml("O arquivo KMZ está corrompido.")
        with z:
            kmls = [i for i in z.infolist() if i.filename.lower().endswith(".kml")]
            if not kmls:
                raise ErroKml("Este KMZ não tem nenhum .kml dentro.")
            info = next((i for i in kmls if i.filename.lower() == "doc.kml"), kmls[0])
            if info.file_size > MAX_KML:
                raise ErroKml("O KML de dentro do KMZ é grande demais.")
            with z.open(info) as fp:
                dados = fp.read(MAX_KML + 1)
            if len(dados) > MAX_KML:
                raise ErroKml("O KML de dentro do KMZ é grande demais.")
            return dados
    with open(caminho, "rb") as fp:
        dados = fp.read(MAX_KML + 1)
    if len(dados) > MAX_KML:
        raise ErroKml("Arquivo KML grande demais.")
    return dados


def ler(caminho):
    dados = _bytes_do_arquivo(caminho)
    if b"<!ENTITY" in dados[:4096].upper():
        raise ErroKml("KML com entidades XML não é aceito.")
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as erro:
        raise ErroKml("Não consegui ler o KML: %s" % erro)
    if _tag(raiz) not in ("kml", "Document", "Folder"):
        raise ErroKml("Isto não parece um arquivo KML.")

    # estilos (cor das linhas): Style id -> cor; StyleMap id -> id do estilo normal
    estilos, mapas = {}, {}
    for no in raiz.iter():
        nome = _tag(no)
        if nome == "Style" and no.get("id"):
            ls = _filho(no, "LineStyle")
            estilos[no.get("id")] = _cor_kml(_texto(ls, "color")) if ls is not None else ""
        elif nome == "StyleMap" and no.get("id"):
            for par in no:
                if _tag(par) == "Pair" and _texto(par, "key") == "normal":
                    mapas[no.get("id")] = _texto(par, "styleUrl").lstrip("#")

    def cor_de(pm):
        st = _filho(pm, "Style")
        if st is not None:
            ls = _filho(st, "LineStyle")
            if ls is not None and _cor_kml(_texto(ls, "color")):
                return _cor_kml(_texto(ls, "color"))
        url = _texto(pm, "styleUrl")
        if url.startswith("#"):
            sid = url[1:]
            return estilos.get(mapas.get(sid, sid), "") or estilos.get(sid, "")
        return ""

    def extras(pm):
        ed = _filho(pm, "ExtendedData")
        valores = {}
        if ed is not None:
            for d in ed.iter():
                if _tag(d) == "Data" and d.get("name"):
                    valores[d.get("name")] = _texto(d, "value")
                elif _tag(d) == "SimpleData" and d.get("name"):
                    valores[d.get("name")] = (d.text or "").strip()
        return valores

    res = {"titulo": "", "pontos": [], "linhas": [], "poligonos": 0}
    doc = raiz
    if _tag(raiz) == "kml":
        # B1.9: Element sem filhos e "falso" - nunca usar "or" com Element
        for nome in ("Document", "Folder"):
            achado = _filho(raiz, nome)
            if achado is not None:
                doc = achado
                break
    res["titulo"] = _texto(doc, "name")

    def geometrias(no):
        for g in no:
            n = _tag(g)
            if n == "MultiGeometry":
                yield from geometrias(g)
            elif n in ("Point", "LineString", "LinearRing", "Polygon"):
                yield n, g

    def placemark(pm, pasta):
        nome = _texto(pm, "name")
        ext = extras(pm)
        desc = limpar_descricao(_texto(pm, "description"))
        if not desc:
            desc = "\n".join("%s: %s" % (k, v) for k, v in ext.items()
                             if v and not k.startswith("wasp_")).strip()
        tipo_wasp = (ext.get("wasp_tipo") or "").upper()
        if tipo_wasp:
            # B1.8: as linhas do poste que o proprio WaspFiber escreve nao viram observacao
            desc = "\n".join(l for l in desc.split("\n")
                             if not l.startswith(("No poste: ", "Equipamentos no poste: "))).strip()
        n_linha = 0
        for g_nome, g in geometrias(pm):
            if g_nome == "Point":
                pts = _coordenadas(_texto(g, "coordinates"))
                if pts:
                    res["pontos"].append({
                        "nome": nome, "lat": pts[0][0], "lon": pts[0][1], "desc": desc, "pasta": pasta,
                        "tipo": tipo_wasp if tipo_wasp in TIPOS else adivinhar_tipo(nome, pasta),
                        "endereco": _texto(pm, "address") or ext.get("wasp_endereco", ""),
                        "poste": (ext.get("wasp_poste") or "").strip(),
                        # B1.9: o que o WaspFiber escreveu no poste (volta no import)
                        "no_poste": [n.strip() for n in (ext.get("wasp_equipamentos") or "").split(" | ")
                                     if n.strip()]})
            elif g_nome in ("LineString", "LinearRing"):
                pts = _coordenadas(_texto(g, "coordinates"))
                if len(pts) >= 2:
                    n_linha += 1
                    res["linhas"].append({"nome": nome if n_linha == 1 else "%s (%d)" % (nome, n_linha),
                                          "pontos": pts, "cor": cor_de(pm), "desc": desc, "pasta": pasta})
            else:
                res["poligonos"] += 1

    def andar(no, caminho):
        for f in no:
            n = _tag(f)
            if n in ("Folder", "Document"):
                nome = _texto(f, "name")
                andar(f, caminho + ([nome] if nome else []))
            elif n == "Placemark":
                placemark(f, " / ".join(caminho))

    andar(doc, [])
    return res


def grupos(pontos):
    """Pontos agrupados pela pasta: [(pasta, [pontos], tipo sugerido)]."""
    ordem = []
    por_pasta = {}
    for p in pontos:
        if p["pasta"] not in por_pasta:
            por_pasta[p["pasta"]] = []
            ordem.append(p["pasta"])
        por_pasta[p["pasta"]].append(p)
    saida = []
    for pasta in ordem:
        lista = por_pasta[pasta]
        contagem = {}
        for p in lista:
            if p["tipo"]:
                contagem[p["tipo"]] = contagem.get(p["tipo"], 0) + 1
        sugerido = max(contagem, key=contagem.get) if contagem else (adivinhar_tipo(pasta) or "CTO")
        saida.append((pasta, lista, sugerido))
    return saida


def distancia_m(lat1, lon1, lat2, lon2):
    """Distancia em metros (haversine; sobra pra poucos metros)."""
    r = 6371000.0
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def poste_do_ponto(ponto, postes, raio_m=RAIO_POSTE_M):
    """B1.8: o poste onde um CEO/CTO/Reserva do KMZ fica.
    postes = [{"id", "nome", "lat", "lon"}]. Vale primeiro o nome que o
    arquivo diz (wasp_poste); sem ele, o poste mais perto a ate raio_m metros."""
    nome = _sem_acento(ponto.get("poste")).strip()
    if nome:
        for p in postes:
            if _sem_acento(p.get("nome")).strip() == nome:
                return p["id"]
    # B1.9: o poste exportado pelo WaspFiber lista o que esta nele (wasp_equipamentos)
    proprio = _sem_acento(ponto.get("nome")).strip()
    if proprio:
        for p in postes:
            if proprio in [_sem_acento(n).strip() for n in p.get("no_poste") or []]:
                return p["id"]
    melhor, menor = "", raio_m
    for p in postes:
        if p.get("lat") is None or p.get("lon") is None or ponto.get("lat") is None:
            continue
        d = distancia_m(ponto["lat"], ponto["lon"], p["lat"], p["lon"])
        if d <= menor:
            melhor, menor = p["id"], d
    return melhor


# ---------------------------------------------------------------- escrever
# B1.9: caracteres de controle nao valem em XML 1.0 (o Google Earth recusa o arquivo)
_INVALIDO_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _esc(texto):
    return html.escape(_INVALIDO_XML.sub("", str(texto or "")), quote=True)


def montar_kml(titulo, itens, tracados):
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<kml xmlns="http://www.opengis.net/kml/2.2">', "<Document>",
              "<name>%s</name>" % _esc(titulo),
              "<description>Exportado do WaspFiber</description>"]
    for tipo in TIPOS:
        linhas.append('<Style id="wasp-%s"><IconStyle><color>%s</color><scale>1.1</scale>'
                      '<Icon><href>http://maps.google.com/mapfiles/kml/paddle/wht-blank.png</href></Icon>'
                      '</IconStyle><LabelStyle><scale>0.8</scale></LabelStyle></Style>'
                      % (tipo.lower(), _para_kml(COR_TIPO[tipo])))
    por_tipo = {}
    for it in itens:
        if it.get("lat") is None or it.get("lon") is None:
            continue
        tipo = it.get("tipo") if it.get("tipo") in TIPOS else ""
        por_tipo.setdefault(tipo, []).append(it)
    for tipo in list(TIPOS) + [""]:
        lista = por_tipo.get(tipo)
        if not lista:
            continue
        linhas.append("<Folder><name>%s</name>" % _esc(ROTULO.get(tipo, "Outros")))
        for it in sorted(lista, key=lambda i: str(i.get("nome") or "").lower()):
            no_poste = [n for n in it.get("no_poste") or [] if n]
            desc = "\n".join(x for x in (
                it.get("endereco"),
                "No poste: %s" % it["poste"] if it.get("poste") else "",
                "Equipamentos no poste: %s" % ", ".join(no_poste) if no_poste else "",
                it.get("obs")) if x)
            dados = ""
            if it.get("endereco"):
                dados += '<Data name="wasp_endereco"><value>%s</value></Data>' % _esc(it.get("endereco"))
            if it.get("poste"):
                dados += '<Data name="wasp_poste"><value>%s</value></Data>' % _esc(it["poste"])
            if no_poste:
                dados += '<Data name="wasp_equipamentos"><value>%s</value></Data>' % _esc(" | ".join(no_poste))
            linhas.append(
                "<Placemark><name>%s</name>%s%s<ExtendedData><Data name=\"wasp_tipo\"><value>%s</value></Data>"
                "%s</ExtendedData><Point><coordinates>%.7f,%.7f,0</coordinates></Point></Placemark>" % (
                    _esc(it.get("nome")),
                    "<description>%s</description>" % _esc(desc) if desc else "",
                    '<styleUrl>#wasp-%s</styleUrl>' % tipo.lower() if tipo else "",
                    _esc(tipo), dados,
                    float(it["lon"]), float(it["lat"])))
        linhas.append("</Folder>")
    if tracados:
        pastas = {}
        for tr in tracados:
            pastas.setdefault(tr.get("pasta") or "", []).append(tr)
        linhas.append("<Folder><name>Traçados</name>")
        for pasta, lista in pastas.items():
            if pasta:
                linhas.append("<Folder><name>%s</name>" % _esc(pasta))
            for tr in lista:
                coords = " ".join("%.7f,%.7f,0" % (lo, la) for la, lo in tr.get("pontos") or [])
                linhas.append(
                    "<Placemark><name>%s</name>%s<Style><LineStyle><color>%s</color><width>3</width></LineStyle>"
                    "</Style><LineString><tessellate>1</tessellate><coordinates>%s</coordinates></LineString>"
                    "</Placemark>" % (_esc(tr.get("nome")),
                                      "<description>%s</description>" % _esc(tr.get("obs")) if tr.get("obs") else "",
                                      _para_kml(tr.get("cor") or COR_TRACADO), coords))
            if pasta:
                linhas.append("</Folder>")
        linhas.append("</Folder>")
    linhas += ["</Document>", "</kml>", ""]
    return "\n".join(linhas).encode("utf-8")


def escrever(caminho, titulo, itens, tracados):
    dados = montar_kml(titulo, itens, tracados)
    if caminho.lower().endswith(".kmz"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("doc.kml", dados)
        dados = buf.getvalue()
    with open(caminho, "wb") as fp:
        fp.write(dados)
    return len(dados)
