// Tela 6 · Configurações: como atualizar, os parâmetros usados, os pesos do AHP e o histórico.
import { api } from "../api.js";
import { pct, mes, esc, numero } from "../formatos.js";
import { tabela } from "../comum.js";

const NOME_CRITERIO = { faturamento: "Faturamento (12 meses)", margem: "Margem (36 meses)", item_de_lista: "Item de lista (volta às aulas)" };

export default {
  titulo: "Configurações",
  subtitulo: () => "Parâmetros do sistema e histórico de atualizações",

  secoes: [
    { id: "atualizacao", nome: "Atualizar os dados", subtitulo: "Como deixar o painel em dia" },
    { id: "ahp", nome: "AHP do estoque", subtitulo: "Pesos da classificação ABC dos produtos" },
    { id: "parametros", nome: "Parâmetros", subtitulo: "Os valores usados pelo processamento (config.py)" },
    { id: "historico", nome: "Histórico", subtitulo: "Cada vez que o processamento rodou" },
  ],

  async mostrar(el, { secao }) {
    const c = await api("/api/configuracoes");
    const p = Object.fromEntries(c.parametros.map((x) => [x.nome, x.valor]));
    const maxPeso = Math.max(...c.ahp_pesos.map((a) => a.peso));
    el.innerHTML = `
      <div class="grade c2" style="grid-template-columns:minmax(0,1fr)">
        <article class="cartao" data-s="atualizacao">
          <header><div><h2>Como atualizar os dados</h2><p>Depois de exportar as tabelas novas do sistema da loja para a pasta <code>Tabelas CSV</code>.</p></div></header>
          <pre>cd "Tabelas CSV/sistema"
source ../.venv/bin/activate
# refaz a previsão (demora):
python executar_processamento.py
# só estoque e indicadores (rápido):
python executar_processamento.py --sem-previsao</pre>
          <p class="explica">Dados até <b>${mes(p.data_corte, true)}</b> · sugestão de reposição para <b>${mes(p.mes_referencia, true)}</b> · previsão até <b>${mes(p.fim_previsao, true)}</b>.
            Os parâmetros ficam no arquivo <code>config.py</code>; mudou algum, rode o processamento de novo.</p>
        </article>
        <article class="cartao" data-s="ahp">
          <header><div><h2>Pesos do AHP</h2><p>Comparação par a par: faturamento e margem igualmente importantes; cada um 3× mais que ser item de lista.</p></div></header>
          <div class="barras-h">${c.ahp_pesos.map((a) => `<div class="item"><span>${esc(NOME_CRITERIO[a.criterio] || a.criterio)}</span>
            <div class="trilho"><div class="preenche" style="width:${(a.peso / maxPeso) * 100}%"></div></div><b class="num">${pct(a.peso)}</b></div>`).join("")}</div>
          <p class="explica" style="margin-top:14px">Consistência: λmáx = ${numero(+p.ahp_lambda_max, 3)}, IC = ${numero(+p.ahp_ic, 3)},
            RC = ${numero(+p.ahp_rc, 3)} (precisa ficar abaixo de 0,10). Classes: 20% de maior nota = A, 30% seguintes = B, resto = C.
            O AHP do desempenho geral (sobre os indicadores) está em <a href="#/indicadores/geral">Indicadores → Desempenho geral</a>.</p>
        </article>
      </div>
      <article class="cartao" data-s="parametros"><header><h2>Parâmetros usados</h2></header>
        <div id="t-par"></div></article>
      <article class="cartao" data-s="historico"><header><h2>Atualizações</h2></header><div id="t-exe"></div></article>`;

    el.querySelector("#t-par").innerHTML = tabela([
      { titulo: "Parâmetro", html: (l) => `<code>${esc(l.nome)}</code>` },
      { titulo: "Valor", html: (l) => `<span class="num">${esc(l.valor)}</span>` },
      { titulo: "O que é", html: (l) => esc(l.descricao) },
    ], c.parametros);
    el.querySelector("#t-exe").innerHTML = tabela([
      { titulo: "Quando", html: (l) => esc(l.fim.slice(0, 16).split(" ").map((x, i) => (i ? x : x.split("-").reverse().join("/"))).join(" ")) },
      { titulo: "Dados até", html: (l) => mes(l.data_corte, true) },
      { titulo: "Previsão", html: (l) => (l.previsao_refeita ? "refeita" : "reaproveitada") },
      { titulo: "Estoque usado", html: (l) => `<code>${esc(l.arquivo_estoque)}</code>` },
      { titulo: "Duração", n: 1, html: (l) => `${numero(l.duracao_s)} s` },
    ], c.execucoes);
    el.querySelectorAll("[data-s]").forEach((n) => { if (n.dataset.s !== secao) n.remove(); });
  },
};
