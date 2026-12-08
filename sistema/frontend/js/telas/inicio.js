// Início: página de entrada (landing). Abre limpa (frase, logo e adesivos sobre um gradiente) e,
// ao rolar, mostra a loja em faixas coloridas: o que precisa de atenção, faturamento, dias e horários,
// vendedores e atalhos para as outras telas.
import { api } from "../api.js";
import { moedaCurta, pct, numero, mes, esc } from "../formatos.js";
import { secaoFaturamento, secaoHorarios, secaoVendedores } from "./visao.js";

const ICONE = {
  critico: '<svg viewBox="0 0 24 24"><path d="M1 21h22L12 2zm12-3h-2v-2h2zm0-4h-2v-4h2z"/></svg>',
  atencao: '<svg viewBox="0 0 24 24"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15h-2v-6h2zm0-8h-2V7h2z"/></svg>',
  info: '<svg viewBox="0 0 24 24"><path d="M3.5 18.5 9.5 12.5l4 4L22 8l-1.4-1.4-7.1 7.1-4-4L2 17z"/></svg>',
};
const GRUPO = { critico: "Urgente", atencao: "Precisa de atenção", info: "Para acompanhar" };
const SETA = '<svg viewBox="0 0 24 24"><path d="M12 16.5 5 9.5l1.4-1.4 5.6 5.6 5.6-5.6L19 9.5z"/></svg>';

// adesivos: posição (em % da tela), giro, tamanho. Os de texto usam as cores das pétalas.
const ADESIVOS = [
  { tipo: "img", src: "img/mascote_acenando.svg", top: "16%", left: "6%", w: "150px", r: "-8deg" },
  { tipo: "img", src: "img/lotus.svg", top: "14%", left: "78%", w: "150px", r: "10deg" },
  { tipo: "img", src: "img/mascote_lendo.svg", top: "60%", left: "84%", w: "130px", r: "7deg", celular: false },
  { tipo: "img", src: "img/logo.svg", top: "70%", left: "4%", w: "170px", r: "-6deg", celular: false },
  { tipo: "txt", texto: "Volta às aulas", cor: "#e85130", top: "38%", left: "10%", r: "-12deg", celular: false },
  { tipo: "txt", texto: "Uniformes", cor: "#7aa84a", top: "42%", left: "80%", r: "8deg", celular: false },
  { tipo: "txt", texto: "Livros", cor: "#901442", top: "84%", left: "62%", r: "-5deg", celular: false },
  { tipo: "txt", texto: "Cadernos", cor: "#f7a536", top: "10%", left: "36%", r: "4deg", celular: false },
  { tipo: "txt", texto: "Material escolar", cor: "#eb5d9d", top: "86%", left: "22%", r: "6deg", celular: false },
];

function adesivosHtml(d) {
  const fm = d.faturamento_mes;
  const vidro = [
    { top: "26%", left: "58%", r: "4deg", titulo: `Faturamento ${mes(fm.mes)}`, valor: moedaCurta(fm.valor),
      extra: fm.variacao === null ? "" : `${fm.variacao >= 0 ? "▲" : "▼"} ${pct(Math.abs(fm.variacao))} vs. ano anterior` },
    { top: "66%", left: "26%", r: "-4deg", titulo: "Desempenho geral", valor: `${numero(d.desempenho)}/100`, extra: "nota pelo AHP" },
  ];
  return ADESIVOS.map((a) => {
    const est = `top:${a.top};left:${a.left};--r:${a.r};${a.w ? `width:${a.w}` : ""}`;
    const cls = `adesivo ${a.tipo} ${a.celular === false ? "esconde-celular" : ""}`;
    return a.tipo === "img"
      ? `<div class="${cls}" style="${est}" aria-hidden="true"><img src="${a.src}" alt=""></div>`
      : `<div class="${cls}" style="${est};background:${a.cor}" aria-hidden="true">${a.texto}</div>`;
  }).join("") + vidro.map((v) =>
    `<div class="adesivo vidro esconde-celular" style="top:${v.top};left:${v.left};--r:${v.r}"><small>${esc(v.titulo)}</small>
       <b>${esc(v.valor)}</b>${v.extra ? `<span>${esc(v.extra)}</span>` : ""}</div>`).join("");
}

function faixa(id, cor, olho, titulo, texto) {
  return `<section class="faixa ${cor}" id="${id}"><div class="dentro-faixa">
    <div class="cab-faixa revelar"><div class="olho">${olho}</div><h2>${titulo}</h2>${texto ? `<p>${texto}</p>` : ""}</div>
    <div class="corpo-faixa revelar" style="display:flex;flex-direction:column;gap:20px"></div></div></section>`;
}

