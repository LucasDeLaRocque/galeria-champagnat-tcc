// Visão geral: como a loja vende. Faturamento (com o ano à escolha), produtos e categorias,
// dias e horários de maior movimento e o ranking dos vendedores.
import { api } from "../api.js";
import { moeda, moedaCurta, numero, pct, mes, esc, data } from "../formatos.js";
import { tabela, chipClasse, opcoes } from "../comum.js";
import { barras, linhas, COR } from "../graficos.js";

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];
const COR_PARCIAL = "#a9c3de";
const NOME_METRICA = { faturamento: "Faturamento", unidades: "Unidades vendidas", margem_valor: "Margem (R$)",
                       margem_pct: "Margem (%)", pedidos: "Pedidos" };
const NOME_PERIODO = { todos: "Ano todo", volta: "Volta às aulas (dez a fev)", resto: "Mar a nov" };

// o ano e o período escolhidos valem para todas as seções (e são lembrados entre as visitas)
const filtro = (() => {
  try { return { ano: "todos", periodo: "todos", ...JSON.parse(localStorage.getItem("galeria.visao") || "{}") }; }
  catch { return { ano: "todos", periodo: "todos" }; }
})();
const guardar = () => { try { localStorage.setItem("galeria.visao", JSON.stringify(filtro)); } catch { /* sem armazenamento */ } };

let anosCache = null;
const anos = async () => (anosCache ||= await api("/api/visao/anos"));

// barra de filtros: ano (select) e período (botões)
async function barraFiltros(el, { periodo = true, extra = "" }, aoMudar) {
  const { anos: lista } = await anos();
  el.innerHTML = `<div class="barra">
      <label>Ano <select class="campo" data-f="ano">
        <option value="todos">Todos os anos</option>
        ${[...lista].reverse().map((a) => `<option value="${a.ano}" ${a.ano === filtro.ano ? "selected" : ""}>${a.ano}${a.parcial ? " (incompleto)" : ""}</option>`).join("")}
      </select></label>
      ${periodo ? `<div class="segmento" role="group" aria-label="Período">${Object.entries(NOME_PERIODO).map(([k, n]) =>
        `<button data-p="${k}" class="${filtro.periodo === k ? "ativa" : ""}">${n}</button>`).join("")}</div>` : ""}
      ${extra}
    </div>`;
  el.querySelector('[data-f="ano"]').value = filtro.ano;
  el.querySelector('[data-f="ano"]').addEventListener("change", (e) => { filtro.ano = e.target.value; guardar(); aoMudar(); });
  el.querySelectorAll("[data-p]").forEach((b) => b.addEventListener("click", () => {
    filtro.periodo = b.dataset.p; guardar();
    el.querySelectorAll("[data-p]").forEach((x) => x.classList.toggle("ativa", x === b));
    aoMudar();
  }));
}

const textoPeriodo = () => `${filtro.ano === "todos" ? "todos os anos" : filtro.ano}${filtro.periodo !== "todos" ? " · " + NOME_PERIODO[filtro.periodo].toLowerCase() : ""}`;

