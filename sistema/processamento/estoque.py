"""
Etapa 2 · Estoque (mesma lógica do notebook 06_estoque).

1. Classificação ABC com AHP (faturamento 12m, margem 36m, concentração na volta às aulas 36m).
2. Erro (σ por época) e viés de cada produto, do teste.
3. Estoque de segurança: curva normal nos regulares, Poisson nos grupos TSB, × k da classe.
4. Reposição normal (mês de referência) e compra da volta às aulas (dez a fev).
5. Os três números: precisa ter, estoque do banco e falta comprar (só quando o status é "comprar").
"""
import numpy as np
import pandas as pd

import config
from .comum import log, nome_grupo

COLUNAS_SUGESTAO = [
    "COD_PREVISAO", "DESCRICAO_PRODUTO", "CATEGORIA", "METODO", "GRUPO",
    "faturamento", "margem", "item_de_lista", "NOTA_AHP", "CLASSE_AHP", "CLASSE_ABC_TRADICIONAL",
    "NIVEL_SERVICO", "Z", "K", "METODO_ESTOQUE", "SIGMA_NORMAL", "SIGMA_ORIGEM_NORMAL", "SIGMA_VOLTA", "SIGMA_ORIGEM_VOLTA",
    "VIES_GRUPO", "FATOR_VIES",
    "PREVISAO_MES_REF", "ESTOQUE_SEGURANCA", "PONTO_PEDIDO",
    "PRECISA_TER", "ESTOQUE_BANCO", "FALTA_COMPRAR", "STATUS",
    "VENDA_MENSAL_PREVISTA", "COBERTURA_MESES", "UNIDADES_EXCESSO", "VALOR_EXCESSO",
    "VOLTA_PREVISAO", "VOLTA_ES", "VOLTA_PRECISA_TER", "VOLTA_FALTA_COMPRAR",
    "CUSTO_UNIT", "ALERTA_ESTOQUE"]


def periodo_volta_aulas(mes_ref):
    """Próxima temporada de volta às aulas (dez a fev) a partir do mês de referência.
    Em jan ou fev a temporada já está em andamento: vale a que começou no dez anterior."""
    ano = mes_ref.year if mes_ref.month >= 3 else mes_ref.year - 1
    return pd.period_range(f"{ano}-12", f"{ano + 1}-02", freq="M")


def pesos_ahp_de(matriz, nomes):
    """Pesos pela matriz normalizada e a consistência (λmáx, IC, IR de Saaty, RC)."""
    M = np.array(matriz, dtype=float)
    pesos = (M / M.sum(axis=0)).mean(axis=1)
    n = len(M)
    lambda_max = np.mean((M @ pesos) / pesos)
    IC = (lambda_max - n) / (n - 1)
    IR = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32}[n]
    RC = IC / IR if IR > 0 else 0.0
    return dict(zip(nomes, pesos)), dict(lambda_max=lambda_max, IC=IC, IR=IR, RC=RC)


def pesos_ahp():
    """AHP da classificação do estoque (faturamento, margem, item de lista)."""
    return pesos_ahp_de(config.AHP_MATRIZ, config.AHP_CRITERIOS)


def quantil_poisson(lam, p):
    """Menor k com P(venda <= k) >= p, quando a venda do período segue uma Poisson de média lam."""
    if lam <= 0:
        return 0
    if lam > 100:                              # média alta: a Poisson fica igual à normal
        return int(np.ceil(lam + config.Z[p] * np.sqrt(lam)))
    k, prob = 0, np.exp(-lam)
    acumulada = prob
    while acumulada < p:
        k += 1
        prob *= lam / k
        acumulada += prob
    return k


