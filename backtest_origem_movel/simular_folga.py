#!/usr/bin/env python3
"""
Simulação da folga (estoque de segurança) com a previsão em uso -- mesma simulação do notebook 07.

Pergunta: a folga deve usar o erro do teste do TCC (previsão feita em dez/2024, até 20 meses à frente)
ou o erro da previsão em uso (refeita todo mês, 1 mês à frente, com a correção do viés)?

Igual ao 07: calibração jan-nov/2025, avaliação dez/2025-ago/2026, dia a dia com a venda real,
prazo 15 dias, cobertura 1 mês, mesmos produtos, classes e custos. Muda só a previsão e o σ:
  A. "07 (teste)"         previsão do teste + fator de viés do grupo + σ do teste
  B. "uso + σ do teste"   previsão em uso (corrigida)              + σ do teste       (o sistema hoje)
  C. "uso + σ do uso"     previsão em uso (corrigida)              + σ da previsão em uso
A compra da volta às aulas (estoque em 1/dez) usa a previsão feita no fim de nov/2025 (1 a 3 meses à frente),
com a correção daquele momento. Grava resultado_folga.txt e curva_folga.csv.
Uso: python backtest_origem_movel/simular_folga.py   (na pasta Tabelas CSV)
"""
import math, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
sys.path.insert(0, str(BASE / "sistema"))
import config                                                    # noqa: E402
from processamento.comum import nome_grupo                       # noqa: E402
from processamento import correcao as corr                       # noqa: E402

CAL_MESES = pd.period_range("2025-01", "2025-11", freq="M")
INI, FIM = pd.Timestamp("2025-12-01"), pd.Timestamp("2026-08-31")
MESES_AVAL = pd.period_range("2025-12", "2026-08", freq="M")
VOLTA = pd.period_range("2025-12", "2026-02", freq="M")
PRAZO_DIAS, PRAZO_MESES, COBERTURA_MESES = 15, 0.5, 1.0
MESES_VOLTA = [12, 1, 2]
NIVEL_SERVICO = {"A": 0.95, "B": 0.90, "C": 0.85}
Z = {0.95: 1.645, 0.90: 1.282, 0.85: 1.036}
K_SISTEMA = config.K_CLASSE                                      # A 1,5 · B 1 · C 1
SAIDA = []


def p(s=""):
    print(s, flush=True); SAIDA.append(str(s))


# ------------------------------------------------------------------ dados (como no 07)
teste = pd.read_csv(BASE / "resultados" / "teste_todos_produtos.csv")
teste["MES"] = pd.PeriodIndex(teste.MES, freq="M")
sug = pd.read_csv(BASE / "saida_modelagem" / "estoque_sugestao.csv").set_index("COD_PREVISAO")
cods = np.array(sorted(set(teste.COD) & set(sug.index)))
grupo = teste.drop_duplicates("COD").set_index("COD").grupo.reindex(cods)
classe = sug.CLASSE_AHP.reindex(cods)
custo = sug.CUSTO_UNIT.reindex(cods)
custo = custo.fillna(custo.median())
metodo_est = pd.Series(np.where(grupo.str.contains("TSB"), "poisson", "normal"), index=cods)
nivel = classe.map(NIVEL_SERVICO)
z = nivel.map(Z)
meses = pd.period_range("2025-01", "2026-08", freq="M")

dm = pd.read_csv(BASE / "saida_modelagem" / "demanda_mensal.csv", usecols=["COD_PREVISAO", "MES", "DEMANDA_VAREJO"])
dm["MES"] = pd.PeriodIndex(dm.MES, freq="M")
real_m = dm.pivot_table(index="COD_PREVISAO", columns="MES", values="DEMANDA_VAREJO").reindex(index=cods, columns=meses).fillna(0)
prev_teste = teste.pivot_table(index="COD", columns="MES", values="escolhido").reindex(index=cods, columns=meses).fillna(0)

# previsão em uso: histórico (1 mês à frente) com a correção que valia em cada mês
hist = pd.read_csv(config.ARQ_HIST_PREVISOES)
hist["MES"] = pd.PeriodIndex(hist.MES.astype(str), freq="M")
hist = hist[hist.MES <= meses[-1]]
rs = dm.set_index(["COD_PREVISAO", "MES"]).DEMANDA_VAREJO
hist["REAL"] = [rs.get((c, m), 0.0) for c, m in zip(hist.COD_PREVISAO, hist.MES)]
acomp = corr.corrigir_historico(hist)
prev_uso = acomp.pivot_table(index="COD_PREVISAO", columns="MES", values="PREVISAO").reindex(index=cods, columns=meses).fillna(0)

