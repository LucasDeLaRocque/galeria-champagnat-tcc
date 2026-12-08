"""
Etapa 4b · Vendas resumidas (para a Visão geral do dashboard).

A fact_vendas tem meio milhão de itens; o dashboard não precisa de item a item. Aqui ela é somada
em tabelas pequenas, cada uma no "grão" de uma pergunta:

    vendas_mes_loja      quanto a loja vendeu em cada mês (faturamento, margem, pedidos)
    vendas_produto_mes   quanto cada produto vendeu em cada mês (ranking de produtos e categorias)
    vendas_vendedor_mes  quanto cada vendedor vendeu em cada mês (ranking de vendedores)
    vendas_horario       pedidos por mês, dia da semana e hora (mapa de dias e horários)
    vendas_dia           vendas de cada dia (curva da volta às aulas)
    clientes_ano         clientes identificados distintos por ano (não dá para somar mês a mês)

Faturamento líquido = vendas − devoluções (o mesmo dos indicadores). "Valor vendido" = só as vendas,
usado onde a pergunta é sobre o pedido (horário, vendedor).
"""
import pandas as pd

from .comum import log

DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def _confiavel(s):
    return s.astype(str).str.upper().isin(["TRUE", "1", "T"])


def montar_vendas(ent):
    f = ent.vendas.copy()
    f["MES_TXT"] = f.MES.astype(str)
    f["VENDA"] = f.TIPO_OPERACAO.eq("venda")
    conf = _confiavel(f.MARGEM_CONFIAVEL)
    f["RECEITA_CONF"] = f.VALOR_LIQ.where(conf, 0)
    f["CUSTO_CONF"] = f.CUSTO_LIQ.where(conf, 0)
    f["VALOR_VENDIDO"] = f.VALOR_LIQ.where(f.VENDA, 0)
    f["VENDEDOR"] = f.VENDEDOR.astype(str).str.strip().replace({"nan": "SEM VENDEDOR", "": "SEM VENDEDOR"})

    # um pedido = LOJA + CODORCAMENTO (só vendas finalizadas)
    v = f[f.VENDA]
    pedidos = v.groupby(["LOJA", "CODORCAMENTO"]).agg(
        DATA_HORA=("DATA_HORA", "first"), VALOR=("VALOR_LIQ", "sum"), ITENS=("NUMITEM", "size"),
        VENDEDOR=("VENDEDOR", "first")).reset_index()
    pedidos["MES_TXT"] = pedidos.DATA_HORA.dt.to_period("M").astype(str)

    # ---------------------------------------------------------- mês × loja
    g = f.groupby(["MES_TXT", "LOJA"])
    mes_loja = pd.DataFrame({
        "faturamento": g.VALOR_LIQ.sum(),
        "valor_vendido": g.VALOR_VENDIDO.sum(),
        "custo": g.CUSTO_LIQ.sum(),
        "receita_conf": g.RECEITA_CONF.sum(),
        "custo_conf": g.CUSTO_CONF.sum(),
        "unidades": g.QTD_LIQ.sum(),
        "faturamento_escola": f[f.CANAL.eq("ESCOLA")].groupby(["MES_TXT", "LOJA"]).VALOR_LIQ.sum(),
    })
    mes_loja["devolucoes"] = mes_loja.valor_vendido - mes_loja.faturamento
    mes_loja["pedidos"] = pedidos.groupby(["MES_TXT", "LOJA"]).size()
    mes_loja["itens"] = pedidos.groupby(["MES_TXT", "LOJA"]).ITENS.sum()
    mes_loja = mes_loja.fillna(0).reset_index().rename(columns={"MES_TXT": "mes", "LOJA": "loja"})

    # ---------------------------------------------------------- clientes distintos por ano
    fc = f[f.VENDA & f.CANAL.eq("VAREJO") & f.CPF_CNPJ.notna()]
    cli = fc.groupby(fc.DIA.dt.year).CPF_CNPJ.nunique()
    clientes = pd.DataFrame({"ano": cli.index.astype(str), "clientes": cli.values})
    clientes = pd.concat([clientes, pd.DataFrame([{"ano": "todos", "clientes": fc.CPF_CNPJ.nunique()}])])

    # ---------------------------------------------------------- produto × mês
    fp = f[f.COD_PREVISAO.notna()]
    gp = fp.groupby(["MES_TXT", "COD_PREVISAO"])
    produto_mes = pd.DataFrame({
        "faturamento": gp.VALOR_LIQ.sum(), "unidades": gp.QTD_LIQ.sum(), "custo": gp.CUSTO_LIQ.sum(),
        "receita_conf": gp.RECEITA_CONF.sum(), "custo_conf": gp.CUSTO_CONF.sum(),
        "pedidos": fp[fp.VENDA].drop_duplicates(["MES_TXT", "COD_PREVISAO", "LOJA", "CODORCAMENTO"])
                     .groupby(["MES_TXT", "COD_PREVISAO"]).size(),
    }).fillna(0).reset_index().rename(columns={"MES_TXT": "mes", "COD_PREVISAO": "cod_previsao"})
    produto_mes["cod_previsao"] = produto_mes.cod_previsao.astype(int)

    # ---------------------------------------------------------- vendedor × mês
    gv = v.groupby(["MES_TXT", "LOJA", "VENDEDOR"])
    vendedor_mes = pd.DataFrame({
        "valor_vendido": gv.VALOR_LIQ.sum(), "unidades": gv.QTD_LIQ.sum(),
        "receita_conf": gv.RECEITA_CONF.sum(), "custo_conf": gv.CUSTO_CONF.sum(),
        "pedidos": pedidos.groupby(["MES_TXT", "LOJA", "VENDEDOR"]).size(),
        "itens": pedidos.groupby(["MES_TXT", "LOJA", "VENDEDOR"]).ITENS.sum(),
    }).fillna(0).reset_index().rename(columns={"MES_TXT": "mes", "LOJA": "loja", "VENDEDOR": "vendedor"})

    # ---------------------------------------------------------- horário (mês × dia da semana × hora)
    pedidos["DIA_SEMANA"] = pedidos.DATA_HORA.dt.dayofweek          # 0 = segunda
    pedidos["HORA"] = pedidos.DATA_HORA.dt.hour
    horario = (pedidos.groupby(["MES_TXT", "DIA_SEMANA", "HORA"])
               .agg(pedidos=("VALOR", "size"), valor_vendido=("VALOR", "sum")).reset_index()
               .rename(columns={"MES_TXT": "mes", "DIA_SEMANA": "dia_semana", "HORA": "hora"}))

    # ---------------------------------------------------------- dia
    dia = pd.DataFrame({
        "faturamento": f.groupby("DIA").VALOR_LIQ.sum(),
        "valor_vendido": pedidos.groupby(pedidos.DATA_HORA.dt.normalize()).VALOR.sum(),
        "pedidos": pedidos.groupby(pedidos.DATA_HORA.dt.normalize()).size(),
    }).fillna(0).reset_index(names="data")
    dia["data"] = dia.data.dt.strftime("%Y-%m-%d")
    dia["dia_semana"] = pd.to_datetime(dia.data).dt.dayofweek

    log(f"vendas resumidas: {len(mes_loja)} meses×loja | {len(produto_mes):,} produto×mês | "
        f"{vendedor_mes.vendedor.nunique()} vendedores | {len(pedidos):,} pedidos | até {f.DIA.max():%d/%m/%Y}")
    return dict(vendas_mes_loja=mes_loja, vendas_produto_mes=produto_mes, vendas_vendedor_mes=vendedor_mes,
                vendas_horario=horario, vendas_dia=dia, clientes_ano=clientes,
                ultima_venda=f"{f.DIA.max():%Y-%m-%d}")
