// Indicadores: o desempenho geral pelo AHP e os 13 indicadores, um setor por seção.
// Clicar num card mostra a explicação dele e, quando existe, a série mês a mês.
import { api } from "../api.js";
import { porFormato, pct, numero, moedaCurta, moeda, mes, esc } from "../formatos.js";
import { linhas, barras, alinhar, COR, mostrarDica, esconderDica } from "../graficos.js";

const COR_SETOR = { Vendas: "var(--p3)", Clientes: "var(--p8)", Estoque: "var(--p7)", "Previsão": "var(--p1)" };

// para cada card: série mensal, se subir é bom (+1) ou ruim (-1), e o que ele quer dizer
const INFO = {
  "GMROI": { melhor: 1, texto: "Margem bruta dos últimos 12 meses ÷ estoque a custo. Diz quantos reais de margem cada R$ 1 parado em estoque gera por ano. Abaixo de 1, o estoque rende menos do que custa; no varejo de papelaria, 2 a 3 é comum." },
  "Faturamento líquido (12m)": { serie: "Faturamento líquido (mês)", tipo: "barras", melhor: 1, texto: "Vendas menos devoluções (balcão + encomendas do colégio), somadas nos últimos 12 meses. O gráfico mostra cada mês: o pico de janeiro é a volta às aulas." },
  "Margem bruta": { serie: "Margem bruta", melhor: 1, texto: "(Faturamento − custo) ÷ faturamento, nas vendas com custo confiável, em 12 meses móveis." },
  "Ticket médio": { serie: "Ticket médio", melhor: 1, texto: "Faturamento do balcão ÷ número de vendas do balcão, em 12 meses móveis. As encomendas do colégio ficam de fora porque são grandes e distorceriam a média." },
  "Taxa de recompra (12m)": { serie: "Taxa de recompra (12m)", melhor: 1, texto: "Dos clientes identificados (com CPF) que compraram nos 12 meses anteriores, quantos voltaram a comprar nos últimos 12. Mede fidelidade." },
  "Intervalo médio entre compras": { serie: "Intervalo médio entre compras (dias)", melhor: -1, texto: "Mediana de dias entre uma visita e a seguinte, para clientes com 2 ou mais visitas nos últimos 24 meses. Quanto menor, mais vezes o cliente volta." },
  "Lifetime Value": { serie: "Lifetime Value (R$ de margem)", melhor: 1, texto: "Margem média por cliente ativo no ano × tempo de vida esperado (1 ÷ (1 − recompra)). Quanto um cliente deixa de margem enquanto compra na loja." },
  "Disponibilidade": { melhor: 1, texto: "Dos produtos com venda prevista no mês, quantos têm estoque no banco. Medido só no mês de referência: o sistema guarda apenas o estoque de hoje." },
  "Giro do estoque": { melhor: 1, texto: "Custo das vendas dos últimos 12 meses ÷ estoque atual a custo: quantas vezes o estoque 'roda' por ano." },
  "Capital parado": { melhor: -1, texto: "Valor a custo do estoque acima de 12 meses de venda prevista. Dinheiro que poderia estar em outra coisa. Veja a lista em Compras → estoque excessivo." },
  "Erro da previsão (WAPE trimestral)": { melhor: -1, texto: "Soma dos erros absolutos ÷ soma do real, com produto e trimestre somados. Mede a previsão em uso (1 mês à frente, refeita todo mês, com a correção do viés) nos últimos 12 meses." },
  "Viés da previsão": { melhor: -1, texto: "Soma de (previsto − real) ÷ soma do real. Positivo = a previsão tende a passar do real. Já é medido depois da correção mensal do viés (por grupo e por produto), nos últimos 12 meses." },
  "Sinal de rastreamento": { serie: "Sinal de rastreamento (loja)", melhor: -1, limites: true, texto: "Soma acumulada dos erros ÷ erro médio absoluto, na venda total da loja, nos últimos 12 meses da previsão em uso. Perto de zero é o normal; passar de ±4 é o alarme de que a previsão 'desregulou' (ficou errando sempre para o mesmo lado)." },
};

