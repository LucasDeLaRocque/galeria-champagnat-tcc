"""
Etapa 3 · Indicadores (mesma lógica do notebook 08_indicadores).

Os 13 indicadores: GMROI (principal); faturamento líquido (apoio: número de vendas), margem bruta,
ticket médio; taxa de recompra, intervalo entre compras, LTV; disponibilidade, giro, capital parado;
WAPE, viés e sinal de rastreamento da previsão.

Vendas e clientes: janela móvel de 12 meses. Estoque: só o mês de referência (o sistema guarda só o
estoque de hoje). Previsão: a previsão em uso (refeita todo mês, com a correção do viés) nos últimos 12 meses.
"""
import numpy as np
import pandas as pd

import config
from .comum import log


def br(x):
    """Número inteiro no padrão brasileiro (1.234.567), para os textos de apoio dos cards."""
    return f"{x:,.0f}".replace(",", ".")


def calcular_indicadores(ent, sugestao):
    corte = ent.corte
    meses = pd.period_range(pd.Period(config.INICIO_INDICADORES, freq="M"), corte, freq="M")

    f = ent.vendas
    f = f[(f.MES >= meses[0]) & (f.MES <= corte)].copy()
    f["CLIENTE"] = f.CPF_CNPJ.astype(str).str.replace(r"\.0$", "", regex=True).where(f.CPF_CNPJ.notna())
    f["CONFIAVEL"] = f.MARGEM_CONFIAVEL.astype(str).str.upper().isin(["TRUE", "1", "T"])

    # ------------------------------------------------------------ vendas
    mens = pd.DataFrame(index=meses)
    mens["faturamento"] = f.groupby("MES").VALOR_LIQ.sum()
    mens["faturamento_balcao"] = f[f.CANAL.eq("VAREJO")].groupby("MES").VALOR_LIQ.sum()
    vendas = f[f.TIPO_OPERACAO.eq("venda")].drop_duplicates(["LOJA", "CODORCAMENTO"])
    mens["numero_vendas"] = vendas.groupby("MES").size()
    mens["numero_vendas_balcao"] = vendas[vendas.CANAL.eq("VAREJO")].groupby("MES").size()
    conf = f[f.CONFIAVEL].groupby("MES")[["VALOR_LIQ", "CUSTO_LIQ"]].sum()
    mens["receita_conf"], mens["custo_conf"] = conf.VALOR_LIQ, conf.CUSTO_LIQ
    mens["custo_total"] = f.groupby("MES").CUSTO_LIQ.sum()
    mens = mens.fillna(0)
    movel = lambda col: mens[col].rolling(12).sum()

    ind = pd.DataFrame(index=meses)
    ind["Faturamento líquido (12m)"] = movel("faturamento")
    ind["Número de vendas (12m)"] = movel("numero_vendas")
    ind["Margem bruta"] = 1 - movel("custo_conf") / movel("receita_conf")
    ind["Ticket médio"] = movel("faturamento_balcao") / movel("numero_vendas_balcao")
    # valores do próprio mês (para o gráfico de barras do dashboard)
    ind["Faturamento líquido (mês)"] = mens.faturamento
    ind["Número de vendas (mês)"] = mens.numero_vendas

    # ------------------------------------------------------------ clientes
    fc = f[f.CLIENTE.notna() & f.CANAL.eq("VAREJO")]
    cli_mes = fc[fc.TIPO_OPERACAO.eq("venda")].groupby("MES").CLIENTE.apply(set)
    visitas = fc[fc.TIPO_OPERACAO.eq("venda")][["CLIENTE", "DIA"]].drop_duplicates().sort_values(["CLIENTE", "DIA"])
    visitas["GAP"] = visitas.groupby("CLIENTE").DIA.diff().dt.days
    visitas["MES"] = visitas.DIA.dt.to_period("M")
    marg_cli = (fc.assign(M=fc.VALOR_LIQ - fc.CUSTO_LIQ).groupby("MES").M.sum()).reindex(meses).fillna(0)

    def uniao(lista):
        s = set()
        for m in lista:
            s |= cli_mes.get(m, set())
        return s

    for i, t in enumerate(meses):
        if i < 23:
            continue
        ant, atu = uniao(meses[i - 23:i - 11]), uniao(meses[i - 11:i + 1])
        rec = len(ant & atu) / len(ant) if ant else np.nan
        ind.loc[t, "Taxa de recompra (12m)"] = rec
        ind.loc[t, "Clientes ativos (12m)"] = len(atu)
        g = visitas[(visitas.MES > t - 24) & (visitas.MES <= t)].GAP
        ind.loc[t, "Intervalo médio entre compras (dias)"] = g[g.notna()].median()
        margem_por_cliente = marg_cli[meses[i - 11:i + 1]].sum() / len(atu) if atu else np.nan
        ind.loc[t, "Lifetime Value (R$ de margem)"] = margem_por_cliente / (1 - rec) if rec < 1 else np.nan
    ident = fc.groupby("MES").VALOR_LIQ.sum().reindex(meses).fillna(0)
    ind["% faturamento com cliente identificado (12m)"] = ident.rolling(12).sum() / movel("faturamento_balcao")

    # ------------------------------------------------------------ estoque (mês de referência)
    sug = sugestao
    est_valor = (sug.ESTOQUE_BANCO.clip(lower=0) * sug.CUSTO_UNIT).sum()
    com_venda = sug[sug.PREVISAO_MES_REF > 0]
    disponibilidade = (com_venda.ESTOQUE_BANCO > 0).mean()
    cmv_12m = mens.custo_total[meses[-12:]].sum()
    margem_12m = (mens.faturamento - mens.custo_total)[meses[-12:]].sum()
    capital_parado = sug.VALOR_EXCESSO.sum()
    giro = cmv_12m / est_valor
    gmroi = margem_12m / est_valor

    # ------------------------------------------------------------ previsão
    # previsão em uso (refeita todo mês, 1 mês à frente, já com a correção do viés) nos últimos 12 meses;
    # o teste do TCC (uma previsão só, feita em dez/2024) continua na tela de previsão, à parte
    a = ent.acompanhamento
    t = pd.DataFrame({"COD": a.COD_PREVISAO, "MES": pd.PeriodIndex(a.MES, freq="M"), "real": a.REAL,
                      "escolhido": a.PREVISAO, "grupo": a.GRUPO})
    t = t[(t.MES > corte - 12) & (t.MES <= corte)]
    t["TRI"] = t.MES.dt.asfreq("Q")
    tri = t.groupby(["COD", "TRI"])[["real", "escolhido"]].sum()
    wape = (tri.escolhido - tri.real).abs().sum() / tri.real.sum()
    vies = (t.escolhido - t.real).sum() / t.real.sum()
    loja = t.groupby("MES")[["real", "escolhido"]].sum()
    loja["erro"] = loja.escolhido - loja.real
    loja["sinal_rastreamento"] = loja.erro.cumsum() / loja.erro.abs().expanding().mean()
    tp = t[t.grupo.str.startswith("regulares (XGB")].sort_values(["COD", "MES"]).assign(erro=lambda d: d.escolhido - d.real)
    tp["ts"] = tp.groupby("COD").erro.cumsum() / tp.groupby("COD").erro.transform(lambda e: e.abs().expanding().mean())
    ult = tp[tp.MES == tp.MES.max()]
    ts_loja = loja.sinal_rastreamento.iloc[-1]
    em_alarme = (ult.ts.abs() > 4).mean()
    sinal_produto = ult[["COD", "ts"]].rename(columns={"COD": "COD_PREVISAO", "ts": "SINAL_RASTREAMENTO"})

    # ------------------------------------------------------------ cards
    ult_m, ant_m = corte, corte - 12
    v = lambda col, m: ind.loc[m, col] if m in ind.index else np.nan

    def card(setor, nome, valor, anterior=np.nan, unidade="", apoio="", formato="numero"):
        return {"SETOR": setor, "INDICADOR": nome, "VALOR": valor, "VALOR_12M_ANTES": anterior,
                "VARIACAO": (valor / anterior - 1) if pd.notna(anterior) and anterior else np.nan,
                "UNIDADE": unidade, "FORMATO": formato, "APOIO": apoio, "MES_REFERENCIA": str(corte)}

    cards = pd.DataFrame([
        card("Principal", "GMROI", gmroi, unidade="R$ de margem por R$ em estoque", formato="decimal",
             apoio=f"margem 12m R$ {br(margem_12m)} ÷ estoque a custo R$ {br(est_valor)}"),
        card("Vendas", "Faturamento líquido (12m)", v("Faturamento líquido (12m)", ult_m), v("Faturamento líquido (12m)", ant_m), "R$",
             f"{br(v('Número de vendas (12m)', ult_m))} vendas (12 meses antes: {br(v('Número de vendas (12m)', ant_m))})", "moeda"),
        card("Vendas", "Margem bruta", v("Margem bruta", ult_m), v("Margem bruta", ant_m), "%", formato="percentual"),
        card("Vendas", "Ticket médio", v("Ticket médio", ult_m), v("Ticket médio", ant_m), "R$", formato="moeda"),
        card("Clientes", "Taxa de recompra (12m)", v("Taxa de recompra (12m)", ult_m), v("Taxa de recompra (12m)", ant_m), "%",
             f"{br(v('Clientes ativos (12m)', ult_m))} clientes identificados ativos", "percentual"),
        card("Clientes", "Intervalo médio entre compras", v("Intervalo médio entre compras (dias)", ult_m),
             v("Intervalo médio entre compras (dias)", ant_m), "dias", formato="inteiro"),
        card("Clientes", "Lifetime Value", v("Lifetime Value (R$ de margem)", ult_m), v("Lifetime Value (R$ de margem)", ant_m),
             "R$ de margem", f"{v('% faturamento com cliente identificado (12m)', ult_m):.0%} do faturamento com cliente identificado", "moeda"),
        card("Estoque", "Disponibilidade", disponibilidade, unidade="%", apoio="produtos com venda prevista que têm estoque",
             formato="percentual"),
        card("Estoque", "Giro do estoque", giro, unidade="vezes por ano", formato="decimal"),
        card("Estoque", "Capital parado", capital_parado, unidade="R$ a custo",
             apoio=f"{capital_parado / est_valor:.0%} do estoque", formato="moeda"),
        card("Previsão", "Erro da previsão (WAPE trimestral)", wape, unidade="%",
             apoio="previsão de 1 mês à frente, últimos 12 meses", formato="percentual"),
        card("Previsão", "Viés da previsão", vies, unidade="%", apoio="+ = previu acima do vendido", formato="percentual"),
        card("Previsão", "Sinal de rastreamento", ts_loja, unidade="(alarme se |valor| > 4)",
             apoio=f"{em_alarme:.0%} dos produtos regulares em alarme", formato="decimal"),
    ])
    cards.insert(0, "ORDEM", range(1, len(cards) + 1))

    serie = ind.dropna(how="all").copy()
    serie["Sinal de rastreamento (loja)"] = loja.sinal_rastreamento
    mensais = serie.reset_index(names="MES").melt(id_vars="MES", var_name="INDICADOR", value_name="VALOR").dropna()
    mensais["MES"] = mensais.MES.astype(str)

    cresce = lambda col: v(col, ult_m) / v(col, ant_m) - 1
    desempenho, setores, consist = desempenho_ahp({
        "Crescimento do faturamento (12m)": cresce("Faturamento líquido (12m)"),
        "Margem bruta": v("Margem bruta", ult_m),
        "Crescimento do ticket médio": cresce("Ticket médio"),
        "Taxa de recompra (12m)": v("Taxa de recompra (12m)", ult_m),
        "Intervalo médio entre compras": v("Intervalo médio entre compras (dias)", ult_m),
        "Crescimento do lifetime value": cresce("Lifetime Value (R$ de margem)"),
        "GMROI": gmroi, "Disponibilidade": disponibilidade, "Giro do estoque": giro,
        "Capital parado (% do estoque)": capital_parado / est_valor,
        "Erro da previsão (WAPE trimestral)": wape, "Viés da previsão (absoluto)": abs(vies),
        "Sinal de rastreamento (absoluto)": abs(ts_loja)}, corte)

    log(f"indicadores: GMROI {gmroi:.2f} | faturamento 12m R$ {v('Faturamento líquido (12m)', ult_m):,.0f} | "
        f"{len(mensais):,} linhas mensais")
    log(f"desempenho geral (AHP): {setores.attrs['nota_geral']:.0f}/100 | RC = {consist['RC']:.3f}")
    return dict(cards=cards, mensais=mensais, sinal_produto=sinal_produto,
                desempenho=desempenho, desempenho_setores=setores, desempenho_consistencia=consist)


