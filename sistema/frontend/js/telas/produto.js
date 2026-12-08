// Tela 3 · Produto: busca e ficha completa (três números, histórico × previsão, acerto da previsão em uso).
import { api } from "../api.js";
import { moeda, numero, pct, unidades, cobertura, mes, esc } from "../formatos.js";
import { chipStatus, chipClasse, produtoCelula, tabela, ligarTabela, paginacao, opcoes, aoDigitar } from "../comum.js";
import { linhas, alinhar, COR } from "../graficos.js";
import { secaoProdutos } from "./visao.js";

const NOME_METODO = {
  "XGB+SARIMAX+INGENUO": "Trio (XGBoost + SARIMAX + sazonal ingênuo) com reconciliação",
  "TSB": "TSB × índice sazonal da categoria",
  "sem_previsao": "Sem previsão",
};

// ---------------------------------------------------------------- busca
const MODOS = {
  busca: { titulo: "Encontrar um produto", texto: "Digite parte do nome ou o código. Clique para abrir a ficha.", filtro: {} },
  classeA: { titulo: "Produtos da classe A", texto: "Os 20% mais importantes pelo AHP (faturamento, margem e item de lista).", filtro: { classe: "A" } },
  alarme: { titulo: "Produtos com a previsão em alarme", texto: "Regulares com sinal de rastreamento acima de 4 (para mais ou para menos): a previsão vem errando sempre para o mesmo lado.", filtro: { alarme: true } },
};

async function busca(el, params, modo = "busca") {
  const M = MODOS[modo];
  const filtros = await api("/api/filtros");
  const s = { busca: params.busca || "", categoria: "", metodo: "", pagina: 1 };
  el.innerHTML = `<article class="cartao">
      <header><div><h2>${M.titulo}</h2><p>${M.texto}</p></div></header>
      <div class="filtros" style="margin-bottom:14px">
        <input type="search" id="b" placeholder="Ex.: caneta bic, camiseta, 1202…" value="${esc(s.busca)}" autofocus>
        <select id="c">${opcoes(filtros.categorias, "", "Todas as categorias")}</select>
        <select id="m">${opcoes(filtros.metodos, "", "Todos os métodos")}</select>
      </div><div id="res"></div></article>`;
  const colunas = [
    { titulo: "Produto", html: (l) => produtoCelula(l.descricao, l.cod_previsao, l.categoria) },
    { titulo: "Classe (AHP)", html: (l) => chipClasse(l.classe_ahp) },
    { titulo: "Previsão", html: (l) => esc(l.grupo || l.metodo) },
    { titulo: "Ativo", html: (l) => (l.ativo ? "sim" : "não") },
    { titulo: "Última venda", n: 1, html: (l) => (l.ultima_venda ? l.ultima_venda.split("-").reverse().join("/") : "—") },
    ...(modo === "alarme" ? [{ titulo: "Sinal de rastreamento", n: 1, html: (l) => `<b>${numero(l.sinal_rastreamento, 1)}</b>` }] : []),
  ];
  const carregar = async () => {
    const r = await api("/api/produtos", { busca: s.busca, categoria: s.categoria, metodo: s.metodo, limite: 30, pagina: s.pagina,
                                           ...M.filtro });
    const caixa = el.querySelector("#res");
    caixa.innerHTML = tabela(colunas, r.itens, { aoClicarLinha: true }) + (r.itens.length ? paginacao(r.total, r.pagina, r.limite) : "");
    ligarTabela(caixa, r.itens, { aoOrdenar: () => {}, aoClicarLinha: (l) => { location.hash = `#/produto/${l.cod_previsao}`; } });
    caixa.querySelectorAll("[data-pag]").forEach((b) => b.addEventListener("click", () => { s.pagina = +b.dataset.pag; carregar(); }));
  };
  aoDigitar(el.querySelector("#b"), (v) => { s.busca = v.trim(); s.pagina = 1; carregar(); });
  el.querySelector("#c").addEventListener("change", (e) => { s.categoria = e.target.value; s.pagina = 1; carregar(); });
  el.querySelector("#m").addEventListener("change", (e) => { s.metodo = e.target.value; s.pagina = 1; carregar(); });
  await carregar();
}

