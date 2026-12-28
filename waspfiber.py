# -*- coding: utf-8 -*-
"""
WaspFiber - diagramas de fusao e fibra optica (FTTX)
====================================================
Programa desktop para documentar fusoes de rede FTTX: cadastre DIOs,
Acomodadores (com splitters), OLTs (com placas) e Switches/RBs (com
grupamentos), conecte porta a porta com dois cliques no diagrama e exporte
o diagrama, o relatorio porta a porta e a lista de pendencias.

NAO precisa instalar nada: usa apenas a biblioteca padrao do Python
(tkinter). O diagrama e desenhado no proprio Canvas do tkinter e as
exportacoes (PDF, SVG, PS, CSV) sao escritas direto pelo programa.

Como rodar:      python waspfiber.py
Autoteste:       python waspfiber.py --autoteste
"""

import json
import os
import re
import sys
import textwrap
import time
import unicodedata
from collections import namedtuple

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import waspfiber_ui as nix_ui   # icones, botoes, menus e cartoes da interface
import waspfiber_mapa as mapa   # localizacao do diagrama (B0.34)
import waspfiber_nuvem as nuvem   # servidor: login, cidades e diagramas (B0.39)
import waspfiber_atualizar as atualizar   # versao nova pelo servidor (B0.84)
import waspfiber_kml as kml     # importar / exportar KML e KMZ (B0.89)


# B1.13: modelo, desenho e exportacoes moram em waspfiber_nucleo (que tambem
# roda na versao web). Copia todos os nomes pra ca, inclusive os de "_", pra
# interface e os testes continuarem usando fttx.X como antes.
import waspfiber_nucleo as _nucleo
globals().update({_k: _v for _k, _v in vars(_nucleo).items()
                  if not _k.startswith("__") and not isinstance(_v, type(os))})


def aplicar_tema(nome):
    """Troca o tema ativo aqui e no nucleo (montar_cena le o TEMA de la)."""
    global TEMA
    TEMA = _nucleo.aplicar_tema(nome)
    return TEMA


FATOR_DPI = 1.0   # B0.55: 1.0 em 100%; 1.25 em 125%; 1.5 em 150%...


def area_de_trabalho(raiz):
    """B0.57: (x, y, largura, altura) da tela SEM a barra de tarefas. Antes a
    janela usava a tela inteira menos 90 px e, em telas de 900 px de altura, o
    rodape ficava escondido atras da barra de tarefas."""
    try:
        import ctypes
        import ctypes.wintypes as wt
        r = wt.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return 0, 0, raiz.winfo_screenwidth(), raiz.winfo_screenheight() - 48


def medir_escala_da_tela(raiz):
    """Le a escala do Windows (o Tk ja ajusta as fontes); os tamanhos fixos
    em pixels da interface passam por ppx() pra acompanhar."""
    global FATOR_DPI
    try:
        FATOR_DPI = max(1.0, float(raiz.tk.call("tk", "scaling")) / (96.0 / 72.0))
    except (tk.TclError, ValueError):
        FATOR_DPI = 1.0
    return FATOR_DPI


def ppx(n):
    """Pixels de projeto (em 100%) -> pixels da tela atual."""
    return int(round(n * FATOR_DPI))


def ligar_dpi_do_windows():
    """B0.55: sem isso o Windows estica a janela em 125-150% e tudo fica
    borrado. Tem que ser chamado antes de criar a janela."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass




# ============================================================================
#  PASTA DE CONFIGURACAO / RECUPERACAO AUTOMATICA
# ============================================================================

def pasta_do_programa():
    """Pasta onde o programa guarda o autosave (nao mistura com os arquivos
    do usuario). No Windows: %APPDATA%\\WaspFiber."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber")
    try:
        os.makedirs(pasta, exist_ok=True)
    except OSError:
        pasta = os.path.expanduser("~")
    return pasta


def pastas_antigas():
    """Onde as versoes anteriores (Nix, FTTX Diagramador) guardavam as coisas
    - so pra nao perder uma recuperacao pendente de quem ja usava."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.expanduser("~")
    return [os.path.join(base, "Nix"), os.path.join(base, "FTTX-Diagramador")]


# B1.9: uma instancia "principal" (a primeira aberta, com o mutex do Windows)
# usa recuperacao.json; as outras janelas abertas ao mesmo tempo usam
# recuperacao-<pid>.json, assim uma nunca apaga nem sobrescreve a da outra.
_ARQUIVO_AUTOSAVE = "recuperacao.json"
_MUTEX_INSTANCIA = None
_RE_AUTOSAVE_PID = re.compile(r"recuperacao-(\d+)\.json$")


def instancia_unica(nome="Local\\WaspFiber-Desktop-Instancia"):
    """Pega o mutex do Windows. True = esta e a unica aberta; False = ja havia
    outra (esta passa a gravar a recuperacao em recuperacao-<pid>.json)."""
    global _MUTEX_INSTANCIA, _ARQUIVO_AUTOSAVE
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        alca = kernel32.CreateMutexW(None, False, nome)
        ja_havia = ctypes.get_last_error() == 183          # ERROR_ALREADY_EXISTS
    except Exception:
        return True
    _MUTEX_INSTANCIA = alca            # fica aberto ate o processo acabar
    if ja_havia:
        _ARQUIVO_AUTOSAVE = "recuperacao-%d.json" % os.getpid()
    return not ja_havia


def liberar_instancia():
    """B1.9: solta o mutex (antes de reabrir o programa: tema, atualizacao)."""
    global _MUTEX_INSTANCIA
    if _MUTEX_INSTANCIA and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_MUTEX_INSTANCIA))
        except Exception:
            pass
    _MUTEX_INSTANCIA = None


def processo_vivo(pid):
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = ctypes.c_void_p
            alca = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
            if not alca:
                return ctypes.get_last_error() == 5       # acesso negado: existe
            try:
                codigo = ctypes.c_ulong()
                ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(alca), ctypes.byref(codigo))
                return bool(ok) and codigo.value == 259    # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(ctypes.c_void_p(alca))
        except Exception:
            return True                # na duvida, nao mexe no arquivo da outra
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def caminho_autosave():
    return os.path.join(pasta_do_programa(), _ARQUIVO_AUTOSAVE)


def caminhos_autosave_antigos():
    return [os.path.join(p, "recuperacao.json") for p in pastas_antigas()]


def autosaves_orfaos():
    """B1.9: recuperacao-<pid>.json de janelas que ja fecharam (ou cairam)."""
    pasta = pasta_do_programa()
    try:
        nomes = sorted(os.listdir(pasta))
    except OSError:
        return []
    saida = []
    principal = os.path.join(pasta, "recuperacao.json")
    if principal != caminho_autosave():
        # esta janela e "a segunda": a recuperacao.json so e orfa se quem a gravou morreu
        for c in (principal, principal + ".bak"):
            try:
                with open(c, encoding="utf-8") as fp:
                    pid = (json.load(fp).get("_autosave") or {}).get("pid")
            except Exception:
                continue
            if pid and not processo_vivo(int(pid)):
                saida.append(principal)
            break
    for nome in nomes:
        m = _RE_AUTOSAVE_PID.match(nome)
        caminho = os.path.join(pasta, nome)
        if m and caminho != caminho_autosave() and not processo_vivo(int(m.group(1))):
            saida.append(caminho)
    return saida


def tempo_duplo_clique_ms():
    """B1.11: o tempo de duplo clique do Windows (+ folga); 500 ms fora do Windows."""
    try:
        import ctypes
        return int(ctypes.windll.user32.GetDoubleClickTime()) + 30
    except Exception:
        return 500


def gravar_autosave(rede, caminho_original=None, documento=None):
    """Grava uma copia de seguranca a cada alteracao. Falha em silencio: e
    protecao, nao pode atrapalhar o trabalho.
    B1.9: grava inteiro ou nada (tmp + fsync + os.replace) e guarda a copia
    anterior em .bak - se a principal estragar, a leitura usa a .bak."""
    try:
        dados = rede.to_dict()
        dados["_autosave"] = {"quando": time.strftime("%d/%m/%Y %H:%M:%S"),
                              "arquivo": caminho_original or "", "documento": documento,
                              "pid": os.getpid()}
        caminho = caminho_autosave()
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False)
            fp.flush()
            os.fsync(fp.fileno())
        if os.path.exists(caminho):
            try:
                os.replace(caminho, caminho + ".bak")
            except OSError:
                pass        # .bak preso (antivirus): a principal nova vale mais que a copia
        os.replace(tmp, caminho)
        return True
    except Exception:
        return False


def _ler_um_autosave(caminho):
    with open(caminho, "r", encoding="utf-8") as fp:
        dados = json.load(fp)
    info = dados.pop("_autosave", {})
    rede = Rede.from_dict(dados)
    return rede, info


def ler_autosave(caminho=None):
    """Devolve (rede, info) do autosave, ou (None, None) se nao houver.
    Tambem olha a pasta da versao antiga (FTTX Diagramador), pra quem
    atualizou com trabalho pendente. B1.9: principal estragada -> .bak."""
    if caminho is None:
        caminho = caminho_autosave()
        for antigo in caminhos_autosave_antigos():
            if not os.path.exists(caminho) and not os.path.exists(caminho + ".bak") \
                    and os.path.exists(antigo):
                caminho = antigo
    for tentativa in (caminho, caminho + ".bak"):
        if not os.path.exists(tentativa):
            continue
        try:
            rede, info = _ler_um_autosave(tentativa)
        except Exception:
            continue                   # estragado: tenta a copia anterior
        if not rede.equipamentos:
            return None, None
        return rede, info
    return None, None


def apagar_autosave(caminho=None):
    """Apaga a recuperacao DESTA janela (nunca a de outra aberta junto)."""
    caminhos = [caminho] if caminho else [caminho_autosave()] + caminhos_autosave_antigos()
    for base in caminhos:
        for c in (base, base + ".bak", base + ".tmp"):
            try:
                if os.path.exists(c):
                    os.remove(c)
            except OSError:
                pass


# ============================================================================
#  B1.9: ERROS INESPERADOS -> %LOCALAPPDATA%\WaspFiber\erros.log
# ============================================================================

LIMITE_LOG_ERROS = 1024 * 1024
_ULTIMO_AVISO_ERRO = [0.0]
INTERVALO_AVISO_ERRO = 30.0


def caminho_log_erros():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") \
        or os.path.expanduser("~")
    pasta = os.path.join(base, "WaspFiber")
    os.makedirs(pasta, exist_ok=True)
    return os.path.join(pasta, "erros.log")


def registrar_erro(tipo, valor, tb, onde=""):
    """Escreve o traceback no erros.log (gira em ~1 MB). Nunca levanta."""
    import traceback
    try:
        caminho = caminho_log_erros()
        if os.path.exists(caminho) and os.path.getsize(caminho) > LIMITE_LOG_ERROS:
            os.replace(caminho, caminho + ".1")
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        with open(caminho, "a", encoding="utf-8") as fp:
            fp.write("==== %s  %s %s%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), APP_NOME,
                                                  VERSAO, (" (%s)" % onde) if onde else "", texto))
        return caminho
    except Exception:
        return None


def avisar_erro_inesperado(tipo, valor, tb, onde="", janela=None):
    """Registra e mostra um aviso curto (no maximo um a cada 30 s)."""
    caminho = registrar_erro(tipo, valor, tb, onde)
    agora = time.time()
    if agora - _ULTIMO_AVISO_ERRO[0] < INTERVALO_AVISO_ERRO:
        return
    _ULTIMO_AVISO_ERRO[0] = agora
    try:
        messagebox.showerror("Erro inesperado",
                             "Ocorreu um erro inesperado (%s). O seu trabalho continua aberto.\n\n"
                             "Os detalhes ficaram em erros.log:\n%s"
                             % (getattr(tipo, "__name__", "erro"), caminho or "(não gravado)"),
                             parent=janela)
    except Exception:
        pass


def instalar_avisos_de_erro(janela=None):
    """sys.excepthook e threading.excepthook gravam no erros.log; as threads
    so gravam (a janela nao pode ser tocada de fora da thread dela)."""
    import threading

    def ganchinho(tipo, valor, tb):
        if issubclass(tipo, KeyboardInterrupt):
            sys.__excepthook__(tipo, valor, tb)
            return
        avisar_erro_inesperado(tipo, valor, tb, "principal", janela)

    def ganchinho_thread(args):
        if args.exc_type is SystemExit:
            return
        registrar_erro(args.exc_type, args.exc_value, args.exc_traceback,
                       "thread %s" % getattr(args.thread, "name", "?"))

    sys.excepthook = ganchinho
    threading.excepthook = ganchinho_thread




# ============================================================================
#  INTERFACE: DIALOGOS
# ============================================================================

class DialogoBase(simpledialog.Dialog):
    """Base dos dialogos: botoes no tema (o simpledialog usa os botoes
    classicos, brancos no Windows), 'Cancelar' em portugues e a barra de
    titulo escura pedida ANTES da janela aparecer."""

    def protocol(self, nome=None, funcao=None):
        # o simpledialog chama isto logo antes de mostrar a janela: e a hora
        # certa de escurecer a barra de titulo (depois, o Windows ignora)
        if nome == "WM_DELETE_WINDOW":
            nix_ui.barra_de_titulo_escura(self)
        return super().protocol(nome, funcao)

    def _folga_do_corpo(self):
        """B0.55: o simpledialog encosta o conteudo na borda (padx=5) e, com a
        barra de titulo escura, o campo da direita ficava rente/cortado.
        Da 16 px de respiro dos lados."""
        for filho in self.pack_slaves():
            if filho.winfo_class() == "Frame":
                filho.pack_configure(padx=16, pady=(14, 6))
                break

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Cancelar", width=12,
                   command=self.cancel).pack(side="right", padx=4)
        ttk.Button(caixa, text="OK", width=12, style="Acento.TButton",
                   command=self.ok).pack(side="right", padx=4)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


class DialogEscolherLista(DialogoBase):
    """Escolher um item de uma lista (B0.48). resultado = valor escolhido."""

    def __init__(self, parent, titulo, pergunta, opcoes):
        self.pergunta, self.opcoes, self.resultado = pergunta, list(opcoes), None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text=self.pergunta, wraplength=ppx(420)).pack(anchor="w", pady=(0, 6))
        self.lista = tk.Listbox(master, width=56, height=min(14, max(4, len(self.opcoes))),
                                bg=TEMA["ui_campo"], fg=TEMA["ui_texto"], highlightthickness=0,
                                selectbackground=TEMA["ui_acento"], selectforeground=TEMA["ui_acento_texto"],
                                activestyle="none", borderwidth=0)
        for _, texto in self.opcoes:
            self.lista.insert(tk.END, texto)
        if self.opcoes:
            self.lista.selection_set(0)
        self.lista.pack(fill="both", expand=True)
        self.lista.bind("<Double-Button-1>", lambda e: self.ok())
        return self.lista

    def validate(self):
        return bool(self.lista.curselection())

    def apply(self):
        self.resultado = self.opcoes[self.lista.curselection()[0]][0]


class DialogRotaCabo(DialogoBase):
    """Tracar o cabo no mapa (B0.48): comeca num local, cada clique e um poste
    ou esquina e termina no outro local. resultado = (pontos, metros).
    B0.90: tambem altera um tracado pronto - arrastar um ponto move, clicar na
    linha poe um ponto no meio, botao direito num ponto tira. Sem origem e
    destino (tracado do KML) todos os pontos se mexem, inclusive as pontas."""

    def __init__(self, parent, origem, destino, inicial=None, titulo=None, cor=None, marcadores=None):
        self.origem, self.destino = origem, destino
        self.fixo = origem is not None and destino is not None
        ini = [tuple(p) for p in (inicial or [])]
        self.meio = (ini[1:-1] if len(ini) > 2 else []) if self.fixo else ini
        self.cor, self.outros = cor, list(marcadores or [])
        self._historico, self._movendo = [], False
        self.resultado = None
        super().__init__(parent, titulo or "Rota do cabo: %s → %s" % (origem["titulo"], destino["titulo"]))

    def body(self, master):
        if self.fixo:
            texto = ("Clique nos postes / esquinas por onde o cabo passa, na ordem, de %s até %s. "
                     % (self.origem["titulo"], self.destino["titulo"]))
        else:
            texto = "Clique fora da linha para continuar o traçado. "
        texto += ("Arraste um ponto para movê-lo, clique em cima da linha para pôr um ponto no meio "
                  "e clique com o botão direito num ponto para tirá-lo. "
                  "Arrastar o mapa move; a roda do mouse dá zoom.")
        ttk.Label(master, text=texto, wraplength=ppx(760)).pack(anchor="w", pady=(0, 6))
        self._icones = icones_do_mapa()
        if self.fixo:
            centro = (self.origem["lat"], self.origem["lon"])
        else:
            centro = tuple(self.meio[0]) if self.meio else None
        self.mapa = mapa.MapaWidget(master, TEMA, largura=ppx(780), altura=ppx(480), modo="rota",
                                    ao_marcar=self._ponto, ao_vertice=self._vertice,
                                    icones=self._icones.get, cores=COR_LOCAL, centro=centro)
        self.mapa.pack(fill="both", expand=True)
        fixos = [dict(self.origem, id="origem"), dict(self.destino, id="destino")] if self.fixo else []
        self.mapa.definir_marcadores(self.outros + fixos, enquadrar=False)
        barra = ttk.Frame(master)
        barra.pack(fill="x", pady=(6, 0))
        self.lbl = ttk.Label(barra, text="")
        self.lbl.pack(side="left")
        ttk.Button(barra, text="Limpar", command=self._limpar).pack(side="right", padx=4)
        ttk.Button(barra, text="Desfazer", command=self._desfazer).pack(side="right", padx=4)
        self._atualizar()
        if self.meio:                 # alterando um tracado pronto: mostra ele inteiro
            self.after_idle(self._enquadrar_rota)
        return self.mapa

    def _enquadrar_rota(self):
        pts = self._pontos()
        lats, lons = [p[0] for p in pts], [p[1] for p in pts]
        self.mapa.mostrar_area([min(lats), min(lons), max(lats), max(lons)], margem=60)

    def _pontos(self):
        if not self.fixo:
            return list(self.meio)
        return [(self.origem["lat"], self.origem["lon"])] + list(self.meio) + \
               [(self.destino["lat"], self.destino["lon"])]

    def _atualizar(self):
        pts = self._pontos()
        metros = distancia_rota(pts) if len(pts) >= 2 else 0.0
        linha = {"id": "rota", "pontos": pts, "largura": 4, "vertices": True if self.fixo else "todos"}
        if self.cor:
            linha["cor"] = self.cor
        self.mapa.definir_linhas([linha])
        partes = [("%.2f km" % (metros / 1000)) if metros >= 1000 else "%.0f m" % metros,
                  quantos(len(self.meio) if self.fixo else len(pts), "ponto")]
        if self.fixo:
            partes.append("perda do cabo %.2f dB" % perda_do_enlace(metros))
        self.lbl.config(text="  |  ".join(partes).replace(".", ","))

    def _guardar(self):
        self._historico.append(list(self.meio))
        del self._historico[:-200]

    def _ponto(self, lat, lon):
        self._guardar()
        self.meio.append((lat, lon))
        self._atualizar()

    def _vertice(self, acao, i, lat, lon):
        """B0.90: i e o indice na linha desenhada (com as pontas fixas, se houver)."""
        j = i - 1 if self.fixo else i
        if acao in ("mover", "soltar"):
            if not 0 <= j < len(self.meio):
                return
            if not self._movendo:
                self._guardar()
            self._movendo = acao == "mover"
            self.meio[j] = (lat, lon)
        elif acao == "tirar":
            if not 0 <= j < len(self.meio):
                return
            self._guardar()
            del self.meio[j]
        elif acao == "inserir":
            self._guardar()
            self.meio.insert(max(0, min(j, len(self.meio))), (lat, lon))
        self._atualizar()

    def _desfazer(self):
        if self._historico:
            self.meio = self._historico.pop()
            self._movendo = False
            self._atualizar()

    def _limpar(self):
        if self.meio:
            self._guardar()
            self.meio = []
            self._atualizar()

    def validate(self):
        if not self.fixo and len(self.meio) < 2:
            messagebox.showwarning("Traçado", "O traçado precisa de pelo menos 2 pontos.", parent=self)
            return False
        return True

    def apply(self):
        pts = self._pontos()
        self.resultado = ([list(p) for p in pts], distancia_rota(pts))


class DialogTexto(DialogoBase):
    """Pergunta de uma linha no tema (no lugar do simpledialog.askstring,
    que vem com botoes classicos e 'Cancel' em ingles)."""

    def __init__(self, parent, titulo, pergunta, inicial=""):
        self.pergunta, self.inicial, self.resultado = pergunta, inicial, None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text=self.pergunta, wraplength=ppx(380), justify="left").pack(
            anchor="w", pady=(4, 6))
        self.e_texto = ttk.Entry(master, width=48)
        self.e_texto.insert(0, self.inicial or "")
        self.e_texto.pack(fill="x")
        self.e_texto.select_range(0, "end")
        return self.e_texto

    def apply(self):
        self.resultado = self.e_texto.get()


def perguntar_texto(titulo, pergunta, parent=None, initialvalue=""):
    """Devolve o texto digitado, ou None se cancelar."""
    return DialogTexto(parent, titulo, pergunta, initialvalue).resultado


NOME_BASE_TIPO = {TIPO_CABO: "Cabo", TIPO_DIO: "DIO", TIPO_ACOMODADOR: "Acomodador"}


def nome_sugerido(tipo, existentes):
    """B0.56: "Cabo 3", "DIO 2"... o proximo numero livre daquele tipo."""
    base = NOME_BASE_TIPO.get(tipo, tipo)
    usados = {n.strip().lower() for n in existentes}
    i = 1
    while ("%s %d" % (base, i)).lower() in usados:
        i += 1
    return "%s %d" % (base, i)


class DialogNovoEquipamento(DialogoBase):
    def __init__(self, parent, tipos=None, existentes=()):
        self.resultado = None
        self.tipos = list(tipos or TODOS_TIPOS)
        self.existentes = list(existentes)
        self._sugestao = ""
        super().__init__(parent, "Novo equipamento")

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=TIPO_DIO if TIPO_DIO in self.tipos else self.tipos[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, width=22,
                          state="readonly", values=self.tipos)
        cb.grid(row=0, column=1, pady=3)
        cb.bind("<<ComboboxSelected>>", self._muda_tipo)

        ttk.Label(master, text="Nome:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=25)
        self.e_nome.grid(row=1, column=1, pady=3)

        self.lbl_qtd = ttk.Label(master, text="Portas do DIO:")
        self.lbl_qtd.grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=25)
        self.e_qtd.insert(0, "24")
        self.e_qtd.grid(row=2, column=1, pady=3)

        self.lbl_fpt = ttk.Label(master, text="Fibras por tubo:")
        self.lbl_fpt.grid(row=3, column=0, sticky="w", pady=3)
        self.e_fpt = ttk.Entry(master, width=25)
        self.e_fpt.insert(0, str(FIBRAS_POR_TUBO_PADRAO))
        self.e_fpt.grid(row=3, column=1, pady=3)

        self.lbl_split = ttk.Label(master, text="Tipo de splitter:")
        self.lbl_split.grid(row=4, column=0, sticky="w", pady=3)
        self.var_split = tk.StringVar(value="1x8")
        self.cb_split = ttk.Combobox(master, textvariable=self.var_split, width=22,
                                     state="readonly", values=list(TIPOS_SPLITTER))
        self.cb_split.grid(row=4, column=1, pady=3)

        self.dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(300))
        self.dica.grid(row=5, column=0, columnspan=2, pady=(8, 0), sticky="w")
        self._muda_tipo()
        self.e_nome.select_range(0, "end")
        return self.e_nome

    def _muda_tipo(self, _=None):
        tipo = self.var_tipo.get()
        # nome sugerido acompanha o tipo enquanto a pessoa nao digitou outro
        atual = self.e_nome.get().strip()
        if not atual or atual == self._sugestao:
            self._sugestao = nome_sugerido(tipo, self.existentes)
            self.e_nome.delete(0, "end")
            self.e_nome.insert(0, self._sugestao)
            self.e_nome.select_range(0, "end")
        self.e_fpt.config(state="normal" if tipo == TIPO_CABO else "disabled")
        self.cb_split.config(state="readonly" if tipo == TIPO_ACOMODADOR else "disabled")
        if tipo == TIPO_DIO:
            self.lbl_qtd.config(text="Portas do DIO:")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Cada porta tem dois lados: a traseira (fusão com a "
                                  "fibra do cabo, na bandeja) e a frente (conector do "
                                  "cordão). Bandejas de 24 portas.")
        elif tipo == TIPO_CABO:
            self.lbl_qtd.config(text="Fibras (FO):")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Fibras e tubos no código de cores ABNT (verde, "
                                  "amarelo, branco, azul...). Cada fibra tem a ponta A "
                                  "e a ponta B.")
        elif tipo == TIPO_ACOMODADOR:
            self.lbl_qtd.config(text="Splitters iniciais:")
            self.e_qtd.config(state="normal")
            self.dica.config(text="Cada splitter nasce com 1 entrada (ENT) e as saídas "
                                  "(S1, S2...). Da pra adicionar/trocar depois.")
        else:
            self.lbl_qtd.config(text="(portas vêm dos módulos)")
            self.e_qtd.config(state="disabled")
            self.dica.config(text="As portas de OLT/SWITCH/RB vêm das placas e "
                                  "grupamentos, cadastrados depois de criar o equipamento.")

    def validate(self):
        tipo = self.var_tipo.get()
        if not self.e_nome.get().strip():
            messagebox.showwarning("Falta o nome", "Informe um nome para o equipamento.")
            return False
        if tipo == TIPO_CABO:
            try:
                if not 1 <= int(self.e_fpt.get()) <= 24:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Fibras por tubo", "Informe de 1 a 24 fibras por tubo.")
                return False
        if tipo in (TIPO_DIO, TIPO_CABO, TIPO_ACOMODADOR):
            try:
                qtd = int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
            if qtd < 1:
                messagebox.showwarning("Quantidade inválida", "Precisa ser pelo menos 1.")
                return False
            if tipo == TIPO_ACOMODADOR and qtd > MAX_SPLITTERS_POR_ACOMODADOR:
                messagebox.showwarning("Muitos splitters",
                                       "Máximo de %d splitters." % MAX_SPLITTERS_POR_ACOMODADOR)
                return False
        return True

    def apply(self):
        tipo = self.var_tipo.get()
        qtd = int(self.e_qtd.get()) if tipo in (TIPO_DIO, TIPO_CABO, TIPO_ACOMODADOR) else 0
        fpt = int(self.e_fpt.get()) if tipo == TIPO_CABO else None
        self.resultado = (self.e_nome.get().strip(), tipo, qtd, fpt, self.var_split.get() or "1x8")


class DialogLote(DialogoBase):
    """Cria varios equipamentos iguais de uma vez (v2.2)."""

    def __init__(self, parent, tipos=None):
        self.resultado = None
        self.tipos = list(tipos or TODOS_TIPOS)
        super().__init__(parent, "Criar vários equipamentos")

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=TIPO_DIO if TIPO_DIO in self.tipos else self.tipos[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, width=24,
                          state="readonly", values=self.tipos)
        cb.grid(row=0, column=1, pady=3, sticky="w")
        cb.bind("<<ComboboxSelected>>", self._atualizar)

        ttk.Label(master, text="Nome base:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_base = ttk.Entry(master, width=27)
        self.e_base.insert(0, "DIO-##")
        self.e_base.grid(row=1, column=1, pady=3, sticky="w")
        self.e_base.bind("<KeyRelease>", self._atualizar)

        ttk.Label(master, text="Quantidade:").grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=27)
        self.e_qtd.insert(0, "12")
        self.e_qtd.grid(row=2, column=1, pady=3, sticky="w")
        self.e_qtd.bind("<KeyRelease>", self._atualizar)

        ttk.Label(master, text="Começar em:").grid(row=3, column=0, sticky="w", pady=3)
        self.e_inicio = ttk.Entry(master, width=27)
        self.e_inicio.insert(0, "1")
        self.e_inicio.grid(row=3, column=1, pady=3, sticky="w")
        self.e_inicio.bind("<KeyRelease>", self._atualizar)

        self.lbl_portas = ttk.Label(master, text="Portas de cada DIO:")
        self.lbl_portas.grid(row=4, column=0, sticky="w", pady=3)
        self.e_portas = ttk.Entry(master, width=27)
        self.e_portas.insert(0, "24")
        self.e_portas.grid(row=4, column=1, pady=3, sticky="w")

        self.lbl_mod = ttk.Label(master, text="Módulos em cada um:")
        self.lbl_mod.grid(row=5, column=0, sticky="w", pady=3)
        quadro_mod = ttk.Frame(master)
        quadro_mod.grid(row=5, column=1, pady=3, sticky="w")
        self.e_qtd_mod = ttk.Entry(quadro_mod, width=5)
        self.e_qtd_mod.insert(0, "1")
        self.e_qtd_mod.pack(side="left")
        self.var_tipo_mod = tk.StringVar()
        self.cb_tipo_mod = ttk.Combobox(quadro_mod, textvariable=self.var_tipo_mod,
                                        width=16, state="readonly")
        self.cb_tipo_mod.pack(side="left", padx=4)

        self.previa = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(330))
        self.previa.grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(master, text="Use ## no nome base pra dizer onde entra o número "
                               "(DIO-## vira DIO-01, DIO-02...).",
                  style="Fraco.TLabel", wraplength=ppx(330)).grid(row=7, column=0, columnspan=2,
                                                          sticky="w", pady=(4, 0))
        self._atualizar()
        return self.e_base

    def _atualizar(self, _=None):
        tipo = self.var_tipo.get()
        if tipo in TIPOS_COM_LADOS:
            self.lbl_portas.config(text="Portas de cada DIO:" if tipo == TIPO_DIO
                                   else "Fibras de cada cabo:")
            self.e_portas.config(state="normal")
            self.cb_tipo_mod["values"] = []
            self.cb_tipo_mod.set("")
            self.cb_tipo_mod.config(state="disabled")
            self.e_qtd_mod.config(state="disabled")
            self.lbl_mod.config(text="(%s não tem módulos)" % tipo)
        else:
            self.e_qtd_mod.config(state="normal")
            self.cb_tipo_mod.config(state="readonly")
            self.lbl_mod.config(text="Módulos em cada um:")
            if tipo == "OLT":
                valores = list(TIPOS_PLACA_OLT)
                self.e_portas.config(state="disabled")
                self.lbl_portas.config(text="(portas vêm das placas)")
            elif tipo == TIPO_ACOMODADOR:
                valores = list(TIPOS_SPLITTER)
                self.e_portas.config(state="disabled")
                self.lbl_portas.config(text="(portas vêm dos splitters)")
            else:
                valores = list(TIPOS_GRUPO_ATIVO)
                self.e_portas.config(state="normal")
                self.lbl_portas.config(text="Portas de cada grupamento:")
            self.cb_tipo_mod["values"] = valores
            if self.var_tipo_mod.get() not in valores:
                self.cb_tipo_mod.current(0)
        try:
            qtd = int(self.e_qtd.get())
            inicio = int(self.e_inicio.get())
            base = self.e_base.get()
            nomes = [formatar_nome_numerado(base, inicio + i) for i in range(min(qtd, 3))]
            texto = ", ".join(nomes)
            if qtd > 3:
                texto += ", ...  até  " + formatar_nome_numerado(base, inicio + qtd - 1)
            self.previa.config(text="Vai criar %d: %s" % (qtd, texto))
        except ValueError:
            self.previa.config(text="Preencha quantidade e início com números.")

    def validate(self):
        try:
            qtd = int(self.e_qtd.get())
            int(self.e_inicio.get())
        except ValueError:
            messagebox.showwarning("Número inválido",
                                   "Quantidade e início precisam ser números inteiros.")
            return False
        if not 1 <= qtd <= 200:
            messagebox.showwarning("Quantidade inválida", "Informe de 1 a 200.")
            return False
        if not self.e_base.get().strip():
            messagebox.showwarning("Falta o nome", "Informe um nome base.")
            return False
        if str(self.e_portas.cget("state")) == "normal":
            try:
                if int(self.e_portas.get()) < 1:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Portas inválidas", "Informe um número maior que zero.")
                return False
        if str(self.e_qtd_mod.cget("state")) == "normal":
            try:
                if int(self.e_qtd_mod.get()) < 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Módulos inválidos", "Informe um número (0 ou mais).")
                return False
        return True

    def apply(self):
        tipo = self.var_tipo.get()
        portas = (int(self.e_portas.get())
                  if str(self.e_portas.cget("state")) == "normal" else 0)
        qtd_mod = (int(self.e_qtd_mod.get())
                   if str(self.e_qtd_mod.cget("state")) == "normal" else 0)
        self.resultado = {"nome_base": self.e_base.get().strip(), "tipo": tipo,
                          "quantidade": int(self.e_qtd.get()),
                          "inicio": int(self.e_inicio.get()), "num_portas": portas,
                          "tipo_modulo": self.var_tipo_mod.get() or None,
                          "qtd_modulos": qtd_mod}


class DialogNovoModulo(DialogoBase):
    def __init__(self, parent, equipamento):
        self.eq = equipamento
        self.resultado = None
        super().__init__(parent, "Nova placa / grupamento / splitter")

    def body(self, master):
        if self.eq.tipo == "OLT":
            valores, rotulo = list(TIPOS_PLACA_OLT), "Tipo de placa:"
        elif self.eq.tipo == TIPO_ACOMODADOR:
            valores, rotulo = list(TIPOS_SPLITTER), "Tipo de splitter:"
        else:
            valores, rotulo = list(TIPOS_GRUPO_ATIVO), "Tipo de grupamento:"
        ttk.Label(master, text=rotulo).grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=valores[0])
        cb = ttk.Combobox(master, textvariable=self.var_tipo, values=valores,
                          state="readonly", width=22)
        cb.grid(row=0, column=1, pady=3)
        cb.bind("<<ComboboxSelected>>", self._atualiza)

        ttk.Label(master, text="Nome (opcional):").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=25)
        self.e_nome.grid(row=1, column=1, pady=3)

        self.lbl_qtd = ttk.Label(master, text="Portas:")
        self.lbl_qtd.grid(row=2, column=0, sticky="w", pady=3)
        self.e_qtd = ttk.Entry(master, width=25)
        self.e_qtd.insert(0, "24")
        self.e_qtd.grid(row=2, column=1, pady=3)

        self.info = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(300))
        self.info.grid(row=3, column=0, columnspan=2, pady=(8, 0), sticky="w")
        self._atualiza()
        return cb

    def _atualiza(self, _=None):
        tipo = self.var_tipo.get()
        if self.eq.tipo == "OLT":
            info = TIPOS_PLACA_OLT[tipo]
            self.e_qtd.config(state="disabled")
            self.info.config(text="%s - %d portas, GBIC %s."
                             % (info["rotulo"], info["portas"],
                                info["gbic_fixo"] or "livre (simplex ou duplex)"))
        elif self.eq.tipo == TIPO_ACOMODADOR:
            self.e_qtd.config(state="disabled")
            pct = PERCENTUAIS_SPLITTER.get(tipo)
            if pct:
                s1, s2 = PERDA_SPLITTER_DESBAL_DB[tipo]
                texto = ("Splitter desbalanceado %s: porta 1 = entrada (ENT), S1 = %d%% "
                         "(derivação, %.1f dB), S2 = %d%% (passagem, %.1f dB)."
                         % (tipo, pct[0], s1, pct[1], s2))
            else:
                texto = ("Splitter %s: porta 1 = entrada (ENT), %d saídas."
                         % (tipo, TIPOS_SPLITTER[tipo]))
            self.info.config(text=texto)
        else:
            self.e_qtd.config(state="normal")
            self.info.config(text="%s - informe quantas portas. GBIC livre por porta."
                             % TIPOS_GRUPO_ATIVO[tipo])

    def validate(self):
        if self.eq.tipo in ("SWITCH", "RB"):
            try:
                if int(self.e_qtd.get()) < 1:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Quantidade inválida",
                                       "Informe um número inteiro maior que zero.")
                return False
        return True

    def apply(self):
        qtd = int(self.e_qtd.get()) if self.eq.tipo in ("SWITCH", "RB") else 0
        self.resultado = (self.var_tipo.get(), self.e_nome.get().strip() or None, qtd)


OPCOES_CONECTOR = ["(manter como está)", "SC/APC", "SC/UPC", "LC/APC", "LC/UPC"]


def _campo_conector_lote(master, linha, rotulo="Conector de todas as portas:"):
    """Combobox pra trocar o conector de todas as portas de uma vez."""
    ttk.Label(master, text=rotulo).grid(row=linha, column=0, sticky="w", pady=3)
    var = tk.StringVar(value=OPCOES_CONECTOR[0])
    ttk.Combobox(master, textvariable=var, values=OPCOES_CONECTOR, state="readonly",
                 width=27).grid(row=linha, column=1, pady=3)
    ttk.Label(master, text="Porta duplex continua LC (muda só o polimento).",
              style="Fraco.TLabel").grid(row=linha + 1, column=0, columnspan=2, sticky="w")
    return var


def _ler_conector_lote(var):
    """'SC/APC' -> ('SC', 'APC'); '(manter...)' -> None."""
    valor = var.get() if var is not None else ""
    return tuple(valor.split("/")) if "/" in valor else None


class DialogEditarEquipamento(DialogoBase):
    def __init__(self, parent, equipamento):
        self.eq = equipamento
        self.resultado = None
        super().__init__(parent, "Editar equipamento")

    def body(self, master):
        ttk.Label(master, text="Nome:").grid(row=0, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=30)
        self.e_nome.insert(0, self.eq.nome)
        self.e_nome.grid(row=0, column=1, pady=3)

        ttk.Label(master, text="ID:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_id = ttk.Entry(master, width=30)
        self.e_id.insert(0, self.eq.id)
        self.e_id.grid(row=1, column=1, pady=3)

        if self.eq.tem_lados():
            ttk.Label(master, text="Fibras:" if self.eq.is_cabo() else "Portas:").grid(row=2, column=0, sticky="w", pady=3)
            self.e_qtd = ttk.Entry(master, width=30)
            self.e_qtd.insert(0, str(self.eq.num_portas))
            self.e_qtd.grid(row=2, column=1, pady=3)
        else:
            self.e_qtd = None
            ttk.Label(master, text="(%s, %s)"
                      % (quantos(len(self.eq.modulos), "módulo", "módulos"),
                         quantos(self.eq.total_portas(), "porta")),
                      style="Fraco.TLabel").grid(row=2, column=0, columnspan=2,
                                              sticky="w", pady=3)
        self.var_conector = (_campo_conector_lote(master, 3, "Conector da frente (todas):")
                             if self.eq.is_dio() else None)
        return self.e_nome

    def validate(self):
        if self.e_qtd is not None:
            try:
                int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
        return True

    def apply(self):
        self.resultado = (self.e_nome.get().strip() or None,
                          self.e_id.get().strip() or None,
                          int(self.e_qtd.get()) if self.e_qtd is not None else None)
        self.conector_lote = _ler_conector_lote(self.var_conector)


class DialogEditarModulo(DialogoBase):
    def __init__(self, parent, equipamento, modulo):
        self.eq, self.mod = equipamento, modulo
        self.resultado = None
        super().__init__(parent, "Editar módulo")

    def body(self, master):
        if self.eq.tipo == "OLT":
            valores = list(TIPOS_PLACA_OLT)
        elif self.eq.tipo == TIPO_ACOMODADOR:
            valores = list(TIPOS_SPLITTER)
        else:
            valores = list(TIPOS_GRUPO_ATIVO)
        ttk.Label(master, text="Nome:").grid(row=0, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=30)
        self.e_nome.insert(0, self.mod.nome)
        self.e_nome.grid(row=0, column=1, pady=3)

        ttk.Label(master, text="Tipo:").grid(row=1, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=self.mod.tipo if self.mod.tipo in valores
                                     else valores[0])
        ttk.Combobox(master, textvariable=self.var_tipo, values=valores,
                     state="readonly", width=27).grid(row=1, column=1, pady=3)

        if self.eq.tipo in ("SWITCH", "RB"):
            ttk.Label(master, text="Portas:").grid(row=2, column=0, sticky="w", pady=3)
            self.e_qtd = ttk.Entry(master, width=30)
            self.e_qtd.insert(0, str(self.mod.num_portas))
            self.e_qtd.grid(row=2, column=1, pady=3)
        else:
            self.e_qtd = None
        ttk.Label(master, text="Reduzir portas só funciona se as portas removidas "
                              "estiverem livres.", style="Fraco.TLabel",
                  wraplength=ppx(320)).grid(row=3, column=0, columnspan=2, pady=(8, 0))
        self.var_conector = _campo_conector_lote(master, 4)
        return self.e_nome

    def validate(self):
        if self.e_qtd is not None:
            try:
                int(self.e_qtd.get())
            except ValueError:
                messagebox.showwarning("Quantidade inválida", "Informe um número inteiro.")
                return False
        return True

    def apply(self):
        self.resultado = (self.var_tipo.get(),
                          int(self.e_qtd.get()) if self.e_qtd is not None else None,
                          self.e_nome.get().strip() or None)
        self.conector_lote = _ler_conector_lote(self.var_conector)


class DialogPorta(DialogoBase):
    """Edita o GBIC da porta e gerencia as fusoes dela."""

    def __init__(self, parent, rede, eq_id, modulo_id, porta_num, ao_mudar,
                 ao_rastrear=None):
        self.rede = rede
        self.eq_id, self.modulo_id, self.porta_num = eq_id, modulo_id, porta_num
        self.ao_mudar = ao_mudar
        self.ao_rastrear = ao_rastrear
        super().__init__(parent, rede.nome_porta(eq_id, modulo_id, porta_num)[:60])

    def body(self, master):
        eq = self.rede.equipamentos[self.eq_id]
        ttk.Label(master, text=self.rede.nome_porta(self.eq_id, self.modulo_id,
                                                   self.porta_num),
                  font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=3,
                                                           sticky="w", pady=(0, 6))
        linha = 1
        self.var_gbic = None
        if not eq.is_cabo():
            # conector (SC/LC), polimento (APC/UPC) e simplex/duplex
            mod_conector = "F" if eq.is_dio() else self.modulo_id
            mod = eq.modulos[mod_conector]
            porta = mod.portas[self.porta_num]
            titulo = ("Adaptador da porta %d (frente e traseira)" % self.porta_num
                      if eq.is_dio() else "Conector")
            quadro = ttk.LabelFrame(master, text=titulo)
            quadro.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
            self.var_gbic = tk.StringVar(value=porta.tipo_gbic)
            self.var_conector = tk.StringVar(value=porta.conector or "SC")
            self.var_polimento = tk.StringVar(value=porta.polimento or "UPC")
            fixo = mod.gbic_fixo
            ttk.Label(quadro, text="Tipo:").grid(row=0, column=0, sticky="w", padx=(4, 8))
            ttk.Radiobutton(quadro, text="Simplex", value=SIMPLEX, variable=self.var_gbic,
                            state="disabled" if fixo else "normal",
                            command=self._salvar_gbic).grid(row=0, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="Duplex (sempre LC)", value=DUPLEX,
                            variable=self.var_gbic, state="disabled" if fixo else "normal",
                            command=self._salvar_gbic).grid(row=0, column=2, sticky="w")
            ttk.Label(quadro, text="Conector:").grid(row=1, column=0, sticky="w", padx=(4, 8))
            self.rb_sc = ttk.Radiobutton(quadro, text="SC", value="SC",
                                         variable=self.var_conector,
                                         command=self._salvar_conector)
            self.rb_sc.grid(row=1, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="LC", value="LC", variable=self.var_conector,
                            command=self._salvar_conector).grid(row=1, column=2, sticky="w")
            ttk.Label(quadro, text="Polimento:").grid(row=2, column=0, sticky="w", padx=(4, 8))
            ttk.Radiobutton(quadro, text="APC (verde)", value="APC",
                            variable=self.var_polimento,
                            command=self._salvar_conector).grid(row=2, column=1, sticky="w")
            ttk.Radiobutton(quadro, text="UPC (azul)", value="UPC",
                            variable=self.var_polimento,
                            command=self._salvar_conector).grid(row=2, column=2, sticky="w")
            if fixo:
                ttk.Label(quadro, text="Simplex/duplex travado em %s pelo tipo do módulo."
                          % fixo, style="Fraco.TLabel").grid(row=3, column=0, columnspan=3,
                                                          sticky="w", padx=4)
            self._ajustar_sc()
            linha += 1
        if eq.tipo in TIPOS_ATIVOS:
            quadro_p = ttk.LabelFrame(master, text="Potência de saída (dBm)")
            quadro_p.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
            self.e_pot = ttk.Entry(quadro_p, width=10)
            atual = self.rede.potencia_da_porta(self.eq_id, self.modulo_id, self.porta_num)
            if atual is not None:
                self.e_pot.insert(0, ("%g" % atual).replace(".", ","))
            self.e_pot.pack(side="left", padx=4, pady=4)
            ttk.Button(quadro_p, text="Aplicar", command=self._salvar_potencia).pack(
                side="left", padx=4)
            ttk.Label(quadro_p, text="vazio = sem potência. O caminho aparece marcado no "
                                     "diagrama.", style="Fraco.TLabel").pack(side="left", padx=6)
            linha += 1

        quadro_f = ttk.LabelFrame(master, text="Fusões desta porta")
        quadro_f.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
        self.lista = tk.Listbox(quadro_f, height=4, width=60)
        self.lista.pack(side="left", padx=(4, 0), pady=4)
        ttk.Button(quadro_f, text="Remover", command=self._remover).pack(side="left", padx=6)
        linha += 1

        quadro_n = ttk.LabelFrame(master, text="Conectar esta porta a...")
        quadro_n.grid(row=linha, column=0, columnspan=3, sticky="ew", pady=4)
        ttk.Label(quadro_n, text="Equipamento:").grid(row=0, column=0, sticky="w")
        self.cb_eq = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_eq.grid(row=0, column=1, pady=2)
        self.cb_eq.bind("<<ComboboxSelected>>", self._muda_eq)
        ttk.Label(quadro_n, text="Módulo:").grid(row=1, column=0, sticky="w")
        self.cb_mod = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_mod.grid(row=1, column=1, pady=2)
        self.cb_mod.bind("<<ComboboxSelected>>", self._muda_mod)
        ttk.Label(quadro_n, text="Porta:").grid(row=2, column=0, sticky="w")
        self.cb_porta = ttk.Combobox(quadro_n, width=32, state="readonly")
        self.cb_porta.grid(row=2, column=1, pady=2)
        ttk.Label(quadro_n, text="Rótulo:").grid(row=3, column=0, sticky="w")
        self.e_rotulo = ttk.Entry(quadro_n, width=35)
        self.e_rotulo.grid(row=3, column=1, pady=2)
        ttk.Button(quadro_n, text="Adicionar fusão",
                   command=self._adicionar).grid(row=4, column=1, sticky="e", pady=4)

        self._eqs = sorted(self.rede.equipamentos.values(), key=lambda e: e.nome)
        self.cb_eq["values"] = ["%s [%s]" % (e.nome, e.id) for e in self._eqs]
        if self._eqs:
            self.cb_eq.current(0)
            self._muda_eq()
        self._atualizar_lista()
        return self.lista

    def _eq_destino(self):
        i = self.cb_eq.current()
        return self._eqs[i] if 0 <= i < len(self._eqs) else None

    def _muda_eq(self, _=None):
        eq = self._eq_destino()
        if eq is None:
            return
        if True:
            self._mods = list(eq.modulos.values())
            self.cb_mod["values"] = [m.nome for m in self._mods]
            if self._mods:
                self.cb_mod.current(0)
            else:
                self.cb_mod.set("")
        self._muda_mod()

    def _muda_mod(self, _=None):
        eq = self._eq_destino()
        if eq is None:
            return
        if True:
            i = self.cb_mod.current()
            if not self._mods or i < 0:
                self.cb_porta["values"] = []
                self._numeros_destino, self._mod_id_destino = [], None
                return
            mod = self._mods[i]
            numeros, mod_id = sorted(mod.portas), mod.id
        opcoes = []
        for n in numeros:
            usadas = len(self.rede.fusoes_na_porta(eq.id, mod_id, n))
            limite = self.rede.limite_porta(eq.id, mod_id, n)
            opcoes.append("%s (%d/%d)%s" % (self.rede.rotulo_porta(eq.id, mod_id, n),
                                            usadas, limite,
                                            "  [cheia]" if usadas >= limite else ""))
        self._numeros_destino, self._mod_id_destino = numeros, mod_id
        self.cb_porta["values"] = opcoes
        if opcoes:
            self.cb_porta.current(0)

    def _atualizar_lista(self):
        self.lista.delete(0, tk.END)
        self._fusoes = self.rede.fusoes_na_porta(self.eq_id, self.modulo_id, self.porta_num)
        limite = self.rede.limite_porta(self.eq_id, self.modulo_id, self.porta_num)
        for f in self._fusoes:
            destino = self.rede.nome_porta(*f.outra_ponta(self.eq_id, self.modulo_id,
                                                          self.porta_num))
            # B0.55: sem o codigo interno (FUS-0002) e com seta de verdade
            self.lista.insert(tk.END, "→  %s%s"
                              % (destino, ("  ·  %s" % f.rotulo) if f.rotulo else ""))
        if not self._fusoes:
            self.lista.insert(tk.END, "Nenhuma fusão (esta porta aceita %s)."
                              % quantos(limite, "fusão", "fusões"))

    def _salvar_potencia(self):
        texto = self.e_pot.get().strip().replace(",", ".").replace("+", "").replace("dBm", "")
        try:
            self.rede.definir_potencia(self.eq_id, self.modulo_id, self.porta_num,
                                       float(texto) if texto.strip() else None)
        except ValueError as erro:
            messagebox.showerror("Potência inválida", str(erro) if "faixa" in str(erro)
                                 else "Digite só o número em dBm, ex.: 5 ou -1,5.")
            return
        self.ao_mudar()

    def _porta_conector(self):
        eq = self.rede.equipamentos[self.eq_id]
        return eq.modulos["F" if eq.is_dio() else self.modulo_id].portas[self.porta_num]

    def _ajustar_sc(self):
        """Duplex e sempre LC: com duplex marcado, SC fica desabilitado."""
        duplex = self.var_gbic.get() == DUPLEX
        self.rb_sc.configure(state="disabled" if duplex else "normal")
        if duplex:
            self.var_conector.set("LC")

    def _salvar_gbic(self):
        try:
            self.rede.definir_tipo_porta(self.eq_id, self.modulo_id, self.porta_num,
                                         self.var_gbic.get())
        except ValueError as erro:
            messagebox.showerror("Não foi possível mudar simplex/duplex", str(erro))
            self.var_gbic.set(self._porta_conector().tipo_gbic)
        self._ajustar_sc()
        self._atualizar_lista()
        self.ao_mudar()

    def _salvar_conector(self):
        try:
            self.rede.definir_conector(self.eq_id, self.modulo_id, self.porta_num,
                                       self.var_conector.get(), self.var_polimento.get())
        except ValueError as erro:
            messagebox.showerror("Não foi possível mudar o conector", str(erro))
            porta = self._porta_conector()
            self.var_conector.set(porta.conector or "SC")
            self.var_polimento.set(porta.polimento or "UPC")
        self.ao_mudar()

    def _adicionar(self):
        eq = self._eq_destino()
        i = self.cb_porta.current()
        if eq is None or i < 0 or not self._numeros_destino:
            messagebox.showwarning("Escolha a porta",
                                   "Selecione o equipamento, o módulo e a porta.")
            return
        try:
            self.rede.criar_fusao(self.eq_id, self.modulo_id, self.porta_num,
                                  eq.id, self._mod_id_destino,
                                  self._numeros_destino[i], self.e_rotulo.get().strip())
        except ValueError as erro:
            messagebox.showerror("Não foi possível conectar", str(erro))
            return
        self.e_rotulo.delete(0, tk.END)
        self._atualizar_lista()
        self._muda_mod()
        self.ao_mudar()

    def _remover(self):
        selecao = self.lista.curselection()
        if not selecao or not self._fusoes or selecao[0] >= len(self._fusoes):
            return
        self.rede.remover_fusao(self._fusoes[selecao[0]].id)
        self._atualizar_lista()
        self._muda_mod()
        self.ao_mudar()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 0, 12, 6))
        ttk.Button(caixa, text="Fechar", command=self.ok).pack(side="right", padx=4, pady=6)
        if self.ao_rastrear is not None:
            ttk.Button(caixa, text="Rastrear caminho da fibra",
                       command=self._rastrear).pack(side="right", padx=4, pady=6)
        caixa.pack(fill="x")
        self.bind("<Return>", lambda _: self.ok())
        self.bind("<Escape>", lambda _: self.ok())

    def _rastrear(self):
        chave = (self.eq_id, self.modulo_id, self.porta_num)
        self.ok()
        self.ao_rastrear(chave)


def em_segundo_plano(janela, funcao, ao_terminar):
    """Roda funcao() numa thread (internet nao pode travar a janela) e chama
    ao_terminar(resultado, erro) de volta na thread da interface."""
    import threading
    caixa = {}

    def rodar():
        try:
            caixa["resultado"] = funcao()
        except Exception as erro:
            caixa["erro"] = erro

    fio = threading.Thread(target=rodar, daemon=True)
    fio.start()

    def conferir():
        if fio.is_alive():
            janela.after(80, conferir)
            return
        try:
            if janela.winfo_exists():
                ao_terminar(caixa.get("resultado"), caixa.get("erro"))
        except tk.TclError:
            pass
    janela.after(80, conferir)


class DialogLocal(DialogoBase):
    """Localizacao do diagrama (B0.34): o diagrama pertence a um local do
    campo - POP, caixa de emenda ou CTO. Ficha do local a esquerda e o mapa a
    direita: clique no mapa marca o ponto; colar a coordenada (ou o link do
    Google Maps) tambem marca. Google Maps / Earth abrem no navegador."""

    def __init__(self, parent, local, baixador=None):
        self.local = mapa.normalizar_local(local)
        self.baixador = baixador
        self.resultado = None
        self._resultados_busca = []
        super().__init__(parent, "Localização do diagrama")

    # ---------------- montagem ----------------
    def body(self, master):
        t = TEMA
        ficha = ttk.Frame(master)
        ficha.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        linha = 0

        def rotulo(texto):
            nonlocal linha
            ttk.Label(ficha, text=texto).grid(row=linha, column=0, sticky="w", pady=(6, 1))
            linha += 1

        rotulo("Este diagrama é de um:")
        self.var_tipo = tk.StringVar(value=mapa.ROTULO_TIPO_LOCAL.get(self.local["tipo"], ""))
        ttk.Combobox(ficha, textvariable=self.var_tipo, state="readonly", width=34,
                     values=[r for _, r in mapa.TIPOS_LOCAL]).grid(row=linha, column=0,
                                                                   sticky="we")
        linha += 1

        rotulo("Nome / identificação do local:")
        self.e_nome = ttk.Entry(ficha, width=36)
        self.e_nome.insert(0, self.local["nome"])
        self.e_nome.grid(row=linha, column=0, sticky="we")
        linha += 1

        rotulo("Endereço (Enter procura no mapa):")
        caixa_end = ttk.Frame(ficha)
        caixa_end.grid(row=linha, column=0, sticky="we")
        self.e_endereco = ttk.Entry(caixa_end, width=27)
        self.e_endereco.insert(0, self.local["endereco"])
        self.e_endereco.pack(side="left", fill="x", expand=True)
        self.e_endereco.bind("<Return>", lambda _e: (self._buscar(), "break")[1])
        ttk.Button(caixa_end, text="Procurar", width=9,
                   command=self._buscar).pack(side="left", padx=(4, 0))
        linha += 1
        # resultados da busca (aparece so quando ha mais de um)
        self.lista_busca = tk.Listbox(ficha, height=4, activestyle="none", bd=0,
                                      highlightthickness=1, bg=t["ui_painel"],
                                      fg=t["ui_texto"], selectbackground=t["ui_acento"],
                                      selectforeground=t["ui_acento_texto"],
                                      highlightbackground=t["ui_borda"])
        self.lista_busca.bind("<<ListboxSelect>>", self._escolher_busca)
        self._linha_lista = linha
        linha += 1

        rotulo("Cidade:")
        self.e_cidade = ttk.Entry(ficha, width=36)
        self.e_cidade.insert(0, self.local["cidade"])
        self.e_cidade.grid(row=linha, column=0, sticky="we")
        linha += 1

        rotulo("Coordenada (cole do Google Maps ou Earth):")
        self.var_coord = tk.StringVar(
            value="" if self.local["lat"] is None
            else mapa.formatar_coordenada(self.local["lat"], self.local["lon"]))
        self.e_coord = ttk.Entry(ficha, width=36, textvariable=self.var_coord)
        self.e_coord.grid(row=linha, column=0, sticky="we")
        self.e_coord.bind("<Return>", lambda _e: (self._ler_coord(centralizar=True), "break")[1])
        self.var_coord.trace_add("write", lambda *_: self._ler_coord())
        linha += 1
        self.lbl_coord = ttk.Label(ficha, text="", style="Fraco.TLabel", wraplength=ppx(280))
        self.lbl_coord.grid(row=linha, column=0, sticky="w", pady=(2, 0))
        linha += 1


        acoes = ttk.Frame(ficha)
        acoes.grid(row=linha, column=0, sticky="we", pady=(12, 0))
        self.bt_maps = ttk.Button(acoes, text="Abrir no Google Maps",
                                  command=lambda: self._abrir(mapa.link_google_maps))
        self.bt_maps.pack(fill="x", pady=2)
        self.bt_earth = ttk.Button(acoes, text="Abrir no Google Earth",
                                   command=lambda: self._abrir(mapa.link_google_earth))
        self.bt_earth.pack(fill="x", pady=2)
        self.bt_endereco = ttk.Button(acoes, text="Preencher endereço pelo ponto",
                                      command=self._endereco_do_ponto)
        self.bt_endereco.pack(fill="x", pady=2)
        ttk.Button(acoes, text="Limpar coordenada", command=self._limpar).pack(fill="x", pady=2)
        linha += 1
        self.lbl_status = ttk.Label(ficha, text="", style="Fraco.TLabel", wraplength=ppx(280))
        self.lbl_status.grid(row=linha, column=0, sticky="w", pady=(8, 0))

        # ----- mapa -----
        lado = ttk.Frame(master)
        lado.grid(row=0, column=1, sticky="nsew")
        topo = ttk.Frame(lado)
        topo.pack(fill="x", pady=(0, 6))
        ttk.Label(topo, text="Clique no mapa para marcar o local. Arraste move, "
                             "roda do mouse dá zoom.", style="Fraco.TLabel").pack(side="left")
        self.var_fonte = tk.StringVar(value=mapa.fonte_inicial(bool(TEMA.get("escuro"))))
        self.quadro_fontes = ttk.Frame(topo)
        self.quadro_fontes.pack(side="right")
        self._montar_fontes()
        centro = None if self.local["lat"] is None else (self.local["lat"], self.local["lon"])
        self.mapa = mapa.MapaWidget(lado, t, largura=ppx(680), altura=ppx(500), centro=centro,
                                    ao_marcar=self._marcado_no_mapa, baixador=self.baixador,
                                    fonte=self.var_fonte.get())
        self.mapa.pack(fill="both", expand=True)
        if centro:
            self.mapa.marcar(*centro)
        self._ler_coord()
        return self.e_nome

    # ---------------- fonte do mapa ----------------
    def _montar_fontes(self):
        for chave in mapa.fontes_disponiveis():
            ttk.Radiobutton(self.quadro_fontes, text=mapa.FONTES[chave]["rotulo"], value=chave,
                            variable=self.var_fonte, command=self._escolher_fonte
                            ).pack(side="left", padx=(8, 0))

    def _escolher_fonte(self):
        self.mapa.trocar_fonte(self.var_fonte.get())
        mapa.gravar_config({"fonte": self.var_fonte.get()})

    # ---------------- coordenada ----------------
    def _ponto(self):
        return mapa.ler_coordenada(self.var_coord.get())

    def _ler_coord(self, centralizar=False):
        texto = self.var_coord.get().strip()
        ponto = mapa.ler_coordenada(texto)
        if ponto:
            self.lbl_coord.configure(text=mapa.formatar_dms(*ponto))
            if hasattr(self, "mapa"):
                self.mapa.marcar(ponto[0], ponto[1], centralizar=centralizar
                                 or self.mapa.marcador is None)
        else:
            self.lbl_coord.configure(text="Coordenada não reconhecida." if texto else
                                     "Sem coordenada: clique no mapa ou cole aqui.")
        estado = "normal" if ponto else "disabled"
        for botao in ("bt_maps", "bt_earth", "bt_endereco"):
            if hasattr(self, botao):
                getattr(self, botao).configure(state=estado)
        return ponto

    def _marcado_no_mapa(self, lat, lon):
        self.var_coord.set(mapa.formatar_coordenada(lat, lon))

    def _limpar(self):
        self.var_coord.set("")
        self.mapa.marcar(None, None)

    # ---------------- google ----------------
    def _abrir(self, gerar_link):
        ponto = self._ponto()
        if not ponto:
            return
        import webbrowser
        webbrowser.open(gerar_link(*ponto))

    # ---------------- busca de endereco ----------------
    def _buscar(self):
        texto = self.e_endereco.get().strip()
        cidade = self.e_cidade.get().strip()
        if not texto:
            self.lbl_status.configure(text="Digite o endereço para procurar.")
            return
        consulta = texto if (not cidade or cidade.lower() in texto.lower()) \
            else "%s, %s" % (texto, cidade)
        self.lbl_status.configure(text="Procurando \"%s\"..." % consulta)
        em_segundo_plano(self, lambda: mapa.buscar_endereco(consulta), self._busca_pronta)

    def _busca_pronta(self, resultados, erro):
        self.lista_busca.grid_forget()
        if erro:
            self.lbl_status.configure(text="Não consegui procurar (sem internet?). "
                                           "Cole a coordenada ou clique no mapa.")
            return
        self._resultados_busca = resultados or []
        if not self._resultados_busca:
            self.lbl_status.configure(text="Nenhum lugar encontrado com esse endereço.")
            return
        _, lat, lon = self._resultados_busca[0]
        self.mapa.marcar(lat, lon, centralizar=True, avisar=True)
        if len(self._resultados_busca) > 1:
            self.lista_busca.delete(0, "end")
            for descricao, _, _ in self._resultados_busca:
                self.lista_busca.insert("end", descricao)
            self.lista_busca.grid(row=self._linha_lista, column=0, sticky="we", pady=(4, 0))
            self.lista_busca.selection_set(0)
            self.lbl_status.configure(text="%d lugares encontrados - escolha na lista. "
                                           "Confira o ponto no mapa." % len(self._resultados_busca))
        else:
            self.lbl_status.configure(text="Achei. Confira o ponto no mapa (clique pra ajustar).")

    def _escolher_busca(self, _evento=None):
        escolha = self.lista_busca.curselection()
        if escolha and escolha[0] < len(self._resultados_busca):
            _, lat, lon = self._resultados_busca[escolha[0]]
            self.mapa.marcar(lat, lon, centralizar=True, avisar=True)

    def _endereco_do_ponto(self):
        ponto = self._ponto()
        if not ponto:
            return
        self.lbl_status.configure(text="Buscando o endereço do ponto...")

        def pronto(resultado, erro):
            if erro or not resultado:
                self.lbl_status.configure(text="Não consegui achar o endereço (sem internet?).")
                return
            endereco, cidade = resultado
            if endereco:
                self.e_endereco.delete(0, "end")
                self.e_endereco.insert(0, endereco)
            if cidade:
                self.e_cidade.delete(0, "end")
                self.e_cidade.insert(0, cidade)
            self.lbl_status.configure(text="Endereço preenchido. Confira o número.")
        em_segundo_plano(self, lambda: mapa.endereco_do_ponto(*ponto), pronto)

    # ---------------- ok ----------------
    def validate(self):
        texto = self.var_coord.get().strip()
        if texto and not self._ponto():
            messagebox.showwarning("Coordenada", "Não entendi a coordenada.\n\nExemplos que "
                                   "funcionam:\n-23.550520, -46.633308\n"
                                   "23°33'01.9\"S 46°38'00.0\"W\nou o link do Google Maps.",
                                   parent=self)
            return False
        return True

    def apply(self):
        rotulo_para_tipo = {r: k for k, r in mapa.TIPOS_LOCAL}
        ponto = self._ponto()
        self.resultado = mapa.normalizar_local({
            "tipo": rotulo_para_tipo.get(self.var_tipo.get(), ""),
            "nome": self.e_nome.get(),
            "endereco": self.e_endereco.get(),
            "cidade": self.e_cidade.get(),
            "lat": ponto[0] if ponto else None,
            "lon": ponto[1] if ponto else None,
            "obs": self.local["obs"],      # B0.88: editada pela tela inicial / celular
            "poste": self.local["poste"],  # B1.8: some sozinho se o tipo deixar de ir em poste
        })


class DialogFormato(DialogoBase):
    """Escolhe o formato antes de salvar."""

    def __init__(self, parent, formatos, titulo="Escolher formato"):
        self.formatos = formatos
        self.resultado = None
        super().__init__(parent, titulo)

    def body(self, master):
        ttk.Label(master, text="Formato do arquivo:").pack(anchor="w", pady=(0, 4))
        self.var = tk.StringVar(value=self.formatos[0][0])
        for chave, descricao in self.formatos:
            ttk.Radiobutton(master, text=descricao, value=chave,
                            variable=self.var).pack(anchor="w")

    def apply(self):
        self.resultado = self.var.get()


class DialogRastreio(DialogoBase):
    """Mostra por onde o sinal passa a partir de uma porta, com a perda
    acumulada e a potencia estimada em cada ponta."""

    def __init__(self, parent, rede, chave, ao_destacar=None):
        self.rede = rede
        self.chave = chave
        self.ao_destacar = ao_destacar
        self.arvore = None
        super().__init__(parent, "Rastrear caminho da fibra")

    def body(self, master):
        t = TEMA
        ttk.Label(master, text=self.rede.nome_porta(*self.chave),
                  font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=4,
                                                           sticky="w", pady=(0, 6))
        ttk.Label(master, text="Potência de saída (dBm):").grid(row=1, column=0, sticky="w")
        self.e_potencia = ttk.Entry(master, width=8)
        # usa a potencia da propria porta da OLT, se tiver; senao 5 dBm
        pot = self.rede.potencia_da_porta(*self.chave)
        self.e_potencia.insert(0, "%.1f" % (pot if pot is not None else 5.0))
        self.e_potencia.grid(row=1, column=1, sticky="w")
        ttk.Button(master, text="Recalcular",
                   command=self._calcular).grid(row=1, column=2, sticky="w", padx=4)
        ttk.Button(master, text="Destacar no diagrama",
                   command=self._destacar).grid(row=1, column=3, sticky="e")

        # B0.54: lista em degraus (antes era texto ASCII com "|-")
        self.tela = tk.Canvas(master, width=ppx(720), height=ppx(430), bg=t["ui_profundo"],
                              highlightthickness=1, highlightbackground=t["ui_borda"],
                              borderwidth=0)
        self.tela.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=(8, 0))
        barra = ttk.Scrollbar(master, orient="vertical", command=self.tela.yview)
        barra.grid(row=2, column=4, sticky="ns", pady=(8, 0))
        self.tela.configure(yscrollcommand=barra.set)
        self.tela.bind("<Configure>", lambda _: self._desenhar())
        self.tela.bind("<MouseWheel>",
                       lambda ev: self.tela.yview_scroll(-1 if ev.delta > 0 else 1, "units"))

        self.resumo = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(760))
        self.resumo.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self._calcular()
        return self.e_potencia

    def _potencia_informada(self):
        texto = (self.e_potencia.get().strip().replace("\u2212", "-").replace(",", ".")
                 .replace("+", ""))
        texto = re.sub(r"\s*dbm\s*$", "", texto, flags=re.IGNORECASE)
        try:
            valor = float(texto)
        except ValueError:
            return None
        # float() aceita "nan" e "inf"; e fora de -40..+30 e erro de digitacao
        return valor if -40.0 <= valor <= 30.0 else None

    @staticmethod
    def _num(v):
        return ("%.2f" % v).replace(".", ",")

    def _cor_nivel(self, dbm):
        return {"ok": TEMA["ui_ok"], "alerta": TEMA["ui_aviso"],
                "critico": TEMA["ui_erro"]}.get(classificar_potencia(dbm), TEMA["ui_texto"])

    def _via(self, no):
        via = {"inicio": "início", "fusao": "fusão", "splitter": "splitter",
               "dio": "conector do DIO", "cabo": "pelo cabo"}.get(no["via"], no["via"])
        if no["rotulo"]:
            via = no["rotulo"] if no["via"] == "dio" else via + " " + no["rotulo"]
        if no["perda"]:
            via += "  ·  -%s dB" % self._num(no["perda"])
        return via

    def _desenhar(self):
        """Degraus: bolinha por ponta, trilho fino ligando ao anterior, perda
        do trecho em cinza e a potencia na direita em fonte tabular."""
        c, t = self.tela, TEMA
        c.delete("all")
        if not self.arvore:
            return
        mostrar = self._potencia_informada() is not None
        largura = max(c.winfo_width(), ppx(520))
        fonte, fraca, tabular = ("Segoe UI", 10), ("Segoe UI", 9), ("Consolas", 10)
        passo, recuo, x0 = ppx(44), ppx(18), ppx(22)
        y = [ppx(14)]

        def direita(no):
            if mostrar and no["potencia"] is not None:
                return "%s dBm" % self._num(no["potencia"]), self._cor_nivel(no["potencia"])
            return "-%s dB" % self._num(no["perda_acum"]), t["ui_texto_fraco"]

        def desenhar(no, nivel, pai):
            x = x0 + min(nivel, 12) * recuo
            yc = y[0] + ppx(9)
            if pai is not None:
                px, py = pai
                if x == px:
                    c.create_line(px, py + ppx(6), px, yc - ppx(6), fill=t["ui_trilho"], width=1)
                else:   # ramo (splitter/duplex): desce e vira pro lado
                    c.create_line(px, py + ppx(6), px, yc, x - ppx(6), yc, fill=t["ui_trilho"], width=1)
            destaque = pai is None or not no["filhos"]
            cor = t["ui_texto"] if destaque else t["ui_texto_fraco"]
            c.create_oval(x - ppx(4), yc - ppx(4), x + ppx(4), yc + ppx(4), outline=cor, width=1.5,
                          fill=cor if destaque else t["ui_profundo"])
            c.create_text(x + ppx(14), yc, text=no["nome"], anchor="w", fill=t["ui_texto"],
                          font=("Segoe UI Semibold", 10) if pai is None else fonte)
            c.create_text(x + ppx(14), yc + ppx(18), text=self._via(no), anchor="w",
                          fill=t["ui_texto_fraco"], font=fraca)
            valor, cor_v = direita(no)
            c.create_text(largura - ppx(16), yc, text=valor, anchor="e", fill=cor_v, font=tabular)
            y[0] += passo
            if no["truncado"]:
                c.create_text(x + ppx(14) + recuo, y[0], anchor="w", fill=t["ui_aviso"], font=fraca,
                              text="rastreio interrompido: caminho muito longo")
                y[0] += ppx(24)
            # caminho reto fica na mesma coluna; so recua quando abre em ramos
            prox = nivel if len(no["filhos"]) == 1 else nivel + 1
            for filho in no["filhos"]:
                desenhar(filho, prox, (x, yc))

        desenhar(self.arvore, 0, None)

        # pontas finais, da pior pra melhor
        pontas = sorted(pontas_finais(self.arvore), key=lambda n: -n["perda_acum"])
        y[0] += ppx(6)
        c.create_line(ppx(16), y[0], largura - ppx(16), y[0], fill=t["ui_borda"])
        y[0] += ppx(18)
        c.create_text(ppx(16), y[0], anchor="w", fill=t["ui_texto_fraco"],
                      font=("Segoe UI", 8, "bold"), text="PONTAS FINAIS · %d" % len(pontas))
        y[0] += ppx(22)
        for ponta in pontas:
            c.create_text(ppx(16), y[0], anchor="w", fill=t["ui_texto"], font=fonte, text=ponta["nome"])
            valor, cor_v = direita(ponta)
            c.create_text(largura - ppx(16), y[0], anchor="e", fill=cor_v, font=tabular, text=valor)
            y[0] += ppx(24)
        c.configure(scrollregion=(0, 0, largura, y[0] + ppx(8)))

    def _calcular(self):
        potencia = self._potencia_informada()
        self.arvore = rastrear_caminho(self.rede, self.chave, potencia)
        pontas = pontas_finais(self.arvore)
        self._desenhar()

        pior = max((p["perda_acum"] for p in pontas), default=0.0)
        aviso = ("Cabo ligado a outro local: entra a metragem da rota (%.2f dB/km). Cabo só "
                 "deste local: sem metragem. Perdas usadas: fusão %%.1f dB, splitter %%s; "
                 "desbalanceado (S1/S2) %%s." % PERDA_CABO_DB_KM
                 % (PERDA_FUSAO_DB,
                    ", ".join("%s=%.1f" % (k, v) for k, v in PERDA_SPLITTER_DB.items()),
                    ", ".join("%s=%.1f/%.1f" % (k.split(" ")[1], a, b)
                              for k, (a, b) in PERDA_SPLITTER_DESBAL_DB.items())))
        self.resumo.config(text="%s | pior perda: %.2f dB\n%s"
                           % (quantos(len(pontas), "ponta final", "pontas finais"), pior, aviso))

    def _destacar(self):
        if self.ao_destacar and self.arvore:
            try:
                self.ao_destacar(fusoes_do_rastreio(self.arvore), self.arvore)
            except TypeError:                       # quem so quer as fusoes
                self.ao_destacar(fusoes_do_rastreio(self.arvore))

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 0, 12, 0))
        ttk.Button(caixa, text="Fechar", command=self.ok).pack(side="right", padx=4)
        ttk.Button(caixa, text="Copiar texto", command=self._copiar).pack(side="right", padx=4)
        caixa.pack(fill="x", pady=6)
        self.bind("<Escape>", lambda _: self.ok())

    def _copiar(self):
        try:
            self.clipboard_clear()
            if not self.arvore:
                return
            linhas = rastreio_em_texto(self.arvore,
                                       mostrar_potencia=self._potencia_informada() is not None)
            self.clipboard_append("\n".join(linhas))
            messagebox.showinfo("Copiado", "Caminho copiado para a área de transferência.")
        except tk.TclError:
            pass


def aviso_de_vazio(tabela, texto):
    """B0.56: frase no meio de uma tabela vazia (em vez de um quadro em branco).
    texto vazio esconde o aviso."""
    aviso = getattr(tabela, "_aviso_vazio", None)
    if aviso is None:
        try:
            fundo = ttk.Style().lookup("Treeview", "fieldbackground") or TEMA["ui_profundo"]
        except tk.TclError:
            fundo = TEMA["ui_profundo"]
        aviso = tk.Label(tabela.master, text="", bg=fundo,
                         fg=TEMA["ui_texto_fraco"], font=("Segoe UI", 10),
                         wraplength=ppx(420), justify="center")
        tabela._aviso_vazio = aviso
    if texto:
        aviso.configure(text=texto)
        aviso.place(in_=tabela, relx=0.5, rely=0.45, anchor="center")
        aviso.lift()
    else:
        aviso.place_forget()


class DialogBusca(tk.Toplevel):
    """Busca por equipamento, modulo, rotulo de fusao (nome do cliente) ou
    numero de porta - e leva o diagrama ate o achado (v2.2).
    Fica aberta enquanto voce navega pelos resultados."""

    TIPOS = {"equipamento": ("Equipamento", "box"), "modulo": ("Módulo", "layers"),
             "fusao": ("Fusão", "cable"), "porta": ("Porta", "locate-fixed")}

    def __init__(self, parent, rede, ao_escolher):
        super().__init__(parent)
        self.rede = rede
        self.ao_escolher = ao_escolher
        self.achados = []
        self.title("Buscar na rede")
        self.geometry("%dx%d" % (ppx(760), ppx(440)))
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(parent)

        topo = ttk.Frame(self, padding=8)
        topo.pack(fill="x")
        ttk.Label(topo, text="Procurar:").pack(side="left")
        self.e_termo = ttk.Entry(topo, width=40)
        self.e_termo.pack(side="left", padx=6)
        self.e_termo.bind("<KeyRelease>", lambda _: self._procurar())
        self.e_termo.bind("<Return>", lambda _: self._abrir_primeiro())
        self.e_termo.bind("<Down>", lambda _: self.lista.focus_set())
        ttk.Button(topo, text="Buscar", command=self._procurar).pack(side="left")
        ttk.Button(topo, text="Fechar", command=self.destroy).pack(side="right")

        ttk.Label(self, text="Digite parte do nome do equipamento, do módulo, do rótulo "
                             "da fusão (nome do cliente) ou o número da porta. "
                             "Clique num resultado pra ir até ele no diagrama.",
                  style="Fraco.TLabel", wraplength=ppx(700)).pack(anchor="w", padx=12)

        quadro = ttk.Frame(self, padding=8)
        quadro.pack(fill="both", expand=True)
        self.lista = ttk.Treeview(quadro, columns=("item", "detalhe"),
                                  show=("tree", "headings"), height=14)
        self.lista.heading("#0", text="Tipo")
        self.lista.heading("item", text="Item")
        self.lista.heading("detalhe", text="Detalhe")
        self.lista.column("#0", width=ppx(122), stretch=False)
        self.lista.column("item", width=ppx(250))
        self.lista.column("detalhe", width=ppx(350))
        self.lista.pack(side="left", fill="both", expand=True)
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        barra.pack(side="right", fill="y")
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.bind("<<TreeviewSelect>>", lambda _: self._abrir_selecionado())
        self.lista.bind("<Return>", lambda _: self._abrir_selecionado())

        self.status = ttk.Label(self, text="", style="Fraco.TLabel",
                                padding=(12, 0, 12, 10))
        self.status.pack(anchor="w")
        self.e_termo.focus_set()
        self.bind("<Escape>", lambda _: self.destroy())
        aviso_de_vazio(self.lista, "Digite acima o que procura: nome do equipamento, "
                                   "do cliente ou o número da porta.")

    def _procurar(self):
        termo = self.e_termo.get()
        self.achados = buscar(self.rede, termo)
        self.lista.delete(*self.lista.get_children())
        for i, achado in enumerate(self.achados):
            tipo, glifo = self.TIPOS[achado["tipo"]]
            self.lista.insert("", "end", iid=str(i),
                              image=nix_ui.icone(glifo, "fraco", 14), text=tipo,
                              values=(achado["titulo"], achado["detalhe"]))
        if not termo.strip():
            aviso_de_vazio(self.lista, "Digite acima o que procura: nome do equipamento, "
                                       "do cliente ou o número da porta.")
        elif not self.achados:
            aviso_de_vazio(self.lista, "Nada encontrado para '%s'.\nConfira a grafia ou "
                                       "tente só uma parte do nome." % termo.strip())
        else:
            aviso_de_vazio(self.lista, "")
        if not termo.strip():
            self.status.config(text="")
        else:
            self.status.config(text="%s para '%s'."
                               % (quantos(len(self.achados), "resultado"), termo.strip()))

    def _abrir_selecionado(self):
        selecao = self.lista.selection()
        if not selecao:
            return
        indice = int(selecao[0])
        if 0 <= indice < len(self.achados):
            self.ao_escolher(self.achados[indice])

    def _abrir_primeiro(self):
        if self.achados:
            self.lista.selection_set("0")
            self.ao_escolher(self.achados[0])


# ============================================================================
#  IMAGENS DOS EQUIPAMENTOS (B0.86)
# ============================================================================

LADO_MINIATURA = 320               # px do lado maior da miniatura (PNG)
TAMANHO_MAX_IMAGEM = 15 * 1024 * 1024

# O Tk nao le JPG: a miniatura da foto e feita pelo System.Drawing do Windows
# (ja vem com o Windows). Gira conforme o EXIF, como a foto aparece no celular.
_PS_MINIATURA = r"""
param([string]$Entrada, [string]$Saida, [int]$Lado)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($Entrada)
try {
  if ($img.PropertyIdList -contains 274) {
    switch ($img.GetPropertyItem(274).Value[0]) {
      3 { $img.RotateFlip('Rotate180FlipNone') }
      6 { $img.RotateFlip('Rotate90FlipNone') }
      8 { $img.RotateFlip('Rotate270FlipNone') }
    }
  }
  $f = [Math]::Min(1.0, $Lado / [Math]::Max($img.Width, $img.Height))
  $w = [Math]::Max(1, [int]($img.Width * $f))
  $h = [Math]::Max(1, [int]($img.Height * $f))
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.InterpolationMode = 'HighQualityBicubic'
  $g.DrawImage($img, 0, 0, $w, $h)
  $bmp.Save($Saida, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
} finally { $img.Dispose() }
"""


def miniatura_jpg(bruto, lado=LADO_MINIATURA):
    """PNG pequeno de uma foto JPG, ou None (fora do Windows / foto com defeito).
    Roda fora da thread da interface (leva ~1 s)."""
    if os.name != "nt":
        return None
    import shutil
    import subprocess
    import tempfile
    pasta = tempfile.mkdtemp(prefix="waspfiber_mini_")
    try:
        entrada, saida, script = (os.path.join(pasta, n) for n in ("foto.jpg", "mini.png", "mini.ps1"))
        with open(entrada, "wb") as fp:
            fp.write(bruto)
        with open(script, "w", encoding="utf-8-sig") as fp:
            fp.write(_PS_MINIATURA)
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", script, "-Entrada", entrada, "-Saida", saida, "-Lado", str(lado)],
                       timeout=60, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        if os.path.isfile(saida):
            with open(saida, "rb") as fp:
                mini = fp.read()
            return mini if nuvem.tipo_da_imagem(mini) == "png" else None
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    return None


def miniatura_png(bruto, mestre, lado=LADO_MINIATURA):
    """PNG pequeno de um PNG (pelo proprio Tk; thread da interface)."""
    import base64
    foto = tk.PhotoImage(data=bruto, format="png", master=mestre)
    fator = max(1, -(-max(foto.width(), foto.height()) // lado))
    if fator > 1:
        foto = foto.subsample(fator)
    # PhotoImage.data() so existe no Python 3.13+: o comando Tcl funciona em todos
    dados = foto.tk.call(foto.name, "data", "-format", "png")
    return dados if isinstance(dados, bytes) else base64.b64decode(dados)


def foto_que_cabe(bruto, mestre, largura, altura):
    """PhotoImage do PNG reduzido pra caber em largura x altura."""
    foto = tk.PhotoImage(data=bruto, format="png", master=mestre)
    fator = max(1, -(-foto.width() // largura), -(-foto.height() // altura))
    return foto.subsample(fator) if fator > 1 else foto


def bytes_da_imagem(conexao, iid):
    """Copia do computador ou baixa do servidor (fora da thread da interface)."""
    caminho = nuvem.caminho_local_imagem(iid)
    if caminho and os.path.isfile(caminho):
        with open(caminho, "rb") as fp:
            return fp.read()
    if conexao is None:
        raise nuvem.ErroServidor("Sem conexão com o servidor.", sem_conexao=True)
    return conexao.baixar_imagem(iid)


class DialogImagens(tk.Toplevel):
    """Fotos do local - POP / CEO / CTO (B0.87: pela tela inicial, fora do
    diagrama): miniaturas, anexar, abrir no visualizador do Windows, salvar
    uma copia e remover. Cada mudanca ja vai direto pro servidor."""

    COLUNAS = 3

    def __init__(self, tela, item):
        app = tela.app
        super().__init__(app)
        self.tela, self.app = tela, app
        self.cidade_id, self.did = tela.cidade["id"], item["id"]
        self.titulo = "%s %s" % (mapa.ROTULO_TIPO_LOCAL.get(item.get("tipo"), item.get("tipo") or ""),
                                 item.get("titulo") or "")
        self.imagens = list(item.get("imagens") or [])
        self._fotos = {}          # id da miniatura -> PhotoImage (o Tk precisa da referencia)
        self._quadros = {}
        self._sel = None
        self._ocupado = False
        t = TEMA
        self.title("Fotos - %s" % self.titulo.strip())
        self.configure(bg=t["ui_fundo"])
        self.transient(app)
        nix_ui.barra_de_titulo_escura(self)
        self.geometry("%dx%d" % (ppx(660), ppx(540)))
        self.minsize(ppx(460), ppx(360))

        topo = tk.Frame(self, bg=t["ui_fundo"])
        topo.pack(fill="x", padx=16, pady=(14, 8))
        textos = tk.Frame(topo, bg=t["ui_fundo"])
        textos.pack(side="left", fill="x", expand=True)
        tk.Label(textos, text=self.titulo.strip(), bg=t["ui_fundo"], fg=t["ui_texto"],
                 anchor="w", font=(app.fonte_ui, 12)).pack(fill="x")
        self.lbl_info = tk.Label(textos, text="", bg=t["ui_fundo"], fg=t["ui_texto_fraco"],
                                 anchor="w", font=(app.fonte_ui, 8))
        self.lbl_info.pack(fill="x")
        self.bt_anexar = nix_ui.BotaoIcone(topo, t, "image-plus", texto="Anexar foto",
                                           variante="acento", comando=self.anexar)
        self.bt_anexar.pack(side="right")

        quadro = tk.Frame(self, bg=t["ui_fundo"])
        quadro.pack(fill="both", expand=True, padx=(10, 4))
        barra = ttk.Scrollbar(quadro, orient="vertical")
        self.tela_rolagem = tk.Canvas(quadro, bg=t["ui_fundo"], highlightthickness=0, bd=0,
                                      yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.tela_rolagem.yview)
        self.tela_rolagem.pack(side="left", fill="both", expand=True)
        self.grade = tk.Frame(self.tela_rolagem, bg=t["ui_fundo"])
        janela = self.tela_rolagem.create_window(0, 0, window=self.grade, anchor="nw")
        self.grade.bind("<Configure>", lambda _e: self.tela_rolagem.configure(
            scrollregion=self.tela_rolagem.bbox("all")))
        self.tela_rolagem.bind("<Configure>",
                               lambda e: self.tela_rolagem.itemconfigure(janela, width=e.width))
        self.tela_rolagem.bind("<MouseWheel>", self._rolar)

        rodape = ttk.Frame(self, padding=(14, 8, 14, 14))
        rodape.pack(fill="x")
        self.lbl_status = ttk.Label(rodape, text="", style="Fraco.TLabel")
        self.lbl_status.pack(side="left", fill="x", expand=True)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.bt_remover = ttk.Button(rodape, text="Remover", command=self.remover)
        self.bt_remover.pack(side="right", padx=(0, 6))
        self.bt_salvar = ttk.Button(rodape, text="Salvar uma cópia...", command=self.salvar_copia)
        self.bt_salvar.pack(side="right", padx=(0, 6))
        self.bt_abrir = ttk.Button(rodape, text="Abrir", style="Acento.TButton", command=self.abrir)
        self.bt_abrir.pack(side="right", padx=(0, 6))
        self.bind("<Escape>", lambda _e: self.destroy())
        # "break": sem ele o Delete seguia pro bind_all e apagava o equipamento
        self.bind("<Delete>", lambda _e: (self.remover(), "break")[1])
        self.bind("<Return>", lambda _e: self.abrir())
        self.atualizar()

    # ---------------- lista ----------------
    def _rolar(self, evento):
        if self.tela_rolagem.yview() != (0.0, 1.0):
            self.tela_rolagem.yview_scroll(-1 if evento.delta > 0 else 1, "units")

    def atualizar(self):
        t = TEMA
        ids = [i["id"] for i in self.imagens]
        self.lbl_info.configure(text=(quantos(len(ids), "foto", "fotos")
                                      + "   ·   duplo clique abre a foto") if ids else
                                "Fotos da caixa, do poste, da etiqueta ou do lugar (JPG ou PNG)")
        for filho in self.grade.winfo_children():
            filho.destroy()
        self._quadros = {}
        if not ids:
            vazio = tk.Frame(self.grade, bg=t["ui_fundo"])
            vazio.grid(row=0, column=0, columnspan=self.COLUNAS, pady=ppx(60))
            tk.Label(vazio, image=nix_ui.icone("image", "fraco"), bg=t["ui_fundo"]).pack()
            tk.Label(vazio, text="Nenhuma foto deste local.", bg=t["ui_fundo"],
                     fg=t["ui_texto"], font=(self.app.fonte_ui, 10)).pack(pady=(8, 2))
            tk.Label(vazio, text="Clique em Anexar foto para escolher fotos do computador.",
                     bg=t["ui_fundo"], fg=t["ui_texto_fraco"],
                     font=(self.app.fonte_ui, 8)).pack()
        for i, info in enumerate(self.imagens):
            self._montar_quadro(i, info)
        for coluna in range(self.COLUNAS):
            self.grade.columnconfigure(coluna, weight=1, uniform="col")
        if self._sel not in ids:
            self._sel = None
        self._marcar()

    def _montar_quadro(self, i, info):
        t = TEMA
        quadro = tk.Frame(self.grade, bg=t["ui_painel"], highlightthickness=2,
                          highlightbackground=t["ui_painel"], cursor="hand2")
        quadro.grid(row=i // self.COLUNAS, column=i % self.COLUNAS, padx=6, pady=6, sticky="nsew")
        caixa = tk.Frame(quadro, bg=t.get("ui_profundo", t["ui_fundo"]),
                         width=ppx(180), height=ppx(135))
        caixa.pack_propagate(False)
        caixa.pack(padx=6, pady=(6, 4))
        foto = tk.Label(caixa, bg=caixa.cget("bg"), fg=t["ui_texto_fraco"], compound="top",
                        image=nix_ui.icone("image", "fraco"), text="carregando...",
                        font=(self.app.fonte_ui, 8))
        foto.pack(expand=True)
        nome = info.get("nome") or "foto"
        tk.Label(quadro, text=nome if len(nome) <= 26 else nome[:24] + "...", bg=t["ui_painel"],
                 fg=t["ui_texto"], anchor="w", font=(self.app.fonte_ui, 9)).pack(fill="x", padx=8)
        detalhe = "   ·   ".join(x for x in (str(info.get("quando") or "")[:16],
                                             str(info.get("por") or "")) if x)
        tk.Label(quadro, text=detalhe, bg=t["ui_painel"], fg=t["ui_texto_fraco"], anchor="w",
                 font=(self.app.fonte_ui, 8)).pack(fill="x", padx=8, pady=(0, 6))
        iid = info["id"]
        for parte in [quadro, caixa, foto] + list(quadro.pack_slaves()):
            parte.bind("<Button-1>", lambda _e, x=iid: self._escolher(x))
            parte.bind("<Double-Button-1>", lambda _e, x=iid: (self._escolher(x), self.abrir()))
            parte.bind("<MouseWheel>", self._rolar)
        self._quadros[iid] = quadro
        carregar_miniatura(self, self.app.conexao, info, foto, self._fotos, ppx(180), ppx(135))

    def _escolher(self, iid):
        self._sel = iid
        self._marcar()

    def _marcar(self):
        t = TEMA
        for iid, quadro in self._quadros.items():
            try:
                quadro.configure(highlightbackground=t["ui_acento"] if iid == self._sel
                                 else t["ui_painel"])
            except tk.TclError:
                pass
        estado = "normal" if self._sel and not self._ocupado else "disabled"
        for botao in (self.bt_abrir, self.bt_salvar, self.bt_remover):
            botao.configure(state=estado)

    def _info(self):
        return next((i for i in self.imagens if i["id"] == self._sel), None)

    def _mudou(self, imagens):
        self.imagens = list(imagens)
        self.tela.imagens_mudaram(self.did, self.imagens)
        if self.winfo_exists():
            self.atualizar()

    # ---------------- acoes ----------------
    def anexar(self):
        if self._ocupado:
            return
        lidos = ler_fotos_escolhidas(self, "Anexar foto ao local")
        if not lidos:
            return
        conexao = self.app.conexao
        if conexao is None:
            messagebox.showwarning("Anexar foto", "Entre no servidor para anexar fotos.", parent=self)
            return
        self._ocupado = True
        self._marcar()
        self.lbl_status.configure(text="Enviando %s..." % quantos(len(lidos), "foto", "fotos"))
        cid, did = self.cidade_id, self.did

        def trabalho():
            imagens = None
            for nome, bruto, tipo, mini in lidos:
                if mini is None and tipo == "jpg":
                    mini = miniatura_jpg(bruto)
                for dados in [bruto] + ([mini] if mini else []):
                    conexao.enviar_imagem(dados)
                    nuvem.guardar_imagem_local(dados)
                imagens = conexao.anexar_imagem_local(cid, did, {
                    "id": nuvem.id_da_imagem(bruto),
                    "mini": nuvem.id_da_imagem(mini) if mini else "",
                    "nome": nome, "quando": time.strftime("%Y-%m-%d %H:%M")})
            return imagens

        def pronto(imagens, erro):
            self._ocupado = False
            if not self.winfo_exists():
                if imagens is not None:
                    self.tela.imagens_mudaram(did, imagens)
                return
            self.lbl_status.configure(text="")
            if erro is not None:
                self._marcar()
                messagebox.showerror("Anexar foto", "Não deu para anexar:\n%s" % erro, parent=self)
                return
            self._sel = imagens[-1]["id"] if imagens else None
            self.lbl_status.configure(text="Anexada. Já está no servidor para todos verem.")
            self._mudou(imagens or [])

        em_segundo_plano(self, trabalho, pronto)

    def _com_bytes(self, ao_ter):
        """Pega os bytes da foto escolhida (fora da interface) e chama ao_ter(info, bytes)."""
        info = self._info()
        if info is None:
            return
        self.lbl_status.configure(text="Baixando a foto...")
        conexao = self.app.conexao

        def pronto(bruto, erro):
            self.lbl_status.configure(text="")
            if erro is not None:
                messagebox.showerror("Foto", "Não deu para pegar a foto:\n%s" % erro, parent=self)
                return
            ao_ter(info, bruto)

        em_segundo_plano(self, lambda: bytes_da_imagem(conexao, info["id"]), pronto)

    def abrir(self):
        self._com_bytes(lambda info, bruto: abrir_foto_no_windows(self, info["id"], bruto))

    def salvar_copia(self):
        info = self._info()
        if info is None:
            return
        ext = "." + info["id"].rsplit(".", 1)[-1]
        nome = info.get("nome") or ("foto" + ext)
        destino = filedialog.asksaveasfilename(
            parent=self, title="Salvar uma cópia da foto", initialfile=nome,
            defaultextension=ext, filetypes=[("Imagem", "*" + ext), ("Todos os arquivos", "*.*")])
        if not destino:
            return

        def gravar(_info, bruto):
            try:
                with open(destino, "wb") as fp:
                    fp.write(bruto)
                self.lbl_status.configure(text="Cópia salva em %s" % destino)
            except OSError as erro:
                messagebox.showerror("Foto", "Não deu para salvar:\n%s" % erro, parent=self)
        self._com_bytes(gravar)

    def remover(self):
        info = self._info()
        if info is None or self._ocupado:
            return
        if not messagebox.askyesno("Remover foto", "Remover \"%s\" de %s?\n\nTodos deixam de ver "
                                   "esta foto." % (info.get("nome") or "foto", self.titulo.strip()),
                                   parent=self):
            return
        conexao = self.app.conexao
        if conexao is None:
            return
        self._ocupado = True
        self._marcar()

        def pronto(imagens, erro):
            self._ocupado = False
            if erro is not None:
                self._marcar()
                messagebox.showerror("Remover foto", "Não deu para remover:\n%s" % erro, parent=self)
                return
            self._sel = None
            self.lbl_status.configure(text="Foto removida.")
            self._mudou(imagens)

        cid, did = self.cidade_id, self.did
        em_segundo_plano(self, lambda: conexao.remover_imagem_local(cid, did, info["id"]), pronto)


def distancia_texto(pontos):
    metros = distancia_rota(pontos)
    return ("%.2f km" % (metros / 1000)) if metros >= 1000 else "%.0f m" % metros


class JanelaProgresso(tk.Toplevel):
    """Barra de progresso com Cancelar (importar KML: um pedido por item)."""

    def __init__(self, pai, titulo, total):
        super().__init__(pai)
        self.title(titulo)
        self.transient(pai)
        self.resizable(False, False)
        self.configure(bg=TEMA["ui_fundo"])
        nix_ui.barra_de_titulo_escura(self)
        self.total, self.cancelado = max(1, total), False
        quadro = ttk.Frame(self, padding=18)
        quadro.pack(fill="both", expand=True)
        self.rotulo = ttk.Label(quadro, text="Preparando...", width=52)
        self.rotulo.pack(anchor="w")
        self.barra = ttk.Progressbar(quadro, maximum=self.total, length=ppx(380))
        self.barra.pack(fill="x", pady=(8, 10))
        ttk.Button(quadro, text="Cancelar", command=self._cancelar).pack(anchor="e")
        self.protocol("WM_DELETE_WINDOW", self._cancelar)
        self.update()

    def _cancelar(self):
        self.cancelado = True

    def passo(self, feitos, texto):
        self.barra["value"] = feitos
        self.rotulo.configure(text="%d de %d  ·  %s" % (feitos + 1, self.total, texto[:60]))
        self.update()

    def fechar(self):
        self.destroy()


class DialogImportarKml(DialogoBase):
    """B0.89: o que entra do KML/KMZ. Cada pasta do arquivo vira um tipo
    (ou 'pelo nome'); as linhas viram tracados da cidade."""
    OPCOES = [("AUTO", "Pelo nome (POP, CEO, CTO...)")] + \
        [(k, r) for k, r in mapa.TIPOS_LOCAL] + [("", "Não importar")]

    def __init__(self, parent, nome_arquivo, dados, usados):
        self.nome_arquivo, self.dados, self.usados = nome_arquivo, dados, usados
        self.grupos = kml.grupos(dados["pontos"])
        self.escolhas = {}
        for pasta, pontos, sugerido in self.grupos:
            tipos = {p["tipo"] for p in pontos if p["tipo"]}
            self.escolhas[pasta] = "AUTO" if len(tipos) > 1 else sugerido
        self.resultado = None
        super().__init__(parent, "Importar KML/KMZ")

    def _rotulo(self, valor):
        return dict(self.OPCOES)[valor]

    def body(self, master):
        d = self.dados
        resumo = "%s: %s e %s" % (self.nome_arquivo, quantos(len(d["pontos"]), "ponto"),
                                  quantos(len(d["linhas"]), "linha"))
        if d["poligonos"]:
            resumo += " (%s fora: o WaspFiber não usa áreas)" % quantos(d["poligonos"], "área")
        ttk.Label(master, text=resumo, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.tabela = None
        if self.grupos:
            ttk.Label(master, text="Cada pasta do arquivo entra como:", style="Fraco.TLabel").pack(
                anchor="w", pady=(10, 4))
            quadro = ttk.Frame(master)
            quadro.pack(fill="both", expand=True)
            self.tabela = ttk.Treeview(quadro, columns=("pasta", "qtd", "tipo"), show="headings",
                                       height=min(10, max(3, len(self.grupos))), selectmode="extended")
            for col, txt, larg in (("pasta", "Pasta", 260), ("qtd", "Pontos", 120), ("tipo", "Entra como", 200)):
                self.tabela.heading(col, text=txt)
                self.tabela.column(col, width=ppx(larg), anchor="w" if col != "qtd" else "e")
            for k, (pasta, pontos, _s) in enumerate(self.grupos):
                novos = len([p for p in pontos if (p["nome"] or "").strip().lower() not in self.usados])
                qtd = str(len(pontos)) if novos == len(pontos) else "%d (%d já existe%s)" % (len(pontos), len(pontos) - novos, "m" if len(pontos) - novos > 1 else "")
                self.tabela.insert("", "end", iid=str(k),
                                   values=(pasta or "(sem pasta)", qtd, self._rotulo(self.escolhas[pasta])))
            self.tabela.pack(side="left", fill="both", expand=True)
            rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.tabela.yview)
            rolagem.pack(side="right", fill="y")
            self.tabela.configure(yscrollcommand=rolagem.set)
            linha = ttk.Frame(master)
            linha.pack(fill="x", pady=(8, 0))
            ttk.Label(linha, text="Escolhidas entram como:").pack(side="left")
            self.var_tipo = tk.StringVar()
            self.combo = ttk.Combobox(linha, textvariable=self.var_tipo, state="readonly", width=30,
                                      values=[r for _, r in self.OPCOES])
            self.combo.pack(side="left", padx=(8, 0))
            self.combo.bind("<<ComboboxSelected>>", self._aplicar_tipo)
            self.tabela.bind("<<TreeviewSelect>>", self._mostrar_tipo)
            self.tabela.selection_set("0")
        self.var_tracados = tk.BooleanVar(value=bool(d["linhas"]))
        if d["linhas"]:
            ttk.Checkbutton(master, variable=self.var_tracados,
                            text="Importar as %s como traçados (aparecem no mapa)"
                                 % quantos(len(d["linhas"]), "linha")).pack(anchor="w", pady=(10, 0))
        self.var_pular = tk.BooleanVar(value=True)
        if self.grupos:
            ttk.Checkbutton(master, variable=self.var_pular,
                            text="Pular pontos com nome que já existe nesta cidade").pack(anchor="w", pady=(4, 0))
        ttk.Label(master, text="A descrição de cada ponto vira a observação do item. "
                               "Nada é apagado nem alterado no que já existe.",
                  style="Fraco.TLabel", wraplength=ppx(560), justify="left").pack(anchor="w", pady=(10, 0))
        return self.tabela

    def _selecionadas(self):
        return [self.grupos[int(i)][0] for i in self.tabela.selection()] if self.tabela else []

    def _mostrar_tipo(self, _e=None):
        sel = self._selecionadas()
        valores = {self.escolhas[p] for p in sel}
        self.var_tipo.set(self._rotulo(valores.pop()) if len(valores) == 1 else "")

    def _aplicar_tipo(self, _e=None):
        valor = {r: k for k, r in self.OPCOES}.get(self.var_tipo.get())
        if valor is None:
            return
        for iid in self.tabela.selection():
            pasta = self.grupos[int(iid)][0]
            self.escolhas[pasta] = valor
            self.tabela.set(iid, "tipo", self._rotulo(valor))

    def validate(self):
        if not any(self.escolhas.values()) and not self.var_tracados.get():
            messagebox.showwarning("Importar KML/KMZ", "Nada escolhido para importar.", parent=self)
            return False
        return True

    def apply(self):
        self.resultado = {"grupos": dict(self.escolhas), "tracados": bool(self.var_tracados.get()),
                          "pular": bool(self.var_pular.get())}


class DialogTracados(DialogoBase):
    """B0.89: os tracados da cidade - ver no mapa, renomear, excluir."""

    def __init__(self, parent, tela):
        self.tela = tela
        super().__init__(parent, "Traçados - %s" % tela.cidade["titulo"])

    def body(self, master):
        t = TEMA
        ttk.Label(master, text="Linhas importadas de KML/KMZ. Clique numa linha no mapa para ver o nome.",
                  style="Fraco.TLabel").pack(anchor="w", pady=(0, 6))
        self.lista = tk.Listbox(master, width=64, height=14, selectmode="extended",
                                bg=t["ui_campo"], fg=t["ui_texto"], highlightthickness=0,
                                selectbackground=t["ui_acento"], selectforeground=t["ui_acento_texto"],
                                activestyle="none", borderwidth=0)
        self.lista.pack(fill="both", expand=True)
        botoes = ttk.Frame(master)
        botoes.pack(fill="x", pady=(8, 0))
        ttk.Button(botoes, text="Ver no mapa", command=self._ver).pack(side="left")
        ttk.Button(botoes, text="Renomear", command=self._renomear).pack(side="left", padx=(6, 0))
        if self.tela._pode_excluir():
            ttk.Button(botoes, text="Excluir", command=self._excluir).pack(side="left", padx=(6, 0))
        self._encher()
        return self.lista

    def _encher(self):
        self.lista.delete(0, "end")
        for tr in self.tela.tracados:
            self.lista.insert("end", "%s   ·   %s%s" % (tr["nome"], distancia_texto(tr["pontos"]),
                                                       ("   ·   " + tr["pasta"]) if tr.get("pasta") else ""))

    def _escolhidos(self):
        return [self.tela.tracados[i] for i in self.lista.curselection()]

    def _ver(self):
        sel = self._escolhidos()
        if sel:
            pts = [p for tr in sel for p in tr["pontos"]]
            lats, lons = [p[0] for p in pts], [p[1] for p in pts]
            self.tela.mapa_cidade.mostrar_area([min(lats), min(lons), max(lats), max(lons)])

    def _renomear(self):
        sel = self._escolhidos()
        if len(sel) == 1 and self.tela.renomear_tracado(sel[0]):
            self._encher()

    def _excluir(self):
        if self.tela.excluir_tracados(self._escolhidos()):
            self._encher()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Fechar", width=12, command=self.cancel).pack(side="right", padx=4)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


def caixa_de_texto(pai, altura=6, largura=48):
    """Texto de varias linhas no tema (Enter pula linha, nao fecha o dialogo)."""
    t = TEMA
    caixa = tk.Text(pai, width=largura, height=altura, wrap="word", bd=0, undo=True,
                    bg=t["ui_painel"], fg=t["ui_texto"], insertbackground=t["ui_texto"],
                    highlightthickness=1, highlightbackground=t["ui_borda"],
                    highlightcolor=t["ui_acento"], font=("TkDefaultFont", 10), padx=6, pady=4)
    caixa.bind("<Return>", lambda _e: (caixa.insert("insert", "\n"), "break")[1])
    return caixa


class DialogObservacao(DialogoBase):
    """Observacao de um item do mapa (B0.88): POP, CEO, CTO, Reserva Tecnica, Falha."""

    def __init__(self, parent, item):
        self.item, self.resultado = item, None
        nome = "%s %s" % (mapa.ROTULO_TIPO_LOCAL.get(item.get("tipo"), item.get("tipo") or ""),
                          item.get("titulo") or "")
        super().__init__(parent, "Observação - %s" % nome.strip())

    def body(self, master):
        item = self.item
        ttk.Label(master, text="O que o técnico precisa saber deste lugar (acesso, referência, "
                               "o que encontrou, o que falta fazer):", wraplength=ppx(440),
                  justify="left").pack(anchor="w", pady=(2, 6))
        self.t_obs = caixa_de_texto(master, altura=9, largura=56)
        self.t_obs.insert("1.0", item.get("observacao") or "")
        self.t_obs.pack(fill="both", expand=True)
        quem = " em ".join(x for x in (item.get("observacao_por"), item.get("observacao_em")) if x)
        if quem:
            ttk.Label(master, text="Última alteração: %s" % quem, style="Fraco.TLabel").pack(
                anchor="w", pady=(6, 0))
        return self.t_obs

    def apply(self):
        self.resultado = self.t_obs.get("1.0", "end").strip()


def ler_fotos_escolhidas(janela, titulo):
    """Pergunta os arquivos e le: [(nome, bytes, 'jpg'|'png', mini_png ou None)]."""
    caminhos = filedialog.askopenfilenames(
        parent=janela, title=titulo,
        filetypes=[("Imagens (JPG, PNG)", "*.jpg *.jpeg *.png"), ("Todos os arquivos", "*.*")])
    lidos = []
    for caminho in caminhos or ():
        nome = os.path.basename(caminho)
        try:
            with open(caminho, "rb") as fp:
                bruto = fp.read()
        except OSError as erro:
            messagebox.showerror(titulo, "Não deu para ler %s:\n%s" % (nome, erro), parent=janela)
            continue
        tipo = nuvem.tipo_da_imagem(bruto)
        if tipo is None:
            messagebox.showwarning(titulo, "%s não é uma imagem JPG ou PNG." % nome, parent=janela)
            continue
        if len(bruto) > TAMANHO_MAX_IMAGEM:
            messagebox.showwarning(titulo, "%s é grande demais (máximo %d MB)."
                                   % (nome, TAMANHO_MAX_IMAGEM // (1024 * 1024)), parent=janela)
            continue
        try:
            mini = miniatura_png(bruto, janela) if tipo == "png" else None
        except (tk.TclError, ValueError):     # PNG que o Tk nao le: segue sem miniatura
            mini = None
        lidos.append((nome, bruto, tipo, mini))
    return lidos


def carregar_miniatura(janela, conexao, info, rotulo, cache, largura, altura):
    """Poe a miniatura da foto no rotulo (baixa fora da interface se precisar)."""
    alvo = info.get("mini") or ""
    if not alvo:
        rotulo.configure(text="sem prévia\n(clique duplo abre)")
        return

    def mostrar(foto):
        try:
            rotulo.configure(image=foto, text="")
        except tk.TclError:
            pass                       # a lista foi refeita nesse meio tempo

    chave = (alvo, largura, altura)
    if chave in cache:
        mostrar(cache[chave])
        return

    def pronto(bruto, erro):
        if erro is not None or not bruto:
            try:
                rotulo.configure(text="sem prévia (sem internet)" if getattr(
                    erro, "sem_conexao", False) else "sem prévia")
            except tk.TclError:
                pass
            return
        try:
            cache[chave] = foto_que_cabe(bruto, janela, largura, altura)
        except tk.TclError:
            return
        mostrar(cache[chave])

    em_segundo_plano(janela, lambda: bytes_da_imagem(conexao, alvo), pronto)


def abrir_foto_no_windows(janela, iid, bruto):
    caminho = nuvem.caminho_local_imagem(iid)
    if not (caminho and os.path.isfile(caminho)):
        nuvem.guardar_imagem_local(bruto)
    try:
        if hasattr(os, "startfile"):
            os.startfile(caminho)
        else:
            import webbrowser
            webbrowser.open("file://" + caminho)
    except OSError as erro:
        messagebox.showerror("Foto", "Não deu para abrir a foto:\n%s" % erro, parent=janela)


class DialogPendencias(tk.Toplevel):
    """O que merece atencao na rede + quanto ainda cabe de cliente (v2.2)."""

    def __init__(self, parent, rede, ao_escolher, ao_exportar):
        super().__init__(parent)
        self.rede = rede
        self.ao_escolher = ao_escolher
        self.ao_exportar = ao_exportar
        self.itens = []
        self.title("Pendências e capacidade")
        self.geometry("%dx%d" % (ppx(1000), ppx(560)))
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(parent)

        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=8, pady=8)

        aba1 = ttk.Frame(abas)
        abas.add(aba1, text="Pendências")
        ttk.Label(aba1, text="Duplo clique leva até o item no diagrama.",
                  style="Fraco.TLabel").pack(anchor="w", padx=6, pady=6)
        self.tabela = ttk.Treeview(aba1, columns=("grav", "tipo", "item", "detalhe"),
                                   show="headings")
        for coluna, titulo, largura in (("grav", "Gravidade", 90), ("tipo", "Tipo", 150),
                                        ("item", "Item", 280), ("detalhe", "Detalhe", 400)):
            self.tabela.heading(coluna, text=titulo)
            self.tabela.column(coluna, width=largura)
        self.tabela.pack(fill="both", expand=True, padx=6)
        self.tabela.tag_configure("erro", foreground=TEMA["ui_erro"])
        self.tabela.tag_configure("aviso", foreground=TEMA["ui_aviso"])
        self.tabela.tag_configure("info", foreground=TEMA["ui_texto_fraco"])
        self.tabela.bind("<Double-Button-1>", lambda _: self._abrir())

        aba2 = ttk.Frame(abas)
        abas.add(aba2, text="Capacidade (portas livres)")
        self.tabela_cap = ttk.Treeview(
            aba2, columns=("eq", "tipo", "total", "usadas", "livres", "ocup"),
            show="headings")
        for coluna, titulo, largura in (("eq", "Equipamento", 300), ("tipo", "Tipo", 110),
                                        ("total", "Total", 70), ("usadas", "Em uso", 70),
                                        ("livres", "Livres", 70), ("ocup", "Ocupação", 90)):
            self.tabela_cap.heading(coluna, text=titulo)
            self.tabela_cap.column(coluna, width=largura)
        self.tabela_cap.pack(fill="both", expand=True, padx=6, pady=6)

        rodape = ttk.Frame(self, padding=(10, 0, 10, 10))
        rodape.pack(fill="x")
        self.resumo = ttk.Label(rodape, text="", style="Fraco.TLabel")
        self.resumo.pack(side="left")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="Exportar CSV",
                   command=self.ao_exportar).pack(side="right", padx=6)
        ttk.Button(rodape, text="Atualizar", command=self.atualizar).pack(side="right")
        self.atualizar()
        self.bind("<Escape>", lambda _: self.destroy())

    def atualizar(self):
        self.itens = pendencias(self.rede)
        self.tabela.delete(*self.tabela.get_children())
        for i, item in enumerate(self.itens):
            self.tabela.insert("", "end", iid=str(i), tags=(item["gravidade"],),
                               values=(item["gravidade"].upper(), item["tipo"],
                                       item["item"], item["detalhe"]))
        self.tabela_cap.delete(*self.tabela_cap.get_children())
        for linha in resumo_capacidade(self.rede):
            self.tabela_cap.insert("", "end",
                                   values=(linha["equipamento"], linha["tipo"],
                                           linha["total"], linha["usadas"],
                                           linha["livres"], "%.1f%%" % linha["ocupacao"]))
        aviso_de_vazio(self.tabela, "" if self.itens else
                       "Nenhuma pendência — tudo certo neste diagrama.")
        aviso_de_vazio(self.tabela_cap, "" if self.tabela_cap.get_children() else
                       "Nenhuma porta neste diagrama ainda.")
        erros = sum(1 for i in self.itens if i["gravidade"] == "erro")
        avisos = sum(1 for i in self.itens if i["gravidade"] == "aviso")
        livres = sum(l["livres"] for l in resumo_capacidade(self.rede))
        self.resumo.config(text="%s, %s, %s no total  |  "
                                "%s na rede"
                           % (quantos(erros, "erro"), quantos(avisos, "aviso"),
                              quantos(len(self.itens), "item", "itens"),
                              quantos(livres, "porta livre", "portas livres")))

    def _abrir(self):
        selecao = self.tabela.selection()
        if not selecao:
            return
        indice = int(selecao[0])
        if 0 <= indice < len(self.itens):
            item = self.itens[indice]
            if item.get("chave"):
                self.ao_escolher({"chave": item["chave"], "eq_id": item["chave"][0]})


# ============================================================================
#  INTERFACE: JANELA PRINCIPAL
# ============================================================================

# ============================================================================
#  TELA INICIAL: CIDADES E DIAGRAMAS (B0.36)
# ============================================================================

# Símbolos de cada tipo de local, compartilhados com o Android.
ICONE_LOCAL = {"POP": "local-pop", "CEO": "local-ceo", "CTO": "local-cto",
               "RESERVA": "local-reserva", "FALHA": "local-falha", "POSTE": "local-poste"}
# B0.88: itens do mapa que nao tem diagrama de fusao - so observacao e fotos
# (B1.8: o poste tambem; ele abre a lista do que esta preso nele)
TIPOS_SEM_DIAGRAMA = ("RESERVA", "FALHA", "POSTE")
PREFIXO_NOME_LOCAL = {"RESERVA": "Reserva", "FALHA": "Falha", "POSTE": "Poste"}
TIPOS_NO_POSTE = mapa.TIPOS_NO_POSTE        # B1.8: CEO, CTO e Reserva Tecnica


def sem_diagrama(item):
    return (item or {}).get("tipo") in TIPOS_SEM_DIAGRAMA


def resolver_postes(itens):
    """B1.8: o mesmo que o servidor faz (e repetido aqui pra servidor antigo
    ou lista guardada): o que esta preso num poste fica na coordenada dele, e
    o poste ganha "no_poste" = [{id, tipo, titulo}]. Vinculo com algo que nao
    e (mais) poste e ignorado."""
    postes = {i["id"]: i for i in itens if i.get("tipo") == "POSTE"}
    for p in postes.values():
        p["no_poste"] = []
    for i in itens:
        p = postes.get(i.get("poste") or "")
        if p is None or i.get("tipo") not in TIPOS_NO_POSTE:
            i["poste"] = ""
            continue
        p["no_poste"].append({"id": i["id"], "tipo": i["tipo"], "titulo": i["titulo"]})
        if p.get("tem_coordenada") and p.get("lat") is not None:
            i.update(lat=p["lat"], lon=p["lon"], tem_coordenada=True)
    # B1.8: o que nao esta preso mas fica no mesmo lugar do poste (ate kml.RAIO_POSTE_M)
    # sumia embaixo do pino dele: o poste passa a contar e listar ("no_local") e o
    # item ganha "junto_de" (so pra mostrar; o vinculo continua sendo o "poste")
    com_lugar = [p for p in postes.values() if p.get("tem_coordenada") and p.get("lat") is not None]
    for p in postes.values():
        p["no_local"] = []
    for i in itens:
        i["junto_de"] = ""
        if i.get("tipo") == "POSTE" or i.get("poste") or i.get("lat") is None or not com_lugar:
            continue
        perto = min(com_lugar, key=lambda p: kml.distancia_m(i["lat"], i["lon"], p["lat"], p["lon"]))
        if kml.distancia_m(i["lat"], i["lon"], perto["lat"], perto["lon"]) <= kml.RAIO_POSTE_M:
            i["junto_de"] = perto["id"]
            perto["no_local"].append({"id": i["id"], "tipo": i["tipo"], "titulo": i["titulo"]})
    return itens


def no_lugar_do_poste(poste):
    """B1.8: tudo o que aparece no poste - preso nele e so no mesmo lugar."""
    return list((poste or {}).get("no_poste") or []) + list((poste or {}).get("no_local") or [])


def nome_local_sugerido(tipo, existentes):
    """B0.56: "CTO 04" = proximo numero livre daquele tipo de local na cidade."""
    base = PREFIXO_NOME_LOCAL.get(tipo, tipo)
    usados = {n.strip().lower() for n in existentes}
    i = 1
    while ("%s %02d" % (base, i)).lower() in usados:
        i += 1
    return "%s %02d" % (base, i)


class DialogNovoDiagrama(DialogoBase):
    """Novo item do mapa numa cidade: POP, CEO, CTO (com diagrama de fusao) ou
    Reserva Tecnica / Falha (B0.88: so observacao e fotos), o nome e a observacao."""

    SEM_POSTE = "(nenhum - localização própria)"

    def __init__(self, parent, cidade, existentes=(), postes=(), poste=""):
        """postes = [(id, titulo)] da cidade (B1.8); poste = ja vem preso nele
        (da janela do poste: so CEO, CTO e Reserva Tecnica)."""
        self.cidade = cidade
        self.resultado = None
        self.existentes = list(existentes)
        self.postes = list(postes)
        self.poste_fixo = poste
        self._sugestao = ""
        super().__init__(parent, "Adicionar ao mapa - %s" % cidade["titulo"])

    def body(self, master):
        ttk.Label(master, text="Tipo:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_tipo = tk.StringVar(value=mapa.ROTULO_TIPO_LOCAL["CTO"])
        tipos = [r for k, r in mapa.TIPOS_LOCAL if not self.poste_fixo or k in TIPOS_NO_POSTE]
        cb = ttk.Combobox(master, textvariable=self.var_tipo, state="readonly", width=28,
                          values=tipos)
        cb.grid(row=0, column=1, pady=3, sticky="w")
        cb.bind("<<ComboboxSelected>>", self._sugerir)
        # B1.8: CEO / CTO / Reserva Tecnica pode ja nascer presa num poste
        self.lbl_poste = ttk.Label(master, text="No poste:")
        self.var_poste = tk.StringVar(value=next((t for i, t in self.postes if i == self.poste_fixo),
                                                 self.SEM_POSTE))
        self.cb_poste = ttk.Combobox(master, textvariable=self.var_poste, state="readonly", width=28,
                                     values=[self.SEM_POSTE] + [t for _, t in self.postes])
        self.cb_poste.bind("<<ComboboxSelected>>", lambda _e: self._dica())
        ttk.Label(master, text="Nome / identificação:").grid(row=1, column=0, sticky="w", pady=3)
        self.e_nome = ttk.Entry(master, width=31)
        self.e_nome.grid(row=1, column=1, pady=3, sticky="w")
        self._sugerir()
        self.var_mapa = tk.BooleanVar(value=True)
        ttk.Checkbutton(master, text="Marcar a localização no mapa em seguida",
                        variable=self.var_mapa).grid(row=2, column=0, columnspan=2,
                                                     sticky="w", pady=(8, 0))
        ttk.Label(master, text="Observação (opcional):").grid(row=3, column=0, columnspan=2,
                                                               sticky="w", pady=(10, 2))
        self.t_obs = caixa_de_texto(master, altura=3)
        self.t_obs.grid(row=4, column=0, columnspan=2, sticky="we")
        self.lbl_dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(380),
                                  justify="left")
        self.lbl_dica.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._dica()
        return self.e_nome

    def _tipo(self):
        return {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "CTO")

    def _poste(self):
        if self._tipo() not in TIPOS_NO_POSTE:
            return ""
        return next((i for i, t in self.postes if t == self.var_poste.get()), "")

    def _dica(self):
        tipo = self._tipo()
        if tipo in TIPOS_NO_POSTE and self.postes:
            self.lbl_poste.grid(row=6, column=0, sticky="w", pady=(8, 3))
            self.cb_poste.grid(row=6, column=1, sticky="w", pady=(8, 3))
        else:
            self.lbl_poste.grid_remove()
            self.cb_poste.grid_remove()
        if tipo == "POSTE":
            texto = ("Sem diagrama de fusão: depois prenda nele as CEOs, CTOs e Reservas "
                     "Técnicas (elas ficam na localização do poste).")
        elif tipo in TIPOS_SEM_DIAGRAMA:
            texto = "Sem diagrama de fusão: só a observação e as fotos (o técnico completa pelo celular)."
        else:
            texto = "Ex.: POP Centro, CEO-012, CTO Rua das Flores 03"
        if self._poste():
            texto += "\nPreso no poste: a localização é a do poste."
        self.lbl_dica.configure(text=texto)

    def _sugerir(self, _=None):
        if hasattr(self, "lbl_dica"):
            self._dica()          # trocou o tipo: dica e escolha do poste mudam mesmo com nome digitado
        atual = self.e_nome.get().strip()
        if atual and atual != self._sugestao:
            return
        tipo = {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "CTO")
        self._sugestao = nome_local_sugerido(tipo, self.existentes)
        self.e_nome.delete(0, "end")
        self.e_nome.insert(0, self._sugestao)
        self.e_nome.select_range(0, "end")

    def validate(self):
        if not self.e_nome.get().strip():
            messagebox.showwarning("Novo diagrama", "Informe o nome do local.", parent=self)
            return False
        return True

    def apply(self):
        tipo = {r: k for k, r in mapa.TIPOS_LOCAL}.get(self.var_tipo.get(), "")
        poste = self._poste()
        # preso no poste: a localizacao ja e a do poste, nao precisa marcar
        self.resultado = (tipo, self.e_nome.get().strip(), bool(self.var_mapa.get()) and not poste,
                          self.t_obs.get("1.0", "end").strip(), poste)


class DialogPoste(DialogoBase):
    """B1.8: o poste nao tem diagrama - abre esta janela com o que esta preso
    nele (CEO, CTO, Reserva Tecnica). resultado: ("abrir", id), ("tirar", id),
    ("vincular", id), ("novo",) ou None (fechou)."""

    def __init__(self, parent, tela, poste):
        self.tela, self.poste, self.resultado = tela, poste, None
        super().__init__(parent, "Poste - %s" % poste["titulo"])

    def body(self, master):
        p = self.poste
        cab = ttk.Frame(master)
        cab.pack(fill="x")
        ttk.Label(cab, text="  " + p["titulo"], compound="left", style="Titulo.TLabel",
                  image=nix_ui.icone("local-poste", cor_do_local("POSTE"), 18)).pack(side="left")
        ttk.Label(master, style="Fraco.TLabel", text=(
            mapa.formatar_coordenada(p["lat"], p["lon"]) if p.get("tem_coordenada")
            else "Sem localização no mapa: marque o poste para os equipamentos aparecerem no mapa.")
        ).pack(anchor="w", pady=(2, 10))
        no_poste = [self.tela._item(e["id"]) or e for e in p.get("no_poste") or []]
        ttk.Label(master, text="Equipamentos neste poste (%d):" % len(no_poste)).pack(anchor="w")
        lista = ttk.Frame(master)
        lista.pack(fill="x", pady=(4, 10))
        if not no_poste:
            ttk.Label(lista, style="Fraco.TLabel", wraplength=ppx(400), justify="left",
                      text="Nenhum ainda. CEO, CTO e Reserva Técnica presos no poste ficam na "
                           "localização dele e aparecem no pino do poste.").pack(anchor="w")
        for e in no_poste:
            linha = ttk.Frame(lista)
            linha.pack(fill="x", pady=2)
            ttk.Label(linha, compound="left", width=40,
                      text="  %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"]), e["titulo"]),
                      image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"),
                                         cor_do_local(e["tipo"]) or "fraco", 14)).pack(side="left")
            ttk.Button(linha, text="Tirar do poste",
                       command=lambda d=e["id"]: self._fim(("tirar", d))).pack(side="right")
            ttk.Button(linha, text="Diagrama" if not sem_diagrama(e) else "Abrir",
                       command=lambda d=e["id"]: self._fim(("abrir", d))).pack(side="right", padx=(0, 6))
        juntos = [self.tela._item(e["id"]) or e for e in p.get("no_local") or []]
        if juntos:
            ttk.Label(master, text="No mesmo lugar, sem vínculo (%d):" % len(juntos)).pack(anchor="w")
            lista2 = ttk.Frame(master)
            lista2.pack(fill="x", pady=(4, 10))
            for e in juntos:
                linha = ttk.Frame(lista2)
                linha.pack(fill="x", pady=2)
                ttk.Label(linha, compound="left", width=40,
                          text="  %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"] or "?"), e["titulo"]),
                          image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"),
                                             cor_do_local(e["tipo"]) or "fraco", 14)).pack(side="left")
                if e.get("tipo") in TIPOS_NO_POSTE:
                    ttk.Button(linha, text="Prender no poste",
                               command=lambda d=e["id"]: self._fim(("vincular", d))).pack(side="right")
                ttk.Button(linha, text="Diagrama" if not sem_diagrama(e) else "Abrir",
                           command=lambda d=e["id"]: self._fim(("abrir", d))).pack(side="right", padx=(0, 6))
        botoes = ttk.Frame(master)
        botoes.pack(fill="x")
        ttk.Button(botoes, text="Novo equipamento no poste", style="Acento.TButton",
                   command=lambda: self._fim(("novo",))).pack(side="left")
        ttk.Button(botoes, text="Colocar um que já existe",
                   command=self._vincular).pack(side="left", padx=(6, 0))
        return None

    def _vincular(self):
        titulos = {i["id"]: i["titulo"] for i in self.tela.itens}
        opcoes = [(i["id"], "%s  ·  %s%s" % (mapa.ROTULO_TIPO_LOCAL.get(i["tipo"], i["tipo"]), i["titulo"],
                                            "   (está no poste %s)" % titulos.get(i["poste"], "?")
                                            if i.get("poste") else ""))
                  for i in self.tela.itens
                  if i.get("tipo") in TIPOS_NO_POSTE and i.get("poste") != self.poste["id"]]
        if not opcoes:
            messagebox.showinfo("Colocar no poste", "Não há CEO, CTO nem Reserva Técnica fora deste poste.",
                                parent=self)
            return
        escolha = DialogEscolherLista(self, "Colocar no poste %s" % self.poste["titulo"],
                                      "Qual equipamento fica neste poste? (a localização dele passa "
                                      "a ser a do poste)", opcoes).resultado
        if escolha:
            self._fim(("vincular", escolha))

    def _fim(self, acao):
        self.resultado = acao
        self.cancel()

    def buttonbox(self):
        self._folga_do_corpo()
        caixa = ttk.Frame(self, padding=(16, 4, 12, 12))
        ttk.Button(caixa, text="Fechar", width=12, command=self.cancel).pack(side="right", padx=4)
        self.bind("<Escape>", self.cancel)
        caixa.pack(fill="x")


# As cores identificam o tipo no mapa e nas etiquetas.
COR_LOCAL = {"POP": "#406695", "CEO": "#925a23", "CTO": "#236e62",
             "RESERVA": "#6a4c9c", "FALHA": "#b3362f", "POSTE": "#5b6470"}
COR_LOCAL_ESCURO = {"POP": "#a3bde4", "CEO": "#e0b17d", "CTO": "#8ccab8",
                    "RESERVA": "#c4b1e6", "FALHA": "#f2a199", "POSTE": "#b8c0ca"}


def icones_do_mapa():
    return {tipo: nix_ui.icone(glifo, "branco", 32) for tipo, glifo in ICONE_LOCAL.items()}


def cor_do_local(tipo):
    return (COR_LOCAL_ESCURO if TEMA["escuro"] else COR_LOCAL).get(tipo)


class Selo(tk.Label):
    """Etiqueta pequena colorida: POP / CEO / CTO."""

    def __init__(self, pai, texto, cor, fundo, fonte):
        super().__init__(pai, text=texto, fg=cor, bg=misturar(fundo, cor, 0.16),
                         font=(fonte, 7, "bold"), padx=6, pady=1)


AcaoLista = namedtuple("AcaoLista", "nome_icone dica comando")


class LinhaLista(tk.Frame):
    """Cidades e locais. Um único menu contextual atende todas as linhas."""

    def __init__(self, pai, tema, icone, titulo, detalhe="", direita="", ao_clicar=None,
                 ao_duplo=None, fonte="TkDefaultFont", estilo="lista", selo=None,
                 fonte_titulo=None, cor_icone=None, acoes=()):
        self.tema, self.estilo, self.selecionado = tema, estilo, False
        self.nome_icone, self.cor_icone = icone, cor_icone
        self.cor_base = pai.cget("bg")
        super().__init__(pai, bg=self.cor_base, cursor="hand2")
        self.columnconfigure(2, weight=1)
        self.barra = tk.Frame(self, bg=self.cor_base, width=3)
        self.barra.grid(row=0, column=0, rowspan=2, sticky="ns")
        self.img = tk.Label(self, image=nix_ui.icone(icone, cor_icone or "fraco"), bg=self.cor_base)
        self.img.grid(row=0, column=1, rowspan=2, padx=(11, 9), pady=12, sticky="n")
        linha_titulo = tk.Frame(self, bg=self.cor_base)
        linha_titulo.grid(row=0, column=2, sticky="we", pady=(10, 0))
        self.selo = None
        if selo:
            self.selo = Selo(linha_titulo, selo[0], selo[1], self.cor_base, fonte)
            self.selo.pack(side="right", padx=(4, 0))
        self.lbl_titulo = tk.Label(linha_titulo, text=titulo, bg=self.cor_base, fg=tema["ui_texto"],
                                   font=(fonte_titulo or fonte, 10), anchor="w", justify="left")
        self.lbl_titulo.pack(side="left", fill="x", expand=True)
        self.lbl_detalhe = tk.Label(self, text=detalhe, bg=self.cor_base, fg=tema["ui_texto_fraco"],
                                    anchor="w", justify="left", font=(fonte, 9))
        self.lbl_detalhe.grid(row=1, column=2, columnspan=2, sticky="we", padx=(0, 10), pady=(1, 10))
        for texto in (self.lbl_titulo, self.lbl_detalhe):
            texto.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 4, 60)))
        self.lbl_direita = tk.Label(self, text=direita, bg=self.cor_base, fg=tema["ui_texto_fraco"],
                                    anchor="e", font=(fonte, 9))
        if direita:
            self.lbl_direita.grid(row=0, column=3, padx=(4, 10))
        self.botoes_acao = [AcaoLista(*a) for a in acoes]
        self.mais = None
        if self.botoes_acao:
            self.mais = nix_ui.BotaoIcone(self, tema, "ellipsis", dica="Ações de " + titulo,
                                          comando=self._mostrar_acoes)
            self.mais.grid(row=0, column=3, padx=(5, 6), pady=(7, 0))
        self._fundos = (self, self.img, linha_titulo, self.lbl_titulo, self.lbl_detalhe,
                        self.lbl_direita)
        for parte in self._fundos + ((self.selo,) if self.selo else ()):
            parte.bind("<Enter>", lambda _e: self._pintar(True))
            parte.bind("<Leave>", lambda _e: self._pintar(False))
            if ao_clicar:
                parte.bind("<ButtonRelease-1>", lambda _e: ao_clicar())
            if ao_duplo:
                parte.bind("<Double-Button-1>", lambda _e: ao_duplo())
            if self.mais:
                parte.bind("<Button-3>", self._mostrar_acoes)

    def _mostrar_acoes(self, evento=None):
        menu = self.winfo_toplevel().menu_contexto
        x = evento.x_root if evento else self.mais.winfo_rootx()
        y = evento.y_root if evento else self.mais.winfo_rooty() + self.mais.winfo_height()
        itens = [(a.nome_icone, a.dica, "", a.comando) for a in self.botoes_acao]
        menu.abrir_em(x, y, itens)

    def _pintar(self, hover=False):
        t = self.tema
        fundo = t["ui_selecao"] if self.selecionado else t["ui_hover"] if hover else self.cor_base
        for parte in self._fundos:
            parte.configure(bg=fundo)
        if self.selo is not None:
            self.selo.configure(bg=misturar(fundo, self.selo.cget("fg"), 0.11))
        self.barra.configure(bg=t["ui_acento"] if self.selecionado else fundo)
        if self.mais:
            self.mais._sair()
        self.img.configure(image=nix_ui.icone(self.nome_icone, self.cor_icone or (
            "acento" if self.selecionado else "texto" if hover else "fraco")))

    def marcar(self, sim):
        self.selecionado = sim
        self.lbl_titulo.configure(fg=self.tema["ui_acento"] if sim else self.tema["ui_texto"])
        self._pintar()


class ListaRolavel(tk.Frame):
    """Coluna com rolagem (Canvas + Frame), a roda do mouse funciona em cima
    de qualquer linha."""

    def __init__(self, pai, tema, fundo=None):
        fundo = fundo or tema["ui_fundo"]
        super().__init__(pai, bg=fundo)
        self.tema = tema
        barra = ttk.Scrollbar(self, orient="vertical")
        self.tela = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0,
                              yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.tela.yview)
        self.tela.pack(side="left", fill="both", expand=True)
        self.corpo = tk.Frame(self.tela, bg=fundo)
        janela = self.tela.create_window(0, 0, window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", lambda _e: self.tela.configure(
            scrollregion=self.tela.bbox("all")))
        self.tela.bind("<Configure>", lambda e: self.tela.itemconfigure(janela, width=e.width))

    def limpar(self):
        for filho in self.corpo.winfo_children():
            filho.destroy()
        self.tela.yview_moveto(0)

    def ligar_roda(self):
        def rolar(evento):
            if getattr(evento, "num", None) == 4 or getattr(evento, "delta", 0) > 0:
                self.tela.yview_scroll(-2, "units")
            else:
                self.tela.yview_scroll(2, "units")
            return "break"

        def ligar(widget):
            for sequencia in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(sequencia, rolar, add="+")
            for filho in widget.winfo_children():
                ligar(filho)
        ligar(self.tela)
        ligar(self.corpo)


def _quando(segundos):
    try:
        return time.strftime("%d/%m/%Y  %H:%M", time.localtime(segundos))
    except (OverflowError, OSError, ValueError):
        return ""


def marca_wordmark(pai, tema, fonte_titulo, fonte, tamanho_logo=48, subtitulo=True):
    """Assinatura horizontal da marca."""
    caixa = tk.Frame(pai, bg=pai.cget("bg"))
    tk.Label(caixa, image=nix_ui.logo_cabecalho(tamanho_logo), bg=pai.cget("bg")).pack(side="left")
    textos = tk.Frame(caixa, bg=pai.cget("bg"))
    textos.pack(side="left", padx=(12, 0))
    nome = tk.Frame(textos, bg=pai.cget("bg"))
    nome.pack(anchor="w")
    for parte, cor in (("Wasp", "ui_texto"), ("Fiber", "ui_acento")):
        tk.Label(nome, text=parte, bg=pai.cget("bg"), fg=tema[cor],
                 font=(fonte_titulo, 15), bd=0, padx=0).pack(side="left")
    nix_ui.Tooltip(nome, "%s %s" % (APP_NOME, VERSAO), tema)
    if subtitulo:
        tk.Label(textos, text="Documentação de redes de fibra óptica (FTTH)",
                 bg=pai.cget("bg"), fg=tema["ui_texto_fraco"], font=(fonte, 8)).pack(anchor="w")
    return caixa


class DialogNovaCidade(DialogoBase):
    """Cadastra (ou edita) uma cidade no servidor da empresa. B0.51: primeiro o
    ESTADO, depois a cidade escolhida na lista de municipios daquele estado;
    ao escolher, o mapa da tela vai pra cidade (ao_escolher(bbox)).
    buscar_municipios(uf) -> [{nome, bbox}] (vazio/erro = digita o nome)."""

    def __init__(self, parent, cidade=None, buscar_municipios=None, ao_escolher=None, ufs=None):
        self.cidade = cidade            # editando uma cidade existente (B0.45)
        self.ufs = tuple(ufs or nuvem.UFS)   # B0.52: so os estados atendidos
        self.buscar_municipios = buscar_municipios
        self.ao_escolher = ao_escolher
        self.municipios = []
        self.visiveis = []
        self.area = None
        self.resultado = None
        super().__init__(parent, "Editar cidade" if cidade else "Nova cidade")

    def body(self, master):
        ttk.Label(master, text="1. Estado:").grid(row=0, column=0, sticky="w", pady=3)
        self.var_uf = tk.StringVar(value=(self.cidade or {}).get("uf", ""))
        self.cb_uf = ttk.Combobox(master, textvariable=self.var_uf, width=6, state="readonly",
                                  values=self.ufs)
        self.cb_uf.grid(row=0, column=1, sticky="w", pady=3)
        self.cb_uf.bind("<<ComboboxSelected>>", lambda e: self._carregar_uf())
        ttk.Label(master, text="2. Cidade:").grid(row=1, column=0, sticky="w", pady=(10, 3))
        self.var_nome = tk.StringVar(value=(self.cidade or {}).get("nome", ""))
        self.e_nome = ttk.Entry(master, textvariable=self.var_nome, width=40)
        self.e_nome.grid(row=1, column=1, sticky="we", pady=(10, 3))
        self.var_nome.trace_add("write", lambda *a: self._filtrar())
        quadro = ttk.Frame(master)
        quadro.grid(row=2, column=1, sticky="nsew", pady=(2, 0))
        self.lista = tk.Listbox(quadro, width=40, height=12, bg=TEMA["ui_campo"], fg=TEMA["ui_texto"],
                                highlightthickness=0, selectbackground=TEMA["ui_acento"],
                                selectforeground=TEMA["ui_acento_texto"], activestyle="none", borderwidth=0,
                                exportselection=False)
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left", fill="both", expand=True)
        barra.pack(side="left", fill="y")
        self.lista.bind("<<ListboxSelect>>", lambda e: self._escolheu())
        self.lista.bind("<Double-Button-1>", lambda e: self.ok())
        self.lbl_dica = ttk.Label(master, text="", style="Fraco.TLabel", wraplength=ppx(360), justify="left")
        self.lbl_dica.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        if self.var_uf.get():
            self._carregar_uf(manter_nome=True)
        else:
            self.lbl_dica.configure(text="Escolha o estado: aparecem as cidades dele.")
        return self.e_nome if self.var_uf.get() else self.cb_uf

    def _carregar_uf(self, manter_nome=False):
        uf = self.var_uf.get()
        self.municipios, self.area = [], None
        if uf and self.buscar_municipios:
            try:
                self.municipios = list(self.buscar_municipios(uf) or [])
            except Exception:
                self.municipios = []
        if self.municipios:
            self.lbl_dica.configure(text="%d cidades. Digite pra procurar e escolha na lista: "
                                         "o mapa vai pra cidade." % len(self.municipios))
        else:
            self.lbl_dica.configure(text="Sem a lista de cidades deste estado: digite o nome.")
        if not manter_nome:
            self.var_nome.set("")
        self._filtrar()
        self.e_nome.focus_set()

    def _filtrar(self):
        busca = sem_acento(self.var_nome.get().strip()).lower()
        self.visiveis = [m for m in self.municipios if busca in sem_acento(m["nome"]).lower()]
        self.lista.delete(0, tk.END)
        for m in self.visiveis:
            self.lista.insert(tk.END, m["nome"])
        exato = [k for k, m in enumerate(self.visiveis) if sem_acento(m["nome"]).lower() == busca]
        if exato:
            self.lista.selection_set(exato[0])
            self.lista.see(exato[0])

    def _escolheu(self):
        sel = self.lista.curselection()
        if not sel:
            return
        m = self.visiveis[sel[0]]
        self.area = m["bbox"]
        if self.var_nome.get() != m["nome"]:
            self.var_nome.set(m["nome"])      # (refiltra e mantem so ela marcada)
        if self.ao_escolher:
            self.ao_escolher(m["bbox"])

    def _municipio(self, nome):
        chave = sem_acento(nome).lower()
        return next((m for m in self.municipios if sem_acento(m["nome"]).lower() == chave), None)

    def validate(self):
        if not self.var_uf.get():
            messagebox.showwarning(self.title(), "Escolha primeiro o estado.", parent=self)
            return False
        nome = self.var_nome.get().strip()
        if not nome:
            messagebox.showwarning(self.title(), "Escolha a cidade na lista.", parent=self)
            return False
        if self.municipios and not self._municipio(nome):
            messagebox.showwarning(self.title(), "%s não está na lista de cidades de %s. "
                                   "Escolha uma cidade da lista." % (nome, self.var_uf.get()), parent=self)
            return False
        return True

    def apply(self):
        nome = self.var_nome.get().strip()
        m = self._municipio(nome) if self.municipios else None
        if m:
            nome, self.area = m["nome"], m["bbox"]
        self.resultado = (nome, self.var_uf.get())


class PainelAcesso(tk.Frame):
    """Entrar no WaspFiber / Criar conta (B0.42): a pessoa ESCOLHE A EMPRESA
    numa lista e o e-mail ja vem com o dominio dela (ex.: Zaaz NE ->
    @zaaztelecom.com.br); so digita a parte antes do @. O servidor e fixo.
    'Criar conta' so aceita o dominio da empresa e fica aguardando o
    administrador aprovar.

    modo_unico=True: so o 'Entrar' (sessao vencida no meio do trabalho)."""

    ESCOLHA = "Escolha a sua empresa"

    def __init__(self, pai, tema, fonte, fonte_titulo, ao_entrar, modo_unico=False):
        super().__init__(pai, bg=pai.cget("bg"))
        self.tema, self.fonte, self.fonte_titulo = tema, fonte, fonte_titulo
        self.ao_entrar, self.modo_unico = ao_entrar, modo_unico
        self.modo = "entrar"
        self.empresas = None             # [{id, nome, dominios}] vindas do servidor
        self.empresa = None              # a escolhida
        self.campos = {}
        self._carregando = False
        fundo = self.cget("bg")
        self.lbl_titulo = tk.Label(self, text="", bg=fundo, fg=tema["ui_texto"],
                                   font=(fonte_titulo, 18))
        self.lbl_titulo.pack(anchor="w")
        self.lbl_sub = tk.Label(self, text="", bg=fundo, fg=tema["ui_texto_fraco"],
                                font=(fonte, 10))
        self.lbl_sub.pack(anchor="w", pady=(4, 10))
        self.corpo = tk.Frame(self, bg=fundo)
        self.corpo.pack(fill="x")
        self.msg = tk.Label(self, text="", bg=fundo, fg=tema["ui_erro"], font=(fonte, 8),
                            wraplength=ppx(300), justify="left")
        self.msg.pack(anchor="w", pady=(8, 0))
        # nasce com texto: sem texto o BotaoIcone vira botao "so icone" (tamanho fixo)
        self.botao = nix_ui.BotaoIcone(self, tema, None, texto="Entrar", variante="acento",
                                       comando=self.enviar)
        self.botao.pack(fill="x", pady=(10, 0), ipady=4)
        self.troca = tk.Frame(self, bg=fundo)
        if not modo_unico:
            self.troca.pack(pady=(12, 0))
        self.lbl_troca = tk.Label(self.troca, text="", bg=fundo, fg=tema["ui_texto_fraco"],
                                  font=(fonte, 9))
        self.lbl_troca.pack(side="left")
        self.link_troca = tk.Label(self.troca, text="", bg=fundo, fg=tema["ui_acento"],
                                   font=(fonte, 9, "underline"), cursor="hand2")
        self.link_troca.pack(side="left", padx=(4, 0))
        self.link_troca.bind("<ButtonRelease-1>", lambda _e: self.trocar_modo())
        self.montar("entrar")
        self.carregar_empresas()

    # ---------------- montagem ----------------
    def _rotulo(self, texto):
        tk.Label(self.corpo, text=texto, bg=self.cget("bg"), fg=self.tema["ui_texto_fraco"],
                 font=(self.fonte_titulo, 9)).pack(anchor="w", pady=(10, 4))

    def _campo(self, chave, rotulo, valor="", oculto=False):
        self._rotulo(rotulo)
        entrada = ttk.Entry(self.corpo, width=42, style="Acesso.TEntry", show="•" if oculto else "")
        entrada.insert(0, valor)
        entrada.pack(fill="x")
        entrada.bind("<Return>", lambda _e: (self.enviar(), "break")[1])
        self.campos[chave] = entrada
        return entrada

    def _campo_empresa(self):
        self._rotulo("Empresa")
        self.var_empresa = tk.StringVar(value="")
        caixa = ttk.Combobox(self.corpo, textvariable=self.var_empresa, state="readonly",
                             style="Acesso.TCombobox", width=40)
        caixa.pack(fill="x")
        caixa.bind("<<ComboboxSelected>>", lambda _e: self._escolheu_empresa())
        self.campos["empresa"] = caixa

    def _campo_email(self, rotulo):
        """[ parte antes do @ ][ @dominio-da-empresa ] - o dominio nao se digita."""
        t = self.tema
        self._rotulo(rotulo)
        linha = tk.Frame(self.corpo, bg=t["ui_contorno"])
        linha.pack(fill="x")
        dentro = tk.Frame(linha, bg=t["ui_campo"])
        dentro.pack(fill="x", padx=1, pady=1)
        entrada = tk.Entry(dentro, bd=0, relief="flat", bg=t["ui_campo"], fg=t["ui_texto"],
                           insertbackground=t["ui_texto"], highlightthickness=0,
                           font=(self.fonte, 9), width=18)
        entrada.pack(side="left", fill="x", expand=True, padx=(10, 0), ipady=8)
        entrada.bind("<FocusIn>", lambda _: linha.configure(bg=t["ui_acento"]))
        entrada.bind("<FocusOut>", lambda _: linha.configure(bg=t["ui_contorno"]))
        entrada.bind("<Return>", lambda _e: (self.enviar(), "break")[1])
        entrada.bind("<KeyRelease>", lambda _e: self._colou_email_inteiro(), add="+")
        self.var_dominio = tk.StringVar(value="")
        self.lbl_dominio = tk.Label(dentro, textvariable=self.var_dominio, bg=t["ui_campo"],
                                    fg=t["ui_acento"], font=(self.fonte, 9), padx=6)
        self.lbl_dominio.pack(side="right")
        self.cb_dominio = ttk.Combobox(dentro, textvariable=self.var_dominio, state="readonly",
                                       width=22)
        self.campos["email"] = entrada

    def montar(self, modo):
        self.modo = modo
        local = self.campos["email"].get() if "email" in self.campos else ""
        for filho in self.corpo.winfo_children():
            filho.destroy()
        self.campos = {}
        if modo == "entrar":
            self.lbl_titulo.configure(text="Entrar no WaspFiber")
            self.lbl_sub.configure(text="Use seu e-mail corporativo para acessar a rede.")
            self._campo_empresa()
            self._campo_email("E-mail")
            self._campo("senha", "Senha", oculto=True)
            self.botao.configure(text="Entrar")
            self.lbl_troca.configure(text="Ainda não tem conta?")
            self.link_troca.configure(text="Criar conta")
        else:
            self.lbl_titulo.configure(text="Criar conta")
            self.lbl_sub.configure(text="Cadastre seu e-mail corporativo.")
            self._campo_empresa()
            self._campo("nome", "Seu nome")
            self._campo_email("E-mail da empresa")
            self._campo("senha", "Senha (pelo menos 8 caracteres)", oculto=True)
            self._campo("senha2", "Repita a senha", oculto=True)
            self.botao.configure(text="Criar conta")
            self.lbl_troca.configure(text="Já tem conta?")
            self.link_troca.configure(text="Entrar")
        self.campos["email"].insert(0, local)
        self._preencher_lista()
        self.mostrar_msg("")

    @property
    def foco(self):
        for chave in ("nome", "email", "senha"):
            if chave in self.campos and not self.campos[chave].get():
                return self.campos[chave]
        return self.campos["senha"]

    def trocar_modo(self):
        self.montar("criar" if self.modo == "entrar" else "entrar")
        self.after(50, lambda: self.foco.focus_set())

    def mostrar_msg(self, texto, tipo="erro"):
        cor = {"erro": self.tema["ui_erro"], "ok": self.tema["ui_ok"],
               "info": self.tema["ui_texto_fraco"]}[tipo]
        self.msg.configure(text=texto, fg=cor)

    # ---------------- empresas ----------------
    def carregar_empresas(self):
        if self._carregando:
            return
        self._carregando = True
        self.campos["empresa"].configure(values=())
        self.var_empresa.set("Carregando as empresas...")

        def pronto(lista, erro):
            self._carregando = False
            if erro:
                self.empresas = None
                self.var_empresa.set("")
                self.mostrar_msg("Sem conexão com o WaspFiber. Confira a internet e tente "
                                 "de novo (clique em %s)." % self.botao.cget("text"))
                return
            self.empresas = lista or []
            if self.msg.cget("text").startswith("Sem conexão"):
                self.mostrar_msg("")
            self._preencher_lista()
        em_segundo_plano(self, lambda: nuvem.Conexao.empresas(), pronto)

    def _preencher_lista(self):
        if self.empresas is None:
            self.var_empresa.set("Carregando as empresas..." if self._carregando else "")
            self._mostrar_dominio()
            return
        self.campos["empresa"].configure(values=[e["nome"] for e in self.empresas])
        if self.empresa is None:
            # ultima empresa usada (pelo e-mail lembrado) - ou a unica que existe
            lembrado = (nuvem.ler_sessao().get("email") or "").lower()
            dominio = lembrado.rsplit("@", 1)[1] if "@" in lembrado else ""
            self.empresa = next((e for e in self.empresas if dominio in e["dominios"]), None)
            if self.empresa is None and len(self.empresas) == 1:
                self.empresa = self.empresas[0]
            if self.empresa and lembrado and not self.campos["email"].get():
                self.campos["email"].insert(0, lembrado.rsplit("@", 1)[0])
        self.var_empresa.set(self.empresa["nome"] if self.empresa else self.ESCOLHA)
        self._mostrar_dominio()

    def _escolheu_empresa(self):
        nome = self.var_empresa.get()
        self.empresa = next((e for e in self.empresas or [] if e["nome"] == nome), None)
        self._mostrar_dominio()
        self.mostrar_msg("")
        self.campos["email"].focus_set()

    def _mostrar_dominio(self):
        """O '@dominio' preso no fim do campo de e-mail (lista, se a empresa
        tiver mais de um)."""
        dominios = (self.empresa or {}).get("dominios") or []
        self.cb_dominio.pack_forget()
        self.lbl_dominio.pack_forget()
        if len(dominios) > 1:
            self.cb_dominio.configure(values=["@" + d for d in dominios])
            if self.var_dominio.get() not in self.cb_dominio.cget("values"):
                self.var_dominio.set("@" + dominios[0])
            self.cb_dominio.pack(side="right", padx=(0, 1))
        else:
            self.var_dominio.set(("@" + dominios[0]) if dominios else "@ ...")
            self.lbl_dominio.configure(fg=self.tema["ui_acento"] if dominios
                                       else self.tema["ui_texto_fraco"])
            self.lbl_dominio.pack(side="right")

    def _colou_email_inteiro(self):
        """Se a pessoa colar o e-mail inteiro, escolhe a empresa pelo dominio
        e deixa so a parte antes do @."""
        texto = self.campos["email"].get()
        if "@" in texto and self.empresas:
            local, dominio = texto.rsplit("@", 1)
            achada = next((e for e in self.empresas if dominio.strip().lower() in e["dominios"]),
                          None)
            if achada:
                self.empresa = achada
                self.var_empresa.set(achada["nome"])
                self.var_dominio.set("@" + dominio.strip().lower())
                self._mostrar_dominio()
                self.campos["email"].delete(0, "end")
                self.campos["email"].insert(0, local)

    def preencher(self, email):
        """Escolhe a empresa pelo dominio e preenche a parte antes do @."""
        self.campos["email"].delete(0, "end")
        self.campos["email"].insert(0, email)
        self._colou_email_inteiro()

    def email_completo(self):
        """O e-mail montado (parte digitada + @dominio da empresa), ou None."""
        local = self.campos["email"].get().strip().lower()
        if not self.empresa or not local or "@" in local or " " in local:
            return None
        return "%s%s" % (local, self.var_dominio.get())

    def _conferir(self):
        if self.empresas is None:
            self.carregar_empresas()
            self.mostrar_msg("Buscando as empresas no WaspFiber...", "info")
            return None
        if not self.empresa:
            self.mostrar_msg("Escolha a sua empresa.")
            return None
        email = self.email_completo()
        if not email:
            self.mostrar_msg("Digite o seu e-mail (só a parte antes do @).")
            return None
        return email

    # ---------------- enviar ----------------
    def enviar(self):
        if self.modo == "entrar":
            self._entrar()
        else:
            self._criar()

    def _entrar(self):
        email = self._conferir()
        if not email:
            return
        senha = self.campos["senha"].get()
        if not senha:
            self.mostrar_msg("Digite a senha.")
            return
        self.mostrar_msg("Entrando...", "info")
        self.update_idletasks()
        try:
            conexao = nuvem.Conexao.entrar_email(email, senha)
        except nuvem.ErroServidor as falha:
            self.mostrar_msg(str(falha))
            self.campos["senha"].delete(0, "end")
            return
        self.campos["senha"].delete(0, "end")
        self.mostrar_msg("")
        self.ao_entrar(conexao)

    def _criar(self):
        email = self._conferir()
        if not email:
            return
        nome = self.campos["nome"].get().strip()
        senha, senha2 = self.campos["senha"].get(), self.campos["senha2"].get()
        if not nome or not senha:
            self.mostrar_msg("Preencha o nome e a senha.")
            return
        if senha != senha2:
            self.mostrar_msg("As duas senhas não conferem.")
            self.campos["senha2"].delete(0, "end")
            return
        if len(senha) < 8:
            self.mostrar_msg("A senha precisa ter pelo menos 8 caracteres.")
            return
        self.mostrar_msg("Enviando o pedido...", "info")
        self.update_idletasks()
        try:
            r = nuvem.Conexao.criar_conta(nome, email, senha)
        except nuvem.ErroServidor as falha:
            self.mostrar_msg(str(falha))
            return
        self.montar("entrar")
        if r.get("mensagem"):
            # B1.9: o servidor diz o que fazer (ex.: confirmar o link do e-mail e depois
            # entrar direto) - mostra do jeito que veio
            self.mostrar_msg(r["mensagem"], "ok")
            return
        if r.get("status") == "ativo":          # B1.7: conta ja liberada, sem aprovacao
            self.mostrar_msg("Conta criada. Já pode entrar com o seu e-mail e a senha.", "ok")
            return
        self.mostrar_msg("Pedido enviado para a %s. Assim que o administrador aprovar, "
                         "entre com o seu e-mail e a senha." % r.get("empresa_nome", "empresa"),
                         "ok")


class DialogEntrar(DialogoBase):
    """Login quando a sessao vence no meio do trabalho."""

    def __init__(self, parent):
        self.conexao = None
        super().__init__(parent, "Entrar no WaspFiber")

    def body(self, master):
        ttk.Label(master, text="A sessão terminou. Entre de novo pra continuar (o diagrama "
                               "aberto não se perde).", wraplength=ppx(320),
                  justify="left").pack(anchor="w", pady=(0, 6))
        self.painel = PainelAcesso(master, TEMA, "TkDefaultFont", "TkDefaultFont",
                                   self._entrou, modo_unico=True)
        self.painel.pack(fill="x")
        return self.painel.foco

    def buttonbox(self):
        self._folga_do_corpo()
        self.bind("<Escape>", self.cancel)

    def _entrou(self, conexao):
        self.conexao = conexao
        self.ok()

    def validate(self):
        return self.conexao is not None


class DialogPedidos(tk.Toplevel):
    """Pedidos de acesso da empresa (so o administrador ve): aprovar / recusar."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Pedidos de acesso")
        self.configure(bg=TEMA["ui_fundo"])
        self.transient(app)
        self.geometry("%dx%d" % (ppx(720), ppx(420)))
        t = TEMA
        tk.Label(self, text="Pedidos de acesso", bg=t["ui_fundo"], fg=t["ui_texto"],
                 font=(app.fonte_titulo, 13)).pack(anchor="w", padx=18, pady=(16, 2))
        tk.Label(self, text="Contas criadas com o e-mail da empresa. Gestor: cuida da empresa "
                            "(libera acessos). T\u00e9cnico: documenta e tamb\u00e9m exclui.",
                 bg=t["ui_fundo"], fg=t["ui_texto_fraco"], font=(app.fonte_ui, 9)).pack(
            anchor="w", padx=18)
        self.lista = ListaRolavel(self, t)
        self.lista.pack(fill="both", expand=True, padx=12, pady=12)
        self.atualizar()

    def atualizar(self):
        t = TEMA
        self.lista.limpar()
        try:
            pedidos = self.app.conexao.pedidos()
        except nuvem.ErroServidor as erro:
            tk.Label(self.lista.corpo, text=str(erro), bg=t["ui_fundo"], fg=t["ui_erro"],
                     wraplength=ppx(480), justify="left").pack(anchor="w", padx=8, pady=8)
            return
        if not pedidos:
            tk.Label(self.lista.corpo, text="Nenhum pedido aguardando.", bg=t["ui_fundo"],
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 10)).pack(pady=30)
        for p in pedidos:
            linha = tk.Frame(self.lista.corpo, bg=t["ui_painel"], highlightthickness=1,
                             highlightbackground=t["ui_borda"])
            linha.pack(fill="x", pady=3)
            textos = tk.Frame(linha, bg=t["ui_painel"])
            textos.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            tk.Label(textos, text=p["nome"], bg=t["ui_painel"], fg=t["ui_texto"],
                     font=(self.app.fonte_titulo, 10), anchor="w").pack(anchor="w")
            tk.Label(textos, text="%s   ·   pediu em %s" % (p["email"], p["criado_em"]),
                     bg=t["ui_painel"], fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 8),
                     anchor="w").pack(anchor="w")
            nix_ui.BotaoIcone(linha, t, "x", texto="Recusar",
                              comando=lambda e=p["email"]: self.decidir(e, False)).pack(
                side="right", padx=(0, 8))
            nix_ui.BotaoIcone(linha, t, "check", texto="Liberar gestor",
                              comando=lambda e=p["email"]: self.decidir(e, True, "gestor")).pack(
                side="right", padx=4)
            nix_ui.BotaoIcone(linha, t, "check", texto="Liberar t\u00e9cnico", variante="acento",
                              comando=lambda e=p["email"]: self.decidir(e, True, "tecnico")).pack(
                side="right", padx=4)
        self.lista.ligar_roda()

    def decidir(self, email, aprovar, papel="tecnico"):
        if not aprovar and not messagebox.askyesno(
                "Recusar pedido", "Recusar o acesso de %s? A conta pedida e apagada." % email,
                parent=self):
            return
        try:
            self.app.conexao.decidir_pedido(email, aprovar, papel)
        except nuvem.ErroServidor as erro:
            messagebox.showwarning("Pedidos de acesso", str(erro), parent=self)
        self.atualizar()
        if self.app.tela_inicio.visivel():
            self.app.tela_inicio.atualizar_pedidos()


# B0.85: abas da tela inicial - categoria: (titulo da aba, botao de criar, icone)
ABAS_INICIO = {"cidade": ("Cidades", "Nova cidade", "building-2"),
               "backbone": ("Backbone", "Novo backbone", "network")}


def categoria_de(grupo):
    """'cidade' ou 'backbone' (cidades de antes da B0.85 nao tem o campo)."""
    return "backbone" if (grupo or {}).get("categoria") == "backbone" else "cidade"


class TelaInicio(tk.Frame):
    """Primeira tela do programa (B0.39: tudo no SERVIDOR). Sem sessao, mostra
    o login; depois, as cidades da empresa e os diagramas (POP / CEO / CTO)
    de cada uma - ou cadastrar uma cidade / um diagrama novo. Fica por cima
    do editor e some quando um diagrama e aberto."""

    def __init__(self, app):
        t = TEMA
        super().__init__(app, bg=t["ui_fundo"])
        self.app = app
        self.cidade = None
        self._municipios = {}       # B0.51: cidades de cada estado (do servidor)
        self._itens_mapa = []
        self.cidades = []
        self.itens = []
        self.linhas_cidade = {}
        self.linhas_diagrama = {}
        self.diagrama_escolhido = None
        BotaoIcone = nix_ui.BotaoIcone
        fonte, titulo = app.fonte_ui, app.fonte_titulo
        profundo = t["ui_profundo"]

        # ----- cabecalho -----
        topo = self.topo = tk.Frame(self, bg=t["ui_painel"])
        marca_wordmark(topo, t, titulo, fonte, tamanho_logo=40, subtitulo=False).pack(side="left", padx=18)
        BotaoIcone(topo, t, "circle-help", texto="Como usar",
                   comando=app.acao_ajuda).pack(side="right", padx=(0, 18))
        BotaoIcone(topo, t, "settings-2", texto="Configurações",
                   comando=app.acao_configuracoes).pack(side="right", padx=(0, 6))
        self.linha_topo = tk.Frame(self, bg=t["ui_borda"], height=1)

        self.corpo = tk.Frame(self, bg=t["ui_fundo"])

        # ----- coluna das cidades -----
        esquerda = tk.Frame(self.corpo, bg=t["ui_fundo"], width=ppx(248))
        esquerda.pack(side="left", fill="y")
        esquerda.pack_propagate(False)
        # B0.85: abas Cidades / Backbone (cada uma guarda os seus diagramas)
        self.aba = nuvem.ler_sessao().get("ultima_aba", "cidade")
        if self.aba not in ABAS_INICIO:
            self.aba = "cidade"
        self.todas = []
        cab = tk.Frame(esquerda, bg=t["ui_fundo"])
        cab.pack(fill="x", padx=(12, 10), pady=(15, 12))
        self.abas = {}
        for chave, (texto, _, _) in ABAS_INICIO.items():
            caixa = tk.Frame(cab, bg=t["ui_fundo"], cursor="hand2")
            caixa.pack(side="left", padx=(0, 4))
            rotulo = tk.Label(caixa, text=texto, bg=t["ui_fundo"], fg=t["ui_texto"],
                              font=(titulo, 10), padx=6, pady=5, cursor="hand2")
            rotulo.pack()
            traco = tk.Frame(caixa, height=2, bg=t["ui_fundo"])
            traco.pack(fill="x", padx=6)
            for w in (caixa, rotulo):
                w.bind("<Button-1>", lambda _e, c=chave: self.trocar_aba(c))
            self.abas[chave] = (rotulo, traco)
        BotaoIcone(cab, t, "rotate-cw", dica="Atualizar (buscar de novo no servidor)",
                   comando=self.atualizar).pack(side="right")
        botoes = tk.Frame(esquerda, bg=t["ui_fundo"])
        botoes.pack(fill="x", padx=16, pady=(0, 8))
        self.bt_novo_grupo = BotaoIcone(botoes, t, "plus", texto=ABAS_INICIO[self.aba][1],
                                        variante="suave", comando=self.nova_cidade)
        self.bt_novo_grupo.pack(fill="x")
        self._pintar_abas()
        self.lista_cidades = ListaRolavel(esquerda, t)
        self.lista_cidades.pack(fill="both", expand=True, padx=(10, 8))

        # quadro do servidor: onde esta conectado, quem e, envios pendentes
        rodape = tk.Frame(esquerda, bg=t["ui_painel"])
        rodape.pack(fill="x", side="bottom", before=cab)
        tk.Frame(rodape, bg=t["ui_borda"], height=1).pack(fill="x")
        dentro = tk.Frame(rodape, bg=t["ui_painel"])
        dentro.pack(fill="x", padx=16, pady=12)
        linha = tk.Frame(dentro, bg=t["ui_painel"])
        linha.pack(fill="x")
        self.lbl_servidor_titulo = tk.Label(linha, text="●  Conectado", bg=t["ui_painel"],
                                            fg=t["ui_ok"], font=(titulo, 9))
        self.lbl_servidor_titulo.pack(side="left")
        self.bt_sair = BotaoIcone(linha, t, "x", texto="Sair", comando=self.sair)
        self.bt_sair.pack(side="right")
        self.lbl_empresa = tk.Label(dentro, text="", bg=t["ui_painel"], fg=t["ui_texto"],
                                    font=(titulo, 10), anchor="w", justify="left", wraplength=ppx(212))
        self.lbl_empresa.pack(anchor="w", pady=(2, 0))
        self.lbl_servidor = tk.Label(dentro, text="", bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                                     font=(fonte, 8), anchor="w", justify="left", wraplength=ppx(212))
        self.lbl_servidor.pack(anchor="w")
        self.bt_pedidos = BotaoIcone(dentro, t, "circle-alert", texto="Pedidos de acesso",
                                     variante="normal", comando=lambda: DialogPedidos(self.app))
        self.quadro_pendentes = tk.Frame(dentro, bg=t["ui_painel"])
        self.lbl_pendentes = tk.Label(self.quadro_pendentes, text="", bg=t["ui_painel"],
                                      fg=t["ui_aviso"], font=(fonte, 8), anchor="w",
                                      justify="left", wraplength=ppx(200))
        self.lbl_pendentes.pack(side="left")
        BotaoIcone(self.quadro_pendentes, t, "rotate-cw", texto="Enviar",
                   comando=lambda: self.app._sincronizar(avisar=True)).pack(side="right")

        tk.Frame(self.corpo, bg=t["ui_borda"], width=1).pack(side="left", fill="y")

        # ----- area dos diagramas (mais escura) -----
        self.direita = tk.Frame(self.corpo, bg=profundo)
        self.direita.pack(side="left", fill="both", expand=True)
        self.cab_cidade = tk.Frame(self.direita, bg=profundo)
        linha_nome = tk.Frame(self.cab_cidade, bg=profundo)
        linha_nome.pack(fill="x")
        BotaoIcone(linha_nome, t, "plus", texto="Adicionar ao mapa", variante="acento",
                   dica="Adicionar local, equipamento ou poste", comando=self.novo_diagrama
                   ).pack(side="right", padx=(10, 0))
        BotaoIcone(linha_nome, t, "upload", texto="Exportar KMZ",
                   dica="Exportar locais e traçados para o Google Earth ou My Maps",
                   comando=self.exportar_kml).pack(side="right")
        BotaoIcone(linha_nome, t, "download", texto="Importar",
                   dica="Importar KML, KMZ ou um diagrama .wasp.json",
                   comando=self.importar).pack(side="right")
        edicao = tk.Frame(linha_nome, bg=profundo)
        edicao.pack(side="left", fill="x", expand=True)
        self.lbl_cidade = tk.Label(edicao, text="", bg=profundo, fg=t["ui_texto"],
                                   font=(titulo, 16), anchor="w", justify="left")
        self.lbl_cidade.pack(side="left")
        self.bt_editar_cidade = BotaoIcone(edicao, t, "pencil", dica="Editar o nome",
                                           comando=self.editar_cidade)
        self.bt_editar_cidade.pack(side="left", padx=(8, 0))
        self.bt_excluir_cidade = BotaoIcone(edicao, t, "trash-2", dica="Mover para a lixeira",
                                           comando=self.excluir_cidade)
        self.bt_excluir_cidade.pack(side="left")
        edicao.bind("<Configure>", lambda e: self.lbl_cidade.configure(wraplength=max(110, e.width - 80)))

        self.barra_diagramas = tk.Frame(self.direita, bg=profundo)
        self.resumo = tk.Frame(self.barra_diagramas, bg=profundo)
        self.bt_fonte_mapa = BotaoIcone(self.barra_diagramas, t, "map", texto="Mapa escuro",
                                        dica="Alternar entre ruas, mapa escuro e satélite",
                                        comando=self._trocar_fonte_mapa)
        self.bt_fonte_mapa.pack(side="right")
        BotaoIcone(self.barra_diagramas, t, "maximize-2", dica="Enquadrar todos no mapa",
                   comando=lambda: self.mapa_cidade.enquadrar()).pack(side="right")
        self.bt_tracados = BotaoIcone(self.barra_diagramas, t, "spline", texto="Traçados",
                                      dica="Linhas importadas de KML ou KMZ", comando=self.abrir_tracados)
        self.tracados = []
        self.resumo.pack(side="left", fill="x", expand=True)
        self.area = tk.Frame(self.direita, bg=profundo)
        self._organizar_mapa()

        # O painel lateral concentra lista e fotos. O mapa mantém o enquadramento
        # entre o primeiro e o segundo clique, mesmo quando o local tem imagens.
        painel = t["ui_painel"]
        coluna = tk.Frame(self.area, bg=painel, width=ppx(330), highlightthickness=1,
                          highlightbackground=t["ui_borda"], highlightcolor=t["ui_borda"])
        coluna.pack(side="right", fill="y", padx=(14, 0))
        coluna.pack_propagate(False)
        cab_lista = tk.Frame(coluna, bg=painel)
        cab_lista.pack(fill="x", padx=(14, 8), pady=8)
        self.titulo_lista = tk.Label(cab_lista, text="Locais", bg=painel,
                                     fg=t["ui_texto"], font=(titulo, 11))
        self.titulo_lista.pack(side="left")
        self.bt_abrir = BotaoIcone(cab_lista, t, "folder-open", texto="Abrir",
                                   dica="Abrir o local selecionado (Enter)", comando=self.abrir_escolhido)
        self.bt_abrir.pack(side="right")
        tk.Frame(coluna, bg=t["ui_borda"], height=1).pack(fill="x")
        self.faixa_fotos = tk.Frame(coluna, bg=painel)
        self.lista_diagramas = ListaRolavel(coluna, t, fundo=painel)
        self.lista_diagramas.pack(fill="both", expand=True)
        self._icones_mapa = icones_do_mapa()
        pilha = tk.Frame(self.area, bg=profundo)
        pilha.pack(side="left", fill="both", expand=True)
        self._fotos_faixa = {}
        self.mapa_cidade = mapa.MapaWidget(
            pilha, t, largura=ppx(500), altura=ppx(380), modo="ver",
            ao_escolher=self._escolheu_no_mapa,
            ao_abrir=lambda did: self.abrir_item(did),
            icones=self._icones_mapa.get, cores=COR_LOCAL,
            ao_escolher_linha=self._escolheu_cabo,
            ao_clicar_marcador=self._clicou_no_pino)
        self.mapa_cidade.pack(side="left", fill="both", expand=True)
        self._mostrar_fonte_mapa()

        # mensagem no lugar da lista (sem cidades / sem conexao)
        self.aviso = tk.Frame(self.direita, bg=profundo)
        self.aviso_titulo = tk.Label(self.aviso, text="", bg=profundo, fg=t["ui_texto"],
                                     font=(titulo, 15))
        self.aviso_titulo.pack()
        self.aviso_texto = tk.Label(self.aviso, text="", bg=profundo, fg=t["ui_texto_fraco"],
                                    font=(fonte, 9), justify="center")
        self.aviso_texto.pack(pady=(8, 18))
        self.aviso_botoes = tk.Frame(self.aviso, bg=profundo)
        self.aviso_botoes.pack()

        # A marca ocupa uma coluna própria. A outra rola quando o cadastro
        # ou a mensagem de validação não cabem numa tela de pouca altura.
        self.login = tk.Frame(self, bg=painel)
        marca = tk.Canvas(self.login, bg=profundo, highlightthickness=0, bd=0)
        marca.place(x=0, y=0, relwidth=0.44, relheight=1)
        marca.bind("<Configure>", self._identidade)
        links = tk.Frame(marca, bg=profundo)
        links.place(relx=0.5, rely=0.92, anchor="center")
        BotaoIcone(links, t, "settings-2", texto="Configurações",
                   comando=app.acao_configuracoes).pack(side="left", padx=4)
        BotaoIcone(links, t, "circle-help", texto="Como usar",
                   comando=app.acao_ajuda).pack(side="left", padx=4)
        acesso = ListaRolavel(self.login, t, fundo=painel)
        acesso.place(relx=0.44, y=0, relwidth=0.56, relheight=1)
        self.form = PainelAcesso(acesso.corpo, t, fonte, titulo, self._entrou)
        self.form.pack()
        def alinhar(_evento):
            altura = max(16, (acesso.winfo_height() - self.form.winfo_reqheight()) // 2)
            self.form.pack_configure(pady=altura)
        acesso.bind("<Configure>", alinhar, add="+")
        self.form.bind("<Configure>", alinhar, add="+")
        acesso.ligar_roda()
        self.bind_all("<Return>", self._enter, add="+")

    def _identidade(self, evento):
        """Feixe de fibras com terminações, separado dos campos do formulário."""
        c, w, h = evento.widget, evento.width, evento.height
        c.delete("all")
        fundo, tinta = TEMA["ui_profundo"], TEMA["ui_acento"]
        for i in range(6):
            y = int(h * .70) + ppx(8 * i)
            x = int(w * .47) - ppx(4 * i)
            ponta = int(w * .70) + ppx((5 - i) * 18)
            desvio = ppx(36)
            cor = misturar(fundo, tinta, .24 + .055 * i)
            c.create_line(0, y, x, y, x + desvio, y + desvio, ponta, y + desvio,
                          width=ppx(2), fill=cor)
            c.create_oval(ponta - ppx(3), y + desvio - ppx(3), ponta + ppx(3), y + desvio + ppx(3),
                          fill=tinta, outline=fundo)
        c.create_image(w / 2, h * .38, image=nix_ui.logo_emblema())
        c.create_text(w / 2, h * .38 + ppx(125), text=APP_NOME, font=(self.app.fonte_titulo, 25),
                      fill=TEMA["ui_texto"])
        c.create_text(w / 2, h * .38 + ppx(162), text="Documentação de redes ópticas",
                      fill=TEMA["ui_texto_fraco"], font=(self.app.fonte_ui, 11))

    # ---------------- estado ----------------
    @property
    def conexao(self):
        return self.app.conexao

    def mostrar(self):
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()
        self.atualizar()

    def visivel(self):
        return bool(self.place_info())

    def _mostrar_login(self, mensagem=""):
        self.corpo.pack_forget()
        self.topo.pack_forget()
        self.linha_topo.pack_forget()
        self.login.pack(fill="both", expand=True)
        if self.form.modo != "entrar":
            self.form.montar("entrar")
        self.form.mostrar_msg(mensagem)
        self.after(50, lambda: self.form.foco.focus_set())

    def _entrou(self, conexao):
        self.app.conexao = conexao
        self.app.after(300, self.app._sincronizar)
        self.atualizar()

    def sair(self):
        if self.conexao and nuvem.pendentes():
            if not messagebox.askyesno(
                    "Sair", "Ainda há diagramas aguardando envio pro servidor. Eles continuam "
                            "guardados neste computador e são enviados no próximo login.\n\n"
                            "Sair mesmo assim?"):
                return
        if self.conexao:
            self.conexao.sair()
        self.app.conexao = None
        self.cidade = None
        self.atualizar()

    def _chamar(self, funcao, titulo="Servidor"):
        """Chama o servidor; trata sessao vencida e falta de conexao.
        Devolve (ok, resultado)."""
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            return True, funcao()
        except nuvem.ErroServidor as erro:
            if erro.status == 401:
                self.app.conexao = None
                self._mostrar_login(str(erro))
            elif erro.sem_conexao:
                self._mostrar_aviso("Sem conexão com o servidor", str(erro) +
                                    "\nConfira a rede (ou a VPN) e tente de novo.",
                                    [("rotate-cw", "Tentar de novo", self.atualizar)])
            else:
                messagebox.showwarning(titulo, str(erro))
            return False, None
        finally:
            self.configure(cursor="")

    # ---------------- dados ----------------
    def atualizar(self):
        if not self.conexao:
            self._mostrar_login()
            return
        self.login.pack_forget()
        if not self.corpo.winfo_manager():
            self.topo.pack(fill="x", ipady=7)
            self.linha_topo.pack(fill="x")
            self.corpo.pack(fill="both", expand=True)
        info = self.conexao.info
        self.lbl_empresa.configure(text="%s  ·  %s" % (info.get("empresa_nome") or info.get("empresa", ""),
                                                       info.get("nome") or info.get("usuario", "")))
        self.lbl_servidor.configure(text=info.get("usuario", ""))
        self.atualizar_pendentes()
        self.atualizar_pedidos()
        ok, todas = self._chamar(self.conexao.cidades)
        if not ok:
            return
        self.todas = todas
        self._listar_aba()

    def _pintar_abas(self):
        t = TEMA
        for chave, (rotulo, traco) in self.abas.items():
            ativa = chave == self.aba
            qtd = len([c for c in self.todas if categoria_de(c) == chave])
            rotulo.configure(text="%s%s" % (ABAS_INICIO[chave][0], "  %d" % qtd if qtd else ""),
                             fg=t["ui_acento"] if ativa else t["ui_texto_fraco"])
            traco.configure(bg=t["ui_acento"] if ativa else t["ui_fundo"])

    def trocar_aba(self, chave):
        """B0.85: Cidades <-> Backbone."""
        if chave == self.aba or chave not in ABAS_INICIO:
            return
        self.aba = chave
        s = nuvem.ler_sessao()
        s["ultima_aba"] = chave
        nuvem.gravar_sessao(s)
        self.cidade = None
        self.bt_novo_grupo.configure(text=ABAS_INICIO[chave][1])
        if self.conexao:
            self._listar_aba()

    def _listar_aba(self):
        lista = [c for c in self.todas if categoria_de(c) == self.aba]
        icone = ABAS_INICIO[self.aba][2]
        self._pintar_abas()
        self.cidades = lista
        self.lista_cidades.limpar()
        self.linhas_cidade = {}
        for cidade in lista:
            qtd = cidade.get("diagramas", 0)
            linha = LinhaLista(self.lista_cidades.corpo, TEMA, icone, cidade["titulo"],
                               "%d diagrama%s" % (qtd, "" if qtd == 1 else "s"),
                               ao_clicar=lambda c=cidade: self.escolher_cidade(c),
                               ao_duplo=lambda c=cidade: self.escolher_cidade(c),
                               fonte=self.app.fonte_ui, fonte_titulo=self.app.fonte_titulo)
            linha.pack(fill="x", pady=1)
            self.linhas_cidade[cidade["id"]] = linha
        self.lista_cidades.ligar_roda()
        if not lista:
            self.cidade = None
            if self.aba == "backbone":
                self._mostrar_aviso("Nenhum backbone ainda",
                                    "O backbone guarda os diagramas da rede que liga as cidades "
                                    "(POPs e caixas de emenda do trecho),\nseparados dos diagramas "
                                    "de cada cidade. Tudo fica no servidor.",
                                    [("plus", "Novo backbone", self.nova_cidade)])
            else:
                self._mostrar_aviso("Comece cadastrando uma cidade",
                                    "Cada cidade guarda os diagramas dos POPs, caixas de emenda "
                                    "e CTOs dela.\nTudo fica no servidor: a equipe toda vê as "
                                    "mesmas cidades.",
                                    [("plus", "Nova cidade", self.nova_cidade)])
            return
        ultima = nuvem.ler_sessao().get(self._chave_ultima())
        escolhida = next((c for c in lista if self.cidade and c["id"] == self.cidade["id"]), None) \
            or next((c for c in lista if c["id"] == ultima), None) or lista[0]
        self.escolher_cidade(escolhida, registrar=False)

    def atualizar_pedidos(self):
        """Administrador da empresa: botao com quantos pedidos de acesso esperam."""
        if not self._admin():
            self.bt_pedidos.pack_forget()
            return
        try:
            qtd = len(self.conexao.pedidos())
        except nuvem.ErroServidor:
            qtd = 0
        self.bt_pedidos.configure(text="Pedidos de acesso (%d)" % qtd if qtd
                                  else "Pedidos de acesso")
        self.bt_pedidos.variante = "acento" if qtd else "normal"
        self.bt_pedidos._sair()
        self.bt_pedidos.pack(anchor="w", pady=(8, 0))

    def atualizar_pendentes(self):
        qtd = len(nuvem.pendentes())
        if qtd:
            self.lbl_pendentes.configure(text="%d diagrama%s aguardando envio" % (
                qtd, "" if qtd == 1 else "s"))
            self.quadro_pendentes.pack(fill="x", pady=(8, 0))
        else:
            self.quadro_pendentes.pack_forget()

    def _mostrar_aviso(self, titulo, texto, botoes):
        for parte in (self.cab_cidade, self.barra_diagramas, self.area):
            parte.pack_forget()
        self.aviso_titulo.configure(text=titulo)
        self.aviso_texto.configure(text=texto)
        for filho in self.aviso_botoes.winfo_children():
            filho.destroy()
        for i, (icone, texto_bt, comando) in enumerate(botoes):
            nix_ui.BotaoIcone(self.aviso_botoes, TEMA, icone, texto=texto_bt,
                              variante="acento" if i == 0 else "normal",
                              comando=comando).pack(side="left", padx=3)
        self.aviso.place(relx=0.5, rely=0.45, anchor="center")

    def _organizar_mapa(self):
        self.cab_cidade.pack(fill="x", padx=18, pady=(14, 2))
        self.barra_diagramas.pack(fill="x", padx=18, pady=(0, 8))
        self.area.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _esconder_aviso(self):
        self.aviso.place_forget()
        if not self.cab_cidade.winfo_ismapped():
            self._organizar_mapa()

    def _chave_ultima(self):
        return "ultimo_backbone" if self.aba == "backbone" else "ultima_cidade"

    def _nome_grupo(self):
        """'a cidade' / 'o backbone' (pras mensagens)."""
        return "o backbone" if categoria_de(self.cidade or {}) == "backbone" else "a cidade"

    def escolher_cidade(self, cidade, registrar=True):
        self.cidade = cidade
        if registrar:
            s = nuvem.ler_sessao()
            s[self._chave_ultima()] = cidade["id"]
            nuvem.gravar_sessao(s)
        for chave, linha in self.linhas_cidade.items():
            linha.marcar(chave == cidade["id"])
        self._esconder_aviso()
        self.lbl_cidade.configure(text=cidade["titulo"])
        if self._pode_excluir():
            self.bt_excluir_cidade.pack(side="left")
        else:
            self.bt_excluir_cidade.pack_forget()
        self.listar_diagramas()

    def _montar_resumo(self, itens):
        t = TEMA
        profundo = t["ui_profundo"]
        for filho in self.resumo.winfo_children():
            filho.destroy()
        if not itens:
            tk.Label(self.resumo, text="Nenhum diagrama ainda", bg=profundo,
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 9)).pack(side="left")
            return
        for tipo in ("POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE"):
            qtd = len([i for i in itens if i["tipo"] == tipo])
            if qtd:
                Selo(self.resumo, tipo, cor_do_local(tipo), profundo,
                     self.app.fonte_ui).pack(side="left")
                tk.Label(self.resumo, text=str(qtd), bg=profundo, fg=t["ui_texto"],
                         font=(self.app.fonte_ui, 9)).pack(side="left", padx=(3, 10))
        outros = len([i for i in itens if i["tipo"] not in COR_LOCAL])
        if outros:
            tk.Label(self.resumo, text="%d sem tipo" % outros, bg=profundo,
                     fg=t["ui_texto_fraco"], font=(self.app.fonte_ui, 9)).pack(side="left",
                                                                               padx=(0, 14))
        sem_local = len([i for i in itens if not i["tem_coordenada"] and not i["erro"]])
        if sem_local:
            tk.Label(self.resumo, text="%d sem GPS" % sem_local, bg=profundo,
                     fg=t["ui_aviso"], font=(self.app.fonte_ui, 9)).pack(side="left")

    def listar_diagramas(self):
        t = TEMA
        self.lista_diagramas.limpar()
        self.linhas_diagrama = {}
        self.diagrama_escolhido = None
        self._mostrar_faixa_fotos(None)
        ok, itens = self._chamar(lambda: self.conexao.diagramas(self.cidade["id"]))
        if not ok:
            return
        self.itens = resolver_postes(itens)
        self.tracados = self._buscar_tracados()
        self._montar_resumo(itens)
        self._remontar_lista(itens)
        self._atualizar_mapa(itens)

    def _buscar_tracados(self):
        """B0.89: linhas da cidade (servidor antigo: nenhuma)."""
        try:
            tracados = self.conexao.tracados(self.cidade["id"])
        except nuvem.ErroServidor:
            tracados = []
        if tracados:
            self.bt_tracados.configure(text="Traçados (%d)" % len(tracados))
            self.bt_tracados.pack(side="right", before=self.resumo)
        else:
            self.bt_tracados.pack_forget()
        return tracados

    def _remontar_lista(self, itens):
        t = TEMA
        self.lista_diagramas.limpar()
        self.titulo_lista.configure(text="Locais   %d" % len(itens))
        self.linhas_diagrama = {}
        if not itens:
            caixa = tk.Frame(self.lista_diagramas.corpo, bg=t["ui_painel"])
            caixa.pack(fill="x", pady=(4, 0))
            tk.Label(caixa, text="Nenhum diagrama %s ainda" % (
                         "neste backbone" if categoria_de(self.cidade) == "backbone" else "nesta cidade"),
                     bg=t["ui_painel"],
                     fg=t["ui_texto"], font=(self.app.fonte_titulo, 11)).pack(pady=(26, 4))
            tk.Label(caixa, text="Adicione o POP, uma CEO ou uma CTO,\nou importe um KML/KMZ do Google Earth.",
                     bg=t["ui_painel"], fg=t["ui_texto_fraco"], justify="center",
                     font=(self.app.fonte_ui, 9)).pack(pady=(0, 14))
            nix_ui.BotaoIcone(caixa, t, "plus", texto="Adicionar ao mapa", variante="acento",
                              comando=self.novo_diagrama).pack(pady=(0, 6))
            nix_ui.BotaoIcone(caixa, t, "download", texto="Importar KML / KMZ",
                              comando=self.importar).pack(pady=(0, 26))
        titulos = {i["id"]: i["titulo"] for i in itens}
        for item in itens:
            partes = []
            if item.get("poste") and not item["erro"]:
                # B1.8: preso num poste - a localizacao e a dele
                partes.append("no poste %s" % titulos.get(item["poste"], "?"))
            elif item.get("junto_de") and not item["erro"]:
                partes.append("no mesmo lugar do poste %s" % titulos.get(item["junto_de"], "?"))
            if item["erro"]:
                partes.append(item["erro"])
            elif item["tipo"] == "POSTE":
                no_poste = no_lugar_do_poste(item)
                partes.append(("%s: %s" % (quantos(len(no_poste), "equipamento").replace(" ", "\u00a0"),
                                           ", ".join(e["titulo"] for e in no_poste[:4])
                                           + (", ..." if len(no_poste) > 4 else "")))
                              if no_poste else "nenhum equipamento no poste")
                if not item["tem_coordenada"]:
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", "\u00a0"))
            elif sem_diagrama(item):
                # B0.88: reserva / falha - mostra o comeco da observacao
                obs = (item.get("observacao") or "").strip().splitlines()
                partes.append((obs[0][:60] + ("..." if len(obs[0]) > 60 or len(obs) > 1 else ""))
                              if obs else "sem observação")
                if not item["tem_coordenada"] and not item.get("poste"):
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", "\u00a0"))
            else:
                if item["endereco"]:
                    partes.append(item["endereco"])
                # espaco inseparavel: quebra no "·", nunca entre "25" e "fusões"
                partes.append("%s  ·  %s" % (
                    quantos(item["equipamentos"], "equipamento").replace(" ", "\u00a0"),
                    quantos(item["fusoes"], "fusão", "fusões").replace(" ", "\u00a0")))
                if not item["tem_coordenada"]:
                    partes.append("sem localização no mapa")
                if item.get("imagens"):
                    partes.append(quantos(len(item["imagens"]), "foto").replace(" ", " "))
            if nuvem.pendente_de(self.cidade["id"], item["id"]):
                partes.append("alterações deste PC aguardando envio")
            quando = _quando(item["modificado"])
            if item.get("alterado_por"):
                quando += "  ·  por %s" % item["alterado_por"]
            cor_tipo = cor_do_local(item["tipo"])
            selo = (item["tipo"], cor_tipo) if cor_tipo else None
            linha = LinhaLista(self.lista_diagramas.corpo, t,
                               ICONE_LOCAL.get(item["tipo"], "file-text"), item["titulo"],
                               "  ·  ".join(partes) + "\n" + quando, "",
                               ao_clicar=lambda i=item: self._escolher_diagrama(i, no_mapa=True,
                                                                                da_lista=True),
                               ao_duplo=lambda i=item: self._abrir_da_lista(i),
                               fonte=self.app.fonte_ui, fonte_titulo=self.app.fonte_titulo,
                               estilo="cartao", selo=selo,
                               cor_icone=cor_tipo,
                               acoes=self._acoes_diagrama(item))
            linha.pack(fill="x")
            tk.Frame(self.lista_diagramas.corpo, bg=t["ui_borda"], height=1).pack(fill="x", padx=(44, 12))
            self.linhas_diagrama[item["id"]] = linha
        self.lista_diagramas.ligar_roda()

    # ---------------- editar / excluir (B0.45) ----------------
    def _admin(self):
        # B0.51: gestor liberado no programa pode o mesmo que o admin
        return bool(self.conexao and self.conexao.info.get("papel") in ("admin", "gestor"))

    def _pode_excluir(self):
        # B0.92: todo usuario da empresa exclui cidade, local e tracado (vai pra lixeira)
        return bool(self.conexao)

    def _acoes_diagrama(self, item):
        acoes = [("image", "Fotos e observação", lambda i=item: self.abrir_fotos(i))]
        if item.get("tipo") == "POSTE":
            acoes.insert(0, ("box", "Equipamentos do poste", lambda i=item: self.abrir_poste(i)))
        if item.get("poste"):
            # B1.8: preso no poste - a localizacao e a do poste
            acoes.append(("x", "Tirar do poste", lambda i=item: self.tirar_do_poste(i)))
        elif item.get("tipo") in TIPOS_NO_POSTE and any(i.get("tipo") == "POSTE" for i in self.itens):
            acoes.append(("local-poste", "Colocar num poste", lambda i=item: self.colocar_no_poste(i)))
        if sem_diagrama(item) and not item.get("poste"):
            acoes.append(("map-pin", "Marcar no mapa", lambda i=item: self.marcar_no_mapa(i)))
        acoes.append(("pencil", "Renomear", lambda i=item: self.renomear_diagrama(i)))
        if self._pode_excluir():
            acoes.append(("trash-2", "Excluir", lambda i=item: self.excluir_diagrama(i)))
        return acoes

    def editar_cidade(self):
        if not self.cidade:
            return
        if categoria_de(self.cidade) == "backbone":
            nome = perguntar_texto("Renomear backbone", "Novo nome do backbone:", self.app,
                                   initialvalue=self.cidade.get("nome") or self.cidade["titulo"])
            if not nome or not nome.strip() or nome.strip() == self.cidade.get("nome"):
                return
            cid = self.cidade["id"]
            ok, grupo = self._chamar(lambda: self.conexao.renomear_cidade(cid, nome.strip(), ""),
                                     "Renomear backbone")
            if ok:
                self.cidade = grupo
                self.atualizar()
            return
        dialogo = DialogNovaCidade(self.app, self.cidade, self._buscar_municipios, self._ir_para_area,
                                   self._ufs_atendidas())
        if not dialogo.resultado:
            self._atualizar_mapa(self._itens_mapa)      # desistiu: o mapa volta
            return
        nome, uf = dialogo.resultado
        cid = self.cidade["id"]
        ok, cidade = True, self.cidade
        if (nome, uf) != (self.cidade.get("nome"), self.cidade.get("uf")):
            ok, cidade = self._chamar(lambda: self.conexao.renomear_cidade(cid, nome, uf), "Editar cidade")
        if ok:
            self.cidade = cidade
            self.atualizar()

    def _ufs_atendidas(self):
        """(B0.52) estados que aparecem ao criar cidade (do servidor; sem rede = todos)"""
        if "_ufs" not in self._municipios:
            try:
                self._municipios["_ufs"] = self.conexao.ufs_municipios() or None
            except Exception:
                return None
        return self._municipios["_ufs"]

    def _buscar_municipios(self, uf):
        """(B0.51) cidades do estado (lista do servidor, guardada enquanto o programa roda)"""
        if uf not in self._municipios:
            self._municipios[uf] = self.conexao.municipios(uf)
        return self._municipios[uf]

    def _ir_para_area(self, bbox):
        """(B0.51) escolheu a cidade no dialogo: o mapa vai pra ela"""
        self._vez_mapa = getattr(self, "_vez_mapa", 0) + 1   # cancela a busca pelo nome
        self.mapa_cidade.aviso = ""
        self.mapa_cidade.mostrar_area(bbox)

    def excluir_cidade(self):
        if not self.cidade:
            return
        qtd = len(self.itens)
        nome = self._nome_grupo()          # "a cidade" / "o backbone"
        if not messagebox.askyesno(
                "Excluir", "Excluir %s %s%s?\n\n%s sai da lista de todo mundo da empresa e vai pra "
                "lixeira do servidor (da pra recuperar pelo administrador do servidor)."
                % (nome, self.cidade["titulo"],
                   (" e os %d diagrama%s %s" % (qtd, "" if qtd == 1 else "s",
                                                "dele" if nome.startswith("o ") else "dela"))
                   if qtd else "", "Ele" if nome.startswith("o ") else "Ela")):
            return
        ok, _ = self._chamar(lambda: self.conexao.excluir_cidade(self.cidade["id"]), "Excluir")
        if ok:
            for item in self.itens:
                nuvem.tirar_da_fila(self.cidade["id"], item["id"])
            self.cidade = None
            self.atualizar()

    def renomear_diagrama(self, item):
        nome = perguntar_texto("Renomear", "Novo nome do %s:" % (item["tipo"] or "diagrama"),
                               self.app, initialvalue=item["titulo"])
        if not nome or not nome.strip() or nome.strip() == item["titulo"]:
            return
        ok, _ = self._chamar(lambda: self.conexao.renomear_diagrama(self.cidade["id"], item["id"],
                                                                     nome.strip()), "Renomear")
        if ok:
            self.listar_diagramas()

    def excluir_diagrama(self, item):
        no_poste = (item.get("no_poste") or []) if item.get("tipo") == "POSTE" else []
        aviso_poste = ("\n\n%s ficam no lugar onde o poste está, sem o vínculo."
                       % quantos(len(no_poste), "equipamento preso nele", "equipamentos presos nele")
                       if no_poste else "")
        if not messagebox.askyesno(
                "Excluir", "Excluir o %s \"%s\"?\n\nEle vai pra lixeira do servidor (da pra "
                           "recuperar pelo administrador do servidor).%s"
                % (mapa.ROTULO_TIPO_LOCAL.get(item["tipo"]) or item["tipo"] or "diagrama", item["titulo"],
                   aviso_poste)):
            return
        for e in no_poste:
            # B1.8: solta antes, na coordenada atual do poste
            preso = self._item(e["id"])
            if preso is not None and not self.tirar_do_poste_sem_listar(preso):
                return
        ok, _ = self._chamar(lambda: self.conexao.excluir_diagrama(self.cidade["id"], item["id"]),
                             "Excluir")
        if ok:
            nuvem.tirar_da_fila(self.cidade["id"], item["id"])
            self.listar_diagramas()

    # ---------------- mapa da cidade (B0.44) ----------------
    def _escolheu_cabo(self, lid, x, y):
        if lid.startswith("tr|"):
            return self._escolheu_tracado(lid[3:], x, y)
        info = getattr(self, "_cabos_mapa", {}).get(lid)
        if not info:
            return
        da, ta, db, tb, cabo, enl = info
        m = float(enl.get("metros") or 0)
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="%s  -  %s fibras  -  %s" % (cabo.get("nome"), cabo.get("fibras"),
                                                             ("%.2f km" % (m / 1000)) if m >= 1000 else "%.0f m" % m),
                         state="disabled")
        menu.add_separator()
        menu.add_command(label="Alterar traçado...", command=lambda: self.alterar_rota_cabo(lid))
        menu.add_separator()
        menu.add_command(label="Abrir %s" % ta, command=lambda: self.app.abrir_diagrama(self.cidade, da))
        menu.add_command(label="Abrir %s" % tb, command=lambda: self.app.abrir_diagrama(self.cidade, db))
        menu.tk_popup(x, y)

    def _marcadores_da_cidade(self, menos=()):
        """B0.90: os locais da cidade, pra servir de referencia ao alterar um tracado."""
        return [{"id": i["id"], "lat": i.get("lat"), "lon": i.get("lon"), "tipo": i["tipo"],
                 "titulo": i["titulo"]} for i in getattr(self, "_itens_mapa", None) or []
                if i["id"] not in menos and i.get("lat") is not None and i.get("lon") is not None]

    def alterar_rota_cabo(self, lid):
        """B0.90: mexer na rota de um cabo entre locais direto do mapa da cidade.
        Grava a rota (e a metragem) nos dois diagramas, como ao ligar o cabo."""
        info = getattr(self, "_cabos_mapa", {}).get(lid)
        if not info or not self.cidade:
            return False
        da, ta, db, tb, cabo, enl = info
        cid = self.cidade["id"]
        ok, docs = self._chamar(lambda: (self.conexao.abrir(cid, da), self.conexao.abrir(cid, db)),
                                "Alterar traçado")
        if not ok:
            return False
        doc_a, doc_b = docs

        def enlace_de(doc, cabo_id):
            eq = next((e for e in doc["conteudo"].get("equipamentos") or [] if e.get("id") == cabo_id), None)
            return (eq or {}).get("enlace")

        enl_a, enl_b = enlace_de(doc_a, cabo.get("id")), enlace_de(doc_b, enl.get("cabo"))
        if not enl_a or not enl_b:
            messagebox.showwarning("Alterar traçado", "Este cabo não está mais ligado nos dois locais. "
                                   "Abra o diagrama e ligue o cabo de novo.")
            return False
        la, lb = doc_a["conteudo"].get("local") or {}, doc_b["conteudo"].get("local") or {}
        if la.get("lat") is None or lb.get("lat") is None:
            messagebox.showwarning("Alterar traçado", "Os dois locais precisam estar marcados no mapa.")
            return False
        origem = {"lat": la["lat"], "lon": la["lon"], "tipo": la.get("tipo"), "titulo": la.get("nome") or ta}
        destino = {"lat": lb["lat"], "lon": lb["lon"], "tipo": lb.get("tipo"), "titulo": lb.get("nome") or tb}
        rota = [tuple(p) for p in enl_a.get("rota") or []]
        # a rota de A comeca em A; se veio ao contrario (dado antigo), desvira
        if len(rota) >= 2 and distancia_rota([rota[0], (origem["lat"], origem["lon"])]) > \
                distancia_rota([rota[-1], (origem["lat"], origem["lon"])]):
            rota.reverse()
        d = DialogRotaCabo(self.app, origem, destino, rota,
                           titulo="Alterar traçado: %s (%s → %s)" % (cabo.get("nome") or "cabo",
                                                                     origem["titulo"], destino["titulo"]),
                           marcadores=self._marcadores_da_cidade(menos=(da, db)))
        if not d.resultado:
            return False
        pontos, metros = d.resultado
        enl_b.update(rota=[list(p) for p in reversed(pontos)], metros=metros)
        enl_a.update(rota=pontos, metros=metros)

        def gravar():
            self.conexao.salvar(cid, db, doc_b["conteudo"], doc_b["versao"])
            self.conexao.salvar(cid, da, doc_a["conteudo"], doc_a["versao"])

        ok, _ = self._chamar(gravar, "Alterar traçado")
        if ok:
            self.listar_diagramas()
        return ok

    def _atualizar_mapa(self, itens):
        self._itens_mapa = itens
        # B1.8: o que esta preso num poste nao ganha pino proprio - o pino do
        # poste mostra quantos equipamentos tem
        marcadores = [{"id": i["id"], "lat": i.get("lat"), "lon": i.get("lon"),
                       "tipo": i["tipo"], "titulo": i["titulo"],
                       "qtd": len(no_lugar_do_poste(i))}
                      for i in itens if not i.get("poste") and not i.get("junto_de")]
        self.mapa_cidade.definir_marcadores(marcadores)
        # B0.48: os cabos entre locais (cada um uma vez)
        self._cabos_mapa, feitos, linhas = {}, set(), []
        # B0.89: tracados do KML (por baixo dos cabos entre locais)
        for tr in getattr(self, "tracados", None) or []:
            linhas.append({"id": "tr|" + tr["id"], "pontos": [tuple(p) for p in tr["pontos"]],
                           "largura": 3, "cor": tr.get("cor") or kml.COR_TRACADO})
        titulos = {i["id"]: i["titulo"] for i in itens}
        for i in itens:
            for c in i.get("cabos") or []:
                enl = c.get("enlace") or {}
                chave = tuple(sorted(((i["id"], c.get("id")), (enl.get("diagrama"), enl.get("cabo")))))
                if chave in feitos or len(enl.get("rota") or []) < 2:
                    continue
                feitos.add(chave)
                lid = "%s|%s" % (i["id"], c.get("id"))
                self._cabos_mapa[lid] = (i["id"], i["titulo"], enl.get("diagrama"),
                                         titulos.get(enl.get("diagrama")) or enl.get("titulo"), c, enl)
                linhas.append({"id": lid, "pontos": [tuple(p) for p in enl["rota"]], "largura": 4})
        self.mapa_cidade.definir_linhas(linhas)
        if self.mapa_cidade.marcadores:
            self.mapa_cidade.aviso = ""
            return
        backbone = categoria_de(self.cidade or {}) == "backbone"
        self.mapa_cidade.aviso = ("Nenhum equipamento %s tem localização ainda: abra o "
                                  "diagrama e marque o local no mapa."
                                  % ("deste backbone" if backbone else "desta cidade")) if itens else ""
        self.mapa_cidade.redesenhar()
        cidade = self.cidade
        if backbone:
            return          # backbone nao e um lugar so: o mapa fica onde esta
        if cidade and cidade.get("area"):
            # B0.51: cidade da lista de municipios: o servidor ja manda a area
            self.mapa_cidade.mostrar_area(cidade["area"])
            return
        # sem nenhum ponto: centraliza na propria cidade (busca pelo nome)

        vez = self._vez_mapa = getattr(self, "_vez_mapa", 0) + 1

        def pronto(achados, erro):
            # B0.52: se o mapa ja foi levado pra outra cidade (dialogo), nao volta
            if vez != self._vez_mapa:
                return
            if not erro and achados and self.cidade is cidade and not self.mapa_cidade.marcadores:
                self.mapa_cidade.centralizar(achados[0][1], achados[0][2], 13)
        em_segundo_plano(self, lambda: mapa.buscar_endereco(cidade["titulo"], 1), pronto)

    def _escolheu_no_mapa(self, did):
        item = next((i for i in self.itens if i["id"] == did), None)
        if item:
            self._escolher_diagrama(item)
            linha = self.linhas_diagrama.get(did)
            if linha is not None:
                # rola a lista ate o cartao escolhido
                self.lista_diagramas.update_idletasks()
                total = max(1, self.lista_diagramas.corpo.winfo_height())
                self.lista_diagramas.tela.yview_moveto(max(0, (linha.winfo_y() - 20) / total))

    # B0.54: o botao roda Mapa -> Mapa escuro -> Satelite -> Mapa
    PROXIMA_FONTE = {"mapa": "escuro", "escuro": "satelite", "satelite": "mapa"}

    def _trocar_fonte_mapa(self):
        nova = self.PROXIMA_FONTE.get(self.mapa_cidade.fonte, "mapa")
        self.mapa_cidade.trocar_fonte(nova)
        mapa.gravar_config({"fonte": nova})
        self._mostrar_fonte_mapa()

    def _mostrar_fonte_mapa(self):
        # o botao diz pra onde vai
        proxima = self.PROXIMA_FONTE.get(self.mapa_cidade.fonte, "mapa")
        self.bt_fonte_mapa.configure(text=mapa.FONTES[proxima]["rotulo"])

    def _abrir_da_lista(self, item):
        """B1.11: duplo clique na lista - a ficha adiada do 1o clique nao aparece mais."""
        self._cancelar_faixa_adiada()
        self.abrir_item(item["id"])

    def _cancelar_faixa_adiada(self):
        pendente = getattr(self, "_faixa_adiada", None)
        if pendente:
            try:
                self.after_cancel(pendente)
            except tk.TclError:
                pass
        self._faixa_adiada = None

    def _escolher_diagrama(self, item, no_mapa=False, da_lista=False):
        """da_lista (B1.11): clique numa linha da lista. A ficha do local so aparece
        depois do tempo do duplo clique: se aparecesse na hora, ela empurrava a lista e
        o 2o clique caia na ficha (abria a observacao/fotos em vez do diagrama)."""
        self._cancelar_faixa_adiada()
        self.diagrama_escolhido = item["id"]
        if "titulo" not in item:
            item = self._item(self.diagrama_escolhido) or item
        for did, linha in self.linhas_diagrama.items():
            linha.marcar(did == item["id"])
        if no_mapa:
            # B1.8: o que esta num poste e mostrado pelo pino do poste
            self.mapa_cidade.escolher(item.get("poste") or item.get("junto_de") or item["id"],
                                      centralizar=True)
        if da_lista:
            def mostrar(did=item["id"]):
                self._faixa_adiada = None
                if self.diagrama_escolhido == did:
                    self._mostrar_faixa_depois_de_escolher(item, no_mapa)
            self._faixa_adiada = self.after(tempo_duplo_clique_ms(), mostrar)
            return
        self._mostrar_faixa_depois_de_escolher(item, no_mapa)

    def _mostrar_faixa_depois_de_escolher(self, item, no_mapa):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._mostrar_faixa_fotos(item)
        if no_mapa:
            # A ficha reduz a altura útil da lista. Não desloque linhas que
            # continuam visíveis, para preservar o duplo clique.
            lista = self.lista_diagramas
            linha = self.linhas_diagrama.get(item["id"])
            if linha:
                lista.update_idletasks()
                fim = linha.winfo_y() + linha.winfo_height()
                altura = lista.tela.winfo_height()
                if fim > lista.tela.canvasy(altura):
                    lista.tela.yview_moveto((fim - altura) / max(1, lista.corpo.winfo_height()))

    # ---------------- fotos do local (B0.87) ----------------
    MAX_FOTOS_FAIXA = 3

    def _mostrar_faixa_fotos(self, item):
        """Detalhes do local na base da lista, sem cobrir os marcadores."""
        if item is None:
            self._cancelar_faixa_adiada()     # B1.11: lista recarregada / saiu da cidade
        t = TEMA
        faixa = self.faixa_fotos
        for filho in faixa.winfo_children():
            filho.destroy()
        if item is None:
            faixa.pack_forget()
            return
        faixa.pack(side="bottom", fill="x", before=self.lista_diagramas)
        painel, fonte = t["ui_painel"], self.app.fonte_ui
        imagens = item.get("imagens") or []
        tk.Frame(faixa, height=2, bg=t["ui_selecao"]).pack(fill="x")
        cab = tk.Frame(faixa, bg=painel)
        cab.pack(fill="x", padx=(12, 6), pady=(6, 0))
        nix_ui.BotaoIcone(cab, t, "image-plus", dica="Anexar foto",
                          comando=lambda: self.abrir_fotos(item, anexar=True)).pack(side="right")
        nix_ui.BotaoIcone(cab, t, "message-square-text", dica="Editar observação",
                          comando=lambda: self.editar_observacao(item)).pack(side="right")
        if imagens:
            nix_ui.BotaoIcone(cab, t, "image", dica="Ver fotos (%d)" % len(imagens),
                              comando=lambda: self.abrir_fotos(item)).pack(side="right")
        tk.Label(cab, text=item.get("titulo") or "", bg=painel, fg=t["ui_texto"], anchor="w",
                 font=(self.app.fonte_titulo, 10)).pack(side="left", fill="x", expand=True)
        self._faixa_do_poste(faixa, item)
        obs = " ".join((item.get("observacao") or "").split())
        acao = tk.Label(faixa, text=textwrap.shorten(obs, width=86, placeholder="…") if obs
                        else "Adicionar observação", bg=painel, fg=t["ui_texto_fraco"] if obs else t["ui_acento"],
                        anchor="w", justify="left", font=(fonte, 9), cursor="hand2", wraplength=ppx(288))
        acao.pack(fill="x", padx=12, pady=(0, 10))
        acao.bind("<Button-1>", lambda _: self.editar_observacao(item))
        if not imagens:
            return
        corpo = tk.Frame(faixa, bg=painel)
        corpo.pack(fill="x", padx=12, pady=(0, 12))
        larg, alt = ppx(82), ppx(58)
        for info in imagens[:self.MAX_FOTOS_FAIXA]:
            caixa = tk.Frame(corpo, bg=t["ui_profundo"], width=larg, height=alt, cursor="hand2")
            caixa.pack_propagate(False)
            caixa.pack(side="left", padx=(0, 8))
            foto = tk.Label(caixa, bg=t["ui_profundo"], fg=t["ui_texto_fraco"], text="...",
                            font=(fonte, 7), cursor="hand2")
            foto.pack(expand=True, fill="both")
            for w in (caixa, foto):
                w.bind("<Button-1>", lambda _e, i=item: self.abrir_fotos(i))
                w.bind("<Double-Button-1>", lambda _e, x=info: self._abrir_uma_foto(x))
            carregar_miniatura(self, self.conexao, info, foto, self._fotos_faixa, larg, alt)
        resto = len(imagens) - self.MAX_FOTOS_FAIXA
        if resto > 0:
            mais = tk.Label(corpo, text="+%d" % resto, bg=painel, fg=t["ui_texto"],
                            font=(self.app.fonte_titulo, 12), cursor="hand2")
            mais.pack(side="left", padx=(4, 0))
            mais.bind("<Button-1>", lambda _e, i=item: self.abrir_fotos(i))

    def _faixa_do_poste(self, faixa, item):
        """Mostra o acesso aos equipamentos ou ao poste do local selecionado."""
        t, painel, fonte = TEMA, TEMA["ui_painel"], self.app.fonte_ui
        if item.get("tipo") == "POSTE":
            linha = tk.Frame(faixa, bg=painel)
            linha.pack(fill="x", padx=12, pady=(2, 4))
            no_poste = no_lugar_do_poste(item)
            nix_ui.BotaoIcone(linha, t, "box", texto="Equipamentos do poste (%d)" % len(no_poste),
                              variante="suave", comando=lambda: self.abrir_poste(item)).pack(fill="x")
        elif item.get("poste") or item.get("junto_de"):
            poste = self._item(item.get("poste") or item["junto_de"])
            if poste is not None:
                rotulo = tk.Label(faixa, text=(
                    "No poste %s (a localização é a do poste)" % poste["titulo"] if item.get("poste")
                    else "No mesmo lugar do poste %s, sem vínculo (clique para ver o poste)" % poste["titulo"]),
                                  image=nix_ui.icone("local-poste", cor_do_local("POSTE"), 14), compound="left",
                                  bg=painel, fg=t["ui_texto"], font=(fonte, 9), anchor="w", cursor="hand2", wraplength=ppx(260), justify="left")
                rotulo.pack(fill="x", padx=14, pady=(2, 4))
                rotulo.bind("<Button-1>", lambda _e, p=poste: self.abrir_poste(p))

    def _clicou_no_pino(self, did, x, y):
        """B1.8: clique no pino do poste com equipamentos - abre a lista ali mesmo."""
        poste = self._item(did)
        if poste is None or poste.get("tipo") != "POSTE" or not no_lugar_do_poste(poste):
            return
        menu = self._menu_do_poste(poste)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _menu_do_poste(self, poste):
        t = TEMA
        menu = tk.Menu(self, tearoff=0, bg=t["ui_painel"], fg=t["ui_texto"],
                       activebackground=t["ui_acento"], activeforeground=t["ui_acento_texto"])
        menu.add_command(label="Poste %s" % poste["titulo"], state="disabled")
        for titulo, lista in (("Presos no poste", poste.get("no_poste") or []),
                              ("No mesmo lugar (sem vínculo)", poste.get("no_local") or [])):
            if not lista:
                continue
            menu.add_separator()
            menu.add_command(label=titulo, state="disabled")
            for e in lista:
                menu.add_command(
                    label="   %s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(e["tipo"], e["tipo"] or "?"), e["titulo"]),
                    image=nix_ui.icone(ICONE_LOCAL.get(e["tipo"], "file-text"), cor_do_local(e["tipo"]) or "fraco", 14),
                    compound="left", command=lambda did=e["id"]: self.abrir_item(did))
        menu.add_separator()
        menu.add_command(label="Equipamentos do poste...", command=lambda p=poste: self.abrir_poste(p))
        return menu

    def _item(self, did):
        return next((i for i in self.itens if i["id"] == did), None)

    # ---------------- poste (B1.8) ----------------
    def abrir_poste(self, poste):
        """Janela do poste: o que esta preso nele, abrir, tirar, colocar mais."""
        if not self.cidade or not self.conexao:
            return
        while True:
            poste = self._item(poste["id"]) or poste
            dialogo = DialogPoste(self.app, self, poste)
            acao = dialogo.resultado
            if not acao:
                return
            if acao[0] == "abrir":
                self.abrir_item(acao[1])
                return
            if acao[0] == "novo":
                self.app.novo_diagrama(self.cidade, poste=poste["id"])
                return
            # "vincular" / "tirar": grava e reabre a janela com a lista nova
            if acao[0] == "vincular":
                self.colocar_no_poste(self._item(acao[1]) or {}, poste)
            elif acao[0] == "tirar":
                self.tirar_do_poste(self._item(acao[1]) or {})

    def _gravar_local(self, did, mudar, titulo):
        """Abre o diagrama no servidor, muda o "local" e salva (False se nao deu)."""
        cid = self.cidade["id"]
        ok, dados = self._chamar(lambda: self.conexao.abrir(cid, did), titulo)
        if not ok:
            return False
        conteudo = dados["conteudo"]
        local = mapa.normalizar_local(conteudo.get("local"))
        mudar(local)
        conteudo["local"] = mapa.normalizar_local(local)
        ok, _ = self._chamar(lambda: self.conexao.salvar(cid, did, conteudo, dados["versao"]), titulo)
        return ok

    def colocar_no_poste(self, item, poste=None):
        """Prende um CEO / CTO / Reserva Tecnica num poste: a localizacao passa a ser a do poste."""
        if not item or item.get("tipo") not in TIPOS_NO_POSTE or not self.cidade:
            return False
        if poste is None:
            postes = [(i["id"], i["titulo"] + ("" if i["tem_coordenada"] else "  (sem localização)"))
                      for i in self.itens if i["tipo"] == "POSTE"]
            if not postes:
                messagebox.showinfo("Colocar num poste", "Esta cidade ainda não tem nenhum poste.")
                return False
            escolha = DialogEscolherLista(self.app, "Colocar num poste",
                                          "Em qual poste fica %s %s?" % (item["tipo"], item["titulo"]),
                                          postes).resultado
            poste = self._item(escolha) if escolha else None
            if poste is None:
                return False

        def mudar(local):
            local["poste"] = poste["id"]
            if poste.get("tem_coordenada"):
                local["lat"], local["lon"] = poste["lat"], poste["lon"]
        if not self._gravar_local(item["id"], mudar, "Colocar num poste"):
            return False
        self.listar_diagramas()
        novo = self._item(item["id"])
        if novo is not None:
            self._escolher_diagrama(novo, no_mapa=True)
        return True

    def tirar_do_poste_sem_listar(self, item):
        """Solta do poste: fica onde o poste esta, sem vinculo."""
        if not item or not item.get("poste") or not self.cidade:
            return False

        def mudar(local):
            local["poste"] = ""
            if item.get("lat") is not None:
                local["lat"], local["lon"] = item["lat"], item["lon"]
        return self._gravar_local(item["id"], mudar, "Tirar do poste")

    def tirar_do_poste(self, item):
        if not self.tirar_do_poste_sem_listar(item):
            return False
        self.listar_diagramas()
        return True

    def editar_observacao(self, item):
        if not self.cidade or not self.conexao:
            return
        dialogo = DialogObservacao(self.app, item)
        if dialogo.resultado is None or dialogo.resultado == (item.get("observacao") or "").strip():
            return
        cid, did = self.cidade["id"], item["id"]
        ok, r = self._chamar(lambda: self.conexao.observacao_local(cid, did, dialogo.resultado),
                             "Observação")
        if ok:
            self.item_mudou(did, observacao=r["observacao"], observacao_por=r["observacao_por"],
                            observacao_em=r["observacao_em"])

    def marcar_no_mapa(self, item):
        """B0.88: Reserva Tecnica / Falha nao abrem diagrama - a localizacao e
        marcada daqui (o mesmo dialogo do editor)."""
        if not self.cidade or not self.conexao:
            return
        cid, did = self.cidade["id"], item["id"]
        ok, dados = self._chamar(lambda: self.conexao.abrir(cid, did), "Marcar no mapa")
        if not ok:
            return
        conteudo = dados["conteudo"]
        local = dict(conteudo.get("local") or {})
        if not local.get("cidade"):
            local["cidade"] = self.cidade["titulo"]
        dialogo = DialogLocal(self.app, local)
        if dialogo.resultado is None:
            return
        conteudo["local"] = dialogo.resultado
        ok, _ = self._chamar(lambda: self.conexao.salvar(cid, did, conteudo, dados["versao"]),
                             "Marcar no mapa")
        if ok:
            novo_local = mapa.normalizar_local(dialogo.resultado)
            if item.get("tipo") == "POSTE" and novo_local["lat"] is not None:
                # B1.8: o servidor ja mostra os equipamentos na coordenada nova do
                # poste; grava nela tambem, pra quem usa programa antigo / KML
                for e in item.get("no_poste") or []:
                    def mudar(local, la=novo_local["lat"], lo=novo_local["lon"]):
                        local["lat"], local["lon"] = la, lo
                    self._gravar_local(e["id"], mudar, "Marcar no mapa")
            self.listar_diagramas()
            novo = next((i for i in self.itens if i["id"] == did), None)
            if novo is not None:
                self._escolher_diagrama(novo, no_mapa=True)

    def _abrir_uma_foto(self, info):
        conexao = self.conexao

        def pronto(bruto, erro):
            if erro is not None:
                messagebox.showerror("Foto", "Não deu para pegar a foto:\n%s" % erro)
                return
            abrir_foto_no_windows(self, info["id"], bruto)
        em_segundo_plano(self, lambda: bytes_da_imagem(conexao, info["id"]), pronto)

    def abrir_fotos(self, item, anexar=False):
        if not self.cidade:
            return
        if self.diagrama_escolhido != item["id"]:
            self._escolher_diagrama(item, no_mapa=True)
        janela = getattr(self, "_janela_fotos", None)
        try:
            if janela is not None and janela.winfo_exists():
                if janela.did == item["id"] and janela.cidade_id == self.cidade["id"]:
                    janela.lift()
                    janela.focus_set()
                    if anexar:
                        janela.anexar()
                    return
                janela.destroy()
        except tk.TclError:
            pass
        self._janela_fotos = DialogImagens(self, item)
        if anexar:
            self._janela_fotos.after(50, self._janela_fotos.anexar)

    def imagens_mudaram(self, did, imagens):
        """A janela de fotos mexeu: atualiza o cartao e a faixa sem ir ao servidor."""
        self.item_mudou(did, imagens=list(imagens))

    def item_mudou(self, did, **campos):
        item = next((i for i in self.itens if i["id"] == did), None)
        if item is None:
            return
        item.update(campos)
        escolhido = self.diagrama_escolhido
        rolagem = self.lista_diagramas.tela.yview()[0]
        self._remontar_lista(self.itens)
        self.lista_diagramas.tela.yview_moveto(rolagem)
        alvo = next((i for i in self.itens if i["id"] == escolhido), None)
        if alvo is not None:
            self._escolher_diagrama(alvo)

    def _enter(self, evento):
        if self.visivel() and self.conexao and evento.widget.winfo_toplevel() is self.app \
                and self.diagrama_escolhido:
            self.abrir_escolhido()

    # ---------------- acoes ----------------
    def abrir_item(self, did):
        """Clique duplo / Abrir: POP, CEO e CTO abrem o diagrama; Reserva Tecnica e
        Falha (sem diagrama) abrem a observacao e as fotos; o Poste (B1.8) abre
        a lista dos equipamentos presos nele."""
        item = next((i for i in self.itens if i["id"] == did), None)
        if item is not None and item["tipo"] == "POSTE":
            self.abrir_poste(item)
        elif item is not None and sem_diagrama(item):
            self.abrir_fotos(item)
        elif self.cidade:
            self.app.abrir_diagrama(self.cidade, did)

    def abrir_escolhido(self):
        if self.diagrama_escolhido and self.cidade:
            self.abrir_item(self.diagrama_escolhido)
        elif self.cidade:
            self.app.status.config(text="Escolha um diagrama da lista (ou crie um novo).")

    def nova_cidade(self):
        if not self.conexao:
            return
        if self.aba == "backbone":
            nome = perguntar_texto("Novo backbone",
                                   "Nome do backbone (ex.: Backbone Campina Grande - João Pessoa):",
                                   self.app)
            if not nome or not nome.strip():
                return
            ok, grupo = self._chamar(lambda: self.conexao.criar_cidade(nome.strip(), "",
                                                                       categoria="backbone"),
                                     "Novo backbone")
            if ok:
                self.cidade = grupo
                s = nuvem.ler_sessao()
                s["ultimo_backbone"] = grupo["id"]
                nuvem.gravar_sessao(s)
                self.atualizar()
            return
        dialogo = DialogNovaCidade(self.app, None, self._buscar_municipios, self._ir_para_area,
                                   self._ufs_atendidas())
        if not dialogo.resultado:
            if self.cidade:
                self._atualizar_mapa(self._itens_mapa)  # desistiu: o mapa volta
            return
        nome, uf = dialogo.resultado
        ok, cidade = self._chamar(lambda: self.conexao.criar_cidade(nome, uf), "Nova cidade")
        if ok:
            self.cidade = cidade
            s = nuvem.ler_sessao()
            s["ultima_cidade"] = cidade["id"]
            nuvem.gravar_sessao(s)
            self.atualizar()

    def novo_diagrama(self):
        if self.cidade:
            self.app.novo_diagrama(self.cidade)

    def importar(self):
        if not self.cidade:
            return
        caminho = filedialog.askopenfilename(
            title="Importar para %s" % self.cidade["titulo"],
            filetypes=[("Google Earth / My Maps e diagramas", "*.kmz *.kml *%s *.json" % EXTENSAO),
                       ("Google Earth / My Maps (*.kmz, *.kml)", "*.kmz *.kml"),
                       ("Diagrama WaspFiber (*%s)" % EXTENSAO, "*%s" % EXTENSAO),
                       ("Todos (*.*)", "*.*")])
        if not caminho:
            return
        if caminho.lower().endswith((".kml", ".kmz")):
            self.importar_kml(caminho)
        else:
            self.app.importar_diagrama(self.cidade, caminho)

    # ---------------- KML / KMZ (B0.89) ----------------
    def importar_kml(self, caminho):
        try:
            dados = kml.ler(caminho)
        except (kml.ErroKml, OSError) as erro:
            messagebox.showerror("Importar KML/KMZ", "%s\n\n%s" % (os.path.basename(caminho), erro))
            return None
        if not dados["pontos"] and not dados["linhas"]:
            messagebox.showinfo("Importar KML/KMZ", "Não há pontos nem linhas neste arquivo%s." % (
                " (só %d áreas, que o WaspFiber não usa)" % dados["poligonos"] if dados["poligonos"] else ""))
            return None
        usados = {(i.get("titulo") or "").strip().lower() for i in self.itens}
        dialogo = DialogImportarKml(self.app, os.path.basename(caminho), dados, usados)
        escolha = dialogo.resultado
        if not escolha:
            return None
        cid, titulo_cidade = self.cidade["id"], self.cidade["titulo"]
        fila, pulados = [], 0
        for pasta, pontos, _sug in kml.grupos(dados["pontos"]):
            tipo_g = escolha["grupos"].get(pasta)
            if not tipo_g:
                continue
            for p in pontos:
                tipo = (p["tipo"] or "CTO") if tipo_g == "AUTO" else tipo_g
                nome = (p["nome"] or "").strip()[:80]
                if nome and escolha["pular"] and nome.lower() in usados:
                    pulados += 1
                    continue
                if not nome:
                    nome = nome_local_sugerido(tipo, usados)
                usados.add(nome.lower())
                fila.append((tipo, nome, p))
        # B1.8: postes primeiro, pra CEO / CTO / Reserva do arquivo ja nascerem presos neles
        fila.sort(key=lambda f: f[0] != "POSTE")
        postes = [{"id": i["id"], "nome": i["titulo"], "lat": i.get("lat"), "lon": i.get("lon")}
                  for i in self.itens if i.get("tipo") == "POSTE"]
        n_postes = 0
        tracados = [{"nome": l["nome"], "pontos": l["pontos"], "cor": l["cor"], "obs": l["desc"],
                     "pasta": l["pasta"]} for l in dados["linhas"]] if escolha["tracados"] else []
        if escolha["pular"]:
            # o mesmo traçado (nome e pontos) importado de novo nao duplica
            def chave(t):
                return (t["nome"], len(t["pontos"]), tuple(round(x, 6) for x in t["pontos"][0]),
                        tuple(round(x, 6) for x in t["pontos"][-1]))
            ja = {chave(t) for t in self.tracados}
            antes = len(tracados)
            tracados = [t for t in tracados if chave(t) not in ja]
            pulados += antes - len(tracados)
        progresso = JanelaProgresso(self.app, "Importando %s" % os.path.basename(caminho),
                                    len(fila) + (1 if tracados else 0))
        criados, falhas, parou = 0, [], ""
        for k, (tipo, nome, p) in enumerate(fila):
            if progresso.cancelado:
                parou = "Cancelado no meio: o que já foi criado ficou."
                break
            progresso.passo(k, "%s  ·  %s" % (mapa.ROTULO_TIPO_LOCAL.get(tipo, tipo), nome))
            rede = Rede()
            local = {"tipo": tipo, "nome": nome, "cidade": titulo_cidade, "lat": p["lat"],
                     "lon": p["lon"], "endereco": p.get("endereco") or "",
                     "obs": (p.get("desc") or "")[:4000]}
            if tipo in TIPOS_NO_POSTE:
                poste = kml.poste_do_ponto(p, postes)
                if poste:
                    pp = next(x for x in postes if x["id"] == poste)
                    local.update(poste=poste, lat=pp["lat"], lon=pp["lon"])
            rede.definir_local(local)
            try:
                criado = self.conexao.criar_diagrama(cid, nome, rede.to_dict())
                criados += 1
                if tipo == "POSTE":
                    postes.append({"id": criado["id"], "nome": nome, "lat": p["lat"], "lon": p["lon"],
                                   "no_poste": p.get("no_poste") or []})   # B1.9
                elif local.get("poste"):
                    n_postes += 1
            except nuvem.ErroServidor as erro:
                if erro.sem_conexao or erro.status == 401:
                    parou = str(erro)
                    break
                falhas.append("%s: %s" % (nome, erro))
        n_tr = 0
        if tracados and not parou:
            progresso.passo(len(fila), "Traçados (%d)" % len(tracados))
            try:
                for i in range(0, len(tracados), 200):
                    r = self.conexao.adicionar_tracados(cid, tracados[i:i + 200])
                    n_tr += len(r.get("adicionados") or [])
            except nuvem.ErroServidor as erro:
                falhas.append("Traçados: %s" % erro)
        progresso.fechar()
        self.listar_diagramas()
        self.mapa_cidade.enquadrar()
        partes = ["%s criados no mapa" % quantos(criados, "item", "itens")]
        if n_postes:
            partes.append("%s presos em postes" % quantos(n_postes, "equipamento"))
        if tracados:
            partes.append(quantos(n_tr, "traçado"))
        if pulados:
            partes.append("%d pulados (nome que já existia)" % pulados)
        texto = "\n".join(partes)
        if parou:
            texto += "\n\nParou: %s" % parou
        if falhas:
            texto += "\n\nNão entraram (%d):\n%s" % (len(falhas), "\n".join(falhas[:12]))
        (messagebox.showwarning if (falhas or parou) else messagebox.showinfo)("Importar KML/KMZ", texto)
        return {"criados": criados, "tracados": n_tr, "pulados": pulados, "falhas": falhas}

    def exportar_kml(self, caminho=None):
        if not self.cidade:
            return None
        if caminho is None:
            sugestao = re.sub(r'[\\/:*?"<>|]+', "-", self.cidade["titulo"]).strip() or "WaspFiber"
            caminho = filedialog.asksaveasfilename(
                title="Exportar %s" % self.cidade["titulo"], initialfile=sugestao + ".kmz",
                defaultextension=".kmz",
                filetypes=[("Google Earth (*.kmz)", "*.kmz"), ("KML (*.kml)", "*.kml")])
            if not caminho:
                return None
        titulos = {i["id"]: i.get("titulo") for i in self.itens}
        itens = [{"tipo": i.get("tipo"), "nome": i.get("titulo"), "lat": i.get("lat"), "lon": i.get("lon"),
                  "obs": i.get("observacao") or "", "endereco": i.get("endereco") or "",
                  # B1.8: o vinculo com o poste vai no KMZ (e volta ao importar)
                  "poste": titulos.get(i.get("poste") or "", ""),
                  "no_poste": [e["titulo"] for e in i.get("no_poste") or []]}
                 for i in self.itens]
        com_local = [i for i in itens if i["lat"] is not None and i["lon"] is not None]
        try:
            kml.escrever(caminho, self.cidade["titulo"], com_local, self.tracados)
        except OSError as erro:
            messagebox.showerror("Exportar KMZ", "%s\n\n%s" % (caminho, erro))
            return None
        texto = "%s e %s em\n%s" % (quantos(len(com_local), "item", "itens"),
                                     quantos(len(self.tracados), "traçado"), caminho)
        if len(com_local) < len(itens):
            texto += "\n\n%d sem localização no mapa ficaram de fora." % (len(itens) - len(com_local))
        messagebox.showinfo("Exportar KMZ", texto + "\n\nAbre no Google Earth, no My Maps e no geoGRID.")
        return caminho

    def abrir_tracados(self):
        if self.cidade and self.tracados:
            DialogTracados(self.app, self)

    def _escolheu_tracado(self, tid, x, y):
        tr = next((t for t in self.tracados if t["id"] == tid), None)
        if tr is None:
            return
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="%s  -  %s" % (tr["nome"], distancia_texto(tr["pontos"])), state="disabled")
        if tr.get("pasta"):
            menu.add_command(label=tr["pasta"], state="disabled")
        if tr.get("obs"):
            menu.add_command(label=tr["obs"].splitlines()[0][:70], state="disabled")
        menu.add_separator()
        menu.add_command(label="Alterar traçado...", command=lambda: self.alterar_tracado(tr))
        menu.add_command(label="Renomear...", command=lambda: self.renomear_tracado(tr))
        if self._pode_excluir():
            menu.add_command(label="Excluir traçado", command=lambda: self.excluir_tracados([tr]))
        menu.add_command(label="Todos os traçados...", command=self.abrir_tracados)
        menu.tk_popup(x, y)

    def alterar_tracado(self, tr):
        """B0.90: mexer no desenho do tracado (pontos) no mapa."""
        d = DialogRotaCabo(self.app, None, None, tr["pontos"], titulo="Alterar traçado: %s" % tr["nome"],
                           cor=tr.get("cor") or kml.COR_TRACADO, marcadores=self._marcadores_da_cidade())
        if not d.resultado:
            return False
        pontos = d.resultado[0]
        if pontos == [list(p) for p in tr["pontos"]]:
            return False
        ok, lista = self._chamar(lambda: self.conexao.alterar_tracado(self.cidade["id"], tr["id"],
                                                                      pontos=pontos), "Alterar traçado")
        if ok:
            self.tracados = lista
            self._atualizar_mapa(self.itens)
        return ok

    def renomear_tracado(self, tr):
        nome = perguntar_texto("Renomear traçado", "Nome do traçado:", self.app, tr["nome"])
        if not nome or nome.strip() == tr["nome"]:
            return False
        ok, lista = self._chamar(lambda: self.conexao.alterar_tracado(self.cidade["id"], tr["id"],
                                                                      nome=nome.strip()), "Renomear traçado")
        if ok:
            self.tracados = lista
            self._atualizar_mapa(self.itens)
        return ok

    def excluir_tracados(self, lista):
        if not lista or not self._pode_excluir():
            return False
        texto = ("Excluir o traçado \"%s\"?" % lista[0]["nome"]) if len(lista) == 1 else \
            "Excluir %d traçados?" % len(lista)
        if not messagebox.askyesno("Excluir traçado", texto + "\n\n(fica na lixeira do servidor)"):
            return False
        ok, novos = self._chamar(lambda: self.conexao.remover_tracados(self.cidade["id"],
                                                                       [t["id"] for t in lista]),
                                 "Excluir traçado")
        if ok:
            self.tracados = novos
            self._buscar_tracados()
            self._atualizar_mapa(self.itens)
        return ok


def reabrir_programa():
    """Abre uma copia nova do programa (pra trocar o tema). True se abriu.
    B0.83: no .exe (PyInstaller onefile) a copia nova herdava as variaveis do
    processo atual e usava a pasta temporaria _MEI dele, que e apagada quando
    o atual fecha: o programa reaberto quebrava. PYINSTALLER_RESET_ENVIRONMENT
    faz a copia nova se desempacotar sozinha."""
    import subprocess
    congelado = getattr(sys, "frozen", False)
    args = [sys.executable] if congelado else [sys.executable, os.path.abspath(__file__)]
    liberar_instancia()                # B1.9: a copia nova nao pode se achar "a segunda"
    try:
        subprocess.Popen(args, close_fds=True, env=atualizar.ambiente_limpo(),
                         cwd=os.path.dirname(os.path.abspath(sys.executable)) if congelado else None)
    except OSError:
        return False
    return True


class DialogAtualizacao(tk.Toplevel):
    """B0.84: avisa que saiu versao nova, baixa com barra de progresso e troca o
    .exe. resultado: "atualizar" (baixado, pode trocar), "pular" ou None."""

    def __init__(self, app, info, url):
        super().__init__(app)
        self.app, self.info, self.url = app, info, url
        self.resultado, self.arquivo = None, None
        self._cancelar = False
        self._baixando = False
        t = TEMA
        self.title("Atualização do WaspFiber")
        self.configure(bg=t["ui_fundo"])
        self.resizable(False, False)
        self.transient(app)
        corpo = ttk.Frame(self, padding=(20, 18, 20, 8))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Versão nova: %s" % info["versao"],
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(corpo, text="Você usa a %s. Tamanho do download: %.1f MB."
                  % (VERSAO, (info.get("tamanho") or 0) / 1048576.0),
                  style="Fraco.TLabel").pack(anchor="w", pady=(2, 10))
        notas = [l.strip(" -*\t") for l in (info.get("notas") or "").splitlines() if l.strip(" -*\t")]
        if notas:
            ttk.Label(corpo, text="Novidades:").pack(anchor="w")
            for linha in notas[:8]:
                ttk.Label(corpo, text="•  " + linha, wraplength=ppx(400),
                          justify="left").pack(anchor="w", padx=(6, 0))
        self.barra = ttk.Progressbar(corpo, length=ppx(400), mode="determinate", maximum=1000)
        self.lbl = ttk.Label(corpo, text="", style="Fraco.TLabel", wraplength=ppx(400))
        self.lbl.pack(anchor="w", pady=(12, 0))
        if not atualizar.pode_se_trocar():
            self.lbl.configure(text="Este programa está rodando pelo código-fonte (.py): "
                                    "ele baixa a versão nova, mas não troca sozinho.")
        caixa = ttk.Frame(self, padding=(20, 4, 16, 16))
        caixa.pack(fill="x")
        self.bt_ok = ttk.Button(caixa, text="Atualizar agora", style="Acento.TButton",
                                command=self._atualizar)
        self.bt_ok.pack(side="right", padx=4)
        self.bt_depois = ttk.Button(caixa, text="Agora não", command=self._fechar)
        self.bt_depois.pack(side="right", padx=4)
        self.bt_pular = ttk.Button(caixa, text="Pular esta versão", command=self._pular)
        self.bt_pular.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self.bind("<Escape>", lambda _e: self._fechar())
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_width()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_height()) // 3
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        self.grab_set()
        self.bt_ok.focus_set()
        self.wait_window()

    def _fechar(self):
        if self._baixando:
            self._cancelar = True
            return
        self.destroy()

    def _pular(self):
        self.resultado = "pular"
        self.destroy()

    def _atualizar(self):
        if self._baixando:
            return
        self._baixando, self._cancelar = True, False
        self.bt_ok.configure(state="disabled")
        self.bt_pular.configure(state="disabled")
        self.bt_depois.configure(text="Cancelar")
        self.barra.pack(anchor="w", pady=(12, 0), before=self.lbl)
        self.lbl.configure(text="Baixando...")
        andamento = {"feito": 0, "total": int(self.info.get("tamanho") or 0)}

        def progresso(feito, total):
            andamento["feito"], andamento["total"] = feito, total or andamento["total"]

        def mostrar():
            if not self._baixando:
                return
            try:
                total = andamento["total"] or 1
                self.barra["value"] = min(1000, andamento["feito"] * 1000 // total)
                self.lbl.configure(text="Baixando... %.1f de %.1f MB"
                                   % (andamento["feito"] / 1048576.0, total / 1048576.0))
                self.after(150, mostrar)
            except tk.TclError:
                pass

        def pronto(caminho, erro):
            self._baixando = False
            if erro is not None:
                if self._cancelar:
                    self.destroy()
                    return
                self.lbl.configure(text=str(erro))
                self.bt_ok.configure(state="normal", text="Tentar de novo")
                self.bt_pular.configure(state="normal")
                self.bt_depois.configure(text="Agora não")
                return
            self.arquivo, self.resultado = caminho, "atualizar"
            self.destroy()

        mostrar()
        em_segundo_plano(self, lambda: atualizar.baixar(self.url, self.info, progresso,
                                                        lambda: self._cancelar), pronto)


class DialogConfiguracoes(DialogoBase):
    """B0.83: Configuracoes do programa. resultado = {"tema", "fonte"}."""

    def __init__(self, parent):
        self.resultado = None
        super().__init__(parent, "Configurações")

    def body(self, master):
        config = mapa.ler_config()
        self.var_tema = tk.StringVar(value=tema_preferido())
        fonte = config.get("fonte")
        self.var_fonte = tk.StringVar(value=fonte if fonte in mapa.FONTES_DISPONIVEIS else "auto")

        ttk.Label(master, text="Configurações", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(master, text="%s %s" % (APP_NOME, VERSAO),
                  style="Fraco.TLabel").pack(anchor="w", pady=(0, 10))

        aparencia = ttk.LabelFrame(master, text="Aparência", padding=(12, 8))
        aparencia.pack(fill="x", pady=(0, 10))
        primeiro = None
        for chave, texto in (("prancheta", "Claro (Prancheta) - padrão"),
                             ("grafite", "Escuro (Grafite)")):
            rb = ttk.Radiobutton(aparencia, text=texto, value=chave, variable=self.var_tema)
            rb.pack(anchor="w", pady=2)
            primeiro = primeiro or rb
        ttk.Label(aparencia, text="Tema atual: %s. A troca vale ao reabrir o programa "
                                  "(ele oferece reabrir na hora)." % TEMA["nome"],
                  style="Fraco.TLabel", wraplength=ppx(380)).pack(anchor="w", pady=(4, 0))

        quadro_mapa = ttk.LabelFrame(master, text="Mapa", padding=(12, 8))
        quadro_mapa.pack(fill="x", pady=(0, 10))
        ttk.Label(quadro_mapa, text="Mapa que aparece ao abrir:").pack(anchor="w", pady=(0, 2))
        opcoes = [("auto", "Automático (segue o tema)")] + [
            (chave, mapa.FONTES[chave]["rotulo"]) for chave in mapa.FONTES_DISPONIVEIS]
        for chave, texto in opcoes:
            ttk.Radiobutton(quadro_mapa, text=texto, value=chave,
                            variable=self.var_fonte).pack(anchor="w", pady=2)

        self._procurar = False
        self.var_auto = tk.BooleanVar(value=config.get("atualizar_sozinho", True) is not False)
        quadro_at = ttk.LabelFrame(master, text="Atualizações", padding=(12, 8))
        quadro_at.pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(quadro_at, text="Avisar quando sair uma versão nova",
                        variable=self.var_auto).pack(anchor="w", pady=2)
        linha_at = ttk.Frame(quadro_at)
        linha_at.pack(fill="x", pady=(4, 0))
        ttk.Button(linha_at, text="Procurar agora", command=self._procurar_agora).pack(side="left")
        ttk.Label(linha_at, text="  Versão instalada: %s" % VERSAO,
                  style="Fraco.TLabel").pack(side="left")

        pasta = ttk.LabelFrame(master, text="Arquivos do programa", padding=(12, 8))
        pasta.pack(fill="x")
        ttk.Label(pasta, text=mapa.pasta_cache(), style="Fraco.TLabel",
                  wraplength=ppx(380)).pack(anchor="w")
        ttk.Button(pasta, text="Abrir pasta", command=self._abrir_pasta).pack(anchor="w", pady=(6, 0))
        return primeiro

    def _abrir_pasta(self):
        caminho = mapa.pasta_cache()
        try:
            os.makedirs(caminho, exist_ok=True)
            os.startfile(caminho)
        except (OSError, AttributeError) as erro:
            messagebox.showerror("Configurações", "Não consegui abrir a pasta:\n%s" % erro,
                                 parent=self)

    def _procurar_agora(self):
        self._procurar = True
        self.ok()

    def apply(self):
        self.resultado = {"tema": self.var_tema.get(), "fonte": self.var_fonte.get(),
                          "atualizar_sozinho": bool(self.var_auto.get()),
                          "procurar": self._procurar}


class App(tk.Tk):
    DICA = ("Clique numa porta do diagrama e depois em outra para criar a fusão. "
            "Arraste o equipamento (por qualquer parte) para movê-lo. "
            "Roda do mouse = zoom, arrastar no vazio = mover a vista.")

    def __init__(self):
        windows = sys.platform == "win32"
        if windows:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WaspFiber.Desktop.Editor")
        super().__init__()
        if windows:
            # O Explorer pode consultar o ícone assim que a janela fica visível.
            self.withdraw()
        nix_ui.usar_janela(self)
        self._definir_icone()
        medir_escala_da_tela(self)
        nix_ui.tingir_icones(TEMA)
        self.title(APP_NOME)
        ax, ay, tela_l, tela_a = area_de_trabalho(self)
        # altura: a area livre menos a barra de titulo (~40 px) e uma folga
        larg, alt = min(ppx(1380), tela_l - 40), min(ppx(850), tela_a - ppx(40) - 16)
        self.geometry("%dx%d+%d+%d" % (larg, alt, ax + max(0, (tela_l - larg) // 2),
                                       ay + max(0, (tela_a - alt - ppx(40)) // 3)))
        nix_ui.barra_de_titulo_em_todas(self, TEMA.get("escuro", True), TEMA["ui_fundo"])
        self.minsize(min(ppx(1000), tela_l - 80), min(ppx(620), tela_a - 120))

        self.rede = Rede()
        self.caminho_atual = None
        # B0.39: os diagramas ficam no servidor. documento = o diagrama aberto
        # (cidade, id e versao no servidor); conexao = login lembrado
        self.documento = None
        self.conexao = nuvem.Conexao.da_sessao_salva()
        self._sincronizando = False
        self.porta_selecionada = None
        self.escala = 1.0
        self.cena = None
        self._arraste_eq = None
        self.mostrar_potencia = True   # camada de potencia (dBm) no diagrama
        self.selecao_lote = []         # portas marcadas com Shift+clique
        self._origem_arraste = None
        self._redesenho_pendente = False
        self.destaque = set()          # fusoes realcadas pelo rastreio
        self.alteracoes_pendentes = False
        self._estado_salvo = None      # B1.9: assinatura da rede como foi salva (desfazer ate ela)
        self._descartou = False        # B1.9: a pessoa escolheu "descartar" no ultimo aviso
        self.report_callback_exception = self._erro_na_janela   # B1.9: nada de erro mudo
        self._historico = []           # estados anteriores (desfazer)
        self._refazer = []
        self._janela_busca = None
        self._janela_pendencias = None

        self._aplicar_estilo()
        self._montar_menu()
        self._montar_layout()
        self._montar_atalhos()
        self.protocol("WM_DELETE_WINDOW", self.acao_sair)
        nix_ui.barra_de_titulo_escura(self)
        self.atualizar_tudo(centralizar=True)
        # B0.36: o programa abre na tela das cidades, nao direto no diagrama
        self.tela_inicio = TelaInicio(self)
        self.tela_inicio.mostrar()
        if windows:
            self.deiconify()
        self.after(1500, self._sincronizar_periodico)   # envia o que ficou sem conexao
        self.after(400, self._oferecer_recuperacao)
        self.after(3000, self._checagem_ao_abrir)       # B0.84: versao nova no servidor

    # ---------------- protecao do trabalho ----------------
    def _snapshot(self):
        """Guarda o estado atual antes de uma alteracao, pra permitir desfazer."""
        try:
            self._historico.append(json.dumps(self.rede.to_dict()))
        except Exception:
            return
        if len(self._historico) > 60:
            self._historico.pop(0)
        self._refazer.clear()

    def _marcar_alterado(self):
        self.alteracoes_pendentes = True
        gravar_autosave(self.rede, self.caminho_atual, getattr(self, "documento", None))
        if hasattr(self, "lbl_alterado"):
            self._atualizar_cabecalho()

    def _assinatura_rede(self):
        try:
            return json.dumps(self.rede.to_dict(), sort_keys=True, ensure_ascii=False)
        except Exception:
            return None

    def _marcar_salvo(self):
        """B1.9: salvo (no servidor ou na fila deste PC): lembra como a rede
        estava, pra que desfazer ate aqui volte a contar como salvo."""
        self.alteracoes_pendentes = False
        self._estado_salvo = self._assinatura_rede()

    def _erro_na_janela(self, tipo, valor, tb):
        """B1.9: erro num clique/atalho: vai pro erros.log e avisa (sem repetir)."""
        avisar_erro_inesperado(tipo, valor, tb, "interface", self)

    def acao_desfazer(self, _evento=None):
        if not self._historico:
            self.status.config(text="Nada para desfazer.")
            return
        try:
            self._refazer.append(json.dumps(self.rede.to_dict()))
            self.rede = Rede.from_dict(json.loads(self._historico.pop()))
        except Exception as erro:
            messagebox.showerror("Não foi possível desfazer", str(erro))
            return
        self._depois_de_trocar_rede()
        self.status.config(text="Desfeito. (%s)" % quantos(len(self._historico), "passo restante",
                                                              "passos restantes"))

    def acao_refazer(self, _evento=None):
        if not self._refazer:
            self.status.config(text="Nada para refazer.")
            return
        try:
            self._historico.append(json.dumps(self.rede.to_dict()))
            self.rede = Rede.from_dict(json.loads(self._refazer.pop()))
        except Exception as erro:
            messagebox.showerror("Não foi possível refazer", str(erro))
            return
        self._depois_de_trocar_rede()

    def _depois_de_trocar_rede(self):
        """Depois de desfazer/refazer/abrir: as janelas auxiliares apontam pra
        rede antiga, entao elas se atualizam ou fecham."""
        self.porta_selecionada = None
        self.destaque = set()
        if self._estado_salvo is not None and self._assinatura_rede() == self._estado_salvo:
            # B1.9: desfez ate o estado salvo: nao ha mais nada pendente
            self.alteracoes_pendentes = False
            apagar_autosave()
            if hasattr(self, "lbl_alterado"):
                self._atualizar_cabecalho()
        else:
            self._marcar_alterado()
        self.atualizar_tudo()
        for janela in (self._janela_busca, self._janela_pendencias):
            if janela is not None and janela.winfo_exists():
                janela.rede = self.rede
                if hasattr(janela, "atualizar"):
                    janela.atualizar()
                elif hasattr(janela, "_procurar"):
                    janela._procurar()

    def _confirmar_descarte(self, titulo):
        """Pergunta o que fazer com alteracoes nao salvas. True = pode seguir."""
        self._descartou = False
        if not self.alteracoes_pendentes:
            return True
        resposta = messagebox.askyesnocancel(
            titulo, "Você tem alterações que ainda não foram salvas.\n\n"
                    "Salvar antes de continuar?\n\n"
                    "Sim = salvar    |    Não = descartar    |    Cancelar = voltar")
        if resposta is None:
            return False
        if resposta:
            self.acao_salvar()
            return not self.alteracoes_pendentes   # se cancelou o Salvar como, aborta
        self._descartou = True
        return True

    def acao_sair(self):
        if not self._confirmar_descarte("Sair"):
            return
        # B1.9: so apaga a recuperacao se o trabalho chegou no servidor/na fila
        # (ou se a pessoa mandou descartar); senao fica pra proxima vez
        if not self.alteracoes_pendentes or self._descartou:
            apagar_autosave()
        self.destroy()

    def _oferecer_recuperacao(self):
        """Se o programa foi fechado no meio do trabalho, oferece o que ficou.
        B1.9: tambem a recuperacao de outra janela do WaspFiber que fechou/caiu
        (recuperacao-<pid>.json de processo que nao existe mais)."""
        if self.rede.equipamentos:
            return
        candidatos = [None] + autosaves_orfaos()      # None = a desta janela
        for caminho in candidatos:
            rede, info = ler_autosave(caminho)
            if rede is None:
                if caminho is not None:
                    apagar_autosave(caminho)          # orfao vazio/estragado
                continue
            quando = (info or {}).get("quando", "sessão anterior")
            arquivo = (info or {}).get("arquivo") or ""
            detalhe = ("\nArquivo de origem: %s" % arquivo) if arquivo else ""
            if messagebox.askyesno(
                    "Recuperar trabalho",
                    "Encontrei um trabalho da sessão anterior que não foi salvo "
                    "(%d equipamentos, %d fusões), de %s.%s\n\nQuer recuperar?"
                    % (len(rede.equipamentos), len(rede.fusoes), quando, detalhe)):
                self.rede = rede
                self.caminho_atual = None
                self.documento = (info or {}).get("documento")
                self.alteracoes_pendentes = True
                self._estado_salvo = None
                if caminho is not None:
                    # passa a ser a recuperacao desta janela
                    if gravar_autosave(self.rede, None, self.documento):
                        apagar_autosave(caminho)
                self.mostrar_editor()
                self.atualizar_tudo(centralizar=True)
                return
            apagar_autosave(caminho)

    CLASSES_DE_CAMPO = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")

    def _no_editor(self):
        """True quando o diagrama esta na tela (nao a tela das cidades/login)."""
        inicio = getattr(self, "tela_inicio", None)
        return not (inicio is not None and inicio.visivel())

    def _evento_na_principal(self, evento, janelas_de_apoio=False):
        """bind_all pega a tecla em qualquer janela: dentro de um dialogo
        (porta, rota, fotos) o atalho mexeria no diagrama por tras dele -
        o Ctrl+Z trocaria a rede e o dialogo perderia o que fez.
        janelas_de_apoio (B1.4): a busca avancada e as pendencias ficam
        abertas ao lado do diagrama e se atualizam quando a rede muda
        (_depois_de_trocar_rede) - nelas os atalhos com Ctrl valem."""
        try:
            pega = self.grab_current()
            if pega is not None and pega.winfo_toplevel() is not self:
                return False
        except (KeyError, tk.TclError):
            return False
        if evento is None:
            return True
        try:
            janela = evento.widget.winfo_toplevel()
        except (AttributeError, KeyError, tk.TclError):
            return False             # widget interno do Tk (ex.: lista do combobox)
        if janela is self:
            return True
        return janelas_de_apoio and janela in (self._janela_busca, self._janela_pendencias)

    def _atalho(self, funcao, fora_de_campo=False):
        """B0.55: atalhos do editor so valem com o diagrama na tela; os de
        edicao (desfazer, refazer, duplicar) nao disparam enquanto se digita
        num campo - la o Ctrl+Z e do campo, nao do diagrama."""
        def tratar(evento=None):
            if not self._no_editor() or not self._evento_na_principal(evento, True):
                return None
            if fora_de_campo and evento is not None:
                try:
                    classe = evento.widget.winfo_class()
                except (AttributeError, tk.TclError):
                    classe = ""
                if classe in self.CLASSES_DE_CAMPO:
                    return None
            funcao()
            return "break"
        return tratar

    def _montar_atalhos(self):
        # maiuscula tambem: com o Caps Lock ligado o Tk manda "Control-S"
        pares = [
            ("s", self._atalho(self.acao_salvar)),
            ("o", self._atalho(self.acao_abrir)),
            ("z", self._atalho(self.acao_desfazer, fora_de_campo=True)),
            ("y", self._atalho(self.acao_refazer, fora_de_campo=True)),
            ("k", self._atalho(self.abrir_paleta)),
            ("f", self._atalho(self.acao_buscar)),          # B0.55: Ctrl+F = buscar
            ("l", self._atalho(self.acao_buscar)),
            ("r", self._atalho(self.acao_rastrear)),        # B0.55: Ctrl+R = rastrear
            ("d", self._atalho(self.acao_duplicar_equipamento, fora_de_campo=True)),
        ]
        for letra, funcao in pares:
            self.bind_all("<Control-%s>" % letra, funcao)
            self.bind_all("<Control-%s>" % letra.upper(), funcao)
            # o bind_all roda depois da classe do campo: o Ctrl+K do Entry
            # apagava ate o fim e o Ctrl+O do Text quebrava a linha antes
            # do atalho. Na classe, o atalho vem primeiro e para ali.
            if letra in "kof":
                for classe in self.CLASSES_DE_CAMPO:
                    self.bind_class(classe, "<Control-%s>" % letra, funcao)
                    self.bind_class(classe, "<Control-%s>" % letra.upper(), funcao)
        self.bind_all("<Control-comma>", lambda e: (self.acao_configuracoes(), "break")[1]
                      if self._evento_na_principal(e, True) else None)
        self.bind_all("<F1>", lambda _: self.acao_ajuda())
        self.bind_all("<F5>", self._atalho(self.acao_pendencias))
        self.bind_all("<KeyPress-i>", self._tecla_atalho(self.acao_inverter_lado))
        self.bind_all("<KeyPress-I>", self._tecla_atalho(self.acao_inverter_lado))
        self.bind_all("<KeyPress-p>", self._tecla_atalho(self.acao_alternar_potencia))
        self.bind_all("<KeyPress-P>", self._tecla_atalho(self.acao_alternar_potencia))
        self.bind_all("<Delete>", self._tecla_atalho(self.acao_remover_equipamento))
        self.bind_all("<Escape>", self._tecla_esc)

    # ---------------- janela ----------------
    def _definir_icone(self):
        if sys.platform == "win32":
            caminho = os.path.join(os.path.dirname(__file__), "waspfiber.ico")
            try:
                self.iconbitmap(default=caminho)
                self.iconbitmap(caminho)
                nix_ui.icones_nativos(self, caminho)
                return
            except tk.TclError:
                pass
        try:
            self.iconphoto(True, nix_ui.logo_icone())
        except tk.TclError:
            pass

    def _montar_menu(self):
        """Sem barra de menu nativa (no Windows ela e branca e ignora o tema).
        Tudo fica no menu '...' do canto e na paleta de comandos (Ctrl+K)."""
        self.config(menu="")
        # barra de titulo escura nas janelas de dialogo tambem
        self._janelas_escurecidas = set()
        self.bind_class("Toplevel", "<Map>", self._escurecer_dialogo, add="+")

    def _escurecer_dialogo(self, evento):
        janela = evento.widget
        if str(janela) in self._janelas_escurecidas or getattr(janela, "_titulo_escuro", False):
            return
        self._janelas_escurecidas.add(str(janela))
        try:
            if not janela.overrideredirect():
                nix_ui.barra_de_titulo_escura(janela)
        except Exception:
            pass

    def _comandos(self):
        """Tudo que o programa sabe fazer: alimenta a paleta (Ctrl+K) e o
        menu '...'. (icone, nome, atalho, funcao, palavras extras pra busca)"""
        return [
            ("house", "Início (cidades e diagramas)", "", self.mostrar_inicio,
             "voltar cidade cidades pasta início diagramas trocar abrir"),
            ("plus", "Novo equipamento", "", self.acao_novo_equipamento,
             "criar cadastrar dio olt switch rb acomodador cto cabo fibra"),
            ("layers", "Criar vários equipamentos", "", self.acao_criar_lote, "lote leva serie"),
            ("copy", "Duplicar equipamento", "Ctrl+D", self.acao_duplicar_equipamento,
             "copiar repetir"),
            ("pencil", "Editar equipamento", "", self.acao_editar_equipamento,
             "renomear nome portas"),
            ("box", "Novo módulo", "", self.acao_novo_modulo,
             "placa gpon controle grupamento sfp qsfp splitter"),
            ("arrow-left-right", "Inverter lado das portas", "", self.acao_inverter_lado,
             "espelhar lado"),
            ("activity", "Mostrar / ocultar potência (dBm)", "P", self.acao_alternar_potencia,
             "sinal dbm nível atenuação camada"),
            ("activity", "Potência de saída da porta da OLT", "", self.acao_potencia_porta,
             "dbm sinal transmissão tx laser"),
            ("rotate-cw", "Girar (vertical / horizontal)", "", self.acao_girar_dio,
             "virar deitar em pé orientação"),
            ("trash-2", "Excluir equipamento", "", self.acao_remover_equipamento,
             "remover apagar deletar"),
            ("map-pin", "Localização do diagrama (mapa)", "", self.acao_local,
             "mapa local gps coordenada endereço pop cto ceo caixa emenda onde fica"),
            ("map", "Abrir no Google Maps", "", self.acao_google_maps,
             "mapa google maps navegador rota como chegar"),
            ("globe", "Abrir no Google Earth", "", self.acao_google_earth,
             "google earth satélite 3d navegador"),
            ("route", "Rastrear caminho da fibra", "Ctrl+R", self.acao_rastrear,
             "perda potência db sinal caminho"),
            ("x", "Limpar destaque do rastreio", "", self.acao_limpar_destaque, "tirar"),
            ("triangle-alert", "Pendências e capacidade", "F5", self.acao_pendencias,
             "erros problemas portas livres ocupação"),
            ("search", "Busca avançada (tabela)", "", self.acao_busca_avancada,
             "procurar cliente porta"),
            ("layout-grid", "Organizar layout", "", self.acao_organizar,
             "arrumar colunas alinhar"),
            ("maximize-2", "Centralizar o diagrama", "", lambda: self.atualizar_tudo(True),
             "enquadrar ajustar tela zoom"),
            ("zoom-in", "Aproximar", "", lambda: self.aplicar_zoom(1.2), "zoom mais"),
            ("zoom-out", "Afastar", "", lambda: self.aplicar_zoom(1 / 1.2), "zoom menos"),
            ("undo-2", "Desfazer", "Ctrl+Z", self.acao_desfazer, "voltar"),
            ("redo-2", "Refazer", "Ctrl+Y", self.acao_refazer, ""),
            ("file-plus", "Novo diagrama", "", self.acao_nova, "novo criar pop cto ceo caixa"),
            ("download", "Importar diagrama de arquivo", "Ctrl+O", self.acao_abrir,
             "abrir arquivo carregar json importar enviar servidor"),
            ("save", "Salvar", "Ctrl+S", self.acao_salvar, "gravar arquivo"),
            ("save", "Salvar como cópia", "", self.acao_salvar_como, "gravar copia duplicar servidor"),
            ("download", "Exportar diagrama", "", self.acao_exportar,
             "pdf svg ps imagem imprimir"),
            ("file-text", "Relatório PDF completo", "", self.acao_relatorio,
             "exportar imprimir tabela"),
            ("file-down", "Planilha para o Excel (CSV)", "", self.acao_relatorio_csv,
             "exportar csv excel tabela"),
            ("circle-help", "Como usar", "F1", self.acao_ajuda, "ajuda manual"),
            ("activity", "Autoteste", "", self.acao_autoteste, "verificar diagnóstico"),
            ("settings-2", "Configurações", "Ctrl+,", self.acao_configuracoes,
             "configuração preferências opções ajustes tema mapa pasta"),
            ("download", "Procurar atualização", "", self.acao_procurar_atualizacao,
             "versão nova atualizar update baixar"),
            ("layers", self._nome_troca_tema(), "", self.acao_trocar_tema,
             "tema aparência cor escuro claro prancheta grafite papel"),
            ("x", "Sair do WaspFiber", "", self.acao_sair, "fechar"),
        ]

    def _nome_troca_tema(self):
        return ("Tema escuro (Grafite)" if TEMA is TEMA_PRANCHETA
                else "Tema claro (Prancheta)")

    def acao_trocar_tema(self):
        """B0.59: Prancheta (claro, padrao) <-> Grafite (escuro). As janelas sao
        montadas com as cores do tema, entao a troca vale ao reabrir."""
        self._mudar_tema("grafite" if TEMA is TEMA_PRANCHETA else "prancheta")

    def _mudar_tema(self, novo):
        """Grava o tema escolhido e oferece reabrir o programa ja com ele."""
        if novo not in ("prancheta", "grafite"):
            return
        if not mapa.gravar_config({"tema": novo}):
            messagebox.showerror("Tema", "Não consegui gravar a configuração em:\n%s"
                                 % mapa.pasta_cache(), parent=self)
            return
        if TEMAS[novo] is TEMA:
            return
        if not messagebox.askyesno(
                "Tema", "O tema %s vale a partir da próxima vez que o programa abrir.\n\n"
                        "Reabrir agora?" % TEMAS[novo]["nome"], parent=self):
            return
        if not self._confirmar_descarte("Reabrir"):
            return
        if not self.alteracoes_pendentes or self._descartou:     # B1.9
            apagar_autosave()
        if not reabrir_programa():
            messagebox.showerror("Tema", "Não consegui reabrir o programa sozinho. "
                                 "Feche e abra de novo para ver o tema %s."
                                 % TEMAS[novo]["nome"], parent=self)
            return
        self.destroy()

    def acao_configuracoes(self):
        """B0.83: tela de Configuracoes (tema, mapa, pasta de configuracao)."""
        dialogo = DialogConfiguracoes(self)
        if not dialogo.resultado:
            return
        fonte = dialogo.resultado["fonte"]
        mapa.gravar_config({"fonte": None if fonte == "auto" else fonte,
                            "atualizar_sozinho": dialogo.resultado["atualizar_sozinho"]})
        if dialogo.resultado.get("procurar"):
            self.after(50, lambda: self.verificar_atualizacao(manual=True))
        tela = getattr(self, "tela_inicio", None)
        mapa_cidade = getattr(tela, "mapa_cidade", None)
        if mapa_cidade is not None:
            try:
                mapa_cidade.trocar_fonte(mapa.fonte_inicial(bool(TEMA.get("escuro"))))
                tela._mostrar_fonte_mapa()
            except (tk.TclError, AttributeError):
                pass
        self._mudar_tema(dialogo.resultado["tema"])

    # ---------------- B0.84: atualizacao automatica ----------------
    def _url_atualizacao(self):
        return os.environ.get("WASPFIBER_ATUALIZACAO") or (
            self.conexao.url if self.conexao else nuvem.SERVIDOR_PADRAO)

    def _checagem_ao_abrir(self):
        """Ao abrir: confere em silencio (sem internet, nao fala nada)."""
        config = mapa.ler_config()
        try:
            falhou = atualizar.falha_da_ultima_troca()      # B1.9: a troca nao deu certo
        except OSError:
            falhou = None
        if falhou:
            mapa.gravar_config({"atualizado_de": None})
            messagebox.showwarning("Atualização", falhou, parent=self)
            config["atualizado_de"] = None
        if config.get("atualizado_de") and config["atualizado_de"] != VERSAO:
            mapa.gravar_config({"atualizado_de": None})
            messagebox.showinfo("Atualização", "WaspFiber atualizado: %s → %s."
                                % (config["atualizado_de"], VERSAO), parent=self)
        if config.get("atualizar_sozinho", True) is False:
            return
        if not (atualizar.pode_se_trocar() or os.environ.get("WASPFIBER_ATUALIZACAO")):
            return                     # rodando pelo .py: so quando pedir
        self.verificar_atualizacao(manual=False)

    def verificar_atualizacao(self, manual=True):
        if getattr(self, "_procurando_versao", False):
            return
        self._procurando_versao = True
        url = self._url_atualizacao()
        if manual:
            self.status.config(text="Procurando versão nova...")

        def pronto(info, erro):
            self._procurando_versao = False
            if erro is not None:
                if manual:
                    self.status.config(text="")
                    messagebox.showwarning("Atualização", str(erro), parent=self)
                return
            if not info:
                if manual:
                    self.status.config(text="")
                    messagebox.showinfo("Atualização", "Você já está na versão mais nova (%s)."
                                        % VERSAO, parent=self)
                return
            if not manual and mapa.ler_config().get("pular_versao") == info.get("versao"):
                return
            if self.grab_current() is not None and not manual:
                # tem dialogo aberto: tenta de novo daqui a pouco
                self.after(20000, lambda: self.verificar_atualizacao(manual=False))
                return
            self.status.config(text="")
            self._oferecer_atualizacao(info, url)

        em_segundo_plano(self, lambda: atualizar.consultar(url, VERSAO), pronto)

    def acao_procurar_atualizacao(self):
        self.verificar_atualizacao(manual=True)

    def _oferecer_atualizacao(self, info, url):
        dialogo = DialogAtualizacao(self, info, url)
        if dialogo.resultado == "pular":
            mapa.gravar_config({"pular_versao": info.get("versao")})
            return
        if dialogo.resultado != "atualizar" or not dialogo.arquivo:
            return
        if not atualizar.pode_se_trocar():
            messagebox.showinfo("Atualização", "Versão nova baixada em:\n%s\n\nComo este programa "
                                "roda pelo código-fonte, troque o arquivo à mão." % dialogo.arquivo,
                                parent=self)
            return
        if not self._confirmar_descarte("Atualizar"):
            return
        try:
            destino = atualizar.trocar_e_reabrir(dialogo.arquivo)
        except OSError as erro:
            messagebox.showerror("Atualização", "Não consegui trocar o programa:\n%s" % erro,
                                 parent=self)
            return
        mapa.gravar_config({"pular_versao": None, "atualizado_de": VERSAO})
        if not self.alteracoes_pendentes or self._descartou:     # B1.9
            apagar_autosave()
        liberar_instancia()
        self.status.config(text="Atualizando para %s: o programa vai reabrir sozinho..."
                           % os.path.basename(destino))
        self.update_idletasks()
        self.after(300, self.destroy)

    # comandos mostrados quando a paleta abre sem nada digitado
    PALETA_INICIAL = ("Novo equipamento", "Rastrear caminho da fibra",
                      "Pendências e capacidade", "Salvar", "Início (cidades e diagramas)",
                      "Exportar diagrama", "Relatório PDF completo", "Organizar layout")

    def _itens_menu(self):
        c = {nome: (ic, nome, atalho, fn) for ic, nome, atalho, fn, _ in self._comandos()}
        grupo = lambda *nomes: [c[n] for n in nomes]
        return (grupo("Início (cidades e diagramas)") + [None]
                + grupo("Novo diagrama", "Salvar", "Salvar como cópia",
                        "Importar diagrama de arquivo") + [None]
                + grupo("Exportar diagrama", "Relatório PDF completo",
                        "Planilha para o Excel (CSV)") + [None]
                + grupo("Localização do diagrama (mapa)", "Abrir no Google Maps",
                        "Abrir no Google Earth") + [None]
                + grupo("Criar vários equipamentos", "Pendências e capacidade") + [None]
                + grupo("Configurações") + [None]
                + grupo("Como usar", "Autoteste", "Sair do WaspFiber"))

    # ---------------- aparencia ----------------
    def _aplicar_estilo(self):
        """Veste a janela inteira com o tema ativo: cores, tipografia e
        bordas. O tkinter so deixa customizar a fundo com o tema 'clam'."""
        t = TEMA
        self.configure(bg=t["ui_fundo"])
        try:
            import tkinter.font as tkfont
            familia = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
            disponiveis = set(tkfont.families(self))
            if familia not in disponiveis:
                familia = "TkDefaultFont"
            for nome, tamanho in (("TkDefaultFont", 9), ("TkTextFont", 9),
                                  ("TkMenuFont", 9), ("TkHeadingFont", 9)):
                try:
                    fonte = tkfont.nametofont(nome)
                    if familia != "TkDefaultFont":
                        fonte.configure(family=familia, size=tamanho)
                except tk.TclError:
                    pass
            self.fonte_ui = familia if familia != "TkDefaultFont" else "TkDefaultFont"
            self.fonte_titulo = ("Segoe UI Semibold" if "Segoe UI Semibold" in disponiveis
                                 else self.fonte_ui)
        except Exception:
            self.fonte_ui = "TkDefaultFont"
            self.fonte_titulo = "TkDefaultFont"
        self.fonte_acao = tkfont.Font(self, name="WaspAction", family=self.fonte_titulo, size=10,
                                      exists="WaspAction" in tkfont.names(self))

        estilo = ttk.Style(self)
        try:
            estilo.theme_use("clam")
        except tk.TclError:
            pass
        estilo.configure(".", background=t["ui_fundo"], foreground=t["ui_texto"],
                         fieldbackground=t["ui_campo"], bordercolor=t["ui_borda"],
                         lightcolor=t["ui_borda"], darkcolor=t["ui_borda"],
                         focuscolor=t["ui_acento"], borderwidth=0)
        estilo.configure("TFrame", background=t["ui_fundo"])
        estilo.configure("Painel.TFrame", background=t["ui_painel"])
        estilo.configure("TLabel", background=t["ui_fundo"], foreground=t["ui_texto"])
        estilo.configure("Fraco.TLabel", foreground=t["ui_texto_fraco"])
        estilo.configure("Secao.TLabel", foreground=t["ui_texto_fraco"],
                         font=(self.fonte_ui, 8))
        estilo.configure("Titulo.TLabel", foreground=t["ui_texto"],
                         font=(self.fonte_ui, 11, "bold"))
        estilo.configure("Status.TLabel", background=t["ui_painel"],
                         foreground=t["ui_texto_fraco"])

        estilo.configure("TButton", background=t["ui_painel"], foreground=t["ui_texto"],
                         borderwidth=0, focusthickness=0, padding=(9, 7),
                         relief="flat", anchor="center")
        estilo.map("TButton",
                   background=[("pressed", t["ui_acento"]), ("active", t["ui_hover"])],
                   foreground=[("pressed", t["ui_acento_texto"])])
        estilo.configure("Acento.TButton", background=t["ui_acento"],
                         foreground=t["ui_acento_texto"], font="WaspAction")
        estilo.map("Acento.TButton", background=[("active", t.get("ui_acento_hover", t["ui_acento"]))])
        estilo.configure("Discreto.TButton", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], padding=(2, 5),
                         font=(self.fonte_ui, 8))
        estilo.map("Discreto.TButton", background=[("active", t["ui_hover"])],
                   foreground=[("active", t["ui_texto"])])

        estilo.configure("Treeview", background=t["ui_painel"],
                         fieldbackground=t["ui_painel"], foreground=t["ui_texto"],
                         borderwidth=0, rowheight=ppx(26))
        estilo.map("Treeview", background=[("selected", t["ui_acento"])],
                   foreground=[("selected", t["ui_acento_texto"])])
        estilo.configure("Treeview.Heading", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], borderwidth=0,
                         relief="flat", padding=(6, 4))
        estilo.map("Treeview.Heading", background=[("active", t["ui_hover"])])
        estilo.configure("Lateral.Treeview", background=t["ui_fundo"],
                         fieldbackground=t["ui_fundo"], foreground=t["ui_texto"],
                         borderwidth=0, rowheight=ppx(25), indent=14)
        estilo.map("Lateral.Treeview", background=[("selected", t["ui_hover"])],
                   foreground=[("selected", t["ui_acento"])])
        estilo.layout("Lateral.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        for classe in ("TEntry", "TCombobox", "TSpinbox"):
            estilo.configure(classe, fieldbackground=t["ui_campo"],
                             background=t["ui_campo"], foreground=t["ui_texto"],
                             bordercolor=t["ui_contorno"], arrowcolor=t["ui_texto_fraco"],
                             insertcolor=t["ui_texto"], padding=(7, 5))
            estilo.map(classe, bordercolor=[("focus", t["ui_acento"])])
            estilo.configure("Acesso." + classe, padding=(10, 8))
        estilo.map("TCombobox", fieldbackground=[("readonly", t["ui_campo"])],
                   foreground=[("readonly", t["ui_texto"])])
        self.option_add("*Toplevel.background", t["ui_fundo"])
        self.option_add("*Frame.background", t["ui_fundo"])
        self.option_add("*TCombobox*Listbox.background", t["ui_painel"])
        self.option_add("*TCombobox*Listbox.foreground", t["ui_texto"])
        self.option_add("*TCombobox*Listbox.selectBackground", t["ui_acento"])
        self.option_add("*TCombobox*Listbox.selectForeground", t["ui_acento_texto"])

        estilo.configure("TScrollbar", background=t["ui_borda"], troughcolor=t["ui_fundo"],
                         bordercolor=t["ui_fundo"], arrowcolor=t["ui_texto_fraco"],
                         width=10)
        estilo.map("TScrollbar", background=[("active", t["ui_texto_fraco"])])
        # barras de rolagem finas, sem as setinhas
        for orient, eixo in (("Vertical", "ns"), ("Horizontal", "we")):
            estilo.layout("%s.TScrollbar" % orient, [
                ("%s.Scrollbar.trough" % orient, {"sticky": eixo, "children": [
                    ("%s.Scrollbar.thumb" % orient, {"expand": "1", "sticky": "nswe"})]})])
        estilo.configure("TScrollbar", arrowsize=8, gripcount=0)
        estilo.configure("TSeparator", background=t["ui_borda"])
        estilo.configure("TLabelframe", background=t["ui_fundo"],
                         bordercolor=t["ui_borda"], foreground=t["ui_texto_fraco"])
        estilo.configure("TLabelframe.Label", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"])
        estilo.configure("TNotebook", background=t["ui_fundo"], borderwidth=0)
        estilo.configure("TNotebook.Tab", background=t["ui_fundo"],
                         foreground=t["ui_texto_fraco"], padding=(14, 7), borderwidth=0)
        estilo.map("TNotebook.Tab", background=[("selected", t["ui_painel"])],
                   foreground=[("selected", t["ui_texto"])])
        # B0.54: bolinha escura com borda fina (o clam desenha branca por padrao)
        borda_ind = t.get("ui_trilho", t["ui_borda"])
        for classe in ("TRadiobutton", "TCheckbutton"):
            estilo.configure(classe, background=t["ui_fundo"], foreground=t["ui_texto"],
                             indicatorcolor=t["ui_campo"], indicatorbackground=t["ui_campo"],
                             indicatorforeground=t["ui_acento"],
                             upperbordercolor=borda_ind, lowerbordercolor=borda_ind)
            estilo.map(classe, indicatorcolor=[("selected", t["ui_acento"])],
                       indicatorbackground=[("pressed", t["ui_hover"]), ("", t["ui_campo"])],
                       background=[("active", t["ui_fundo"])])

        # widgets classicos (listbox, text, menu) nao usam ttk
        self.option_add("*Listbox.background", t["ui_painel"])
        self.option_add("*Listbox.foreground", t["ui_texto"])
        self.option_add("*Listbox.selectBackground", t["ui_acento"])
        self.option_add("*Listbox.selectForeground", t["ui_acento_texto"])
        self.option_add("*Listbox.highlightThickness", 0)
        self.option_add("*Listbox.borderWidth", 0)
        self.option_add("*Text.background", t["ui_campo"])
        self.option_add("*Text.foreground", t["ui_texto"])
        self.option_add("*Text.insertBackground", t["ui_texto"])
        self.option_add("*Text.highlightThickness", 0)
        self.option_add("*Menu.background", t["ui_painel"])
        self.option_add("*Menu.foreground", t["ui_texto"])
        self.option_add("*Menu.activeBackground", t["ui_acento"])
        self.option_add("*Menu.activeForeground", t["ui_acento_texto"])
        self.option_add("*Menu.borderWidth", 0)
        self.option_add("*Menu.relief", "flat")
        self.option_add("*Toplevel.background", t["ui_fundo"])
        # widgets classicos que nao vem do ttk: o corpo dos dialogos (Frame),
        # e os campos/botoes da caixinha de pergunta (askstring)
        self.option_add("*Frame.background", t["ui_fundo"])
        self.option_add("*Label.background", t["ui_fundo"])
        self.option_add("*Label.foreground", t["ui_texto"])
        self.option_add("*Entry.background", t["ui_campo"])
        self.option_add("*Entry.foreground", t["ui_texto"])
        self.option_add("*Entry.insertBackground", t["ui_texto"])
        self.option_add("*Entry.selectBackground", t["ui_acento"])
        self.option_add("*Entry.selectForeground", t["ui_acento_texto"])
        self.option_add("*Entry.relief", "flat")
        self.option_add("*Entry.highlightThickness", 1)
        self.option_add("*Entry.highlightBackground", t["ui_borda"])
        self.option_add("*Entry.highlightColor", t["ui_acento"])
        self.option_add("*Button.background", t["ui_painel"])
        self.option_add("*Button.foreground", t["ui_texto"])
        self.option_add("*Button.activeBackground", t["ui_hover"])
        self.option_add("*Button.activeForeground", t["ui_texto"])
        self.option_add("*Button.relief", "flat")
        self.option_add("*Button.borderWidth", 0)
        self.option_add("*Button.highlightThickness", 0)
        self.option_add("*Button.padX", 14)
        self.option_add("*Button.padY", 4)

    def _secao(self, pai, texto):
        """Titulo de secao: maiusculas pequenas e discretas, com uma regua."""
        quadro = ttk.Frame(pai)
        quadro.pack(fill="x", pady=(14, 6))
        ttk.Label(quadro, text=espacado(texto.upper()),
                  style="Secao.TLabel").pack(anchor="w")
        ttk.Separator(quadro, orient="horizontal").pack(fill="x", pady=(5, 0))
        return quadro

    def _montar_layout(self):
        """Layout 'minimo + Ctrl+K' (B0.24): barra fina no topo com o campo de
        comando, equipamentos em cartoes na lateral e o diagrama ocupando o
        resto, com os controles de zoom flutuando no canto."""
        t = TEMA
        BotaoIcone = nix_ui.BotaoIcone
        self._sel_eq_id = None
        self.cartoes = {}
        self.paleta = None

        # ----- rodape -----
        rodape = tk.Frame(self, bg=t["ui_painel"])
        rodape.pack(fill="x", side="bottom")
        tk.Frame(rodape, bg=t["ui_borda"], height=1).pack(fill="x")
        self.status = ttk.Label(rodape, text="Pronto", style="Status.TLabel")
        self.status.pack(side="left", padx=14, pady=6)
        self.status_direita = ttk.Label(rodape, text="Ctrl+K  Comandos     F1  Ajuda",
                                        style="Status.TLabel")
        self.status_direita.pack(side="right", padx=14, pady=6)

        # ----- barra do topo -----
        barra = tk.Frame(self, bg=t["ui_fundo"])
        barra.pack(fill="x", padx=14, pady=7)
        tk.Frame(self, bg=t["ui_borda"], height=1).pack(fill="x")
        BotaoIcone(barra, t, "house", dica="Início: cidades e diagramas",
                   comando=self.mostrar_inicio).pack(side="left", padx=(0, 8))
        marca = tk.Label(barra, image=nix_ui.logo_cabecalho(40), bg=t["ui_fundo"])
        marca.pack(side="left")
        nix_ui.Tooltip(marca, "%s %s" % (APP_NOME, VERSAO), t)
        self.lbl_arquivo = tk.Label(barra, text="", bg=t["ui_fundo"], fg=t["ui_texto"], justify="left",
                                    font=(self.fonte_titulo, 10))
        self.lbl_arquivo.pack(side="left", padx=(10, 0))
        # Reserve espaço para o menu, o estado de envio e os controles à direita.
        barra.bind("<Configure>", lambda e: self.lbl_arquivo.configure(
            wraplength=max(ppx(180), e.width - ppx(740))))
        self.lbl_alterado = tk.Label(barra, text="", bg=t["ui_fundo"], fg=t["ui_acento"],
                                     font=(self.fonte_ui, 10))
        self.lbl_alterado.pack(side="left", padx=(4, 0))
        nix_ui.Tooltip(self.lbl_alterado, "Alterações não salvas (Ctrl+S)", t)
        # B0.34: onde fica este diagrama (POP / caixa de emenda / CTO)
        self.botao_local = BotaoIcone(barra, t, "map-pin", texto="Definir localização",
                                      comando=self.acao_local, variante="normal")
        self.botao_local.pack(side="left", padx=(14, 0))
        self.dica_local = nix_ui.Tooltip(self.botao_local, "Localização do diagrama no mapa", t)

        self.botao_menu = BotaoIcone(barra, t, "ellipsis", dica="Menu")
        self.botao_menu.pack(side="right")
        BotaoIcone(barra, t, "save", texto="Salvar", variante="acento", dica="Salvar (Ctrl+S)",
                   comando=self.acao_salvar).pack(side="right", padx=(10, 8))
        self.menu_principal = nix_ui.MenuSuspenso(self.botao_menu, t, self._itens_menu(),
                                                  alinhar="direita")
        self.botao_menu.comando = self.menu_principal.abrir
        BotaoIcone(barra, t, "redo-2", dica="Refazer  (Ctrl+Y)",
                   comando=self.acao_refazer).pack(side="right")
        BotaoIcone(barra, t, "undo-2", dica="Desfazer  (Ctrl+Z)",
                   comando=self.acao_desfazer).pack(side="right")

        # campo de comando no meio: clicar (ou Ctrl+K) abre a paleta
        self.campo_comando = tk.Frame(barra, bg=t["ui_painel"], cursor="xterm",
                                      highlightthickness=1, highlightbackground=t["ui_borda"])
        self.campo_comando.pack(side="left", expand=True, padx=16)
        partes = (tk.Label(self.campo_comando, image=nix_ui.icone("search", "fraco"),
                           bg=t["ui_painel"]),
                  tk.Label(self.campo_comando, text="Buscar comandos",
                           bg=t["ui_painel"], fg=t["ui_texto_fraco"], width=18, anchor="w",
                           font=(self.fonte_ui, 9)),
                  tk.Label(self.campo_comando, text="Ctrl+K", bg=t["ui_borda"],
                           fg=t["ui_texto_fraco"], font=(self.fonte_ui, 8), padx=6))
        partes[0].pack(side="left", padx=(10, 6), pady=6)
        partes[1].pack(side="left")
        partes[2].pack(side="left", padx=8)
        for parte in (self.campo_comando,) + partes:
            parte.bind("<ButtonRelease-1>", lambda _e: self.abrir_paleta())

        # ----- barra lateral -----
        lateral = tk.Frame(self, bg=t["ui_fundo"], width=ppx(260))
        lateral.pack(side="left", fill="y")
        lateral.pack_propagate(False)
        topo = tk.Frame(lateral, bg=t["ui_fundo"])
        topo.pack(fill="x", padx=(16, 8), pady=(12, 10))
        self.lbl_qtd_eq = tk.Label(topo, text="Equipamentos", bg=t["ui_fundo"],
                                   fg=t["ui_texto"], font=(self.fonte_titulo, 11))
        self.lbl_qtd_eq.pack(side="left")
        BotaoIcone(topo, t, "plus", dica="Novo equipamento", variante="suave",
                   comando=self.acao_novo_equipamento).pack(side="right")
        BotaoIcone(topo, t, "layers", dica="Criar vários",
                   comando=self.acao_criar_lote).pack(side="right")

        # detalhe do equipamento selecionado (some quando nao ha selecao)
        self.painel_detalhe = tk.Frame(lateral, bg=t["ui_fundo"], height=ppx(340))
        self.painel_detalhe.pack_propagate(False)
        self._montar_detalhe(self.painel_detalhe)

        def _dividir_lateral(evento):
            # B0.55: o detalhe ocupa no maximo ~48% da lateral, pra lista de
            # equipamentos nao ficar espremida em telas baixas
            altura = max(ppx(200), min(ppx(340), int(evento.height * 0.48)))
            if int(self.painel_detalhe.cget("height")) != altura:
                self.painel_detalhe.configure(height=altura)
        lateral.bind("<Configure>", _dividir_lateral, add="+")

        # lista de cartoes com rolagem
        quadro_lista = tk.Frame(lateral, bg=t["ui_fundo"])
        quadro_lista.pack(fill="both", expand=True)
        self._quadro_lista = quadro_lista
        barra_lista = ttk.Scrollbar(quadro_lista, orient="vertical")
        self.tela_cartoes = tk.Canvas(quadro_lista, bg=t["ui_fundo"], highlightthickness=0,
                                      bd=0, yscrollcommand=nix_ui.rolagem_automatica(barra_lista))
        barra_lista.configure(command=self.tela_cartoes.yview)
        self.tela_cartoes.pack(side="left", fill="both", expand=True)
        self.quadro_cartoes = tk.Frame(self.tela_cartoes, bg=t["ui_fundo"])
        janela_id = self.tela_cartoes.create_window(0, 0, window=self.quadro_cartoes,
                                                    anchor="nw")
        self.quadro_cartoes.bind("<Configure>", lambda _e: self.tela_cartoes.configure(
            scrollregion=self.tela_cartoes.bbox("all")))
        self.tela_cartoes.bind("<Configure>", lambda e: self.tela_cartoes.itemconfigure(
            janela_id, width=e.width))
        for alvo in (self.tela_cartoes, self.quadro_cartoes):
            alvo.bind("<MouseWheel>", self._rolar_cartoes)
            alvo.bind("<Button-4>", self._rolar_cartoes)
            alvo.bind("<Button-5>", self._rolar_cartoes)
        self.vazio = tk.Frame(self.quadro_cartoes, bg=t["ui_fundo"])
        BotaoIcone(self.vazio, t, "plus", texto="Novo equipamento", variante="acento",
                   comando=self.acao_novo_equipamento).pack(anchor="w", pady=2)

        tk.Frame(self, bg=t["ui_borda"], width=1).pack(side="left", fill="y")

        # ----- diagrama -----
        direita = tk.Frame(self, bg=t["fundo"])
        direita.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(direita, bg=TEMA["fundo"], highlightthickness=0, borderwidth=0,
                                closeenough=4.0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._fundo_press)
        self.canvas.bind("<B1-Motion>", self._fundo_motion)
        self.canvas.bind("<ButtonRelease-1>", self._fundo_release)
        self.canvas.bind("<Configure>", lambda _e: self.rede.equipamentos or
                         self._desenhar_canvas())        # rede vazia: recentraliza o convite
        self.canvas.bind("<MouseWheel>", self._roda)              # Windows/Mac
        self.canvas.bind("<Button-4>", lambda e: self.aplicar_zoom(1.2, (e.x, e.y)))   # Linux
        self.canvas.bind("<Button-5>", lambda e: self.aplicar_zoom(1 / 1.2, (e.x, e.y)))

        # dica flutuante no alto do diagrama (aparece so quando ha porta escolhida)
        self.lbl_dica = tk.Label(direita, text="", bg=t["ui_painel"], fg=t["ui_texto"],
                                 padx=14, pady=7, font=(self.fonte_ui, 9))

        # controles flutuando no canto do diagrama
        flutuante = tk.Frame(direita, bg=t["ui_painel"], highlightthickness=1,
                              highlightbackground=t["ui_borda"], highlightcolor=t["ui_borda"], padx=4, pady=3)
        flutuante.place(relx=1.0, rely=1.0, x=-18, y=-18, anchor="se")
        BotaoIcone(flutuante, t, "zoom-out", dica="Afastar", variante="normal",
                   comando=lambda: self.aplicar_zoom(1 / 1.2)).pack(side="left")
        self.lbl_zoom = tk.Label(flutuante, text="100%", bg=t["ui_painel"],
                                 fg=t["ui_texto_fraco"], width=5, font=(self.fonte_ui, 8))
        self.lbl_zoom.pack(side="left")
        BotaoIcone(flutuante, t, "zoom-in", dica="Aproximar", variante="normal",
                   comando=lambda: self.aplicar_zoom(1.2)).pack(side="left")
        tk.Frame(flutuante, bg=t["ui_borda"], width=1, height=18).pack(side="left", padx=4)
        BotaoIcone(flutuante, t, "maximize-2", dica="Centralizar", variante="normal",
                   comando=lambda: self.atualizar_tudo(centralizar=True)).pack(side="left")
        self.botao_potencia = BotaoIcone(flutuante, t, "activity", variante="acento",
                                         dica="Mostrar / ocultar a potência (dBm)  (P)",
                                         comando=self.acao_alternar_potencia)
        self.botao_potencia.pack(side="left")
        BotaoIcone(flutuante, t, "layout-grid", dica="Organizar layout", variante="normal",
                   comando=self.acao_organizar).pack(side="left")

        # B0.56: legenda fixa no canto (legivel em qualquer zoom)
        self.painel_legenda = tk.Frame(direita, bg=t["ui_painel"], padx=10, pady=8,
                                       highlightthickness=1, highlightbackground=t["ui_borda"],
                                       highlightcolor=t["ui_borda"])
        self._legenda_atual = None

        self.menu_contexto = nix_ui.MenuSuspenso(self.canvas, t, [])
        # Esc fecha o que estiver aberto; clique fora fecha a paleta
        self.bind_all("<ButtonPress-1>", self._clique_fora_da_paleta, add="+")

    def _atualizar_legenda(self, potencias):
        """Painel no canto de baixo do diagrama: polimento e, com potencia
        informada, as faixas de sinal. So refaz quando muda."""
        t = TEMA
        com_sinal = bool(potencias and potencias.get("fontes"))
        chave = (bool(self.rede.equipamentos), com_sinal)
        if chave == self._legenda_atual:
            return
        self._legenda_atual = chave
        painel = self.painel_legenda
        for filho in painel.winfo_children():
            filho.destroy()
        if not self.rede.equipamentos:
            painel.place_forget()
            return
        linhas = [("POLIMENTO", [("APC", t["apc"]), ("UPC", t["upc"])])]
        if com_sinal:
            linhas.insert(0, ("SINAL", [("OK", t["uso"]), ("< -25 dBm", t["ui_aviso"]),
                                        ("< -28 dBm", t["ui_erro"])]))
        for i, (titulo, itens) in enumerate(linhas):
            tk.Label(painel, text=titulo.capitalize(), bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                     font=(self.fonte_titulo, 9), anchor="w").grid(row=i, column=0, sticky="w",
                                                               pady=(0 if i == 0 else 4, 0))
            linha = tk.Frame(painel, bg=t["ui_painel"])
            linha.grid(row=i, column=1, sticky="w", padx=(6, 0), pady=(0 if i == 0 else 4, 0))
            for texto, cor in itens:
                tk.Frame(linha, bg=cor, width=ppx(9), height=ppx(9)).pack(side="left", padx=(6, 4))
                tk.Label(linha, text=texto, bg=t["ui_painel"], fg=t["ui_texto"],
                         font=(self.fonte_ui, 8)).pack(side="left")
        painel.place(relx=0.0, rely=1.0, x=18, y=-18, anchor="sw")

    def _montar_detalhe(self, pai):
        t = TEMA
        BotaoIcone = nix_ui.BotaoIcone
        tk.Frame(pai, bg=t["ui_borda"], height=1).pack(fill="x")
        cab = tk.Frame(pai, bg=t["ui_fundo"])
        cab.pack(fill="x", padx=(12, 8), pady=(10, 2))
        self.det_icone = tk.Label(cab, bg=t["ui_fundo"])
        self.det_icone.pack(side="left")
        self.det_nome = tk.Label(cab, text="", bg=t["ui_fundo"], fg=t["ui_texto"],
                                 anchor="w", font=(self.fonte_ui, 10))
        self.det_nome.pack(side="left", padx=(8, 0), fill="x", expand=True)
        acoes = tk.Frame(pai, bg=t["ui_fundo"])
        acoes.pack(fill="x", padx=(8, 8), pady=(0, 4))
        for nome, dica, cmd in (("pencil", "Editar equipamento", self.acao_editar_equipamento),
                                ("copy", "Duplicar  (Ctrl+D)", self.acao_duplicar_equipamento),
                                ("arrow-left-right", "Inverter lado das portas",
                                 self.acao_inverter_lado),
                                ("rotate-cw", "Girar (vertical / horizontal)",
                                 self.acao_girar_dio),
                                ("route", "Rastrear a porta escolhida  (Ctrl+R)",
                                 self.acao_rastrear),
                                ("trash-2", "Excluir equipamento",
                                 self.acao_remover_equipamento)):
            BotaoIcone(acoes, t, nome, dica=dica, comando=cmd).pack(side="left")

        sub = tk.Frame(pai, bg=t["ui_fundo"])
        sub.pack(fill="x", padx=(16, 8), pady=(6, 2))
        self.det_titulo_portas = tk.Label(sub, text=espacado("PORTAS"), bg=t["ui_fundo"],
                                          fg=t["ui_texto_fraco"], font=(self.fonte_ui, 8))
        self.det_titulo_portas.pack(side="left")
        self.det_botoes_modulo = tk.Frame(sub, bg=t["ui_fundo"])
        self.det_botoes_modulo.pack(side="right")
        for nome, dica, cmd in (("trash-2", "Excluir o módulo escolhido", self.acao_remover_modulo),
                                ("pencil", "Editar o módulo escolhido", self.acao_editar_modulo),
                                ("plus", "Novo módulo", self.acao_novo_modulo)):
            BotaoIcone(self.det_botoes_modulo, t, nome, dica=dica,
                       comando=cmd).pack(side="right")

        quadro = tk.Frame(pai, bg=t["ui_fundo"])
        quadro.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 6))
        barra = ttk.Scrollbar(quadro, orient="vertical")
        self.arvore = ttk.Treeview(quadro, columns=("info",), show="tree",
                                   style="Lateral.Treeview", selectmode="browse",
                                   yscrollcommand=nix_ui.rolagem_automatica(barra))
        barra.configure(command=self.arvore.yview)
        self.arvore.column("#0", width=150)
        self.arvore.column("info", width=70, anchor="e")
        self.arvore.pack(side="left", fill="both", expand=True)
        self.arvore.bind("<Double-Button-1>", lambda _: self.acao_abrir_item_arvore())
        self.arvore.bind("<Return>", lambda _: self.acao_abrir_item_arvore())
        self.arvore.tag_configure("livre", foreground=t["ui_texto_fraco"])
        self.arvore.tag_configure("uso", foreground=t["ui_ok"])
        self.arvore.tag_configure("modulo", foreground=t["ui_texto"])

    def _rolar_cartoes(self, evento):
        if getattr(evento, "num", None) == 4 or getattr(evento, "delta", 0) > 0:
            passo = -1
        else:
            passo = 1
        if self.tela_cartoes.yview() != (0.0, 1.0):
            self.tela_cartoes.yview_scroll(passo * 2, "units")
        return "break"

    def _mostrar_dica(self, texto):
        """Balao no alto do diagrama; texto vazio esconde."""
        if texto:
            self.lbl_dica.configure(text=texto)
            self.lbl_dica.place(relx=0.5, y=14, anchor="n")
            self.lbl_dica.lift()
        else:
            self.lbl_dica.place_forget()

    def _tecla_esc(self, _evento=None):
        """Esc fecha, nesta ordem: paleta, menu, porta escolhida, destaque."""
        if not self._evento_na_principal(_evento):
            return                       # Esc de um dialogo e do dialogo
        if self.paleta is not None:
            self.fechar_paleta()
        elif self.menu_principal.aberto():
            self.menu_principal.fechar()
        elif self.menu_contexto.aberto():
            self.menu_contexto.fechar()
        elif self.porta_selecionada is not None:
            self._limpar_selecao()
        elif self.destaque:
            self.acao_limpar_destaque()

    # ---------------- paleta de comandos (Ctrl+K) ----------------
    def abrir_paleta(self, texto=""):
        if getattr(self, "tela_inicio", None) is not None and self.tela_inicio.visivel():
            return
        """Campo unico pra achar qualquer comando OU qualquer coisa na rede
        (equipamento, modulo, cliente, porta). Setas escolhem, Enter executa."""
        if self.paleta is not None:
            self.fechar_paleta()
            return
        self.menu_principal.fechar()
        t = TEMA
        self.paleta = tk.Frame(self, bg=t["ui_borda"])
        corpo = tk.Frame(self.paleta, bg=t["ui_painel"])
        corpo.pack(padx=1, pady=1, fill="both")
        linha = tk.Frame(corpo, bg=t["ui_painel"])
        linha.pack(fill="x", padx=12, pady=10)
        tk.Label(linha, image=nix_ui.icone("search", "texto"),
                 bg=t["ui_painel"]).pack(side="left")
        self.var_paleta = tk.StringVar(value=texto)
        self.e_paleta = tk.Entry(linha, textvariable=self.var_paleta, bg=t["ui_painel"],
                                 fg=t["ui_texto"], insertbackground=t["ui_texto"],
                                 relief="flat", bd=0, highlightthickness=0, width=52,
                                 font=(self.fonte_ui, 11))
        self.e_paleta.pack(side="left", padx=8, fill="x", expand=True)
        tk.Frame(corpo, bg=t["ui_borda"], height=1).pack(fill="x")
        self.lista_paleta = tk.Frame(corpo, bg=t["ui_painel"])
        self.lista_paleta.pack(fill="x", pady=4)
        tk.Label(corpo, text="ENTER executa   ·   setas escolhem   ·   ESC fecha",
                 bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                 font=(self.fonte_ui, 8)).pack(anchor="w", padx=12, pady=(2, 8))

        self.e_paleta.bind("<Down>", lambda _e: self._mover_paleta(1))
        self.e_paleta.bind("<Up>", lambda _e: self._mover_paleta(-1))
        self.e_paleta.bind("<Return>", lambda _e: self._executar_paleta())
        self.e_paleta.bind("<KP_Enter>", lambda _e: self._executar_paleta())
        self.e_paleta.bind("<Escape>", lambda _e: (self.fechar_paleta(), "break")[1])
        self.var_paleta.trace_add("write", lambda *_: self._filtrar_paleta())
        self._filtrar_paleta()

        self.update_idletasks()
        y = self.campo_comando.winfo_rooty() - self.winfo_rooty() - 2
        centro = (self.campo_comando.winfo_rootx() - self.winfo_rootx()
                  + self.campo_comando.winfo_width() // 2)
        meia = self.paleta.winfo_reqwidth() // 2
        centro = max(meia + 6, min(centro, self.winfo_width() - meia - 6))
        self.paleta.place(x=centro, y=max(y, 6), anchor="n")
        self.paleta.lift()
        self.e_paleta.focus_set()
        self.e_paleta.icursor("end")

    def fechar_paleta(self):
        if self.paleta is not None:
            self.paleta.destroy()
            self.paleta = None
            try:
                self.canvas.focus_set()
            except tk.TclError:
                pass

    def _clique_fora_da_paleta(self, evento):
        if self.paleta is None:
            return
        if nix_ui.dentro_de(evento.widget, self.paleta) or \
                nix_ui.dentro_de(evento.widget, self.campo_comando):
            return
        self.fechar_paleta()

    def resultados_paleta(self, texto):
        """Lista (icone, titulo, detalhe/atalho, funcao, secao) pro texto
        digitado. Separada da tela pra poder ser testada."""
        termo = sem_acento(texto).strip()
        comandos = self._comandos()
        if not termo:
            por_nome = {c[1]: c for c in comandos}
            return [(por_nome[n][0], n, por_nome[n][2], por_nome[n][3], "SUGESTÕES")
                    for n in self.PALETA_INICIAL if n in por_nome]
        palavras = termo.split()
        no_titulo, nas_extras = [], []
        for ic, nome, atalho, funcao, extras in comandos:
            titulo = sem_acento(nome)
            tudo = titulo + " " + sem_acento(extras)
            if all(p in titulo for p in palavras):
                no_titulo.append((ic, nome, atalho, funcao, "COMANDOS"))
            elif all(p in tudo for p in palavras):
                nas_extras.append((ic, nome, atalho, funcao, "COMANDOS"))
        saida = no_titulo[:6]

        icones = {"modulo": "box", "fusao": "cable", "porta": "activity"}
        achados = buscar(self.rede, texto, limite=40)
        primeira_porta = None
        for achado in achados[:8]:
            if achado["tipo"] == "equipamento":
                eq = self.rede.equipamentos.get(achado["eq_id"])
                ic = nix_ui.ICONE_POR_TIPO.get(eq.tipo if eq else "", "box")
            else:
                ic = icones.get(achado["tipo"], "box")
            detalhe = achado["detalhe"]
            if len(detalhe) > 46:
                detalhe = detalhe[:45] + "\u2026"
            saida.append((ic, achado["titulo"], detalhe,
                          lambda a=achado: self.ir_para(a), "NA REDE"))
            if primeira_porta is None and achado.get("chave") and achado["tipo"] in ("porta", "fusao"):
                primeira_porta = achado
        if primeira_porta is not None:
            chave = primeira_porta["chave"]
            saida.append(("route", "Rastrear a partir de %s" % self.rede.nome_porta(*chave),
                          "", lambda c=chave: self._rastrear_chave(c), "NA REDE"))
        # comandos achados so pelas palavras extras vem depois da rede
        return saida + nas_extras[:max(0, 6 - len(no_titulo))]

    def _filtrar_paleta(self):
        if self.paleta is None:
            return
        t = TEMA
        for filho in self.lista_paleta.winfo_children():
            filho.destroy()
        self._itens_paleta = self.resultados_paleta(self.var_paleta.get())
        self._linhas_paleta = []
        self._indice_paleta = 0
        if not self._itens_paleta:
            tk.Label(self.lista_paleta, text="Nada encontrado.", bg=t["ui_painel"],
                     fg=t["ui_texto_fraco"], font=(self.fonte_ui, 9)).pack(
                anchor="w", padx=14, pady=10)
            return
        secao_atual = None
        for i, (ic, titulo, detalhe, _fn, secao) in enumerate(self._itens_paleta):
            if secao != secao_atual:
                secao_atual = secao
                tk.Label(self.lista_paleta, text=espacado(secao), bg=t["ui_painel"],
                         fg=t["ui_texto_fraco"], font=(self.fonte_ui, 7)).pack(
                    anchor="w", padx=14, pady=(6, 2))
            linha = tk.Frame(self.lista_paleta, bg=t["ui_painel"], cursor="hand2")
            linha.pack(fill="x", padx=4)
            img = tk.Label(linha, image=nix_ui.icone(ic, "fraco"), bg=t["ui_painel"])
            img.pack(side="left", padx=(10, 10), pady=6)
            rot = tk.Label(linha, text=titulo, bg=t["ui_painel"], fg=t["ui_texto"],
                           anchor="w", font=(self.fonte_ui, 9))
            rot.pack(side="left")
            det = tk.Label(linha, text=detalhe, bg=t["ui_painel"], fg=t["ui_texto_fraco"],
                           anchor="e", font=(self.fonte_ui, 8))
            det.pack(side="right", padx=12)
            self._linhas_paleta.append((linha, img, rot, det, ic))
            for parte in (linha, img, rot, det):
                parte.bind("<Enter>", lambda _e, k=i: self._marcar_paleta(k))
                parte.bind("<ButtonRelease-1>", lambda _e, k=i: self._executar_paleta(k))
        self._marcar_paleta(0)

    def _marcar_paleta(self, indice):
        t = TEMA
        if not self._linhas_paleta:
            return
        self._indice_paleta = indice % len(self._linhas_paleta)
        for i, (linha, img, rot, det, ic) in enumerate(self._linhas_paleta):
            ativo = i == self._indice_paleta
            fundo = t["ui_hover"] if ativo else t["ui_painel"]
            for parte in (linha, img, rot, det):
                parte.configure(bg=fundo)
            img.configure(image=nix_ui.icone(ic, "texto" if ativo else "fraco"))

    def _mover_paleta(self, passo):
        self._marcar_paleta(self._indice_paleta + passo)
        return "break"

    def _executar_paleta(self, indice=None):
        if not self._itens_paleta:
            return "break"
        if indice is None:
            indice = self._indice_paleta
        funcao = self._itens_paleta[indice][3]
        self.fechar_paleta()
        self.after(10, funcao)          # depois de fechar: pode abrir um dialogo
        return "break"

    # ---------------- desenho ----------------
    def _potencias(self):
        """Potencia calculada pra camada do diagrama (None se desligada ou
        se nenhuma porta de OLT tem potencia informada)."""
        if not self.mostrar_potencia:
            return None
        calc = calcular_potencias(self._rede_para_sinal())
        if not calc["fontes"]:
            return None
        # B0.48: o que veio de outro local (pelo cabo) nao e desenhado aqui
        return {"portas": {k: v for k, v in calc["portas"].items() if "::" not in k[0]},
                "fusoes": {k: v for k, v in calc["fusoes"].items() if "::" not in k},
                "fontes": calc["fontes"]}

    def atualizar_tudo(self, centralizar=False):
        pot = self._potencias()
        self.cena = montar_cena(self.rede, self.porta_selecionada,
                                destaque=self.destaque, selecao_lote=self.selecao_lote,
                                potencias=pot, legenda_no_desenho=False)   # B1.12: cabecalho de volta
        self._desenhar_canvas()
        self._atualizar_legenda(pot)
        if centralizar:
            self._ajustar_zoom_para_caber()
        self._atualizar_listas()
        titulo = APP_NOME
        if self._nome_documento():
            titulo += " - " + self._nome_documento()
        if self.alteracoes_pendentes:
            titulo += "  *(não salvo)"
        self.title(titulo)

    def _desenhar_grade(self, e, passo=20.0):
        c, t = self.canvas, TEMA
        if passo * e < 5:
            return
        larg = max(self.cena.largura * e, c.winfo_width()) + passo * e
        alt = max(self.cena.altura * e, c.winfo_height()) + passo * e
        for eixo, total in (("x", larg), ("y", alt)):
            base = self.cena.minx if eixo == "x" else self.cena.miny
            k = int(base // passo) + 1
            while True:
                p = (k * passo - base) * e
                if p > total:
                    break
                cor = t["grade_forte"] if k % 5 == 0 else t["grade"]
                if eixo == "x":
                    c.create_line(p, 0, p, alt, fill=cor, width=1, tags=("grade",))
                else:
                    c.create_line(0, p, larg, p, fill=cor, width=1, tags=("grade",))
                k += 1

    def _desenhar_canvas(self):
        c = self.canvas
        c.configure(bg=TEMA["fundo"])
        c.delete("all")
        if not self.rede.equipamentos:
            self._desenhar_vazio()
            return
        e = self.escala
        dx, dy = -self.cena.minx, -self.cena.miny

        def px(x, y):
            return ((x + dx) * e, (y + dy) * e)

        import tkinter.font as tkfont
        familia = getattr(self, "fonte_ui", "Helvetica")
        fontes = {}

        def fonte_de(tam_cena, negrito):
            # B0.55: tamanho negativo = pixels; o desenho e em pixels, entao o
            # texto acompanha as caixas em qualquer escala do Windows
            tam = max(int(round(tam_cena * e * 96.0 / 72.0)), 8)
            chave = (tam, bool(negrito))
            if chave not in fontes:
                fontes[chave] = tkfont.Font(self, family=familia, size=-tam,
                                            weight="bold" if negrito else "normal")
            return fontes[chave]

        def medir(s, tam_cena, negrito):
            f = fonte_de(tam_cena, negrito)
            return f.measure(s) / e, f.metrics("linespace") / e

        # B0.59: a grade da prancheta cobre a tela toda (nao so a area do
        # desenho) e anda junto com o diagrama; o fundo e a cor do canvas
        com_grade = bool(TEMA.get("grade"))
        if com_grade:
            self._desenhar_grade(e)
        for it in expandir_itens(self.cena.itens, medir):
            tags = it["tags"]
            if com_grade and ("grade" in tags or "fundo" in tags):
                continue
            if it["t"] == "ret":
                x0, y0 = px(it["x"], it["y"])
                x1, y1 = px(it["x"] + it["w"], it["y"] + it["h"])
                c.create_rectangle(x0, y0, x1, y1, fill=it["fill"] or "",
                                   outline=it["outline"] or "",
                                   width=max(it["lw"] * e, 1.0), tags=tags)
            elif it["t"] == "linha":
                pts = [v for p in it["pts"] for v in px(*p)]
                kw = {}
                if it["dash"]:
                    kw["dash"] = tuple(max(int(d * e), 1) for d in it["dash"])
                c.create_line(*pts, fill=it["cor"], width=max(it["lw"] * e, 1.0),
                              tags=tags, **kw)
            elif it["t"] == "texto":
                if it["tam"] * e < 3.2:
                    continue   # zoom muito pequeno: nem desenha o texto
                x, y = px(it["x"], it["y"])
                s = it["s"]
                if it.get("caber"):
                    f = fonte_de(it["tam"], it["bold"])
                    limite = it["caber"] * e
                    if f.measure(s) > limite:
                        while len(s) > 2 and f.measure(s + "\u2026") > limite:
                            s = s[:-1]
                        s = s.rstrip(" ·") + "\u2026"
                c.create_text(x, y, text=s, font=fonte_de(it["tam"], it["bold"]),
                              fill=it["cor"],
                              anchor={"w": "w", "e": "e", "center": "center"}[it["anc"]],
                              tags=tags)
            elif it["t"] == "oval":
                x, y = px(it["x"], it["y"])
                r = it["r"] * e
                c.create_oval(x - r, y - r, x + r, y + r, outline=it["cor"],
                              width=max(it["lw"] * e, 1.0), tags=tags)

        c.configure(scrollregion=(0, 0, self.cena.largura * e, self.cena.altura * e))
        if hasattr(self, "lbl_zoom"):
            self.lbl_zoom.configure(text="%d%%" % round(e * 100))
        # cliques nas portas e arraste pelos titulos
        for chave in self.cena.portas:
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            c.tag_bind(tag, "<ButtonPress-1>",
                       lambda ev, k=chave: self._clique_porta(k))
            c.tag_bind(tag, "<Shift-ButtonPress-1>",
                       lambda ev, k=chave: self._clique_porta_shift(k))
        # passar o mouse numa fibra (ou numa porta ligada) acende o caminho
        # e marca as duas portas: da pra ver na hora onde ela chega
        for f in self.rede.fusoes.values():
            tag = "fusao:%s" % f.id
            c.tag_bind(tag, "<Enter>", lambda ev, fid=f.id: self._acender_fusoes([fid]))
            c.tag_bind(tag, "<Leave>", lambda ev: self._apagar_fusoes())
        for chave in self.cena.portas:
            fusoes = self.rede.fusoes_na_porta(*chave)
            if not fusoes:
                continue
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            ids = [f.id for f in fusoes]
            c.tag_bind(tag, "<Enter>", lambda ev, i=ids: self._acender_fusoes(i))
            c.tag_bind(tag, "<Leave>", lambda ev: self._apagar_fusoes())
        # arrastar: pega o equipamento por qualquer parte (menos pelas portas,
        # que continuam sendo clique pra fundir)
        for chave in self.cena.portas:
            tag = "porta:%s|%s|%d" % (chave[0], chave[1] or "", chave[2])
            c.tag_bind(tag, "<Button-3>", lambda ev, k=chave: self._menu_porta(ev, k))
        for eq_id in self.cena.titulos:
            c.tag_bind("eq:%s" % eq_id, "<Button-3>",
                       lambda ev, i=eq_id: self._menu_equipamento(ev, i))
        for eq_id in self.cena.titulos:
            tag = "eq:%s" % eq_id
            # so o "pegar" fica no item; mover e soltar ficam no canvas (o
            # item embaixo do mouse e redesenhado no meio do arraste - preso
            # a ele, o Tk parava de mandar os movimentos)
            c.tag_bind(tag, "<ButtonPress-1>", lambda ev, i=eq_id: self._titulo_press(ev, i))
            c.tag_bind(tag, "<Enter>", lambda ev: self._cursor_canvas())
            c.tag_bind(tag, "<Leave>", lambda ev: self._cursor_canvas())

    def _desenhar_vazio(self):
        """Orienta a criação do primeiro equipamento no diagrama."""
        c, t = self.canvas, TEMA
        self.update_idletasks()
        cx = max(c.winfo_width(), 400) / 2.0
        cy = max(c.winfo_height(), 300) / 2.0 - 30
        c.configure(scrollregion=(0, 0, c.winfo_width(), c.winfo_height()))
        c.xview_moveto(0)
        c.yview_moveto(0)
        familia = getattr(self, "fonte_ui", "TkDefaultFont")
        c.create_image(cx, cy - 72, image=nix_ui.logo(64))
        c.create_text(cx, cy, text="Adicione o primeiro equipamento", fill=t["ui_texto"],
                      font=(self.fonte_titulo, 16))
        c.create_text(cx, cy + 26, fill=t["ui_texto_fraco"], font=(familia, 9),
                      text="Selecione + na barra lateral para começar.")
        if hasattr(self, "lbl_zoom"):
            self.lbl_zoom.configure(text="%d%%" % round(self.escala * 100))

    def _acender_fusoes(self, ids):
        c, t, e = self.canvas, TEMA, self.escala
        self._apagar_fusoes()
        textos = []
        for fid in ids:
            f = self.rede.fusoes.get(fid)
            if f is None:
                continue
            for item in c.find_withtag("fusao:%s" % fid):
                if c.type(item) == "line":
                    # 'disabled': o realce nao "pega" o mouse (senao sairia da
                    # linha original e apagaria/acenderia sem parar)
                    c.create_line(*c.coords(item), fill=t["destaque"], state="disabled",
                                  width=max(4.0 * e, 2.5), tags=("acesa",))
            for ponta in f.pontas():
                p = self.cena.portas.get(ponta)
                if p is None:
                    continue
                for (x, y, r) in ((p["x"], p["y"], 14.0), (p["ax"], p["ay"], 7.0)):
                    x = (x - self.cena.minx) * e
                    y = (y - self.cena.miny) * e
                    c.create_oval(x - r * e, y - r * e, x + r * e, y + r * e, state="disabled",
                                  outline=t["destaque"], width=2, tags=("acesa",))
            a, b = f.pontas()
            pot = (self.cena.potencias or {}).get("fusoes", {}).get(fid) \
                if self.cena.potencias else None
            textos.append("%s  \u2194  %s%s%s" % (self.rede.nome_porta(*a), self.rede.nome_porta(*b),
                                                ("   [%s]" % f.rotulo) if f.rotulo else "",
                                                ("   \u00b7   %s" % formatar_dbm(pot))
                                                if pot is not None else ""))
        if textos:
            self.status.config(text="   |   ".join(textos))

    def _apagar_fusoes(self):
        self.canvas.delete("acesa")

    def _ajustar_zoom_para_caber(self):
        self.update_idletasks()
        if not self.rede.equipamentos:
            self.escala = 1.0
            self._desenhar_canvas()
            return
        largura = max(self.canvas.winfo_width(), 200)
        altura = max(self.canvas.winfo_height(), 200)
        if self.cena.largura <= 0 or self.cena.altura <= 0:
            return
        self.escala = max(0.08, min(largura / self.cena.largura,
                                    altura / self.cena.altura, 2.0))
        self._desenhar_canvas()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def aplicar_zoom(self, fator, ancora=None):
        antes = self.escala
        self.escala = max(0.08, min(self.escala * fator, 4.0))
        if abs(self.escala - antes) < 1e-6:
            return
        if ancora is None:
            ancora = (self.canvas.winfo_width() / 2.0, self.canvas.winfo_height() / 2.0)
        mundo_x = self.canvas.canvasx(ancora[0]) / antes
        mundo_y = self.canvas.canvasy(ancora[1]) / antes
        self._desenhar_canvas()
        novo_x = mundo_x * self.escala - ancora[0]
        novo_y = mundo_y * self.escala - ancora[1]
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        self.canvas.xview_moveto(max(0.0, novo_x / total_x))
        self.canvas.yview_moveto(max(0.0, novo_y / total_y))

    def _roda(self, evento):
        self.aplicar_zoom(1.2 if evento.delta > 0 else 1 / 1.2, (evento.x, evento.y))

    def centralizar_em(self, x_mundo, y_mundo):
        """Rola a vista pra deixar um ponto do diagrama no centro da tela."""
        self.update_idletasks()
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        px = (x_mundo - self.cena.minx) * self.escala - self.canvas.winfo_width() / 2.0
        py = (y_mundo - self.cena.miny) * self.escala - self.canvas.winfo_height() / 2.0
        self.canvas.xview_moveto(min(max(px / total_x, 0.0), 1.0))
        self.canvas.yview_moveto(min(max(py / total_y, 0.0), 1.0))

    # ---------------- barra lateral ----------------
    def _atualizar_listas(self):
        t = TEMA
        self._eqs_ordenados = sorted(self.rede.equipamentos.values(), key=lambda e: e.ordem)
        if self._sel_eq_id not in self.rede.equipamentos:
            self._sel_eq_id = None
        ids = [eq.id for eq in self._eqs_ordenados]
        if ids != list(self.cartoes):
            # entrou ou saiu equipamento: refaz os cartoes
            for cartao in self.cartoes.values():
                cartao.destroy()
            self.cartoes = {}
            for eq in self._eqs_ordenados:
                cartao = nix_ui.CartaoEquipamento(
                    self.quadro_cartoes, t, eq, 0, 0,
                    ao_clicar=self._clicar_cartao,
                    ao_duplo=self.acao_editar_equipamento)
                cartao.ao_rodar(self._rolar_cartoes)
                cartao.pack(fill="x", padx=(8, 4))
                self.cartoes[eq.id] = cartao
        for eq in self._eqs_ordenados:
            usadas, total = self.rede.ocupacao(eq)
            cartao = self.cartoes[eq.id]
            cartao.atualizar(eq, usadas, total)
            cartao.marcar(eq.id == self._sel_eq_id)
        if self._eqs_ordenados:
            self.vazio.pack_forget()
        else:
            self.vazio.pack(fill="x", padx=16)
        self.lbl_qtd_eq.configure(text="Equipamentos" + "   %d" % len(ids)
                                  if ids else "Equipamentos")
        self._atualizar_arvore()

        ocup = [self.rede.ocupacao(e) for e in self.rede.equipamentos.values()
                if not e.is_cabo()]
        usadas, total_portas = sum(o[0] for o in ocup), sum(o[1] for o in ocup)
        self.status.config(text="%s   ·   %s   ·   %d/%d portas em uso"
                           % (quantos(len(self.rede.equipamentos), "equipamento"),
                              quantos(len(self.rede.fusoes), "fusão", "fusões"),
                              usadas, total_portas))
        self._atualizar_cabecalho()

    def _nome_documento(self):
        doc = getattr(self, "documento", None)
        if doc or self.rede.local.get("nome"):
            return self.rede.local.get("nome") or doc["id"]
        if self.caminho_atual:
            return os.path.basename(self.caminho_atual).split(".")[0]
        return ""

    def _atualizar_cabecalho(self):
        arquivo = self._nome_documento() or "Diagrama sem nome"
        doc = getattr(self, "documento", None)
        cidade = (doc or {}).get("cidade")
        self.lbl_arquivo.configure(text=("%s   ›   %s" % (cidade["titulo"], arquivo))
                                   if cidade else arquivo)
        self.title("%s - %s" % (APP_NOME, arquivo) if doc else APP_NOME)
        aguardando = bool(doc and nuvem.pendente_de(cidade["id"], doc["id"]))
        if self.alteracoes_pendentes:
            self.lbl_alterado.configure(text="•", fg=TEMA["ui_acento"])
        elif aguardando:
            self.lbl_alterado.configure(text="aguardando envio ao servidor", fg=TEMA["ui_aviso"])
        else:
            self.lbl_alterado.configure(text="")
        if hasattr(self, "botao_local"):
            local = self.rede.local
            if mapa.local_preenchido(local):
                nome = local.get("nome") or ""
                tipo = local.get("tipo") or ""
                texto = "  ·  ".join(p for p in (tipo, nome) if p) or "Localização"
                if tipo and nome.upper().startswith(tipo.upper()):
                    texto = nome
                if cidade and nome == arquivo:
                    texto = tipo or "Localização"
                dica = mapa.resumo_local(local) + (
                    "\nClique para ver no mapa" if local["lat"] is not None
                    else "\nSem coordenada - clique para marcar no mapa")
            else:
                texto, dica = "Definir localização", "Localização do diagrama no mapa"
            self.botao_local.configure(text=texto, wraplength=ppx(150))
            self.dica_local.texto = dica
        self.lbl_zoom.configure(text="%d%%" % round(self.escala * 100))

    def _clicar_cartao(self, eq_id):
        self._selecionar_equipamento(eq_id)
        self.ir_para({"eq_id": eq_id, "chave": None})

    def _atualizar_arvore(self):
        self.arvore.delete(*self.arvore.get_children())
        eq = self._eq_selecionado()
        if eq is None:
            self.painel_detalhe.pack_forget()
            return
        if not self.painel_detalhe.winfo_ismapped():
            self.painel_detalhe.pack(side="bottom", fill="x", before=self._quadro_lista)
        self.det_icone.configure(image=nix_ui.icone(
            nix_ui.ICONE_POR_TIPO.get(eq.tipo, "box"), "texto"))
        self.det_nome.configure(text=eq.nome)
        if eq.tem_lados():
            self.det_titulo_portas.configure(
                text=espacado("FIBRAS" if eq.is_cabo() else "PORTAS"))
            self.det_botoes_modulo.pack_forget()
        else:
            self.det_titulo_portas.configure(text=espacado("MÓDULOS"))
            if not self.det_botoes_modulo.winfo_ismapped():
                self.det_botoes_modulo.pack(side="right")
        for mod in eq.modulos.values():
            usadas_mod = sum(1 for n in mod.portas if self.rede.fusoes_na_porta(eq.id, mod.id, n))
            no = self.arvore.insert("", "end", iid="m|%s|%s" % (eq.id, mod.id),
                                    text=mod.nome,
                                    values=("%d/%d" % (usadas_mod, mod.num_portas),),
                                    tags=("modulo",), open=eq.tem_lados() and len(eq.modulos) == 2
                                    and mod.id == LADO_PADRAO.get(eq.tipo))
            for n in sorted(mod.portas):
                usadas = len(self.rede.fusoes_na_porta(eq.id, mod.id, n))
                limite = self.rede.limite_porta(eq.id, mod.id, n)
                if eq.is_cabo():
                    texto = "Fibra %d  ·  %s" % (n, cor_fibra(n, eq.fibras_por_tubo)[0])
                else:
                    texto = "Porta %s" % self.rede.rotulo_porta(eq.id, mod.id, n)
                self.arvore.insert(no, "end", iid="p|%s|%s|%d" % (eq.id, mod.id, n),
                                   text=texto,
                                   values=("%d/%d" % (usadas, limite),),
                                   tags=("livre" if usadas == 0 else "uso",))

    def _eq_selecionado(self):
        return self.rede.equipamentos.get(getattr(self, "_sel_eq_id", None))

    def _selecionar_equipamento(self, eq_id):
        if eq_id not in self.rede.equipamentos:
            return False
        self._sel_eq_id = eq_id
        for outro, cartao in self.cartoes.items():
            cartao.marcar(outro == eq_id)
        cartao = self.cartoes.get(eq_id)
        if cartao is not None and self._eqs_ordenados:
            # rola a lista ate o cartao
            self.update_idletasks()
            total = max(self.quadro_cartoes.winfo_height(), 1)
            topo = cartao.winfo_y() / float(total)
            vista = self.tela_cartoes.yview()
            if not (vista[0] <= topo <= vista[1] - 0.02):
                self.tela_cartoes.yview_moveto(max(0.0, topo - 0.1))
        self._atualizar_arvore()
        return True

    def _item_arvore(self):
        selecao = self.arvore.selection()
        if not selecao:
            return None
        partes = selecao[0].split("|")
        if partes[0] == "m":
            return ("modulo", partes[1], partes[2], None)
        return ("porta", partes[1], partes[2] or None, int(partes[3]))

    # ---------------- inicio / servidor (B0.39) ----------------
    def mostrar_editor(self):
        if getattr(self, "tela_inicio", None) is not None:
            self.tela_inicio.place_forget()

    def _limpar_editor(self):
        self.rede = Rede()
        self.caminho_atual = None
        self.documento = None
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        self.alteracoes_pendentes = False
        self._estado_salvo = None

    def mostrar_inicio(self):
        """Volta pra tela das cidades (pergunta antes se ha algo nao salvo)."""
        if self.tela_inicio.visivel():
            return
        if not self._confirmar_descarte("Voltar ao início"):
            return
        self.fechar_paleta()
        cidade = (self.documento or {}).get("cidade")
        self._limpar_editor()
        apagar_autosave()
        self.atualizar_tudo(centralizar=True)
        if cidade:
            self.tela_inicio.cidade = cidade
        self.tela_inicio.mostrar()

    def _carregar_documento(self, cidade, diagrama_id, conteudo, versao, nao_enviado=False):
        self.rede = Rede.from_dict(conteudo)
        self.caminho_atual = None
        self.documento = {"cidade": cidade, "id": diagrama_id, "versao": versao}
        self._ligados = {}
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        if nao_enviado:
            self.alteracoes_pendentes = True
            self._estado_salvo = None
        else:
            self._marcar_salvo()
        apagar_autosave()          # B1.9: so a desta janela (cada janela tem a sua)
        self.mostrar_editor()
        self.atualizar_tudo(centralizar=True)

    def _erro_servidor(self, erro, titulo):
        """Mensagem de erro do servidor; sessao vencida pede login de novo.
        Devolve True se a pessoa entrou de novo (vale tentar outra vez)."""
        if erro.status == 401:
            dialogo = DialogEntrar(self)
            if dialogo.conexao:
                self.conexao = dialogo.conexao
                return True
            return False
        messagebox.showwarning(titulo, str(erro))
        return False

    def abrir_diagrama(self, cidade, diagrama_id):
        if not self._confirmar_descarte("Abrir diagrama"):
            return False
        guardado = nuvem.pendente_de(cidade["id"], diagrama_id)
        if guardado:
            # o que ficou neste PC sem chegar no servidor vale mais: abre ele
            self._carregar_documento(cidade, diagrama_id, guardado["conteudo"],
                                     guardado["versao_base"], nao_enviado=True)
            self.status.config(text="Este diagrama tem alterações deste computador que ainda "
                                    "não chegaram no servidor (salve pra enviar).")
            return True
        if not self.conexao:
            messagebox.showwarning("Abrir diagrama", "Entre no servidor primeiro.")
            return False
        try:
            dados = self.conexao.abrir(cidade["id"], diagrama_id)
        except nuvem.ErroServidor as erro:
            if self._erro_servidor(erro, "Abrir diagrama"):
                return self.abrir_diagrama(cidade, diagrama_id)
            return False
        try:
            self._carregar_documento(cidade, diagrama_id, dados["conteudo"], dados["versao"])
        except Exception as erro:
            messagebox.showerror("Abrir diagrama", "O diagrama no servidor está com defeito:\n%s"
                                 % erro)
            return False
        return True

    def _criar_no_servidor(self, cidade, nome, rede, titulo="Novo diagrama"):
        if not self.conexao:
            messagebox.showwarning(titulo, "Entre no servidor primeiro (tela inicial).")
            return None
        try:
            return self.conexao.criar_diagrama(cidade["id"], nome, rede.to_dict())
        except nuvem.ErroServidor as erro:
            if self._erro_servidor(erro, titulo):
                return self._criar_no_servidor(cidade, nome, rede, titulo)
            if erro.sem_conexao:
                messagebox.showwarning(titulo, "Sem conexão com o servidor: o diagrama novo só "
                                               "pode ser criado com o servidor no ar.")
            return None

    def novo_diagrama(self, cidade, poste=""):
        """Cria o diagrama de um local (POP / CEO / CTO) na cidade, direto no
        servidor, e abre no editor. poste (B1.8): ja nasce preso nesse poste."""
        itens = [i for i in getattr(getattr(self, "tela_inicio", None), "itens", None) or []
                 if isinstance(i, dict)]
        existentes = [i.get("titulo") or i.get("nome") or "" for i in itens]
        postes = [(i["id"], i.get("titulo") or i["id"]) for i in itens if i.get("tipo") == "POSTE"]
        extra = {"postes": postes, "poste": poste} if postes or poste else {}
        dialogo = DialogNovoDiagrama(self, cidade, existentes, **extra)
        if not dialogo.resultado:
            return None
        tipo, nome, marcar, obs = dialogo.resultado[:4]
        poste = dialogo.resultado[4] if len(dialogo.resultado) > 4 else ""
        rede = Rede()
        local = {"tipo": tipo, "nome": nome, "cidade": cidade["titulo"]}
        do_poste = next((i for i in itens if i.get("id") == poste), None) if poste else None
        if do_poste is not None:
            local["poste"] = poste
            if do_poste.get("tem_coordenada"):
                local.update(lat=do_poste["lat"], lon=do_poste["lon"])
        rede.definir_local(local)
        if rede.local.get("poste"):
            marcar = False        # preso no poste: a localizacao ja e a do poste
        criado = self._criar_no_servidor(cidade, nome, rede)
        if not criado:
            return None
        if obs:
            try:
                self.conexao.observacao_local(cidade["id"], criado["id"], obs)
            except nuvem.ErroServidor as erro:
                messagebox.showwarning("Observação", "O item foi criado, mas a observação não "
                                                     "foi gravada:\n%s" % erro)
        if tipo in TIPOS_SEM_DIAGRAMA:
            # B0.88: sem diagrama de fusao - fica na tela inicial, ja escolhido
            tela = self.tela_inicio
            tela.listar_diagramas()
            item = next((i for i in tela.itens if i["id"] == criado["id"]), None)
            if item is not None:
                tela._escolher_diagrama(item)
                if marcar:
                    self.after(150, lambda: tela.marcar_no_mapa(item))
            return criado["id"]
        self._carregar_documento(cidade, criado["id"], rede.to_dict(), criado["versao"])
        self.status.config(text="Diagrama criado no servidor: %s / %s" % (cidade["titulo"], nome))
        if marcar:
            self.after(150, self.acao_local)
        return criado["id"]

    def importar_diagrama(self, cidade, caminho=None):
        """Manda um .wasp.json deste computador pra cidade (no servidor)."""
        caminho = caminho or filedialog.askopenfilename(
            title="Importar diagrama para %s" % cidade["titulo"],
            filetypes=[("Rede WaspFiber (*%s)" % EXTENSAO, "*%s" % EXTENSAO),
                       ("Rede da versão Nix (*%s)" % EXTENSAO_NIX, "*%s" % EXTENSAO_NIX),
                       ("Arquivos da versão FTTX (*.json)", "*.json"),
                       ("Todos (*.*)", "*.*")])
        if not caminho:
            return None
        if not self._confirmar_descarte("Importar diagrama"):
            return None
        try:
            rede = Rede.carregar(caminho)
        except Exception as erro:
            messagebox.showerror("Importar diagrama", "%s\n\n%s" % (caminho, erro))
            return None
        nome = rede.local.get("nome") or os.path.basename(caminho).split(".")[0]
        if not rede.local.get("cidade"):
            rede.local["cidade"] = cidade["titulo"]
        criado = self._criar_no_servidor(cidade, nome, rede, "Importar diagrama")
        if not criado:
            return None
        self._carregar_documento(cidade, criado["id"], rede.to_dict(), criado["versao"])
        self.status.config(text="Importado pro servidor: %s / %s" % (cidade["titulo"], nome))
        return criado["id"]

    def _cidade_em_uso(self):
        return (self.documento or {}).get("cidade") or getattr(self.tela_inicio, "cidade", None)

    def acao_nova(self):
        cidade = self._cidade_em_uso()
        if cidade and self.conexao:
            if self._confirmar_descarte("Novo diagrama"):
                self.novo_diagrama(cidade)
        else:
            self.mostrar_inicio()

    def acao_abrir(self):
        cidade = self._cidade_em_uso()
        if cidade and self.conexao:
            self.importar_diagrama(cidade)
        else:
            messagebox.showinfo("Importar diagrama", "Escolha a cidade na tela inicial antes "
                                                    "de importar um arquivo.")

    def acao_salvar(self):
        if not self.documento:
            return self.acao_salvar_como()
        return self._salvar_no_servidor()

    def _salvar_no_servidor(self, forcar=False):
        doc = self.documento
        cidade = doc["cidade"]
        conteudo = self.rede.to_dict()
        titulo = self.rede.local.get("nome") or doc["id"]
        try:
            if not self.conexao:
                raise nuvem.ErroServidor("Sem login no servidor.", sem_conexao=True)
            r = self.conexao.salvar(cidade["id"], doc["id"], conteudo, doc["versao"], forcar)
        except nuvem.ErroServidor as erro:
            if erro.sem_conexao:
                # guarda neste PC so ate o servidor voltar (B1.9: 5xx/429 tambem)
                try:
                    nuvem.enfileirar(cidade["id"], doc["id"], conteudo, doc["versao"], titulo,
                                     cidade["titulo"])
                except OSError as falha:
                    # B1.9: disco cheio/sem permissao: a recuperacao continua, nada e apagado
                    gravar_autosave(self.rede, self.caminho_atual, doc)
                    messagebox.showwarning(
                        "Salvar", "O servidor não respondeu e não consegui guardar o diagrama "
                        "neste computador:\n%s\n\nO trabalho continua aberto (e na recuperação "
                        "automática). Libere espaço no disco e tente salvar de novo." % falha)
                    return False
                self._marcar_salvo()
                apagar_autosave()
                self.status.config(text="Sem conexão com o servidor: guardado neste computador "
                                        "e enviado assim que o servidor voltar.")
                self.atualizar_tudo()
                return True
            if erro.status == 409:
                quem = erro.extra.get("alterado_por") or "outra pessoa"
                quando = erro.extra.get("alterado_em") or ""
                resposta = messagebox.askyesnocancel(
                    "Outra pessoa salvou este diagrama",
                    "%s salvou este diagrama no servidor%s, depois que você abriu.\n\n"
                    "Sim = salvar a sua versão por cima (a dela fica no histórico do servidor)\n"
                    "Não = salvar a sua como uma CÓPIA\n"
                    "Cancelar = voltar sem salvar" % (quem, (" em " + quando) if quando else ""))
                if resposta is None:
                    return False
                if resposta:
                    return self._salvar_no_servidor(forcar=True)
                return self.acao_salvar_como()
            if self._erro_servidor(erro, "Salvar"):
                return self._salvar_no_servidor(forcar)
            return False
        doc["versao"] = r["versao"]
        nuvem.tirar_da_fila(cidade["id"], doc["id"])
        self._marcar_salvo()
        apagar_autosave()
        self.status.config(text="Salvo no servidor: %s / %s" % (cidade["titulo"], titulo))
        self.atualizar_tudo()
        return True

    def acao_salvar_como(self):
        """Salva uma CÓPIA no servidor, com outro nome, na mesma cidade."""
        cidade = self._cidade_em_uso()
        if not cidade or not self.conexao:
            messagebox.showinfo("Salvar", "Escolha a cidade na tela inicial (casinha) e crie o "
                                          "diagrama por lá: tudo fica no servidor.")
            return False
        atual = self.rede.local.get("nome") or "Diagrama"
        nome = perguntar_texto("Salvar como cópia", "Nome da cópia (fica em %s, no servidor):"
                               % cidade["titulo"], self,
                               initialvalue=(atual + " (copia)") if self.documento else atual)
        if not nome or not nome.strip():
            return False
        nome = nome.strip()
        self.rede.local["nome"] = nome
        criado = self._criar_no_servidor(cidade, nome, self.rede, "Salvar como cópia")
        if not criado:
            return False
        self.documento = {"cidade": cidade, "id": criado["id"], "versao": criado["versao"]}
        self._marcar_salvo()
        apagar_autosave()
        self.status.config(text="Copia salva no servidor: %s / %s" % (cidade["titulo"], nome))
        self.atualizar_tudo()
        return True

    def _sincronizar(self, avisar=False):
        """Manda pro servidor o que ficou guardado sem conexao. Roda sozinho
        a cada minuto (em segundo plano: nao trava a tela)."""
        if getattr(self, "_sincronizando", False):
            return
        if not self.conexao or not (nuvem.pendentes() or nuvem.imagens_pendentes()):
            if avisar:
                self.status.config(text="Nada aguardando envio." if self.conexao else
                                   "Entre no servidor pra enviar.")
            return
        self._sincronizando = True
        conexao = self.conexao

        def pronto(resultado, erro):
            self._sincronizando = False
            if erro is not None and not isinstance(erro, nuvem.ErroServidor):
                registrar_erro(type(erro), erro, erro.__traceback__, "sincronizar")   # B1.9
            if erro or not resultado:
                return
            doc = self.documento
            for item in resultado.get("detalhes", []):
                if doc and item["cidade"] == doc["cidade"]["id"] and \
                        item["diagrama"] == doc["id"] and item.get("versao"):
                    doc["versao"] = item["versao"]
            partes = []
            if resultado["enviados"]:
                partes.append("%s pro servidor" % quantos(len(resultado["enviados"]), "enviado"))
            if resultado["copias"]:
                partes.append("%s cópia porque alguém salvou antes: %s"
                              % (quantos(len(resultado["copias"]), "virou", "viraram"),
                                 ", ".join(resultado["copias"])))
            if resultado["falhou"] and avisar:
                partes.append("o servidor ainda não respondeu")
            partes += resultado.get("avisos") or []          # B1.9: imagem grande demais...
            if partes:
                self.status.config(text="Diagramas guardados neste PC: " + "; ".join(partes) + ".")
            if self.tela_inicio.visivel() and (resultado["enviados"] or resultado["copias"]):
                self.tela_inicio.atualizar()
            else:
                self.tela_inicio.atualizar_pendentes()
            self._atualizar_cabecalho()
        em_segundo_plano(self, lambda: nuvem.enviar_pendentes(conexao), pronto)

    def _sincronizar_periodico(self):
        self._sincronizar()
        self.after(60000, self._sincronizar_periodico)

    def acao_exemplo(self):
        # B0.38: saiu da interface (menu, paleta e telas). Fica so pro
        # autoteste e pros testes automaticos.
        if not self._confirmar_descarte("Carregar rede de exemplo"):
            return
        self.rede = rede_exemplo()
        self.caminho_atual = None
        self.documento = None
        self.porta_selecionada = None
        self.destaque = set()
        self._historico.clear()
        self._refazer.clear()
        self.alteracoes_pendentes = False
        self._estado_salvo = None
        self.mostrar_editor()
        self.atualizar_tudo(centralizar=True)

    def acao_exportar(self):
        dialogo = DialogFormato(self, [
            ("pdf", "PDF - tema da tela (%s)" % TEMA["nome"]),
            ("pdf_claro", "PDF - fundo claro, pra imprimir"),
            ("svg", "SVG - tema da tela (abre no navegador, dá pra editar)"),
            ("svg_claro", "SVG - fundo claro"),
            ("ps", "PS / PostScript (impressão direta)")])
        fmt = dialogo.resultado
        if not fmt:
            return
        tema_saida = TEMA_LINHO if fmt.endswith("_claro") else TEMA
        fmt = fmt.replace("_claro", "")
        caminho = filedialog.asksaveasfilename(
            title="Exportar diagrama", defaultextension="." + fmt,
            filetypes=[("%s (*.%s)" % (fmt.upper(), fmt), "*." + fmt)])
        if not caminho:
            return
        if not caminho.lower().endswith("." + fmt):
            caminho += "." + fmt
        try:
            cena = montar_cena(self.rede, destaque=self.destaque, tema=tema_saida,
                               potencias=self._potencias())
            if fmt == "pdf":
                escrever_pdf([pagina_do_diagrama(cena)], caminho)
            elif fmt == "svg":
                exportar_svg(cena, caminho)
            else:
                # o PostScript tem que cobrir o diagrama INTEIRO, nao so o
                # pedaco visivel na tela
                largura = max(self.cena.largura * self.escala, 1)
                altura = max(self.cena.altura * self.escala, 1)
                self.canvas.postscript(file=caminho, colormode="color",
                                       x=0, y=0, width=largura, height=altura,
                                       pagewidth=min(largura, 2000))
        except Exception as erro:
            messagebox.showerror("Erro ao exportar", str(erro))
            return
        messagebox.showinfo("Exportado", "Diagrama salvo em:\n%s" % caminho)

    def acao_relatorio(self):
        escolha = DialogFormato(self, [
            ("claro", "Fundo claro - pra imprimir (recomendado)"),
            ("tema", "Tema da tela (%s)" % TEMA["nome"])],
            titulo="Relatório PDF")
        if not escolha.resultado:
            return
        tema_saida = TEMA_LINHO if escolha.resultado == "claro" else TEMA
        caminho = filedialog.asksaveasfilename(title="Exportar relatório",
                                               defaultextension=".pdf",
                                               initialfile="waspfiber-relatorio.pdf",
                                               filetypes=[("PDF (*.pdf)", "*.pdf")])
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"
        try:
            exportar_relatorio_pdf(self.rede, montar_cena(self.rede, tema=tema_saida,
                                                          potencias=self._potencias()),
                                   caminho, tema=tema_saida)
        except Exception as erro:
            messagebox.showerror("Erro ao gerar o relatório", str(erro))
            return
        messagebox.showinfo("Relatório gerado",
                            "Salvo em:\n%s\n\nTem o diagrama, a tabela porta a porta, "
                            "as pendências e a capacidade." % caminho)

    def acao_relatorio_csv(self, tipo=None):
        if tipo is None:
            dialogo = DialogFormato(
                self, [("portas", "Portas e fusões (tabela completa)"),
                       ("pendencias", "Pendências (o que merece atenção)"),
                       ("capacidade", "Capacidade (portas livres por equipamento)")],
                titulo="Exportar para Excel")
            tipo = dialogo.resultado
            if not tipo:
                return
        nomes = {"portas": "waspfiber-portas.csv", "pendencias": "waspfiber-pendencias.csv",
                 "capacidade": "waspfiber-capacidade.csv"}
        caminho = filedialog.asksaveasfilename(
            title="Exportar para Excel", defaultextension=".csv",
            initialfile=nomes.get(tipo, "waspfiber.csv"),
            filetypes=[("CSV para Excel (*.csv)", "*.csv")])
        if not caminho:
            return
        if not caminho.lower().endswith(".csv"):
            caminho += ".csv"
        try:
            if tipo == "pendencias":
                exportar_pendencias_csv(self.rede, caminho)
            elif tipo == "capacidade":
                exportar_capacidade_csv(self.rede, caminho)
            else:
                exportar_relatorio_csv(self.rede, caminho)
        except Exception as erro:
            messagebox.showerror("Erro ao gerar o CSV", str(erro))
            return
        messagebox.showinfo("CSV gerado", "Salvo em:\n%s\n\nAbra no Excel para filtrar, "
                                          "ordenar e contar." % caminho)

    def acao_ajuda(self):
        messagebox.showinfo("Como usar", (
            "Ctrl+K abre a PALETA: digite o que quer fazer (\"rastrear\", \"exportar\", "
            "\"novo\") ou o que procura na rede (cliente, equipamento, porta) e "
            "aperte Enter. Tudo o que o programa faz está ali.\n\n"
            "O botão ... no canto de cima tem o menu (abrir, salvar, exportar).\n\n"
            "INÍCIO (casinha no topo): as CIDADES e os DIAGRAMAS de cada uma. Cada "
            "cidade é uma pasta; cada POP, CEO ou CTO é um diagrama dentro "
            "dela. Use uma pasta compartilhada no servidor pra equipe toda.\n\n"
            "1. Na tela inicial (casinha), escolha a cidade e abra ou crie o diagrama "
            "do POP, da CEO ou da CTO.\n\n"
            "2. O + da barra lateral cadastra um equipamento (DIO, CABO, acomodador, "
            "OLT, switch, RB); o ícone ao lado cria "
            "vários de uma vez (DIO-01 ... DIO-24).\n\n"
            "3. Clique num cartão pra escolher o equipamento: embaixo aparecem as "
            "ações (editar, duplicar, inverter, rastrear, excluir) e a lista de "
            "módulos e portas. Duplo clique numa porta abre GBIC e fusões.\n\n"
            "4. No diagrama, clique numa porta e depois em outra para fundir. "
            "O DIO tem traseira (fusão da fibra do cabo) e frente (cordão). "
            "Pra fundir várias de uma vez: clique na primeira, Shift+clique na última "
            "e depois clique na primeira porta de destino.\n\n"
            "Botão direito no equipamento: inverter lado (tecla I), girar, editar, "
            "duplicar, excluir. Botão direito numa porta da OLT: potência de saída - o "
            "caminho do sinal aparece marcado em dBm (tecla P liga/desliga).\n\n"
            "Duplo clique numa porta da lista lateral troca o conector (SC/LC), o "
            "polimento (APC verde / UPC azul) e simplex/duplex (duplex é sempre LC).\n\n"
            "5. RASTREAR (Ctrl+R): por onde o sinal passa, perda em dB e potência "
            "em cada ponta. Esc tira o destaque.\n\n"
            "6. PENDÊNCIAS (F5): splitter sem entrada, duplex pela metade, nomes "
            "repetidos - e quantas portas ainda estão livres.\n\n"
            "7. LOCALIZAÇÃO: o botão com o pino, no topo, diz de qual local é o "
            "diagrama (POP, CEO ou CTO). Clique no mapa pra marcar, ou "
            "cole a coordenada / o link do Google Maps. Dali abre no Google Maps "
            "e no Google Earth.\n\n"
            "Arraste o equipamento por qualquer parte pra movê-lo; o botão de girar "
            "deita/levanta o DIO. Roda do mouse = zoom; arrastar no vazio = mover a vista. "
            "Ctrl+Z desfaz, Ctrl+S salva. Se fechar no meio do trabalho, o programa "
            "oferece recuperar na próxima abertura."))

    # ---------------- localizacao (B0.34) ----------------
    def acao_local(self):
        poste_id = self.rede.local.get("poste")
        if poste_id:
            # B1.8: preso num poste - a localizacao e a do poste
            poste = next((i for i in getattr(self.tela_inicio, "itens", None) or []
                          if i.get("id") == poste_id), None)
            if not messagebox.askyesno(
                    "Localização", "Este equipamento está preso no poste %s: a localização dele é a "
                                   "do poste (mexa o poste para mudar).\n\nTirar do poste para "
                                   "marcar outro lugar?" % (poste["titulo"] if poste else poste_id)):
                return
            local = dict(self.rede.local, poste="")
        else:
            local = self.rede.local
        dialogo = DialogLocal(self, local)
        if dialogo.resultado is None or dialogo.resultado == self.rede.local:
            return
        self._snapshot()
        self.rede.definir_local(dialogo.resultado)
        self._marcar_alterado()
        self.atualizar_tudo()
        self.status.config(text="Localização do diagrama: %s"
                           % (mapa.resumo_local(self.rede.local) or "removida"))

    def _abrir_no_google(self, gerar_link, nome):
        local = self.rede.local
        if local.get("lat") is None:
            if messagebox.askyesno(nome, "Este diagrama ainda não tem coordenada.\n\n"
                                         "Marcar o local no mapa agora?"):
                self.acao_local()
            if self.rede.local.get("lat") is None:
                return
            local = self.rede.local
        import webbrowser
        webbrowser.open(gerar_link(local["lat"], local["lon"]))
        self.status.config(text="Abrindo no %s: %s" % (
            nome, mapa.formatar_coordenada(local["lat"], local["lon"])))

    def acao_google_maps(self):
        self._abrir_no_google(mapa.link_google_maps, "Google Maps")

    def acao_google_earth(self):
        self._abrir_no_google(mapa.link_google_earth, "Google Earth")

    def acao_autoteste(self):
        caminho = os.path.join(pasta_do_programa(), "autoteste.txt")
        try:
            ok = autoteste(caminho)
        except Exception as erro:
            messagebox.showerror("Autoteste", "Falhou: %s" % erro)
            return
        messagebox.showinfo("Autoteste",
                            ("Tudo funcionando." if ok else "Alguma coisa falhou.")
                            + "\n\nDetalhes salvos em:\n%s" % caminho)

    # ---------------- cadastro ----------------
    def _nome_livre(self, nome):
        """Avisa se ja existe outro equipamento com o mesmo nome (confunde nos
        relatorios). O usuario decide se continua."""
        iguais = [e for e in self.rede.equipamentos.values()
                  if (e.nome or "").strip().lower() == (nome or "").strip().lower()]
        if not iguais:
            return True
        return messagebox.askyesno(
            "Nome repetido",
            "Já existe um equipamento chamado '%s' (%s).\n\nNomes iguais ficam "
            "difíceis de distinguir no relatório e no diagrama.\n\nContinuar assim?"
            % (iguais[0].nome, iguais[0].id))

    def acao_novo_equipamento(self):
        dialogo = DialogNovoEquipamento(self, self.rede.tipos_permitidos(),
                                        [e.nome for e in self.rede.equipamentos.values()])
        if not dialogo.resultado:
            return
        nome, tipo, qtd, fpt, tipo_split = dialogo.resultado
        if not self._nome_livre(nome):
            return
        self._snapshot()
        try:
            eq = self.rede.add_equipamento(nome, tipo, qtd if tipo in TIPOS_COM_LADOS else 0,
                                           fibras_por_tubo=fpt)
            if tipo == TIPO_ACOMODADOR:
                for _ in range(qtd):
                    eq.add_splitter(tipo_split)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível criar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self._selecionar_equipamento(eq.id)

    def acao_criar_lote(self):
        """Cadastra uma leva numerada de equipamentos de uma vez (v2.2)."""
        dialogo = DialogLote(self, self.rede.tipos_permitidos())
        if not dialogo.resultado:
            return
        dados = dialogo.resultado
        self._snapshot()
        try:
            criados = self.rede.criar_em_lote(
                dados["nome_base"], dados["tipo"], dados["quantidade"],
                dados["inicio"], dados["num_portas"], dados["tipo_modulo"],
                dados["qtd_modulos"])
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível criar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self.status.config(text="%s: %s ... %s"
                           % (quantos(len(criados), "equipamento criado", "equipamentos criados"),
                              criados[0].nome, criados[-1].nome))

    def acao_duplicar_equipamento(self):
        """Repete o equipamento selecionado com os mesmos modulos (v2.2)."""
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha na lista o equipamento a duplicar.")
            return
        sugestao = proximo_nome(eq.nome, [e.nome for e in self.rede.equipamentos.values()])
        nome = perguntar_texto("Duplicar equipamento",
                                      "Nome da cópia de '%s':" % eq.nome,
                                      initialvalue=sugestao, parent=self)
        if not nome or not nome.strip():
            return
        if not self._nome_livre(nome.strip()):   # como no cadastro normal
            return
        self._snapshot()
        try:
            copia = self.rede.duplicar_equipamento(eq.id, nome.strip())
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível duplicar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo()
        self._selecionar_equipamento(copia.id)
        self.status.config(text="'%s' duplicado como '%s' (%s, sem fusões)."
                           % (eq.nome, copia.nome,
                              quantos(len(copia.modulos), "módulo", "módulos")))

    def acao_organizar(self):
        """Arruma as caixas em colunas, sem sobreposicao (v2.2)."""
        if not self.rede.equipamentos:
            return
        self._snapshot()
        movidos = self.rede.organizar_layout()
        self._marcar_alterado()
        self.atualizar_tudo(centralizar=True)
        self.status.config(text="Layout organizado (%s). "
                                "Ctrl+Z volta como estava."
                                % quantos(movidos, "caixa movida", "caixas movidas"))

    def acao_editar_equipamento(self):
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha um equipamento na barra lateral.")
            return
        dialogo = DialogEditarEquipamento(self, eq)
        if not dialogo.resultado:
            return
        novo_nome = dialogo.resultado[0]
        if novo_nome and novo_nome != eq.nome and not self._nome_livre(novo_nome):
            return
        self._snapshot()
        try:
            self.rede.editar_equipamento(eq.id, *dialogo.resultado)
            if getattr(dialogo, "conector_lote", None):
                self.rede.definir_conector_em_lote(eq.id, "F", *dialogo.conector_lote)
        except ValueError as erro:
            messagebox.showerror("Não foi possível editar", str(erro))
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_remover_equipamento(self):
        eq = self._eq_selecionado()
        if eq is None:
            return
        if messagebox.askyesno("Remover", "Remover '%s' e todas as fusões dele?\n\n"
                               "(dá pra desfazer com Ctrl+Z)" % eq.nome):
            self._snapshot()
            self.rede.remover_equipamento(eq.id)
            self.porta_selecionada = None
            self.destaque = set()
            self._marcar_alterado()
            self.atualizar_tudo()

    def acao_alternar_potencia(self):
        self.mostrar_potencia = not self.mostrar_potencia
        self.botao_potencia.variante = "acento" if self.mostrar_potencia else "normal"
        self.botao_potencia._sair()
        self.atualizar_tudo()
        if self.mostrar_potencia and not calcular_potencias(self._rede_para_sinal())["fontes"]:
            self.status.config(text="Nenhuma porta de OLT tem potência: clique com o botão "
                                    "direito numa porta da OLT > Potência de saída.")
        else:
            self.status.config(text="Potência no diagrama: %s."
                               % ("ligada" if self.mostrar_potencia else "desligada"))

    def acao_potencia_porta(self, chave=None):
        """Pergunta a potencia de saida (dBm) de uma porta de OLT/ativo."""
        chave = chave or self._porta_para_rastrear()
        if chave is None or self.rede.equipamentos[chave[0]].tipo not in TIPOS_ATIVOS:
            messagebox.showinfo("Potência", "Escolha uma porta de OLT (clique na porta ou "
                                            "use o botão direito em cima dela).")
            return
        atual = self.rede.potencia_da_porta(*chave)
        texto = perguntar_texto(
            "Potência de saída",
            "%s\n\nPotência de saída em dBm (ex.: 3, 5, 7 ou -1,5).\n"
            "Deixe vazio pra tirar." % self.rede.nome_porta(*chave),
            parent=self, initialvalue="" if atual is None else ("%g" % atual).replace(".", ","))
        if texto is None:
            return
        texto = texto.strip().replace(",", ".").replace("+", "").replace("dBm", "").strip()
        try:
            valor = float(texto) if texto else None
        except ValueError:
            messagebox.showerror("Potência inválida", "Digite só o número em dBm, ex.: 5 ou -1,5.")
            return
        self._snapshot()
        try:
            self.rede.definir_potencia(*chave, valor)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Potência inválida", str(erro))
            return
        self._limpar_selecao()
        self._marcar_alterado()
        if valor is not None and not self.mostrar_potencia:
            self.acao_alternar_potencia()
        self.atualizar_tudo()
        self.status.config(text="%s: %s" % (self.rede.nome_porta(*chave),
                                            formatar_dbm(valor) if valor is not None
                                            else "sem potência"))

    def acao_girar_dio(self):
        eq = self._eq_selecionado()
        if eq is None or not (eq.is_dio() or eq.tipo in TIPOS_ATIVOS):
            messagebox.showinfo("Girar", "Escolha um DIO, OLT, switch ou RB na barra lateral.")
            return
        self._snapshot()
        nova = self.rede.girar_dio(eq.id)
        self._marcar_alterado()
        self.atualizar_tudo()
        self.ir_para({"eq_id": eq.id, "chave": None})
        self.status.config(text="%s agora está na %s. Se encostou em outra caixa, use "
                                "Organizar." % (eq.nome, nova))

    def acao_inverter_lado(self):
        eq = self._eq_selecionado()
        if eq is None:
            return
        self._snapshot()
        self.rede.inverter_lado(eq.id)
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_novo_modulo(self):
        eq = self._eq_selecionado()
        if eq is None:
            messagebox.showinfo("Selecione", "Escolha o equipamento na barra lateral.")
            return
        if eq.tem_lados():
            messagebox.showinfo(eq.tipo, "%s não tem módulos. Use Editar para mudar a "
                                         "quantidade de %s."
                                % (eq.tipo, "fibras" if eq.is_cabo() else "portas"))
            return
        dialogo = DialogNovoModulo(self, eq)
        if not dialogo.resultado:
            return
        tipo, nome, qtd = dialogo.resultado
        self._snapshot()
        try:
            if eq.tipo == "OLT":
                eq.add_placa(tipo, nome)
            elif eq.tipo == TIPO_ACOMODADOR:
                eq.add_splitter(tipo, nome)
            else:
                eq.add_grupamento(tipo, qtd, nome)
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível adicionar", str(erro))
            return
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_editar_modulo(self):
        item = self._item_arvore()
        if item and item[0] == "modulo" and self.rede.equipamentos[item[1]].tem_lados():
            messagebox.showinfo("Lados", "Os dois lados de um DIO/cabo são fixos. "
                                         "Para mudar a quantidade, edite o equipamento.")
            return
        if item is None or item[0] != "modulo":
            messagebox.showinfo("Selecione", "Escolha um módulo na lista da barra lateral.")
            return
        _, eq_id, mod_id, _ = item
        eq = self.rede.equipamentos[eq_id]
        dialogo = DialogEditarModulo(self, eq, eq.modulos[mod_id])
        if not dialogo.resultado:
            return
        self._snapshot()
        try:
            self.rede.editar_modulo(eq_id, mod_id, *dialogo.resultado)
            if getattr(dialogo, "conector_lote", None):
                self.rede.definir_conector_em_lote(eq_id, mod_id, *dialogo.conector_lote)
        except ValueError as erro:
            messagebox.showerror("Não foi possível editar", str(erro))
        self._marcar_alterado()
        self.atualizar_tudo()

    def acao_remover_modulo(self):
        item = self._item_arvore()
        if item and item[0] == "modulo" and self.rede.equipamentos[item[1]].tem_lados():
            messagebox.showinfo("Lados", "Os dois lados de um DIO/cabo são fixos. "
                                         "Para mudar a quantidade, edite o equipamento.")
            return
        if item is None or item[0] != "modulo":
            messagebox.showinfo("Selecione", "Escolha um módulo na lista da barra lateral.")
            return
        _, eq_id, mod_id, _ = item
        nome = self.rede.equipamentos[eq_id].modulos[mod_id].nome
        if messagebox.askyesno("Remover módulo", "Remover '%s' e as fusões dele?\n\n"
                               "(dá pra desfazer com Ctrl+Z)" % nome):
            self._snapshot()
            self.rede.remover_modulo(eq_id, mod_id)
            self.porta_selecionada = None
            self.destaque = set()
            self._marcar_alterado()
            self.atualizar_tudo()

    def acao_abrir_item_arvore(self):
        item = self._item_arvore()
        if item is None:
            return
        if item[0] == "modulo":
            self.acao_editar_modulo()
            return
        _, eq_id, mod_id, num = item
        self.abrir_porta((eq_id, mod_id, num))

    def abrir_porta(self, chave):
        """Dialogo da porta: conector, simplex/duplex, potencia e fusoes."""
        eq_id, mod_id, num = chave
        self._snapshot()
        rede = self.rede
        topo = self._historico[-1] if self._historico else None
        antes = json.dumps(self.rede.to_dict())
        DialogPorta(self, self.rede, eq_id, mod_id, num, lambda: None,
                    ao_rastrear=self._rastrear_chave)
        if self.rede is not rede:
            pass                           # a rede foi trocada: o passo do topo nao e o nosso
        elif json.dumps(self.rede.to_dict()) != antes:
            self._marcar_alterado()
        elif self._historico and self._historico[-1] is topo:
            self._historico.pop()          # nada mudou: nao suja o historico
        self.atualizar_tudo()

    # ---------------- menu do botao direito ----------------
    def _no_equipamento(self, eq_id, funcao):
        """Seleciona o equipamento e roda a acao (as acoes usam a selecao)."""
        def rodar():
            if self._selecionar_equipamento(eq_id):
                funcao()
        return rodar

    def _itens_menu_equipamento(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        em = lambda f: self._no_equipamento(eq_id, f)
        itens = [("arrow-left-right", "Inverter lado", "I", em(self.acao_inverter_lado))]
        if eq.is_dio() or eq.tipo in TIPOS_ATIVOS:
            itens.append(("rotate-cw", "Girar (vertical / horizontal)", "",
                          em(self.acao_girar_dio)))
        itens.append(("pencil", "Editar", "", em(self.acao_editar_equipamento)))
        if not eq.tem_lados():
            itens.append(("box", "Novo módulo", "", em(self.acao_novo_modulo)))
        itens.append(("copy", "Duplicar", "Ctrl+D", em(self.acao_duplicar_equipamento)))
        if eq.is_cabo():
            if eq.enlace:
                outro = eq.enlace.get("titulo") or eq.enlace.get("diagrama")
                itens += [None,
                          ("external-link", "Abrir %s" % outro, "", lambda: self.acao_abrir_outro_lado(eq_id)),
                          ("route", "Refazer a rota no mapa...", "", lambda: self.acao_rota_cabo(eq_id)),
                          ("x", "Desligar de %s" % outro, "", lambda: self.acao_desligar_cabo(eq_id))]
            else:
                itens.append(("cable", "Ligar a outro local...", "", lambda: self.acao_ligar_cabo(eq_id)))
        if eq.tipo == "OLT":
            itens.append(("activity", "Potência em todas as portas PON...", "",
                          lambda: self.acao_potencia_olt(eq_id)))
        itens += [None, ("trash-2", "Excluir", "", em(self.acao_remover_equipamento))]
        return itens

    def _menu_equipamento(self, evento, eq_id):
        if self._sobre_porta():
            return                       # o menu da porta cuida
        self._selecionar_equipamento(eq_id)
        self.menu_contexto.abrir_em(evento.x_root, evento.y_root,
                                    self._itens_menu_equipamento(eq_id))
        return "break"

    def _menu_porta(self, evento, chave):
        eq = self.rede.equipamentos[chave[0]]
        itens = [("pencil", "Editar porta (conector, duplex, fusões)", "",
                  lambda: self.abrir_porta(chave))]
        if eq.tipo in TIPOS_ATIVOS:
            atual = self.rede.potencia_da_porta(*chave)
            itens.append(("activity", "Potência de saída%s..." % (
                "  (%s)" % formatar_dbm(atual) if atual is not None else ""), "",
                lambda: self.acao_potencia_porta(chave)))
        itens.append(("route", "Rastrear a partir daqui", "", lambda: self._rastrear_chave(chave)))
        if self.rede.fusoes_na_porta(*chave):
            itens.append(("x", "Remover as fusões desta porta", "",
                          lambda: self._remover_fusoes_da_porta(chave)))
        itens += [None] + self._itens_menu_equipamento(chave[0])
        self._selecionar_equipamento(chave[0])
        self.menu_contexto.abrir_em(evento.x_root, evento.y_root, itens)
        return "break"

    def _remover_fusoes_da_porta(self, chave):
        fusoes = self.rede.fusoes_na_porta(*chave)
        if not fusoes:
            return
        self._snapshot()
        for f in fusoes:
            self.rede.remover_fusao(f.id)
        self.destaque = set()
        self._marcar_alterado()
        self.atualizar_tudo()
        self.status.config(text="%s de %s. Ctrl+Z desfaz."
                           % (quantos(len(fusoes), "fusão removida", "fusões removidas"),
                              self.rede.nome_porta(*chave)))

    def acao_potencia_olt(self, eq_id):
        """Mesma potencia em todas as portas das placas GPON da OLT."""
        eq = self.rede.equipamentos[eq_id]
        placas = [m for m in eq.modulos.values() if m.tipo.startswith("GPON")]
        if not placas:
            messagebox.showinfo("Potência", "Esta OLT não tem placa GPON.")
            return
        texto = perguntar_texto(
            "Potência nas portas PON",
            "%s - %s.\n\nPotência de saída em dBm pra TODAS as portas PON "
            "(ex.: 3, 5, 7).\nDeixe vazio pra tirar."
            % (eq.nome, quantos(len(placas), "placa GPON", "placas GPON")), parent=self)
        if texto is None:
            return
        texto = texto.strip().replace(",", ".").replace("+", "").replace("dBm", "").strip()
        try:
            valor = float(texto) if texto else None
            if valor is not None and not -40.0 <= valor <= 30.0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Potência inválida", "Digite só o número em dBm (-40 a +30).")
            return
        self._snapshot()
        for placa in placas:
            self.rede.definir_potencia_em_lote(eq_id, placa.id, valor)
        self._marcar_alterado()
        if valor is not None and not self.mostrar_potencia:
            self.acao_alternar_potencia()
        self.atualizar_tudo()

    def _tecla_atalho(self, funcao):
        """Atalho de uma letra so: nao dispara enquanto se digita num campo."""
        def tratar(evento):
            classe = evento.widget.winfo_class() if hasattr(evento.widget, "winfo_class") else ""
            if classe in ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"):
                return
            if not self._no_editor() or not self._evento_na_principal(evento):
                return
            funcao()
        return tratar

    # ---------------- busca, rastreio e pendencias ----------------
    def acao_buscar(self):
        """Ctrl+F (ou Ctrl+L): a busca mora na paleta de comandos."""
        if self.paleta is None:
            self.abrir_paleta()

    def acao_busca_avancada(self):
        if self._janela_busca is not None and self._janela_busca.winfo_exists():
            self._janela_busca.lift()
            self._janela_busca.e_termo.focus_set()
            return
        self._janela_busca = DialogBusca(self, self.rede, self.ir_para)

    def ir_para(self, achado):
        """Leva a vista ate um achado da busca (ou das pendencias) e o destaca."""
        eq_id = achado.get("eq_id")
        chave = achado.get("chave")
        if eq_id and eq_id in self.rede.equipamentos:
            self._selecionar_equipamento(eq_id)
        if chave and chave in (self.cena.portas if self.cena else {}):
            self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                      "porta_num": chave[2]}
            self.atualizar_tudo()
            ponto = self.cena.portas[chave]
            self.centralizar_em(ponto["x"], ponto["y"])
            self.status.config(text="Encontrado: %s" % self.rede.nome_porta(*chave))
        elif eq_id and eq_id in self.rede.equipamentos:
            eq = self.rede.equipamentos[eq_id]
            info = layout_equipamento(eq)
            self.centralizar_em(eq.pos_x + info["largura"] / 2.0,
                                eq.pos_y + min(info["altura"], 300) / 2.0)
            self.status.config(text="Encontrado: %s" % eq.nome)

    def _porta_para_rastrear(self):
        """Usa a porta selecionada no diagrama; se nao tiver, a da arvore."""
        if self.porta_selecionada:
            p = self.porta_selecionada
            return (p["eq_id"], p["modulo_id"], p["porta_num"])
        item = self._item_arvore()
        if item and item[0] == "porta":
            return (item[1], item[2], item[3])
        return None

    def acao_rastrear(self):
        chave = self._porta_para_rastrear()
        if chave is None:
            messagebox.showinfo(
                "Escolha uma porta",
                "Selecione uma porta antes de rastrear:\n\n"
                "- clique numa porta livre no diagrama, ou\n"
                "- escolha a porta na lista de portas da barra lateral, ou\n"
                "- ache pela paleta (Ctrl+K) digitando o cliente ou a porta.")
            return
        self._rastrear_chave(chave)

    def _rastrear_chave(self, chave):
        DialogRastreio(self, self._rede_para_sinal(), chave, self._aplicar_destaque)

    # ---------------- cabos entre locais (B0.48) ----------------
    def _carregar_ligado(self, did):
        cache = getattr(self, "_ligados", None)
        if not isinstance(cache, dict):
            cache = self._ligados = {}
        if did not in cache:
            try:
                cache[did] = self.conexao.abrir(self.documento["cidade"]["id"], did)["conteudo"] \
                    if self.conexao and self.documento else None
            except nuvem.ErroServidor:
                cache[did] = None
        return cache[did]

    def _rede_para_sinal(self):
        """A rede deste diagrama junto com os locais ligados por cabo (pro sinal
        e o rastreio atravessarem). Sem cabo ligado: so este diagrama."""
        if not getattr(self, "documento", None) or not self.conexao or \
                not any(e.enlace for e in self.rede.equipamentos.values()):
            return self.rede
        comp, _ = montar_rede_composta(self.rede.to_dict(), self.documento["id"], self._carregar_ligado)
        return comp

    def _pode_ligar(self, titulo):
        if not self.documento or not self.conexao:
            messagebox.showinfo(titulo, "Abra o diagrama de uma cidade (no servidor) para ligar "
                                        "cabos entre locais.")
            return False
        return True

    @staticmethod
    def _ponta_livre(rede, eq_id, preferida):
        usa = {lado: len([f for f in rede.fusoes.values()
                          if (f.eq_a == eq_id and f.modulo_a == lado) or (f.eq_b == eq_id and f.modulo_b == lado)])
               for lado in ("A", "B")}
        if usa["A"] == 0 and usa["B"] > 0:
            return "A"
        if usa["B"] == 0 and usa["A"] > 0:
            return "B"
        return preferida

    def acao_ligar_cabo(self, eq_id):
        if not self._pode_ligar("Ligar a outro local"):
            return
        eq = self.rede.equipamentos[eq_id]
        cid = self.documento["cidade"]["id"]
        try:
            itens = [i for i in self.conexao.diagramas(cid) if i["id"] != self.documento["id"]]
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Ligar a outro local")
            return
        if not itens:
            messagebox.showinfo("Ligar a outro local", "Não há outro local nesta cidade.")
            return
        d = DialogEscolherLista(self, "Ligar a outro local", "%s vai para qual local?" % eq.nome,
                                [(i["id"], "%-4s %s%s" % (i.get("tipo") or "", i["titulo"],
                                                          "" if i.get("lat") is not None else "   (sem localização)"))
                                 for i in itens])
        if not d.resultado:
            return
        destino = next(i for i in itens if i["id"] == d.resultado)
        try:
            dados = self.conexao.abrir(cid, destino["id"])
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Ligar a outro local")
            return
        outra = Rede.from_dict(dados["conteudo"])
        cands = [e for e in outra.equipamentos.values()
                 if e.is_cabo() and e.num_portas == eq.num_portas and not e.enlace]
        opcoes = [(e.id, "E este: %s" % e.nome) for e in cands] + \
                 [("__novo__", "Criar o cabo lá (%d fibras)" % eq.num_portas)]
        d2 = DialogEscolherLista(self, "Cabo em %s" % destino["titulo"],
                                 "E o mesmo cabo de %d fibras. Já existe lá?" % eq.num_portas, opcoes)
        if not d2.resultado:
            return
        self._tracar_e_ligar(eq, destino, dados, outra,
                             None if d2.resultado == "__novo__" else d2.resultado, [])

    def _tracar_e_ligar(self, eq, destino, dados, outra, cabo_la, inicial):
        aqui, la = self.rede.local, outra.local
        if aqui.get("lat") is None or la.get("lat") is None:
            messagebox.showwarning("Falta a localização",
                                   "Marque no mapa a localização de %s antes de traçar o cabo."
                                   % ((aqui.get("nome") or "este local") if aqui.get("lat") is None
                                      else destino.get("titulo")))
            return
        d = DialogRotaCabo(self, {"lat": aqui["lat"], "lon": aqui["lon"], "tipo": aqui.get("tipo"),
                                  "titulo": aqui.get("nome") or "Este local"},
                           {"lat": la["lat"], "lon": la["lon"], "tipo": la.get("tipo"),
                            "titulo": la.get("nome") or destino.get("titulo")}, inicial)
        if not d.resultado:
            return
        pontos, metros = d.resultado
        cid = self.documento["cidade"]["id"]
        if cabo_la is None or cabo_la not in outra.equipamentos:
            cabo_la = outra.add_equipamento(eq.nome, TIPO_CABO, eq.num_portas,
                                            fibras_por_tubo=eq.fibras_por_tubo).id
        cl = outra.equipamentos[cabo_la]
        saida_aqui = (eq.enlace or {}).get("saida") or self._ponta_livre(self.rede, eq.id, "B")
        saida_la = (cl.enlace or {}).get("saida") or self._ponta_livre(outra, cabo_la, "A")
        titulo_aqui = self.rede.local.get("nome") or self.documento["id"]
        cl.enlace = {"diagrama": self.documento["id"], "cabo": eq.id, "titulo": titulo_aqui,
                     "saida": saida_la, "saida_outro": saida_aqui,
                     "rota": [list(p) for p in reversed(pontos)], "metros": metros}
        try:
            self.conexao.salvar(cid, destino["id"], outra.to_dict(), dados["versao"])
        except nuvem.ErroServidor as erro:
            if erro.status == 409:
                messagebox.showwarning("Ligar a outro local", "Alguém acabou de salvar %s. Tente de novo."
                                       % destino.get("titulo"))
            else:
                self._erro_servidor(erro, "Ligar a outro local")
            return
        self._snapshot()
        eq.enlace = {"diagrama": destino["id"], "cabo": cabo_la,
                     "titulo": la.get("nome") or destino.get("titulo"), "saida": saida_aqui,
                     "saida_outro": saida_la, "rota": pontos, "metros": metros}
        self._ligados = {}
        self._marcar_alterado()
        self.acao_salvar()
        self.atualizar_tudo()
        self.status.config(text="%s ligado a %s (%.0f m, perda %.2f dB)."
                                % (eq.nome, eq.enlace["titulo"], metros, perda_do_enlace(metros)))

    def acao_rota_cabo(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if not eq.enlace or not self._pode_ligar("Rota do cabo"):
            return
        try:
            dados = self.conexao.abrir(self.documento["cidade"]["id"], eq.enlace["diagrama"])
        except nuvem.ErroServidor as erro:
            self._erro_servidor(erro, "Rota do cabo")
            return
        outra = Rede.from_dict(dados["conteudo"])
        destino = {"id": eq.enlace["diagrama"], "titulo": eq.enlace.get("titulo")}
        self._tracar_e_ligar(eq, destino, dados, outra, eq.enlace.get("cabo"), eq.enlace.get("rota") or [])

    def acao_desligar_cabo(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if not eq.enlace or not self._pode_ligar("Desligar o cabo"):
            return
        titulo = eq.enlace.get("titulo") or eq.enlace.get("diagrama")
        if not messagebox.askyesno("Desligar o cabo", "Desligar %s de %s?\n\nA rota no mapa e a ligação "
                                   "saem; as fusões de cada local continuam." % (eq.nome, titulo)):
            return
        cid = self.documento["cidade"]["id"]
        try:
            dados = self.conexao.abrir(cid, eq.enlace["diagrama"])
            outra = Rede.from_dict(dados["conteudo"])
            cl = outra.equipamentos.get(eq.enlace.get("cabo"))
            if cl is not None and cl.enlace and cl.enlace.get("diagrama") == self.documento["id"]:
                cl.enlace = None
                self.conexao.salvar(cid, eq.enlace["diagrama"], outra.to_dict(), dados["versao"])
        except nuvem.ErroServidor as erro:
            if erro.status != 404:
                self._erro_servidor(erro, "Desligar o cabo")
                return
        self._snapshot()
        eq.enlace = None
        self._ligados = {}
        self._marcar_alterado()
        self.acao_salvar()
        self.atualizar_tudo()

    def acao_abrir_outro_lado(self, eq_id):
        eq = self.rede.equipamentos[eq_id]
        if eq.enlace and self.documento:
            self.abrir_diagrama(self.documento["cidade"], eq.enlace["diagrama"])

    def _aplicar_destaque(self, fusoes, arvore=None):
        self.destaque = set(fusoes or ())
        self._arvore_pulso = arvore
        self.atualizar_tudo()
        self.status.config(text="Caminho destacado: %s. "
                                "Esc tira o destaque."
                           % quantos(len(self.destaque), "fusão", "fusões"))
        self._iniciar_pulso()

    def acao_limpar_destaque(self):
        self.destaque = set()
        self._arvore_pulso = None
        self._parar_pulso()
        self.atualizar_tudo()

    # ---- B0.59: pulso de luz no rastreio ----
    PULSO_SEGUNDOS = 2.4       # tempo de uma volta (da porta ate as pontas)
    PULSO_PERDA_APAGA = 24.0   # com essa perda (dB) a luz chega quase apagada

    def _iniciar_pulso(self):
        """Um feixe de luz percorre o caminho rastreado (OLT -> DIO -> cabo ->
        splitter -> CTO), perdendo brilho conforme a perda acumulada em dB."""
        self._parar_pulso()
        arvore = getattr(self, "_arvore_pulso", None)
        if not arvore or not self.destaque or self.cena is None:
            return
        self._pulso_trajetos = trajetos_do_pulso(arvore, self.cena.portas,
                                                 getattr(self.cena, "caminhos", {}))
        if not self._pulso_trajetos:
            return
        self._pulso_t0 = time.time()
        self._pulso_tick()

    def _parar_pulso(self):
        job = getattr(self, "_pulso_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._pulso_job = None
        try:
            self.canvas.delete("pulso")
        except (tk.TclError, AttributeError):
            pass

    def _pulso_tick(self):
        self._pulso_job = None
        if not self.destaque or not getattr(self, "_pulso_trajetos", None):
            return
        try:
            if not self.canvas.winfo_exists():
                return
        except tk.TclError:
            return
        c, t, e = self.canvas, TEMA, self.escala
        dx, dy = -self.cena.minx, -self.cena.miny
        fase = ((time.time() - self._pulso_t0) / self.PULSO_SEGUNDOS) % 1.25
        c.delete("pulso")
        if fase <= 1.0:      # um respiro curto entre uma volta e outra
            for pts in self._pulso_trajetos:
                # rastro: pontinhos atras do feixe, cada vez menores
                for k in range(6, -1, -1):
                    x, y, perda = ponto_do_trajeto(pts, fase - k * 0.012)
                    brilho = max(0.12, 1.0 - perda / self.PULSO_PERDA_APAGA)
                    cor = misturar(t["destaque"], t["fundo"], 1.0 - brilho * (1.0 - k / 7.0))
                    r = max(1.5, (5.5 - k * 0.6) * max(e, 0.45) * (0.55 + 0.45 * brilho))
                    px, py = (x + dx) * e, (y + dy) * e
                    if k == 0:
                        halo = r * 2.2
                        c.create_oval(px - halo, py - halo, px + halo, py + halo, outline="",
                                      fill=misturar(t["destaque"], t["fundo"], 1.0 - 0.35 * brilho),
                                      tags=("pulso",))
                    c.create_oval(px - r, py - r, px + r, py + r, outline="", fill=cor,
                                  tags=("pulso",))
        self._pulso_job = self.after(33, self._pulso_tick)

    def acao_pendencias(self):
        if self._janela_pendencias is not None and self._janela_pendencias.winfo_exists():
            self._janela_pendencias.atualizar()
            self._janela_pendencias.lift()
            return
        self._janela_pendencias = DialogPendencias(
            self, self.rede, self.ir_para,
            lambda: self.acao_relatorio_csv("pendencias"))

    # ---------------- interacao no diagrama ----------------
    def _limpar_selecao(self):
        self.porta_selecionada = None
        self.selecao_lote = []
        self._mostrar_dica("")
        self.atualizar_tudo()

    def _clique_porta(self, chave):
        fusoes = self.rede.fusoes_na_porta(*chave)
        limite = self.rede.limite_porta(*chave)

        if self.porta_selecionada is None:
            if len(fusoes) >= limite:
                nomes = ", ".join(self.rede.nome_porta(*f.outra_ponta(*chave))
                                  for f in fusoes)
                if messagebox.askyesno(
                        "Porta cheia",
                        "%s\n\nJá conectada a: %s\n\nRemover as fusões desta "
                        "porta?  (da pra desfazer com Ctrl+Z)"
                        % (self.rede.nome_porta(*chave), nomes)):
                    self._snapshot()
                    for f in fusoes:
                        self.rede.remover_fusao(f.id)
                    self.destaque = set()
                    self._marcar_alterado()
                    self.atualizar_tudo()
                return "break"
            self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                      "porta_num": chave[2]}
            self._mostrar_dica("%s   \u2192   clique na porta de destino   \u00b7   Esc cancela"
                               % self.rede.nome_porta(*chave))
            self.atualizar_tudo()
            return "break"

        origem = (self.porta_selecionada["eq_id"], self.porta_selecionada["modulo_id"],
                  self.porta_selecionada["porta_num"])
        if self.selecao_lote:
            if chave in self.selecao_lote:
                self._limpar_selecao()
            else:
                self._fundir_lote(chave)
            return "break"
        if origem == chave:
            self._limpar_selecao()
            return "break"
        rotulo = perguntar_texto("Rótulo da fusão",
                                        "Rótulo (opcional, ex.: TX, RX, Cliente 12):",
                                        parent=self)
        if rotulo is None:
            self._limpar_selecao()
            return "break"
        self._snapshot()
        try:
            self.rede.criar_fusao(origem[0], origem[1], origem[2],
                                  chave[0], chave[1], chave[2], rotulo.strip())
            self._marcar_alterado()
        except ValueError as erro:
            self._historico.pop()
            messagebox.showerror("Não foi possível conectar", str(erro))
        self._limpar_selecao()
        return "break"

    def _clique_porta_shift(self, chave):
        """Shift+clique: marca da porta escolhida ate esta (mesmo modulo / lado
        do mesmo equipamento). Depois, um clique na porta de destino funde
        todas em sequencia: 1->1, 2->2..."""
        if self.porta_selecionada is None:
            return self._clique_porta(chave)
        origem = (self.porta_selecionada["eq_id"], self.porta_selecionada["modulo_id"],
                  self.porta_selecionada["porta_num"])
        if origem[:2] != chave[:2]:
            # outro equipamento/modulo: recomeca a selecao daqui
            self._limpar_selecao()
            return self._clique_porta(chave)
        eq = self.rede.equipamentos[chave[0]]
        numeros = sorted(eq.modulos[chave[1]].portas)
        a, b = sorted((origem[2], chave[2]))
        self.selecao_lote = [(chave[0], chave[1], n) for n in numeros if a <= n <= b]
        self.porta_selecionada = {"eq_id": chave[0], "modulo_id": chave[1],
                                  "porta_num": self.selecao_lote[0][2]}
        primeiro, ultimo = self.selecao_lote[0], self.selecao_lote[-1]
        self._mostrar_dica("%d portas marcadas (%s a %s)   \u2192   clique na PRIMEIRA porta de "
                           "destino   \u00b7   Esc cancela"
                           % (len(self.selecao_lote), self.rede.rotulo_porta(*primeiro),
                              self.rede.rotulo_porta(*ultimo)))
        self.atualizar_tudo()
        return "break"

    def _plano_lote(self, destino):
        """[(origem, destino), ...] na ordem, ou levanta ValueError dizendo
        o que impede (falta porta, porta ocupada)."""
        eq = self.rede.equipamentos[destino[0]]
        numeros = [n for n in sorted(eq.modulos[destino[1]].portas) if n >= destino[2]]
        if len(numeros) < len(self.selecao_lote):
            raise ValueError("A partir de %s só existem %s; foram marcadas %d."
                             % (self.rede.nome_porta(*destino), quantos(len(numeros), "porta"),
                                len(self.selecao_lote)))
        pares = [(o, (destino[0], destino[1], n))
                 for o, n in zip(self.selecao_lote, numeros)]
        ocupadas = []
        for o, d in pares:
            if o == d or d in self.selecao_lote:
                raise ValueError("O destino se sobrepõe às portas marcadas.")
            for ponta in (o, d):
                if len(self.rede.fusoes_na_porta(*ponta)) >= self.rede.limite_porta(*ponta):
                    ocupadas.append(self.rede.nome_porta(*ponta))
        if ocupadas:
            raise ValueError("Já estão ocupadas:\n- " + "\n- ".join(ocupadas[:12])
                             + ("\n... e mais %d" % (len(ocupadas) - 12)
                                if len(ocupadas) > 12 else ""))
        return pares

    def _fundir_lote(self, destino):
        try:
            pares = self._plano_lote(destino)
        except ValueError as erro:
            messagebox.showerror("Não dá pra fundir em lote", str(erro))
            return
        primeiro, ultimo = pares[0][1], pares[-1][1]
        rotulo = perguntar_texto(
            "Fundir %d fibras" % len(pares),
            "%d fusões: %s ... até %s.\n\nRótulo (opcional). Use # pra numerar:\n"
            "'Cliente #' vira Cliente 1, Cliente 2..." % (
                len(pares), self.rede.nome_porta(*primeiro), self.rede.nome_porta(*ultimo)),
            parent=self)
        if rotulo is None:
            self._limpar_selecao()
            return
        rotulo = rotulo.strip()
        self._snapshot()
        estado = self._historico[-1]
        try:
            for i, (o, d) in enumerate(pares, 1):
                texto = (formatar_nome_numerado(rotulo, i) if "#" in rotulo else rotulo)
                self.rede.criar_fusao(o[0], o[1], o[2], d[0], d[1], d[2], texto)
        except ValueError as erro:
            # tudo ou nada: volta como estava
            self.rede = Rede.from_dict(json.loads(estado))
            self._historico.pop()
            messagebox.showerror("Não foi possível fundir em lote", str(erro))
            self._limpar_selecao()
            return
        self._marcar_alterado()
        self._limpar_selecao()
        self.status.config(text="%d fusões criadas de uma vez (%s ... %s). Ctrl+Z desfaz todas."
                           % (len(pares), self.rede.rotulo_porta(*pares[0][0]),
                              self.rede.rotulo_porta(*pares[-1][0])))

    def _sobre_porta(self):
        """O item embaixo do mouse e uma porta?"""
        return any(tag.startswith("porta:") for tag in self.canvas.gettags("current"))

    def _cursor_canvas(self):
        """Mao na porta (clicar pra fundir), cruz de mover no resto do
        equipamento, seta comum no vazio."""
        tags = self.canvas.gettags("current")
        if any(t.startswith("porta:") for t in tags):
            cursor = "hand2"
        elif any(t.startswith("eq:") for t in tags):
            cursor = "fleur"
        else:
            cursor = ""
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def _mundo(self, evento):
        """Coordenada do diagrama sob o mouse."""
        minx, miny = self._origem_arraste or (self.cena.minx, self.cena.miny)
        return (self.canvas.canvasx(evento.x) / self.escala + minx,
                self.canvas.canvasy(evento.y) / self.escala + miny)

    def _titulo_press(self, evento, eq_id):
        eq = self.rede.equipamentos.get(eq_id)
        if eq is None or self._sobre_porta():
            return
        self._origem_arraste = (self.cena.minx, self.cena.miny)
        mx, my = self._mundo(evento)
        self._arraste_eq = (eq_id, mx - eq.pos_x, my - eq.pos_y, eq.pos_x, eq.pos_y)
        self.canvas.configure(cursor="fleur")
        return "break"

    def _titulo_motion(self, evento):
        if self._arraste_eq is None:
            return
        eq_id, offx, offy, _, _ = self._arraste_eq
        mx, my = self._mundo(evento)
        self.rede.definir_posicao(eq_id, mx - offx, my - offy)
        if not self._redesenho_pendente:
            # redesenha no maximo ~60 vezes por segundo, nao a cada pixel
            self._redesenho_pendente = True
            self.after(16, self._redesenhar_arraste)
        return "break"

    def _redesenhar_arraste(self):
        self._redesenho_pendente = False
        if self._origem_arraste is None:
            return
        self.cena = montar_cena(self.rede, self.porta_selecionada, destaque=self.destaque,
                                selecao_lote=self.selecao_lote, potencias=self._potencias(),
                                legenda_no_desenho=False)
        # durante o arraste a origem fica parada: senao a vista pularia
        # quando o equipamento passasse da borda do diagrama
        self.cena.minx, self.cena.miny = self._origem_arraste
        self._desenhar_canvas()

    def _titulo_release(self, _evento=None):
        if self._arraste_eq is None:
            return
        eq_id, _, _, x_antes, y_antes = self._arraste_eq
        self._arraste_eq = None
        eq = self.rede.equipamentos.get(eq_id)
        if eq is not None:
            # encaixa numa grade de 10 pra alinhar facil
            eq.pos_x = round(eq.pos_x / 10.0) * 10.0
            eq.pos_y = round(eq.pos_y / 10.0) * 10.0
            moveu = (eq.pos_x, eq.pos_y) != (x_antes, y_antes)
        else:
            moveu = False
        if moveu:
            # guarda o estado de antes do arraste pro Ctrl+Z
            eq.pos_x, eq.pos_y, novo = x_antes, y_antes, (eq.pos_x, eq.pos_y)
            self._snapshot()
            eq.pos_x, eq.pos_y = novo
            self._marcar_alterado()
        # redesenha mantendo a vista no mesmo lugar
        vx = self.canvas.canvasx(0) / self.escala + self._origem_arraste[0]
        vy = self.canvas.canvasy(0) / self.escala + self._origem_arraste[1]
        self._origem_arraste = None
        self.atualizar_tudo()
        total_x = max(self.cena.largura * self.escala, 1)
        total_y = max(self.cena.altura * self.escala, 1)
        self.canvas.xview_moveto(max(0.0, (vx - self.cena.minx) * self.escala / total_x))
        self.canvas.yview_moveto(max(0.0, (vy - self.cena.miny) * self.escala / total_y))
        if moveu:
            self._selecionar_equipamento(eq_id)
        self._cursor_canvas()
        return "break"

    def _fundo_press(self, evento):
        self.canvas.scan_mark(evento.x, evento.y)

    def _fundo_motion(self, evento):
        if self._arraste_eq is not None:
            self._titulo_motion(evento)          # arrastando um equipamento
            return
        self.canvas.scan_dragto(evento.x, evento.y, gain=1)

    def _fundo_release(self, _evento=None):
        if self._arraste_eq is not None:
            self._titulo_release()


# ============================================================================
#  AUTOTESTE (verifica o programa inteiro sem abrir janela)
# ============================================================================

def autoteste(caminho_saida=None):
    """Modo de verificacao: monta a rede de exemplo, exercita as funcoes e
    gera os arquivos, escrevendo um relatorio do que funcionou.

        WaspFiber.exe --autoteste
    """
    import tempfile
    destino = caminho_saida or os.path.join(tempfile.gettempdir(), "waspfiber_autoteste.txt")
    linhas = []
    ok = True
    try:
        rede = rede_exemplo()
        linhas.append("rede de exemplo: %d equipamentos, %d fusões"
                      % (len(rede.equipamentos), len(rede.fusoes)))
        cena = montar_cena(rede)
        linhas.append("diagrama: %d primitivas, %d portas, área %.0fx%.0f"
                      % (len(cena.itens), len(cena.portas), cena.largura, cena.altura))
        pasta = tempfile.mkdtemp(prefix="waspfiber_teste_")
        # (nome, funcao, tamanho minimo aceitavel) - a rede de exemplo nao tem
        # nenhuma pendencia, entao esse CSV sai so com o cabecalho mesmo
        alvos = [
            ("diagrama.pdf", lambda p: escrever_pdf([pagina_do_diagrama(cena)], p), 2000),
            ("diagrama.svg", lambda p: exportar_svg(cena, p), 2000),
            ("relatorio.pdf", lambda p: exportar_relatorio_pdf(rede, cena, p), 5000),
            ("portas.csv", lambda p: exportar_relatorio_csv(rede, p), 1000),
            ("pendencias.csv", lambda p: exportar_pendencias_csv(rede, p), 25),
            ("capacidade.csv", lambda p: exportar_capacidade_csv(rede, p), 100),
            ("rede.wasp.json", lambda p: rede.salvar(p), 1000),
        ]
        for nome, funcao, minimo in alvos:
            caminho = os.path.join(pasta, nome)
            funcao(caminho)
            tamanho = os.path.getsize(caminho)
            linhas.append("%s: %d bytes %s"
                          % (nome, tamanho, "ok" if tamanho >= minimo else "SUSPEITO"))
            ok = ok and tamanho >= minimo
        recarregada = Rede.carregar(os.path.join(pasta, "rede.wasp.json"))
        linhas.append("reabrir json: %d equipamentos, %d fusões"
                      % (len(recarregada.equipamentos), len(recarregada.fusoes)))

        # rastreio: da porta 5 da placa GPON o sinal passa pelo splitter 1x8
        arvore = rastrear_caminho(rede, ("OLT-01", "OLT-01-PLACA-01", 5), 5.0)
        pontas = pontas_finais(arvore)
        destacadas = fusoes_do_rastreio(arvore)
        linhas.append("rastreio: %s, %s no caminho, pior perda %.2f dB"
                      % (quantos(len(pontas), "ponta"), quantos(len(destacadas), "fusão", "fusões"),
                         max((p["perda_acum"] for p in pontas), default=0.0)))
        ok = ok and len(pontas) >= 2 and len(destacadas) >= 3

        # busca
        achados_cliente = buscar(rede, "cliente a")
        achados_eq = buscar(rede, "centro")
        linhas.append("busca: 'cliente a' -> %d achado(s); 'centro' -> %d achado(s)"
                      % (len(achados_cliente), len(achados_eq)))
        ok = ok and achados_cliente and achados_eq

        # duplicar e criar em lote
        copia = rede.duplicar_equipamento("OLT-01")
        em_lote = rede.criar_em_lote("TESTE-##", TIPO_DIO, 3, 1, 12)
        linhas.append("duplicar: '%s' com %d módulo(s) | lote: %s"
                      % (copia.nome, len(copia.modulos),
                         ", ".join(e.nome for e in em_lote)))
        ok = ok and len(copia.modulos) == 2 and len(em_lote) == 3

        # organizar layout (nao pode deixar caixas sobrepostas)
        rede.organizar_layout()
        caixas = sorted(rede.equipamentos.values(), key=lambda e: (e.pos_x, e.pos_y))
        sobreposicao = False
        for i, a in enumerate(caixas):
            for b in caixas[i + 1:]:
                if a.pos_x != b.pos_x:
                    continue
                alt_a = layout_equipamento(a)["altura"]
                if b.pos_y < a.pos_y + alt_a and a.pos_y < b.pos_y + layout_equipamento(b)["altura"]:
                    sobreposicao = True
        linhas.append("organizar layout: %d caixas, sobreposição=%s"
                      % (len(caixas), sobreposicao))
        ok = ok and not sobreposicao

        # pendencias (a copia da OLT nasce sem fusao nenhuma: tem que aparecer)
        # a rede de exemplo nasce limpa: so depois da copia e do lote (acima)
        # e que aparecem equipamentos sem nenhuma fusao
        lista = pendencias(rede)
        tipos = sorted(set(p["tipo"] for p in lista))
        linhas.append("pendências: %d item(ns) - %s" % (len(lista), ", ".join(tipos)))
        ok = ok and any(p["tipo"] == "Sem conexão" for p in lista)
        livres = sum(c["livres"] for c in resumo_capacidade(rede))
        linhas.append("capacidade: %d porta(s) livre(s) na rede de teste" % livres)

        # autosave: gravar, ler de volta e limpar
        salvo = gravar_autosave(rede, "teste")
        lida, info = ler_autosave()
        linhas.append("autosave: gravou=%s releu=%s (%s)"
                      % (salvo, lida is not None and len(lida.fusoes) == len(rede.fusoes),
                         (info or {}).get("quando", "-")))
        ok = ok and salvo and lida is not None
        apagar_autosave()

        linhas.append("tkinter disponível: %s" % (tk.TkVersion,))
        linhas.append("RESULTADO: %s" % ("TUDO OK" if ok else "FALHOU"))
        linhas.append("arquivos de teste em: %s" % pasta)
    except Exception:
        import traceback
        linhas.append("ERRO:\n" + traceback.format_exc())
        ok = False
    texto = "\n".join(linhas) + "\n"
    with open(destino, "w", encoding="utf-8") as fp:
        fp.write(texto)
    try:
        print(texto)
    except Exception:
        pass          # pythonw.exe nao tem console: o arquivo ja tem o resultado
    return ok


def main():
    if "--autoteste" in sys.argv:
        indice = sys.argv.index("--autoteste")
        saida = sys.argv[indice + 1] if len(sys.argv) > indice + 1 else None
        sys.exit(0 if autoteste(saida) else 1)
    ligar_dpi_do_windows()
    aplicar_tema(tema_preferido())
    unica = instancia_unica()          # B1.9: outra janela aberta? cada uma com a sua recuperacao
    app = App()
    instalar_avisos_de_erro(app)       # B1.9: erros vao pro erros.log
    if not unica:
        app.after(600, lambda: messagebox.showinfo(
            APP_NOME, "O WaspFiber já está aberto em outra janela.\n\nEsta também funciona; "
            "só não abra o mesmo diagrama nas duas ao mesmo tempo.", parent=app))
    app.mainloop()


if __name__ == "__main__":
    main()