const fmtSerie = (nome) => {
  if (/Faturamento|Ticket|Lifetime/.test(nome)) return (v, eixo) => (eixo ? moedaCurta(v) : moeda(v, nome.includes("Ticket") ? 2 : 0));
  if (/Margem|recompra|%/.test(nome)) return (v) => pct(v);
  if (/Intervalo/.test(nome)) return (v) => `${numero(v)} dias`;
  return (v) => numero(v, 1);
};

function variacao(card) {
  if (card.variacao === null || card.variacao === undefined) return "";
  const melhor = INFO[card.indicador]?.melhor || 1;
  const sinal = card.variacao > 0 ? 1 : card.variacao < 0 ? -1 : 0;
  const classe = sinal === 0 ? "neutro" : sinal === melhor ? "bom" : "ruim";
  const seta = sinal > 0 ? "▲" : sinal < 0 ? "▼" : "•";
  return `<span class="variacao ${classe}">${seta} ${pct(Math.abs(card.variacao))} <span style="font-weight:400;color:var(--mudo)">vs. 12 meses antes</span></span>`;
}

function cardHtml(c) {
  const alarme = c.indicador === "Sinal de rastreamento" && Math.abs(c.valor) > 4
    ? `<span class="alarme">⚠ em alarme</span>` : "";
  return `<button class="ind" data-ind="${esc(c.indicador)}">
      <span class="nome">${esc(c.indicador)}</span>
      <span class="valor">${porFormato(c.valor, c.formato)}</span>
      <span class="unidade">${esc(c.unidade === "%" || c.unidade === "R$" ? "" : c.unidade)}</span>
      ${variacao(c)}${alarme}
      <span class="apoio">${esc(c.apoio || "")}</span>
    </button>`;
}


// ------------------------------------------------------------------ um setor: seus cards + gráfico do escolhido
async function setor(el, nome) {
  const { principal: g, cards } = await api("/api/visao-geral");
  const todos = [g, ...cards].map((c) => (c.indicador === "GMROI" ? { ...c, setor: "Estoque" } : c));
  const doSetor = todos.filter((c) => c.setor === nome);
  el.innerHTML = `
    ${nome === "Estoque" ? `<article class="cartao heroi">
        <div><div class="rotulo">Indicador principal · GMROI</div>
          <div class="grande">${numero(g.valor, 2)}<small>R$ de margem por R$ 1 em estoque</small></div></div>
        <div><h2>Cada real parado em estoque rendeu ${moeda(g.valor, 2)} de margem nos últimos 12 meses</h2>
          <p>${esc(g.apoio)}. Junta os dois lados da gestão: vender com margem e não deixar dinheiro parado na prateleira.</p></div>
        <img src="img/mascote_acenando.svg" alt=""></article>` : ""}
    <section class="setor" style="--cor-setor:${COR_SETOR[nome] || "var(--p3)"}">
      <div class="grade c3">${doSetor.filter((c) => c.indicador !== "GMROI").map(cardHtml).join("")}</div>
    </section>
    <article class="cartao" id="detalhe"></article>`;

  const selecionar = async (ind) => {
    el.querySelectorAll(".ind").forEach((b) => b.classList.toggle("selecionado", b.dataset.ind === ind));
    const card = todos.find((c) => c.indicador === ind), info = INFO[ind] || {};
    const det = el.querySelector("#detalhe");
    det.innerHTML = `<header><div><h2>${esc(ind)}</h2><p>${esc(info.texto || "")}</p></div></header>
      <div id="grafico-ind">${info.serie ? "" : `<p class="explica">Este indicador é medido só no mês de referência (${mes(card.mes_referencia, true)}), porque o sistema da loja guarda só o estoque de hoje. Rodando o processamento todo mês, a série vai se formando.</p>`}</div>`;
    if (!info.serie) return;
    const serie = await api("/api/indicadores/serie", { nome: info.serie, desde: info.tipo === "barras" ? "2023-09" : "2019-01" });
    const fmt = fmtSerie(info.serie);
    const alvo = det.querySelector("#grafico-ind");
    if (info.tipo === "barras") {
      barras(alvo, { x: serie.map((d) => d.mes), series: [{ nome: info.serie, cor: COR.real, valores: serie.map((d) => d.valor) }], fmtY: fmt });
    } else {
      const { x, valores } = alinhar([{ dados: serie, campo: "valor" }]);
      const series = [{ nome: info.serie, cor: COR.real, valores: valores[0], marcadores: x.length <= 24 }];
      if (info.limites) {
        series.push({ nome: "limite +4", cor: COR.partes, valores: x.map(() => 4), tracejado: true, largura: 1.5 });
        series.push({ nome: "limite −4", cor: COR.partes, valores: x.map(() => -4), tracejado: true, largura: 1.5 });
      }
      linhas(alvo, { x, series, fmtY: fmt });
    }
  };
  el.querySelectorAll(".ind").forEach((b) => b.addEventListener("click", () => selecionar(b.dataset.ind)));
  el.querySelector(".heroi")?.addEventListener("click", () => selecionar("GMROI"));
  const primeiro = doSetor.find((c) => INFO[c.indicador]?.serie) || doSetor[0];
  selecionar(nome === "Estoque" ? "GMROI" : primeiro.indicador);
}

