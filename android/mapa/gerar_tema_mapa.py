"""Gera os temas Mapsforge do WaspFiber (claro e escuro) em android/app/src/main/assets/mapa/.
Uso: python -I gerar_tema_mapa.py <repo>"""
import os, sys

repo = sys.argv[1]
saida = os.path.join(repo, "android", "app", "src", "main", "assets", "mapa")
os.makedirs(saida, exist_ok=True)

PALETAS = {
    # M0.21: papel da Prancheta (#EFECE6) com traco nanquim
    "claro": dict(fundo="#EFECE6", terreno="#E9E5DD", verde="#DDE3D2", agua="#C3D3DD",
                  rio="#A8BFCF", predio="#E2DDD3", predio_borda="#CFC8BC",
                  borda="#BDB6A9", via_grande="#FBFAF7", via_grande_borda="#8C8579",
                  via="#FBFAF7", via_menor="#F6F4EF", caminho="#C4BDB1", trilho="#9C958A",
                  texto="#3A3833", texto_halo="#EFECE6", lugar="#141414", lugar_halo="#F6F4EF"),
    "escuro": dict(fundo="#0E1116", terreno="#11151B", verde="#13201A", agua="#0F2131",
                   rio="#163049", predio="#1A1F27", predio_borda="#222934",
                   borda="#07090C", via_grande="#4A5464", via_grande_borda="#07090C",
                   via="#353E4C", via_menor="#272F3A", caminho="#2A313C", trilho="#3A4250",
                   texto="#A9B2BF", texto_halo="#0E1116", lugar="#D5DBE3", lugar_halo="#0E1116"),
}

MOLDE = """<?xml version="1.0" encoding="UTF-8"?>
<!-- WaspFiber: mapa de ruas limpo pro trabalho de campo (gerado por gerar_tema_mapa.py).
     Sem icones de pontos de interesse; vias neutras; so nomes de ruas e lugares. -->
<rendertheme xmlns="http://mapsforge.org/renderTheme" version="5"
    map-background="{fundo}" map-background-outside="{fundo}">

    <rule e="way" k="natural" v="issea|sea"><area fill="{agua}" /></rule>
    <rule e="way" k="natural" v="nosea"><area fill="{fundo}" stroke="{fundo}" stroke-width="1.0" /></rule>
    <rule e="way" k="natural" v="land"><area fill="{fundo}" /></rule>

    <rule e="way" k="landuse" v="residential|commercial|retail|industrial|railway|garages|construction" zoom-min="12">
        <area fill="{terreno}" />
    </rule>
    <rule e="way" k="landuse|leisure|natural" v="park|garden|grass|forest|wood|meadow|recreation_ground|village_green|nature_reserve|pitch|golf_course|cemetery|scrub|heath|farmland|orchard">
        <area fill="{verde}" />
    </rule>
    <rule e="way" k="natural|landuse|waterway" v="water|reservoir|basin|riverbank|dock">
        <area fill="{agua}" />
    </rule>
    <rule e="way" k="waterway" v="river|canal" zoom-min="10">
        <line stroke="{rio}" stroke-width="1.4" stroke-linecap="round" />
    </rule>
    <rule e="way" k="waterway" v="stream|ditch|drain" zoom-min="14">
        <line stroke="{rio}" stroke-width="0.5" stroke-linecap="round" />
    </rule>

    <rule e="way" k="building" v="*" zoom-min="16">
        <area fill="{predio}" stroke="{predio_borda}" stroke-width="0.1" />
    </rule>

    <!-- vias: contorno primeiro, miolo depois -->
    <rule e="way" k="area" v="~|no|false">
        <rule e="way" k="highway" v="footway|path|steps|cycleway|track|bridleway|pedestrian" zoom-min="15">
            <line stroke="{caminho}" stroke-width="0.35" stroke-dasharray="6,3" stroke-linecap="butt" />
        </rule>
        <rule e="way" k="highway" v="service|living_street|unclassified|residential|road" zoom-min="14">
            <line stroke="{borda}" stroke-width="1.05" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="tertiary|tertiary_link|secondary|secondary_link|primary|primary_link" zoom-min="10">
            <line stroke="{via_grande_borda}" stroke-width="1.5" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="motorway|motorway_link|trunk|trunk_link">
            <line stroke="{via_grande_borda}" stroke-width="2.0" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="service|living_street" zoom-min="15">
            <line stroke="{via_menor}" stroke-width="0.6" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="unclassified|residential|road" zoom-min="14">
            <line stroke="{via}" stroke-width="0.8" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="tertiary|tertiary_link|secondary|secondary_link|primary|primary_link" zoom-min="10">
            <line stroke="{via_grande}" stroke-width="1.2" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="motorway|motorway_link|trunk|trunk_link">
            <line stroke="{via_grande}" stroke-width="1.6" stroke-linecap="round" />
        </rule>
    </rule>
    <rule e="way" k="railway" v="rail|tram|light_rail|subway|narrow_gauge" zoom-min="12">
        <line stroke="{trilho}" stroke-width="0.4" stroke-dasharray="8,4" stroke-linecap="butt" />
    </rule>

    <!-- nomes -->
    <rule e="way" k="highway" v="motorway|trunk|primary|secondary" zoom-min="13">
        <pathText k="name" font-size="11" font-style="bold" fill="{texto}" stroke="{texto_halo}" stroke-width="2.5" priority="-5" />
    </rule>
    <rule e="way" k="highway" v="tertiary|unclassified|residential|road|living_street" zoom-min="15">
        <pathText k="name" font-size="10" fill="{texto}" stroke="{texto_halo}" stroke-width="2.5" priority="-7" />
    </rule>
    <rule e="way" k="natural|waterway|landuse" v="water|river|reservoir|riverbank" zoom-min="14">
        <caption k="name" font-size="10" font-style="italic" fill="{rio}" stroke="{texto_halo}" stroke-width="2" priority="-20" />
    </rule>
    <rule e="node" k="place" v="city">
        <caption k="name" font-size="17" font-style="bold" fill="{lugar}" stroke="{lugar_halo}" stroke-width="3" priority="100" />
    </rule>
    <rule e="node" k="place" v="town" zoom-min="9">
        <caption k="name" font-size="14" font-style="bold" fill="{lugar}" stroke="{lugar_halo}" stroke-width="3" priority="80" />
    </rule>
    <rule e="node" k="place" v="village|suburb" zoom-min="12">
        <caption k="name" font-size="13" fill="{lugar}" stroke="{lugar_halo}" stroke-width="3" priority="40" />
    </rule>
    <rule e="node" k="place" v="neighbourhood|hamlet|quarter" zoom-min="14">
        <caption k="name" font-size="11" fill="{texto}" stroke="{texto_halo}" stroke-width="2.5" priority="20" />
    </rule>
</rendertheme>
"""

for nome, pal in PALETAS.items():
    cam = os.path.join(saida, "waspfiber_%s.xml" % nome)
    with open(cam, "w", encoding="utf-8", newline="\n") as f:
        f.write(MOLDE.format(**pal))
    print("ok", cam)