// ===================================================================== faturamento
async function secaoFaturamento(el) {
  el.innerHTML = `<div id="barra"></div><div id="corpo" style="display:contents"></div>`;
  const corpo = el.querySelector("#corpo");
  const desenhar = async () => {
    corpo.innerHTML = `<div class="carregando">Carregando…</div>`;
    const ano = filtro.ano;
    const [f, top, cats] = await Promise.all([
      api("/api/visao/faturamento", { ano }),
      api("/api/visao/produtos", { ano, n: 5, metrica: "faturamento" }),
      api("/api/visao/categorias", { ano, n: 8 })]);
    const t = f.total, todos = f.ano === "todos", a = f.acumulado;
    const ultima = data(f.ultima_venda);
    const varA = a.variacao === null ? "" : `<span class="variacao ${a.variacao >= 0 ? "bom" : "ruim"}">${a.variacao >= 0 ? "▲" : "▼"} ${pct(Math.abs(a.variacao))}
      <span style="font-weight:400;color:var(--mudo)">vs. ${a.ano - 1}</span></span>`;
    const periodoTxt = todos ? `${mes(f.serie[0].chave + "-12", true)} a ${ultima}`
      : f.serie.some((r) => r.parcial) ? `jan a ${ultima}` : `jan a dez/${f.ano}`;

    corpo.innerHTML = `
      <div class="grade c5">
        <div class="bloco"><span class="rotulo">Faturamento líquido</span><span class="valor">${moedaCurta(t.faturamento)}</span>
          <span class="detalhe">${periodoTxt} · vendas − devoluções</span></div>
        <div class="bloco"><span class="rotulo">Margem bruta</span><span class="valor">${pct(t.margem)}</span>
          <span class="detalhe">valor − custo, só itens com custo confiável</span></div>
        <div class="bloco"><span class="rotulo">Pedidos finalizados</span><span class="valor">${numero(t.pedidos)}</span>
          <span class="detalhe">ticket médio ${moeda(t.ticket, 2)}</span></div>
        <div class="bloco"><span class="rotulo">Acumulado ${a.ano}</span><span class="valor">${moedaCurta(a.valor)}</span>
          ${varA}<span class="detalhe">de 1º/jan a ${a.ate.split("-").reverse().join("/").slice(0, 5)}</span></div>
        <div class="bloco"><span class="rotulo">Clientes identificados</span><span class="valor">${numero(f.clientes)}</span>
          <span class="detalhe">clientes diferentes com CPF, no balcão</span></div>
      </div>
      <article class="cartao">
        <header><div><h2>${todos ? "Faturamento por ano" : `Faturamento mês a mês em ${f.ano}`}</h2>
          <p>${todos ? "Barras claras = anos incompletos (2016 só tem dezembro; o último ano vai até " + ultima + "). Escolha um ano para ver mês a mês."
                     : `Em cinza, o mesmo mês de ${+f.ano - 1}. ${f.serie.some((r) => r.parcial) ? "A barra clara é um mês ainda incompleto." : ""}`}</p></div></header>
        <div id="graf"></div>
      </article>
      <details class="abre"><summary>Ver os números ${todos ? "por ano" : "mês a mês"} <span>· lojas, devoluções, pedidos, ticket e margem</span></summary>
        <div class="dentro" id="tab"></div></details>
      <div class="grade c2">
        <article class="cartao"><header><div><h2>Produtos que mais faturaram</h2><p>${esc(textoPeriodo().split(" · ")[0])}</p></div>
          <a href="#/produto/ranking" style="font-weight:600">ranking completo →</a></header><div id="top"></div></article>
        <article class="cartao"><header><div><h2>Categorias que mais faturaram</h2><p>${esc(textoPeriodo().split(" · ")[0])}</p></div>
          <a href="#/produto/ranking" style="font-weight:600">ver mais →</a></header><div id="cats"></div></article>
      </div>`;

    // gráfico
    const fmt = (v, eixo) => (eixo ? moedaCurta(v) : moeda(v));
    if (todos) {
      barras(corpo.querySelector("#graf"), {
        x: f.serie.map((r) => r.chave), rotulosX: (s) => s, fmtY: fmt, altura: 300,
        series: [{ nome: "Faturamento líquido", cor: COR.real, valores: f.serie.map((r) => r.faturamento),
                   cores: f.serie.map((r) => (r.parcial ? COR_PARCIAL : COR.real)) }],
      });
    } else {
      const porMes = Object.fromEntries(f.serie.map((r) => [r.chave.slice(5), r]));
      const x = MESES.map((_, i) => String(i + 1).padStart(2, "0"));
      barras(corpo.querySelector("#graf"), {
        x, rotulosX: (s) => MESES[+s - 1], fmtY: fmt, altura: 300,
        series: [
          { nome: f.ano, cor: COR.real, valores: x.map((m) => porMes[m]?.faturamento ?? null),
            cores: x.map((m) => (porMes[m]?.parcial ? COR_PARCIAL : COR.real)) },
          { nome: String(+f.ano - 1), cor: COR.partes, valores: f.anterior_por_mes },
        ],
      });
    }

    // tabela (dentro do bloco que abre e fecha)
    const linhasTab = [...f.serie, { ...t, chave: "Total", total: true }];
    corpo.querySelector("#tab").innerHTML = tabela([
      { titulo: todos ? "Ano" : "Mês", html: (r) => (r.total ? "<b>Total</b>" : todos ? r.chave + (r.parcial ? " *" : "") : mes(r.chave, true) + (r.parcial ? " *" : "")) },
      { titulo: "Faturamento líquido", n: 1, html: (r) => `<b>${moeda(r.faturamento, 2)}</b>` },
      { titulo: "Loja 1", n: 1, html: (r) => moeda(r.loja1) },
      { titulo: "Loja 2", n: 1, html: (r) => moeda(r.loja2) },
      { titulo: "Devoluções", n: 1, html: (r) => moeda(r.devolucoes) },
      { titulo: "Pedidos", n: 1, html: (r) => numero(r.pedidos) },
      { titulo: "Ticket médio", n: 1, html: (r) => moeda(r.ticket, 2) },
      { titulo: "Margem", n: 1, html: (r) => pct(r.margem) },
      { titulo: todos ? "Var. a/a" : `vs. ${+f.ano - 1}`, n: 1, html: (r) => (r.variacao === null || r.variacao === undefined ? "—"
        : `<span class="variacao ${r.variacao >= 0 ? "bom" : "ruim"}">${r.variacao >= 0 ? "+" : "−"}${pct(Math.abs(r.variacao))}</span>`) },
    ], linhasTab) + `<p class="explica" style="margin-top:10px">* incompleto. Faturamento líquido = vendas − devoluções;
      somando as devoluções de volta, chega-se ao valor vendido do relatório de profiling.</p>`;

    // destaques
    corpo.querySelector("#top").innerHTML = tabela([
      { titulo: "Produto", html: (r) => `<a href="#/produto/${r.cod_previsao}" class="desc" style="text-decoration:none">${esc(r.descricao)}</a><div class="cod">${esc((r.categoria || "").trim().toLowerCase())}</div>` },
      { titulo: "Faturamento", n: 1, html: (r) => moeda(r.faturamento) },
      { titulo: "Unidades", n: 1, html: (r) => numero(r.unidades) },
      { titulo: "Margem", n: 1, html: (r) => pct(r.margem_pct) },
    ], top.itens);
    const maxCat = Math.max(...cats.itens.map((c) => c.faturamento));
    corpo.querySelector("#cats").innerHTML = `<div class="barras-h">${cats.itens.map((c) => `<div class="item">
        <span>${esc(c.categoria.toLowerCase())}</span>
        <div class="trilho"><div class="preenche" style="width:${(c.faturamento / maxCat) * 100}%"></div></div>
        <b class="num" title="${moeda(c.faturamento)}">${moedaCurta(c.faturamento)}</b></div>`).join("")}</div>`;
  };
  await barraFiltros(el.querySelector("#barra"), { periodo: false }, desenhar);
  await desenhar();
}

