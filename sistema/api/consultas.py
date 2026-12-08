"""
Consultas ao banco, uma função por pedaço de tela.

Ficam separadas das rotas (main.py) de propósito: aqui é só SQL e Python puro, dá para testar
sem servidor nenhum (ex.: consultas.visao_geral(con)). As rotas só chamam estas funções.

Segurança: valores digitados pelo usuário entram SEMPRE como parâmetro "?" (nunca colados no SQL),
e a coluna de ordenação só pode ser uma das listadas em ORDENACAO_*. Isso evita "SQL injection".
"""
from .conexao import linhas, uma


# ------------------------------------------------------------------ utilidades
def _filtros(condicoes):
    """Recebe pares (trecho SQL com ?, valor) e monta o WHERE só com os filtros preenchidos."""
    usados = [(sql, v) for sql, v in condicoes if v not in (None, "")]
    if not usados:
        return "", []
    where = " WHERE " + " AND ".join(sql for sql, _ in usados)
    params = []
    for sql, v in usados:
        params += [v] * sql.count("?")
    return where, params


def _ordem(ordenar, permitidas, padrao):
    """'-valor' = decrescente. Só aceita colunas da lista (o resto cai no padrão)."""
    desc = ordenar.startswith("-") if ordenar else False
    col = (ordenar or "").lstrip("-")
    if col not in permitidas:
        return f" ORDER BY {padrao}"
    return f" ORDER BY {col} {'DESC' if desc else 'ASC'} NULLS LAST"


def _paginar(limite, pagina):
    limite = max(1, min(int(limite), 5000))
    pagina = max(1, int(pagina))
    return f" LIMIT {limite} OFFSET {(pagina - 1) * limite}", limite, pagina


# ------------------------------------------------------------------ status e filtros
def status(con):
    ultima = uma(con, "SELECT * FROM execucoes ORDER BY id DESC LIMIT 1")
    return {"ultima_execucao": ultima,
            "volta_aulas": uma(con, "SELECT volta_inicio, volta_fim FROM estoque_sugestao LIMIT 1")}


def filtros(con):
    """Listas para os menus de filtro do front-end."""
    return {
        "categorias": [r["categoria"] for r in linhas(con, "SELECT DISTINCT categoria FROM produtos "
                                                            "WHERE categoria IS NOT NULL ORDER BY categoria")],
        "status": [r["status"] for r in linhas(con, "SELECT DISTINCT status FROM estoque_sugestao ORDER BY status")],
        "classes": ["A", "B", "C"],
        "metodos": [r["metodo"] for r in linhas(con, "SELECT DISTINCT metodo FROM produtos ORDER BY metodo")],
        "meses_previstos": [r["mes"] for r in linhas(con, "SELECT DISTINCT mes FROM previsoes ORDER BY mes")],
    }


# ------------------------------------------------------------------ visão geral
def visao_geral(con):
    cards = linhas(con, "SELECT * FROM indicadores_cards ORDER BY ordem")
    return {"principal": cards[0] if cards else None, "cards": cards[1:]}


def indicadores_nomes(con):
    return [r["indicador"] for r in linhas(con, "SELECT DISTINCT indicador FROM indicadores_mensais ORDER BY indicador")]


def indicador_serie(con, nome, desde=None):
    where, p = _filtros([("indicador = ?", nome), ("mes >= ?", desde)])
    return linhas(con, f"SELECT mes, valor FROM indicadores_mensais{where} ORDER BY mes", p)


# ------------------------------------------------------------------ compras
ORDENACAO_COMPRAS = {"cod_previsao", "descricao_produto", "categoria", "classe_ahp", "nota_ahp", "status",
                     "precisa_ter", "estoque_banco", "falta_comprar", "valor_falta", "cobertura_meses",
                     "valor_excesso", "volta_precisa_ter", "volta_falta_comprar", "valor_volta",
                     "previsao_mes_ref", "faturamento_12m", "margem"}

_COLS_COMPRAS = """cod_previsao, descricao_produto, categoria, grupo, classe_ahp, nota_ahp, metodo_estoque,
    previsao_mes_ref, estoque_seguranca, ponto_pedido, precisa_ter, estoque_banco, falta_comprar, status,
    alerta_estoque, venda_mensal_prevista, cobertura_meses, unidades_excesso, valor_excesso,
    volta_previsao, volta_es, volta_precisa_ter, volta_falta_comprar, custo_unit,
    falta_comprar * custo_unit AS valor_falta, volta_falta_comprar * custo_unit AS valor_volta,
    faturamento_12m, margem, sinal_rastreamento"""


