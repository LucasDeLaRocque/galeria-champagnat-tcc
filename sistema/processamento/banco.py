"""
Etapa 5 · Banco SQLite (galeria.db).

O banco é refeito inteiro a cada processamento: primeiro num arquivo temporário e, só se tudo
der certo, ele troca de lugar com o antigo. Assim o dashboard nunca lê um banco pela metade.
O histórico de execuções (tabela execucoes) é copiado do banco antigo para o novo.

O esquema (as tabelas e suas colunas) está escrito em SQL abaixo: é a documentação do banco.
"""
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import config
from .comum import log

ESQUEMA = """
-- histórico de cada vez que o processamento rodou
CREATE TABLE execucoes (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio           TEXT NOT NULL,        -- data e hora (aaaa-mm-dd hh:mm:ss)
    fim              TEXT NOT NULL,
    data_corte       TEXT NOT NULL,        -- último mês com vendas usado (aaaa-mm)
    mes_referencia   TEXT NOT NULL,        -- mês da sugestão de compra
    previsao_refeita INTEGER NOT NULL,     -- 1 = modelos treinados de novo; 0 = previsão reaproveitada
    arquivo_estoque  TEXT NOT NULL,
    duracao_s        REAL NOT NULL
);

-- parâmetros usados (tela de configurações)
CREATE TABLE parametros (
    nome      TEXT PRIMARY KEY,
    valor     TEXT NOT NULL,
    descricao TEXT
);

-- uma linha por série de produto (COD_PREVISAO)
CREATE TABLE produtos (
    cod_previsao       INTEGER PRIMARY KEY,
    descricao          TEXT,
    categoria          TEXT,
    classe_abc         TEXT,               -- ABC tradicional (só faturamento)
    classe_ahp         TEXT,               -- ABC com AHP (só produtos com previsão)
    metodo             TEXT,               -- XGB+SARIMAX+INGENUO, TSB ou sem_previsao
    motivo_metodo      TEXT,
    grupo              TEXT,
    ativo              INTEGER,
    descontinuado      INTEGER,
    primeira_venda     TEXT,
    ultima_venda       TEXT,
    tem_demanda_escola INTEGER
);

-- histórico mensal de cada série (desde jan/2021)
CREATE TABLE vendas_mensais (
    cod_previsao   INTEGER NOT NULL REFERENCES produtos(cod_previsao),
    mes            TEXT NOT NULL,
    demanda_varejo REAL,                   -- balcão: vendas - devoluções (unidades)
    demanda_escola REAL,                   -- encomendas do colégio (unidades)
    valor_liq      REAL,                   -- R$
    PRIMARY KEY (cod_previsao, mes)
);

-- previsão por produto e mês futuro
CREATE TABLE previsoes (
    cod_previsao INTEGER NOT NULL REFERENCES produtos(cod_previsao),
    mes          TEXT NOT NULL,
    h            INTEGER NOT NULL,         -- meses à frente do corte
    metodo       TEXT,
    previsao     REAL,                     -- previsão final (unidades), já com a correção do viés
    previsao_modelo REAL,                  -- previsão dos modelos, antes da correção
    fator_grupo  REAL,                     -- correção do viés: fator do grupo de método
    fator_produto REAL,                    -- correção do viés: fator do produto (redistribuído no grupo)
    xgb          REAL,                     -- partes do trio (vazias no TSB)
    sarimax      REAL,
    ingenuo      REAL,
    trio         REAL,
    data_corte   TEXT,
    PRIMARY KEY (cod_previsao, mes)
);

-- previsão em uso × real: a de 1 mês à frente feita a cada corte (no começo, a do backtest de origem móvel)
CREATE TABLE acompanhamento_previsao (
    cod_previsao    INTEGER NOT NULL,
    mes             TEXT NOT NULL,
    grupo           TEXT,
    real            REAL,
    previsto_modelo REAL,                  -- antes da correção do viés
    fator_grupo     REAL,
    fator_produto   REAL,
    previsto        REAL,                  -- com a correção (a que foi usada)
    data_corte      TEXT,
    PRIMARY KEY (cod_previsao, mes)
);

-- previsto × real no teste do TCC (uma previsão só, feita em dez/2024, para jan/2025 a ago/2026)
CREATE TABLE erros_teste (
    cod_previsao INTEGER NOT NULL,
    mes          TEXT NOT NULL,
    real         REAL,
    previsto     REAL,
    grupo        TEXT,
    PRIMARY KEY (cod_previsao, mes)
);

-- pesos do AHP
CREATE TABLE ahp_pesos (
    criterio TEXT PRIMARY KEY,
    peso     REAL NOT NULL
);

-- sugestão de compra: uma linha por produto com previsão
CREATE TABLE estoque_sugestao (
    cod_previsao             INTEGER PRIMARY KEY REFERENCES produtos(cod_previsao),
    descricao_produto        TEXT,
    categoria                TEXT,
    metodo                   TEXT,
    grupo                    TEXT,
    faturamento_12m          REAL,
    margem                   REAL,
    concentracao_volta_aulas REAL,
    nota_ahp                 REAL,
    classe_ahp               TEXT,
    classe_abc_tradicional   TEXT,
    nivel_servico            REAL,
    z                        REAL,
    k                        REAL,
    metodo_estoque           TEXT,         -- normal ou poisson
    sigma_normal             REAL,
    sigma_origem_normal      TEXT,
    sigma_volta              REAL,
    sigma_origem_volta       TEXT,
    vies_grupo               REAL,
    fator_vies               REAL,
    previsao_mes_ref         REAL,
    estoque_seguranca        REAL,
    ponto_pedido             REAL,
    precisa_ter              REAL,         -- os três números: precisa ter,
    estoque_banco            REAL,         --   estoque do banco
    falta_comprar            REAL,         --   e falta (só quando status = comprar)
    status                   TEXT,         -- conferir inventário, comprar, estoque excessivo, ok
    venda_mensal_prevista    REAL,
    cobertura_meses          REAL,         -- vazio = há estoque mas nenhuma venda prevista
    unidades_excesso         REAL,
    valor_excesso            REAL,
    volta_previsao           REAL,
    volta_es                 REAL,
    volta_precisa_ter        REAL,
    volta_falta_comprar      REAL,
    custo_unit               REAL,
    alerta_estoque           TEXT,
    sinal_rastreamento       REAL,         -- só regulares
    mes_referencia           TEXT,
    volta_inicio             TEXT,
    volta_fim                TEXT
);

-- estoque de segurança, ponto de pedido e quanto ter em cada mês previsto
CREATE TABLE estoque_por_mes (
    cod_previsao      INTEGER NOT NULL REFERENCES produtos(cod_previsao),
    mes               TEXT NOT NULL,
    classe_ahp        TEXT,
    metodo_estoque    TEXT,
    previsao          REAL,
    previsao_ajustada REAL,
    sigma_mes         REAL,
    estoque_seguranca REAL,
    ponto_pedido      REAL,
    quanto_ter        REAL,
    estoque_inicio_previsto REAL,          -- plano de compras: estoque no começo do mês, se a loja seguir a sugestão
    compra_prevista   REAL,                -- plano de compras: quanto comprar nesse mês
    PRIMARY KEY (cod_previsao, mes)
);

-- os 13 cards da visão geral
CREATE TABLE indicadores_cards (
    ordem           INTEGER PRIMARY KEY,
    setor           TEXT,
    indicador       TEXT,
    valor           REAL,
    valor_12m_antes REAL,
    variacao        REAL,
    unidade         TEXT,
    formato         TEXT,                  -- moeda, percentual, decimal, inteiro (para o front-end)
    apoio           TEXT,
    mes_referencia  TEXT
);

-- série mensal de cada indicador (formato longo)
CREATE TABLE indicadores_mensais (
    mes       TEXT NOT NULL,
    indicador TEXT NOT NULL,
    valor     REAL,
    PRIMARY KEY (mes, indicador)
);

-- itens das encomendas do colégio (canal ESCOLA)
CREATE TABLE encomendas (
    loja              INTEGER,
    codorcamento      INTEGER,
    numitem           INTEGER,
    data              TEXT,
    mes               TEXT,
    tipo_operacao     TEXT,
    numeronota        REAL,
    cpf_cnpj          TEXT,
    nome_cliente      TEXT,
    cidade            TEXT,
    uf                TEXT,
    cod_previsao      INTEGER,
    descricao_produto TEXT,
    quantidade        REAL,
    valor             REAL,
    custo             REAL,
    PRIMARY KEY (loja, codorcamento, numitem)
);

-- desempenho geral: nota de cada indicador e peso pelo AHP
CREATE TABLE desempenho_indicadores (
    setor          TEXT,
    indicador      TEXT,
    valor          REAL,
    pior           REAL,                   -- valor que dá nota 0
    meta           REAL,                   -- valor que dá nota 1
    origem         TEXT,                   -- de onde veio a escala pior-melhor
    sentido        INTEGER,                -- 1 = maior é melhor; -1 = menor é melhor
    nota           REAL,                   -- 0 a 1
    peso_setor     REAL,
    peso_interno   REAL,
    peso_global    REAL,
    contribuicao   REAL,                   -- pontos na nota geral (0 a 100)
    mes_referencia TEXT,
    PRIMARY KEY (indicador)
);

CREATE TABLE desempenho_setores (
    setor        TEXT PRIMARY KEY,
    peso         REAL,
    rc           REAL,                     -- consistência da matriz dos indicadores do setor
    nota         REAL,
    contribuicao REAL
);

-- ---------------- vendas resumidas (Visão geral)
CREATE TABLE vendas_mes_loja (
    mes TEXT, loja INTEGER,
    faturamento REAL,                      -- vendas - devoluções
    valor_vendido REAL, devolucoes REAL, custo REAL, receita_conf REAL, custo_conf REAL,
    unidades REAL, faturamento_escola REAL, pedidos INTEGER, itens INTEGER,
    PRIMARY KEY (mes, loja)
);

CREATE TABLE vendas_produto_mes (
    mes TEXT, cod_previsao INTEGER,
    faturamento REAL, unidades REAL, custo REAL, receita_conf REAL, custo_conf REAL, pedidos INTEGER,
    PRIMARY KEY (mes, cod_previsao)
);

CREATE TABLE vendas_vendedor_mes (
    mes TEXT, loja INTEGER, vendedor TEXT,
    valor_vendido REAL, unidades REAL, receita_conf REAL, custo_conf REAL, pedidos INTEGER, itens INTEGER,
    PRIMARY KEY (mes, loja, vendedor)
);

CREATE TABLE vendas_horario (
    mes TEXT, dia_semana INTEGER,          -- 0 = segunda ... 6 = domingo
    hora INTEGER, pedidos INTEGER, valor_vendido REAL,
    PRIMARY KEY (mes, dia_semana, hora)
);

CREATE TABLE vendas_dia (
    data TEXT PRIMARY KEY, faturamento REAL, valor_vendido REAL, pedidos INTEGER, dia_semana INTEGER
);

CREATE TABLE clientes_ano (
    ano TEXT PRIMARY KEY,                  -- 'todos' = desde o início
    clientes INTEGER
);

CREATE INDEX ix_previsoes_mes        ON previsoes(mes);
CREATE INDEX ix_estoque_mes_mes      ON estoque_por_mes(mes);
CREATE INDEX ix_vendas_mensais_mes   ON vendas_mensais(mes);
CREATE INDEX ix_sugestao_status      ON estoque_sugestao(status);
CREATE INDEX ix_sugestao_classe      ON estoque_sugestao(classe_ahp);
CREATE INDEX ix_produtos_categoria   ON produtos(categoria);
CREATE INDEX ix_indicadores_ind      ON indicadores_mensais(indicador);
CREATE INDEX ix_encomendas_data      ON encomendas(data);
CREATE INDEX ix_produto_mes_cod      ON vendas_produto_mes(cod_previsao);
CREATE INDEX ix_vendedor_mes_mes     ON vendas_vendedor_mes(mes);
"""


