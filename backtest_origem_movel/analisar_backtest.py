#!/usr/bin/env python3
"""
Analisa o backtest de origem móvel (backtest_origem_movel/origens/*.csv).

Compara, nos mesmos produtos × meses (jan/2025 a ago/2026):
  - teste do TCC: uma previsão só, feita em dez/2024 (resultados/teste_todos_produtos.csv);
  - origem móvel: a previsão refeita todo mês, olhando 1 mês à frente (como o sistema é usado).
Testa também a correção mensal de viés por produto:
  fator = (real dos últimos w meses + a) / (previsto dos últimos w meses + a), limitado a [0,5; 2].
Os parâmetros (w, a) são escolhidos em abr-dez/2025 e conferidos em jan-ago/2026.

Grava: resultado_backtest.txt, sinal_por_produto.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
MOD = BASE / "saida_modelagem"
SAIDA = []


def p(s=""):
    print(s)
    SAIDA.append(str(s))


def sinal(d, col):
    """Sinal de rastreamento no último mês de cada produto: soma dos erros / média do erro absoluto."""
    d = d.sort_values(["COD", "MES"]).assign(e=lambda x: x[col] - x.real)
    g = d.groupby("COD").e
    d["ts"] = g.cumsum() / g.transform(lambda e: e.abs().expanding().mean())
    return d.groupby("COD").ts.last()


def sinal_loja(d, col):
    l = d.groupby("MES")[["real", col]].sum()
    e = l[col] - l.real
    return (e.cumsum() / e.abs().expanding().mean()).iloc[-1]


def wape_tri(d, col):
    q = d.assign(TRI=pd.PeriodIndex(d.MES, freq="M").asfreq("Q")).groupby(["COD", "TRI"])[["real", col]].sum()
    return (q[col] - q.real).abs().sum() / q.real.sum()


def resumo(d, cols, fat):
    linhas = {}
    for c in cols:
        ts = sinal(d, c)
        w = fat.reindex(ts.index).fillna(0)
        linhas[c] = {"WAPE trim.": wape_tri(d, c), "viés": (d[c].sum() - d.real.sum()) / d.real.sum(),
                     "% prod. em alarme": (ts.abs() > 4).mean(),
                     "% fatur. em alarme": ((ts.abs() > 4) * w).sum() / max(w.sum(), 1e-9),
                     "|sinal| mediano": ts.abs().median(), "sinal da loja": sinal_loja(d, c)}
    return pd.DataFrame(linhas).T


def fmt(df):
    f = df.copy()
    for c in ["WAPE trim.", "viés", "% prod. em alarme", "% fatur. em alarme"]:
        f[c] = (f[c] * 100).map("{:.1f}%".format)
    for c in ["|sinal| mediano", "sinal da loja"]:
        f[c] = f[c].map("{:.1f}".format)
    return f.to_string()


def corrigir(d, col, w, a):
    """Fator por produto com os erros dos meses anteriores (h=1) -- só informação já conhecida."""
    d = d.sort_values(["COD", "MES"]).copy()
    g = d.groupby("COD")
    r = g.real.transform(lambda s: s.rolling(w, min_periods=3).sum().shift(1))
    f = g[col].transform(lambda s: s.rolling(w, min_periods=3).sum().shift(1))
    return d[col] * ((r + a) / (f + a)).clip(0.5, 2).fillna(1)


def main():
    arqs = sorted((AQUI / "origens").glob("*.csv"))
    if not arqs:
        raise SystemExit("nenhuma origem em origens/: rode o rodar_backtest.py antes")
    mov = pd.concat([pd.read_csv(a) for a in arqs], ignore_index=True)
    p(f"origens: {len(arqs)} ({arqs[0].stem} a {arqs[-1].stem}) | {len(mov):,} linhas")

    dm = pd.read_csv(MOD / "demanda_mensal.csv", usecols=["COD_PREVISAO", "MES", "DEMANDA_VAREJO", "VALOR_LIQ"])
    real = dm.set_index(["COD_PREVISAO", "MES"]).DEMANDA_VAREJO
    fat = dm[dm.MES.between("2024-01", "2024-12")].groupby("COD_PREVISAO").VALOR_LIQ.sum()   # antes do teste
    pm = pd.read_csv(MOD / "produtos_modelagem.csv").set_index("COD_PREVISAO")
    top100 = fat.sort_values(ascending=False).head(100).index

    mov = mov.rename(columns={"COD_PREVISAO": "COD"})
    mov["real"] = [real.get((c, m), 0.0) for c, m in zip(mov.COD, mov.MES)]
    teste = pd.read_csv(BASE / "resultados" / "teste_todos_produtos.csv")

    # -------------------------------------------------- 1. erro por horizonte
    p("\n=== Origem móvel: erro por horizonte (meses à frente) ===")
    for h, g in mov.groupby("H"):
        p(f"  h={h}: WAPE trimestral {wape_tri(g, 'PREVISAO'):.1%} | viés {(g.PREVISAO.sum() - g.real.sum()) / g.real.sum():+.1%}"
          f" | {g.MES.min()} a {g.MES.max()}")

    # -------------------------------------------------- 2. teste do TCC x origem móvel (h=1), mesmas linhas
    h1 = mov[mov.H == 1][["COD", "MES", "PREVISAO"]].rename(columns={"PREVISAO": "movel_h1"})
    d = teste.merge(h1, on=["COD", "MES"], how="inner")
    d = d.join(pm[["CATEGORIA", "CLASSE_ABC"]], on="COD")
    p(f"\nlinhas em comum com o teste do TCC: {len(d):,} de {len(teste):,} ({d.COD.nunique()} produtos)")
    d["corr_teste"] = corrigir(d, "escolhido", 12, 5)

    # escolha da correção em abr-dez/2025, conferência em jan-ago/2026
    grade = [(w, a) for w in (6, 12) for a in (5, 20)]
    for w, a in grade:
        d[f"movel_w{w}_a{a}"] = corrigir(d, "movel_h1", w, a)
    sel = d[d.MES.between("2025-04", "2025-12")]
    notas = {f"movel_w{w}_a{a}": wape_tri(sel, f"movel_w{w}_a{a}") for w, a in grade}
    melhor = min(notas, key=notas.get)
    p("\n=== Escolha da correção (abr-dez/2025, menor WAPE trimestral) ===")
    for k, v in notas.items():
        p(f"  {k}: {v:.1%}{'  <- escolhida' if k == melhor else ''}")
    p(f"  sem correção: {wape_tri(sel, 'movel_h1'):.1%}")

    cols = ["escolhido", "corr_teste", "movel_h1", melhor]
    nomes = {"escolhido": "teste TCC (1 previsão, dez/24)", "corr_teste": "teste TCC + correção",
             "movel_h1": "origem móvel (refeita todo mês)", melhor: f"origem móvel + correção ({melhor[6:]})"}
    grupos = {"TODOS OS PRODUTOS": d, "100 MAIORES EM FATURAMENTO": d[d.COD.isin(top100)],
              "CLASSE A": d[d.CLASSE_ABC.eq("A")], "UNIFORMES": d[d.CATEGORIA.str.startswith("UNIFORMES", na=False)],
              "REGULARES (trio)": d[d.grupo.str.startswith("regulares (XGB")]}
    for periodo, (ini, fim) in {"jan/2025 a ago/2026": ("2025-01", "2026-08"),
                                "conferência jan-ago/2026": ("2026-01", "2026-08")}.items():
        p(f"\n################ {periodo} ################")
        for nome, g in grupos.items():
            g = g[g.MES.between(ini, fim)]
            p(f"\n--- {nome} ({g.COD.nunique()} produtos) ---")
            p(fmt(resumo(g, cols, fat).rename(index=nomes)))

    # -------------------------------------------------- 3. sinal por produto
    out = pd.DataFrame({nomes[c]: sinal(d, c) for c in cols}).round(2)
    out = pm[["DESCRICAO_PRODUTO", "CATEGORIA", "CLASSE_ABC"]].join(out, how="inner")
    out.insert(3, "FATURAMENTO_2024", fat.reindex(out.index).round(2))
    out.sort_values("FATURAMENTO_2024", ascending=False).to_csv(AQUI / "sinal_por_produto.csv")
    (AQUI / "resultado_backtest.txt").write_text("\n".join(SAIDA), encoding="utf-8")
    print(f"\ngravado: {AQUI / 'resultado_backtest.txt'} e sinal_por_produto.csv")


if __name__ == "__main__":
    main()