def _filtros_compras(status=None, classe=None, categoria=None, busca=None, so_falta_volta=False):
    termo = f"%{busca.strip()}%" if busca else None
    cod = int(busca) if busca and busca.strip().isdigit() else None
    cond = [("status = ?", status), ("classe_ahp = ?", classe), ("categoria = ?", categoria)]
    if termo and cod is None:
        cond.append(("descricao_produto LIKE ?", termo))
    if so_falta_volta:
        cond.append(("volta_falta_comprar > ?", 0))
    where, p = _filtros(cond)
    if cod is not None:                       # número digitado: procura no código OU na descrição
        where = (where + " AND " if where else " WHERE ") + "(cod_previsao = ? OR descricao_produto LIKE ?)"
        p += [cod, termo]
    return where, p


def compras_lista(con, status=None, classe=None, categoria=None, busca=None, ordenar="-valor_falta",
                  limite=100, pagina=1, volta=False):
    where, p = _filtros_compras(status, classe, categoria, busca, so_falta_volta=volta)
    padrao = "valor_volta DESC NULLS LAST" if volta else "status = 'comprar' DESC, valor_falta DESC NULLS LAST"
    ordem = _ordem(ordenar, ORDENACAO_COMPRAS, padrao)
    pag, limite, pagina = _paginar(limite, pagina)
    total = con.execute(f"SELECT COUNT(*) FROM estoque_sugestao{where}", p).fetchone()[0]
    itens = linhas(con, f"SELECT {_COLS_COMPRAS} FROM estoque_sugestao{where}{ordem}{pag}", p)
    return {"total": total, "pagina": pagina, "limite": limite, "itens": itens}


def compras_resumo(con, categoria=None):
    where, p = _filtros([("categoria = ?", categoria)])
    por_status = linhas(con, f"""SELECT status, COUNT(*) AS produtos,
            SUM(falta_comprar) AS unidades_falta, SUM(falta_comprar * custo_unit) AS valor_falta,
            SUM(valor_excesso) AS valor_excesso
        FROM estoque_sugestao{where} GROUP BY status ORDER BY produtos DESC""", p)
    volta = linhas(con, f"""SELECT classe_ahp, COUNT(*) AS produtos, SUM(volta_precisa_ter) AS precisa_ter,
            SUM(volta_falta_comprar) AS unidades_falta, SUM(volta_falta_comprar * custo_unit) AS valor_falta
        FROM estoque_sugestao{where} GROUP BY classe_ahp ORDER BY classe_ahp""", p)
    geral = uma(con, f"""SELECT COUNT(*) AS produtos,
            SUM(MAX(estoque_banco, 0) * custo_unit) AS valor_estoque,
            SUM(valor_excesso) AS capital_parado,
            SUM(CASE WHEN custo_unit IS NULL THEN 1 ELSE 0 END) AS sem_custo,
            MAX(mes_referencia) AS mes_referencia, MAX(volta_inicio) AS volta_inicio, MAX(volta_fim) AS volta_fim
        FROM estoque_sugestao{where}""", p)
    return {"geral": geral, "reposicao": por_status, "volta_aulas": volta}


def compras_por_mes(con, mes, classe=None, categoria=None, busca=None, limite=100, pagina=1, so_compra=True):
    """Plano de compras de um mês: quanto comprar, supondo que a loja siga a sugestão nos meses anteriores.
    O 1º mês é a reposição de hoje; os seguintes descontam a venda prevista até lá."""
    where, p = _filtros([("m.mes = ?", mes), ("m.classe_ahp = ?", classe), ("s.categoria = ?", categoria),
                         ("s.descricao_produto LIKE ?", f"%{busca}%" if busca else None),
                         ("m.compra_prevista > ?", 0.0001 if so_compra else None)])
    pag, limite, pagina = _paginar(limite, pagina)
    base = f"FROM estoque_por_mes m JOIN estoque_sugestao s USING (cod_previsao){where}"
    tot = uma(con, f"SELECT COUNT(*) AS n, SUM(m.compra_prevista * s.custo_unit) AS valor, SUM(m.compra_prevista) AS unidades {base}", p)
    itens = linhas(con, f"""SELECT m.cod_previsao, s.descricao_produto, s.categoria, m.classe_ahp, m.metodo_estoque, s.status,
            m.previsao_ajustada, m.estoque_seguranca, m.ponto_pedido, m.quanto_ter, s.estoque_banco,
            m.estoque_inicio_previsto, m.compra_prevista, s.custo_unit, m.compra_prevista * s.custo_unit AS valor_compra
        {base} ORDER BY valor_compra DESC NULLS LAST, m.quanto_ter DESC {pag}""", p)
    return {"mes": mes, "total": tot["n"], "valor": tot["valor"], "unidades": tot["unidades"],
            "pagina": pagina, "limite": limite, "itens": itens}


