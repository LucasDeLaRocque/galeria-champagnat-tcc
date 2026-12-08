#!/usr/bin/env python3
"""
Atualização mensal do sistema da Galeria Champagnat.

Antes: exportar do DBeaver as 12 tabelas abaixo para a pasta  atualizacao_mensal/exportacao/
(CSV, mesmo formato da exportação de 23/09/2026: NOME_aaaammddhhmm.csv).

Depois, com o venv ativado (na pasta Tabelas CSV:  source .venv/bin/activate):
    python atualizacao_mensal/atualizar_mes.py                  # descobre o mês de corte sozinho
    python atualizacao_mensal/atualizar_mes.py --corte 2026-10  # ou informa o mês
    python atualizacao_mensal/atualizar_mes.py --conferir       # só confere a exportação, não roda nada
    python atualizacao_mensal/atualizar_mes.py --refazer 2026-10  # refaz um mês com os CSVs dele

O que faz, em ordem (tudo em pastas novas, em atualizacao_mensal/meses/aaaa-mm/):
    1. confere se as 12 tabelas estão em exportacao/ com o mesmo carimbo de data;
    2. acha o último mês completo com vendas (o "corte");
    3. move os CSVs para meses/aaaa-mm/brutos/;
    4. ETL do TCC (etl_papelaria_v2.py)      -> meses/aaaa-mm/etl/
    5. preparação (preparar_modelagem.py)    -> meses/aaaa-mm/modelagem/
    6. sistema/executar_processamento.py --corte aaaa-mm (refaz a previsão e o banco do dashboard).
saida_etl_v2, saida_modelagem e os CSVs de 23/09/2026 do TCC não são tocados.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent                  # .../Tabelas CSV/atualizacao_mensal
BASE = AQUI.parent                                        # .../Tabelas CSV
EXPORTACAO = AQUI / "exportacao"
MESES = AQUI / "meses"
TABELAS = ["ORCAMENTOS", "ORCTEMP", "ITEMSPROD", "ITEMSPRODTEMP", "PRODUTOS", "GRUPOS", "CLIENTES",
           "FORNECEDORES", "CONDPAG", "NOTAFISCAL", "CANCELAMENTOMESA", "ESTOQUE"]
CORTE_TCC = "2026-08"
PADRAO = re.compile(r"^([A-Z_]+)(_(\d{12})\.csv)$")


def achar_exportacao(pasta=EXPORTACAO):
    """Devolve (sufixo, data da exportação). Para se faltar tabela ou se houver carimbos misturados."""
    achados = {}
    for f in pasta.glob("*.csv"):
        m = PADRAO.match(f.name)
        if m and m.group(1) in TABELAS:
            achados.setdefault(m.group(2), set()).add(m.group(1))
    if not achados:
        raise SystemExit(f"nenhuma tabela exportada em {pasta}. Exporte pelo DBeaver primeiro (veja LEIA-ME.md).")
    if len(achados) > 1:
        raise SystemExit(f"há exportações de datas diferentes em {pasta}: {sorted(achados)}. Deixe só uma.")
    sufixo, tem = next(iter(achados.items()))
    faltam = [t for t in TABELAS if t not in tem]
    if faltam:
        raise SystemExit(f"faltam tabelas na exportação {sufixo}: {', '.join(faltam)}")
    return sufixo, datetime.strptime(sufixo[1:13], "%Y%m%d%H%M")


def descobrir_corte(arq_orcamentos, data_exportacao):
    """Último mês completo com vendas: o mês da última venda, se ela foi no último dia do mês; senão o anterior."""
    d = pd.read_csv(arq_orcamentos, usecols=["DATASTATUS"], low_memory=False)
    datas = pd.to_datetime(d.DATASTATUS, errors="coerce").dropna()
    ultima = datas[datas <= pd.Timestamp(data_exportacao)].max()
    mes = ultima.to_period("M")
    return (mes if ultima.normalize() == (mes + 1).to_timestamp() - pd.Timedelta(days=1) else mes - 1), ultima


class Registro:
    def __init__(self, arq):
        self.arq = arq
        arq.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, texto=""):
        print(texto, flush=True)
        with open(self.arq, "a", encoding="utf-8") as f:
            f.write(texto + "\n")


def rodar(cmd, log, env=None, cwd=None):
    log(f"$ {' '.join(str(c) for c in cmd)}")
    t = time.time()
    p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env=env, cwd=cwd, encoding="utf-8", errors="replace")
    for linha in p.stdout:
        log("    " + linha.rstrip())
    if p.wait() != 0:
        raise SystemExit(f"a etapa falhou (código {p.returncode}); veja {log.arq}")
    log(f"    ({time.time() - t:.0f}s)")


def gravar_estado(pasta, **dados):
    arq = pasta / "atualizacao.json"
    estado = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    estado.update(dados)
    arq.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Atualização mensal (exportação -> ETL -> modelagem -> dashboard)")
    ap.add_argument("--corte", help="último mês completo com vendas (aaaa-mm); se omitido, é descoberto")
    ap.add_argument("--conferir", action="store_true", help="só confere a exportação e mostra o corte")
    ap.add_argument("--refazer", metavar="AAAA-MM",
                    help="refaz um mês já atualizado, com os CSVs que já estão em meses/AAAA-MM/brutos")
    args = ap.parse_args()

    origem = EXPORTACAO
    if args.refazer:
        args.corte = args.refazer
        origem = MESES / args.refazer / "brutos"
    sufixo, data_exp = achar_exportacao(origem)
    print(f"exportação encontrada: {sufixo[1:13]} ({data_exp:%d/%m/%Y %H:%M}), 12 tabelas")
    if args.corte:
        corte = pd.Period(args.corte, freq="M")
    else:
        corte, ultima = descobrir_corte(origem / f"ORCAMENTOS{sufixo}", data_exp)
        print(f"última venda: {ultima:%d/%m/%Y %H:%M} -> mês de corte {corte}")
    if args.conferir:
        return
    if str(corte) < CORTE_TCC:
        raise SystemExit(f"corte {corte} é anterior ao do TCC ({CORTE_TCC}); nada a fazer")

    pasta = MESES / str(corte)
    if (pasta / "atualizacao.json").exists() and not args.refazer:
        raise SystemExit(f"o mês {corte} já foi atualizado ({pasta}). Para refazer: --refazer {corte}")
    brutos, etl, modelagem = pasta / "brutos", pasta / "etl", pasta / "modelagem"
    for p in (etl, modelagem):                     # refazer: limpa só as saídas deste mês
        if p.exists():
            shutil.rmtree(p)
    brutos.mkdir(parents=True, exist_ok=True)
    log = Registro(pasta / "log_atualizacao.txt")
    log("=" * 70)
    log(f"atualização {corte} iniciada em {datetime.now():%d/%m/%Y %H:%M} | exportação {sufixo[1:13]}")

    if origem != brutos:
        for t in TABELAS:
            shutil.move(str(origem / f"{t}{sufixo}"), str(brutos / f"{t}{sufixo}"))
    log(f"1. 12 tabelas em {brutos.relative_to(BASE)}")
    gravar_estado(pasta, corte=str(corte), sufixo=sufixo, exportacao=f"{data_exp:%Y-%m-%d %H:%M}",
                  etapa="brutos", inicio=f"{datetime.now():%Y-%m-%d %H:%M:%S}")

    py = sys.executable
    log("2. ETL (etl_papelaria_v2.py)")
    rodar([py, AQUI / "etapas.py", "etl", brutos, sufixo, etl], log, cwd=BASE)
    log("3. preparação (preparar_modelagem.py)")
    rodar([py, AQUI / "etapas.py", "modelagem", etl, modelagem, str(corte)], log, cwd=BASE)
    gravar_estado(pasta, etapa="modelagem")

    log("4. sistema: previsão, estoque, indicadores e banco do dashboard")
    env = dict(os.environ, GALERIA_ATUALIZACAO=str(pasta))
    rodar([py, BASE / "sistema" / "executar_processamento.py", "--corte", str(corte)], log, env=env,
          cwd=BASE / "sistema")
    gravar_estado(pasta, etapa="concluida", fim=f"{datetime.now():%Y-%m-%d %H:%M:%S}")
    log(f"atualização {corte} concluída. Abra o dashboard: python sistema/iniciar_dashboard.py")


if __name__ == "__main__":
    main()