def plano_de_compras(pm_mes, crit):
    """Simula a política mês a mês: começa com o estoque de hoje; em cada mês, se o estoque chegou ao
    ponto de pedido, compra o que falta para o "precisa ter"; depois desconta a venda prevista do mês.
    Resultado: quanto comprar em cada mês futuro, supondo que a loja siga a sugestão.
    No 1º mês a compra é igual à da reposição. Produtos com estoque negativo no banco ficam de fora
    (primeiro é preciso conferir o inventário)."""
    m = pm_mes.sort_values(["COD_PREVISAO", "MES"])
    cods = crit.index[crit.ESTOQUE_BANCO >= 0]
    meses = sorted(m.MES.unique())
    tab = {c: m.pivot(index="COD_PREVISAO", columns="MES", values=c).reindex(index=cods, columns=meses)
           for c in ["PONTO_PEDIDO", "QUANTO_TER", "PREVISAO_AJUSTADA"]}
    s = crit.ESTOQUE_CALCULO.reindex(cods).fillna(0).values.astype(float)
    linhas = []
    for mes in meses:
        pp, qt, venda = (tab[c][mes].fillna(0).values for c in ["PONTO_PEDIDO", "QUANTO_TER", "PREVISAO_AJUSTADA"])
        inicio = s.copy()
        compra = np.where(s <= pp, np.clip(qt - s, 0, None), 0.0)
        s = np.clip(s + compra - venda, 0, None)          # venda maior que o estoque = venda perdida
        linhas.append(pd.DataFrame({"COD_PREVISAO": cods, "MES": mes, "ESTOQUE_INICIO_PREVISTO": inicio,
                                    "COMPRA_PREVISTA": compra}))
    plano = pd.concat(linhas, ignore_index=True)
    plano["MES"] = plano.MES.astype(str)
    return plano