// ------------------------------------------------------------------ desempenho geral (AHP)
const fmtRef = (ind, v) => {
  if (v === null || v === undefined) return "—";
  if (/Crescimento/.test(ind)) return (v > 0 ? "+" : "") + pct(v);
  if (/Intervalo/.test(ind)) return `${numero(v)} dias`;
  if (/GMROI|Giro|Sinal/.test(ind)) return numero(v, 2);
  return pct(v);
};
const corNota = (n) => (n >= 0.7 ? "var(--ok)" : n >= 0.4 ? "#b7791f" : "var(--comprar)");

const COR_BLOCO = { Vendas: "#ee7437", Clientes: "#eb5d9d", Estoque: "#7aa84a", "Previsão": "#901442" };

function anel(nota, cor) {
  const r = 62, c = 2 * Math.PI * r;
  return `<div class="anel"><svg viewBox="0 0 150 150">
      <circle cx="75" cy="75" r="${r}" fill="none" stroke="rgba(23,50,77,.08)" stroke-width="14"/>
      <circle cx="75" cy="75" r="${r}" fill="none" stroke="${cor}" stroke-width="14" stroke-linecap="round"
        stroke-dasharray="${(nota * c).toFixed(1)} ${c.toFixed(1)}"/></svg>
    <div class="meio"><div><b style="color:${cor}">${numero(nota * 100)}</b><span>nota do setor</span></div></div></div>`;
}