function atencaoHtml(alertas, d) {
  const fm = d.faturamento_mes;
  let grupoAtual = "";
  const lista = alertas.map((a) => {
    const cab = a.nivel !== grupoAtual ? `<div class="grupo-alerta">${GRUPO[a.nivel]}</div>` : "";
    grupoAtual = a.nivel;
    return `${cab}<a class="alerta ${a.nivel}" href="${a.link}">
      <span class="tarja"></span><span class="icone">${ICONE[a.nivel]}</span>
      <div><h3>${esc(a.titulo)}</h3><p>${esc(a.texto)}</p></div>
      <div class="lado">${a.valor ? `<b>${esc(a.valor)}</b>` : ""}<span>ver →</span></div></a>`;
  }).join("");
  const variacao = fm.variacao === null ? "" :
    `<span class="variacao ${fm.variacao >= 0 ? "bom" : "ruim"}">${fm.variacao >= 0 ? "▲" : "▼"} ${pct(Math.abs(fm.variacao))}
     <span style="font-weight:400;color:var(--mudo)">vs. ${mes(fm.mes.replace(/^\d{4}/, (a) => a - 1))}</span></span>`;
  return `
    <div class="grade c4">
      <a class="bloco clicavel" href="#/visao/faturamento" style="text-decoration:none;color:inherit">
        <span class="rotulo">Faturamento de ${mes(fm.mes, true)}</span><span class="valor">${moedaCurta(fm.valor)}</span>${variacao}</a>
      <a class="bloco clicavel" href="#/indicadores/geral" style="text-decoration:none;color:inherit">
        <span class="rotulo">Desempenho geral (AHP)</span>
        <span class="valor">${numero(d.desempenho)} <small style="font-size:14px;font-weight:500;color:var(--mudo)">de 100</small></span>
        <div class="medidor" style="margin-top:6px"><div style="width:${d.desempenho}%"></div></div></a>
      <a class="bloco clicavel" href="#/compras/mes" style="text-decoration:none;color:inherit">
        <span class="rotulo">Comprar agora (${mes(d.comprar_agora.mes)})</span>
        <span class="valor">${numero(d.comprar_agora.produtos)} <small style="font-size:14px;font-weight:500">produtos</small></span>
        <span class="detalhe">${moedaCurta(d.comprar_agora.valor)} a custo</span></a>
      <a class="bloco clicavel" href="#/compras/volta" style="text-decoration:none;color:inherit">
        <span class="rotulo">Volta às aulas (a partir de ${mes(d.volta_aulas.inicio)})</span>
        <span class="valor">${moedaCurta(d.volta_aulas.valor)}</span><span class="detalhe">ainda falta comprar, a custo</span></a>
    </div>
    <section class="alertas">${lista || `<div class="vazio"><img src="img/mascote_acenando.svg" alt=""><b>Tudo certo por aqui.</b></div>`}</section>`;
}

const ATALHOS = [
  ["#/indicadores/geral", "Indicadores", "Os 13 indicadores e a nota de desempenho pelo AHP."],
  ["#/compras/mes", "Compras", "O que comprar em cada mês e na volta às aulas."],
  ["#/produto/busca", "Produtos", "A ficha de cada produto, com a previsão mês a mês."],
  ["#/previsao/total", "Previsão", "Quanto a loja deve vender e quanto a previsão acerta."],
];

export default {
  titulo: "Início",
  semTopo: true,

  async mostrar(el) {
    const { alertas, destaques: d } = await api("/api/inicio");
    el.innerHTML = `
      <section class="abertura">
        ${adesivosHtml(d)}
        <div class="centro">
          <span class="selo"><i></i>Dados até ${d.ultima_venda.split("-").reverse().join("/")}</span>
          <h1>A papelaria inteira,<br><span>num só painel.</span></h1>
          <p>Vendas, estoque, previsão e o que comprar na Galeria Champagnat, atualizado a cada processamento.</p>
          <a class="rolar" href="#atencao" data-rolar>role para ver a loja ${SETA}</a>
        </div>
      </section>
      ${faixa("atencao", "clara", "Agora", "O que precisa da sua atenção", "Os alertas da loja, do mais urgente ao que é só para acompanhar. Clique para ir direto à tela certa.")}
      ${faixa("faturamento", "escura", "Vendas", "Como a loja está vendendo", "Faturamento de todos os anos (ou de um ano, mês a mês), com os produtos e as categorias que mais faturam.")}
      ${faixa("horarios", "creme", "Movimento", "Quando a loja vende mais", "Dias da semana e horários de pico. Escolha \"volta às aulas\" para ver dezembro a fevereiro.")}
      ${faixa("vendedores", "lilas", "Equipe", "Quem mais vendeu", "Ranking dos vendedores por valor vendido, com ticket médio e margem.")}
      <section class="faixa escura"><div class="dentro-faixa">
        <div class="cab-faixa revelar"><div class="olho">Explorar</div><h2>Vá mais fundo em cada assunto</h2></div>
        <div class="atalhos revelar">${ATALHOS.map(([h, t, s]) => `<a class="atalho" href="${h}"><b>${t} →</b><span>${s}</span></a>`).join("")}</div>
      </div></section>`;

    el.querySelector("#atencao .corpo-faixa").innerHTML = atencaoHtml(alertas, d);
    el.querySelector("[data-rolar]").addEventListener("click", (e) => {
      e.preventDefault();
      document.getElementById("atencao").scrollIntoView({ behavior: "smooth" });
    });

    // as faixas de vendas reaproveitam as seções da Visão geral (mesmas informações)
    await Promise.all([
      secaoFaturamento(el.querySelector("#faturamento .corpo-faixa")),
      secaoHorarios(el.querySelector("#horarios .corpo-faixa")),
      secaoVendedores(el.querySelector("#vendedores .corpo-faixa")),
    ]);

    // cada bloco aparece quando entra na tela
    const obs = new IntersectionObserver((itens) => itens.forEach((i) => {
      if (i.isIntersecting) { i.target.classList.add("visivel"); obs.unobserve(i.target); }
    }), { threshold: 0.08 });
    el.querySelectorAll(".revelar").forEach((n) => obs.observe(n));
  },
};
