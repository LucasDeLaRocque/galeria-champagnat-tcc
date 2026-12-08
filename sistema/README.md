# Sistema da Galeria Champagnat · processamento e banco

Esta pasta junta, num programa só, o que os notebooks 05 (previsão), 06 (estoque) e 08 (indicadores)
fazem, e grava tudo num banco **SQLite** (`dados/galeria.db`), que o dashboard vai ler.

Os notebooks continuam sendo a parte do TCC (onde cada escolha foi testada e explicada).
O sistema é a parte que **roda todo mês**: não testa nada, só aplica o que foi escolhido.

## Preparar o ambiente (uma vez só)

O sistema usa o **mesmo ambiente virtual dos notebooks**: a pasta `.venv` dentro de `Tabelas CSV`
(Python 3.14, com pandas, xgboost e statsforecast). Só falta acrescentar o servidor:

```bash
cd "Tabelas CSV/sistema"
source ../.venv/bin/activate
python -m pip install fastapi uvicorn
```

Depois, toda vez que abrir o terminal: `source ../.venv/bin/activate` (aparece `(.venv)` no começo da linha).
Evite o Python 3.15: com ele o pandas fecha sozinho ao ler as vendas.

## Como rodar

Com o ambiente ativo, dentro desta pasta:

```bash
python executar_processamento.py --sem-previsao   # rápido (~10 s): usa a previsão já feita
python executar_processamento.py                  # completo: treina XGBoost e SARIMAX de novo (demora)
```

O `--sem-previsao` usa a última previsão do sistema (`dados/previsoes.csv`) ou, se ainda não houver,
a do notebook 05 (`saida_modelagem/previsoes.csv`).

## O caminho dos dados

```
saida_modelagem/*.csv  ─┐
resultados/teste_todos_produtos.csv ─┤   (só leitura)
ESTOQUE_aaaammddhhmm.csv ─┘
          │
          ▼
 processamento/entradas.py     lê cada arquivo uma vez só
          │
          ├─ previsao.py       1. trio + reconciliação (regulares) e TSB (demais)
          ├─ estoque.py        2. AHP, estoque de segurança, sugestão de compra
          ├─ indicadores.py    3. os 13 KPIs
          ├─ encomendas.py     4. pedidos do colégio (canal ESCOLA)
          ▼
 processamento/banco.py        5. grava dados/galeria.db
```

| Arquivo | Para que serve |
| --- | --- |
| `config.py` | Pastas e **todos os parâmetros** (corte, k, níveis de serviço, matriz do AHP...). Mudou um parâmetro? É aqui. |
| `executar_processamento.py` | O "botão": roda as etapas em ordem e grava o banco. |
| `processamento/comum.py` | O `log` (tela + `dados/processamento.log`) e os nomes dos grupos. |
| `processamento/vendas.py` | Soma a fact_vendas em tabelas pequenas para a visão geral (mês, produto, vendedor, horário, dia). |
| `dados/` | O que o sistema gera: `galeria.db`, `previsoes.csv` e o log. |

## O banco (`dados/galeria.db`)

| Tabela | Uma linha por | Tela do dashboard |
| --- | --- | --- |
| `produtos` | série de produto | produtos |
| `vendas_mensais` | produto × mês (desde 2021) | ficha do produto |
| `previsoes` | produto × mês futuro | previsão, produto |
| `erros_teste` | produto × mês do teste | previsão (acerto) |
| `estoque_sugestao` | produto com previsão | compras, início |
| `estoque_por_mes` | produto × mês futuro (com o plano de compras) | compras do mês |
| `ahp_pesos` | critério do AHP do estoque | configurações |
| `indicadores_cards`, `indicadores_mensais` | indicador / mês × indicador | indicadores |
| `desempenho_indicadores`, `desempenho_setores` | indicador / setor (AHP dos indicadores) | indicadores → desempenho geral |
| `vendas_mes_loja` | mês × loja | visão geral → faturamento |
| `vendas_produto_mes` | mês × produto | visão geral → produtos e categorias |
| `vendas_vendedor_mes` | mês × loja × vendedor | visão geral → vendedores |
| `vendas_horario`, `vendas_dia` | mês × dia da semana × hora / dia | visão geral → dias e horários |
| `clientes_ano` | ano | visão geral |
| `encomendas` | item de pedido do colégio | encomendas |
| `parametros`, `execucoes` | parâmetro / execução | configurações |