def compras_plano_meses(con, classe=None, categoria=None):
    """Total a comprar em cada mês previsto (para o gráfico e o menu de meses)."""
    where, p = _filtros([("m.classe_ahp = ?", classe), ("s.categoria = ?", categoria)])
    return linhas(con, f"""SELECT m.mes, SUM(m.compra_prevista * s.custo_unit) AS valor,
                                  SUM(CASE WHEN m.compra_prevista > 0.0001 THEN 1 ELSE 0 END) AS produtos,
                                  SUM(m.previsao_ajustada) AS venda_prevista
                           FROM estoque_por_mes m JOIN estoque_sugestao s USING (cod_previsao){where}
                           GROUP BY m.mes ORDER BY m.mes""", p)


# ------------------------------------------------------------------ produtos
ORDENACAO_PRODUTOS = {"cod_previsao", "descricao", "categoria", "classe_abc", "classe_ahp", "metodo", "ultima_venda"}


def produtos_busca(con, busca=None, categoria=None, metodo=None, classe=None, ordenar="descricao", limite=50, pagina=1,
                   alarme=False):
    cond = [("categoria = ?", categoria), ("metodo = ?", metodo), ("classe_ahp = ?", classe),
            ("cod_previsao IN (SELECT cod_previsao FROM estoque_sugestao WHERE ABS(sinal_rastreamento) > ?)", 4 if alarme else None)]
    if busca and busca.strip().isdigit():
        cond.append(("cod_previsao = ?", int(busca)))
    elif busca:
        cond.append(("descricao LIKE ?", f"%{busca.strip()}%"))
    where, p = _filtros(cond)
    pag, limite, pagina = _paginar(limite, pagina)
    total = con.execute(f"SELECT COUNT(*) FROM produtos{where}", p).fetchone()[0]
    itens = linhas(con, f"""SELECT cod_previsao, descricao, categoria, classe_abc, classe_ahp, metodo, grupo,
                                   ativo, ultima_venda,
                                   (SELECT e.sinal_rastreamento FROM estoque_sugestao e
                                     WHERE e.cod_previsao = produtos.cod_previsao) AS sinal_rastreamento
                            FROM produtos{where}
                            {_ordem(ordenar, ORDENACAO_PRODUTOS, 'descricao')}{pag}""", p)
    return {"total": total, "pagina": pagina, "limite": limite, "itens": itens}


