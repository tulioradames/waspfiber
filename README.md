# WaspFiber

<p align="center"><img src="docs/portfolio-banner.svg" alt="WaspFiber — Documentação de redes ópticas" width="100%"></p>

[![Windows B1.10](https://img.shields.io/badge/Windows-B1.10-0f766e)](https://github.com/tulioradames/waspfiber/releases/tag/v1.10)
[![Android M1.7](https://img.shields.io/badge/Android-M1.7-0f766e)](https://github.com/tulioradames/waspfiber/releases/tag/android-m1.7)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Kotlin](https://img.shields.io/badge/Kotlin-7F52FF?logo=kotlin&logoColor=white)
![FTTx](https://img.shields.io/badge/Redes-FTTx-0f766e)

## Visão geral

Ferramenta de engenharia e documentação de redes ópticas FTTx, com representação visual de equipamentos, rastreamento de fibras, estimativa de perdas ópticas e integração entre aplicativo desktop, servidor e Android.

| Desafio operacional | Solução implementada |
| --- | --- |
| Documentação de fusões | Diagramas de cabos, fibras, DIOs, CTOs e splitters |
| Rastreabilidade | Caminho da fibra, perdas em dB e potência estimada |
| Capacidade da rede | Identificação de portas livres e pendências |
| Trabalho em campo | Mapas, GPS e aplicativo Android |
| Colaboração | Servidor central, histórico e sincronização |

## Demonstração

![Interface do WaspFiber](docs/tela.png)

## Arquitetura em alto nível

```mermaid
flowchart LR
    A[Desktop Python / Tkinter] <--> B[Servidor WaspFiber]
    C[Android / Kotlin] <--> B
    B --> D[Diagramas e histórico]
    A --> E[Relatórios PDF, SVG e CSV]
```

**Competências demonstradas:** desenvolvimento desktop e mobile, modelagem de topologia óptica, geolocalização, integração cliente-servidor, exportação de relatórios e testes automatizados.

**Explore:** [Manual e histórico](LEIA-ME.txt) · [Servidor](servidor/) · [Aplicativo Android](android/) · [Testes do modelo](teste_core.py)

## Documentação técnica

Diagramas de fusão e fibra óptica (FTTX) para Windows: um único `.exe`, sem instalação.

## O que faz

- Cadastra **cabos** (fibras e tubos no código de cores ABNT NBR 14721), **DIOs** (traseira de fusão e frente de conector), **CTO/acomodadores** com splitters PLC e **OLT / switch / RB** com placas e grupamentos.
- Desenha cada equipamento como ele é: DIO e OLT em pé, com as portas alinhadas às fibras do cabo.
- Tipos de porta **SC/LC** e **APC/UPC** (APC verde, UPC azul); portas **duplex** (sempre LC).
- Fusão por clique, ou **várias de uma vez** (clique na primeira, Shift+clique na última, clique no destino).
- **Rastreio** do caminho da fibra com perda em dB e potência estimada em cada ponta.
- **Pendências** (splitter sem entrada, duplex pela metade, nomes repetidos) e **capacidade** (portas livres).
- **Tudo no servidor**: login por empresa; cidades e diagramas (POPs, caixas de emenda e CTOs) ficam no Servidor WaspFiber (`servidor/`), com histórico de versões, aviso quando duas pessoas salvam o mesmo diagrama e envio automático do que foi salvo sem conexão.
- **No Android**, o técnico usa o GPS para cadastrar equipamentos, vê POPs, CEOs e CTOs e edita traçados sobre ruas ou imagens de satélite do Google Maps. Se o Google Maps não carregar, o aplicativo volta ao mapa anterior. Para trabalhar sem internet, baixe o mapa de ruas da região antes de sair. [Configuração dos mapas no Android](android/MAPAS.md).
- **No Windows**, o mapa de ruas e satélite continua disponível dentro do programa. Cole uma coordenada ou um link do Google Maps para localizar um equipamento ou abra o ponto no Google Maps ou no Google Earth.
- Paleta de comandos (**Ctrl+K**), desfazer/refazer, recuperação automática.
- Exporta diagrama em PDF/SVG/PS, relatório PDF completo e CSV para o Excel.

## Como rodar

Só precisa do Python 3.8+ com tkinter (já vem no Windows). Nenhuma dependência externa.

```
python waspfiber.py
```

Autoteste (sem abrir janela): `python waspfiber.py --autoteste`

## Gerar o executável

No Windows, rode `build_windows.bat` (usa PyInstaller) — o resultado sai em `dist\WaspFiber.exe`.

## Testes

```
python teste_core.py          # modelo, rastreio, busca, exportações
xvfb-run -a python teste_gui.py   # interface (Linux) ou: python teste_gui.py
```

## Confirmação de e-mail no "Criar conta" (servidor B1.9)

Com o e-mail configurado, quem cria a conta com o e-mail do domínio da empresa
recebe um link. Ao abrir o link e tocar em **Confirmar**, a conta fica ativa na
hora (como técnico), sem aprovação do gestor. Sem o e-mail configurado, o pedido
fica para o gestor aprovar no programa.

Tirar o acesso de alguém (sai na hora de todos os aparelhos):

```
python3 waspfiber_servidor.py desativar-usuario EMPRESA email@empresa.com.br
python3 waspfiber_servidor.py ativar-usuario EMPRESA email@empresa.com.br
```

No servidor, crie `~/waspfiber-email.json` (fora da pasta de dados, para o
backup não levar a senha) e deixe só o seu usuário ler (`chmod 600`):

```json
{"host": "smtp.gmail.com", "porta": 587, "seguranca": "starttls",
 "usuario": "waspfiber@empresa.com.br", "senha": "senha-de-app",
 "remetente": "WaspFiber <waspfiber@empresa.com.br>",
 "url_publica": "https://servidor.exemplo.ts.net"}
```

`seguranca`: `starttls` (porta 587), `ssl` (465) ou `nenhuma` (25).
`url_publica` é o endereço que aparece no link do e-mail.

```
python3 waspfiber_servidor.py testar-email voce@empresa.com.br   # confere o envio
systemctl --user restart waspfiber
```

## Arquivos

| Arquivo | O que é |
|---|---|
| `waspfiber.py` | modelo, desenho, exportações e janela |
| `waspfiber_ui.py` | botões, menus, cartões, paleta |
| `waspfiber_icones.py` | ícones (Lucide, licença ISC) e logo embutidos |
| `waspfiber.ico` | ícone do executável |
| `LEIA-ME.txt` | manual de uso e histórico de versões |

Versões atuais do WaspFiber — **B1.10** (Windows), **M1.7** (Android) e **B1.9** (servidor).

---

[Portfólio profissional — Túlio Radamés](https://github.com/tulioradames)
