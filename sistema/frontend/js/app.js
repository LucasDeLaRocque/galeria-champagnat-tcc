// Navegação. O endereço depois do # diz a aba e a seção: #/compras/volta  ->  aba "compras", seção "volta".
// Abas ficam no topo; as seções da aba aberta ficam na lateral (cada seção mostra uma coisa só).
import { api } from "./api.js";
import { data, mes, esc } from "./formatos.js";
import inicio from "./telas/inicio.js";
import visao from "./telas/visao.js";
import indicadores from "./telas/indicadores.js";
import compras from "./telas/compras.js";
import produto from "./telas/produto.js";
import previsao from "./telas/previsao.js";
import encomendas from "./telas/encomendas.js";
import configuracoes from "./telas/configuracoes.js";

// ordem das abas no topo
const ABAS = [
  ["", "Início", inicio], ["visao", "Visão geral", visao], ["indicadores", "Indicadores", indicadores],
  ["compras", "Compras", compras], ["produto", "Produtos", produto], ["previsao", "Previsão", previsao],
  ["encomendas", "Encomendas do colégio", encomendas], ["configuracoes", "Configurações", configuracoes],
];
export const estado = { status: null };

function lerEndereco() {
  const [caminho, busca = ""] = location.hash.replace(/^#\/?/, "").split("?");
  const [aba = "", ...partes] = caminho.split("/").filter(Boolean);
  return { aba, partes, params: Object.fromEntries(new URLSearchParams(busca)) };
}

let chamada = 0;   // evita que uma tela antiga, que demorou a carregar, apareça por cima da nova

async function mostrar() {
  const { aba, partes, params } = lerEndereco();
  const [id, , modulo] = ABAS.find(([i]) => i === aba) || ABAS[0];
  const secoes = modulo.secoes || [];
  const secao = secoes.find((s) => s.id === partes[0]) || (modulo.secaoLivre?.(partes) ? null : secoes[0]);

  document.querySelectorAll("#abas a").forEach((a) => a.classList.toggle("ativo", a.dataset.aba === id));
  const lateral = document.getElementById("secoes");
  lateral.hidden = !secoes.length;
  lateral.innerHTML = secoes.length ? `<div class="titulo-secoes">${esc(modulo.titulo)}</div>` +
    secoes.map((s) => `<a href="#/${id}/${s.id}" class="${secao && s.id === secao.id ? "ativo" : ""}">${esc(s.nome)}</a>`).join("") +
    `<div class="petalas" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>` : "";

  document.querySelector(".topo").hidden = !!modulo.semTopo;
  document.body.classList.toggle("pagina-inicio", id === "");
  const titulo = secao ? (secao.titulo || secao.nome) : modulo.titulo;
  document.getElementById("titulo").textContent = titulo;
  document.getElementById("subtitulo").textContent = (secao?.subtitulo ?? modulo.subtitulo?.(estado)) || "";
  document.title = `${titulo} · Galeria Champagnat`;

  const conteudo = document.getElementById("conteudo");
  conteudo.innerHTML = `<div class="carregando">Carregando…</div>`;
  const minha = ++chamada;
  const alvo = document.createElement("div");
  alvo.style.display = "contents";
  try {
    await modulo.mostrar(alvo, { secao: secao?.id, partes: secao ? partes.slice(1) : partes, params, estado });
    if (minha !== chamada) return;
    conteudo.replaceChildren(alvo);
  } catch (e) {
    if (minha !== chamada) return;
    conteudo.innerHTML = `<div class="erro"><b>Não deu para carregar.</b> ${esc(e.message)}<br>
      Confira se o servidor está ligado (<code>python iniciar_dashboard.py</code>) e se o banco foi gerado
      (<code>python executar_processamento.py --sem-previsao</code>).</div>`;
    console.error(e);
  }
  window.scrollTo({ top: 0 });
}

async function iniciar() {
  document.getElementById("abas").innerHTML = ABAS.map(([id, nome]) =>
    `<a href="#/${id}" data-aba="${id}">${esc(nome)}</a>`).join("");
  try {
    estado.status = await api("/api/status");
    const u = estado.status.ultima_execucao;
    document.getElementById("atualizacao").innerHTML = u
      ? `Dados até ${mes(u.data_corte, true)} · atualizado em ${data(u.fim)}` : "";
  } catch {
    document.getElementById("atualizacao").textContent = "Sem conexão com a API";
  }
  addEventListener("hashchange", mostrar);
  mostrar();
}

iniciar();
