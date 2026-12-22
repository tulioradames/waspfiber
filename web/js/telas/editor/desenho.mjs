// W1.0: desenho do diagrama em SVG a partir da cena do nucleo (as mesmas
// primitivas que o Canvas do Windows desenha: ret, linha, texto, oval, fluxo).
//
// O mundo (coordenadas da cena) fica num <g> com translate/scale: zoom e
// arraste so mexem no transform, sem redesenhar. Cliques e menus sao
// repassados pelos callbacks (porta, equipamento, fundo).

const NS = "http://www.w3.org/2000/svg";
const ZOOM_MIN = 0.08;
const ZOOM_MAX = 4.0;
const FONTE = '"Segoe UI", system-ui, Arial, sans-serif';
// 1 pt da cena = 4/3 px (o Windows desenha tam * e * 96/72 pixels)
const PT = 4 / 3;

function no(tag, attrs) {
  const n = document.createElementNS(NS, tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, v);
  return n;
}

// medida de texto (em unidades da cena), com a fonte da tela
const tela = document.createElement("canvas").getContext("2d");
const cacheMedida = new Map();
export function medir(s, tam, negrito) {
  const chave = (negrito ? "b" : "n") + tam + "|" + s;
  let w = cacheMedida.get(chave);
  if (w === undefined) {
    tela.font = (negrito ? "600 " : "") + "100px " + FONTE;
    w = tela.measureText(s).width / 100 * tam * PT;
    if (cacheMedida.size > 20000) cacheMedida.clear();
    cacheMedida.set(chave, w);
  }
  return [w, tam * PT * 1.2];
}

function caber(s, limite, tam, negrito) {
  if (medir(s, tam, negrito)[0] <= limite) return s;
  while (s.length > 2 && medir(s + "…", tam, negrito)[0] > limite) s = s.slice(0, -1);
  return s.replace(/[ ·]+$/, "") + "…";
}

/** o mesmo expandir_itens do nucleo, medindo com a fonte do navegador */
function* expandir(itens) {
  for (const it of itens) {
    if (it.t === "fluxo") {
      const tam = it.tam;
      const y = it.y;
      const alt = medir("Hg", tam, false)[1];
      const q = alt * 0.62;
      let x = it.x;
      for (const [texto, quadrado] of [...it.partes].reverse()) {
        if (texto === "|") {
          x -= alt * 0.5;
          yield { t: "linha", pts: [[x, y - alt * 0.45], [x, y + alt * 0.45]], cor: it.cor, lw: 0.6, tags: [] };
          x -= alt * 0.9;
          continue;
        }
        const w = medir(texto, tam, false)[0];
        yield { t: "texto", x, y, s: texto, tam, cor: it.cor, anc: "e", bold: false, tags: [] };
        x -= w;
        if (quadrado) {
          x -= q * 0.6;
          yield { t: "ret", x: x - q, y: y - q / 2, w: q, h: q, fill: quadrado, outline: null, lw: 0, tags: [] };
          x -= q;
        }
        x -= alt * 1.1;
      }
      continue;
    }
    if (it.t === "texto" && it.fundo) {
      const [w, h] = medir(it.s, it.tam, it.bold);
      const x0 = it.x - ({ w: 0, e: w, center: w / 2 })[it.anc];
      const m = h * 0.22;
      yield { t: "ret", x: x0 - m, y: it.y - h / 2 - m * 0.5, w: w + 2 * m, h: h + m,
        fill: it.fundo, outline: null, lw: 0, tags: it.tags };
    }
    yield it;
  }
}

const ANCORA = { w: "start", e: "end", center: "middle" };

export class Desenho {
  /**
   * cb: {porta(k, ev), menuPorta(k, ev), menuEq(id, ev), arrastar(id, x, y, fim),
   *      fusaoSobre(id|null), fundo(ev), zoom(escala)}
   */
  constructor(caixa, cb) {
    this.caixa = caixa;
    this.cb = cb;
    this.escala = 1;
    this.tx = 0;
    this.ty = 0;
    this.cena = null;
    this.svg = no("svg", { class: "desenho-svg", tabindex: "0" });
    const defs = no("defs");
    this.grade = no("pattern", { id: "grade-prancheta", patternUnits: "userSpaceOnUse", width: 100, height: 100 });
    defs.append(this.grade);
    this.svg.append(defs);
    this.fundo = no("rect", { class: "fundo-grade", fill: "url(#grade-prancheta)" });
    this.mundo = no("g");
    this.camadaDesenho = no("g");
    this.camadaAcesa = no("g", { class: "acesa", "pointer-events": "none" });
    this.camadaPulso = no("g", { class: "pulso", "pointer-events": "none" });
    this.mundo.append(this.fundo, this.camadaDesenho, this.camadaAcesa, this.camadaPulso);
    this.svg.append(this.mundo);
    caixa.append(this.svg);
    this._montarGrade();
    this._eventos();
    this.ro = new ResizeObserver(() => this._aplicar());
    this.ro.observe(caixa);
  }

