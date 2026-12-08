// Tela 5 · Encomendas do colégio (canal ESCOLA): sem previsão, só o histórico dos pedidos.
import { api } from "../api.js";
import { moeda, moedaCurta, numero, data, esc } from "../formatos.js";
import { tabela } from "../comum.js";
import { barras, COR } from "../graficos.js";

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

export default {
  titulo: "Encomendas do colégio",
  subtitulo: () => "Pedidos da mantenedora, com prazo · ficam fora da previsão de balcão",

  secoes: [
    { id: "resumo", nome: "Resumo", subtitulo: "Pedidos da mantenedora, com prazo · ficam fora da previsão de balcão" },
    { id: "pedidos", nome: "Pedidos", subtitulo: "Todos os pedidos do colégio · clique para ver os itens" },
    { id: "produtos", nome: "Mais encomendados", subtitulo: "Os produtos que o colégio mais pede" },
  ],

  async mostrar(el, { secao }) {
    const [resumo, pedidos] = await Promise.all([api("/api/encomendas/resumo"), api("/api/encomendas")]);
    const total = resumo.por_ano.reduce((a, r) => a + r.valor, 0);
    const ultimo = pedidos[0];
    el.innerHTML = `
      <div class="grade c3" data-s="resumo">
        <div class="bloco"><span class="rotulo">Pedidos desde 2017</span><span class="valor">${numero(pedidos.length)}</span>
          <span class="detalhe">${moedaCurta(total)} no total</span></div>
        <div class="bloco"><span class="rotulo">Último pedido</span><span class="valor">${data(ultimo?.data)}</span>
          <span class="detalhe">${moeda(ultimo?.valor, 2)} · ${esc(ultimo?.nome_cliente || "")}</span></div>
        <div class="bloco"><span class="rotulo">Por que não tem previsão</span>
          <span class="detalhe" style="font-size:13px;line-height:1.5">São poucos pedidos por ano, grandes e combinados com prazo:
          a loja fica sabendo antes. Aqui eles servem de referência para negociar e separar estoque.</span></div>
      </div>
      <div class="grade c2" data-s="resumo">
        <article class="cartao"><header><h2>Valor por ano</h2></header><div id="g-ano"></div></article>
        <article class="cartao"><header><div><h2>Em que mês os pedidos chegam</h2><p>Soma de todos os anos.</p></div></header><div id="g-mes"></div></article>
      </div>
      <article class="cartao" data-s="pedidos"><header><div><h2>Pedidos</h2><p>Clique num pedido para ver os itens.</p></div></header><div id="t-ped"></div></article>
      <article class="cartao" data-s="produtos"><header><h2>Produtos mais encomendados</h2></header><div id="t-prod"></div></article>`;

    barras(el.querySelector("#g-ano"), {
      x: resumo.por_ano.map((r) => r.ano), rotulosX: (s) => s, fmtY: (v, eixo) => (eixo ? moedaCurta(v) : moeda(v)),
      series: [{ nome: "Valor", cor: COR.real, valores: resumo.por_ano.map((r) => r.valor) }],
    });
    const porMes = Object.fromEntries(resumo.por_mes_do_ano.map((r) => [r.mes_do_ano, r]));
    barras(el.querySelector("#g-mes"), {
      x: MESES.map((_, i) => String(i + 1)), rotulosX: (s) => MESES[+s - 1], fmtY: (v) => numero(v),
      series: [{ nome: "Pedidos", cor: COR.real, valores: MESES.map((_, i) => porMes[i + 1]?.pedidos || 0) }],
    });

    const colunas = [
      { titulo: "Data", html: (l) => data(l.data) },
      { titulo: "Pedido", html: (l) => `${l.codorcamento} <span class="cod">loja ${l.loja}</span>` },
      { titulo: "Cliente", html: (l) => esc(l.nome_cliente || "—") },
      { titulo: "Itens", n: 1, html: (l) => numero(l.itens) },
      { titulo: "Unidades", n: 1, html: (l) => numero(l.unidades) },
      { titulo: "Valor", n: 1, html: (l) => moeda(l.valor, 2) },
      { titulo: "Margem", n: 1, html: (l) => moeda(l.margem, 2) },
    ];
    const caixa = el.querySelector("#t-ped");
    caixa.innerHTML = tabela(colunas, pedidos, { aoClicarLinha: true });
    caixa.querySelectorAll("tbody tr.link").forEach((tr) => tr.addEventListener("click", async () => {
      const prox = tr.nextElementSibling;
      if (prox?.classList.contains("itens")) { prox.remove(); return; }
      const p = pedidos[+tr.dataset.i];
      const itens = await api(`/api/encomendas/${p.loja}/${p.codorcamento}`);
      const linha = document.createElement("tr");
      linha.className = "itens";
      linha.innerHTML = `<td colspan="7" style="background:#f6f9fc">${itens.map((i) =>
        `<div style="display:flex;justify-content:space-between;gap:12px;padding:3px 0">
          <a href="#/produto/${i.cod_previsao}">${esc(i.descricao_produto || i.cod_previsao)}</a>
          <span class="num">${numero(i.quantidade)} un. · ${moeda(i.valor, 2)}</span></div>`).join("")}</td>`;
      tr.after(linha);
    }));

    el.querySelector("#t-prod").innerHTML = tabela([
      { titulo: "Produto", html: (l) => `<a href="#/produto/${l.cod_previsao}">${esc(l.descricao_produto || l.cod_previsao)}</a>` },
      { titulo: "Pedidos", n: 1, html: (l) => numero(l.pedidos) },
      { titulo: "Unidades", n: 1, html: (l) => numero(l.unidades) },
      { titulo: "Valor", n: 1, html: (l) => moeda(l.valor, 2) },
    ], resumo.mais_pedidos);
    el.querySelectorAll("[data-s]").forEach((n) => { if (n.dataset.s !== secao) n.remove(); });
  },
};