# compra da volta às aulas: previsão feita no fim de nov/2025 para dez, jan e fev, corrigida com o que se sabia então
o = pd.read_csv(AQUI / "origens" / "2025-11.csv")
o["GRUPO"] = o.MOTIVO_METODO.map(nome_grupo)
o["MES"] = pd.PeriodIndex(o.MES, freq="M")
ate = pd.Period("2025-11", freq="M")
fg, fp = corr._fator_grupo(acomp, ate), corr._fator_produto(acomp, ate)
o["PREV_GRUPO"] = o.PREVISAO * o.GRUPO.map(fg).fillna(1)
o["_C"] = o.PREV_GRUPO * o.COD_PREVISAO.map(fp).fillna(1)
o["PREV"] = corr._neutro(o, "PREV_GRUPO", "_C")
volta_uso = o[o.MES.isin(VOLTA)].pivot_table(index="COD_PREVISAO", columns="MES", values="PREV").reindex(index=cods, columns=VOLTA).fillna(0)

fv = pd.read_csv(BASE / "saida_modelagem" / "fact_vendas.csv", usecols=["DATA", "CANAL", "TIPO_OPERACAO", "COD_PREVISAO", "QTD_LIQ"], low_memory=False)
fv = fv[fv.CANAL.eq("VAREJO") & fv.TIPO_OPERACAO.isin(["venda", "devolucao_venda"]) & fv.COD_PREVISAO.isin(cods)].copy()
fv["DIA"] = pd.to_datetime(fv.DATA, format="%m/%d/%Y %H:%M:%S").dt.normalize()
fv = fv[(fv.DIA >= INI) & (fv.DIA <= FIM)]
dias = pd.date_range(INI, FIM, freq="D")
D = (fv.groupby(["COD_PREVISAO", "DIA"]).QTD_LIQ.sum().clip(lower=0)
       .unstack(fill_value=0).reindex(index=cods, columns=dias, fill_value=0)).values
mes_do_dia = np.array([MESES_AVAL.get_loc(pd.Period(d, freq="M")) for d in dias])
p(f"{len(cods)} produtos | {len(dias)} dias | {int(D.sum()):,} unidades vendidas na avaliação")


def quantil_poisson(lam, pr):
    if lam <= 0:
        return 0
    if lam > 100:
        return int(np.ceil(lam + Z[pr] * np.sqrt(lam)))
    k, prob = 0, math.exp(-lam)
    acum = prob
    while acum < pr:
        k += 1; prob *= lam / k; acum += prob
    return k


def sigmas(f):
    """σ normal e da volta às aulas, medidos em jan-nov/2025 com a previsão f (como no 07)."""
    err = f[CAL_MESES] - real_m[CAL_MESES]
    sig = {}
    for nome, ms in [("normal", [m for m in CAL_MESES if m.month not in MESES_VOLTA]),
                     ("volta", [m for m in CAL_MESES if m.month in MESES_VOLTA])]:
        e = err[ms]
        rmse = np.sqrt((e ** 2).mean(axis=1))
        tem = real_m[ms].sum(axis=1) > 0
        razao = (rmse / real_m[ms].mean(axis=1)).where(tem)
        s = rmse.where(tem).fillna(grupo.map(razao.groupby(grupo).median()) * f[ms].mean(axis=1))
        sig[nome] = s.fillna(0)
    return sig


def politica(fa, sig, k, volta_prev):
    """fa = previsão já ajustada (produtos × meses); k = multiplicador da folga (número ou série por produto)."""
    k = pd.Series(k, index=cods) if np.isscalar(k) else k
    p_ = metodo_est.eq("poisson")
    PP = pd.DataFrame(index=cods, columns=MESES_AVAL, dtype=float)
    S = pd.DataFrame(index=cods, columns=MESES_AVAL, dtype=float)
    for m in MESES_AVAL:
        s_m = sig["volta"] if m.month in MESES_VOLTA else sig["normal"]
        base_pp, base_s = fa[m] * PRAZO_MESES, fa[m] * (COBERTURA_MESES + PRAZO_MESES)
        folga = z * s_m * np.sqrt(PRAZO_MESES)
        fpp, fs = folga.copy(), folga.copy()
        fpp[p_] = [quantil_poisson(l, q) for l, q in zip(base_pp[p_], nivel[p_])] - base_pp[p_]
        fs[p_] = [quantil_poisson(l, q) for l, q in zip(base_s[p_], nivel[p_])] - base_s[p_]
        PP[m] = base_pp + k * fpp
        S[m] = base_s + k * fs
    lam_v = volta_prev.sum(axis=1)
    folga_v = z * sig["volta"] * np.sqrt(len(VOLTA))
    folga_v[p_] = [quantil_poisson(l, q) for l, q in zip(lam_v[p_], nivel[p_])] - lam_v[p_]
    return PP, S, np.ceil(lam_v + k * folga_v)