O esquema completo (colunas e o que cada uma significa) está em SQL no topo do `processamento/banco.py`.

Para olhar o banco: extensão **SQLite Viewer** no VS Code, ou no Python:

```python
import sqlite3, pandas as pd
con = sqlite3.connect("dados/galeria.db")
pd.read_sql("SELECT status, COUNT(*) FROM estoque_sugestao GROUP BY status", con)
```

## A API (`api/`)

O front-end não lê o banco direto: ele pede os dados para a **API**, que responde em JSON.
É como um balcão de atendimento: o site faz o pedido ("me dá a sugestão de compra da classe A"),
a API vai ao estoque (o banco), separa o que foi pedido e entrega pronto.

```bash
python iniciar_dashboard.py          # liga o servidor e abre o navegador
```

Sem o front-end pronto, abre em `http://127.0.0.1:8000/docs`: a página que o FastAPI monta sozinho,
com todas as rotas e o botão **Try it out** para testar cada uma.

| Arquivo | Papel |
| --- | --- |
| `api/conexao.py` | Abre o banco em modo **só leitura** (quem escreve é só o processamento). |
| `api/consultas.py` | O SQL de compras, produtos, previsão, encomendas e configurações. |
| `api/consultas_visao.py` | O SQL do início (alertas), da visão geral (vendas) e do desempenho geral (AHP). |
| `api/main.py` | As rotas: recebem os filtros e chamam a função certa. |

| Rota | Tela |
| --- | --- |
| `/api/inicio` | início (alertas e destaques) |
| `/api/visao/faturamento?ano=`, `/produtos`, `/categorias`, `/vendedores`, `/horarios`, `/temporada` | visão geral |
| `/api/indicadores/desempenho`, `/api/visao-geral`, `/api/indicadores/serie?nome=` | indicadores |
| `/api/compras/meses`, `/por-mes?mes=`, `/volta-aulas`, `/reposicao?status=`, `/resumo`, `/exportar` | compras |
| `/api/produtos?busca=`, `/api/produtos/{cod}` | produtos |
| `/api/previsao/total`, `/acerto`, `/categorias` | previsão |
| `/api/encomendas`, `/resumo`, `/{loja}/{pedido}` | encomendas |
| `/api/configuracoes`, `/api/status`, `/api/filtros` | configurações e menus |

Filtros da visão geral: `ano` = `todos` ou um ano; `periodo` = `todos`, `volta` (dez do ano anterior a fev) ou `resto` (mar a nov).

O `/api/compras/exportar` devolve uma planilha CSV (separada por ";", abre direto no Excel)
com a sugestão de compra, para mandar ao fornecedor.

Segurança: o que o usuário digita entra no SQL sempre como parâmetro (`?`), nunca colado no texto,
e a coluna de ordenação só pode ser uma de uma lista fixa. Isso impede o "SQL injection".

## Cuidados

- O banco é **refeito inteiro** a cada execução, num arquivo temporário; só no fim ele substitui o antigo.
  Se der erro no meio, o banco antigo continua lá, inteiro. O histórico de execuções é mantido.
- Nada fora da pasta `sistema/dados` é alterado.
- O estoque usado é o `ESTOQUE_*.csv` mais recente da pasta `Tabelas CSV`.
- Precisa de `pandas` e `numpy`; para refazer a previsão, também `xgboost` e `statsforecast`
  (os mesmos dos notebooks). Veja `requirements.txt`.
