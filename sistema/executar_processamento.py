"""
Processamento completo do sistema da Galeria Champagnat: gera o banco dados/galeria.db.

Uso (no terminal, dentro da pasta sistema):

    python executar_processamento.py                  # tudo, refazendo a previsão (demora: SARIMAX)
    python executar_processamento.py --sem-previsao   # reaproveita a última previsão (rápido)
    python executar_processamento.py --corte 2026-09  # outro mês de corte

Ordem das etapas:
    1. previsão     (XGBoost + SARIMAX + ingênuo nos regulares; TSB nos demais)
    2. estoque      (AHP, estoque de segurança, sugestão de compra)
    3. indicadores  (os 13 KPIs)
    4. encomendas   (canal ESCOLA) e vendas resumidas (visão geral)
    5. banco        (grava tudo no SQLite)

Só lê a saida_modelagem, a pasta resultados e a exportação ESTOQUE_*.csv; só grava na pasta sistema/dados.
"""
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))   # para achar config.py e processamento/

import config
from processamento.banco import gravar_banco, montar_tabelas, parametros
from processamento.comum import log
from processamento.correcao import corrigir_previsao
from processamento.encomendas import montar_encomendas
from processamento.entradas import Entradas
from processamento.estoque import calcular_estoque
from processamento.indicadores import calcular_indicadores
from processamento.vendas import montar_vendas


def carregar_previsao_salva(corte):
    """Usa a última previsão do sistema; se não houver, a do notebook 05 (saida_modelagem/previsoes.csv)."""
    for arq in (config.ARQ_PREVISOES, config.PASTA_MODELAGEM / "previsoes.csv"):
        if arq.exists():
            prev = pd.read_csv(arq)
            corte_arq = str(prev.DATA_CORTE.iloc[0])
            if corte_arq != str(corte):
                raise SystemExit(f"a previsão salva em {arq} é do corte {corte_arq}, e o pedido é {corte}: "
                                 "rode sem --sem-previsao para refazê-la")
            log(f"previsão reaproveitada de {arq} (corte {corte_arq})")
            return prev
    raise SystemExit("não há previsão salva: rode sem --sem-previsao")


def main():
    ap = argparse.ArgumentParser(description="Processamento do sistema da Galeria Champagnat")
    ap.add_argument("--sem-previsao", action="store_true", help="reaproveita a última previsão em vez de treinar os modelos")
    ap.add_argument("--corte", default=config.CORTE, help="último mês completo com vendas (aaaa-mm)")
    args = ap.parse_args()

    inicio = time.time()
    data_inicio = datetime.now()
    log("=" * 70)
    log(f"processamento iniciado | corte {args.corte} | previsão {'reaproveitada' if args.sem_previsao else 'refeita'}")
    ent = Entradas(args.corte)
    log(f"dados: {config.PASTA_MODELAGEM} | estoque do banco: {ent.arquivo_estoque.name}")

    # 1. previsão
    if args.sem_previsao:
        prev = carregar_previsao_salva(ent.corte)
    else:
        from processamento.previsao import gerar_previsoes
        prev = gerar_previsoes(ent, fim=config.fim_previsao(ent.corte))
        config.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
        prev.to_csv(config.ARQ_PREVISOES, index=False, float_format="%.3f")

    # 1b. correção mensal do viés (a previsão salva acima fica sem correção; ela é sempre reaplicada)
    prev, ent.acompanhamento = corrigir_previsao(ent, prev)

    # 2 a 4
    est = calcular_estoque(ent, prev)
    ind = calcular_indicadores(ent, est["sugestao"])
    enc = montar_encomendas(ent)
    ven = montar_vendas(ent)

    # 5. banco
    execucao = dict(inicio=data_inicio.strftime("%Y-%m-%d %H:%M:%S"), fim=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    data_corte=str(ent.corte), mes_referencia=str(ent.corte + 1),
                    previsao_refeita=int(not args.sem_previsao), arquivo_estoque=ent.arquivo_estoque.name,
                    duracao_s=round(time.time() - inicio, 1))
    tabelas = montar_tabelas(ent, prev, est, ind, enc, ven)
    gravar_banco(tabelas, parametros(ent, est, ind, ven), execucao)
    log(f"processamento concluído em {time.time() - inicio:.0f}s -> {config.BANCO}")


if __name__ == "__main__":
    main()
