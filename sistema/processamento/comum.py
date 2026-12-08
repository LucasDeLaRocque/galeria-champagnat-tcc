"""Funções usadas por mais de uma etapa."""
import time
from datetime import datetime

import config

_inicio = time.time()


def log(msg):
    """Escreve na tela e no processamento.log, com o horário e o tempo desde o início."""
    linha = f"[{datetime.now():%H:%M:%S} | {time.time() - _inicio:6.0f}s] {msg}"
    print(linha, flush=True)
    config.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    with open(config.ARQ_LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def nome_grupo(motivo):
    """Grupo de previsão a partir do MOTIVO_METODO (os mesmos nomes do teste_todos_produtos.csv)."""
    motivo = str(motivo)
    if motivo.startswith("historico >="):
        return "regulares (XGB + SARIMAX + ingênuo)"
    if "baixo volume" in motivo:
        return "regulares de baixo volume (TSB)"
    if "esporadica" in motivo:
        return "esporádicos (TSB)"
    if "historico curto" in motivo:
        return "histórico curto (TSB)"
    return motivo
