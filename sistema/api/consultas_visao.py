"""
Consultas do Início (o que precisa de atenção), da Visão geral (vendas) e do Desempenho geral (AHP).

Filtros de período usados na Visão geral:
    ano      = "todos" ou um ano (ex.: "2025")
    periodo  = "todos"  -> o ano inteiro
               "volta"  -> volta às aulas: dez do ano anterior + jan e fev do ano escolhido
               "resto"  -> mar a nov
"""
from datetime import date

from .conexao import linhas, uma

MESES_VOLTA = ("12", "01", "02")


def _periodo(ano=None, periodo="todos", coluna="mes"):
    """Condição SQL (com ?) para os meses do período. A coluna tem o formato 'aaaa-mm'."""
    cond, p = [], []
    mm = f"substr({coluna}, 6, 2)"
    if periodo == "volta":
        if ano and ano != "todos":
            a = int(ano)
            cond.append(f"{coluna} IN (?, ?, ?)")
            p += [f"{a - 1}-12", f"{a}-01", f"{a}-02"]
        else:
            cond.append(f"{mm} IN ('12', '01', '02')")
    else:
        if ano and ano != "todos":
            cond.append(f"substr({coluna}, 1, 4) = ?")
            p.append(str(ano))
        if periodo == "resto":
            cond.append(f"{mm} NOT IN ('12', '01', '02')")
    return (" AND ".join(cond) or "1 = 1"), p


def _margem(r):
    return 1 - r["custo_conf"] / r["receita_conf"] if r.get("receita_conf") else None


def _param(con, nome):
    r = uma(con, "SELECT valor FROM parametros WHERE nome = ?", (nome,))
    return r["valor"] if r else None


# ================================================================== visão geral · faturamento
def anos(con):
    ultima = _param(con, "ultima_venda")
    lista = linhas(con, """SELECT substr(mes, 1, 4) AS ano, COUNT(DISTINCT mes) AS meses, MIN(mes) AS de, MAX(mes) AS ate
                           FROM vendas_mes_loja GROUP BY ano ORDER BY ano""")
    for a in lista:
        a["parcial"] = a["meses"] < 12 or (ultima and a["ate"] == ultima[:7] and not ultima.endswith(("-30", "-31")))
    return {"anos": lista, "ultima_venda": ultima}


def _acumulado(con, ano, ultima):
    """Acumulado do ano até o último dia com venda × o mesmo período do ano anterior (dia a dia)."""
    a = int(ano)
    fim = ultima if ultima[:4] == str(a) else f"{a}-12-31"
    atual = uma(con, "SELECT SUM(faturamento) AS v FROM vendas_dia WHERE data BETWEEN ? AND ?", (f"{a}-01-01", fim))["v"]
    antes = uma(con, "SELECT SUM(faturamento) AS v FROM vendas_dia WHERE data BETWEEN ? AND ?",
                (f"{a - 1}-01-01", f"{a - 1}{fim[4:]}"))["v"]
    return {"ano": a, "ate": fim, "valor": atual, "anterior": antes,
            "variacao": (atual / antes - 1) if antes else None}