def _valor_sql(v):
    """Converte para um tipo que o SQLite aceita: NaN/inf viram NULL, numpy vira Python."""
    if v is None or v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, (bool, np.bool_)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, np.integer):
        return int(v)
    return v


def _inserir(con, tabela, df):
    colunas = [c[1] for c in con.execute(f"PRAGMA table_info({tabela})")]
    df = df.copy()
    df.columns = [c.lower() for c in df.columns]
    faltam = [c for c in colunas if c not in df.columns and c != "id"]
    if faltam:
        raise KeyError(f"{tabela}: faltam as colunas {faltam}")
    usar = [c for c in colunas if c in df.columns]
    linhas = [tuple(_valor_sql(v) for v in linha) for linha in df[usar].itertuples(index=False, name=None)]
    con.executemany(f"INSERT INTO {tabela} ({', '.join(usar)}) VALUES ({', '.join('?' * len(usar))})", linhas)
    return len(linhas)


def _bool(s):
    return s.astype(str).str.upper().isin(["TRUE", "1", "T"]).astype(int)


def montar_tabelas(ent, prev, est, ind, encomendas, vendas):
    """Prepara os DataFrames de cada tabela com os nomes das colunas do esquema."""
    pm = ent.produtos
    sug = est["sugestao"]
    from .comum import nome_grupo
    produtos = pd.DataFrame({
        "cod_previsao": pm.COD_PREVISAO, "descricao": pm.DESCRICAO_PRODUTO, "categoria": pm.CATEGORIA,
        "classe_abc": pm.CLASSE_ABC, "classe_ahp": pm.COD_PREVISAO.map(sug.set_index("COD_PREVISAO").CLASSE_AHP),
        "metodo": pm.METODO, "motivo_metodo": pm.MOTIVO_METODO, "grupo": pm.MOTIVO_METODO.map(nome_grupo),
        "ativo": _bool(pm.ATIVO), "descontinuado": _bool(pm.DESCONTINUADO),
        "primeira_venda": pd.to_datetime(pm.PRIMEIRA_VENDA, format="%m/%d/%Y %H:%M:%S", errors="coerce").dt.strftime("%Y-%m-%d"),
        "ultima_venda": pd.to_datetime(pm.ULTIMA_VENDA, format="%m/%d/%Y %H:%M:%S", errors="coerce").dt.strftime("%Y-%m-%d"),
        "tem_demanda_escola": _bool(pm.TEM_DEMANDA_ESCOLA)})

    dm = ent.demanda
    vendas_mensais = dm[dm.MES <= ent.corte].assign(MES=lambda d: d.MES.astype(str))

    erros = ent.erros_teste.rename(columns={"COD": "COD_PREVISAO", "escolhido": "previsto"})

    sugestao = sug.merge(ind["sinal_produto"], on="COD_PREVISAO", how="left")
    return {
        "produtos": produtos,
        "vendas_mensais": vendas_mensais,
        "previsoes": prev,
        "erros_teste": erros,
        "acompanhamento_previsao": ent.acompanhamento.rename(columns={"PREVISAO_MODELO": "PREVISTO_MODELO",
                                                                      "PREVISAO": "PREVISTO"}),
        "ahp_pesos": est["ahp"],
        "estoque_sugestao": sugestao,
        "estoque_por_mes": est["por_mes"],
        "indicadores_cards": ind["cards"],
        "indicadores_mensais": ind["mensais"],
        "encomendas": encomendas,
        "desempenho_indicadores": ind["desempenho"],
        "desempenho_setores": ind["desempenho_setores"],
        **{k: v for k, v in vendas.items() if k != "ultima_venda"},
    }