  destruir() {
    this.ro.disconnect();
    this.pararPulso();
  }

  _montarGrade() {
    // grade da prancheta: 20 em 20, a cada 5 uma linha mais forte (tema Prancheta)
    const g = this.grade;
    g.append(no("rect", { width: 100, height: 100, fill: "#f3f5f5" }));
    for (let i = 1; i < 5; i++) {
      g.append(no("path", { d: `M${i * 20} 0V100M0 ${i * 20}H100`, stroke: "#e8edeb", "stroke-width": 0.5, fill: "none" }));
    }
    g.append(no("path", { d: "M0 0V100M0 0H100", stroke: "#dfe6e3", "stroke-width": 0.5, fill: "none" }));
  }

  // ------------------------------------------------------------ desenhar
  /** cena do nucleo -> SVG. manterVista: nao recentraliza */
  desenhar(cena) {
    this.cena = cena;
    const g = no("g");
    this.porEq = new Map();
    if (cena) {
      for (const it of expandir(cena.itens)) {
        const tags = it.tags || [];
        if (tags.includes("grade") || tags.includes("fundo")) continue;
        let n = null;
        if (it.t === "ret") {
          n = no("rect", { x: it.x, y: it.y, width: Math.max(it.w, 0), height: Math.max(it.h, 0),
            fill: it.fill || "none", stroke: it.outline || "none", "stroke-width": it.outline ? it.lw : null });
        } else if (it.t === "linha") {
          const d = it.pts.map((p, i) => (i ? "L" : "M") + (+p[0]).toFixed(1) + " " + (+p[1]).toFixed(1)).join("");
          n = no("path", { d, fill: "none", stroke: it.cor, "stroke-width": it.lw,
            "stroke-dasharray": it.dash ? it.dash.join(" ") : null, "stroke-linejoin": "round" });
        } else if (it.t === "texto") {
          let s = String(it.s);
          if (it.caber) s = caber(s, it.caber, it.tam, it.bold);
          n = no("text", { x: it.x, y: it.y, "font-size": (it.tam * PT).toFixed(2), fill: it.cor,
            "text-anchor": ANCORA[it.anc] || "start", "dominant-baseline": "central",
            "font-weight": it.bold ? "600" : null });
          n.textContent = s;
        } else if (it.t === "oval") {
          n = no("circle", { cx: it.x, cy: it.y, r: it.r, fill: "none", stroke: it.cor, "stroke-width": it.lw });
        }
        if (!n) continue;
        for (const t of tags) {
          if (t.startsWith("porta:")) { n.dataset.p = t.slice(6); n.classList.add("porta"); }
          else if (t.startsWith("eq:")) {
            const id = t.slice(3);
            n.dataset.eq = id;
            if (!this.porEq.has(id)) this.porEq.set(id, []);
            this.porEq.get(id).push(n);
          } else if (t.startsWith("fusao:")) { n.dataset.f = t.slice(6); n.classList.add("fibra"); }
        }
        if (n.dataset.eq && !n.dataset.p) n.classList.add("pega");
        g.append(n);
      }
    }
    this.camadaDesenho.replaceWith(g);
    this.camadaDesenho = g;
    this.camadaAcesa.replaceChildren();
    this._aplicar();
  }

  // ------------------------------------------------------------ vista
  _aplicar() {
    const { clientWidth: w, clientHeight: h } = this.caixa;
    this.svg.setAttribute("width", w);
    this.svg.setAttribute("height", h);
    this.mundo.setAttribute("transform", `translate(${this.tx} ${this.ty}) scale(${this.escala})`);
    // a grade cobre a tela inteira e anda com o desenho
    const x0 = -this.tx / this.escala;
    const y0 = -this.ty / this.escala;
    this.fundo.setAttribute("x", x0 - 100);
    this.fundo.setAttribute("y", y0 - 100);
    this.fundo.setAttribute("width", w / this.escala + 200);
    this.fundo.setAttribute("height", h / this.escala + 200);
    this.svg.classList.toggle("zoom-pequeno", this.escala < 0.45);
    if (this.cb.zoom) this.cb.zoom(this.escala);
  }