def faturamento(con, ano="todos"):
    """Blocos, gráfico e tabela do faturamento: por ano (todos) ou por mês (um ano)."""
    info = anos(con)
    ultima = info["ultima_venda"]
    todos = not ano or ano == "todos"
    soma = """SUM(faturamento) AS faturamento, SUM(valor_vendido) AS valor_vendido, SUM(devolucoes) AS devolucoes,
              SUM(CASE WHEN loja = 1 THEN faturamento ELSE 0 END) AS loja1,
              SUM(CASE WHEN loja = 2 THEN faturamento ELSE 0 END) AS loja2,
              SUM(faturamento_escola) AS escola, SUM(receita_conf) AS receita_conf, SUM(custo_conf) AS custo_conf,
              SUM(pedidos) AS pedidos, SUM(itens) AS itens, SUM(unidades) AS unidades"""
    if todos:
        serie = linhas(con, f"SELECT substr(mes, 1, 4) AS chave, {soma} FROM vendas_mes_loja GROUP BY chave ORDER BY chave")
        parciais = {a["ano"] for a in info["anos"] if a["parcial"]}
        for i, r in enumerate(serie):
            r["parcial"] = r["chave"] in parciais
            ant = serie[i - 1] if i else None
            r["variacao"] = (r["faturamento"] / ant["faturamento"] - 1) if ant and not r["parcial"] and not ant["parcial"] else None
        total = uma(con, f"SELECT {soma} FROM vendas_mes_loja")
        anterior_serie = None
        ano_acum = ultima[:4]
    else:
        serie = linhas(con, f"""SELECT mes AS chave, {soma} FROM vendas_mes_loja WHERE substr(mes, 1, 4) = ?
                                GROUP BY mes ORDER BY mes""", (str(ano),))
        anterior = {r["chave"][5:]: r for r in linhas(con, f"""SELECT mes AS chave, {soma} FROM vendas_mes_loja
                         WHERE substr(mes, 1, 4) = ? GROUP BY mes""", (str(int(ano) - 1),))}
        for r in serie:
            a = anterior.get(r["chave"][5:])
            r["anterior"] = a["faturamento"] if a else None
            r["parcial"] = r["chave"] == ultima[:7] and not ultima.endswith(("-30", "-31"))
            r["variacao"] = (r["faturamento"] / a["faturamento"] - 1) if a and a["faturamento"] and not r["parcial"] else None
        anterior_serie = [anterior.get(f"{m:02d}", {}).get("faturamento") for m in range(1, 13)]
        total = uma(con, f"SELECT {soma} FROM vendas_mes_loja WHERE substr(mes, 1, 4) = ?", (str(ano),))
        ano_acum = str(ano)
    for r in serie + [total]:
        r["margem"] = _margem(r)
        r["ticket"] = r["valor_vendido"] / r["pedidos"] if r.get("pedidos") else None
    cli = uma(con, "SELECT clientes FROM clientes_ano WHERE ano = ?", ("todos" if todos else str(ano),))
    melhor = max(serie, key=lambda r: r["faturamento"] or 0) if serie else None
    return {"ano": "todos" if todos else str(ano), "ultima_venda": ultima, "total": total,
            "clientes": cli["clientes"] if cli else None, "acumulado": _acumulado(con, ano_acum, ultima),
            "melhor": melhor and {"chave": melhor["chave"], "faturamento": melhor["faturamento"]},
            "serie": serie, "anterior_por_mes": anterior_serie}


# ================================================================== visão geral · produtos, categorias, vendedores
METRICAS = {"faturamento": "faturamento", "unidades": "unidades", "margem_valor": "margem_valor",
            "margem_pct": "margem_pct", "pedidos": "pedidos"}


def _ranking(con, chave_sql, juncao, grupo, ano, periodo, metrica, n, extra_where="", extra_p=()):
    cond, p = _periodo(ano, periodo, "v.mes")
    ordem = METRICAS.get(metrica, "faturamento")
    minimo = " HAVING SUM(v.faturamento) >= 300" if ordem == "margem_pct" else ""   # margem % só com venda relevante
    total = uma(con, f"SELECT SUM(v.faturamento) AS f FROM vendas_produto_mes v WHERE {cond}", p)["f"] or 0
    itens = linhas(con, f"""
        SELECT {chave_sql}, SUM(v.faturamento) AS faturamento, SUM(v.unidades) AS unidades, SUM(v.pedidos) AS pedidos,
               SUM(v.receita_conf) - SUM(v.custo_conf) AS margem_valor,
               CASE WHEN SUM(v.receita_conf) > 0 THEN 1 - SUM(v.custo_conf) / SUM(v.receita_conf) END AS margem_pct
        FROM vendas_produto_mes v {juncao}
        WHERE {cond}{extra_where}
        GROUP BY {grupo}{minimo}
        ORDER BY {ordem} DESC NULLS LAST LIMIT ?""", p + list(extra_p) + [int(n)])
    for r in itens:
        r["participacao"] = r["faturamento"] / total if total else None
    return {"total_faturamento": total, "itens": itens}


def produtos_ranking(con, ano="todos", periodo="todos", metrica="faturamento", n=10, categoria=None, series=5):
    """Ranking de produtos. Os primeiros `series` vêm com a venda mês a mês (para os cartões de destaque):
    o período escolhido, ou os últimos 36 meses quando o ano é "todos"."""
    extra, ep = (" AND p.categoria = ?", (categoria,)) if categoria else ("", ())
    r = _ranking(con, "v.cod_previsao, p.descricao, p.categoria, p.classe_ahp",
                 "JOIN produtos p USING (cod_previsao)", "v.cod_previsao", ano, periodo, metrica, n, extra, ep)
    cond, p = _periodo(ano, periodo, "mes")
    if not ano or ano == "todos":
        ultimo = uma(con, "SELECT MAX(mes) AS m FROM vendas_produto_mes")["m"]
        a, m = int(ultimo[:4]), int(ultimo[5:])
        cond += " AND mes > ?"
        p = p + [f"{a - 3}-{m:02d}"]
    meses = [x["mes"] for x in linhas(con, f"SELECT DISTINCT mes FROM vendas_mes_loja WHERE {cond} ORDER BY mes", p)]
    for item in r["itens"][:series]:
        tem = {x["mes"]: x for x in linhas(con, f"""SELECT mes, faturamento, unidades FROM vendas_produto_mes
                                                    WHERE cod_previsao = ? AND {cond}""", [item["cod_previsao"]] + p)}
        item["serie"] = [{"mes": m, "faturamento": tem.get(m, {}).get("faturamento", 0),
                          "unidades": tem.get(m, {}).get("unidades", 0)} for m in meses]
    return r


