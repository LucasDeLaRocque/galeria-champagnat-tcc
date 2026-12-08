// Previsão: o total previsto, os três modelos, o acerto (previsão em uso e teste do TCC) e a previsão por categoria.
import { api } from "../api.js";
import { numero, pct, mes, esc, moeda, moedaCurta, unidades } from "../formatos.js";
import { tabela, opcoes, ligarTabela, paginacao, aoDigitar, chipClasse, produtoCelula } from "../comum.js";
import { linhas, barras, alinhar, COR } from "../graficos.js";

const un = (v) => numero(v);
const bloco = (rotulo, valor, detalhe = "") =>
  `<div class="bloco"><span class="rotulo">${rotulo}</span><span class="valor">${valor}</span><span class="detalhe">${detalhe}</span></div>`;
const variacao = (v) => (v === null || v === undefined ? "" :
  `<span class="variacao ${v >= 0 ? "bom" : "ruim"}">${v >= 0 ? "▲" : "▼"} ${pct(Math.abs(v))}</span>`);

// ===================================================================== total da loja
async function total(el) {
  const filtros = await api("/api/filtros");
  el.innerHTML = `
    <div class="filtros"><select class="campo" id="cat">${opcoes(filtros.categorias, "", "Todas as categorias")}</select></div>
    <div class="grade c4" id="blocos"></div>
    <article class="cartao"><header><div><h2>Real e previsto, mês a mês</h2>
      <p>Soma dos produtos com previsão, em unidades de balcão. A linha tracejada marca onde começa a previsão.
        Passe o mouse para ver também o faturamento do mês (nos meses futuros, previsão × preço médio de venda dos últimos 12 meses).</p></div></header>
      <div id="g-total"></div></article>
    <article class="cartao"><header><div><h2>Próximos 12 meses × mesmo mês do ano anterior</h2>
      <p>Quanto se espera vender em cada mês, ao lado do que foi vendido no mesmo mês um ano antes.</p></div></header>
      <div id="g-comp"></div></article>`;
  const desenhar = async (categoria) => {
    const [r, c] = await Promise.all([api("/api/previsao/total", { categoria }), api("/api/previsao/comparacao", { categoria })]);
    el.querySelector("#blocos").innerHTML =
      bloco("Previsto nos próximos 12 meses", `${un(c.total_previsto)} <small style="font-size:14px;font-weight:500">un.</small>`,
            `${mes(c.meses[0].mes)} a ${mes(c.meses.at(-1).mes)}`) +
      bloco("Comparado ao ano anterior", `${c.variacao >= 0 ? "+" : "−"}${pct(Math.abs(c.variacao))}`,
            `${un(c.total_ano_anterior)} un. nos mesmos meses ${variacao(c.variacao)}`) +
      bloco("Mês de pico previsto", mes(c.pico.mes, true), `${un(c.pico.previsto)} un. (ano anterior: ${un(c.pico.ano_anterior)})`) +
      bloco("Volta às aulas prevista", `${un(c.volta_aulas)} <small style="font-size:14px;font-weight:500">un.</small>`,
            `dez a fev · ${pct(c.volta_aulas / c.total_previsto, 0)} do ano`);
    const { x, valores } = alinhar([{ dados: r.historico, campo: "real" }, { dados: r.previsao, campo: "previsao" }]);
    // faturamento do mês na dica: real no histórico, previsto (previsão × preço médio de venda) nos meses futuros
    const fatReal = new Map(r.historico.map((d) => [d.mes, d.faturamento]));
    const fatPrev = new Map(r.previsao.map((d) => [d.mes, d.faturamento_previsto]));
    const linhaFat = (rot, v) => `<div class="linha"><span>${rot}</span><b>${moeda(v)}</b></div>`;
    linhas(el.querySelector("#g-total"), {
      x, corte: r.historico.at(-1)?.mes, fmtY: un, altura: 320,
      extraDica: (i) => (fatPrev.has(x[i]) ? linhaFat("Faturamento previsto", fatPrev.get(x[i]))
                        : fatReal.has(x[i]) ? linhaFat("Faturamento", fatReal.get(x[i])) : ""),
      series: [{ nome: "Real", cor: COR.real, valores: valores[0], marcadores: true },
               { nome: "Previsão", cor: COR.previsao, valores: valores[1], marcadores: true }],
    });
    barras(el.querySelector("#g-comp"), {
      x: c.meses.map((m) => m.mes), fmtY: un, altura: 280,
      series: [{ nome: "Previsto", cor: COR.previsao, valores: c.meses.map((m) => m.previsto) },
               { nome: "Mesmo mês do ano anterior", cor: COR.partes, valores: c.meses.map((m) => m.ano_anterior) }],
    });
  };
  el.querySelector("#cat").addEventListener("change", (e) => desenhar(e.target.value));
  await desenhar("");
}

