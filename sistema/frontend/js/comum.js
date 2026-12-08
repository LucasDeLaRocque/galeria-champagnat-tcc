// Pedaços de HTML usados em várias telas: chips de status e classe, tabela com ordenação, paginação.
import { esc, numero } from "./formatos.js";

const ICONE = {
  comprar: '<svg viewBox="0 0 24 24"><path d="M7 18a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm10 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM5.2 4H2v2h2l3.6 7.6L6.2 16H19v-2H8.1l1-2h7.5l3.9-7H6.2z"/></svg>',
  conferir: '<svg viewBox="0 0 24 24"><path d="M1 21h22L12 2zm12-3h-2v-2h2zm0-4h-2v-4h2z"/></svg>',
  excesso: '<svg viewBox="0 0 24 24"><path d="M4 10h16v10H4zm-1-5h18v3H3z"/></svg>',
  ok: '<svg viewBox="0 0 24 24"><path d="m9 16.2-4.2-4.2-1.4 1.4L9 19 21 7l-1.4-1.4z"/></svg>',
};
const CLASSE_STATUS = { "comprar": "comprar", "conferir inventário": "conferir", "estoque excessivo": "excesso", "ok": "ok" };

export function chipStatus(status) {
  const c = CLASSE_STATUS[status] || "ok";
  return `<span class="chip st-${c}">${ICONE[c]}${esc(status)}</span>`;
}

export const chipClasse = (classe) => classe
  ? `<span class="chip classe classe-${classe}" title="Classe ${classe} (ABC com AHP)">${classe}</span>` : "—";

export function produtoCelula(desc, cod, categoria) {
  return `<div class="desc">${esc(desc)}</div><div class="cod">${cod} · ${esc((categoria || "").trim().toLowerCase())}</div>`;
}

// colunas: [{titulo, campo?, ordem? (nome para a API), n? (número, alinhado à direita), html(linha)}]
export function tabela(colunas, linhas, { ordenar = "", aoClicarLinha = null, vazio = "Nada encontrado com esses filtros." } = {}) {
  if (!linhas.length) {
    return `<div class="vazio"><img src="img/mascote_lendo.svg" alt=""><span>${esc(vazio)}</span></div>`;
  }
  const seta = (c) => {
    if (!c.ordem) return "";
    if (ordenar === c.ordem) return '<span class="seta">▲</span>';
    if (ordenar === "-" + c.ordem) return '<span class="seta">▼</span>';
    return "";
  };
  return `<div class="tabela-caixa"><table>
    <thead><tr>${colunas.map((c) => `<th class="${c.n ? "n" : ""}" ${c.ordem ? `data-ordem="${c.ordem}"` : ""}>${c.titulo}${seta(c)}</th>`).join("")}</tr></thead>
    <tbody>${linhas.map((l, i) => `<tr ${aoClicarLinha ? `class="link" data-i="${i}"` : ""}>${colunas.map((c) =>
      `<td class="${c.n ? "n" : ""} ${c.classe ? c.classe(l) : ""}">${c.html(l)}</td>`).join("")}</tr>`).join("")}</tbody>
  </table></div>`;
}

// liga os cliques da tabela: cabeçalho ordena (1º clique decrescente, 2º crescente), linha abre o produto
export function ligarTabela(el, linhas, { aoOrdenar, aoClicarLinha, ordenar }) {
  el.querySelectorAll("th[data-ordem]").forEach((th) => th.addEventListener("click", () => {
    const campo = th.dataset.ordem;
    aoOrdenar(ordenar === "-" + campo ? campo : "-" + campo);
  }));
  if (aoClicarLinha) {
    el.querySelectorAll("tbody tr.link").forEach((tr) => tr.addEventListener("click", () => aoClicarLinha(linhas[+tr.dataset.i])));
  }
}

export function paginacao(total, pagina, limite) {
  const paginas = Math.max(1, Math.ceil(total / limite));
  return `<div class="paginacao"><span>${numero(total)} produtos · página ${pagina} de ${paginas}</span>
    <button data-pag="${pagina - 1}" ${pagina <= 1 ? "disabled" : ""}>‹ anterior</button>
    <button data-pag="${pagina + 1}" ${pagina >= paginas ? "disabled" : ""}>próxima ›</button></div>`;
}

export function opcoes(lista, selecionado, rotuloVazio) {
  return `<option value="">${rotuloVazio}</option>` + lista.map((v) =>
    `<option value="${esc(v)}" ${v === selecionado ? "selected" : ""}>${esc(v.trim())}</option>`).join("");
}

// espera o usuário parar de digitar antes de buscar
export function aoDigitar(input, funcao, ms = 300) {
  let t;
  input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => funcao(input.value), ms); });
}