def categorias_ranking(con, ano="todos", periodo="todos", metrica="faturamento", n=15):
    r = _ranking(con, "COALESCE(TRIM(p.categoria), 'SEM CATEGORIA') AS categoria, COUNT(DISTINCT v.cod_previsao) AS produtos",
                 "JOIN produtos p USING (cod_previsao)", "COALESCE(TRIM(p.categoria), 'SEM CATEGORIA')",
                 ano, periodo, metrica, n)
    return r


def vendedores(con, ano="todos", periodo="todos", loja=None):
    cond, p = _periodo(ano, periodo, "mes")
    if loja:
        cond += " AND loja = ?"
        p.append(int(loja))
    total = uma(con, f"SELECT SUM(valor_vendido) AS v FROM vendas_vendedor_mes WHERE {cond}", p)["v"] or 0
    itens = linhas(con, f"""
        SELECT vendedor, SUM(valor_vendido) AS valor_vendido, SUM(pedidos) AS pedidos, SUM(itens) AS itens,
               SUM(unidades) AS unidades, COUNT(DISTINCT mes) AS meses,
               GROUP_CONCAT(DISTINCT loja) AS lojas, MIN(mes) AS desde, MAX(mes) AS ate,
               CASE WHEN SUM(receita_conf) > 0 THEN 1 - SUM(custo_conf) / SUM(receita_conf) END AS margem_pct
        FROM vendas_vendedor_mes WHERE {cond}
        GROUP BY vendedor ORDER BY valor_vendido DESC""", p)
    for r in itens:
        r["ticket"] = r["valor_vendido"] / r["pedidos"] if r["pedidos"] else None
        r["itens_por_pedido"] = r["itens"] / r["pedidos"] if r["pedidos"] else None
        r["participacao"] = r["valor_vendido"] / total if total else None
    return {"total": total, "itens": itens}


# ================================================================== visão geral · dias e horários
def horarios(con, ano="todos", periodo="todos"):
    cond, p = _periodo(ano, periodo, "mes")
    grade = linhas(con, f"""SELECT dia_semana, hora, SUM(pedidos) AS pedidos, SUM(valor_vendido) AS valor
                            FROM vendas_horario WHERE {cond} GROUP BY dia_semana, hora""", p)
    total = sum(g["pedidos"] for g in grade) or 0
    por_dia = linhas(con, f"""SELECT dia_semana, SUM(pedidos) AS pedidos, SUM(valor_vendido) AS valor
                              FROM vendas_horario WHERE {cond} GROUP BY dia_semana ORDER BY dia_semana""", p)
    por_hora = linhas(con, f"""SELECT hora, SUM(pedidos) AS pedidos, SUM(valor_vendido) AS valor
                               FROM vendas_horario WHERE {cond} GROUP BY hora ORDER BY hora""", p)
    # média de pedidos por dia aberto (dias com venda), para o "dia da semana típico"
    condd, pd_ = _periodo(ano, periodo, "substr(data, 1, 7)")
    dias = linhas(con, f"""SELECT dia_semana, COUNT(*) AS dias_abertos, AVG(pedidos) AS media_pedidos, AVG(valor_vendido) AS media_valor
                           FROM vendas_dia WHERE {condd} AND pedidos > 0 GROUP BY dia_semana ORDER BY dia_semana""", pd_)
    return {"total_pedidos": total, "grade": grade, "por_dia": por_dia, "por_hora": por_hora, "media_por_dia": dias}


def temporada(con, ano):
    """Vendas dia a dia da volta às aulas do ano (dez do ano anterior a fev) e da temporada anterior."""
    def serie(a):
        return linhas(con, """SELECT data, faturamento, valor_vendido, pedidos, dia_semana FROM vendas_dia
                              WHERE data BETWEEN ? AND ? ORDER BY data""", (f"{a - 1}-12-01", f"{a}-02-29"))
    a = int(ano)
    return {"ano": a, "atual": serie(a), "anterior": serie(a - 1)}