  enquadrar() {
    const c = this.cena;
    const { clientWidth: w, clientHeight: h } = this.caixa;
    if (!c || c.largura <= 0 || c.altura <= 0 || !w || !h) { this.escala = 1; this.tx = 0; this.ty = 0; this._aplicar(); return; }
    this.escala = Math.max(ZOOM_MIN, Math.min(w / c.largura, h / c.altura, 2.0));
    this.tx = -c.minx * this.escala + (w - c.largura * this.escala) / 2;
    this.ty = -c.miny * this.escala + Math.max(0, (h - c.altura * this.escala) / 2);
    this._aplicar();
  }

  zoom(fator, ancora = null) {
    const { clientWidth: w, clientHeight: h } = this.caixa;
    const [ax, ay] = ancora || [w / 2, h / 2];
    const nova = Math.max(ZOOM_MIN, Math.min(this.escala * fator, ZOOM_MAX));
    if (Math.abs(nova - this.escala) < 1e-6) return;
    const mx = (ax - this.tx) / this.escala;
    const my = (ay - this.ty) / this.escala;
    this.escala = nova;
    this.tx = ax - mx * nova;
    this.ty = ay - my * nova;
    this._aplicar();
  }

  centralizarEm(x, y) {
    const { clientWidth: w, clientHeight: h } = this.caixa;
    this.tx = w / 2 - x * this.escala;
    this.ty = h / 2 - y * this.escala;
    this._aplicar();
  }

  mundoDe(ev) {
    const r = this.svg.getBoundingClientRect();
    return [(ev.clientX - r.left - this.tx) / this.escala, (ev.clientY - r.top - this.ty) / this.escala];
  }

  // ------------------------------------------------------------ fibras acesas
  acender(ids) {
    const c = this.cena;
    this.camadaAcesa.replaceChildren();
    if (!c) return;
    for (const fid of ids) {
      for (const n of this.camadaDesenho.querySelectorAll(`[data-f="${CSS.escape(fid)}"]`)) {
        if (n.tagName !== "path") continue;
        this.camadaAcesa.append(no("path", { d: n.getAttribute("d"), fill: "none", stroke: "#e8590c",
          "stroke-width": Math.max(4 / Math.max(this.escala, 0.3), 2.5), "stroke-linejoin": "round", opacity: 0.9 }));
      }
      const f = c.fusoes[fid];
      if (!f) continue;
      for (const k of [f.a, f.b]) {
        const p = c.portas[k];
        if (p) this.camadaAcesa.append(no("circle", { cx: p.x, cy: p.y, r: 14, fill: "none", stroke: "#e8590c", "stroke-width": 2 }));
      }
    }
  }

  apagar() { this.camadaAcesa.replaceChildren(); }

  // ------------------------------------------------------------ pulso do rastreio
  iniciarPulso(trajetos) {
    this.pararPulso();
    if (!trajetos || !trajetos.length) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t0 = performance.now();
    const quadro = (agora) => {
      const fase = ((agora - t0) / 2400) % 1.25;
      this.camadaPulso.replaceChildren();
      if (fase <= 1) {
        const e = Math.max(this.escala, 0.45);
        for (const pts of trajetos) {
          for (let k = 6; k >= 0; k--) {
            const [x, y, perda] = pontoDoTrajeto(pts, fase - k * 0.012);
            const brilho = Math.max(0.12, 1 - perda / 24);
            const r = Math.max(1.5, (5.5 - k * 0.6) * e * (0.55 + 0.45 * brilho)) / this.escala;
            if (k === 0) this.camadaPulso.append(no("circle", { cx: x, cy: y, r: r * 2.2, fill: "#e8590c", opacity: 0.35 * brilho }));
            this.camadaPulso.append(no("circle", { cx: x, cy: y, r, fill: "#e8590c", opacity: brilho * (1 - k / 7) }));
          }
        }
      }
      this._pulso = requestAnimationFrame(quadro);
    };
    this._pulso = requestAnimationFrame(quadro);
  }

  pararPulso() {
    if (this._pulso) cancelAnimationFrame(this._pulso);
    this._pulso = null;
    this.camadaPulso.replaceChildren();
  }

