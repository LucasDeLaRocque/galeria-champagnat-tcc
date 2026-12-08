// Compras: o plano mês a mês, a volta às aulas e as duas listas que pedem ação (inventário e excesso).
// Os três números de cada produto: quanto precisa ter, o estoque que o banco diz, e quanto falta comprar.
import { api, urlApi } from "../api.js";
import { moeda, moedaCurta, numero, unidades, cobertura, mes, esc } from "../formatos.js";
import { chipStatus, chipClasse, produtoCelula, tabela, ligarTabela, paginacao, opcoes, aoDigitar } from "../comum.js";
import { barras, COR } from "../graficos.js";

const LIMITE = 50;
const abrirProduto = (l) => { location.hash = `#/produto/${l.cod_previsao}`; };
const baixar = '<svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zM19 9h-4V3H9v6H5l7 7z"/></svg>';

// filtros comuns (busca, classe, categoria) + tabela paginada; "consulta" busca a página no servidor
async function listaComFiltros(el, { colunas, consulta, ordenarPadrao = "", extraFiltros = "", vazio, aoMontar }) {
  const filtros = await api("/api/filtros");
  const s = { classe: "", categoria: "", busca: "", ordenar: ordenarPadrao, pagina: 1 };
  el.insertAdjacentHTML("beforeend", `
    <div class="filtros" style="margin:4px 0 14px">
      <input type="search" class="f-busca" placeholder="Buscar por nome ou código…">
      ${extraFiltros}
      <select class="f-classe">${opcoes(filtros.classes, "", "Todas as classes")}</select>
      <select class="f-categoria">${opcoes(filtros.categorias, "", "Todas as categorias")}</select>
    </div><div class="tabela-lista"></div>`);
  const caixa = el.querySelector(".tabela-lista");
  async function carregar() {
    caixa.style.opacity = .5;
    const r = await consulta({ classe: s.classe, categoria: s.categoria, busca: s.busca, ordenar: s.ordenar, limite: LIMITE, pagina: s.pagina });
    caixa.innerHTML = tabela(colunas, r.itens, { ordenar: s.ordenar, aoClicarLinha: true, vazio })
      + (r.itens.length ? paginacao(r.total, r.pagina, r.limite) : "");
    caixa.style.opacity = 1;
    ligarTabela(caixa, r.itens, { ordenar: s.ordenar, aoClicarLinha: abrirProduto,
      aoOrdenar: (o) => { s.ordenar = o; s.pagina = 1; carregar(); } });
    caixa.querySelectorAll("[data-pag]").forEach((b) => b.addEventListener("click", () => { s.pagina = +b.dataset.pag; carregar(); }));
    aoMontar?.(r, s);
  }
  el.querySelector(".f-classe").addEventListener("change", (e) => { s.classe = e.target.value; s.pagina = 1; carregar(); });
  el.querySelector(".f-categoria").addEventListener("change", (e) => { s.categoria = e.target.value; s.pagina = 1; carregar(); });
  aoDigitar(el.querySelector(".f-busca"), (v) => { s.busca = v.trim(); s.pagina = 1; carregar(); });
  await carregar();
  return { recarregar: () => { s.pagina = 1; return carregar(); }, estado: s };
}