def produto_ficha(con, cod, desde="2023-01"):
    """Tudo de um produto: cadastro, sugestão de compra, histórico, previsão e acerto no teste."""
    produto = uma(con, "SELECT * FROM produtos WHERE cod_previsao = ?", (cod,))
    if produto is None:
        return None
    return {
        "produto": produto,
        "estoque": uma(con, "SELECT * FROM estoque_sugestao WHERE cod_previsao = ?", (cod,)),
        "historico": linhas(con, """SELECT mes, demanda_varejo, demanda_escola, valor_liq FROM vendas_mensais
                                    WHERE cod_previsao = ? AND mes >= ? ORDER BY mes""", (cod, desde)),
        "previsao": linhas(con, """SELECT p.mes, p.h, p.previsao, p.previsao_modelo, p.fator_grupo, p.fator_produto,
                                          p.xgb, p.sarimax, p.ingenuo, p.trio,
                                          e.previsao_ajustada, e.estoque_seguranca, e.ponto_pedido, e.quanto_ter
                                   FROM previsoes p LEFT JOIN estoque_por_mes e USING (cod_previsao, mes)
                                   WHERE p.cod_previsao = ? ORDER BY p.mes""", (cod,)),
        "preco": uma(con, f"""{_CTE_PRECO} SELECT preco, unidades_12m FROM preco WHERE cod_previsao = ?""",
                     (_inicio_12m(con), cod)),
        "teste": linhas(con, "SELECT mes, real, previsto FROM erros_teste WHERE cod_previsao = ? ORDER BY mes", (cod,)),
        "acompanhamento": linhas(con, """SELECT mes, real, previsto, previsto_modelo FROM acompanhamento_previsao
                                         WHERE cod_previsao = ? ORDER BY mes""", (cod,)),
        "acerto_uso": uma(con, """SELECT SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0) AS wape_mensal,
                                         SUM(previsto - real) / NULLIF(SUM(real), 0) AS vies,
                                         SUM(real) AS real_total, COUNT(*) AS meses
                                  FROM acompanhamento_previsao WHERE cod_previsao = ? AND mes >= ?""",
                          (cod, _inicio_12m(con))),
        "acerto_teste": uma(con, """SELECT SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0) AS wape_mensal,
                                           SUM(previsto - real) / NULLIF(SUM(real), 0) AS vies,
                                           SUM(real) AS real_total, SUM(previsto) AS previsto_total
                                    FROM erros_teste WHERE cod_previsao = ?""", (cod,)),
    }


# ------------------------------------------------------------------ previsão
def previsao_total(con, categoria=None, desde="2023-01"):
    """Histórico e previsão somados por mês (só os produtos com previsão), separados por método."""
    where, p = _filtros([("s.categoria = ?", categoria)])
    hist = linhas(con, f"""SELECT v.mes, SUM(v.demanda_varejo) AS real, SUM(v.valor_liq) AS faturamento FROM vendas_mensais v
                           JOIN estoque_sugestao s USING (cod_previsao){where}
                           {'AND' if where else 'WHERE'} v.mes >= ? GROUP BY v.mes ORDER BY v.mes""", p + [desde])
    prev = linhas(con, f"""{_CTE_PRECO}
                           SELECT pr.mes, SUM(pr.previsao) AS previsao,
                                  SUM(CASE WHEN pr.metodo = 'TSB' THEN pr.previsao ELSE 0 END) AS previsao_tsb,
                                  SUM(CASE WHEN pr.metodo <> 'TSB' THEN pr.previsao ELSE 0 END) AS previsao_trio,
                                  SUM(pr.previsao * COALESCE(pc.preco, 0)) AS faturamento_previsto
                           FROM previsoes pr JOIN estoque_sugestao s USING (cod_previsao)
                           LEFT JOIN preco pc USING (cod_previsao){where}
                           GROUP BY pr.mes ORDER BY pr.mes""", [_inicio_12m(con)] + p)
    return {"historico": hist, "previsao": prev}


def previsao_categorias(con, meses=12):
    """Total previsto por categoria nos próximos N meses, ao lado do real dos últimos 12."""
    return linhas(con, """
        WITH prox AS (SELECT DISTINCT mes FROM previsoes ORDER BY mes LIMIT ?),
             ult  AS (SELECT DISTINCT mes FROM vendas_mensais ORDER BY mes DESC LIMIT 12),
             p AS (SELECT s.categoria, SUM(pr.previsao) AS previsto
                   FROM previsoes pr JOIN estoque_sugestao s USING (cod_previsao)
                   WHERE pr.mes IN (SELECT mes FROM prox) GROUP BY s.categoria),
             r AS (SELECT s.categoria, SUM(v.demanda_varejo) AS real_12m
                   FROM vendas_mensais v JOIN estoque_sugestao s USING (cod_previsao)
                   WHERE v.mes IN (SELECT mes FROM ult) GROUP BY s.categoria),
             n AS (SELECT categoria, COUNT(*) AS produtos FROM estoque_sugestao GROUP BY categoria)
        SELECT n.categoria, p.previsto, r.real_12m, n.produtos
        FROM n LEFT JOIN p USING (categoria) LEFT JOIN r USING (categoria)
        ORDER BY p.previsto DESC""", (meses,))