def simula(PP, S, ini):
    PPv, Sv = PP.values.astype(float), S.values.astype(float)
    n, T = D.shape
    out = {c: np.zeros(n) for c in ["procura", "vendido", "perdido", "est_medio", "pedidos", "pedidos_falhos"]}
    for i in range(n):
        est, chega_em, qtd, falhou, soma_est = float(ini.iloc[i]), -1, 0.0, False, 0.0
        for t in range(T):
            if t == chega_em:
                est += qtd; out["pedidos_falhos"][i] += falhou
                chega_em, qtd, falhou = -1, 0.0, False
            d = D[i, t]
            vend = min(est, d); est -= vend
            out["procura"][i] += d; out["vendido"][i] += vend; out["perdido"][i] += d - vend
            if d - vend > 0 and chega_em >= 0:
                falhou = True
            m = mes_do_dia[t]
            if chega_em < 0 and est <= PPv[i, m]:
                q = math.ceil(Sv[i, m] - est)
                if q > 0:
                    chega_em, qtd, falhou = t + PRAZO_DIAS, q, False
                    out["pedidos"][i] += 1
            soma_est += est
        out["est_medio"][i] = soma_est / T
    return pd.DataFrame(out, index=cods)


def resumo(r, por=None):
    d = r.assign(custo=custo, vv=r.vendido * custo, ve=r.est_medio * custo)
    g = d.groupby(por) if por is not None else d.assign(t="total").groupby("t")
    s = g[["procura", "vendido", "perdido", "pedidos", "pedidos_falhos", "vv", "ve"]].sum()
    return pd.DataFrame({"atendimento": s.vendido / s.procura, "nivel_servico": 1 - s.pedidos_falhos / s.pedidos,
                         "estoque_medio": s.ve, "giro": s.vv / s.ve * 365 / len(dias), "perdido_un": s.perdido})


# ------------------------------------------------------------------ versões
sig_teste, sig_uso = sigmas(prev_teste), sigmas(prev_uso)
err = (prev_teste[CAL_MESES] - real_m[CAL_MESES])
g = pd.DataFrame({"e": err.sum(axis=1), "r": real_m[CAL_MESES].sum(axis=1), "g": grupo}).groupby("g")[["e", "r"]].sum()
fator07 = pd.Series(1 / (1 + (g.e / g.r).reindex(grupo.values).values), index=cods)
fa07 = prev_teste.mul(fator07, axis=0)
volta07 = fa07[VOLTA]
reg = metodo_est.eq("normal")
p(f"σ médio dos regulares (normal | volta): teste {sig_teste['normal'][reg].mean():.2f} | {sig_teste['volta'][reg].mean():.2f}"
  f"  ·  uso {sig_uso['normal'][reg].mean():.2f} | {sig_uso['volta'][reg].mean():.2f}")

k_sis = classe.map(K_SISTEMA)
versoes = {"07 (teste), k do sistema": (fa07, sig_teste, k_sis, volta07)}
for kk in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, "sistema"]:
    kv = k_sis if kk == "sistema" else kk
    versoes[f"uso + σ do teste, k={kk}"] = (prev_uso, sig_teste, kv, volta_uso)
    versoes[f"uso + σ do uso, k={kk}"] = (prev_uso, sig_uso, kv, volta_uso)

linhas, t0 = [], time.time()
for nome, (fa, sig, kv, vp) in versoes.items():
    r = simula(*politica(fa, sig, kv, vp))
    for rec, tab in [("total", resumo(r)), *[(c, resumo(r, classe).loc[[c]]) for c in ["A", "B", "C"]],
                     ("regulares", resumo(r, metodo_est).loc[["normal"]])]:
        linhas.append({"versao": nome, "recorte": rec, **tab.iloc[0].to_dict()})
    print(f"  {nome}: {time.time() - t0:.0f}s", flush=True)
cur = pd.DataFrame(linhas)
cur.to_csv(AQUI / "curva_folga.csv", index=False)

pd.set_option("display.width", 220)
for rec in ["total", "A", "B", "C", "regulares"]:
    t = cur[cur.recorte == rec].set_index("versao")[["atendimento", "nivel_servico", "estoque_medio", "giro", "perdido_un"]]
    meta = f" (meta de nível de serviço {NIVEL_SERVICO[rec]:.0%})" if rec in NIVEL_SERVICO else ""
    p(f"\n=== {rec}{meta} ===")
    p(t.assign(atendimento=(t.atendimento * 100).round(1), nivel_servico=(t.nivel_servico * 100).round(1),
               estoque_medio=t.estoque_medio.round(0), giro=t.giro.round(2), perdido_un=t.perdido_un.round(0)).to_string())
(AQUI / "resultado_folga.txt").write_text("\n".join(SAIDA), encoding="utf-8")
