"""
Etapa 1 · Previsão (mesma lógica do notebook 05_previsao_final).

- Regulares (METODO = XGB+SARIMAX+INGENUO): trio = média de XGBoost, SARIMAX e sazonal ingênuo,
  seguida da reconciliação hierárquica (½ trio + ½ total da categoria × fatia histórica do produto).
- Regulares de baixo volume, esporádicos e histórico curto (METODO = TSB): TSB × índice sazonal da categoria.
- Serviços, descontinuados e inativos: sem previsão. Canal ESCOLA: sem previsão (painel de encomendas).

É a etapa demorada (o SARIMAX ajusta um modelo por produto). Precisa de xgboost e statsforecast.
"""
import time
import warnings

import numpy as np
import pandas as pd

import config
from .comum import log

COLUNAS = ["COD_PREVISAO", "DESCRICAO_PRODUTO", "CATEGORIA", "CLASSE_ABC", "METODO", "MOTIVO_METODO",
           "MES", "H", "PREVISAO", "XGB", "SARIMAX", "INGENUO", "TRIO", "DATA_CORTE"]

FEATURES = ["H", "mes_alvo", "mesmo_mes_1", "mesmo_mes_media2", "mesmo_mes_media3",
            "media_3", "media_6", "meses_venda_12", "tendencia", "log_escala",
            "pandemia_janela", "pandemia_alvo", "CATEGORIA"]


