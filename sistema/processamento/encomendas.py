"""
Etapa 4 · Encomendas do colégio (canal ESCOLA).

Não têm previsão: são pedidos com prazo, feitos pela mantenedora. O dashboard mostra o histórico
(o que foi pedido, quando, por quem e quanto) num painel próprio, separado das vendas de balcão.
"""
import pandas as pd

from .comum import log


def formata_doc(valor):
    """CNPJ/CPF lido como número volta a texto com os zeros da esquerda (14 dígitos para CNPJ, 11 para CPF)."""
    if pd.isna(valor):
        return None
    s = str(int(valor))
    return s.zfill(14) if len(s) > 11 else s.zfill(11)


def montar_encomendas(ent):
    f = ent.vendas
    e = f[f.CANAL.eq("ESCOLA")].copy()
    e["DOC"] = e.CPF_CNPJ.map(formata_doc)
    cli = ent.clientes.assign(DOC=ent.clientes.CPF_CNPJ.map(formata_doc)).drop_duplicates("DOC")
    e = e.merge(cli[["DOC", "NOME_CLIENTE", "CIDADE", "UF"]], on="DOC", how="left")
    desc = ent.produtos.set_index("COD_PREVISAO").DESCRICAO_PRODUTO
    desc_cad = ent.dim_produtos.drop_duplicates("CODPRODUTO").set_index("CODPRODUTO").DESCRICAO_PRODUTO
    e["DESCRICAO_PRODUTO"] = e.COD_PREVISAO.map(desc).fillna(e.CODPRODUTO.map(desc_cad))   # reserva: cadastro
    itens = e.assign(DATA=e.DIA.dt.strftime("%Y-%m-%d"), MES=e.MES.astype(str))[
        ["LOJA", "CODORCAMENTO", "NUMITEM", "DATA", "MES", "TIPO_OPERACAO", "NUMERONOTA", "DOC", "NOME_CLIENTE",
         "CIDADE", "UF", "COD_PREVISAO", "DESCRICAO_PRODUTO", "QTD_LIQ", "VALOR_LIQ", "CUSTO_LIQ"]
    ].rename(columns={"DOC": "CPF_CNPJ", "QTD_LIQ": "QUANTIDADE", "VALOR_LIQ": "VALOR", "CUSTO_LIQ": "CUSTO"})
    itens = itens.sort_values(["DATA", "LOJA", "CODORCAMENTO", "NUMITEM"]).reset_index(drop=True)
    log(f"encomendas: {itens.CODORCAMENTO.nunique()} pedidos, {len(itens)} itens, R$ {itens.VALOR.sum():,.2f}")
    return itens