// ===================================================================== os três modelos (regulares)
async function modelos(el) {
  const m = await api("/api/previsao/modelos");
  const soma = (k) => m.reduce((a, r) => a + r[k], 0);
  el.innerHTML = `
    <div class="grade c4">
      ${bloco("Produtos regulares", numero(m[0]?.produtos), "previstos pelo trio")}
      ${bloco("XGBoost (16 meses)", `${un(soma("xgb"))} <small style="font-size:14px;font-weight:500">un.</small>`, "aprende com todos os produtos juntos")}
      ${bloco("SARIMAX (16 meses)", `${un(soma("sarimax"))} <small style="font-size:14px;font-weight:500">un.</small>`, "um modelo por produto")}
      ${bloco("Sazonal ingênuo (16 meses)", `${un(soma("ingenuo"))} <small style="font-size:14px;font-weight:500">un.</small>`, "repete o mesmo mês do ano anterior")}
    </div>
    <article class="cartao"><header><div><h2>Cada modelo, mês a mês</h2>
      <p>Soma dos produtos regulares. A previsão final é a média dos três (trio) ajustada com a categoria (reconciliação):
        quando um modelo exagera, os outros dois puxam de volta. Depois vem a correção mensal do viés (fator do grupo e do produto).</p></div></header>
      <div id="g-mod"></div></article>
    <article class="cartao"><header><div><h2>Quanto cada modelo se afasta da previsão final</h2>
      <p>Diferença em relação à previsão final, em % (positivo = o modelo prevê mais).</p></div></header>
      <div id="g-dif"></div></article>
    <details class="abre"><summary>Ver os números <span>· mês a mês</span></summary><div class="dentro" id="t-mod"></div></details>`;
  const x = m.map((r) => r.mes);
  linhas(el.querySelector("#g-mod"), {
    x, fmtY: un, altura: 320,
    series: [
      { nome: "XGBoost", cor: COR.real, valores: m.map((r) => r.xgb), largura: 1.6 },
      { nome: "SARIMAX", cor: COR.terceira, valores: m.map((r) => r.sarimax), largura: 1.6 },
      { nome: "Sazonal ingênuo", cor: COR.partes, valores: m.map((r) => r.ingenuo), tracejado: true, largura: 1.6 },
      { nome: "Previsão final", cor: COR.previsao, valores: m.map((r) => r.previsao), largura: 3, marcadores: true },
    ],
  });
  const dif = (k) => m.map((r) => (r.previsao ? r[k] / r.previsao - 1 : null));
  barras(el.querySelector("#g-dif"), {
    x, fmtY: (v) => pct(v, 0), altura: 240,
    series: [{ nome: "XGBoost", cor: COR.real, valores: dif("xgb") },
             { nome: "SARIMAX", cor: COR.terceira, valores: dif("sarimax") },
             { nome: "Sazonal ingênuo", cor: COR.partes, valores: dif("ingenuo") }],
  });
  el.querySelector("#t-mod").innerHTML = tabela([
    { titulo: "Mês", html: (r) => mes(r.mes, true) },
    { titulo: "XGBoost", n: 1, html: (r) => un(r.xgb) },
    { titulo: "SARIMAX", n: 1, html: (r) => un(r.sarimax) },
    { titulo: "Ingênuo", n: 1, html: (r) => un(r.ingenuo) },
    { titulo: "Média (trio)", n: 1, html: (r) => un(r.trio) },
    { titulo: "Previsão final", n: 1, html: (r) => `<b>${un(r.previsao)}</b>` },
  ], m);
}

// ===================================================================== acerto
let fonteAcerto = "uso";
const NOME_FONTE = { uso: "Previsão em uso", teste: "Teste do TCC" };

