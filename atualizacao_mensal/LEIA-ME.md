# Atualização mensal

Uma vez por mês (de preferência nos primeiros dias, quando o mês anterior já fechou).

## 1. No servidor da loja (Remote Desktop)
1. No SoftSystem, gerar a cópia/backup atualizada do banco (como foi feito com o `banco_restaurado.fdb`).
2. Copiar o `.fdb` para o Mac.

## 2. No DBeaver (Mac)
1. Abrir a conexão com o `.fdb` novo.
2. Exportar para CSV estas 12 tabelas, todas de uma vez, na pasta
   `Tabelas CSV/atualizacao_mensal/exportacao/`:

   ORCAMENTOS, ORCTEMP, ITEMSPROD, ITEMSPRODTEMP, PRODUTOS, GRUPOS, CLIENTES,
   FORNECEDORES, CONDPAG, NOTAFISCAL, CANCELAMENTOMESA, ESTOQUE

   Mesmas opções da exportação de 23/09/2026: nome do arquivo `${table}_${timestamp}`
   (fica `ORCAMENTOS_202611051030.csv`), separador vírgula, cabeçalho.
3. Dica: na tela final da exportação, **salvar como tarefa** (Save task). Nos meses seguintes é só
   abrir *Database Tasks* e rodar a tarefa de novo, depois de apontar a conexão para o `.fdb` novo.

## 3. No Terminal
```bash
cd ~/"Tabelas CSV"
source .venv/bin/activate
python atualizacao_mensal/atualizar_mes.py --conferir   # confere as 12 tabelas e mostra o mês de corte
python atualizacao_mensal/atualizar_mes.py              # roda tudo
python sistema/iniciar_dashboard.py                     # abre o dashboard já atualizado
```

O script:
1. confere se as 12 tabelas estão lá, com o mesmo carimbo de data;
2. acha o mês de corte, que é o último mês completo com vendas. Pode ser informado à mão com `--corte 2026-10`;
3. move os CSVs para `meses/aaaa-mm/brutos/`;
4. roda o ETL do TCC e grava em `meses/aaaa-mm/etl/`;
5. roda a preparação e grava em `meses/aaaa-mm/modelagem/`;
6. refaz a previsão, o estoque, os indicadores e o banco do dashboard.

O registro de tudo fica em `meses/aaaa-mm/log_atualizacao.txt`.

## O que não muda
- `etl_papelaria_v2.py` e `preparar_modelagem.py` não são editados.
  - O `etapas.py` roda o código deles trocando só as pastas e o mês final.
  - Conferido em 13/11/2026: com a exportação de setembro, as saídas ficam idênticas às de
    `saida_etl_v2` e `saida_modelagem`. A única diferença é o `dim_calendario`, que vai 12 meses mais longe.
- `saida_etl_v2`, `saida_modelagem` e os CSVs de 23/09/2026 continuam como estão.
- O teste do TCC também não muda: treino até dez/2024, teste jan/2025 a ago/2026, e os erros de
  `resultados/teste_todos_produtos.csv`.

## Voltar aos dados do TCC
O sistema usa sozinho o mês mais recente de `meses/`. Para gerar o banco com os dados do TCC:
```bash
cd sistema
GALERIA_ATUALIZACAO=tcc python executar_processamento.py --sem-previsao
```

## Se algo der errado
- **"faltam tabelas"** ou **"exportações de datas diferentes"**: confira a pasta `exportacao/`.
- **"o mês já foi atualizado"**: `--refazer 2026-10` refaz o mês com os CSVs que já estão na pasta dele.
- **Uma etapa falhou**: a mensagem diz qual; os detalhes ficam no log.
  - Se falhou só a etapa 6 (sistema), basta rodar `cd sistema && python executar_processamento.py`.
    Ele já usa o mês novo.
