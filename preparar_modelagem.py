#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
preparar_modelagem.py -- base limpa (modelo estrela) + base de previsao de demanda

Le SOMENTE ./saida_etl_v2 (nao altera nada la) e grava em ./saida_modelagem.

Decisoes:
- Periodo: jan/2021 a ago/2026 (set/2026 tem so 22 dias). Treino 2021-01..2024-12, teste 2025-01..2026-08.
- ABC recalculada so no periodo (e uma versao so com o treino, usada no experimento sem "olhar o futuro").
- Regulares (>= 24 meses, >= 2 janeiros, venda em >= 50% dos meses e media >= 2 unid./mes no ultimo ano)
  -> media de XGBoost + SARIMAX + sazonal ingenuo;
  esporadicos e historico curto -> TSB x indice sazonal (categoria; loja inteira se esparsa).
- Produtos que trocam de codigo todo ano (agendas, livros de ingles por semestre) sao encadeados numa serie so.
- Uniformes Joao Paulo II continuam em todas as tabelas; so nao recebem previsao (descontinuados).
"""
import re, unicodedata
from pathlib import Path
import numpy as np
import pandas as pd

PASTA = Path(__file__).resolve().parent
ENT = PASTA / "saida_etl_v2"
SAI = PASTA / "saida_modelagem"; SAI.mkdir(exist_ok=True)
FMT = "%m/%d/%Y %H:%M:%S"
INI, FIM = pd.Period("2021-01", "M"), pd.Period("2026-08", "M")
FIM_TREINO = pd.Period("2024-12", "M")
LOG = []
def log(s=""):
    print(s, flush=True); LOG.append(str(s))

def norm(s):
    s = unicodedata.normalize("NFKD", str(s)); s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", s)).strip()

# ------------------------------------------------------------------ leitura
fv = pd.read_csv(ENT / "fact_vendas.csv", low_memory=False, dtype={"CPF_CNPJ": str})
fo = pd.read_csv(ENT / "fact_outras_operacoes.csv", low_memory=False, dtype={"CPF_CNPJ": str})
dp = pd.read_csv(ENT / "dim_produtos.csv", low_memory=False)
dc = pd.read_csv(ENT / "dim_clientes.csv", low_memory=False, dtype={"CPF_CNPJ": str})
log(f"=== Leitura (saida_etl_v2, sem alteracao) ===\n  fact_vendas {fv.shape} | fact_outras {fo.shape} | dim_produtos {dp.shape} | dim_clientes {dc.shape}")
fv["_DT"] = pd.to_datetime(fv.DATA, format=FMT); fv["_M"] = fv._DT.dt.to_period("M")

# ------------------------------------------------------------------ canal
nome_cli = dc.set_index("CPF_CNPJ").NOME_CLIENTE.to_dict()
def canal(doc):
    if not isinstance(doc, str) or len(doc) != 14: return "VAREJO"
    if doc.startswith("60982352"): return "ESCOLA"          # Associacao Brasileira de Educacao e Cultura (mantenedora do colegio)
    return "ESCOLA" if re.search(r"EDUCA|ENSINO|COLEGIO|ESCOLA", norm(nome_cli.get(doc, ""))) else "VAREJO"
canais = {d: canal(d) for d in fv.CPF_CNPJ.dropna().unique()}
fv["CANAL"] = fv.CPF_CNPJ.map(canais).fillna("VAREJO")
log(f"  canal: {fv[fv.TIPO_OPERACAO.eq('venda')].groupby('CANAL').VALOR_LIQUIDO.sum().round(2).to_dict()}")

# ------------------------------------------------------------------ chave de previsao (encadeia codigos anuais)
dp["_N"] = dp.DESCRICAO_PRODUTO.map(norm)
# servicos (sem estoque): viram a categoria SERVIÇOS; ficam nas vendas, mas fora da ABC, dos indices e da previsao
SERVICOS = {5960: "IMPRESSAO", 8812: "IMPRESSAO COLORIDA", 5959: "COPIA",
            6815: "FRETE ASA SUL", 6661: "FRETE PLANO PILOTO", 6660: "FRETE FORA PLANO PILOTO"}
eh_serv = dp.COD_PRODUTO_UNIFICADO.isin(SERVICOS)
dp.loc[eh_serv, ["CATEGORIA", "CATEGORIA_ORIGEM"]] = ["SERVIÇOS", "manual_servico"]
log(f"  servicos (categoria SERVIÇOS): {int(eh_serv.sum())} codigos -> {sorted(dp.loc[eh_serv, 'DESCRICAO_PRODUTO'].unique())}")
ANUAL = re.compile(r"\b(CTJ\s*20\d{3}|20[12]\d{2}|20[12]\d)\b")
dp["TROCA_CODIGO_ANUAL"] = dp.DESCRICAO_PRODUTO.astype(str).str.upper().str.contains(ANUAL)
dp["_SEMANO"] = np.where(dp.TROCA_CODIGO_ANUAL, dp._N.str.replace(r"\b(CTJ \d{5}|20[12]\d{2}|20[12]\d)\b", " ", regex=True)
                         .str.replace(r"\s+", " ", regex=True).str.strip(), None)
vol = fv[fv.TIPO_OPERACAO.eq("venda")].groupby("COD_PRODUTO_UNIFICADO").QUANTIDADE.sum()
dp["_VOL"] = dp.COD_PRODUTO_UNIFICADO.map(vol).fillna(0)
anual = dp[dp.TROCA_CODIGO_ANUAL & dp._SEMANO.notna()]
# codigo da serie = o codigo mais recente da cadeia (e o que continua sendo vendido)
cad = anual.sort_values("CODPRODUTO").groupby("_SEMANO").COD_PRODUTO_UNIFICADO.last()
dp["COD_PREVISAO"] = dp.COD_PRODUTO_UNIFICADO
dp.loc[anual.index, "COD_PREVISAO"] = anual._SEMANO.map(cad).values
encad = anual.groupby("_SEMANO").COD_PRODUTO_UNIFICADO.nunique()
log(f"  produtos que trocam de codigo todo ano: {int(dp.TROCA_CODIGO_ANUAL.sum())} codigos -> {len(encad)} series ({int((encad>1).sum())} com mais de um codigo encadeado)")
mapa_prev = dp.set_index("CODPRODUTO").COD_PREVISAO
fv["COD_PREVISAO"] = fv.CODPRODUTO.map(mapa_prev).fillna(fv.COD_PRODUTO_UNIFICADO).astype("int64")

# ------------------------------------------------------------------ ciclo de vida, ABC, ativo
v = fv[fv.TIPO_OPERACAO.eq("venda")]
vida = v.groupby("COD_PREVISAO").agg(PRIMEIRA_VENDA=("_DT", "min"), ULTIMA_VENDA=("_DT", "max"))
ref = pd.Timestamp("2026-08-31 23:59:59")
vida["ATIVO"] = vida.ULTIMA_VENDA >= ref - pd.DateOffset(months=12)
fim_tr = pd.Timestamp("2024-12-31 23:59:59")
vt = v[v._DT <= fim_tr].groupby("COD_PREVISAO")._DT.max()
vida["ATIVO_NO_FIM_DO_TREINO"] = vida.index.map(vt).notna() & (vida.index.map(vt) >= fim_tr - pd.DateOffset(months=12))

def abc(serie):
    s = serie[serie > 0].sort_values(ascending=False); c = s.cumsum() / s.sum()
    return pd.Series(np.select([c <= 0.8, c <= 0.95], ["A", "B"], "C"), index=s.index)
SERV_PREV = set(dp.loc[dp.CATEGORIA.eq("SERVIÇOS"), "COD_PREVISAO"])
jan = v[(v._M >= INI) & (v._M <= FIM) & ~v.COD_PREVISAO.isin(SERV_PREV)]   # ABC so de produtos (sem servicos)
vida["CLASSE_ABC"] = abc(jan.groupby("COD_PREVISAO").VALOR_LIQUIDO.sum())
vida["CLASSE_ABC_TREINO"] = abc(jan[jan._M <= FIM_TREINO].groupby("COD_PREVISAO").VALOR_LIQUIDO.sum())

cat_prev = (dp.sort_values("_VOL", ascending=False).drop_duplicates("COD_PREVISAO").set_index("COD_PREVISAO")[["DESCRICAO_PRODUTO", "CATEGORIA"]])
vida = vida.join(cat_prev)
vida["DESCONTINUADO"] = vida.CATEGORIA.astype(str).str.contains("JOAO PAULO")
vida["MOTIVO_DESCONTINUADO"] = np.where(vida.DESCONTINUADO, "Uniformes Joao Paulo II: loja deixou de comercializar", None)
sm = vida.DESCRICAO_PRODUTO.astype(str).str.contains("Sistema Marista", case=False)
vida.loc[sm, "DESCONTINUADO"] = True
vida.loc[sm, "MOTIVO_DESCONTINUADO"] = "Sistema Marista: livros passaram a ser fornecidos pelo colegio (desde 2019)"
log(f"\n=== Ciclo de vida ===\n  series com venda (historico todo): {len(vida):,} | ativas (venda nos ultimos 12m): {int(vida.ATIVO.sum()):,} | descontinuadas: {int(vida.DESCONTINUADO.sum())}")
log(f"  ABC no periodo 2021-01..2026-08: {vida.CLASSE_ABC.value_counts().sort_index().to_dict()} | so treino: {vida.CLASSE_ABC_TREINO.value_counts().sort_index().to_dict()}")

# ------------------------------------------------------------------ demanda mensal
meses = pd.period_range(INI, FIM, freq="M")
base = fv[fv.TIPO_OPERACAO.isin(["venda", "devolucao_venda"]) & (fv._M >= INI) & (fv._M <= FIM)].copy()
g = base.pivot_table(index=["COD_PREVISAO", "_M"], columns=["CANAL", "TIPO_OPERACAO"], values="QUANTIDADE", aggfunc="sum", fill_value=0)
g.columns = [f"{c}_{t}" for c, t in g.columns]
for c in ["VAREJO_venda", "VAREJO_devolucao_venda", "ESCOLA_venda", "ESCOLA_devolucao_venda"]:
    if c not in g: g[c] = 0.0
val = base.groupby(["COD_PREVISAO", "_M"]).VALOR_LIQ.sum().rename("VALOR_LIQ")
lj = base[base.TIPO_OPERACAO.eq("venda")].pivot_table(index=["COD_PREVISAO", "_M"], columns="LOJA", values="QUANTIDADE", aggfunc="sum", fill_value=0)
lj.columns = [f"QTD_VENDIDA_LOJA{c}" for c in lj.columns]
g = g.join(val).join(lj).fillna(0).reset_index()
# grade completa: do 1o mes com venda no periodo ate ago/2026
ini_serie = g.groupby("COD_PREVISAO")._M.min()
grade = pd.concat([pd.DataFrame({"COD_PREVISAO": k, "_M": pd.period_range(m, FIM, freq="M")}) for k, m in ini_serie.items()])
dm = grade.merge(g, on=["COD_PREVISAO", "_M"], how="left").fillna(0)
dm["QTD_VENDIDA_VAREJO"] = dm.VAREJO_venda; dm["QTD_DEVOLVIDA_VAREJO"] = dm.VAREJO_devolucao_venda
dm["QTD_VENDIDA_ESCOLA"] = dm.ESCOLA_venda; dm["QTD_DEVOLVIDA_ESCOLA"] = dm.ESCOLA_devolucao_venda
dm["DEMANDA_VAREJO"] = (dm.QTD_VENDIDA_VAREJO - dm.QTD_DEVOLVIDA_VAREJO).clip(lower=0)
dm["DEMANDA_ESCOLA"] = (dm.QTD_VENDIDA_ESCOLA - dm.QTD_DEVOLVIDA_ESCOLA).clip(lower=0)
dm["DEMANDA_TOTAL"] = dm.DEMANDA_VAREJO + dm.DEMANDA_ESCOLA
dm["CONJUNTO"] = np.where(dm._M <= FIM_TREINO, "treino", "teste")
dm["MES"] = dm._M.astype(str)
for c in ["QTD_VENDIDA_LOJA1", "QTD_VENDIDA_LOJA2"]:
    if c not in dm: dm[c] = 0.0
dm = dm[["COD_PREVISAO", "MES", "CONJUNTO", "QTD_VENDIDA_VAREJO", "QTD_DEVOLVIDA_VAREJO", "DEMANDA_VAREJO",
         "QTD_VENDIDA_ESCOLA", "QTD_DEVOLVIDA_ESCOLA", "DEMANDA_ESCOLA", "DEMANDA_TOTAL",
         "QTD_VENDIDA_LOJA1", "QTD_VENDIDA_LOJA2", "VALOR_LIQ"]]
neg = ((base.assign(s=np.where(base.TIPO_OPERACAO.eq("venda"), 1, -1) * base.QUANTIDADE)
        .groupby(["COD_PREVISAO", "_M"]).s.sum()) < 0).sum()
log(f"\n=== Demanda mensal ===\n  {dm.COD_PREVISAO.nunique():,} series, {len(dm):,} linhas (meses sem venda preenchidos com zero)")
log(f"  meses em que a devolucao superou a venda (ficaram em zero): {int(neg)}")
log(f"  demanda total: varejo {dm.DEMANDA_VAREJO.sum():,.0f} | escola {dm.DEMANDA_ESCOLA.sum():,.0f} unidades")

# ------------------------------------------------------------------ indice sazonal (so treino)
tr = dm[dm.CONJUNTO.eq("treino")].merge(vida[["CATEGORIA"]], left_on="COD_PREVISAO", right_index=True, how="left")
tr = tr[tr.CATEGORIA.ne("SERVIÇOS")]                                       # servicos fora dos indices
tr["MES_NUM"] = tr.MES.str[5:].astype(int)
def indice(df, col):
    m = df.groupby(["MES", "MES_NUM"])[col].sum().reset_index()
    if m[col].sum() == 0: return None, 0
    cobertura = (m[col] > 0).mean()
    idx = m.groupby("MES_NUM")[col].mean(); idx = idx / idx.mean()
    return idx.reindex(range(1, 13)).fillna(0), cobertura
linhas = []
loja_idx, _ = indice(tr, "DEMANDA_VAREJO")
for mnum, x in loja_idx.items(): linhas.append(("LOJA_TOTAL", "VAREJO", mnum, x, 1.0))
esc_idx, cob_e = indice(tr, "DEMANDA_ESCOLA")
for mnum, x in esc_idx.items(): linhas.append(("ESCOLA_TOTAL", "ESCOLA", mnum, x, cob_e))
cats_ok = []
for cat, d in tr.groupby("CATEGORIA"):
    idx, cob = indice(d, "DEMANDA_VAREJO")
    if idx is None or cob < 0.8 or cat == "SEM CATEGORIA": continue
    cats_ok.append(cat)
    for mnum, x in idx.items(): linhas.append((cat, "VAREJO", mnum, x, cob))
isz = pd.DataFrame(linhas, columns=["GRUPO_INDICE", "CANAL", "MES_NUM", "INDICE_SAZONAL", "COBERTURA_MESES_TREINO"]).round(4)
isz.to_csv(SAI / "indice_sazonal.csv", index=False)
# indice so com 2021-2023, para a VALIDACAO (ajuste ate 2023, validacao 2024) nao "conhecer" o ano validado;
# mesmos grupos do indice principal, para toda serie achar o seu grupo
trv = tr[tr.MES <= "2023-12"]
lv = [("LOJA_TOTAL", "VAREJO", m, x) for m, x in indice(trv, "DEMANDA_VAREJO")[0].items()]
iv_e = indice(trv, "DEMANDA_ESCOLA")[0]
if iv_e is not None: lv += [("ESCOLA_TOTAL", "ESCOLA", m, x) for m, x in iv_e.items()]
for cat in cats_ok:
    iv = indice(trv[trv.CATEGORIA.eq(cat)], "DEMANDA_VAREJO")[0]
    if iv is None: iv = indice(trv, "DEMANDA_VAREJO")[0]
    lv += [(cat, "VAREJO", m, x) for m, x in iv.items()]
pd.DataFrame(lv, columns=["GRUPO_INDICE", "CANAL", "MES_NUM", "INDICE_SAZONAL"]).round(4).to_csv(SAI / "indice_sazonal_validacao.csv", index=False)
# indice com TODO o periodo (2021 a ago/2026), so para a PREVISAO FINAL (notebook 05); o experimento segue com os
# indices acima. Mesmos grupos do indice principal, para toda serie achar o seu grupo
tf = dm.merge(vida[["CATEGORIA"]], left_on="COD_PREVISAO", right_index=True, how="left")
tf = tf[tf.CATEGORIA.ne("SERVIÇOS")].copy()
tf["MES_NUM"] = tf.MES.str[5:].astype(int)
loja_f = indice(tf, "DEMANDA_VAREJO")[0]
lf = [("LOJA_TOTAL", "VAREJO", m, x) for m, x in loja_f.items()]
for cat in cats_ok:
    i_f = indice(tf[tf.CATEGORIA.eq(cat)], "DEMANDA_VAREJO")[0]
    if i_f is None: i_f = loja_f
    lf += [(cat, "VAREJO", m, x) for m, x in i_f.items()]
pd.DataFrame(lf, columns=["GRUPO_INDICE", "CANAL", "MES_NUM", "INDICE_SAZONAL"]).round(4).to_csv(SAI / "indice_sazonal_final.csv", index=False)
log(f"\n=== Indice sazonal (treino) ===\n  categorias com indice proprio: {len(cats_ok)} | demais usam LOJA_TOTAL | escola usa ESCOLA_TOTAL")
log(f"  LOJA_TOTAL jan={loja_idx[1]:.2f} fev={loja_idx[2]:.2f} jul={loja_idx[7]:.2f} nov={loja_idx[11]:.2f} | ESCOLA_TOTAL out={esc_idx[10]:.2f} nov={esc_idx[11]:.2f}")

# ------------------------------------------------------------------ produtos_modelagem (metodo por serie)
st = dm.copy(); st["_M"] = pd.PeriodIndex(st.MES, freq="M")
def resumo(df, col, lim):
    d = df[df._M <= lim]
    return d.groupby("COD_PREVISAO").agg(**{
        f"MESES_HIST": ("_M", "size"),
        f"MESES_COM_VENDA": (col, lambda s: int((s > 0).sum())),
        f"JANEIROS_COM_VENDA": (col, lambda s: int(((s > 0) & (d.loc[s.index, "_M"].dt.month == 1)).sum())),
        f"DEMANDA": (col, "sum")})
rt = resumo(st, "DEMANDA_VAREJO", FIM_TREINO).add_suffix("_TREINO")
rf = resumo(st, "DEMANDA_VAREJO", FIM).add_suffix("_PERIODO")
re_ = st.groupby("COD_PREVISAO").agg(DEMANDA_ESCOLA_PERIODO=("DEMANDA_ESCOLA", "sum"))
pm = vida.join(rt).join(rf).join(re_)
pm = pm[pm.MESES_HIST_PERIODO.notna()].copy()          # so series com venda no periodo
pm["TEM_DEMANDA_ESCOLA"] = pm.DEMANDA_ESCOLA_PERIODO.fillna(0) > 0
# media mensal de demanda (varejo) nos ultimos 12 meses de cada referencia: separa regulares de baixo volume
for suf, fim_ref in [("TREINO", FIM_TREINO), ("PERIODO", FIM)]:
    m12 = st[(st._M > fim_ref - 12) & (st._M <= fim_ref)].groupby("COD_PREVISAO").DEMANDA_VAREJO.sum() / 12
    pm[f"MEDIA_12M_{suf}"] = pm.index.to_series().map(m12).fillna(0).round(2)
pm["GRUPO_INDICE"] = np.where(pm.CATEGORIA.isin(cats_ok), pm.CATEGORIA, "LOJA_TOTAL")
pm["TROCA_CODIGO_ANUAL"] = pm.index.isin(dp.loc[dp.TROCA_CODIGO_ANUAL, "COD_PREVISAO"])
# livros: recorrente (vendeu em >=3 dos 4 anos de treino) x rotativo (depende da lista adotada)
anos_l = v[(v._M >= INI) & (v._M <= FIM_TREINO)].groupby("COD_PREVISAO")._DT.apply(lambda s: s.dt.year.nunique())
pm["TIPO_LIVRO"] = np.where(pm.CATEGORIA.eq("LIVROS"), np.where(pm.index.map(anos_l).fillna(0) >= 3, "recorrente", "rotativo"), None)

def metodo(r, sufixo, classe, ativo):
    # o metodo e decidido pela REGULARIDADE da demanda (dados suficientes para o SARIMA), nao pela classe ABC;
    # a ABC orienta a politica de estoque
    if r.CATEGORIA == "SERVIÇOS": return "sem_previsao", "servico (sem estoque)"
    if r.DESCONTINUADO: return "sem_previsao", "descontinuado"
    if not r[ativo]: return "sem_previsao", "sem venda nos ultimos 12 meses"
    hist, com_venda, jans = r[f"MESES_HIST_{sufixo}"], r[f"MESES_COM_VENDA_{sufixo}"], r[f"JANEIROS_COM_VENDA_{sufixo}"]
    if pd.isna(hist): return "SAZONAL_INGENUO", "sem venda no periodo de referencia (serie nova)"
    if r.TROCA_CODIGO_ANUAL: return "SAZONAL_INGENUO", "codigo troca todo ano"
    # regulares (decisao 06/11/2026): media de XGBoost global (Tweedie, profundidade 9, taxa 0,03) + SARIMAX
    # (AutoARIMA, ordem por AIC, serie desde 2017, variavel de pandemia mar-dez/2020) + sazonal ingenuo.
    # regular de baixo volume (media < 2 unid./mes no ultimo ano) -> TSB: nesses produtos o TSB errou menos que o trio
    if hist >= 24 and jans >= 2 and com_venda / hist >= 0.5:
        if r[f"MEDIA_12M_{sufixo}"] < 2:
            return "TSB", "regular de baixo volume (media < 2 unid./mes nos ultimos 12 meses)"
        return "XGB+SARIMAX+INGENUO", "historico >= 24 meses, >= 2 janeiros, venda em >= 50% dos meses e media >= 2 unid./mes"
    # testado em 01/11/2026: TSB (alfa 0,4 / beta 0,2, escolhidos pelo WAPE trimestral na validacao) venceu o sazonal
    # ingenuo tanto nos esporadicos com historico quanto no historico curto (este confirmado na validacao de 2024)
    if hist < 24 or jans < 2: return "TSB", "historico curto (< 24 meses ou < 2 janeiros com venda)"
    return "TSB", "demanda esporadica (venda em < 50% dos meses)"
pm[["METODO", "MOTIVO_METODO"]] = pm.apply(lambda r: pd.Series(metodo(r, "PERIODO", "CLASSE_ABC", "ATIVO")), axis=1)
# experimento: so com informacao ate dez/2024
def metodo_tr(r):
    if r.CATEGORIA == "SERVIÇOS": return metodo(r, "TREINO", "CLASSE_ABC_TREINO", "ATIVO_NO_FIM_DO_TREINO")
    if pd.isna(r.MESES_HIST_TREINO): return "fora_do_teste", "comecou a vender so no periodo de teste"
    return metodo(r, "TREINO", "CLASSE_ABC_TREINO", "ATIVO_NO_FIM_DO_TREINO")
pm[["METODO_EXPERIMENTO", "MOTIVO_METODO_EXPERIMENTO"]] = pm.apply(lambda r: pd.Series(metodo_tr(r)), axis=1)
# canal ESCOLA (decisao 07/11/2026): encomendas com prazo, que chegam antes -> sem previsao estatistica;
# acompanhadas num painel proprio do dashboard, separadas do balcao (nao somam a previsao do VAREJO)
pm["METODO_ESCOLA"] = np.where(pm.TEM_DEMANDA_ESCOLA & ~pm.DESCONTINUADO, "sem_previsao (encomenda com prazo; painel no dashboard)", None)
for c in ["PRIMEIRA_VENDA", "ULTIMA_VENDA"]: pm[c] = pm[c].dt.strftime(FMT)
pm.index.name = "COD_PREVISAO"
cols_pm = ["DESCRICAO_PRODUTO", "CATEGORIA", "CLASSE_ABC", "CLASSE_ABC_TREINO", "ATIVO", "ATIVO_NO_FIM_DO_TREINO",
           "DESCONTINUADO", "MOTIVO_DESCONTINUADO", "TROCA_CODIGO_ANUAL", "TIPO_LIVRO", "PRIMEIRA_VENDA", "ULTIMA_VENDA",
           "MESES_HIST_TREINO", "MESES_COM_VENDA_TREINO", "JANEIROS_COM_VENDA_TREINO", "DEMANDA_TREINO",
           "MESES_HIST_PERIODO", "MESES_COM_VENDA_PERIODO", "JANEIROS_COM_VENDA_PERIODO", "DEMANDA_PERIODO",
           "MEDIA_12M_TREINO", "MEDIA_12M_PERIODO",
           "TEM_DEMANDA_ESCOLA", "DEMANDA_ESCOLA_PERIODO", "GRUPO_INDICE",
           "METODO", "MOTIVO_METODO", "METODO_EXPERIMENTO", "MOTIVO_METODO_EXPERIMENTO", "METODO_ESCOLA"]
pm = pm[cols_pm]
for c in [c for c in cols_pm if c.startswith(("MESES_", "JANEIROS_"))]: pm[c] = pm[c].astype("Int64")
pm.to_csv(SAI / "produtos_modelagem.csv")
fat_p = jan.groupby("COD_PREVISAO").VALOR_LIQUIDO.sum()
log(f"\n=== Metodo por serie ===")
for c in ["METODO", "METODO_EXPERIMENTO"]:
    t = pm.groupby(c).agg(series=("CATEGORIA", "size")); t["%fat_periodo"] = (pm.index.to_series().map(fat_p).groupby(pm[c]).sum() / fat_p.sum() * 100).round(1)
    log(f"  {c}:\n" + t.to_string())
log(f"  livros: {pm.TIPO_LIVRO.value_counts().to_dict()} | series com encomenda da escola: {int(pm.TEM_DEMANDA_ESCOLA.sum())}")

dm = dm.merge(pm[["CLASSE_ABC", "METODO", "METODO_EXPERIMENTO"]], left_on="COD_PREVISAO", right_index=True, how="left")
dm.to_csv(SAI / "demanda_mensal.csv", index=False, float_format="%.4f")

# ------------------------------------------------------------------ fatos enxutas (estrela)
log("\n=== Tabelas enxutas ===")
FATO = ["LOJA", "CODORCAMENTO", "NUMITEM", "DATA", "STATUS", "TIPO_OPERACAO", "SINAL", "CANAL",
        "CODPRODUTO", "COD_PRODUTO_UNIFICADO", "COD_PREVISAO", "QUANTIDADE", "PRECO_UNIT", "PRECO_TABELA", "CUSTO_UNIT",
        "DESCONTO_PCT", "DESCONTO_VALOR", "VALOR_LIQUIDO", "CUSTO_TOTAL", "MARGEM_VALOR", "QTD_LIQ", "VALOR_LIQ", "CUSTO_LIQ",
        "MARGEM_CONFIAVEL", "VENDEDOR", "CODCONDPAG", "CODTIPOPAG", "NUMERONOTA", "NF_CANCELADA", "CPF_CNPJ", "CPF_ORIGEM"]
QUAL = ["LOJA", "CODORCAMENTO", "NUMITEM", "ORIGEM_TABELA", "CONFERE_RELATORIO", "TEVE_CANCELAMENTO_NO_CAIXA"] + \
       [c for c in fv.columns if c.startswith("FLAG_") and c != "FLAG_DUPLICADA_ENTRE_LOJAS"]
INT = ["STATUS", "SINAL", "CODPRODUTO", "COD_PRODUTO_UNIFICADO", "COD_PREVISAO", "CODCONDPAG", "NUMERONOTA", "NUMITEM"]
fz = fv[FATO].copy()
for c in INT: fz[c] = pd.to_numeric(fz[c], errors="coerce").round().astype("Int64")
fz.to_csv(SAI / "fact_vendas.csv", index=False, float_format="%.4f")
fv[QUAL].to_csv(SAI / "fact_qualidade.csv", index=False)
log(f"  fact_vendas: {fz.shape[1]} colunas (era 62) | fact_qualidade: {len(QUAL)} colunas (flags e auditoria)")
fo2 = fo[~fo.TIPO_OPERACAO.eq("orcamento_aberto")].copy()
fo2["CANAL"] = fo2.CPF_CNPJ.map(canais).fillna("VAREJO") if "CPF_CNPJ" in fo2 else "VAREJO"
fo2["COD_PREVISAO"] = fo2.CODPRODUTO.map(mapa_prev)
FO = [c for c in FATO if c in fo2.columns] + ["DATACANCELAMENTO", "MOTIVOCANCELAMENTO"]
fo2 = fo2[FO]
for c in INT: 
    if c in fo2: fo2[c] = pd.to_numeric(fo2[c], errors="coerce").round().astype("Int64")
fo2.to_csv(SAI / "fact_outras_operacoes.csv", index=False, float_format="%.4f")
log(f"  fact_outras_operacoes: {len(fo2):,} itens ({fo2.TIPO_OPERACAO.value_counts().to_dict()}) -- orcamentos em aberto retirados")

# dimensoes
dpo = dp.drop(columns=["_N", "_SEMANO", "_VOL"]).copy()
vp = vida[["PRIMEIRA_VENDA", "ULTIMA_VENDA", "ATIVO", "CLASSE_ABC", "DESCONTINUADO", "MOTIVO_DESCONTINUADO"]].copy()
for c in ["PRIMEIRA_VENDA", "ULTIMA_VENDA"]: vp[c] = vp[c].dt.strftime(FMT)
dpo = dpo.merge(vp, left_on="COD_PREVISAO", right_index=True, how="left")
dpo["ATIVO"] = dpo.ATIVO.fillna(False); dpo["DESCONTINUADO"] = dpo.DESCONTINUADO.fillna(False)
dpo.loc[dpo.CATEGORIA.astype(str).str.contains("JOAO PAULO"), ["DESCONTINUADO", "MOTIVO_DESCONTINUADO"]] = [True, "Uniformes Joao Paulo II: loja deixou de comercializar"]
dpo = dpo.rename(columns={"PRODUTO_INATIVO": "INATIVO_NO_SISTEMA"})
dpo = dpo[["CODPRODUTO", "COD_PRODUTO_UNIFICADO", "COD_PREVISAO", "DESCRICAO_PRODUTO", "DESCRICAO_ORIGINAL", "CATEGORIA", "CATEGORIA_ORIGEM",
           "GRUPO_CADASTRO", "CODGRUPO", "CODFORNECEDOR", "CODBARRAS", "PRECO", "DATACADASTRO", "INATIVO_NO_SISTEMA",
           "ATIVO", "DESCONTINUADO", "MOTIVO_DESCONTINUADO", "CLASSE_ABC", "PRIMEIRA_VENDA", "ULTIMA_VENDA",
           "TROCA_CODIGO_ANUAL", "FLAG_PRODUTO_CADASTRO_DUPLICADO", "FLAG_CODBARRAS_DUPLICADO"]]
for c in ["CODGRUPO", "CODFORNECEDOR", "COD_PREVISAO", "COD_PRODUTO_UNIFICADO"]: dpo[c] = pd.to_numeric(dpo[c], errors="coerce").round().astype("Int64")
dpo.to_csv(SAI / "dim_produtos.csv", index=False)
dco = dc.drop(columns=[c for c in ["SEXO", "EMAIL", "NOME_FANTASIA", "FONE"] if c in dc.columns]).copy()
dco.insert(4, "CANAL", dco.CPF_CNPJ.map(canais).fillna("VAREJO"))
dco.to_csv(SAI / "dim_clientes.csv", index=False)
for f in ["dim_lojas.csv", "dim_status.csv"]:
    pd.read_csv(ENT / f).to_csv(SAI / f, index=False)
MESES_PT = ["janeiro","fevereiro","marco","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro"]
cal = pd.DataFrame({"MES": pd.period_range("2016-12", "2026-12", freq="M")})
cal["ANO"] = cal.MES.dt.year; cal["MES_NUM"] = cal.MES.dt.month; cal["NOME_MES"] = cal.MES_NUM.map(lambda m: MESES_PT[m-1])
cal["TRIMESTRE"] = cal.MES.dt.quarter
cal["PERIODO_ESCOLAR"] = cal.MES_NUM.map(lambda m: "volta as aulas" if m in (1, 2) else ("lista de material / encomendas" if m in (10, 11, 12) else "ano letivo"))
cal["CONJUNTO"] = np.select([cal.MES < INI, cal.MES <= FIM_TREINO, cal.MES <= FIM], ["fora (antes de 2021)", "treino", "teste"], "futuro")
cal["MES"] = cal.MES.astype(str)
cal.to_csv(SAI / "dim_calendario.csv", index=False)
log(f"  dim_produtos {dpo.shape} | dim_clientes {dco.shape} | dim_calendario {cal.shape} | dim_lojas | dim_status")

# conferencia
tot_v2 = fv[fv.TIPO_OPERACAO.eq("venda")].VALOR_LIQUIDO.sum(); tot_new = fz[fz.TIPO_OPERACAO.eq("venda")].VALOR_LIQUIDO.sum()
log(f"\n=== Conferencia ===\n  faturamento v2 R$ {tot_v2:,.2f} | nova fact_vendas R$ {tot_new:,.2f} | linhas {len(fv):,} = {len(fz):,}")
q_base = base[base.TIPO_OPERACAO.eq('venda')].QUANTIDADE.sum()
log(f"  unidades vendidas no periodo: fact {q_base:,.0f} | demanda_mensal {dm.QTD_VENDIDA_VAREJO.sum()+dm.QTD_VENDIDA_ESCOLA.sum():,.0f}")
(SAI / "log_modelagem.txt").write_text("\n".join(LOG), encoding="utf-8")