# ================================================================== desempenho geral (AHP)
def desempenho(con):
    setores = linhas(con, "SELECT * FROM desempenho_setores")
    ind = linhas(con, "SELECT * FROM desempenho_indicadores")
    nota = sum(s["contribuicao"] for s in setores)
    return {"nota_geral": nota, "setores": setores, "indicadores": ind,
            "matriz": _param(con, "ahp_ind_matriz"), "setores_ordem": _param(con, "ahp_ind_setores"),
            "lambda_max": _param(con, "ahp_ind_lambda_max"), "rc": _param(con, "ahp_ind_rc"),
            "mes_referencia": ind[0]["mes_referencia"] if ind else None}


# ================================================================== início: o que precisa de atenção
NOMES_MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _nome_mes(aaaamm):
    return f"{NOMES_MES[int(aaaamm[5:7]) - 1]}/{aaaamm[:4]}"


def _br(v, casas=0):
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _mes_anterior(aaaamm, n=1):
    a, m = map(int, aaaamm.split("-"))
    m -= n
    while m <= 0:
        m += 12
        a -= 1
    return f"{a}-{m:02d}"


def inicio(con, hoje=None):
    hoje = hoje or date.today()
    alertas = []

    def alerta(nivel, titulo, texto, link, valor=None):
        alertas.append({"nivel": nivel, "titulo": titulo, "texto": texto, "link": link, "valor": valor})

    ultima = _param(con, "ultima_venda")
    corte = _param(con, "data_corte")
    ref = _param(con, "mes_referencia")

    # 1. dados desatualizados
    dias = (hoje - date.fromisoformat(ultima)).days if ultima else None
    if dias is not None and dias > 35:
        alerta("atencao", "Dados desatualizados",
               f"A última venda na base é de {ultima[8:10]}/{ultima[5:7]}/{ultima[:4]} ({dias} dias atrás). "
               "Exporte as tabelas do sistema da loja e rode o processamento.", "#/configuracoes/atualizacao", f"{dias} dias")

    cards = {c["indicador"]: c for c in linhas(con, "SELECT * FROM indicadores_cards")}

    # 2. sinal de rastreamento
    ts = cards.get("Sinal de rastreamento")
    if ts and abs(ts["valor"]) > 4:
        lado = "passando do real (prevendo mais do que vende)" if ts["valor"] > 0 else "ficando abaixo do real"
        alerta("critico", "Previsão desregulada",
               f"O sinal de rastreamento está em {_br(ts['valor'], 1)} (limite: ±4): a previsão vem {lado} mês após mês. "
               f"{ts['apoio'].capitalize()}. A sugestão de compra já corrige o viés, mas vale refazer a previsão com dados novos.",
               "#/indicadores/previsao", f"{ts['valor']:.1f}".replace(".", ","))

    # 3. faturamento: último mês fechado × mesmo mês do ano anterior, e acumulado do ano
    f = lambda m: (uma(con, "SELECT SUM(faturamento) AS v FROM vendas_mes_loja WHERE mes = ?", (m,)) or {}).get("v")
    atual, antes = f(corte), f(_mes_anterior(corte, 12))
    var_mes = (atual / antes - 1) if atual and antes else None
    if var_mes is not None and var_mes < -0.05:
        alerta("atencao", "Faturamento abaixo do ano passado",
               f"Em {_nome_mes(corte)} a loja faturou R$ {_br(atual)}, {abs(var_mes):.0%} a menos que em "
               f"{_nome_mes(_mes_anterior(corte, 12))} (R$ {_br(antes)}).", "#/visao/faturamento", f"{var_mes:+.0%}")
    acum = _acumulado(con, ultima[:4], ultima)
    if acum["variacao"] is not None and acum["variacao"] < 0:
        alerta("atencao" if acum["variacao"] < -0.03 else "info", "Acumulado do ano abaixo do ano passado",
               f"De 1º de janeiro a {ultima[8:10]}/{ultima[5:7]}/{ultima[:4]}: R$ {_br(acum['valor'])}, contra "
               f"R$ {_br(acum['anterior'])} no mesmo período de {acum['ano'] - 1}.", "#/visao/faturamento",
               f"{acum['variacao']:+.1%}".replace(".", ","))

    # 4. compras
    rep = uma(con, """SELECT COUNT(*) AS n, SUM(falta_comprar * custo_unit) AS v FROM estoque_sugestao WHERE status = 'comprar'""")
    if rep["n"]:
        alerta("atencao", "Produtos para comprar agora",
               f"{rep['n']} produtos chegaram ao ponto de pedido na sugestão de {_nome_mes(ref)} (R$ {_br(rep['v'] or 0)} a custo).",
               "#/compras/mes", f"{rep['n']}")
    classe_a = uma(con, """SELECT COUNT(*) AS n FROM estoque_sugestao
                           WHERE classe_ahp = 'A' AND estoque_banco <= 0 AND previsao_mes_ref > 0.5""")["n"]
    if classe_a:
        alerta("critico", "Produtos classe A sem estoque",
               f"{classe_a} produtos da classe A (os mais importantes pelo AHP) estão com estoque zerado ou negativo no banco "
               "e têm venda prevista para o mês.", "#/compras/mes", f"{classe_a}")
    volta = uma(con, """SELECT SUM(volta_falta_comprar * custo_unit) AS v, COUNT(*) AS n, MAX(volta_inicio) AS ini
                        FROM estoque_sugestao WHERE volta_falta_comprar > 0""")
    if volta["v"]:
        ini = volta["ini"]
        prazo = _mes_anterior(ini, 2)
        passou = f"{hoje:%Y-%m}" > prazo
        alerta("critico" if passou else "atencao", "Compra da volta às aulas",
               f"Faltam R$ {_br(volta['v'])} em {volta['n']} produtos para a volta às aulas ({_nome_mes(ini)} a fev). "
               + (f"O prazo ideal de pedido ({_nome_mes(prazo)}, 2 meses antes) já passou: confira o que ainda falta pedir."
                  if passou else f"Ideal pedir até {_nome_mes(prazo)} (2 meses antes)."),
               "#/compras/volta", f"R$ {volta['v'] / 1000:,.0f} mil".replace(",", "."))
    conf = uma(con, "SELECT COUNT(*) AS n FROM estoque_sugestao WHERE status = 'conferir inventário'")["n"]
    if conf:
        alerta("atencao", "Conferir inventário",
               f"{conf} produtos aparecem com estoque negativo no banco. Contar na prateleira e acertar no sistema.",
               "#/compras/conferir", f"{conf}")

    # 5. estoque parado e disponibilidade
    cp = cards.get("Capital parado")
    if cp:
        geral = uma(con, "SELECT SUM(MAX(estoque_banco, 0) * custo_unit) AS v FROM estoque_sugestao")["v"] or 0
        parte = cp["valor"] / geral if geral else 0
        if parte > 0.3:
            alerta("atencao", "Muito dinheiro parado em estoque",
                       f"R$ {_br(cp['valor'])} ({parte:.0%} do estoque a custo) estão em produtos com mais de 12 meses de venda. "
                   "Vale pensar em promoção ou parar de repor.", "#/compras/excesso",
                   f"R$ {cp['valor'] / 1000:,.0f} mil".replace(",", "."))
    disp = cards.get("Disponibilidade")
    if disp and disp["valor"] < 0.85:
        alerta("atencao", "Disponibilidade baixa",
               f"Só {disp['valor']:.0%} dos produtos com venda prevista têm estoque no banco.", "#/indicadores/estoque",
               f"{disp['valor']:.0%}")

    # 6. indicadores que pioraram mais de 5% em 12 meses
    pior = {"Intervalo médio entre compras": -1}
    piores = []
    for c in cards.values():
        if c["variacao"] is None:
            continue
        sentido = pior.get(c["indicador"], 1)
        if c["variacao"] * sentido < -0.05:
            piores.append(f"{c['indicador']} ({c['variacao']:+.1%})".replace(".", ","))
    if piores:
        alerta("info", "Indicadores que pioraram em 12 meses", "; ".join(piores) + ".", "#/indicadores/geral")

    # 7. desempenho geral
    nota = uma(con, "SELECT SUM(contribuicao) AS n FROM desempenho_setores")["n"]
    fraco = uma(con, "SELECT setor, nota FROM desempenho_setores ORDER BY nota LIMIT 1")
    if nota is not None and nota < 60:
        alerta("info", "Desempenho geral", f"Nota {nota:.0f} de 100 pelo AHP. O setor mais fraco é {fraco['setor']} "
               f"(nota {fraco['nota'] * 100:.0f}).", "#/indicadores/geral", f"{nota:.0f}/100")

    ordem = {"critico": 0, "atencao": 1, "info": 2}
    alertas.sort(key=lambda a: ordem[a["nivel"]])

    destaques = {
        "faturamento_mes": {"mes": corte, "valor": atual, "anterior": antes, "variacao": var_mes},
        "desempenho": nota,
        "comprar_agora": {"produtos": rep["n"], "valor": rep["v"], "mes": ref},
        "volta_aulas": {"valor": volta["v"], "inicio": volta["ini"]},
        "ultima_venda": ultima, "hoje": hoje.isoformat(),
    }
    return {"alertas": alertas, "destaques": destaques}
