"""Icones do app Android = os mesmos da versao web (Lucide + os desenhados no WaspFiber).

Le o pacote lucide-static que o web/montar.py usa (mesmo arquivo, mesmo SHA-512),
converte cada SVG em caminhos (rect/circle/line... viram "path") e escreve
app/src/main/java/com/waspfiber/app/IconesWasp.kt com um ImageVector por icone,
no mesmo traco da web: 24x24, linha 2, pontas e juncoes arredondadas.

    python android/gerar_icones.py
"""
import io
import os
import re
import sys
import tarfile
import xml.etree.ElementTree as ET

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "web"))
import montar  # noqa: E402

DESTINO = os.path.join(AQUI, "app", "src", "main", "java", "com", "waspfiber", "app", "IconesWasp.kt")
# os da web e mais os que so o app usa
EXTRAS = """ellipsis-vertical map-pin-off share-2 camera sun moon navigation cloud-upload
circle-dashed utility-pole wifi-off image-down signal""".split()


# tipo do local -> icone do pino (igual a ICONE_LOCAL em web/js/mapa.mjs)
PINOS = {"pop": "server", "ceo": "caixa-emenda", "cto": "router", "reserva": "circle-dashed",
         "falha": "zap", "poste": "utility-pole"}


def numero(v):
    return float(v) if v not in (None, "") else 0.0


def fmt(x):
    s = ("%.3f" % x).rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def caminho_de(el):
    """d de um elemento SVG basico (o Lucide usa path, rect, circle, ellipse, line, polyline, polygon)."""
    tag = el.tag.split("}")[-1]
    a = el.attrib
    if tag == "path":
        return a["d"]
    if tag == "line":
        return "M%s %sL%s %s" % tuple(fmt(numero(a.get(k))) for k in ("x1", "y1", "x2", "y2"))
    if tag in ("polyline", "polygon"):
        pts = re.findall(r"-?[\d.]+", a["points"])
        pares = [(pts[i], pts[i + 1]) for i in range(0, len(pts), 2)]
        d = "M%s %s" % pares[0] + "".join("L%s %s" % p for p in pares[1:])
        return d + ("Z" if tag == "polygon" else "")
    if tag in ("circle", "ellipse"):
        cx, cy = numero(a.get("cx")), numero(a.get("cy"))
        rx = numero(a.get("r") if tag == "circle" else a.get("rx"))
        ry = numero(a.get("r") if tag == "circle" else a.get("ry"))
        return ("M%s %sa%s %s 0 1 0 %s 0a%s %s 0 1 0 %s 0Z"
                % (fmt(cx - rx), fmt(cy), fmt(rx), fmt(ry), fmt(2 * rx), fmt(rx), fmt(ry), fmt(-2 * rx)))
    if tag == "rect":
        x, y, w, h = (numero(a.get(k)) for k in ("x", "y", "width", "height"))
        rx = a.get("rx")
        ry = a.get("ry")
        rx = numero(rx if rx is not None else ry)
        ry = numero(ry if ry is not None else rx)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if not rx and not ry:
            return "M%s %sh%sv%sh%sZ" % (fmt(x), fmt(y), fmt(w), fmt(h), fmt(-w))
        return ("M%s %sh%sa%s %s 0 0 1 %s %sv%sa%s %s 0 0 1 %s %sh%sa%s %s 0 0 1 %s %sv%sa%s %s 0 0 1 %s %sZ"
                % (fmt(x + rx), fmt(y), fmt(w - 2 * rx),
                   fmt(rx), fmt(ry), fmt(rx), fmt(ry), fmt(h - 2 * ry),
                   fmt(rx), fmt(ry), fmt(-rx), fmt(ry), fmt(-(w - 2 * rx)),
                   fmt(rx), fmt(ry), fmt(-rx), fmt(-ry), fmt(-(h - 2 * ry)),
                   fmt(rx), fmt(ry), fmt(rx), fmt(-ry)))
    raise SystemExit("elemento SVG nao suportado: %s" % tag)


