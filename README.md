# Sistema de Apoio à Decisão Baseado em Previsão de Demanda

Trabalho de Conclusão de Curso · Engenharia de Computação · CEUB · 2026
Lucas De La Rocque Botelho Rodrigues e Silva · Orientador: Prof. Fábio Guimarães

Sistema de previsão de demanda, classificação de produtos (ABC com AHP), sugestão de compra e indicadores
para a Galeria Champagnat, papelaria escolar em Brasília. Compara modelos estatísticos e de aprendizado de
máquina para séries regulares (XGBoost + SARIMAX + sazonal ingênuo) e intermitentes (TSB).

## Como o sistema funciona

1. **Exportação** das tabelas do sistema da loja (SoftSystem/Firebird) em CSV.
2. **`etl_papelaria_v2.py`**: trata os dados, classifica as operações, confere com os relatórios do sistema da
   loja e grava as tabelas fato e dimensão em `saida_etl_v2/`. O `saida_etl_v2/relatorioAED.py` gera a análise
   exploratória.
3. **`preparar_modelagem.py`**: canal (varejo/escola), série de cada produto, demanda mensal, índice sazonal e
   método de previsão. Grava em `saida_modelagem/`.
4. **`sistema/executar_processamento.py`**: previsão, correção do viés, estoque (ABC com AHP), indicadores e banco
   SQLite (`sistema/dados/galeria.db`).
5. **`sistema/iniciar_dashboard.py`**: API em FastAPI (só leitura) e dashboard em HTML, CSS e JavaScript.

Os notebooks `01` a `11` registram os experimentos que levaram às escolhas do sistema. A pasta
`backtest_origem_movel/` tem o teste com a previsão refeita mês a mês, e `atualizacao_mensal/` a rotina para
processar uma exportação nova.

## Dados

Os dados da loja **não estão no repositório**: contêm CPF/CNPJ e nomes de clientes. Para rodar, coloque as
exportações `*_aaaammddhhmm.csv` na pasta raiz e execute as etapas na ordem acima.

## Como rodar

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r sistema/requirements.txt
python etl_papelaria_v2.py
python preparar_modelagem.py
cd sistema
python executar_processamento.py
python iniciar_dashboard.py      # abre http://127.0.0.1:8000/
```
