// Gráficos em SVG, feitos à mão (sem biblioteca: funcionam sem internet).
//   linhas(el, {x, series, fmtY, corte, extraDica})  -> linhas no tempo, com cruz e dica ao passar o mouse
//                                          (extraDica(i) = html opcional acrescentado na dica do mês i)
//   barras(el, {x, series, fmtY})         -> barras (agrupadas quando há mais de uma série)
// x = lista de rótulos (ex.: "2026-09"); cada série = {nome, cor, valores (alinhados com x; null = sem dado)}.
import { mes, esc } from "./formatos.js";

const MARGEM = { topo: 14, dir: 16, base: 30, esq: 64 };
const ehMes = (s) => /^\d{4}-\d{2}$/.test(s);
const rotuloX = (s) => (ehMes(s) ? mes(s) : s);

function escalaBonita(min, max, alvo = 5) {
  if (min === max) { max = min + 1; }
  const bruto = (max - min) / alvo;
  const pot = 10 ** Math.floor(Math.log10(bruto));
  const passo = [1, 2, 2.5, 5, 10].map((m) => m * pot).find((p) => p >= bruto);
  const ini = Math.floor(min / passo) * passo;
  const fim = Math.ceil(max / passo) * passo;
  const marcas = [];
  for (let v = ini; v <= fim + passo / 2; v += passo) marcas.push(+v.toFixed(10));
  return { ini, fim, marcas };
}

const dica = () => document.getElementById("dica");
export function mostrarDica(evento, html) {
  const d = dica();
  d.innerHTML = html;
  d.classList.add("visivel");
  const r = d.getBoundingClientRect();
  let x = evento.clientX + 16, y = evento.clientY + 12;
  if (x + r.width > innerWidth - 8) x = evento.clientX - r.width - 16;
  if (y + r.height > innerHeight - 8) y = evento.clientY - r.height - 12;
  d.style.left = `${x}px`; d.style.top = `${y}px`;
}
export const esconderDica = () => dica().classList.remove("visivel");

function legenda(series, tipo) {
  if (series.length < 2) return "";
  return `<div class="legenda">${series.map((s) =>
    `<span><i class="${tipo === "barra" ? "barra" : s.tracejado ? "tracejado" : ""}" style="background:${s.cor};color:${s.cor}"></i>${esc(s.nome)}</span>`).join("")}</div>`;
}

function montar(el, desenhar) {
  if (!el) return;            // a tela mudou antes de o gráfico chegar
  el.classList.add("grafico");
  const caixa = document.createElement("div");
  el.innerHTML = "";
  el.append(caixa);
  let largura = 0;
  const obs = new ResizeObserver(() => {
    if (el.clientWidth && el.clientWidth !== largura) { largura = el.clientWidth; desenhar(caixa, largura); }
  });
  obs.observe(el);
}

function linhaDaDica(s, v, fmtY) {
  return `<div class="linha"><span><i style="background:${s.cor}"></i>${esc(s.nome)}</span><b>${fmtY(v)}</b></div>`;
}

