"""Gera android/app/src/main/assets/municipios.json (lista do app) a partir de
servidor/municipios.json: {"PB": [["Campina Grande", sul, oeste, norte, leste], ...]}.
O app usa pra criar cidade (estado -> cidade) e ir com o mapa ate ela, ate sem internet.
Rodar da raiz do repositorio:  python android/mapa/municipios_app.py
"""
import json
import os
import unicodedata

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def chave(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def main():
    with open(os.path.join(RAIZ, "servidor", "municipios.json"), encoding="utf-8") as f:
        dados = json.load(f)["municipios"]
    saida = {}
    # so os estados que a Zaaz atende (igual ao ESTADOS_ATENDIDOS do servidor)
    for uf in ("BA", "CE", "PB", "PE", "RN"):
        lista = sorted(dados[uf].values(), key=lambda m: chave(m["nome"]))
        saida[uf] = [[m["nome"]] + [round(v, 4) for v in m["bbox"]] for m in lista]
    pasta = os.path.join(RAIZ, "android", "app", "src", "main", "assets")
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, "municipios.json"), "w", encoding="utf-8", newline="") as f:
        json.dump(saida, f, ensure_ascii=False, separators=(",", ":"))
    print(sum(len(v) for v in saida.values()), "municipios")


if __name__ == "__main__":
    main()