async function acerto(el) {
  const a = await api(`/api/previsao/acerto?fonte=${fonteAcerto}`);
  const uso = a.fonte === "uso";
  const classes = a.classes.filter((c) => c.classe !== "—" && c.wape_trimestral !== null);
  const maxW = Math.max(...a.grupos.map((g) => g.wape_trimestral || 0));
  const periodo = uso ? `${mes(a.inicio, true)} a ${mes(a.loja_mensal.at(-1).mes, true)}` : "jan/2025 a ago/2026";
  el.innerHTML = `
    <div class="barra"><div class="segmento" role="group" aria-label="Qual previsão">${Object.entries(NOME_FONTE).map(([k, n]) =>
      `<button data-fonte="${k}" class="${k === fonteAcerto ? "ativa" : ""}">${n}</button>`).join("")}</div></div>
    <p class="explica" style="margin:0 0 16px">${uso
      ? `<b>Previsão em uso:</b> a previsão de 1 mês à frente, refeita todo mês com todos os dados até ali e com a correção do viés, como o sistema funciona. Resumo dos últimos 12 meses (${periodo}).`
      : `<b>Teste do TCC:</b> uma previsão só, feita com dados até dez/2024, comparada com ${periodo} (até 20 meses à frente, sem atualizar). É a avaliação usada para escolher os modelos.`}</p>
    <div class="grade c4">
      ${bloco("Erro total (WAPE trimestral)", pct(a.total.wape_trimestral), `viés ${a.total.vies > 0 ? "+" : ""}${pct(a.total.vies)} · ${numero(a.total.produtos)} produtos`)}
      ${classes.map((c) => bloco(`Classe ${c.classe} (AHP)`, pct(c.wape_trimestral),
          `erro trimestral · viés ${c.vies > 0 ? "+" : ""}${pct(c.vies)} · ${numero(c.produtos)} produtos`)).join("")}
    </div>
    <div class="grade c2">
      <article class="cartao"><header><div><h2>Erro por grupo</h2><p>WAPE trimestral (quanto menor, melhor).</p></div></header>
        <div class="barras-h">${a.grupos.map((g) => `<div class="item"><span>${esc(g.grupo)}</span>
          <div class="trilho"><div class="preenche" style="width:${((g.wape_trimestral || 0) / maxW) * 100}%"></div></div>
          <b class="num">${pct(g.wape_trimestral, 0)}</b></div>`).join("")}</div>
        <p class="explica" style="margin-top:14px">Os produtos de venda esporádica e de histórico curto erram mais: vendem pouco e sem padrão.
          Os regulares somam a maior parte da venda e erram bem menos.</p></article>
      <article class="cartao"><header><div><h2>Erro da loja em cada mês</h2>
        <p>(previsto − real) ÷ real, somando todos os produtos. Acima de zero = previu demais.${uso ? " Em cinza, sem a correção do viés." : ""}</p></div></header>
        <div id="g-erro"></div></article>
    </div>
    <article class="cartao"><header><div><h2>Loja inteira: real × previsto</h2>
        <p>${uso ? "Previsto 1 mês antes, com a correção do viés (e, tracejado em cinza, sem ela). A correção só começa quando há 6 meses de histórico." : "No total da loja o erro é bem menor que produto a produto, porque os erros se compensam."}</p></div></header>
      <div id="g-teste"></div></article>
    <details class="abre"><summary>Ver a tabela por grupo <span>· WAPE mensal, trimestral e viés</span></summary><div class="dentro" id="t-acerto"></div></details>`;
  el.querySelectorAll("[data-fonte]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.fonte === fonteAcerto) return;
    fonteAcerto = b.dataset.fonte;
    acerto(el);
  }));
  const x = a.loja_mensal.map((d) => d.mes);
  barras(el.querySelector("#g-erro"), {
    x, fmtY: (v) => pct(v, 0), altura: 240,
    series: [
      ...(uso ? [{ nome: "Sem a correção", cor: COR.partes, valores: a.loja_mensal.map((d) => d.erro_pct_modelo) }] : []),
      { nome: uso ? "Com a correção" : "Erro", cor: COR.terceira, valores: a.loja_mensal.map((d) => d.erro_pct) }],
  });
  linhas(el.querySelector("#g-teste"), {
    x, fmtY: un, altura: 300,
    series: [{ nome: "Real", cor: COR.real, valores: a.loja_mensal.map((d) => d.real), marcadores: true },
             ...(uso ? [{ nome: "Previsto sem a correção", cor: COR.partes, valores: a.loja_mensal.map((d) => d.previsto_modelo), tracejado: true, largura: 1.5 }] : []),
             { nome: uso ? "Previsto (1 mês antes)" : "Previsto no teste", cor: COR.terceira, valores: a.loja_mensal.map((d) => d.previsto), marcadores: true, tracejado: !uso }],
  });
  el.querySelector("#t-acerto").innerHTML = tabela([
    { titulo: "Grupo", html: (l) => (l.grupo === "Total" ? "<b>Total</b>" : esc(l.grupo)) },
    { titulo: "Produtos", n: 1, html: (l) => numero(l.produtos) },
    { titulo: "WAPE trimestral", n: 1, html: (l) => `<b>${pct(l.wape_trimestral)}</b>` },
    { titulo: "WAPE mensal", n: 1, html: (l) => pct(l.wape_mensal) },
    { titulo: "Viés", n: 1, html: (l) => (l.vies > 0 ? "+" : "") + pct(l.vies) },
  ], [...a.grupos, { ...a.total, grupo: "Total" }]);
}