def parametros(ent, est, ind, vendas):
    c = est["consistencia"]
    ci = ind["desempenho_consistencia"]
    p = [
        ("data_corte", str(ent.corte), "último mês completo com vendas"),
        ("mes_referencia", str(ent.corte + 1), "mês da sugestão de reposição"),
        ("fim_previsao", config.fim_previsao(ent.corte), "último mês previsto"),
        ("tsb_alfa", config.TSB_ALFA, "TSB: suavização do tamanho da venda"),
        ("tsb_beta", config.TSB_BETA, "TSB: suavização da chance de venda"),
        ("xgb", config.XGB, "configuração do XGBoost"),
        ("sarimax", config.SARIMAX, "limites do AutoARIMA"),
        ("ahp_matriz", [[round(x, 4) for x in l] for l in config.AHP_MATRIZ], "matriz de comparação par a par (faturamento, margem, item de lista)"),
        ("ahp_lambda_max", round(c["lambda_max"], 4), "AHP: autovalor máximo"),
        ("ahp_ic", round(c["IC"], 4), "AHP: índice de consistência"),
        ("ahp_rc", round(c["RC"], 4), "AHP: razão de consistência (< 0,10 = consistente)"),
        ("cortes_classe", config.CORTES_CLASSE, "fração dos produtos em A e em A+B"),
        ("nivel_servico", config.NIVEL_SERVICO, "meta de taxa de atendimento por classe"),
        ("k_classe", config.K_CLASSE, "multiplicador do estoque de segurança por classe"),
        ("prazo_meses", config.PRAZO_MESES, "prazo de reposição (15 dias)"),
        ("cobertura_meses", config.COBERTURA_MESES, "cada compra normal cobre 1 mês"),
        ("corrigir_vies", config.CORRIGIR_VIES, "viés do grupo no teste do TCC (substituído pela correção mensal)"),
        ("correcao_grupo", {"meses": config.CORR_MESES_GRUPO, "minimo": config.CORR_MIN_MESES_GRUPO,
                            "limites": config.CORR_LIMITES_GRUPO}, "correção mensal do viés: fator do grupo"),
        ("correcao_produto", {"meses": config.CORR_MESES_PRODUTO, "minimo": config.CORR_MIN_MESES_PRODUTO,
                              "limites": config.CORR_LIMITES_PRODUTO, "suavizacao": config.CORR_SUAVIZACAO},
         "correção mensal do viés: fator do produto, redistribuído dentro do grupo"),
        ("meses_volta", config.MESES_VOLTA, "meses da volta às aulas"),
        ("limite_excesso_meses", config.LIMITE_EXCESSO_MESES, "cobertura acima disso = estoque excessivo"),
        ("ultima_venda", vendas["ultima_venda"], "data da última venda na base"),
        ("ahp_ind_setores", config.AHP_IND_SETORES, "setores do desempenho geral"),
        ("ahp_ind_matriz", [[round(x, 4) for x in l] for l in config.AHP_IND_MATRIZ], "matriz par a par dos setores (desempenho geral)"),
        ("ahp_ind_lambda_max", round(ci["lambda_max"], 4), "desempenho geral: autovalor máximo"),
        ("ahp_ind_rc", round(ci["RC"], 4), "desempenho geral: razão de consistência (< 0,10)"),
        ("ahp_ind_interno", {k: [[round(x, 4) for x in l] for l in m] for k, (_, m) in config.AHP_IND_INTERNO.items()},
         "matrizes par a par dos indicadores dentro de cada setor"),
    ]
    return pd.DataFrame(p, columns=["nome", "valor", "descricao"]).assign(valor=lambda d: d.valor.astype(str))