// ===================================================================== compras do mês (plano)
async function secaoMes(el, params) {
  const [meses, resumo] = await Promise.all([api("/api/compras/meses"), api("/api/compras/resumo")]);
  const primeiro = meses[0].mes;
  let escolhido = params.mes && meses.some((m) => m.mes === params.mes) ? params.mes : primeiro;
  const st = Object.fromEntries(resumo.reposicao.map((r) => [r.status, r]));

  el.innerHTML = `
    <article class="cartao">
      <header><div><h2>Quanto comprar em cada mês</h2>
        <p>Valor a custo. ${mes(primeiro, true)} é a reposição de agora; os meses seguintes são uma projeção, supondo que a loja
          compre o sugerido e venda o previsto. Clique numa barra para ver o mês.</p></div></header>
      <div id="g-meses"></div>
    </article>
    <article class="cartao" id="lista">
      <header>
        <div><h2 id="t-mes"></h2><p id="s-mes"></p></div>
        <div class="filtros">
          <select class="campo" id="mes">${meses.map((m) => `<option value="${m.mes}">${mes(m.mes, true)}${m.mes === primeiro ? " (agora)" : ""}</option>`).join("")}</select>
          <a class="botao leve" id="baixar">${baixar}Baixar planilha</a>
        </div>
      </header>
      <p class="explica" id="texto"></p>
    </article>`;

  barras(el.querySelector("#g-meses"), {
    x: meses.map((m) => m.mes), fmtY: (v, eixo) => (eixo ? moedaCurta(v) : moeda(v)), altura: 220,
    series: [{ nome: "Compra prevista", cor: COR.real, valores: meses.map((m) => m.valor),
               cores: meses.map((m) => (m.mes === primeiro ? COR.previsao : COR.real)) }],
  });

  const lista = el.querySelector("#lista");
  const atual = () => escolhido === primeiro;
  const colunas = [
    { titulo: "Produto", html: (l) => produtoCelula(l.descricao_produto, l.cod_previsao, l.categoria) },
    { titulo: "Classe", html: (l) => chipClasse(l.classe_ahp) },
    { titulo: "Venda prevista no mês", n: 1, html: (l) => numero(l.previsao_ajustada, 1) },
    { titulo: "Ponto de pedido", n: 1, html: (l) => unidades(l.ponto_pedido) },
    { titulo: "Precisa ter", n: 1, html: (l) => unidades(l.quanto_ter) },
    { titulo: "Estoque no início do mês", n: 1, html: (l) => (atual() ? numero(l.estoque_banco) : `${unidades(l.estoque_inicio_previsto)}<span class="cod"> prev.</span>`) },
    { titulo: "Comprar", n: 1, html: (l) => unidades(l.compra_prevista), classe: () => "destaque" },
    { titulo: "Valor (custo)", n: 1, html: (l) => moeda(l.valor_compra) },
  ];
  const ctrl = await listaComFiltros(lista, {
    colunas, vazio: "Nada a comprar neste mês com esses filtros.",
    consulta: (f) => api("/api/compras/por-mes", { ...f, mes: escolhido }),
    aoMontar: (r, s) => {
      lista.querySelector("#t-mes").textContent = `${atual() ? "Reposição de" : "Compras previstas para"} ${mes(escolhido, true)}`;
      lista.querySelector("#s-mes").textContent = `${numero(r.total)} produtos · ${moeda(r.valor)} a custo`;
      lista.querySelector("#texto").innerHTML = atual()
        ? `Produtos que chegaram ao <b>ponto de pedido</b>: pede-se o que falta para chegar ao <b>precisa ter</b> (venda prevista para 1,5 mês + folga de segurança). Prazo do fornecedor: 15 dias.
           ${st["conferir inventário"] ? `Ficam de fora os ${numero(st["conferir inventário"].produtos)} produtos com estoque negativo no banco (veja <a href="#/compras/conferir">Conferir inventário</a>).` : ""}`
        : `Projeção: parte do estoque de hoje, soma as compras sugeridas e tira a venda prevista de cada mês até ${mes(escolhido, true)}.
           Serve para planejar o caixa; refaça a conta todo mês com o estoque real. A volta às aulas também pode ser comprada de uma vez (veja <a href="#/compras/volta">Volta às aulas</a>).`;
      lista.querySelector("#baixar").href = urlApi("/api/compras/exportar", { tipo: "mes", mes: escolhido, classe: s.classe, categoria: s.categoria });
    },
  });
  const sel = lista.querySelector("#mes");
  sel.value = escolhido;
  const trocar = (m) => { escolhido = m; sel.value = m; history.replaceState(null, "", `#/compras/mes?mes=${m}`); ctrl.recarregar(); };
  sel.addEventListener("change", (e) => trocar(e.target.value));
  el.querySelectorAll("#g-meses rect.alvo").forEach((r) => r.addEventListener("click", () => trocar(meses[+r.dataset.i].mes)));
}