// ===================================================================== por categoria
async function categorias(el) {
  const cats = await api("/api/previsao/categorias");
  const top = cats.slice(0, 12);
  const max = Math.max(...top.flatMap((c) => [c.previsto || 0, c.real_12m || 0]));
  el.innerHTML = `
    <article class="cartao"><header><div><h2>As 12 maiores categorias</h2>
      <p>Próximos 12 meses previstos × últimos 12 meses reais, em unidades.</p></div>
      <div class="legenda" style="margin:0"><span><i class="barra" style="background:${COR.previsao}"></i>Previsto</span>
        <span><i class="barra" style="background:${COR.partes}"></i>Real (12 meses)</span></div></header>
      <div class="pares-h">${top.map((c) => `<div class="item"><span>${esc((c.categoria || "").trim().toLowerCase())}</span>
        <div class="duas"><i style="width:${((c.previsto || 0) / max) * 100}%;background:${COR.previsao}"></i>
          <i style="width:${((c.real_12m || 0) / max) * 100}%;background:${COR.partes}"></i></div>
        <span class="num"><b>${un(c.previsto)}</b> / ${un(c.real_12m)}
          ${c.real_12m ? `<span class="variacao ${c.previsto >= c.real_12m ? "bom" : "ruim"}">${c.previsto >= c.real_12m ? "+" : "−"}${pct(Math.abs(c.previsto / c.real_12m - 1), 0)}</span>` : ""}</span></div>`).join("")}
      </div></article>
    <details class="abre"><summary>Ver todas as categorias <span>· tabela</span></summary><div class="dentro" id="t-cat"></div></details>`;
  el.querySelector("#t-cat").innerHTML = tabela([
    { titulo: "Categoria", html: (l) => esc((l.categoria || "").trim()) },
    { titulo: "Produtos", n: 1, html: (l) => numero(l.produtos) },
    { titulo: "Real (últimos 12 meses)", n: 1, html: (l) => un(l.real_12m) },
    { titulo: "Previsto (próximos 12 meses)", n: 1, html: (l) => `<b>${un(l.previsto)}</b>` },
    { titulo: "Variação", n: 1, html: (l) => (l.real_12m > 0 ? `${l.previsto >= l.real_12m ? "+" : ""}${pct(l.previsto / l.real_12m - 1, 0)}` : "—") },
  ], cats);
}

