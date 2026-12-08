"""
Etapa 1b · Correção mensal do viés da previsão (decisão de 13/11/2026, backtest de origem móvel).

A previsão de cada mês é comparada com o que foi vendido, sempre olhando só os meses já fechados:
  1. por grupo de método (regulares, baixo volume, esporádicos, histórico curto):
     fator = real / previsto nos últimos 12 meses (mínimo 6 meses com dado), limitado a [0,5; 1,5];
  2. por produto, sobre a previsão já corrigida pelo grupo:
     fator = (real + 20) / (previsto + 20) nos últimos 6 meses (mínimo 3), limitado a [0,5; 2];
     depois a previsão é redistribuída dentro do grupo, para o total do grupo não mudar
     (sem isso, a correção por produto puxava mais para cima do que para baixo e o viés voltava).
Parâmetros escolhidos em abr-dez/2025 e conferidos em jan-ago/2026 (backtest_origem_movel).

O histórico usado é o da previsão de 1 mês à frente feita a cada corte (PREVISAO_MODELO, antes da correção):
no começo, a do backtest (jan/2025 a ago/2026); depois, cada processamento acrescenta o seu mês seguinte.
"""
import numpy as np
import pandas as pd

import config
from .comum import log, nome_grupo

COLS_HIST = ["COD_PREVISAO", "MES", "GRUPO", "PREVISAO_MODELO", "DATA_CORTE"]


# ------------------------------------------------------------------ histórico
def carregar_historico():
    """Previsões de 1 mês à frente já feitas. Se ainda não existe, começa pelo backtest de origem móvel."""
    if config.ARQ_HIST_PREVISOES.exists():
        h = pd.read_csv(config.ARQ_HIST_PREVISOES)
    else:
        arqs = sorted((config.PASTA_BACKTEST / "origens").glob("*.csv"))
        if not arqs:
            log("correção do viés: sem histórico de previsões (nem backtest) -> fatores = 1")
            return pd.DataFrame(columns=COLS_HIST)
        b = pd.concat([pd.read_csv(a) for a in arqs], ignore_index=True)
        b = b[b.H == 1]
        h = pd.DataFrame({"COD_PREVISAO": b.COD_PREVISAO, "MES": b.MES, "GRUPO": b.MOTIVO_METODO.map(nome_grupo),
                          "PREVISAO_MODELO": b.PREVISAO, "DATA_CORTE": b.DATA_CORTE.astype(str)})
        log(f"correção do viés: histórico iniciado com o backtest ({len(arqs)} origens, {len(h):,} linhas)")
    return h[COLS_HIST]


def gravar_historico(hist, prev, corte):
    """Acrescenta (ou substitui) a previsão de 1 mês à frente deste corte."""
    prox = str(corte + 1)
    novo = prev[prev.MES.astype(str) == prox]
    novo = pd.DataFrame({"COD_PREVISAO": novo.COD_PREVISAO, "MES": prox, "GRUPO": novo.MOTIVO_METODO.map(nome_grupo),
                         "PREVISAO_MODELO": novo.PREVISAO_MODELO, "DATA_CORTE": str(corte)})
    h = pd.concat([hist[hist.MES.astype(str) != prox], novo], ignore_index=True).sort_values(["MES", "COD_PREVISAO"])
    config.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    h.to_csv(config.ARQ_HIST_PREVISOES, index=False, float_format="%.4f")


# ------------------------------------------------------------------ fatores
def _fator_grupo(h, ate):
    """Fator de cada grupo com os meses ]ate-12, ate]. h: GRUPO, MES (Period), REAL, PREVISAO_MODELO."""
    j = h[(h.MES > ate - config.CORR_MESES_GRUPO) & (h.MES <= ate)]
    g = j.groupby("GRUPO").agg(real=("REAL", "sum"), prev=("PREVISAO_MODELO", "sum"), meses=("MES", "nunique"))
    f = (g.real / g.prev).where((g.meses >= config.CORR_MIN_MESES_GRUPO) & (g.prev > 0))
    return f.clip(*config.CORR_LIMITES_GRUPO).fillna(1.0)


def _fator_produto(h, ate):
    """Fator de cada produto com os meses ]ate-6, ate], sobre a previsão já corrigida pelo grupo (PREV_GRUPO)."""
    j = h[(h.MES > ate - config.CORR_MESES_PRODUTO) & (h.MES <= ate)]
    g = j.groupby("COD_PREVISAO").agg(real=("REAL", "sum"), prev=("PREV_GRUPO", "sum"), meses=("MES", "nunique"))
    a = config.CORR_SUAVIZACAO
    f = ((g.real + a) / (g.prev + a)).where(g.meses >= config.CORR_MIN_MESES_PRODUTO)
    return f.clip(*config.CORR_LIMITES_PRODUTO).fillna(1.0)