def _inicio_12m(con):
    """Primeiro mês da janela de 12 meses que termina no corte (aaaa-mm)."""
    corte = uma(con, "SELECT valor FROM parametros WHERE nome = 'data_corte'")["valor"]
    a, m = map(int, corte.split("-"))
    n = a * 12 + m - 1 - 11
    return f"{n // 12}-{n % 12 + 1:02d}"


def previsao_acerto(con, fonte="uso"):
    """Erro e viés por grupo, por classe e no total.
    fonte="uso": a previsão em uso (1 mês à frente, refeita todo mês, com a correção do viés), últimos 12 meses;
    fonte="teste": o teste do TCC (uma previsão só, feita em dez/2024, jan/2025 a ago/2026)."""
    if fonte == "uso":
        inicio = _inicio_12m(con)
        base = f"(SELECT cod_previsao, mes, real, previsto, grupo FROM acompanhamento_previsao WHERE mes >= '{inicio}')"
    else:
        inicio, base = None, "erros_teste"
    sql = """SELECT {grupo} AS grupo, COUNT(DISTINCT cod_previsao) AS produtos,
                    SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0) AS wape_mensal,
                    SUM(previsto - real) / NULLIF(SUM(real), 0) AS vies
             FROM {base} {agrupar}"""
    grupos = linhas(con, sql.format(grupo="grupo", base=base, agrupar="GROUP BY grupo ORDER BY produtos DESC"))
    total = uma(con, sql.format(grupo="'total'", base=base, agrupar=""))
    tri = linhas(con, f"""
        WITH t AS (SELECT cod_previsao, grupo,
                          substr(mes, 1, 4) || '-T' || ((CAST(substr(mes, 6, 2) AS INTEGER) + 2) / 3) AS tri,
                          SUM(real) AS real, SUM(previsto) AS previsto
                   FROM {base} GROUP BY cod_previsao, grupo, tri)
        SELECT grupo, SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0) AS wape_trimestral FROM t GROUP BY grupo
        UNION ALL
        SELECT 'total', SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0)
        FROM (SELECT cod_previsao, tri, SUM(real) AS real, SUM(previsto) AS previsto FROM t GROUP BY 1, 2)""")
    wtri = {r["grupo"]: r["wape_trimestral"] for r in tri}
    for g in grupos + [total]:
        g["wape_trimestral"] = wtri.get(g["grupo"])
    if fonte == "uso":      # gráfico: todo o histórico, com e sem a correção
        loja = linhas(con, """SELECT mes, SUM(real) AS real, SUM(previsto) AS previsto, SUM(previsto_modelo) AS previsto_modelo
                              FROM acompanhamento_previsao GROUP BY mes ORDER BY mes""")
    else:
        loja = linhas(con, "SELECT mes, SUM(real) AS real, SUM(previsto) AS previsto FROM erros_teste GROUP BY mes ORDER BY mes")
    for m in loja:
        m["erro_pct"] = (m["previsto"] - m["real"]) / m["real"] if m["real"] else None
        if m.get("previsto_modelo") is not None:
            m["erro_pct_modelo"] = (m["previsto_modelo"] - m["real"]) / m["real"] if m["real"] else None
    classes = linhas(con, f"""
        WITH t AS (SELECT e.cod_previsao, COALESCE(s.classe_ahp, '—') AS classe,
                          substr(e.mes, 1, 4) || '-T' || ((CAST(substr(e.mes, 6, 2) AS INTEGER) + 2) / 3) AS tri,
                          SUM(e.real) AS real, SUM(e.previsto) AS previsto
                   FROM {base} e LEFT JOIN estoque_sugestao s USING (cod_previsao) GROUP BY 1, 2, 3)
        SELECT classe, COUNT(DISTINCT cod_previsao) AS produtos,
               SUM(ABS(previsto - real)) / NULLIF(SUM(real), 0) AS wape_trimestral,
               SUM(previsto - real) / NULLIF(SUM(real), 0) AS vies
        FROM t GROUP BY classe ORDER BY classe""")
    return {"fonte": fonte, "inicio": inicio, "grupos": grupos, "total": total, "loja_mensal": loja, "classes": classes}