def gravar_banco(tabelas, params, execucao):
    """Monta o banco numa pasta temporária do computador e só no fim o coloca no lugar do antigo.
    (Montar fora da pasta do projeto também evita problemas do SQLite com pastas sincronizadas.)"""
    config.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    pasta_tmp = Path(tempfile.mkdtemp(prefix="galeria_"))
    novo = pasta_tmp / "galeria.db"

    historico = pd.DataFrame()
    if config.BANCO.exists():
        try:
            copia = pasta_tmp / "antigo.db"
            shutil.copyfile(config.BANCO, copia)
            with sqlite3.connect(copia) as velho:
                historico = pd.read_sql("SELECT * FROM execucoes", velho)
        except Exception as erro:
            log(f"aviso: não deu para ler o histórico de execuções do banco antigo ({erro})")

    con = sqlite3.connect(novo)
    try:
        con.executescript(ESQUEMA)
        contagem = {}
        for nome, df in tabelas.items():
            contagem[nome] = _inserir(con, nome, df)
        _inserir(con, "parametros", params)
        if len(historico):
            _inserir(con, "execucoes", historico)
        _inserir(con, "execucoes", pd.DataFrame([execucao]))
        con.commit()
        problemas = con.execute("PRAGMA foreign_key_check").fetchall()
        if problemas:
            log(f"aviso: {len(problemas)} linhas sem produto correspondente (foreign key)")
    finally:
        con.close()

    tmp = config.BANCO.with_suffix(".tmp.db")
    shutil.copyfile(novo, tmp)                    # copia para a pasta dados/ ...
    os.replace(tmp, config.BANCO)                 # ... e troca o banco antigo pelo novo de uma vez
    shutil.rmtree(pasta_tmp, ignore_errors=True)
    tamanho = config.BANCO.stat().st_size / 1e6
    log("banco gravado: " + ", ".join(f"{k} {v:,}" for k, v in contagem.items()) + f" | {tamanho:.1f} MB")
    return contagem