// ===================================================================== produtos e categorias
function sparkline(serie, campo) {
  const v = serie.map((x) => x[campo] || 0);
  if (!v.length) return "";
  const max = Math.max(...v) || 1, W = 240, H = 90, n = v.length;
  const px = (i) => (n === 1 ? W / 2 : (i * W) / (n - 1));
  const py = (y) => H - 6 - (y / max) * (H - 16);
  const linha = v.map((y, i) => `${i ? "L" : "M"}${px(i).toFixed(1)},${py(y).toFixed(1)}`).join("");
  const id = "g" + Math.random().toString(36).slice(2, 8);
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fcbe31" stop-opacity=".55"/>
      <stop offset="1" stop-color="#fcbe31" stop-opacity="0"/></linearGradient></defs>
    <path d="${linha}L${W},${H}L0,${H}Z" fill="url(#${id})"/>
    <path d="${linha}" fill="none" stroke="#fcbe31" stroke-width="2.2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}

function vitrine(top, metrica) {
  if (!top.length) return "";
  const campo = metrica === "unidades" ? "unidades" : "faturamento";
  const periodoSerie = filtro.ano === "todos" ? "últimos 36 meses" : `${filtro.ano}${filtro.periodo !== "todos" ? ", " + NOME_PERIODO[filtro.periodo].toLowerCase() : ""}`;
  return `<div class="cab-vitrine"><div><h2>Os 5 primeiros</h2>
      <p>Por ${NOME_METRICA[metrica].toLowerCase()} · ${esc(textoPeriodo())} · linha = ${campo === "unidades" ? "unidades" : "faturamento"} mês a mês (${esc(periodoSerie)})</p></div></div>
    <div class="cartas">${top.map((r, i) => `
      <a class="carta" href="#/produto/${r.cod_previsao}">
        <div class="ilus"><span class="pos">${String(i + 1).padStart(2, "0")}</span>
          <span class="pct">${pct(r.participacao)} do total</span>${sparkline(r.serie || [], campo)}</div>
        <h3>${esc(r.descricao)}</h3>
        <p><b>${moeda(r.faturamento)}</b> · ${numero(r.unidades)} un. · margem ${pct(r.margem_pct, 0)}<br>${esc((r.categoria || "").trim().toLowerCase())}</p>
      </a>`).join("")}</div>`;
}

async function secaoProdutos(el) {
  const s = { metrica: "faturamento", n: 20, categoria: "" };
  const filtros = await api("/api/filtros");
  el.innerHTML = `<div id="barra"></div>
    <section class="vitrine" id="vitrine"></section>
    <article class="cartao"><header><div><h2>Ranking de produtos</h2><p id="sub-p"></p></div>
      <div class="filtros">
        <select class="campo" id="metrica">${Object.entries(NOME_METRICA).map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
        <select class="campo" id="n">${[5, 10, 20, 50].map((n) => `<option ${n === s.n ? "selected" : ""}>${n}</option>`).join("")}</select>
        <select class="campo" id="cat">${opcoes(filtros.categorias, "", "Todas as categorias")}</select>
      </div></header><div id="prod"></div></article>
    <article class="cartao"><header><div><h2>Categorias</h2><p id="sub-c"></p></div></header><div id="cats"></div></article>`;
  const desenhar = async () => {
    const q = { ano: filtro.ano, periodo: filtro.periodo, metrica: s.metrica };
    const [p, c] = await Promise.all([api("/api/visao/produtos", { ...q, n: s.n, categoria: s.categoria }),
                                      api("/api/visao/categorias", { ...q, n: 40 })]);
    el.querySelector("#sub-p").textContent = `Ordenado por ${NOME_METRICA[s.metrica].toLowerCase()} · ${textoPeriodo()}`
      + (s.metrica === "margem_pct" ? " · só produtos com pelo menos R$ 300 vendidos" : "");
    el.querySelector("#sub-c").textContent = `Ordenado por ${NOME_METRICA[s.metrica].toLowerCase()} · ${textoPeriodo()}`;
    const colunas = (nomeCol, lista) => { const maxP = Math.max(...lista.map((r) => r.participacao || 0)) || 1; return [
      { titulo: "#", html: (r) => `<span class="ranking-num ${r._i < 3 ? "top" : ""}">${r._i + 1}</span>` },
      nomeCol,
      { titulo: "Faturamento", n: 1, html: (r) => moeda(r.faturamento) },
      { titulo: "% do total", n: 1, html: (r) => `<span class="barrinha" style="justify-content:flex-end"><i style="width:${Math.max(2, (r.participacao / maxP) * 60)}px"></i>${pct(r.participacao)}</span>` },
      { titulo: "Unidades", n: 1, html: (r) => numero(r.unidades) },
      { titulo: "Pedidos", n: 1, html: (r) => numero(r.pedidos) },
      { titulo: "Margem (R$)", n: 1, html: (r) => moeda(r.margem_valor) },
      { titulo: "Margem (%)", n: 1, html: (r) => pct(r.margem_pct) },
    ]; };
    el.querySelector("#vitrine").innerHTML = vitrine(p.itens.slice(0, 5), s.metrica);
    el.querySelector("#prod").innerHTML = tabela(colunas(
      { titulo: "Produto", html: (r) => `<a href="#/produto/${r.cod_previsao}" class="desc" style="text-decoration:none">${esc(r.descricao)}</a><div class="cod">${r.cod_previsao} · ${esc((r.categoria || "").trim().toLowerCase())}</div>` }, p.itens),
      p.itens.map((r, i) => ({ ...r, _i: i })));
    el.querySelector("#cats").innerHTML = tabela(colunas(
      { titulo: "Categoria", html: (r) => `<b>${esc(r.categoria)}</b><div class="cod">${numero(r.produtos)} produtos</div>` }, c.itens),
      c.itens.map((r, i) => ({ ...r, _i: i })));
  };
  ["metrica", "n", "cat"].forEach((id) => el.querySelector("#" + id).addEventListener("change", (e) => {
    s[id === "cat" ? "categoria" : id] = id === "n" ? +e.target.value : e.target.value; desenhar();
  }));
  await barraFiltros(el.querySelector("#barra"), {}, desenhar);
  await desenhar();
}

// ===================================================================== dias e horários
function corCalor(t) {
  const a = [238, 244, 250], b = [31, 78, 121], k = Math.pow(t, 0.8);
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * k)).join(",")})`;
}

async function secaoHorarios(el) {
  el.innerHTML = `<div id="barra"></div><div id="corpo" style="display:contents"></div>`;
  const corpo = el.querySelector("#corpo");
  const desenhar = async () => {
    const { anos: lista } = await anos();
    const h = await api("/api/visao/horarios", { ano: filtro.ano, periodo: filtro.periodo });
    const horas = [...new Set(h.grade.map((g) => g.hora))].sort((a, b) => a - b).filter((x) => x >= 7 && x <= 19);
    const dias = [...new Set(h.grade.map((g) => g.dia_semana))].sort();
    const mapa = new Map(h.grade.map((g) => [`${g.dia_semana}-${g.hora}`, g]));
    const max = Math.max(...h.grade.filter((g) => horas.includes(g.hora)).map((g) => g.pedidos));
    const pico = h.grade.reduce((a, g) => (g.pedidos > (a?.pedidos || 0) ? g : a), null);
    const melhorDia = [...h.media_por_dia].sort((a, b) => b.media_pedidos - a.media_pedidos)[0];
    const volta = filtro.periodo === "volta";
    // ano da temporada: o escolhido, ou a última com fevereiro completo
    const anoTemp = filtro.ano !== "todos" ? +filtro.ano : +lista.filter((a) => a.ate >= `${a.ano}-02`).at(-1).ano;

    corpo.innerHTML = `
      <div class="grade c3">
        <div class="bloco"><span class="rotulo">Horário de pico</span><span class="valor">${pico ? `${DIAS[pico.dia_semana]}, ${pico.hora}h` : "—"}</span>
          <span class="detalhe">${pico ? `${numero(pico.pedidos)} pedidos nesse horário (${pct(pico.pedidos / h.total_pedidos)} do total)` : ""}</span></div>
        <div class="bloco"><span class="rotulo">Dia mais movimentado</span><span class="valor">${melhorDia ? DIAS[melhorDia.dia_semana] : "—"}</span>
          <span class="detalhe">${melhorDia ? `${numero(melhorDia.media_pedidos)} pedidos por dia aberto, em média` : ""}</span></div>
        <div class="bloco"><span class="rotulo">Pedidos no período</span><span class="valor">${numero(h.total_pedidos)}</span>
          <span class="detalhe">${esc(textoPeriodo())}</span></div>
      </div>
      <article class="cartao"><header><div><h2>Mapa de movimento: dia da semana × hora</h2>
        <p>Número de pedidos finalizados em cada hora, pela hora gravada no sistema quando o pedido foi finalizado. Quanto mais escuro, mais movimento.</p></div></header>
        <div class="mapa-caixa"><div class="mapa" style="grid-template-columns: 44px repeat(${horas.length}, minmax(30px, 1fr))">
          <span></span>${horas.map((x) => `<span class="cab">${x}h</span>`).join("")}
          ${dias.map((d) => `<span class="dia">${DIAS[d]}</span>${horas.map((x) => {
            const g = mapa.get(`${d}-${x}`), v = g?.pedidos || 0, t = max ? v / max : 0;
            return `<span class="cel" data-d="${d}" data-h="${x}" style="background:${corCalor(t)};color:${t > 0.55 ? "#fff" : "var(--texto-2)"}">${v ? (v >= 1000 ? (v / 1000).toFixed(1).replace(".", ",") + "k" : v) : ""}</span>`;
          }).join("")}`).join("")}
        </div></div>
        <div class="escala">menos <i></i> mais pedidos</div>
      </article>
      <div class="grade c2">
        <article class="cartao"><header><div><h2>Média de pedidos por dia da semana</h2><p>Por dia em que a loja vendeu.</p></div></header><div id="g-dia"></div></article>
        <article class="cartao"><header><div><h2>Pedidos por hora</h2><p>Soma do período.</p></div></header><div id="g-hora"></div></article>
      </div>
      ${volta ? `<article class="cartao"><header><div><h2>Volta às aulas ${anoTemp}, dia a dia</h2>
          <p>Faturamento de cada dia de dez/${anoTemp - 1} a fev/${anoTemp}, comparado com a temporada anterior (alinhada pelo dia).</p></div></header>
          <div id="g-temp"></div></article>
        <article class="cartao"><header><div><h2>Produtos mais vendidos na volta às aulas</h2><p>Em unidades · ${esc(textoPeriodo())}</p></div></header>
          <div id="t-temp"></div></article>` : ""}`;

    corpo.querySelectorAll(".cel").forEach((c) => {
      const g = mapa.get(`${c.dataset.d}-${c.dataset.h}`);
      c.title = g ? `${DIAS[g.dia_semana]}, ${g.hora}h: ${numero(g.pedidos)} pedidos · ${moeda(g.valor)}` : "sem pedidos";
    });
    barras(corpo.querySelector("#g-dia"), {
      x: h.media_por_dia.map((d) => String(d.dia_semana)), rotulosX: (s) => DIAS[+s], fmtY: (v) => numero(v, 1), altura: 220,
      series: [{ nome: "Pedidos por dia", cor: COR.real, valores: h.media_por_dia.map((d) => d.media_pedidos) }],
    });
    const ph = h.por_hora.filter((x) => x.hora >= 7 && x.hora <= 19);
    barras(corpo.querySelector("#g-hora"), {
      x: ph.map((x) => String(x.hora)), rotulosX: (s) => `${s}h`, fmtY: (v) => numero(v), altura: 220,
      series: [{ nome: "Pedidos", cor: COR.real, valores: ph.map((x) => x.pedidos) }],
    });
    if (volta) {
      const t = await api("/api/visao/temporada", { ano: anoTemp });
      const idx = (lista_) => Object.fromEntries(lista_.map((d) => [d.data.slice(5), d]));
      // alinha pelo dia do calendário (01/12 ... 28/02)
      const dias_ = [...new Set([...t.anterior, ...t.atual].map((d) => d.data.slice(5)))]
        .sort((a, b) => ((a < "06" ? "1" : "0") + a).localeCompare((b < "06" ? "1" : "0") + b));
      const A = idx(t.atual), B = idx(t.anterior);
      linhas(corpo.querySelector("#g-temp"), {
        x: dias_.map((d) => `${d.slice(3)}/${d.slice(0, 2)}`), fmtY: (v, eixo) => (eixo ? moedaCurta(v) : moeda(v)), altura: 280,
        series: [{ nome: `${anoTemp}`, cor: COR.real, valores: dias_.map((d) => A[d]?.faturamento ?? null) },
                 { nome: `${anoTemp - 1}`, cor: COR.partes, valores: dias_.map((d) => B[d]?.faturamento ?? null) }],
      });
      const top = await api("/api/visao/produtos", { ano: filtro.ano, periodo: "volta", metrica: "unidades", n: 10 });
      corpo.querySelector("#t-temp").innerHTML = tabela([
        { titulo: "Produto", html: (r) => `<a href="#/produto/${r.cod_previsao}" class="desc" style="text-decoration:none">${esc(r.descricao)}</a><div class="cod">${esc((r.categoria || "").trim().toLowerCase())}</div>` },
        { titulo: "Unidades", n: 1, html: (r) => `<b>${numero(r.unidades)}</b>` },
        { titulo: "Faturamento", n: 1, html: (r) => moeda(r.faturamento) },
        { titulo: "Pedidos", n: 1, html: (r) => numero(r.pedidos) },
      ], top.itens);
    }
  };
  await barraFiltros(el.querySelector("#barra"), {}, desenhar);
  await desenhar();
}