// ---------------------------------------------------------------- linhas
export function linhas(el, { x, series, fmtY = String, corte = null, rotuloCorte = "previsão →", altura = 280, extraDica = null }) {
  montar(el, (caixa, W) => {
    const H = altura, m = MARGEM, n = x.length;
    const largPlot = W - m.esq - m.dir, altPlot = H - m.topo - m.base;
    const todos = series.flatMap((s) => s.valores).filter((v) => v !== null && v !== undefined);
    const esc_ = escalaBonita(Math.min(0, ...todos), Math.max(0, ...todos));
    const px = (i) => m.esq + (n === 1 ? largPlot / 2 : (i * largPlot) / (n - 1));
    const py = (v) => m.topo + altPlot - ((v - esc_.ini) / (esc_.fim - esc_.ini)) * altPlot;

    let svg = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img">`;
    svg += `<g class="eixo">`;
    for (const t of esc_.marcas) {
      svg += `<line class="${t === 0 ? "base" : "grade-linha"}" x1="${m.esq}" x2="${W - m.dir}" y1="${py(t)}" y2="${py(t)}"/>`;
      svg += `<text x="${m.esq - 8}" y="${py(t) + 4}" text-anchor="end">${fmtY(t, true)}</text>`;
    }
    const passoX = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(largPlot / 64))));
    x.forEach((r, i) => {
      if (i % passoX === 0) svg += `<text x="${px(i)}" y="${H - 8}" text-anchor="middle">${rotuloX(r)}</text>`;
    });
    svg += `</g>`;
    const ic = corte ? x.indexOf(corte) : -1;
    if (ic >= 0) {
      const xc = px(ic) + (ic < n - 1 ? (px(ic + 1) - px(ic)) / 2 : 0);
      svg += `<line class="corte" x1="${xc}" x2="${xc}" y1="${m.topo}" y2="${m.topo + altPlot}"/>`;
      svg += `<text class="corte-rotulo" x="${xc + 6}" y="${m.topo + 10}">${rotuloCorte}</text>`;
    }
    for (const s of series) {
      let d = "", aberto = false;
      s.valores.forEach((v, i) => {
        if (v === null || v === undefined) { aberto = false; return; }
        d += `${aberto ? "L" : "M"}${px(i).toFixed(1)},${py(v).toFixed(1)}`;
        aberto = true;
      });
      svg += `<path d="${d}" fill="none" stroke="${s.cor}" stroke-width="${s.largura || 2}" stroke-linejoin="round" stroke-linecap="round" ${s.tracejado ? 'stroke-dasharray="5 5"' : ""}/>`;
      if (s.marcadores && n <= 40) {
        s.valores.forEach((v, i) => {
          if (v !== null && v !== undefined) svg += `<circle cx="${px(i)}" cy="${py(v)}" r="3" fill="${s.cor}" stroke="#fff" stroke-width="1.5"/>`;
        });
      }
    }
    svg += `<line class="cruz" x1="0" x2="0" y1="${m.topo}" y2="${m.topo + altPlot}" visibility="hidden"/><g class="pontos"></g>`;
    svg += `<rect x="${m.esq - 10}" y="${m.topo}" width="${largPlot + 20}" height="${altPlot}" fill="transparent"/></svg>`;
    caixa.innerHTML = legenda(series, "linha") + svg;

    const el_svg = caixa.querySelector("svg"), cruz = el_svg.querySelector(".cruz"), pontos = el_svg.querySelector(".pontos");
    el_svg.querySelector("rect").addEventListener("mousemove", (ev) => {
      const r = el_svg.getBoundingClientRect();
      const mx = ((ev.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(n - 1, Math.round(((mx - m.esq) / largPlot) * (n - 1))));
      cruz.setAttribute("x1", px(i)); cruz.setAttribute("x2", px(i)); cruz.setAttribute("visibility", "visible");
      const com = series.filter((s) => s.valores[i] !== null && s.valores[i] !== undefined);
      pontos.innerHTML = com.map((s) => `<circle cx="${px(i)}" cy="${py(s.valores[i])}" r="4.5" fill="${s.cor}" stroke="#fff" stroke-width="2"/>`).join("");
      mostrarDica(ev, `<b>${rotuloX(x[i])}</b>${com.map((s) => linhaDaDica(s, s.valores[i], fmtY)).join("") || "sem dado"}${extraDica ? extraDica(i) || "" : ""}`);
    });
    el_svg.querySelector("rect").addEventListener("mouseleave", () => {
      cruz.setAttribute("visibility", "hidden"); pontos.innerHTML = ""; esconderDica();
    });
  });
}