// ===================================================================== volta às aulas
async function secaoVolta(el) {
  const resumo = await api("/api/compras/resumo");
  const g = resumo.geral;
  const tot = resumo.volta_aulas.reduce((a, v) => ({ un: a.un + v.unidades_falta, r: a.r + v.valor_falta }), { un: 0, r: 0 });
  el.innerHTML = `
    <div class="grade c4">
      <div class="bloco"><span class="rotulo">Falta comprar</span><span class="valor">${moedaCurta(tot.r)}</span>
        <span class="detalhe">${numero(tot.un)} unidades, a custo</span></div>
      ${resumo.volta_aulas.map((v) => `<div class="bloco"><span class="rotulo">${chipClasse(v.classe_ahp)} Classe ${v.classe_ahp}</span>
        <span class="valor">${moedaCurta(v.valor_falta)}</span><span class="detalhe">${numero(v.produtos)} produtos</span></div>`).join("")}
    </div>
    <article class="cartao" id="lista">
      <header><div><h2>Compra da volta às aulas (${mes(g.volta_inicio, true)} a ${mes(g.volta_fim, true)})</h2>
        <p>Compra única: venda prevista dos três meses + folga de segurança, menos o estoque de hoje. Ideal pedir 2 meses antes.</p></div>
        <a class="botao leve" id="baixar">${baixar}Baixar planilha</a></header>
    </article>`;
  const lista = el.querySelector("#lista");
  await listaComFiltros(lista, {
    ordenarPadrao: "-valor_volta", vazio: "Nada a comprar com esses filtros.",
    colunas: [
      { titulo: "Produto", ordem: "descricao_produto", html: (l) => produtoCelula(l.descricao_produto, l.cod_previsao, l.categoria) },
      { titulo: "Classe", ordem: "classe_ahp", html: (l) => chipClasse(l.classe_ahp) },
      { titulo: "Venda prevista (dez a fev)", n: 1, html: (l) => numero(l.volta_previsao, 1) },
      { titulo: "Folga (segurança)", n: 1, html: (l) => numero(l.volta_es, 1) },
      { titulo: "Precisa ter", n: 1, ordem: "volta_precisa_ter", html: (l) => unidades(l.volta_precisa_ter) },
      { titulo: "Estoque (banco)", n: 1, ordem: "estoque_banco", html: (l) => numero(l.estoque_banco) },
      { titulo: "Falta comprar", n: 1, ordem: "volta_falta_comprar", html: (l) => unidades(l.volta_falta_comprar), classe: () => "destaque" },
      { titulo: "Valor (custo)", n: 1, ordem: "valor_volta", html: (l) => moeda(l.valor_volta) },
    ],
    consulta: (f) => api("/api/compras/volta-aulas", f),
    aoMontar: (_, s) => { lista.querySelector("#baixar").href = urlApi("/api/compras/exportar", { tipo: "volta-aulas", classe: s.classe, categoria: s.categoria }); },
  });
}

// ===================================================================== conferir inventário
async function secaoConferir(el) {
  el.innerHTML = `<article class="cartao" id="lista"><header><div><h2>${chipStatus("conferir inventário")}</h2>
      <p>O banco mostra estoque <b>negativo</b>: a loja vendeu mais do que tinha registrado (entrada não lançada, troca de código…).
        Conte na prateleira e acerte no sistema. Enquanto isso, use o "precisa ter" como referência.</p></div>
      <a class="botao leve" id="baixar">${baixar}Baixar planilha</a></header></article>`;
  const lista = el.querySelector("#lista");
  await listaComFiltros(lista, {
    ordenarPadrao: "-previsao_mes_ref", vazio: "Nenhum produto com estoque negativo.",
    colunas: [
      { titulo: "Produto", ordem: "descricao_produto", html: (l) => produtoCelula(l.descricao_produto, l.cod_previsao, l.categoria) },
      { titulo: "Classe", ordem: "classe_ahp", html: (l) => chipClasse(l.classe_ahp) },
      { titulo: "Estoque no banco", n: 1, ordem: "estoque_banco", html: (l) => numero(l.estoque_banco), classe: () => "destaque" },
      { titulo: "Venda prevista no mês", n: 1, ordem: "previsao_mes_ref", html: (l) => numero(l.previsao_mes_ref, 1) },
      { titulo: "Precisa ter", n: 1, ordem: "precisa_ter", html: (l) => unidades(l.precisa_ter) },
      { titulo: "Custo unitário", n: 1, html: (l) => moeda(l.custo_unit, 2) },
    ],
    consulta: (f) => api("/api/compras/reposicao", { ...f, status: "conferir inventário" }),
    aoMontar: (_, s) => { lista.querySelector("#baixar").href = urlApi("/api/compras/exportar", { tipo: "reposicao", status: "conferir inventário", classe: s.classe, categoria: s.categoria }); },
  });
}

