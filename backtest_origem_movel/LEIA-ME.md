# Backtest com origem móvel

**Pergunta:** quanto a previsão erra quando é usada como no sistema, refeita todo mês com todos os dados até ali?
O teste do TCC mede outra coisa: uma previsão só, feita em dez/2024, para até 20 meses.

## Como rodar (na pasta Tabelas CSV, com o venv ativado)
```bash
source .venv/bin/activate
python backtest_origem_movel/rodar_backtest.py --conferir   # 1º: refaz a previsão de ago/2026 pelo sistema
                                                            #     e compara com a do notebook 05; mostra quanto leva
caffeinate -i python backtest_origem_movel/rodar_backtest.py   # 20 origens (dez/2024 a jul/2026); deixar rodando
python backtest_origem_movel/analisar_backtest.py           # resultado_backtest.txt e sinal_por_produto.csv
```
O `caffeinate -i` impede o Mac de dormir. Se parar no meio, é só rodar de novo: as origens prontas são puladas.

## Cuidados contra "ver o futuro"
- Em cada origem, a preparação é refeita só com as vendas até aquele mês. Isso vale para:
  - o método de cada produto;
  - a classe ABC;
  - o produto ativo;
  - o índice sazonal.
- Na origem dez/2024, os métodos ficam 100% iguais aos do experimento do TCC (conferido em 13/11/2026).
- A previsão usa o mesmo código do sistema (`sistema/processamento/previsao.py`).
  - As séries e o treino do XGBoost vão só até a origem.
- Nada do TCC é alterado: notebooks, saida_etl_v2, saida_modelagem, resultados/ e o banco do dashboard continuam como estão.

## O que o analisar_backtest.py mostra
- Erro por horizonte (1, 2 e 3 meses à frente).
- Comparação, nos mesmos produtos × meses, entre o teste do TCC e a origem móvel 1 mês à frente:
  - WAPE trimestral;
  - viés;
  - % de produtos e % do faturamento em alarme (sinal acima de 4 ou abaixo de −4);
  - sinal da loja.
- Os grupos comparados são:
  - todos os produtos;
  - os 100 maiores em faturamento;
  - classe A;
  - uniformes;
  - regulares.
- A correção mensal de viés por produto:
  - os parâmetros são escolhidos em abr–dez/2025;
  - a conferência é feita em jan–ago/2026.
