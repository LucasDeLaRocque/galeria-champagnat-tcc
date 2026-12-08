// Formatação no padrão brasileiro (R$ 1.234,56 · 12,5% · set/2026).
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const vazio = (v) => v === null || v === undefined || Number.isNaN(v);

export const moeda = (v, casas = 0) => vazio(v) ? "—"
  : v.toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: casas, maximumFractionDigits: casas });

export function moedaCurta(v) {
  if (vazio(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e6) return `R$ ${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 2 })} mi`;
  if (a >= 1e4) return `R$ ${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil`;
  return moeda(v);
}

export const numero = (v, casas = 0) => vazio(v) ? "—"
  : v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });

export const pct = (v, casas = 1) => vazio(v) ? "—"
  : (v * 100).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }) + "%";

// unidades para comprar ou ter: sempre um número inteiro, arredondado para cima (não existe meia caneta)
export const unidades = (v) => vazio(v) ? "—" : numero(Math.max(0, Math.ceil(v - 1e-9)));

export function mes(aaaamm, longo = false) {
  if (!aaaamm) return "—";
  const [a, m] = aaaamm.split("-").map(Number);
  return longo ? `${MESES[m - 1]}/${a}` : `${MESES[m - 1]}/${String(a).slice(2)}`;
}

export const data = (iso) => iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—";

export function cobertura(v) {
  if (vazio(v)) return "sem venda prevista";
  if (v === 0) return "sem estoque";
  if (v > 99) return "mais de 99 meses";
  return `${numero(v, 1)} ${v >= 1 && v < 2 ? "mês" : "meses"}`;
}

// formata o valor de um card conforme o "formato" gravado no banco
export function porFormato(v, formato) {
  switch (formato) {
    case "moeda": return Math.abs(v) >= 1e4 ? moedaCurta(v) : moeda(v, 2);
    case "percentual": return pct(v);
    case "inteiro": return numero(v);
    default: return numero(v, 2);
  }
}

// escapa texto vindo do banco antes de colocar no HTML
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
