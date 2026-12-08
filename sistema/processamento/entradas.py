"""
Leitura dos arquivos de entrada.

Cada arquivo é lido uma vez só, na primeira vez que alguma etapa pede, e fica guardado
(cached_property). Assim a fact_vendas (100 MB) não é lida três vezes.
Nada aqui grava arquivo: a saida_modelagem e as exportações do sistema são só lidas.
"""
from functools import cached_property

import pandas as pd

import config

FMT_DATA = "%m/%d/%Y %H:%M:%S"


class Entradas:
    def __init__(self, corte=config.CORTE):
        self.corte = pd.Period(corte, freq="M")
        self.pasta = config.PASTA_MODELAGEM

    @cached_property
    def produtos(self):
        """Uma linha por série (COD_PREVISAO): categoria, classe ABC, método e motivo."""
        return pd.read_csv(self.pasta / "produtos_modelagem.csv")

    @cached_property
    def demanda(self):
        """Demanda mensal por série desde jan/2021 (balcão e escola), com zeros nos meses sem venda."""
        dm = pd.read_csv(self.pasta / "demanda_mensal.csv",
                         usecols=["COD_PREVISAO", "MES", "DEMANDA_VAREJO", "DEMANDA_ESCOLA", "VALOR_LIQ"])
        dm["MES"] = pd.PeriodIndex(dm.MES, freq="M")
        return dm

    @cached_property
    def vendas(self):
        """Itens de venda e devolução (todas as datas), com o dia e o mês já calculados."""
        f = pd.read_csv(self.pasta / "fact_vendas.csv",
                        usecols=["LOJA", "CODORCAMENTO", "NUMITEM", "DATA", "TIPO_OPERACAO", "CANAL",
                                 "CODPRODUTO", "COD_PREVISAO", "QTD_LIQ", "VALOR_LIQ", "CUSTO_LIQ",
                                 "MARGEM_CONFIAVEL", "CPF_CNPJ", "NUMERONOTA", "VENDEDOR"],
                        low_memory=False)
        f = f[f.TIPO_OPERACAO.isin(["venda", "devolucao_venda"])].copy()
        f["DATA_HORA"] = pd.to_datetime(f.DATA, format=FMT_DATA)
        f["DIA"] = f.DATA_HORA.dt.normalize()
        f["MES"] = f.DIA.dt.to_period("M")
        return f

    @cached_property
    def indice_sazonal(self):
        return pd.read_csv(self.pasta / "indice_sazonal_final.csv")

    @cached_property
    def dim_produtos(self):
        return pd.read_csv(self.pasta / "dim_produtos.csv", usecols=["CODPRODUTO", "COD_PREVISAO", "DESCRICAO_PRODUTO"])

    @cached_property
    def clientes(self):
        c = pd.read_csv(self.pasta / "dim_clientes.csv", usecols=["CPF_CNPJ", "NOME_CLIENTE", "CIDADE", "UF"])
        return c.dropna(subset=["CPF_CNPJ"]).drop_duplicates("CPF_CNPJ")

    @cached_property
    def arquivo_estoque(self):
        return config.arquivo_estoque()

    @cached_property
    def estoque_banco(self):
        """Estoque atual exportado do sistema (as duas lojas), já ligado ao COD_PREVISAO."""
        est = pd.read_csv(self.arquivo_estoque, usecols=["LOJA", "CODPRODUTO", "ESTOQUE", "CUSTOPONDERADO"],
                          low_memory=False)
        return est.merge(self.dim_produtos[["CODPRODUTO", "COD_PREVISAO"]], on="CODPRODUTO", how="inner")

    @cached_property
    def erros_teste(self):
        """Previsto × real no teste (jan/2025 a ago/2026) com o método final de cada produto."""
        return pd.read_csv(config.ARQ_ERROS_TESTE)