def previsao_modelos(con):
    """Regulares: soma mês a mês de cada parte do trio, da média e da previsão final (depois da reconciliação)."""
    return linhas(con, """SELECT mes, SUM(xgb) AS xgb, SUM(sarimax) AS sarimax, SUM(ingenuo) AS ingenuo,
                                 SUM(trio) AS trio, SUM(previsao) AS previsao, COUNT(*) AS produtos
                          FROM previsoes WHERE metodo = 'XGB+SARIMAX+INGENUO' GROUP BY mes ORDER BY mes""")


def previsao_comparacao(con, categoria=None):
    """Próximos 12 meses previstos × os mesmos meses do ano anterior (real), e um resumo."""
    where, p = _filtros([("s.categoria = ?", categoria)])
    meses = [r["mes"] for r in linhas(con, "SELECT DISTINCT mes FROM previsoes ORDER BY mes LIMIT 12")]
    ant = lambda m: f"{int(m[:4]) - 1}{m[4:]}"
    prev = {r["mes"]: r["v"] for r in linhas(con, f"""SELECT pr.mes, SUM(pr.previsao) AS v FROM previsoes pr
               JOIN estoque_sugestao s USING (cod_previsao){where} GROUP BY pr.mes""", p)}
    real = {r["mes"]: r["v"] for r in linhas(con, f"""SELECT v.mes, SUM(v.demanda_varejo) AS v FROM vendas_mensais v
               JOIN estoque_sugestao s USING (cod_previsao){where} GROUP BY v.mes""", p)}
    linhas_ = [{"mes": m, "previsto": prev.get(m), "ano_anterior": real.get(ant(m))} for m in meses]
    tot_p = sum(l["previsto"] or 0 for l in linhas_)
    tot_r = sum(l["ano_anterior"] or 0 for l in linhas_)
    pico = max(linhas_, key=lambda l: l["previsto"] or 0)
    volta = sum(prev.get(m, 0) for m in prev if m[5:] in ("12", "01", "02") and m >= meses[0] and m <= meses[-1])
    return {"meses": linhas_, "total_previsto": tot_p, "total_ano_anterior": tot_r,
            "variacao": (tot_p / tot_r - 1) if tot_r else None, "pico": pico, "volta_aulas": volta}


# ------------------------------------------------------------------ encomendas
def encomendas_pedidos(con, ano=None):
    where, p = _filtros([("substr(data, 1, 4) = ?", str(ano) if ano else None)])
    return linhas(con, f"""SELECT loja, codorcamento, MIN(data) AS data, nome_cliente, cidade, uf, numeronota,
                                  COUNT(*) AS itens, SUM(quantidade) AS unidades, SUM(valor) AS valor,
                                  SUM(valor - custo) AS margem
                           FROM encomendas{where}
                           GROUP BY loja, codorcamento ORDER BY data DESC""", p)


def encomendas_itens(con, loja, codorcamento):
    return linhas(con, """SELECT numitem, cod_previsao, descricao_produto, quantidade, valor, custo, tipo_operacao
                          FROM encomendas WHERE loja = ? AND codorcamento = ? ORDER BY numitem""", (loja, codorcamento))


def encomendas_resumo(con):
    anos = linhas(con, """SELECT substr(data, 1, 4) AS ano, COUNT(DISTINCT loja || '-' || codorcamento) AS pedidos,
                                 SUM(quantidade) AS unidades, SUM(valor) AS valor
                          FROM encomendas GROUP BY ano ORDER BY ano""")
    meses = linhas(con, """SELECT CAST(substr(mes, 6, 2) AS INTEGER) AS mes_do_ano,
                                  COUNT(DISTINCT loja || '-' || codorcamento) AS pedidos, SUM(valor) AS valor
                           FROM encomendas GROUP BY mes_do_ano ORDER BY mes_do_ano""")
    produtos = linhas(con, """SELECT cod_previsao, descricao_produto, SUM(quantidade) AS unidades, SUM(valor) AS valor,
                                     COUNT(DISTINCT loja || '-' || codorcamento) AS pedidos
                              FROM encomendas GROUP BY cod_previsao ORDER BY valor DESC LIMIT 15""")
    return {"por_ano": anos, "por_mes_do_ano": meses, "mais_pedidos": produtos}


# ------------------------------------------------------------------ configurações
def configuracoes(con):
    return {"parametros": linhas(con, "SELECT * FROM parametros"),
            "ahp_pesos": linhas(con, "SELECT * FROM ahp_pesos"),
            "execucoes": linhas(con, "SELECT * FROM execucoes ORDER BY id DESC LIMIT 20")}


