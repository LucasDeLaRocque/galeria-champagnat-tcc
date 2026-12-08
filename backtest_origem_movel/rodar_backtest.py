#!/usr/bin/env python3
"""
Teste com previsão refeita mês a mês (origem móvel) -- como o sistema funciona na prática.

Para cada mês de origem (dez/2024 a jul/2026):
  1. refaz a preparação (preparar_modelagem.py) só com os dados até a origem
     -> método de cada produto, classe ABC, produto ativo e índice sazonal sem "ver o futuro";
  2. roda a previsão do sistema (sistema/processamento/previsao.py) com corte = origem,
     para os 3 meses seguintes;
  3. grava backtest_origem_movel/origens/<origem>.csv e apaga a preparação temporária.

Não altera notebooks, saida_etl_v2, saida_modelagem, resultados/ nem o banco do dashboard.
Pode ser interrompido: na próxima vez, as origens já gravadas são puladas.

Uso (na pasta Tabelas CSV, com o venv ativado):
    python backtest_origem_movel/rodar_backtest.py --conferir   # 1o: refaz a previsão de ago/2026 e compara
                                                                #     com saida_modelagem/previsoes.csv
    python backtest_origem_movel/rodar_backtest.py              # todas as origens (demora: deixe rodando)
    python backtest_origem_movel/rodar_backtest.py --origens 2025-11,2025-12
Depois: python backtest_origem_movel/analisar_backtest.py
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["GALERIA_ATUALIZACAO"] = "tcc"          # sempre a base do TCC, nunca um mês atualizado

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
sys.path.insert(0, str(BASE / "sistema"))

import pandas as pd                                 # noqa: E402
import config                                       # noqa: E402

config.PASTA_DADOS = AQUI                           # o log da previsão fica aqui, não no sistema
config.ARQ_LOG = AQUI / "backtest.log"
from processamento.entradas import Entradas         # noqa: E402
from processamento.previsao import gerar_previsoes  # noqa: E402

ORIGENS = [str(m) for m in pd.period_range("2024-12", "2026-07", freq="M")]
H = 3


def preparar(origem, pasta):
    """preparar_modelagem.py com FIM = origem (mesmo código do TCC, via atualizacao_mensal/etapas.py)."""
    if pasta.exists():
        shutil.rmtree(pasta)
    r = subprocess.run([sys.executable, str(BASE / "atualizacao_mensal" / "etapas.py"), "modelagem",
                        str(BASE / "saida_etl_v2"), str(pasta), origem, "1"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    (AQUI / "logs").mkdir(exist_ok=True)
    (AQUI / "logs" / f"preparacao_{origem}.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"preparação da origem {origem} falhou; veja logs/preparacao_{origem}.txt")


def prever(origem, pasta_modelagem, meses):
    ent = Entradas(origem)
    ent.pasta = pasta_modelagem
    fim = str(pd.Period(origem, freq="M") + meses)
    return gerar_previsoes(ent, fim=fim)


def conferir():
    """Refaz a previsão de ago/2026 pelo sistema e compara com a do notebook 05."""
    ref = pd.read_csv(config.PASTA_TCC / "previsoes.csv")
    prev = prever("2026-08", config.PASTA_TCC, 16)
    m = ref.merge(prev, on=["COD_PREVISAO", "MES"], suffixes=("_nb05", "_sistema"))
    print(f"\nlinhas: notebook 05 {len(ref):,} | sistema {len(prev):,} | em comum {len(m):,}")
    for c in ["PREVISAO", "XGB", "SARIMAX", "INGENUO"]:
        a, b = m[f"{c}_nb05"], m[f"{c}_sistema"]
        ok = a.notna() & b.notna()
        print(f"  {c:9s} total nb05 {a[ok].sum():12,.1f} | sistema {b[ok].sum():12,.1f} | "
              f"maior diferença {(a[ok] - b[ok]).abs().max():.3f}")
    prev.to_csv(AQUI / "conferencia_2026-08.csv", index=False, float_format="%.4f")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conferir", action="store_true")
    ap.add_argument("--origens", help="lista separada por vírgula (aaaa-mm); padrão: dez/2024 a jul/2026")
    args = ap.parse_args()
    if args.conferir:
        return conferir()

    saida = AQUI / "origens"
    saida.mkdir(exist_ok=True)
    origens = args.origens.split(",") if args.origens else ORIGENS
    for i, origem in enumerate(origens, 1):
        arq = saida / f"{origem}.csv"
        if arq.exists():
            print(f"[{i}/{len(origens)}] {origem}: já feita, pulando")
            continue
        t0 = time.time()
        tmp = AQUI / "tmp_preparacao" / origem
        print(f"[{i}/{len(origens)}] {origem}: preparação...", flush=True)
        preparar(origem, tmp)
        meses = min(H, (pd.Period("2026-08", freq="M") - pd.Period(origem, freq="M")).n)
        print(f"[{i}/{len(origens)}] {origem}: previsão de {meses} meses...", flush=True)
        prev = prever(origem, tmp, meses)
        prev.to_csv(arq.with_suffix(".parcial"), index=False, float_format="%.4f")
        arq.with_suffix(".parcial").rename(arq)            # só vira .csv quando terminou
        shutil.rmtree(tmp)
        print(f"[{i}/{len(origens)}] {origem}: pronta em {(time.time() - t0) / 60:.1f} min", flush=True)
    shutil.rmtree(AQUI / "tmp_preparacao", ignore_errors=True)
    print("backtest concluído. Agora: python backtest_origem_movel/analisar_backtest.py")


if __name__ == "__main__":
    main()
