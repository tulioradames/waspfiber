"""Gera os temas Mapsforge do WaspFiber (claro e escuro) em android/app/src/main/assets/mapa/.
Uso: python -I gerar_tema_mapa.py <repo>"""
import os, sys

repo = sys.argv[1]
saida = os.path.join(repo, "android", "app", "src", "main", "assets", "mapa")
os.makedirs(saida, exist_ok=True)

PALETAS = {
    # M0.21: papel da Prancheta (#EFECE6) com traco nanquim
    "claro": dict(fundo="#E9E5DC", terreno="#E3DED4", verde="#D5DDC8", agua="#B9CCD8",
                  rio="#9DB6C8", predio="#DCD6CA", predio_borda="#C8C0B2",
                  borda="#A49C8E", via_grande="#FFFFFF", via_grande_borda="#857D70",
                  via="#FFFFFF", via_menor="#F8F6F1", caminho="#C4BDB1", trilho="#9C958A",
                  texto="#8A8478", texto_halo="#E9E5DC", lugar="#6E685E", lugar_halo="#E9E5DC",
                  bairro="#A19B90", fronteira="#9C7FA8", fronteira_pais="#7E5E8C"),
    "escuro": dict(fundo="#0E1116", terreno="#11151B", verde="#13201A", agua="#0F2131",
                   rio="#163049", predio="#1A1F27", predio_borda="#222934",
                   borda="#07090C", via_grande="#4A5464", via_grande_borda="#07090C",
                   via="#353E4C", via_menor="#272F3A", caminho="#2A313C", trilho="#3A4250",
                   texto="#646D7A", texto_halo="#0E1116", lugar="#7F8896", lugar_halo="#0E1116",
                   bairro="#535B67", fronteira="#5C4F6E", fronteira_pais="#76658C"),
}

MOLDE = """<?xml version="1.0" encoding="UTF-8"?>
<!-- WaspFiber: mapa de ruas limpo pro trabalho de campo (gerado por gerar_tema_mapa.py).
     Sem icones de pontos de interesse; vias neutras; so nomes de ruas e bairros.
     M0.40 (despoluir): sem manchas de terreno, predios so no zoom 19+, sem caminhos de pedestre,
     nomes de rua repetidos menos, sem nome de rio/acude, cidade so de longe.
     M1.8 (discreto): nomes em tons proximos ao do mapa, sem negrito, menores e com
     contorno fino - o destaque fica para a rede (pinos, cabos e tracados). -->
<rendertheme xmlns="http://mapsforge.org/renderTheme" version="5"
    map-background="{fundo}" map-background-outside="{fundo}">

    <rule e="way" k="natural" v="issea|sea"><area fill="{agua}" /></rule>
    <rule e="way" k="natural" v="nosea"><area fill="{fundo}" stroke="{fundo}" stroke-width="1.0" /></rule>
    <rule e="way" k="natural" v="land"><area fill="{fundo}" /></rule>

    <!-- M0.40: sem manchas de uso do solo (residencial/comercial/gramado/quadra):
         so os parques e matas grandes ficam verdes -->
    <rule e="way" k="landuse|leisure|natural" v="park|forest|wood|nature_reserve|golf_course|cemetery">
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

    <!-- M1.9: fronteiras de estado (admin_level 4) e pais (2), tracejadas.
         Municipio (8) nao esta no nordeste.map (o gerador nao guarda). -->
    <rule e="way" k="boundary" v="administrative">
        <rule e="way" k="admin_level" v="4">
            <line stroke="{fronteira}" stroke-width="1.1" stroke-dasharray="12,5" stroke-linecap="butt" />
        </rule>
        <rule e="way" k="admin_level" v="2">
            <line stroke="{fronteira_pais}" stroke-width="1.6" stroke-dasharray="16,6" stroke-linecap="butt" />
        </rule>
    </rule>

    <!-- M0.40: predios so no zoom maximo e sem contorno -->
    <rule e="way" k="building" v="*" zoom-min="19">
        <area fill="{predio}" />
    </rule>

    <!-- vias: contorno primeiro, miolo depois -->
    <rule e="way" k="area" v="~|no|false">
        <!-- M0.40: sem caminhos de pedestre / trilhas (poluiam pracas e quarteiroes) -->
        <rule e="way" k="highway" v="service|living_street" zoom-min="17">
            <line stroke="{borda}" stroke-width="1.0" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="unclassified|residential|road" zoom-min="14">
            <line stroke="{borda}" stroke-width="1.45" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="tertiary|tertiary_link|secondary|secondary_link|primary|primary_link" zoom-min="10">
            <line stroke="{via_grande_borda}" stroke-width="2.0" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="motorway|motorway_link|trunk|trunk_link">
            <line stroke="{via_grande_borda}" stroke-width="2.6" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="service|living_street" zoom-min="17">
            <line stroke="{via_menor}" stroke-width="0.6" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="unclassified|residential|road" zoom-min="14">
            <line stroke="{via}" stroke-width="1.0" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="tertiary|tertiary_link|secondary|secondary_link|primary|primary_link" zoom-min="10">
            <line stroke="{via_grande}" stroke-width="1.5" stroke-linecap="round" />
        </rule>
        <rule e="way" k="highway" v="motorway|motorway_link|trunk|trunk_link">
            <line stroke="{via_grande}" stroke-width="2.0" stroke-linecap="round" />
        </rule>
    </rule>
    <rule e="way" k="railway" v="rail|tram|light_rail|subway|narrow_gauge" zoom-min="12">
        <line stroke="{trilho}" stroke-width="0.4" stroke-dasharray="8,4" stroke-linecap="butt" />
    </rule>

    <!-- nomes (M1.8: discretos) -->
    <rule e="way" k="highway" v="motorway|trunk|primary|secondary" zoom-min="14">
        <pathText k="name" font-size="9.5" fill="{texto}" stroke="{texto_halo}" stroke-width="1.6" priority="-5" repeat-gap="800" />
    </rule>
    <rule e="way" k="highway" v="tertiary|unclassified|residential|road|living_street" zoom-min="16">
        <pathText k="name" font-size="8.5" fill="{texto}" stroke="{texto_halo}" stroke-width="1.5" priority="-7" repeat-gap="900" />
    </rule>
    <!-- M0.40: nome da cidade so de longe (de perto ele caia no meio das ruas) -->
    <rule e="node" k="place" v="city" zoom-max="12">
        <caption k="name" font-size="12" fill="{lugar}" stroke="{lugar_halo}" stroke-width="1.8" priority="100" />
    </rule>
    <rule e="node" k="place" v="town" zoom-min="9" zoom-max="13">
        <caption k="name" font-size="11" fill="{lugar}" stroke="{lugar_halo}" stroke-width="1.8" priority="80" />
    </rule>
    <rule e="node" k="place" v="village|suburb" zoom-min="13">
        <caption k="name" font-size="10" fill="{lugar}" stroke="{lugar_halo}" stroke-width="1.6" priority="40" />
    </rule>
    <rule e="node" k="place" v="neighbourhood|hamlet|quarter" zoom-min="15">
        <caption k="name" font-size="9" fill="{bairro}" stroke="{texto_halo}" stroke-width="1.5" priority="20" />
    </rule>
</rendertheme>
"""

for nome, pal in PALETAS.items():
    cam = os.path.join(saida, "waspfiber_%s.xml" % nome)
    with open(cam, "w", encoding="utf-8", newline="\n") as f:
        f.write(MOLDE.format(**pal))
    print("ok", cam)