def desempenho_ahp(valores, corte):
    """Nota geral (0 a 100) = soma de peso do setor × peso do indicador no setor × nota do indicador.
    Pesos pelo AHP (config.AHP_IND_MATRIZ e AHP_IND_INTERNO); nota = posição linear entre pior e melhor."""
    from .estoque import pesos_ahp_de
    pesos_setor, consist = pesos_ahp_de(config.AHP_IND_MATRIZ, config.AHP_IND_SETORES)
    linhas, consist_setores = [], {}
    for setor in config.AHP_IND_SETORES:
        nomes, matriz = config.AHP_IND_INTERNO[setor]
        pesos, c = pesos_ahp_de(matriz, nomes)
        consist_setores[setor] = c
        for nome in nomes:
            valor = valores[nome]
            pior, meta, fonte = config.REFERENCIAS_DESEMPENHO[nome]
            nota = 1.0 if meta == pior else float(np.clip((valor - pior) / (meta - pior), 0, 1))
            linhas.append(dict(SETOR=setor, INDICADOR=nome, VALOR=valor, PIOR=pior, META=meta, ORIGEM=fonte,
                               SENTIDO=1 if meta > pior else -1, NOTA=nota, PESO_SETOR=pesos_setor[setor],
                               PESO_INTERNO=pesos[nome], RC_SETOR=c["RC"]))
    d = pd.DataFrame(linhas)
    d["PESO_GLOBAL"] = d.PESO_SETOR * d.PESO_INTERNO
    d["CONTRIBUICAO"] = d.PESO_GLOBAL * d.NOTA * 100
    d["MES_REFERENCIA"] = str(corte)
    setores = d.groupby("SETOR", sort=False).agg(PESO=("PESO_SETOR", "first"), RC=("RC_SETOR", "first"),
                                                 CONTRIBUICAO=("CONTRIBUICAO", "sum")).reset_index()
    setores["NOTA"] = setores.CONTRIBUICAO / (setores.PESO * 100)        # média ponderada das notas do setor
    setores.attrs["nota_geral"] = setores.CONTRIBUICAO.sum()
    return d.drop(columns="RC_SETOR"), setores, consist
