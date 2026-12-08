"""
Conexão com o banco.

A API só LÊ o banco (modo "ro" = read-only): quem escreve é o executar_processamento.py.
Cada pedido abre a sua conexão e fecha no fim; o SQLite é um arquivo, abrir é instantâneo.
"""
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # pasta sistema (para o config.py)
import config  # noqa: E402


class BancoAusente(Exception):
    pass


@contextmanager
def conectar(caminho=None):
    caminho = Path(caminho or config.BANCO)
    if not caminho.exists():
        raise BancoAusente(f"banco não encontrado em {caminho}: rode o executar_processamento.py")
    # check_same_thread=False: o FastAPI abre a conexão (na dependência) numa "thread" e roda a rota em outra.
    # É seguro aqui porque cada pedido tem a sua própria conexão, e ela só lê.
    con = sqlite3.connect(f"file:{caminho.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row             # cada linha vira algo parecido com um dicionário
    try:
        yield con
    finally:
        con.close()


def linhas(con, sql, params=()):
    """Executa a consulta e devolve uma lista de dicionários (o formato que vira JSON)."""
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def uma(con, sql, params=()):
    r = con.execute(sql, params).fetchone()
    return dict(r) if r else None
