# -*- coding: utf-8 -*-
"""Atualizacao automatica do programa de PC (B0.84).

1. consultar(): pergunta ao servidor (GET /api/versao) se ha .exe mais novo;
2. baixar(): baixa pra %LOCALAPPDATA%\\WaspFiber\\atualizacao (retoma se cair)
   e confere tamanho + SHA-256;
3. trocar_e_reabrir(): o .exe aberto nao pode ser sobrescrito enquanto roda,
   entao um .bat pequeno espera o programa fechar, poe o novo no lugar e
   abre ele. O programa fecha logo depois de chamar isso.

So biblioteca padrao.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

TEMPO_LIMITE = 15


class ErroAtualizacao(Exception):
    pass


def numero_versao(texto):
    """'B0.84' -> (0, 84). Sem numero -> (0, 0)."""
    m = re.search(r"(\d+)\.(\d+)", str(texto or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def e_mais_nova(remota, local):
    return numero_versao(remota) > numero_versao(local)


def pode_se_trocar():
    """So o .exe (PyInstaller) se troca sozinho; rodando pelo .py, nao."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def ambiente_limpo():
    """Variaveis pro programa que vai abrir depois: sem as do PyInstaller deste
    processo (senao o novo usa a pasta temporaria _MEI deste, que some quando
    este fecha - foi o bug da troca de tema da B0.82)."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        for chave in list(env):
            if chave.startswith("_PYI_") or chave == "_MEIPASS2":
                env.pop(chave, None)
    return env


# ---------------------------------------------------------------- consultar
def consultar(url_servidor, versao_atual, plataforma="desktop"):
    """Info da versao nova ({versao, arquivo, tamanho, sha256, notas, url}) ou
    None se ja esta na mais nova. Levanta ErroAtualizacao sem conexao."""
    try:
        with urllib.request.urlopen(url_servidor.rstrip("/") + "/api/versao",
                                    timeout=TEMPO_LIMITE) as resp:
            dados = json.loads(resp.read().decode("utf-8") or "{}")
    except (urllib.error.URLError, OSError, ValueError) as erro:
        raise ErroAtualizacao("Não consegui falar com o servidor (%s)."
                              % getattr(erro, "reason", erro))
    info = dados.get(plataforma) if isinstance(dados, dict) else None
    if not isinstance(info, dict) or not info.get("url") or not info.get("sha256"):
        return None
    return info if e_mais_nova(info.get("versao"), versao_atual) else None


# ---------------------------------------------------------------- baixar
def pasta_atualizacao():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber", "atualizacao")
    os.makedirs(pasta, exist_ok=True)
    return pasta


def _sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as arq:
        for bloco in iter(lambda: arq.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def baixar(url_servidor, info, progresso=None, cancelado=None, pasta=None):
    """Baixa o arquivo da versao nova. progresso(baixado, total) e chamado da
    thread do download; cancelado() True interrompe. Devolve o caminho."""
    pasta = pasta or pasta_atualizacao()
    nome = os.path.basename(info["arquivo"])
    final = os.path.join(pasta, nome)
    total = int(info.get("tamanho") or 0)
    if os.path.isfile(final) and _sha256(final) == info["sha256"]:
        return final                                   # ja tinha baixado
    parcial = final + ".parcial"
    inicio = os.path.getsize(parcial) if os.path.isfile(parcial) else 0
    if total and inicio >= total:
        os.remove(parcial)
        inicio = 0
    cab = {"Range": "bytes=%d-" % inicio} if inicio else {}
    pedido = urllib.request.Request(url_servidor.rstrip("/") + info["url"], headers=cab)
    try:
        with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resp:
            if inicio and resp.status != 206:          # servidor nao retomou: do zero
                inicio = 0
            baixado = inicio
            with open(parcial, "ab" if inicio else "wb") as arq:
                while True:
                    if cancelado and cancelado():
                        raise ErroAtualizacao("Download cancelado.")
                    bloco = resp.read(256 * 1024)
                    if not bloco:
                        break
                    arq.write(bloco)
                    baixado += len(bloco)
                    if progresso:
                        progresso(baixado, total)
    except (urllib.error.URLError, OSError) as erro:
        raise ErroAtualizacao("O download parou (%s). Tente de novo: ele continua de onde "
                              "parou." % getattr(erro, "reason", erro))
    if total and os.path.getsize(parcial) != total:
        raise ErroAtualizacao("O arquivo veio incompleto. Tente de novo.")
    if _sha256(parcial) != info["sha256"]:
        os.remove(parcial)
        raise ErroAtualizacao("O arquivo baixado não confere (SHA-256). Tente de novo.")
    os.replace(parcial, final)
    return final


# ---------------------------------------------------------------- trocar
def destino_da_troca(exe_atual, nome_novo):
    """Onde o .exe novo vai ficar. Se o atual tem a versao no nome
    (WaspFiber-B0.83.exe), o novo fica com o nome da versao nova ao lado e o
    antigo e apagado; senao (WaspFiber.exe), substitui no mesmo lugar e os
    atalhos continuam funcionando."""
    pasta, nome = os.path.split(os.path.abspath(exe_atual))
    if re.fullmatch(r"WaspFiber-B\d+\.\d+\.exe", nome, re.IGNORECASE) \
            and re.fullmatch(r"WaspFiber-B\d+\.\d+\.exe", nome_novo, re.IGNORECASE):
        return os.path.join(pasta, nome_novo)
    return os.path.abspath(exe_atual)


def script_de_troca(novo, exe_atual, destino):
    """Texto do .bat: espera o programa fechar, troca e abre o novo.
    Enquanto o .exe roda, o Windows nao deixa abri-lo pra escrita (mas deixa
    renomear!), entao a espera e abrir pra acrescentar nada: so passa quando
    o programa (os 2 processos do PyInstaller) fechou de vez."""
    linhas = [
        "@echo off",
        "chcp 65001 >nul",
        "set N=0",
        ":fecha",
        '(>>"%s" (call )) 2>nul && goto fechou' % exe_atual,
        "set /a N+=1",
        "if %N% geq 90 goto desiste",
        "ping -n 2 127.0.0.1 >nul",
        "goto fecha",
        ":fechou",
        "set N=0",
        ":espera",
        'move /y "%s" "%s.velho" >nul 2>&1 && goto troca' % (exe_atual, exe_atual),
        "set /a N+=1",
        "if %N% geq 30 goto desiste",
        "ping -n 2 127.0.0.1 >nul",
        "goto espera",
        ":troca",
        'copy /y "%s" "%s" >nul || (move /y "%s.velho" "%s" >nul & goto desiste)'
        % (novo, destino, exe_atual, exe_atual),
        'del /f /q "%s.velho" >nul 2>&1' % exe_atual,
        'del /f /q "%s" >nul 2>&1' % novo,
        'start "" "%s"' % destino,
        'del /f /q "%~f0" >nul 2>&1 & exit /b 0',
        ":desiste",
        'start "" "%s"' % exe_atual,
        "exit /b 1",
    ]
    return "\r\n".join(linhas) + "\r\n"


def trocar_e_reabrir(novo, exe_atual=None):
    """Deixa o .bat rodando em segundo plano. Quem chama fecha o programa logo
    depois. Devolve o caminho final do .exe novo."""
    exe_atual = os.path.abspath(exe_atual or sys.executable)
    destino = destino_da_troca(exe_atual, os.path.basename(novo))
    bat = os.path.join(os.path.dirname(novo), "trocar-versao.bat")
    with open(bat, "w", encoding="utf-8", newline="") as fp:
        fp.write(script_de_troca(novo, exe_atual, destino))
    # console escondido (sem console nenhum, comandos do cmd podem travar)
    sem_janela = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen(["cmd.exe", "/c", bat], env=ambiente_limpo(), close_fds=True,
                     creationflags=sem_janela, cwd=os.path.dirname(exe_atual))
    return destino