async function desempenho(el) {
  const d = await api("/api/indicadores/desempenho");
  const nota = d.nota_geral;
  const frase = nota >= 70 ? "bom" : nota >= 50 ? "razoável" : "abaixo do esperado";
  const porSetor = d.setores.map((s) => ({ ...s, inds: d.indicadores.filter((i) => i.setor === s.setor) }));
  el.innerHTML = `
    <article class="cartao revelar">
      <div class="nota-geral">
        <div><div class="grande">${numero(nota)}<small> / 100</small></div>
          <div class="explica" style="margin-top:6px">desempenho ${frase} em ${mes(d.mes_referencia, true)}</div></div>
        <div>
          <div class="medidor" style="height:18px"><div style="width:${nota}%"></div></div>
          <p class="explica" style="margin-top:12px">Cada indicador ganha uma <b>nota de 0 a 100</b> conforme fica entre um "pior" e um "melhor".
            As notas são somadas com <b>pesos do AHP</b> em dois níveis: o peso de cada setor e, dentro do setor, o peso de cada indicador.
            Passe o mouse sobre um indicador para ver os detalhes.</p>
        </div>
      </div>
    </article>
    <div class="grade c4 revelar">${d.setores.map((s) => `
      <a class="bloco clicavel" href="#/indicadores/${{ "Vendas": "vendas", "Clientes": "clientes", "Estoque": "estoque", "Previsão": "previsao" }[s.setor]}" style="text-decoration:none;color:inherit">
        <span class="rotulo">${esc(s.setor)} · peso ${pct(s.peso, 0)}</span>
        <span class="valor" style="color:${corNota(s.nota)}">${numero(s.nota * 100)}<small style="font-size:14px;color:var(--mudo);font-weight:500"> / 100</small></span>
        <div class="medidor p"><div style="width:${s.nota * 100}%;background:${corNota(s.nota)}"></div></div>
        <span class="detalhe">${numero(s.contribuicao, 1)} pontos na nota geral</span></a>`).join("")}
    </div>
    <div class="grade c2" style="grid-template-columns:minmax(0,1fr)">${porSetor.map((s) => `
      <article class="cartao revelar"><div class="setor-bloco" style="--cor:${COR_BLOCO[s.setor]}">
        <div><h3><i></i>${esc(s.setor)}</h3>
          ${s.inds.map((i) => `<div class="linha-ind" data-ind="${esc(i.indicador)}">
              <span class="nome">${esc(i.indicador)}<small>hoje: ${fmtRef(i.indicador, i.valor)}</small></span>
              <div class="trilho"><div style="width:${Math.max(2, i.nota * 100)}%;background:${corNota(i.nota)}"></div></div>
              <b style="color:${corNota(i.nota)}">${numero(i.nota * 100)}</b></div>`).join("")}
        </div>
        ${anel(s.nota, corNota(s.nota))}
      </div></article>`).join("")}
    </div>`;

  // detalhes ao passar o mouse
  const porNome = Object.fromEntries(d.indicadores.map((i) => [i.indicador, i]));
  el.querySelectorAll(".linha-ind").forEach((ln) => {
    const i = porNome[ln.dataset.ind];
    const html = `<b>${esc(i.indicador)}</b>
      <div class="linha"><span>Hoje</span><b>${fmtRef(i.indicador, i.valor)}</b></div>
      <div class="linha"><span>Pior (nota 0)</span><b>${fmtRef(i.indicador, i.pior)}</b></div>
      <div class="linha"><span>Melhor (nota 100)</span><b>${fmtRef(i.indicador, i.meta)}</b></div>
      <div class="linha"><span>Peso no setor</span><b>${pct(i.peso_interno)}</b></div>
      <div class="linha"><span>Peso na nota geral</span><b>${pct(i.peso_global)}</b></div>
      <div class="linha"><span>Pontos na nota geral</span><b>${numero(i.contribuicao, 1)}</b></div>
      <div style="max-width:260px;margin-top:6px;color:rgba(255,255,255,.75);white-space:normal">${esc(i.origem)}</div>`;
    ln.addEventListener("mousemove", (ev) => mostrarDica(ev, html));
    ln.addEventListener("mouseleave", esconderDica);
  });
  const obs = new IntersectionObserver((itens) => itens.forEach((it) => {
    if (it.isIntersecting) { it.target.classList.add("visivel"); obs.unobserve(it.target); }
  }), { threshold: 0.05 });
  el.querySelectorAll(".revelar").forEach((n) => obs.observe(n));
}

const SETOR = { vendas: "Vendas", clientes: "Clientes", estoque: "Estoque", previsao: "Previsão" };

export default {
  titulo: "Indicadores",
  secoes: [
    { id: "geral", nome: "Desempenho geral", subtitulo: "Uma nota de 0 a 100 juntando os 13 indicadores com os pesos do AHP" },
    { id: "vendas", nome: "Vendas", subtitulo: "Faturamento, margem e ticket médio · 12 meses móveis" },
    { id: "clientes", nome: "Clientes", subtitulo: "Recompra, intervalo entre compras e lifetime value · clientes com CPF" },
    { id: "estoque", nome: "Estoque", subtitulo: "GMROI, disponibilidade, giro e capital parado · mês de referência" },
    { id: "previsao", nome: "Previsão", subtitulo: "Erro, viés e sinal de rastreamento · previsão em uso, últimos 12 meses" },
  ],
  async mostrar(el, { secao }) {
    if (secao === "geral") return desempenho(el);
    return setor(el, SETOR[secao]);
  },
};