// ---------------------------------------------------------------- barras
export function barras(el, { x, series, fmtY = String, altura = 260, rotulosX = rotuloX }) {
  montar(el, (caixa, W) => {
    const H = altura, m = MARGEM, n = x.length, k = series.length;
    const largPlot = W - m.esq - m.dir, altPlot = H - m.topo - m.base;
    const todos = series.flatMap((s) => s.valores).filter((v) => v !== null && v !== undefined);
    const esc_ = escalaBonita(Math.min(0, ...todos), Math.max(0, ...todos));
    const py = (v) => m.topo + altPlot - ((v - esc_.ini) / (esc_.fim - esc_.ini)) * altPlot;
    const faixa = largPlot / n;
    const largBarra = Math.min(36, (faixa * 0.72 - 2 * (k - 1)) / k);
    const grupo = largBarra * k + 2 * (k - 1);

    let svg = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img"><g class="eixo">`;
    for (const t of esc_.marcas) {
      svg += `<line class="${t === 0 ? "base" : "grade-linha"}" x1="${m.esq}" x2="${W - m.dir}" y1="${py(t)}" y2="${py(t)}"/>`;
      svg += `<text x="${m.esq - 8}" y="${py(t) + 4}" text-anchor="end">${fmtY(t, true)}</text>`;
    }
    const passoX = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(largPlot / 56))));
    x.forEach((r, i) => {
      if (i % passoX === 0) svg += `<text x="${m.esq + faixa * (i + 0.5)}" y="${H - 8}" text-anchor="middle">${rotulosX(r)}</text>`;
    });
    svg += `</g>`;
    const r4 = Math.min(4, largBarra / 2);
    series.forEach((s, j) => {
      s.valores.forEach((v, i) => {
        if (!v) return;
        const x0 = m.esq + faixa * i + (faixa - grupo) / 2 + j * (largBarra + 2);
        const y0 = py(0), y1 = py(v), alto = Math.abs(y0 - y1);
        const r = Math.min(r4, alto);
        // barra com cantos arredondados só na ponta (a base fica reta, presa no zero)
        const d = v >= 0
          ? `M${x0},${y0}V${y1 + r}Q${x0},${y1} ${x0 + r},${y1}H${x0 + largBarra - r}Q${x0 + largBarra},${y1} ${x0 + largBarra},${y1 + r}V${y0}Z`
          : `M${x0},${y0}V${y1 - r}Q${x0},${y1} ${x0 + r},${y1}H${x0 + largBarra - r}Q${x0 + largBarra},${y1} ${x0 + largBarra},${y1 - r}V${y0}Z`;
        svg += `<path d="${d}" fill="${(s.cores && s.cores[i]) || s.cor}"/>`;
      });
    });
    x.forEach((_, i) => {
      svg += `<rect class="alvo" data-i="${i}" x="${m.esq + faixa * i}" y="${m.topo}" width="${faixa}" height="${altPlot}" fill="transparent"/>`;
    });
    svg += `</svg>`;
    caixa.innerHTML = legenda(series, "barra") + svg;
    caixa.querySelectorAll("rect.alvo").forEach((alvo) => {
      alvo.addEventListener("mousemove", (ev) => {
        const i = +alvo.dataset.i;
        alvo.setAttribute("fill", "rgba(33,68,103,.05)");
        mostrarDica(ev, `<b>${rotulosX(x[i])}</b>${series.map((s) => linhaDaDica(s, s.valores[i], fmtY)).join("")}`);
      });
      alvo.addEventListener("mouseleave", () => { alvo.setAttribute("fill", "transparent"); esconderDica(); });
    });
  });
}

// junta várias listas [{mes, valor}] num eixo x único (meses em ordem)
export function alinhar(listas) {
  const x = [...new Set(listas.flatMap((l) => l.dados.map((d) => d[l.chaveX || "mes"])))].sort();
  return {
    x,
    valores: listas.map((l) => {
      const mapa = new Map(l.dados.map((d) => [d[l.chaveX || "mes"], d[l.campo]]));
      return x.map((k) => (mapa.has(k) ? mapa.get(k) : null));
    }),
  };
}

// cores das séries (as mesmas do estilo.css; validadas para daltonismo)
export const COR = { real: "#2f6ea8", previsao: "#e8702a", terceira: "#b0306a", partes: "#9aa7b8" };