// ===================================================================== venda prevista do mês
// Todos os produtos com venda prevista no mês escolhido: o que já está em estoque e o que falta comprar.
// (Compras do mês lista só o que precisa comprar.)
async function vendaMes(el, params) {
  const [meses, filtros] = await Promise.all([api("/api/compras/meses"), api("/api/filtros")]);
  const primeiro = meses[0].mes;
  const s = { mes: params.mes && meses.some((m) => m.mes === params.mes) ? params.mes : primeiro,
              classe: "", categoria: "", busca: "", ordenar: "-previsao", pagina: 1 };
  el.innerHTML = `
    <div class="grade c4" id="blocos"></div>
    <article class="cartao" id="lista">
      <header><div><h2 id="t-mes"></h2>
        <p>Todos os produtos com venda prevista no mês, com o estoque esperado no início do mês e quanto ainda falta comprar.
          Faturamento previsto = venda prevista × preço médio de venda do produto nos últimos 12 meses.</p></div>
        <div class="filtros"><select class="campo" id="mes">${meses.map((m) =>
          `<option value="${m.mes}">${mes(m.mes, true)}${m.mes === primeiro ? " (agora)" : ""}</option>`).join("")}</select></div>
      </header>
      <div class="filtros" style="margin:4px 0 14px">
        <input type="search" class="f-busca" placeholder="Buscar por nome ou código…">
        <select class="f-classe">${opcoes(filtros.classes, "", "Todas as classes")}</select>
        <select class="f-categoria">${opcoes(filtros.categorias, "", "Todas as categorias")}</select>
      </div>
      <div class="tabela-lista"></div>
    </article>`;
  const caixa = el.querySelector(".tabela-lista");
  const colunas = [
    { titulo: "Produto", ordem: "descricao_produto", html: (l) => produtoCelula(l.descricao_produto, l.cod_previsao, l.categoria) },
    { titulo: "Classe", ordem: "classe_ahp", html: (l) => chipClasse(l.classe_ahp) },
    { titulo: "Venda prevista", n: 1, ordem: "previsao", html: (l) => `<b>${numero(l.previsao, 1)}</b>` },
    { titulo: "Estoque no início do mês", n: 1, ordem: "estoque_inicio",
      html: (l) => (s.mes === primeiro ? numero(l.estoque_inicio) : `${unidades(l.estoque_inicio)}<span class="cod"> prev.</span>`) },
    { titulo: "Falta comprar", n: 1, ordem: "compra", html: (l) => (l.compra > 0.0001 ? unidades(l.compra) : "—"),
      classe: (l) => (l.compra > 0.0001 ? "destaque" : "") },
    { titulo: "Situação", html: (l) => (l.status === "conferir inventário" ? "conferir inventário"
                                        : l.compra > 0.0001 ? "comprar" : "em estoque") },
    { titulo: "Preço médio", n: 1, html: (l) => (l.preco ? moeda(l.preco, 2) : "—") },
    { titulo: "Faturamento previsto", n: 1, ordem: "faturamento_previsto", html: (l) => (l.faturamento_previsto ? moeda(l.faturamento_previsto) : "—") },
  ];
  async function carregar() {
    caixa.style.opacity = .5;
    const r = await api("/api/previsao/mes", { mes: s.mes, classe: s.classe, categoria: s.categoria, busca: s.busca,
                                                ordenar: s.ordenar, limite: 50, pagina: s.pagina });
    el.querySelector("#t-mes").textContent = `Venda prevista em ${mes(s.mes, true)}`;
    el.querySelector("#blocos").innerHTML =
      bloco("Venda prevista", `${un(r.unidades)} <small style="font-size:14px;font-weight:500">un.</small>`, `${numero(r.total)} produtos`) +
      bloco("Faturamento previsto", moedaCurta(r.faturamento), "venda prevista × preço médio") +
      bloco("Já em estoque", numero(r.em_estoque), `produtos cobertos pelo estoque${r.conferir ? ` · ${numero(r.conferir)} com estoque negativo (conferir)` : ""}`) +
      bloco("Falta comprar", numero(r.a_comprar), `produtos (detalhe em <a href="#/compras/mes?mes=${s.mes}">Compras do mês</a>)`);
    caixa.innerHTML = tabela(colunas, r.itens, { ordenar: s.ordenar, aoClicarLinha: true, vazio: "Nenhum produto com venda prevista com esses filtros." })
      + (r.itens.length ? paginacao(r.total, r.pagina, r.limite) : "");
    caixa.style.opacity = 1;
    ligarTabela(caixa, r.itens, { ordenar: s.ordenar, aoClicarLinha: (l) => { location.hash = `#/produto/${l.cod_previsao}`; },
      aoOrdenar: (o) => { s.ordenar = o; s.pagina = 1; carregar(); } });
    caixa.querySelectorAll("[data-pag]").forEach((b) => b.addEventListener("click", () => { s.pagina = +b.dataset.pag; carregar(); }));
  }
  const sel = el.querySelector("#mes");
  sel.value = s.mes;
  sel.addEventListener("change", (e) => { s.mes = e.target.value; s.pagina = 1;
    history.replaceState(null, "", `#/previsao/mes?mes=${s.mes}`); carregar(); });
  el.querySelector(".f-classe").addEventListener("change", (e) => { s.classe = e.target.value; s.pagina = 1; carregar(); });
  el.querySelector(".f-categoria").addEventListener("change", (e) => { s.categoria = e.target.value; s.pagina = 1; carregar(); });
  aoDigitar(el.querySelector(".f-busca"), (v) => { s.busca = v.trim(); s.pagina = 1; carregar(); });
  await carregar();
}

export default {
  titulo: "Previsão",
  secoes: [
    { id: "total", nome: "Total da loja", subtitulo: "Venda de balcão: histórico, previsão e comparação com o ano anterior" },
    { id: "mes", nome: "Venda prevista do mês", subtitulo: "O que deve ser vendido no mês: o que já está em estoque e o que falta comprar" },
    { id: "modelos", nome: "Os três modelos", subtitulo: "XGBoost, SARIMAX e sazonal ingênuo nos produtos regulares" },
    { id: "acerto", nome: "Acerto", subtitulo: "Quanto a previsão errou: a previsão em uso e o teste do TCC" },
    { id: "categorias", nome: "Por categoria", subtitulo: "Previsto × real por categoria" },
  ],
  async mostrar(el, { secao, params }) {
    return { total, mes: vendaMes, modelos, acerto, categorias }[secao](el, params || {});
  },
};