# ------------------------------------------------------------------ ajustes de 05/12/2026 (faturamento previsto)
# Preço médio de venda de cada produto = faturamento líquido ÷ unidades vendidas (balcão + colégio) nos últimos
# 12 meses; sem venda nos 12 meses, usa todo o histórico. Faturamento previsto = previsão (un.) × esse preço.
# O único parâmetro "?" é o 1º mês da janela de 12 meses (_inicio_12m).
_CTE_PRECO = """
    WITH p12 AS (SELECT cod_previsao, SUM(valor_liq) AS valor, SUM(demanda_varejo + demanda_escola) AS un
                 FROM vendas_mensais WHERE mes >= ? GROUP BY cod_previsao),
         pall AS (SELECT cod_previsao, SUM(valor_liq) AS valor, SUM(demanda_varejo + demanda_escola) AS un
                  FROM vendas_mensais GROUP BY cod_previsao),
         preco AS (SELECT pall.cod_previsao,
                          COALESCE(CASE WHEN p12.un > 0 AND p12.valor > 0 THEN p12.valor / p12.un END,
                                   CASE WHEN pall.un > 0 AND pall.valor > 0 THEN pall.valor / pall.un END) AS preco,
                          COALESCE(p12.un, 0) AS unidades_12m
                   FROM pall LEFT JOIN p12 USING (cod_previsao))"""

ORDENACAO_PREV_MES = {"descricao_produto", "classe_ahp", "previsao", "estoque_inicio", "faturamento_previsto", "compra"}


def previsao_mes(con, mes, classe=None, categoria=None, busca=None, ordenar="-previsao", limite=50, pagina=1):
    """O que se espera vender num mês: todos os produtos com venda prevista, com o estoque esperado no início do mês
    e quanto falta comprar (0 = o estoque já cobre). Diferente de Compras do mês, que lista só o que precisa comprar."""
    where, p = _filtros([("m.mes = ?", mes), ("m.classe_ahp = ?", classe), ("s.categoria = ?", categoria),
                         ("s.descricao_produto LIKE ?", f"%{busca}%" if busca else None),
                         ("m.previsao_ajustada > ?", 0.0001)])
    primeiro = uma(con, "SELECT MIN(mes) AS m FROM estoque_por_mes")["m"]
    sel = f"""{_CTE_PRECO},
        base AS (SELECT m.cod_previsao, s.descricao_produto, s.categoria, m.classe_ahp, s.status,
                        m.previsao_ajustada AS previsao,
                        CASE WHEN m.mes = '{primeiro}' THEN s.estoque_banco ELSE m.estoque_inicio_previsto END AS estoque_inicio,
                        m.quanto_ter, m.compra_prevista AS compra, pc.preco,
                        m.previsao_ajustada * pc.preco AS faturamento_previsto
                 FROM estoque_por_mes m JOIN estoque_sugestao s USING (cod_previsao)
                 LEFT JOIN preco pc USING (cod_previsao){where})"""
    args = [_inicio_12m(con)] + p
    tot = uma(con, f"""{sel} SELECT COUNT(*) AS n, SUM(previsao) AS unidades, SUM(faturamento_previsto) AS faturamento,
                              SUM(CASE WHEN compra > 0.0001 THEN 1 ELSE 0 END) AS a_comprar,
                              SUM(CASE WHEN status = 'conferir inventário' THEN 1 ELSE 0 END) AS conferir,
                              SUM(CASE WHEN compra > 0.0001 OR status = 'conferir inventário' THEN 0 ELSE 1 END) AS em_estoque
                       FROM base""", args)
    pag, limite, pagina = _paginar(limite, pagina)
    ordem = _ordem(ordenar, ORDENACAO_PREV_MES, "previsao DESC")
    itens = linhas(con, f"{sel} SELECT * FROM base{ordem}{pag}", args)
    return {"mes": mes, "primeiro": primeiro, "total": tot["n"], "unidades": tot["unidades"],
            "faturamento": tot["faturamento"], "a_comprar": tot["a_comprar"], "em_estoque": tot["em_estoque"],
            "conferir": tot["conferir"],
            "pagina": pagina, "limite": limite, "itens": itens}