def calcular_estoque(ent, prev):
    corte = ent.corte
    mes_ref = corte + 1
    volta_aulas = periodo_volta_aulas(mes_ref)
    meses_volta = config.MESES_VOLTA

    prev = prev.copy()
    prev["MES"] = pd.PeriodIndex(prev.MES, freq="M")
    pm = ent.produtos.set_index("COD_PREVISAO")
    cods = prev.COD_PREVISAO.unique()

    # ------------------------------------------------------------ 1. AHP
    PESOS, consistencia = pesos_ahp()

    # ------------------------------------------------------------ 2. critérios
    fv = ent.vendas
    fv = fv[fv.CANAL.eq("VAREJO") & fv.COD_PREVISAO.isin(cods)]
    ult12 = fv[(fv.MES > corte - 12) & (fv.MES <= corte)]
    ult36 = fv[(fv.MES > corte - 36) & (fv.MES <= corte)]
    dm = ent.demanda
    d36 = dm[(dm.MES > corte - 36) & (dm.MES <= corte) & dm.COD_PREVISAO.isin(cods)]

    crit = pd.DataFrame(index=pd.Index(cods, name="COD_PREVISAO"))
    crit["faturamento"] = ult12.groupby("COD_PREVISAO").VALOR_LIQ.sum().reindex(crit.index).fillna(0).clip(lower=0)
    conf = ult36[ult36.MARGEM_CONFIAVEL.astype(str).str.upper().isin(["TRUE", "1", "T"])]
    g = conf.groupby("COD_PREVISAO")[["VALOR_LIQ", "CUSTO_LIQ"]].sum()
    margem = ((g.VALOR_LIQ - g.CUSTO_LIQ) / g.VALOR_LIQ).where(g.VALOR_LIQ > 0).clip(0, 1)
    crit["margem"] = margem.reindex(crit.index)
    crit["CATEGORIA"] = pm.CATEGORIA.reindex(crit.index).fillna("SEM CATEGORIA")
    crit["margem"] = crit.margem.fillna(crit.groupby("CATEGORIA").margem.transform("median")).fillna(crit.margem.median())
    volta = d36.MES.dt.month.isin(meses_volta)
    tot = d36.groupby("COD_PREVISAO").DEMANDA_VAREJO.sum()
    crit["item_de_lista"] = (d36[volta].groupby("COD_PREVISAO").DEMANDA_VAREJO.sum() / tot).reindex(crit.index).fillna(0)

    # ------------------------------------------------------------ 3. nota e classe
    for c in config.AHP_CRITERIOS:
        crit[f"pct_{c}"] = crit[c].rank(pct=True)
    crit["NOTA_AHP"] = sum(PESOS[c] * crit[f"pct_{c}"] for c in config.AHP_CRITERIOS)
    posicao = crit.NOTA_AHP.rank(ascending=False, method="first") / len(crit)
    a, b = config.CORTES_CLASSE
    crit["CLASSE_AHP"] = np.select([posicao <= a, posicao <= b], ["A", "B"], "C")
    crit["CLASSE_ABC_TRADICIONAL"] = pm.CLASSE_ABC.reindex(crit.index)

    # ------------------------------------------------------------ 4. erro e viés (do teste)
    erros = ent.erros_teste.copy()
    erros["erro"] = erros.escolhido - erros.real
    erros["EPOCA"] = np.where(pd.PeriodIndex(erros.MES, freq="M").month.isin(meses_volta), "volta", "normal")
    soma = erros.groupby("grupo")[["erro", "real"]].sum()
    vies = soma.erro / soma.real
    crit["GRUPO"] = pm.MOTIVO_METODO.reindex(crit.index).map(nome_grupo)
    crit["VIES_GRUPO"] = crit.GRUPO.map(vies).fillna(0)
    crit["FATOR_VIES"] = 1 / (1 + crit.VIES_GRUPO) if config.CORRIGIR_VIES else 1.0

    prox12 = prev[prev.MES <= mes_ref + 11].copy()
    prox12["EPOCA"] = np.where(prox12.MES.dt.month.isin(meses_volta), "volta", "normal")
    for epoca in ["normal", "volta"]:
        e = erros[erros.EPOCA == epoca]
        por_prod = e.groupby("COD").agg(rmse=("erro", lambda x: np.sqrt((x ** 2).mean())), real_medio=("real", "mean"))
        sigma = por_prod.rmse.reindex(crit.index)
        origem = pd.Series(np.where(sigma.notna(), "teste do produto", "mediana do grupo"), index=crit.index)
        razao = (por_prod.rmse / por_prod.real_medio).replace(np.inf, np.nan)
        razao_grupo = razao.groupby(crit.GRUPO.reindex(razao.index)).median()
        prev_media = prox12[prox12.EPOCA == epoca].groupby("COD_PREVISAO").PREVISAO.mean().reindex(crit.index)
        faltando = sigma.isna()
        sigma[faltando] = crit.GRUPO[faltando].map(razao_grupo) * prev_media[faltando]
        crit[f"SIGMA_{epoca.upper()}"] = sigma.fillna(0)
        crit[f"SIGMA_ORIGEM_{epoca.upper()}"] = origem

    # ------------------------------------------------------------ 5. ES, ponto de pedido e quanto ter, por mês
    crit["NIVEL_SERVICO"] = crit.CLASSE_AHP.map(config.NIVEL_SERVICO)
    crit["Z"] = crit.NIVEL_SERVICO.map(config.Z)
    crit["K"] = crit.CLASSE_AHP.map(config.K_CLASSE)
    crit["METODO_ESTOQUE"] = np.where(crit.GRUPO.str.contains("TSB"), "poisson", "normal")
    prazo, cobertura = config.PRAZO_MESES, config.COBERTURA_MESES

    pm_mes = prev[["COD_PREVISAO", "MES", "PREVISAO"]].merge(
        crit[["CLASSE_AHP", "Z", "K", "SIGMA_NORMAL", "SIGMA_VOLTA", "FATOR_VIES", "METODO_ESTOQUE", "NIVEL_SERVICO"]],
        left_on="COD_PREVISAO", right_index=True)
    pm_mes["SIGMA_MES"] = np.where(pm_mes.MES.dt.month.isin(meses_volta), pm_mes.SIGMA_VOLTA, pm_mes.SIGMA_NORMAL)
    pm_mes["PREVISAO_AJUSTADA"] = pm_mes.PREVISAO * pm_mes.FATOR_VIES
    # regulares: curva normal
    pm_mes["ESTOQUE_SEGURANCA"] = pm_mes.K * pm_mes.Z * pm_mes.SIGMA_MES * np.sqrt(prazo)
    pm_mes["PONTO_PEDIDO"] = pm_mes.PREVISAO_AJUSTADA * prazo + pm_mes.ESTOQUE_SEGURANCA
    pm_mes["QUANTO_TER"] = pm_mes.PREVISAO_AJUSTADA * (cobertura + prazo) + pm_mes.ESTOQUE_SEGURANCA
    # grupos TSB: Poisson (unidades inteiras)
    eh_p = pm_mes.METODO_ESTOQUE.eq("poisson")
    lam_prazo = pm_mes.PREVISAO_AJUSTADA * prazo
    lam_alvo = pm_mes.PREVISAO_AJUSTADA * (cobertura + prazo)
    q_pp = pd.Series([quantil_poisson(l, p) for l, p in zip(lam_prazo[eh_p], pm_mes.NIVEL_SERVICO[eh_p])], index=lam_prazo[eh_p].index)
    q_alvo = pd.Series([quantil_poisson(l, p) for l, p in zip(lam_alvo[eh_p], pm_mes.NIVEL_SERVICO[eh_p])], index=lam_alvo[eh_p].index)
    k_p = pm_mes.K[eh_p]
    pm_mes.loc[eh_p, "ESTOQUE_SEGURANCA"] = k_p * (q_pp - lam_prazo[eh_p])
    pm_mes.loc[eh_p, "PONTO_PEDIDO"] = lam_prazo[eh_p] + k_p * (q_pp - lam_prazo[eh_p])
    pm_mes.loc[eh_p, "QUANTO_TER"] = lam_alvo[eh_p] + k_p * (q_alvo - lam_alvo[eh_p])

    # ------------------------------------------------------------ 6. estoque do banco e sugestão
    est = ent.estoque_banco
    crit["ESTOQUE_BANCO"] = est.groupby("COD_PREVISAO").ESTOQUE.sum().reindex(crit.index).fillna(0)
    crit["CUSTO_UNIT"] = est.groupby("COD_PREVISAO").CUSTOPONDERADO.max().reindex(crit.index)
    crit["ESTOQUE_CALCULO"] = crit.ESTOQUE_BANCO.clip(lower=0)

    ref = pm_mes[pm_mes.MES == mes_ref].set_index("COD_PREVISAO")
    crit["PREVISAO_MES_REF"] = ref.PREVISAO_AJUSTADA
    crit["ESTOQUE_SEGURANCA"] = ref.ESTOQUE_SEGURANCA
    crit["PONTO_PEDIDO"] = ref.PONTO_PEDIDO
    crit["PRECISA_TER"] = ref.QUANTO_TER

    media_mensal = pm_mes[pm_mes.MES <= mes_ref + 11].groupby("COD_PREVISAO").PREVISAO_AJUSTADA.mean().reindex(crit.index)
    limite = config.LIMITE_EXCESSO_MESES
    crit["VENDA_MENSAL_PREVISTA"] = media_mensal
    crit["COBERTURA_MESES"] = (crit.ESTOQUE_CALCULO / media_mensal).where(media_mensal > 0)
    crit.loc[(media_mensal <= 0) & (crit.ESTOQUE_CALCULO > 0), "COBERTURA_MESES"] = np.inf
    excesso = (crit.ESTOQUE_CALCULO - limite * media_mensal.fillna(0)).clip(lower=0)
    crit["UNIDADES_EXCESSO"] = np.where(crit.COBERTURA_MESES > limite, excesso, 0)
    crit["VALOR_EXCESSO"] = crit.UNIDADES_EXCESSO * crit.CUSTO_UNIT

    # "comprar" só quando há algo a comprar: produto com previsão ~0 e estoque 0 chega ao ponto de pedido (0 <= 0)
    # mas não precisa de nada; esses ficam "ok"
    crit["STATUS"] = np.select([crit.ESTOQUE_BANCO < 0,
                                (crit.ESTOQUE_CALCULO <= crit.PONTO_PEDIDO) & (crit.PRECISA_TER - crit.ESTOQUE_CALCULO > 1e-6),
                                crit.COBERTURA_MESES > limite],
                               ["conferir inventário", "comprar", "estoque excessivo"], "ok")
    crit["FALTA_COMPRAR"] = np.where(crit.STATUS == "comprar", (crit.PRECISA_TER - crit.ESTOQUE_CALCULO).clip(lower=0), 0)
    crit["ALERTA_ESTOQUE"] = np.select([crit.ESTOQUE_BANCO < 0, crit.COBERTURA_MESES > limite],
                                       ["conferir inventário (estoque negativo no banco)",
                                        f"estoque excessivo (mais de {limite} meses de venda)"], "")

    va = pm_mes[pm_mes.MES.isin(volta_aulas)].groupby("COD_PREVISAO").PREVISAO_AJUSTADA.sum()
    crit["VOLTA_PREVISAO"] = va.reindex(crit.index).fillna(0)
    crit["VOLTA_ES"] = crit.K * crit.Z * crit.SIGMA_VOLTA * np.sqrt(len(volta_aulas))
    crit["VOLTA_PRECISA_TER"] = crit.VOLTA_PREVISAO + crit.VOLTA_ES
    p_ = crit.METODO_ESTOQUE.eq("poisson")
    q_v = pd.Series([quantil_poisson(l, p) for l, p in zip(crit.VOLTA_PREVISAO[p_], crit.NIVEL_SERVICO[p_])], index=crit.index[p_])
    crit.loc[p_, "VOLTA_ES"] = crit.K[p_] * (q_v - crit.VOLTA_PREVISAO[p_])
    crit.loc[p_, "VOLTA_PRECISA_TER"] = crit.VOLTA_PREVISAO[p_] + crit.VOLTA_ES[p_]
    crit["VOLTA_FALTA_COMPRAR"] = (crit.VOLTA_PRECISA_TER - crit.ESTOQUE_CALCULO).clip(lower=0)

    # ------------------------------------------------------------ 7. tabelas de saída
    info = pm[["DESCRICAO_PRODUTO", "METODO"]].reindex(crit.index)
    sugestao = info.join(crit).reset_index()[COLUNAS_SUGESTAO].rename(
        columns={"faturamento": "FATURAMENTO_12M", "margem": "MARGEM", "item_de_lista": "CONCENTRACAO_VOLTA_AULAS"})
    sugestao["MES_REFERENCIA"] = str(mes_ref)
    sugestao["VOLTA_INICIO"], sugestao["VOLTA_FIM"] = str(volta_aulas[0]), str(volta_aulas[-1])

    por_mes = pm_mes.assign(MES=pm_mes.MES.astype(str))[
        ["COD_PREVISAO", "MES", "CLASSE_AHP", "METODO_ESTOQUE", "PREVISAO", "PREVISAO_AJUSTADA",
         "SIGMA_MES", "ESTOQUE_SEGURANCA", "PONTO_PEDIDO", "QUANTO_TER"]].reset_index(drop=True)
    por_mes = por_mes.merge(plano_de_compras(pm_mes, crit), on=["COD_PREVISAO", "MES"], how="left")

    ahp = pd.DataFrame({"CRITERIO": list(PESOS), "PESO": list(PESOS.values())})
    contagem = sugestao.STATUS.value_counts().to_dict()
    log(f"estoque: {len(sugestao)} produtos | AHP RC = {consistencia['RC']:.3f} | reposição {mes_ref}: {contagem} | "
        f"volta às aulas {volta_aulas[0]} a {volta_aulas[-1]}")
    return dict(sugestao=sugestao, por_mes=por_mes, ahp=ahp, consistencia=consistencia)