def gerar_previsoes(ent, fim=config.FIM_PREVISAO):
    import xgboost as xgb                      # importados aqui: o resto do sistema roda sem eles
    from statsforecast.models import AutoARIMA
    warnings.filterwarnings("ignore")

    corte = ent.corte
    meses_prev = pd.period_range(corte + 1, pd.Period(fim, freq="M"), freq="M")
    H = len(meses_prev)
    pandemia = tuple(pd.Period(m, freq="M") for m in config.PANDEMIA)

    pm = ent.produtos
    pm_idx = pm.set_index("COD_PREVISAO")
    cat_map = pm_idx.CATEGORIA.fillna("SEM CATEGORIA")
    regulares = pm[pm.METODO == "XGB+SARIMAX+INGENUO"]
    grupo_tsb = pm[pm.METODO == "TSB"]
    log(f"previsão: {len(regulares)} regulares (trio) | {len(grupo_tsb)} no TSB | "
        f"{H} meses ({meses_prev[0]} a {meses_prev[-1]})")

    # série mensal de balcão desde 2017 (XGBoost e SARIMAX)
    fv = ent.vendas[ent.vendas.CANAL.eq("VAREJO")]
    fv_cod = {cod: g.groupby("MES").QTD_LIQ.sum() for cod, g in fv.groupby("COD_PREVISAO")}

    def serie_mensal(cod, inicio="2017-01"):
        q = fv_cod[cod]
        ini = max(pd.Period(inicio, freq="M"), q.index.min())
        return q.reindex(pd.period_range(ini, corte, freq="M"), fill_value=0).clip(lower=0)

    # ------------------------------------------------------------ XGBoost
    categorias = sorted(pm.CATEGORIA.dropna().unique())

    def linhas_produto(cod, categoria, s, origens, h_max):
        # para cada mês de partida (origem), cria h_max linhas: "quanto vendeu h meses depois?"
        meses, y = s.index, s.values.astype(float)
        pos = {m: i for i, m in enumerate(meses)}
        pand = np.array([pandemia[0] <= m <= pandemia[1] for m in meses], dtype=float)
        out = []
        for o in origens:
            if o not in pos or pos[o] < 23:                 # precisa de 24 meses até a origem
                continue
            io = pos[o]
            hist = y[:io + 1]                                # anti-vazamento: só o que se sabia na origem
            escala = hist[-12:].mean()
            if escala <= 0:
                escala = max(hist[-24:].mean(), 0.1)
            base = dict(COD=cod, CATEGORIA=categoria, ORIGEM=o, escala=escala,
                        log_escala=np.log(escala),
                        media_3=hist[-3:].mean() / escala,
                        media_6=hist[-6:].mean() / escala,
                        meses_venda_12=(hist[-12:] > 0).sum(),
                        tendencia=(hist[-12:].mean() + 1) / (hist[-24:-12].mean() + 1),
                        pandemia_janela=pand[max(0, io - 11):io + 1].mean())
            for h in range(1, h_max + 1):
                it, alvo = io + h, o + h
                k1 = it - 12 * int(np.ceil(h / 12))          # último "mesmo mês" já acontecido na origem
                vals = [y[k] for k in (k1, k1 - 12, k1 - 24) if 0 <= k <= io]
                if not vals:
                    continue
                out.append(dict(base, H=h, MES=alvo, mes_alvo=alvo.month,
                                mesmo_mes_1=vals[0] / escala,
                                mesmo_mes_media2=np.mean(vals[:2]) / escala,
                                mesmo_mes_media3=np.mean(vals[:3]) / escala,
                                pandemia_alvo=float(pandemia[0] <= alvo <= pandemia[1]),
                                y=y[it] if it < len(y) else np.nan))
        return out

    def monta_base(origens, h_max):
        todas = []
        for _, p in regulares.iterrows():
            todas += linhas_produto(p.COD_PREVISAO, p.CATEGORIA, serie_mensal(p.COD_PREVISAO), origens, h_max)
        df = pd.DataFrame(todas)
        df["y_norm"] = df.y / df.escala
        df["CATEGORIA"] = pd.Categorical(df.CATEGORIA, categories=categorias)
        return df

    t0 = time.time()
    treino = monta_base(pd.period_range("2018-12", corte - 1, freq="M"), config.XGB_H_TREINO)
    treino = treino[treino.MES <= corte]                  # só alvos já conhecidos no corte
    base = monta_base([corte], H)                         # o futuro: produto × mês previsto
    modelo = xgb.XGBRegressor(**config.XGB)
    modelo.fit(treino[FEATURES], treino.y_norm, sample_weight=treino.escala)
    base["XGB"] = np.clip(modelo.predict(base[FEATURES]) * base.escala.values, 0, None)
    base["INGENUO"] = base.mesmo_mes_1 * base.escala
    assert len(base) == len(regulares) * H, "faltou alguma linha de produto × mês"
    log(f"XGBoost pronto em {time.time() - t0:.0f}s (treino com {len(treino):,} linhas)")

    # ------------------------------------------------------------ SARIMAX
    def auto_prev(serie, n):
        y = serie.astype(float).values
        marca = ((serie.index >= pandemia[0]) & (serie.index <= pandemia[1])).astype(float)
        X, X_fut = (marca.reshape(-1, 1), np.zeros((n, 1))) if marca.sum() > 0 else (None, None)
        m = AutoARIMA(**config.SARIMAX)
        m.fit(y, X=X)
        return np.clip(m.predict(h=n, X=X_fut)["mean"], 0, None)

    sarimax, falhas, t0 = {}, [], time.time()
    for k, cod in enumerate(regulares.COD_PREVISAO):
        s = serie_mensal(cod)
        ing = base[base.COD == cod].sort_values("H").INGENUO.values
        try:
            pr = np.asarray(auto_prev(s, H))
            if pr.max() > config.LIMITE_ESTOURO_SARIMAX * s.max():
                raise ValueError("estouro")
        except Exception:
            pr = ing
            falhas.append(cod)
        sarimax[cod] = pr
        if k % 50 == 0:
            log(f"SARIMAX {k}/{len(regulares)}")
    base["SARIMAX"] = [sarimax[c][h - 1] for c, h in zip(base.COD, base.H)]
    log(f"SARIMAX pronto em {time.time() - t0:.0f}s | {len(falhas)} produtos usaram o ingênuo no lugar")

    # ------------------------------------------------------------ trio + reconciliação
    base["TRIO"] = (base.XGB + base.SARIMAX + base.INGENUO) / 3
    Hm = pd.DataFrame({c: serie_mensal(c) for c in regulares.COD_PREVISAO}).T.fillna(0)
    Hm = Hm[sorted(Hm.columns)]
    cat = Hm.index.map(cat_map)
    share = lambda v: v / v.groupby(cat).transform("sum")
    s24 = share(Hm.iloc[:, -24:].sum(axis=1)).fillna(0)
    ult36 = Hm.columns[-36:]
    fatia = pd.DataFrame({m: share(Hm[[c for c in ult36 if c.month == m]].sum(axis=1)).fillna(s24)
                          for m in range(1, 13)})
    base["CAT"] = base.COD.map(cat_map)
    total_cat = base.groupby(["CAT", "MES"]).TRIO.transform("sum")
    base["FATIA"] = total_cat * np.array([fatia.at[c, m.month] for c, m in zip(base.COD, base.MES)])
    base["PREVISAO"] = (base.TRIO + base.FATIA) / 2
    g = base.groupby(["CAT", "MES"])[["TRIO", "PREVISAO"]].sum()
    assert (g.TRIO - g.PREVISAO).abs().max() < 1e-6, "a reconciliação mudou o total da categoria"

    # ------------------------------------------------------------ TSB
    isz = ent.indice_sazonal

    def tsb(serie, alfa=config.TSB_ALFA, beta=config.TSB_BETA):
        serie = np.asarray(serie, dtype=float)
        vendas = serie[serie > 0]
        if len(vendas) == 0:
            return 0.0
        z_hat, d_hat = vendas.mean(), len(vendas) / len(serie)
        for valor in serie:
            if valor > 0:
                d_hat = d_hat + beta * (1 - d_hat)
                z_hat = z_hat + alfa * (valor - z_hat)
            else:
                d_hat = d_hat + beta * (0 - d_hat)
        return z_hat * d_hat

    def indice(grupo):
        return isz[(isz.GRUPO_INDICE == grupo) & (isz.CANAL == "VAREJO")].set_index("MES_NUM").INDICE_SAZONAL

    dm = ent.demanda
    series_tsb = {cod: s.set_index("MES").DEMANDA_VAREJO
                  for cod, s in dm[dm.COD_PREVISAO.isin(grupo_tsb.COD_PREVISAO)].groupby("COD_PREVISAO")}
    linhas, sem_serie = [], 0
    for _, p in grupo_tsb.iterrows():
        s = series_tsb.get(p.COD_PREVISAO)
        if s is None:
            sem_serie += 1
            continue
        s = s[s.index <= corte]
        idx = indice(p.GRUPO_INDICE)
        if idx.empty:
            idx = indice("LOJA_TOTAL")
        linhas.append(pd.DataFrame({"COD": p.COD_PREVISAO, "MES": meses_prev, "H": range(1, H + 1),
                                    "PREVISAO": tsb(s.values) * idx.reindex(meses_prev.month).values}))
    prev_tsb = pd.concat(linhas, ignore_index=True)
    log(f"TSB pronto: {prev_tsb.COD.nunique()} produtos | {sem_serie} sem série de balcão")

    # ------------------------------------------------------------ tabela final
    reg_out = base[["COD", "MES", "H", "PREVISAO", "XGB", "SARIMAX", "INGENUO", "TRIO"]].assign(METODO="XGB+SARIMAX+INGENUO")
    prev = (pd.concat([reg_out, prev_tsb.assign(METODO="TSB")], ignore_index=True)
              .rename(columns={"COD": "COD_PREVISAO"})
              .join(pm_idx[["DESCRICAO_PRODUTO", "CATEGORIA", "CLASSE_ABC", "MOTIVO_METODO"]], on="COD_PREVISAO"))
    prev["MES"] = prev.MES.astype(str)
    prev["DATA_CORTE"] = str(corte)
    prev = prev[COLUNAS].sort_values(["COD_PREVISAO", "MES"]).reset_index(drop=True)
    log(f"previsão final: {prev.COD_PREVISAO.nunique()} produtos × {H} meses = {len(prev):,} linhas")
    return prev