  // ------------------------------------------------------------ eventos
  _eventos() {
    const svg = this.svg;
    let arraste = null;       // {tipo: "vista"|"eq", ...}
    svg.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      const fator = ev.ctrlKey ? Math.exp(-ev.deltaY / 200) : (ev.deltaY < 0 ? 1.2 : 1 / 1.2);
      this.zoom(fator, [ev.clientX - r.left, ev.clientY - r.top]);
    }, { passive: false });

    svg.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      const alvo = ev.target.closest ? ev.target : null;
      const porta = alvo && alvo.closest("[data-p]");
      if (porta) {
        ev.preventDefault();
        this.cb.porta(porta.dataset.p, ev);
        return;
      }
      const eq = alvo && alvo.closest("[data-eq]");
      if (eq) {
        const id = eq.dataset.eq;
        const caixa = this.cena && this.cena.caixas[id];
        if (!caixa) return;
        const [mx, my] = this.mundoDe(ev);
        arraste = { tipo: "eq", id, offx: mx - caixa[0], offy: my - caixa[1], x0: caixa[0], y0: caixa[1],
          sx: ev.clientX, sy: ev.clientY, moveu: false, dx: 0, dy: 0 };
      } else {
        arraste = { tipo: "vista", sx: ev.clientX, sy: ev.clientY, tx: this.tx, ty: this.ty, moveu: false };
      }
      svg.setPointerCapture(ev.pointerId);
      svg.focus({ preventScroll: true });
    });

    svg.addEventListener("pointermove", (ev) => {
      if (!arraste) {
        const f = ev.target.closest && ev.target.closest("[data-f]");
        const p = ev.target.closest && ev.target.closest("[data-p]");
        let ids = null;
        if (f) ids = [f.dataset.f];
        else if (p && this.cena && this.cena.portas[p.dataset.p] && this.cena.portas[p.dataset.p].f.length) ids = this.cena.portas[p.dataset.p].f;
        const chave = ids ? ids.join(",") : null;
        if (chave !== this._acesas) {
          this._acesas = chave;
          if (ids) this.acender(ids); else this.apagar();
          this.cb.fusaoSobre(ids);
        }
        svg.classList.toggle("sobre-porta", !!p);
        svg.classList.toggle("sobre-eq", !p && !!(ev.target.closest && ev.target.closest("[data-eq]")));
        return;
      }
      const dx = ev.clientX - arraste.sx;
      const dy = ev.clientY - arraste.sy;
      if (!arraste.moveu && Math.hypot(dx, dy) < 3) return;
      arraste.moveu = true;
      if (arraste.tipo === "vista") {
        this.tx = arraste.tx + dx;
        this.ty = arraste.ty + dy;
        this._aplicar();
      } else {
        const [mx, my] = this.mundoDe(ev);
        const x = mx - arraste.offx;
        const y = my - arraste.offy;
        // mostra na hora (a caixa anda); as fibras vem quando o nucleo redesenha
        const ddx = x - arraste.x0;
        const ddy = y - arraste.y0;
        for (const n of this.porEq.get(arraste.id) || []) n.setAttribute("transform", `translate(${ddx} ${ddy})`);
        arraste.x = x;
        arraste.y = y;
        this.cb.arrastar(arraste.id, x, y, false);
      }
    });

    const soltar = (ev) => {
      if (!arraste) return;
      const a = arraste;
      arraste = null;
      try { svg.releasePointerCapture(ev.pointerId); } catch { /* */ }
      if (a.tipo === "eq" && a.moveu) this.cb.arrastar(a.id, a.x, a.y, true);
      else if (a.tipo === "eq" && !a.moveu) this.cb.cliqueEq && this.cb.cliqueEq(a.id, ev);
      else if (a.tipo === "vista" && !a.moveu) this.cb.fundo && this.cb.fundo(ev);
    };
    svg.addEventListener("pointerup", soltar);
    svg.addEventListener("pointercancel", soltar);
    svg.addEventListener("pointerleave", () => { if (!arraste) { this.apagar(); this._acesas = null; this.cb.fusaoSobre(null); } });

    svg.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      const p = ev.target.closest && ev.target.closest("[data-p]");
      if (p) return this.cb.menuPorta(p.dataset.p, ev);
      const eq = ev.target.closest && ev.target.closest("[data-eq]");
      if (eq) return this.cb.menuEq(eq.dataset.eq, ev);
      if (this.cb.menuFundo) this.cb.menuFundo(ev);
    });
  }
}

export function pontoDoTrajeto(pts, fracao) {
  const trechos = [];
  let total = 0;
  for (let i = 1; i < pts.length; i++) {
    const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    trechos.push(d);
    total += d;
  }
  let falta = total * Math.max(0, Math.min(1, fracao));
  for (let i = 1; i < pts.length; i++) {
    const d = trechos[i - 1];
    if (d > 0 && falta <= d) {
      const k = falta / d;
      const a = pts[i - 1];
      const b = pts[i];
      return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, b[2]];
    }
    falta -= d;
  }
  return pts[pts.length - 1];
}