def _neutro(df, col_base, col_corr):
    """Redistribui dentro de cada grupo × mês: a soma da coluna corrigida volta a ser a da base."""
    soma_base = df.groupby(["GRUPO", "MES"])[col_base].transform("sum")
    soma_corr = df.groupby(["GRUPO", "MES"])[col_corr].transform("sum")
    return np.where(soma_corr > 0, df[col_corr] * soma_base / soma_corr.where(soma_corr > 0, 1), df[col_base])


def corrigir_historico(h):
    """Para cada mês do histórico, a correção que teria sido aplicada (só com os meses anteriores)."""
    h = h.copy()
    h["PREV_GRUPO"] = h.PREVISAO_MODELO
    meses = sorted(h.MES.unique())
    for m in meses:                                          # 1. grupo, mês a mês
        sel = h.MES == m
        f = _fator_grupo(h, m - 1)
        h.loc[sel, "FATOR_GRUPO"] = h.loc[sel, "GRUPO"].map(f).fillna(1.0).values
        h.loc[sel, "PREV_GRUPO"] = h.loc[sel, "PREVISAO_MODELO"] * h.loc[sel, "FATOR_GRUPO"]
    for m in meses:                                          # 2. produto, com o histórico já corrigido pelo grupo
        sel = h.MES == m
        f = _fator_produto(h, m - 1)
        h.loc[sel, "FATOR_PRODUTO"] = h.loc[sel, "COD_PREVISAO"].map(f).fillna(1.0).values
    h["_C"] = h.PREV_GRUPO * h.FATOR_PRODUTO
    h["PREVISAO"] = _neutro(h, "PREV_GRUPO", "_C")
    return h.drop(columns="_C")


# ------------------------------------------------------------------ etapa
def corrigir_previsao(ent, prev):
    """Aplica a correção à previsão nova e devolve (previsão corrigida, acompanhamento da previsão em uso)."""
    corte = ent.corte
    hist = carregar_historico()
    real = ent.demanda.set_index(["COD_PREVISAO", "MES"]).DEMANDA_VAREJO

    h = hist.copy()
    h["MES"] = pd.PeriodIndex(h.MES.astype(str), freq="M")
    h = h[h.MES <= corte]
    h["REAL"] = [real.get((c, m), 0.0) for c, m in zip(h.COD_PREVISAO, h.MES)]
    acomp = corrigir_historico(h) if len(h) else h.assign(PREV_GRUPO=[], FATOR_GRUPO=[], FATOR_PRODUTO=[], PREVISAO=[])

    p = prev.copy()
    p["PREVISAO_MODELO"] = p.PREVISAO
    p["GRUPO"] = p.MOTIVO_METODO.map(nome_grupo)
    fg = _fator_grupo(acomp, corte) if len(acomp) else pd.Series(dtype=float)
    fp = _fator_produto(acomp, corte) if len(acomp) else pd.Series(dtype=float)
    p["FATOR_GRUPO"] = p.GRUPO.map(fg).fillna(1.0)
    p["FATOR_PRODUTO"] = p.COD_PREVISAO.map(fp).fillna(1.0)
    p["PREV_GRUPO"] = p.PREVISAO_MODELO * p.FATOR_GRUPO
    p["_C"] = p.PREV_GRUPO * p.FATOR_PRODUTO
    p["PREVISAO"] = _neutro(p, "PREV_GRUPO", "_C")
    p = p.drop(columns=["_C", "PREV_GRUPO", "GRUPO"])

    gravar_historico(hist, p, corte)
    t1, t0 = p.PREVISAO.sum(), p.PREVISAO_MODELO.sum()
    fatores = ", ".join(f"{g.split(' (')[0]} {v:.2f}" for g, v in fg.items())
    log(f"correção do viés: fatores de grupo {fatores} | "
        f"previsão total {t0:,.0f} -> {t1:,.0f} ({t1 / t0 - 1:+.1%}) | histórico de {acomp.MES.nunique()} meses")

    acomp = acomp.assign(MES=acomp.MES.astype(str))[
        ["COD_PREVISAO", "MES", "GRUPO", "REAL", "PREVISAO_MODELO", "FATOR_GRUPO", "FATOR_PRODUTO", "PREVISAO", "DATA_CORTE"]]
    return p, acomp
