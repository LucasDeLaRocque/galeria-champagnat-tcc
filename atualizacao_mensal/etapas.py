"""
Roda o ETL (etl_papelaria_v2.py) e a preparação (preparar_modelagem.py) do TCC para um mês novo,
SEM alterar esses dois scripts nem as pastas saida_etl_v2 / saida_modelagem.

Como: o código original é lido, só as linhas de pasta/data abaixo são trocadas (cada uma precisa
aparecer exatamente uma vez, senão para com erro) e ele é executado. A lógica fica idêntica à do TCC.

Uso (chamado pelo atualizar_mes.py):
    python etapas.py etl        <pasta_brutos> <sufixo> <pasta_saida>
    python etapas.py modelagem  <pasta_etl> <pasta_saida> <corte aaaa-mm> [sem_futuro 0|1]
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent          # .../Tabelas CSV


def _trocar(src, trocas, nome):
    for antigo, novo in trocas:
        n = src.count(antigo)
        if n != 1:
            raise SystemExit(f"{nome}: esperava 1 ocorrência de {antigo!r}, achei {n}. "
                             "O script original mudou: revise as trocas em etapas.py.")
        src = src.replace(antigo, novo)
    return src


def _executar(arquivo, src, extras):
    g = {"__file__": str(arquivo), "__name__": "__main__"}
    g.update(extras)
    exec(compile(src, str(arquivo), "exec"), g)


def etl(brutos, sufixo, saida):
    arq = BASE / "etl_papelaria_v2.py"
    src = _trocar(arq.read_text(encoding="utf-8"), [
        ('SAIDA = PASTA / "saida_etl_v2"', "SAIDA = _SAIDA_MES"),
        ('SUF = "_202609231136.csv"', "SUF = _SUF_MES"),
        ('f = PASTA / f"{nome}{SUF}"', 'f = _BRUTOS / f"{nome}{SUF}"'),
        ("SAIDA.mkdir(exist_ok=True)", "SAIDA.mkdir(parents=True, exist_ok=True)"),
    ], arq.name)
    _executar(arq, src, {"_SAIDA_MES": Path(saida), "_SUF_MES": sufixo, "_BRUTOS": Path(brutos)})


def modelagem(ent, saida, corte, sem_futuro="0"):
    """sem_futuro="1" (usado no backtest): o ATIVO considera só vendas até o corte, como o
    ATIVO_NO_FIM_DO_TREINO do TCC. Na atualização mensal fica "0", idêntico ao TCC."""
    arq = BASE / "preparar_modelagem.py"
    trocas_futuro = [(
        'vida["ATIVO"] = vida.ULTIMA_VENDA >= ref - pd.DateOffset(months=12)',
        '_ult = vida.index.map(v[v._DT <= ref].groupby("COD_PREVISAO")._DT.max()); '
        'vida["ATIVO"] = _ult.notna() & (_ult >= ref - pd.DateOffset(months=12))')] if sem_futuro == "1" else []
    src = _trocar(arq.read_text(encoding="utf-8"), trocas_futuro + [
        ('ENT = PASTA / "saida_etl_v2"', "ENT = _ENT_MES"),
        ('SAI = PASTA / "saida_modelagem"; SAI.mkdir(exist_ok=True)',
         "SAI = _SAI_MES; SAI.mkdir(parents=True, exist_ok=True)"),
        ('pd.Period("2026-08", "M")', 'pd.Period(_CORTE_MES, "M")'),
        ('ref = pd.Timestamp("2026-08-31 23:59:59")',
         'ref = (pd.Period(_CORTE_MES, "M") + 1).to_timestamp() - pd.Timedelta(seconds=1)'),
        ('pd.period_range("2016-12", "2026-12", freq="M")', 'pd.period_range("2016-12", FIM + 16, freq="M")'),
        ("2021-01..2026-08", "2021-01..{FIM}"),
    ], arq.name)
    _executar(arq, src, {"_ENT_MES": Path(ent), "_SAI_MES": Path(saida), "_CORTE_MES": corte})


if __name__ == "__main__":
    etapa, *args = sys.argv[1:]
    {"etl": etl, "modelagem": modelagem}[etapa](*args)