// ---------------------------------------------------------------- ficha
async function ficha(el, cod) {
  const f = await api(`/api/produtos/${cod}`);
  const p = f.produto, e = f.estoque;
  document.getElementById("titulo").textContent = p.descricao;
  document.getElementById("subtitulo").textContent = `Código ${p.cod_previsao} · ${(p.categoria || "").trim().toLowerCase()}`;

  const comprar = e && e.status === "comprar";
  const tres = e ? `
    <div class="grade c2">
      <div><h3 style="margin-bottom:8px">Reposição de ${mes(e.mes_referencia, true)} ${chipStatus(e.status)}</h3>
        <div class="tres">
          <div><span>Precisa ter</span><b>${unidades(e.precisa_ter)}</b></div>
          <div><span>Estoque (banco)</span><b>${numero(e.estoque_banco)}</b></div>
          <div class="falta"><span>Falta comprar</span><b>${comprar ? unidades(e.falta_comprar) : "—"}</b></div>
        </div></div>
      <div><h3 style="margin-bottom:8px">Volta às aulas (${mes(e.volta_inicio)} a ${mes(e.volta_fim)})</h3>
        <div class="tres">
          <div><span>Precisa ter</span><b>${unidades(e.volta_precisa_ter)}</b></div>
          <div><span>Estoque (banco)</span><b>${numero(e.estoque_banco)}</b></div>
          <div class="falta"><span>Falta comprar</span><b>${unidades(e.volta_falta_comprar)}</b></div>
        </div></div>
    </div>
    ${e.alerta_estoque ? `<p class="explica" style="margin-top:12px">⚠ ${esc(e.alerta_estoque)}</p>` : ""}` :
    `<p class="explica">Este produto não tem previsão (${esc(p.motivo_metodo || p.metodo)}), então não tem sugestão de compra.</p>`;

  el.innerHTML = `
    <a href="javascript:history.back()" style="font-weight:600">← voltar</a>
    <article class="cartao">
      <div class="etiquetas" style="margin:0 0 16px">${chipClasse(p.classe_ahp)}
        <span>Classe ${p.classe_ahp || "—"} no ABC com AHP (no ABC só por faturamento: ${p.classe_abc || "—"})</span>
        <span>·</span><span>${esc(NOME_METODO[p.metodo] || p.metodo)}</span></div>
      ${tres}
    </article>
    <div class="grade c21">
      <article class="cartao"><header><div><h2>Venda: real e prevista</h2>
        <p>Balcão, em unidades por mês. A linha tracejada rosa é o que a previsão em uso dizia 1 mês antes de cada mês (refeita todo mês, com a correção do viés).</p></div></header>
        <div id="graf"></div></article>
      <article class="cartao"><header><h2>Detalhes</h2></header>
        <dl class="pares">${e ? `
          <dt>Venda prevista em ${mes(e.mes_referencia)}</dt><dd>${numero(e.previsao_mes_ref, 1)} un.</dd>
          <dt>Folga (estoque de segurança)</dt><dd>${numero(e.estoque_seguranca, 1)} un.</dd>
          <dt>Ponto de pedido</dt><dd>${unidades(e.ponto_pedido)} un.</dd>
          <dt>Cobertura do estoque</dt><dd>${cobertura(e.cobertura_meses)}</dd>
          <dt>Preço médio de venda (12 meses)</dt><dd>${f.preco?.preco ? moeda(f.preco.preco, 2) : "—"}</dd>
          <dt>Custo unitário</dt><dd>${moeda(e.custo_unit, 2)}</dd>
          <dt>Faturamento (12 meses)</dt><dd>${moeda(e.faturamento_12m)}</dd>
          <dt>Margem</dt><dd>${pct(e.margem)}</dd>
          <dt>Venda na volta às aulas</dt><dd>${pct(e.concentracao_volta_aulas, 0)} do ano</dd>
          <dt>Nota AHP</dt><dd>${numero(e.nota_ahp, 3)}</dd>
          <dt>Folga calculada por</dt><dd>${e.metodo_estoque === "poisson" ? "Poisson (venda intermitente)" : "curva normal"}</dd>` : ""}
          ${f.previsao.length ? `<dt>Correção do viés: grupo × produto</dt>
          <dd>${numero(f.previsao[0].fator_grupo, 2)} × ${numero(f.previsao[0].fator_produto, 2)}</dd>` : ""}
          ${f.acerto_uso?.real_total ? `
          <dt>Erro da previsão em uso (12 meses, WAPE mensal)</dt><dd>${pct(f.acerto_uso.wape_mensal)}</dd>
          <dt>Viés da previsão em uso</dt><dd>${f.acerto_uso.vies > 0 ? "+" : ""}${pct(f.acerto_uso.vies)}</dd>` : ""}
          ${f.acerto_teste?.real_total ? `
          <dt>Erro no teste do TCC (WAPE mensal)</dt><dd>${pct(f.acerto_teste.wape_mensal)}</dd>` : ""}
          ${e && e.sinal_rastreamento !== null ? `<dt>Sinal de rastreamento</dt><dd>${numero(e.sinal_rastreamento, 1)}${Math.abs(e.sinal_rastreamento) > 4 ? " ⚠ alarme" : ""}</dd>` : ""}
        </dl></article>
    </div>
    <article class="cartao"><header><div><h2>Previsão mês a mês</h2>
      <p>${p.metodo === "XGB+SARIMAX+INGENUO" ? "As três partes do trio, a média, e a previsão final depois da reconciliação com a categoria. " : ""}A previsão final já tem a correção mensal do viés (fator do grupo × fator do produto) e é a usada no estoque.</p></div></header>
      <div id="tab-prev"></div></article>`;

  // gráfico: histórico (real), previsão em uso (1 mês antes) e previsão futura
  const usoOuTeste = f.acompanhamento?.length ? f.acompanhamento : f.teste;
  const { x, valores } = alinhar([
    { dados: f.historico, campo: "demanda_varejo" },
    { dados: usoOuTeste, campo: "previsto" },
    { dados: f.previsao, campo: "previsao" },
  ]);
  const ultimoReal = f.historico.length ? f.historico[f.historico.length - 1].mes : null;
  // faturamento na dica: real no histórico; previsto (previsão × preço médio de venda) nos meses futuros
  const preco = f.preco?.preco || null;
  const fatReal = new Map(f.historico.map((d) => [d.mes, d.valor_liq]));
  const fatPrev = new Map(f.previsao.map((d) => [d.mes, preco ? d.previsao * preco : null]));
  const linhaFat = (rot, v) => (v === null || v === undefined ? "" : `<div class="linha"><span>${rot}</span><b>${moeda(v)}</b></div>`);
  linhas(el.querySelector("#graf"), {
    x, corte: ultimoReal, fmtY: (v) => numero(v, Math.abs(v) < 10 && v % 1 ? 1 : 0),
    extraDica: (i) => (fatPrev.has(x[i]) ? linhaFat("Faturamento previsto", fatPrev.get(x[i]))
                      : fatReal.has(x[i]) ? linhaFat("Faturamento", fatReal.get(x[i])) : ""),
    series: [
      { nome: "Real", cor: COR.real, valores: valores[0], marcadores: true },
      { nome: f.acompanhamento?.length ? "Previsto 1 mês antes" : "Previsto no teste", cor: COR.terceira, valores: valores[1], tracejado: true, largura: 1.5 },
      { nome: "Previsão", cor: COR.previsao, valores: valores[2], marcadores: true },
    ],
  });

  const trio = p.metodo === "XGB+SARIMAX+INGENUO";
  const col = [
    { titulo: "Mês", html: (l) => mes(l.mes, true) },
    ...(trio ? [
      { titulo: "XGBoost", n: 1, html: (l) => numero(l.xgb, 1) },
      { titulo: "SARIMAX", n: 1, html: (l) => numero(l.sarimax, 1) },
      { titulo: "Ingênuo", n: 1, html: (l) => numero(l.ingenuo, 1) },
      { titulo: "Média (trio)", n: 1, html: (l) => numero(l.trio, 1) }] : []),
    { titulo: "Sem a correção", n: 1, html: (l) => numero(l.previsao_modelo, 1) },
    { titulo: "Previsão final", n: 1, html: (l) => `<b>${numero(l.previsao, 1)}</b>` },
    { titulo: "Folga", n: 1, html: (l) => numero(l.estoque_seguranca, 1) },
    { titulo: "Ponto de pedido", n: 1, html: (l) => unidades(l.ponto_pedido) },
    { titulo: "Precisa ter", n: 1, html: (l) => unidades(l.quanto_ter) },
  ];
  el.querySelector("#tab-prev").innerHTML = tabela(col, f.previsao, { vazio: "Sem previsão para este produto." });
}

export default {
  titulo: "Produtos",
  secoes: [
    { id: "busca", nome: "Buscar produto", subtitulo: "Busca e ficha de cada produto" },
    { id: "ranking", nome: "Mais vendidos e categorias", subtitulo: "O que mais vende, mais fatura e dá mais margem" },
    { id: "classeA", nome: "Classe A", subtitulo: "Os produtos que mais pesam no AHP" },
    { id: "alarme", nome: "Previsão em alarme", subtitulo: "Sinal de rastreamento acima de 4" },
  ],
  secaoLivre: (partes) => /^\d+$/.test(partes[0] || ""),     // #/produto/1202 abre a ficha
  async mostrar(el, { secao, partes, params }) {
    if (!secao && partes[0]) return ficha(el, partes[0]);
    if (secao === "ranking") return secaoProdutos(el);
    return busca(el, params, secao || "busca");
  },
};