// ===================================================================== estoque excessivo
async function secaoExcesso(el) {
  const resumo = await api("/api/compras/resumo");
  el.innerHTML = `
    <div class="grade c3">
      <div class="bloco"><span class="rotulo">Capital parado</span><span class="valor">${moedaCurta(resumo.geral.capital_parado)}</span>
        <span class="detalhe">estoque acima de 12 meses de venda, a custo</span></div>
      <div class="bloco"><span class="rotulo">Estoque total a custo</span><span class="valor">${moedaCurta(resumo.geral.valor_estoque)}</span>
        <span class="detalhe">${numero(resumo.geral.produtos)} produtos com previsão</span></div>
      <div class="bloco"><span class="rotulo">Parte parada</span><span class="valor">${numero(100 * resumo.geral.capital_parado / resumo.geral.valor_estoque)}%</span>
        <span class="detalhe">do estoque a custo</span></div>
    </div>
    <article class="cartao" id="lista"><header><div><h2>${chipStatus("estoque excessivo")}</h2>
      <p>Produtos com estoque para mais de 12 meses de venda prevista. Candidatos a promoção, devolução ao fornecedor ou parar de repor.</p></div>
      <a class="botao leve" id="baixar">${baixar}Baixar planilha</a></header></article>`;
  const lista = el.querySelector("#lista");
  await listaComFiltros(lista, {
    ordenarPadrao: "-valor_excesso", vazio: "Nenhum produto com estoque excessivo.",
    colunas: [
      { titulo: "Produto", ordem: "descricao_produto", html: (l) => produtoCelula(l.descricao_produto, l.cod_previsao, l.categoria) },
      { titulo: "Classe", ordem: "classe_ahp", html: (l) => chipClasse(l.classe_ahp) },
      { titulo: "Estoque (banco)", n: 1, ordem: "estoque_banco", html: (l) => numero(l.estoque_banco) },
      { titulo: "Venda prevista por mês", n: 1, html: (l) => numero(l.venda_mensal_prevista, 1) },
      { titulo: "Cobertura", n: 1, ordem: "cobertura_meses", html: (l) => cobertura(l.cobertura_meses) },
      { titulo: "Unidades a mais", n: 1, html: (l) => unidades(l.unidades_excesso) },
      { titulo: "Valor parado", n: 1, ordem: "valor_excesso", html: (l) => moeda(l.valor_excesso), classe: () => "destaque" },
    ],
    consulta: (f) => api("/api/compras/reposicao", { ...f, status: "estoque excessivo" }),
    aoMontar: (_, s) => { lista.querySelector("#baixar").href = urlApi("/api/compras/exportar", { tipo: "reposicao", status: "estoque excessivo", classe: s.classe, categoria: s.categoria }); },
  });
}

export default {
  titulo: "Compras",
  secoes: [
    { id: "mes", nome: "Compras do mês", titulo: "Compras do mês", subtitulo: "O que comprar, quanto e quanto custa · escolha o mês" },
    { id: "volta", nome: "Volta às aulas", subtitulo: "Compra única para dezembro a fevereiro" },
    { id: "conferir", nome: "Conferir inventário", subtitulo: "Estoque negativo no banco: contar na prateleira" },
    { id: "excesso", nome: "Estoque excessivo", subtitulo: "Dinheiro parado em estoque" },
  ],
  async mostrar(el, { secao, params }) {
    return { mes: secaoMes, volta: secaoVolta, conferir: secaoConferir, excesso: secaoExcesso }[secao](el, params);
  },
};