// ===================================================================== vendedores
async function secaoVendedores(el) {
  const s = { loja: "" };
  el.innerHTML = `<div id="barra"></div><article class="cartao"><header><div><h2>Ranking dos vendedores</h2>
      <p id="sub"></p></div></header><div id="tab"></div></article>`;
  const desenhar = async () => {
    const r = await api("/api/visao/vendedores", { ano: filtro.ano, periodo: filtro.periodo, loja: s.loja });
    el.querySelector("#sub").textContent = `Pedidos finalizados, pelo vendedor que fechou o pedido · ${textoPeriodo()}${s.loja ? " · loja " + s.loja : ""}`;
    el.querySelector("#tab").innerHTML = tabela([
      { titulo: "#", html: (v) => `<span class="ranking-num ${v._i < 3 ? "top" : ""}">${v._i + 1}</span>` },
      { titulo: "Vendedor", html: (v) => `<b>${esc(v.vendedor)}</b><div class="cod">${mes(v.desde)} a ${mes(v.ate)} · loja ${esc(String(v.lojas).replace(",", " e "))}</div>` },
      { titulo: "Valor vendido", n: 1, html: (v) => `<b>${moeda(v.valor_vendido)}</b>` },
      { titulo: "% do total", n: 1, html: (v) => `<span class="barrinha" style="justify-content:flex-end"><i style="width:${Math.min(80, v.participacao * 160)}px"></i>${pct(v.participacao)}</span>` },
      { titulo: "Pedidos", n: 1, html: (v) => numero(v.pedidos) },
      { titulo: "Ticket médio", n: 1, html: (v) => moeda(v.ticket, 2) },
      { titulo: "Itens por pedido", n: 1, html: (v) => numero(v.itens_por_pedido, 1) },
      { titulo: "Margem", n: 1, html: (v) => pct(v.margem_pct) },
      { titulo: "Meses com venda", n: 1, html: (v) => numero(v.meses) },
    ], r.itens.map((v, i) => ({ ...v, _i: i })), { vazio: "Nenhuma venda nesse período." });
  };
  await barraFiltros(el.querySelector("#barra"), {
    extra: `<div class="segmento" id="loja">${[["", "As 2 lojas"], ["1", "Loja 1"], ["2", "Loja 2"]].map(([k, n]) =>
      `<button data-l="${k}" class="${k === s.loja ? "ativa" : ""}">${n}</button>`).join("")}</div>`,
  }, desenhar);
  el.querySelectorAll("[data-l]").forEach((b) => b.addEventListener("click", () => {
    s.loja = b.dataset.l;
    el.querySelectorAll("[data-l]").forEach((x) => x.classList.toggle("ativa", x === b));
    desenhar();
  }));
  await desenhar();
}

// usadas também na página inicial (landing)
export { secaoFaturamento, secaoProdutos, secaoHorarios, secaoVendedores };

export default {
  titulo: "Visão geral",
  secoes: [
    { id: "faturamento", nome: "Faturamento", subtitulo: "Quanto a loja vendeu · escolha um ano para ver mês a mês" },
    { id: "horarios", nome: "Dias e horários", subtitulo: "Quando a loja tem mais movimento · use \"volta às aulas\" para ver dez a fev" },
    { id: "vendedores", nome: "Vendedores", subtitulo: "Ranking de quem mais vendeu" },
  ],
  async mostrar(el, { secao }) {
    const f = { faturamento: secaoFaturamento, produtos: secaoProdutos, horarios: secaoHorarios, vendedores: secaoVendedores }[secao];
    return f(el);
  },
};