def caminhos_do_svg(texto):
    raiz = ET.fromstring(texto)
    return [caminho_de(el) for el in raiz.iter() if el is not raiz and el.tag.split("}")[-1] != "title"]


def nome_kotlin(nome):
    partes = nome.split("-")
    return partes[0] + "".join(p[:1].upper() + p[1:] for p in partes[1:])


def main():
    nomes = list(dict.fromkeys(montar.ICONES + EXTRAS))
    icones = {}
    with tarfile.open(fileobj=io.BytesIO(montar.pacote("lucide")), mode="r:gz") as tar:
        for nome in nomes:
            try:
                info = tar.getmember("package/icons/%s.svg" % nome)
            except KeyError:
                raise SystemExit("icone %s nao existe no lucide-static %s" % (nome, montar.LUCIDE))
            with tar.extractfile(info) as f:
                icones[nome] = caminhos_do_svg(f.read().decode("utf-8"))
    for nome, corpo in montar.ICONES_PROPRIOS.items():
        icones[nome] = caminhos_do_svg('<svg xmlns="http://www.w3.org/2000/svg">%s</svg>' % corpo)

    linhas = [
        "// GERADO por android/gerar_icones.py - nao editar a mao.",
        "// Os mesmos icones da versao web (Lucide %s, licenca ISC, e os desenhados no WaspFiber)." % montar.LUCIDE,
        "package com.waspfiber.app",
        "",
        "import androidx.compose.ui.graphics.Color",
        "import androidx.compose.ui.graphics.SolidColor",
        "import androidx.compose.ui.graphics.StrokeCap",
        "import androidx.compose.ui.graphics.StrokeJoin",
        "import androidx.compose.ui.graphics.vector.ImageVector",
        "import androidx.compose.ui.graphics.vector.addPathNodes",
        "import androidx.compose.ui.unit.dp",
        "",
        "/** traco como o da web: 24x24, linha 2, arredondado (o Icon() pinta com a cor do conteudo) */",
        "private fun icone(nome: String, vararg caminhos: String): ImageVector =",
        "    ImageVector.Builder(nome, 24.dp, 24.dp, 24f, 24f).apply {",
        "        for (d in caminhos) addPath(addPathNodes(d), fill = null, stroke = SolidColor(Color.Black),",
        "                                    strokeLineWidth = 2f, strokeLineCap = StrokeCap.Round,",
        "                                    strokeLineJoin = StrokeJoin.Round)",
        "    }.build()",
        "",
        "object IconesWasp {",
    ]
    for nome in sorted(icones):
        args = ", ".join('"%s"' % d.replace("\\", "\\\\").replace('"', '\\"') for d in icones[nome])
        linhas.append('    val %s: ImageVector by lazy { icone("%s", %s) }' % (nome_kotlin(nome), nome, args))
    linhas.append("}")
    with open(DESTINO, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linhas) + "\n")
    print("%d icones em %s" % (len(icones), DESTINO))

    # os icones dos pinos do mapa (drawables brancos, pintados por cima da cor do tipo):
    # os mesmos de ICONE_LOCAL em web/js/mapa.mjs
    pasta = os.path.join(AQUI, "app", "src", "main", "res", "drawable")
    for tipo, nome in PINOS.items():
        corpo = "".join(
            '\n    <path android:strokeColor="#FFFFFFFF" android:strokeWidth="2"'
            '\n        android:strokeLineCap="round" android:strokeLineJoin="round"'
            '\n        android:pathData="%s" />' % d for d in icones[nome])
        with open(os.path.join(pasta, "ic_local_%s.xml" % tipo), "w", encoding="utf-8", newline="\n") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n'
                    '<!-- GERADO por android/gerar_icones.py (icone "%s", o mesmo da web) -->\n'
                    '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
                    '    android:width="24dp" android:height="24dp"\n'
                    '    android:viewportWidth="24" android:viewportHeight="24">%s\n</vector>\n'
                    % (nome, corpo))
    print("%d pinos em %s" % (len(PINOS), pasta))


if __name__ == "__main__":
    main()
