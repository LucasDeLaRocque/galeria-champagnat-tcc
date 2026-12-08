"""Gera relatorio_aed.html: profiling e analise exploratoria (AED) das tabelas da pasta saida_etl_v2.

Tres visoes no mesmo HTML, alternadas por botoes: total (lojas 1 e 2), so loja 1 e so loja 2.
Secoes: visao geral e conferencia, perfil das colunas, qualidade/irregularidades, faturamento, produtos
(curva ABC), clientes (RFM) e pedidos nao finalizados.
Mesmo formato do relatorioEtl.py (saida_etl) e do Relatorio.py (saida_relatorios); sem dependencias alem de
pandas/numpy (graficos SVG inline). So le os CSVs desta pasta; nada e alterado.

Regras de negocio:
- Faturamento, pedidos, ticket, margem, produtos e clientes usam SO pedidos finalizados (TIPO_OPERACAO "venda").
  A soma de VALOR_LIQUIDO desses itens e o faturamento liquido (bate com os relatorios do SoftSystem) e nada e
  subtraido dela.
- Tudo o que nao virou venda (devolucao de venda, cancelado, orcamento em aberto, devolucao a fornecedor,
  remessa) so e contado a parte, na secao "Pedidos nao finalizados".
- Margem = VALOR_LIQUIDO - CUSTO_TOTAL, so nos itens com MARGEM_CONFIAVEL (tira o custo "de caixa" lancado
  como unitario).
- Pedido = LOJA + CODORCAMENTO. Data = DATA (mes/dia/ano com hora).
"""
import html
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
SAIDA = BASE / "relatorio_aed.html"
FMT_DATA = "%m/%d/%Y %H:%M:%S"
CHAVE_PEDIDO = ["LOJA", "CODORCAMENTO"]
CHAVE_ITEM = ["LOJA", "CODORCAMENTO", "NUMITEM"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
SEM_USO = ["CATEGORIA_ORIGEM"]  # so rastreio do ETL; fica fora do relatorio
CALCULADAS = ["Data", "LB", "VALOR_M"]
VISOES = [("t", "Total (2 lojas)", None), ("l1", "Loja 1", 1), ("l2", "Loja 2", 2)]

NAO_FINALIZADO = {  # TIPO_OPERACAO -> rotulo
    "devolucao_venda": "Devolução de venda",
    "cancelado": "Venda cancelada",
    "orcamento_aberto": "Orçamento em aberto (não virou venda)",
    "devolucao_compra": "Devolução a fornecedor",
    "remessa_outra": "Remessa / outra saída",
}

LEITURA_FLAGS = {  # resumo do LEIA-ME_qualidade_v2.md
    "FLAG_PEDIDO_GEMEO": "Mesmo minuto, cliente, valor e itens; quase sempre vendas separadas com NF própria",
    "FLAG_POSSIVEL_DUPLICIDADE": "Gêmeo sem nota fiscal: possível lançamento duplo",
    "FLAG_DUPLICADA_ENTRE_LOJAS": "Mesma venda nas duas lojas",
    "FLAG_PRODUTO_CADASTRO_DUPLICADO": "Produto com outro código de mesma descrição: usar COD_PRODUTO_UNIFICADO",
    "FLAG_PRECO_ZERO": "Brinde?",
    "FLAG_SEM_CUSTO": "Custo zerado",
    "FLAG_CUSTO_INCONSISTENTE": "Custo > 2× preço (custo da caixa, não da unidade); margem não confiável",
    "FLAG_ABAIXO_DO_CUSTO": "Venda de fato abaixo do custo",
    "FLAG_ACRESCIMO_NO_PRECO": "Valor pago maior que quantidade × preço",
    "FLAG_QTD_FRACIONADA": "Quantidade quebrada em produto de unidade",
    "FLAG_QTD_ATIPICA": "Compra em volume (escola, agenda, crachá); parece real",
    "FLAG_PRECO_ATIPICO": "Preço 3× acima/abaixo da mediana do produto no ano",
    "FLAG_ITEM_REPETIDO_NO_PEDIDO": "Produto passado um a um no caixa; informativo",
    "FLAG_SEM_CATEGORIA": "Sem categoria após as três heurísticas",
}


# ---------------------------------------------------------------- carga

def ler(nome, **kw):
    df = pd.read_csv(BASE / nome, low_memory=False, **kw)
    return df.drop(columns=[c for c in SEM_USO if c in df.columns])


def carregar():
    t = {
        "fact_vendas": ler("fact_vendas.csv", dtype={"CPF_CNPJ": str}),
        "fact_outras_operacoes": ler("fact_outras_operacoes.csv", dtype={"CPF_CNPJ": str}),
        "dim_clientes": ler("dim_clientes.csv", dtype={"CPF_CNPJ": str}),
        "dim_produtos": ler("dim_produtos.csv"),
        "dim_lojas": ler("dim_lojas.csv"),
        "dim_status": ler("dim_status.csv"),
        "conferencia_por_ano": ler("conferencia_por_ano.csv", dtype={"ANO": str}),
        "conferencia_pedidos_divergentes": ler("conferencia_pedidos_divergentes.csv"),
        "ocorrencias_para_revisar": ler("ocorrencias_para_revisar.csv"),
    }
    for nome in ("fact_vendas", "fact_outras_operacoes"):
        df = t[nome]
        df["Data"] = pd.to_datetime(df["DATA"], format=FMT_DATA, errors="coerce")
        conf = df["MARGEM_CONFIAVEL"]
        df["LB"] = np.where(conf, df["VALOR_LIQUIDO"] - df["CUSTO_TOTAL"], np.nan)
        df["VALOR_M"] = np.where(conf, df["VALOR_LIQUIDO"], np.nan)  # base da margem
    return t


def filtrar(t, loja):
    """Copia do dicionario com as tabelas por loja filtradas (cadastros ficam inteiros)."""
    if loja is None:
        return dict(t)
    f = dict(t)
    for nome in ("fact_vendas", "fact_outras_operacoes", "conferencia_pedidos_divergentes",
                 "ocorrencias_para_revisar"):
        f[nome] = t[nome][t[nome]["LOJA"] == loja]
    f["dim_lojas"] = t["dim_lojas"][t["dim_lojas"]["LOJA"] == loja]
    conf = t["conferencia_por_ano"]
    f["conferencia_por_ano"] = conf[["ANO"] + [c for c in conf.columns if c.startswith(f"loja{loja}_")]]
    return f


def separar(t):
    """(itens de pedidos finalizados, itens de tudo que nao virou venda)."""
    fact = t["fact_vendas"]
    vendas = fact[fact["TIPO_OPERACAO"] == "venda"]
    nao_fin = pd.concat([fact[fact["TIPO_OPERACAO"] != "venda"], t["fact_outras_operacoes"]], ignore_index=True)
    return vendas, nao_fin


def montar_pedidos(vendas):
    """Uma linha por pedido finalizado."""
    return vendas.groupby(CHAVE_PEDIDO).agg(
        Data=("Data", "first"), Valor=("VALOR_LIQUIDO", "sum"), LB=("LB", "sum"), ValorM=("VALOR_M", "sum"),
        Itens=("NUMITEM", "size"), Vendedor=("VENDEDOR", "first"), CondPag=("CONDICAO_PAGAMENTO", "first"),
        CPF=("CPF_CNPJ", "first"), CPFOrigem=("CPF_ORIGEM", "first"), Nome=("NOME_CLIENTE", "first"),
    ).reset_index()


# ---------------------------------------------------------------- formatacao

def brl(v, casas=0):
    s = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def num(v, casas=0):
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(v, casas=1):
    return f"{num(v * 100, casas)}%"


def esc(s):
    return html.escape(str(s))


def compacto(v):
    for lim, suf in ((1e6, " mi"), (1e3, " mil")):
        if abs(v) >= lim:
            return f"{num(v / lim, 1)}{suf}"
    return num(v)


def tabela(df, formatos=None, classe=""):
    formatos = formatos or {}
    cab = "".join(f"<th>{esc(c)}</th>" for c in df.columns)
    linhas = []
    for _, r in df.astype(object).iterrows():
        cels = []
        for c in df.columns:
            v = r[c]
            f = formatos.get(c)
            txt = f(v) if f and pd.notna(v) else ("—" if pd.isna(v) else esc(v))
            alinhado = ' class="n"' if f or isinstance(v, (int, float, np.number)) else ""
            cels.append(f"<td{alinhado}>{txt}</td>")
        linhas.append("<tr>" + "".join(cels) + "</tr>")
    return f'<div class="tw"><table class="{classe}"><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>'


def tabela_corr(corr):
    """Matriz de correlacao com fundo proporcional a |r|."""
    cab = "<th></th>" + "".join(f"<th>{esc(c)}</th>" for c in corr.columns)
    linhas = []
    for i, r in corr.iterrows():
        cels = "".join(
            f'<td class="n" style="background:color-mix(in srgb,var(--{"s1" if v >= 0 else "down"}) '
            f'{abs(v) * 55:.0f}%,transparent)">{num(v, 2)}</td>' for v in r)
        linhas.append(f"<tr><th>{esc(i)}</th>{cels}</tr>")
    return f'<div class="tw"><table><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>'


def recolher(titulo, conteudo):
    return f"<details><summary>{esc(titulo)}</summary>{conteudo}</details>"


# ---------------------------------------------------------------- graficos SVG

def grafico_barras(rotulos, valores, dicas, destaque=None, altura=260):
    """Barras verticais. `destaque` = indices desenhados em tom esmaecido (ex.: anos parciais)."""
    destaque = set(destaque or [])
    w, h, ml, mb, mt = 720, altura, 56, 28, 12
    n = len(valores)
    vmax = max(valores) * 1.08 or 1
    passo = (w - ml) / n
    larg = passo * 0.72
    partes = [f'<svg viewBox="0 0 {w} {h}" class="viz" role="img">']
    for i in range(5):
        v = vmax * i / 4
        y = h - mb - (h - mb - mt) * i / 4
        partes.append(f'<line x1="{ml}" x2="{w}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                      f'<text x="{ml - 6}" y="{y + 4:.1f}" class="tick" text-anchor="end">{compacto(v)}</text>')
    for i, (r, v, d) in enumerate(zip(rotulos, valores, dicas)):
        x = ml + passo * i + (passo - larg) / 2
        bh = (h - mb - mt) * v / vmax
        y = h - mb - bh
        cls = "bar parcial" if i in destaque else "bar"
        rr = min(4, larg / 2, bh)
        caminho = (f"M{x:.1f},{h - mb} V{y + rr:.1f} Q{x:.1f},{y:.1f} {x + rr:.1f},{y:.1f} "
                   f"H{x + larg - rr:.1f} Q{x + larg:.1f},{y:.1f} {x + larg:.1f},{y + rr:.1f} V{h - mb} Z")
        partes.append(f'<path d="{caminho}" class="{cls}"/>')
        partes.append(f'<rect x="{ml + passo * i:.1f}" y="{mt}" width="{passo:.1f}" height="{h - mb - mt}" '
                      f'class="hit" data-tip="{esc(d)}"/>')
        partes.append(f'<text x="{x + larg / 2:.1f}" y="{h - 8}" class="tick" text-anchor="middle">{esc(r)}</text>')
    partes.append(f'<line x1="{ml}" x2="{w}" y1="{h - mb}" y2="{h - mb}" class="axis"/></svg>')
    return "".join(partes)


def grafico_barras_h(rotulos, valores, dicas, rotulo_valor):
    """Barras horizontais com rotulo direto do valor."""
    lh, ml, mr = 24, 250, 90
    w = 720
    h = lh * len(valores) + 8
    vmax = max(valores) or 1
    partes = [f'<svg viewBox="0 0 {w} {h}" class="viz" role="img">']
    for i, (r, v, d) in enumerate(zip(rotulos, valores, dicas)):
        y = 4 + i * lh
        bw = (w - ml - mr) * v / vmax
        rr = min(4, bw / 2)
        bh = lh - 8
        caminho = (f"M{ml},{y} H{ml + bw - rr:.1f} Q{ml + bw:.1f},{y} {ml + bw:.1f},{y + rr:.1f} "
                   f"V{y + bh - rr:.1f} Q{ml + bw:.1f},{y + bh} {ml + bw - rr:.1f},{y + bh} H{ml} Z")
        rot = r if len(r) <= 38 else r[:36] + "…"
        partes.append(f'<text x="{ml - 8}" y="{y + bh / 2 + 4:.1f}" class="lbl" text-anchor="end">{esc(rot)}</text>')
        partes.append(f'<path d="{caminho}" class="bar"/>')
        partes.append(f'<text x="{ml + bw + 6:.1f}" y="{y + bh / 2 + 4:.1f}" class="val">{esc(rotulo_valor(v))}</text>')
        partes.append(f'<rect x="0" y="{y - 4}" width="{w}" height="{lh}" class="hit" data-tip="{esc(d)}"/>')
    partes.append(f'<line x1="{ml}" x2="{ml}" y1="0" y2="{h}" class="axis"/></svg>')
    return "".join(partes)


def grafico_linha(datas, valores, dicas, altura=240, formato_y=compacto, ymax=None):
    w, h, ml, mb, mt = 720, altura, 56, 28, 12
    n = len(valores)
    vmax = ymax or (max(valores) * 1.08 or 1)
    xs = [ml + (w - ml - 8) * i / max(n - 1, 1) for i in range(n)]
    ys = [h - mb - (h - mb - mt) * v / vmax for v in valores]
    partes = [f'<svg viewBox="0 0 {w} {h}" class="viz" role="img">']
    for i in range(5):
        v = vmax * i / 4
        y = h - mb - (h - mb - mt) * i / 4
        partes.append(f'<line x1="{ml}" x2="{w}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                      f'<text x="{ml - 6}" y="{y + 4:.1f}" class="tick" text-anchor="end">{formato_y(v)}</text>')
    anos_vistos = set()
    for x, d in zip(xs, datas):
        if d.month == 1 and d.year not in anos_vistos:
            anos_vistos.add(d.year)
            partes.append(f'<text x="{x:.1f}" y="{h - 8}" class="tick" text-anchor="middle">{d.year}</text>')
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    partes.append(f'<polyline points="{pts}" class="line"/>')
    fatia = (w - ml) / max(n, 1)
    for x, y, d in zip(xs, ys, dicas):
        partes.append(f'<g class="pt"><line x1="{x:.1f}" x2="{x:.1f}" y1="{mt}" y2="{h - mb}" class="cross"/>'
                      f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="dot"/>'
                      f'<rect x="{x - fatia / 2:.1f}" y="{mt}" width="{fatia:.1f}" height="{h - mb - mt}" '
                      f'class="hit" data-tip="{esc(d)}"/></g>')
    partes.append(f'<line x1="{ml}" x2="{w}" y1="{h - mb}" y2="{h - mb}" class="axis"/></svg>')
    return "".join(partes)


# ---------------------------------------------------------------- profiling

def sem_calculadas(df):
    return df.drop(columns=[c for c in CALCULADAS if c in df.columns])


def perfil_tabela(nome, df, col_data=None, chave=None):
    df = sem_calculadas(df)
    r = {"Tabela": nome, "Linhas": len(df), "Colunas": df.shape[1],
         "Células nulas": df.isna().to_numpy().mean(),
         "Colunas 100% nulas": int(df.isna().all().sum()),
         "Linhas duplicadas": int(df.duplicated().sum()),
         "Chave": " + ".join(chave) if chave else "—",
         "Chave duplicada": int(df.duplicated(subset=chave).sum()) if chave else np.nan}
    if col_data is not None:
        d = pd.to_datetime(df[col_data], format=FMT_DATA, errors="coerce")
        r["Período"] = f"{d.min():%m/%Y}–{d.max():%m/%Y}" if d.notna().any() else "—"
        r["Datas inválidas"] = int(d.isna().sum() - df[col_data].isna().sum())
    else:
        r["Período"], r["Datas inválidas"] = "—", np.nan
    return r


def perfil_colunas(df):
    """Uma linha por coluna: tipo, nulos, cardinalidade, valor mais frequente e faixa numerica."""
    linhas = []
    for c in df.columns:
        s = df[c]
        nn = s.dropna()
        r = {"Coluna": c, "Tipo": str(s.dtype), "Nulos": s.isna().mean(), "Distintos": nn.nunique()}
        if len(nn):
            vc = nn.value_counts()
            top = str(vc.index[0])
            r["Mais frequente"] = f"{top if len(top) <= 30 else top[:28] + '…'} ({pct(vc.iloc[0] / len(s))})"
        else:
            r["Mais frequente"] = "—"
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s) and len(nn):
            r["Mín"], r["Mediana"], r["Máx"] = nn.min(), nn.median(), nn.max()
        else:
            r["Mín"] = r["Mediana"] = r["Máx"] = np.nan
        linhas.append(r)
    out = pd.DataFrame(linhas)
    fmt_n = lambda v: num(v, 2) if abs(v) < 1e6 and v != int(v) else num(v)
    return tabela(out, {"Nulos": pct, "Distintos": num, "Mín": fmt_n, "Mediana": fmt_n, "Máx": fmt_n})


def resumo_numerico(df, colunas):
    linhas = []
    for c in colunas:
        s = df[c].dropna()
        q1, q3 = s.quantile([0.25, 0.75])
        iqr = q3 - q1
        linhas.append({
            "Coluna": c, "Média": s.mean(), "Desvio": s.std(), "Mín": s.min(), "P1": s.quantile(0.01),
            "P25": q1, "Mediana": s.median(), "P75": q3, "P99": s.quantile(0.99), "Máx": s.max(),
            "Zeros": (s == 0).mean(), "Negativos": (s < 0).mean(),
            "Outliers (IQR)": ((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).mean(),
            "Assimetria": s.skew(),
        })
    out = pd.DataFrame(linhas)
    f2 = lambda v: num(v, 2)
    return tabela(out, {**{c: f2 for c in ["Média", "Desvio", "Mín", "P1", "P25", "Mediana", "P75", "P99", "Máx",
                                           "Assimetria"]},
                        "Zeros": pct, "Negativos": pct, "Outliers (IQR)": pct})


def distribuicao(vendas, col):
    g = vendas.groupby(vendas[col].fillna("(vazio)")).agg(Itens=("VALOR_LIQUIDO", "size"),
                                                          Valor=("VALOR_LIQUIDO", "sum"))
    g["% itens"] = g["Itens"] / g["Itens"].sum()
    g["% valor"] = g["Valor"] / g["Valor"].sum()
    g = g.sort_values("Itens", ascending=False).reset_index().rename(columns={col: "Valor do campo",
                                                                               "Valor": "R$"})
    g.insert(0, "Campo", [col] + [""] * (len(g) - 1))
    return g


# ---------------------------------------------------------------- secoes

def secao_visao_geral(px, t, vendas):
    fact, outras = t["fact_vendas"], t["fact_outras_operacoes"]
    perfis = pd.DataFrame([
        perfil_tabela("fact_vendas", fact, "DATA", CHAVE_ITEM),
        perfil_tabela("fact_outras_operacoes", outras, "DATA", CHAVE_ITEM),
        perfil_tabela("dim_clientes", t["dim_clientes"], chave=["CPF_CNPJ"]),
        perfil_tabela("dim_produtos", t["dim_produtos"], chave=["CODPRODUTO"]),
        perfil_tabela("dim_lojas", t["dim_lojas"], chave=["LOJA"]),
        perfil_tabela("dim_status", t["dim_status"], chave=["STATUS"]),
        perfil_tabela("conferencia_por_ano", t["conferencia_por_ano"], chave=["ANO"]),
        perfil_tabela("conferencia_pedidos_divergentes", t["conferencia_pedidos_divergentes"], chave=CHAVE_PEDIDO),
        perfil_tabela("ocorrencias_para_revisar", t["ocorrencias_para_revisar"],
                      chave=["OCORRENCIA"] + CHAVE_ITEM),
    ])

    nomes = {"ANO": "Ano"}
    for lj in (1, 2):
        nomes.update({f"loja{lj}_v2_vendas": f"Loja {lj} (v2)", f"loja{lj}_relatorio": f"Loja {lj} (sistema)",
                      f"loja{lj}_diferenca": f"Dif. loja {lj}"})
    conf = t["conferencia_por_ano"].rename(columns=nomes)
    conf = conf[[c for c in nomes.values() if c in conf.columns]]
    f_conf = {c: (lambda v: brl(v, 2)) for c in conf.columns if c != "Ano"}

    div = t["conferencia_pedidos_divergentes"]
    div = div[["LOJA", "CODORCAMENTO", "CONFERE_RELATORIO", "VALOR_RELATORIO", "DATA_RELATORIO"]]
    div.columns = ["Loja", "Pedido", "Situação", "Valor no sistema", "Data no sistema"]

    bate = (vendas["CONFERE_RELATORIO"] == "bate").mean()
    return f"""
<section id="{px}visao"><h2>1. Visão geral e conferência</h2>
<p class="sub">Perfil dos nove CSVs gerados pelo etl_papelaria_v2.py (nas visões por loja, fatos e conferências
filtrados pela loja; cadastros inteiros). O primeiro ano e 2026 (até {vendas["Data"].max():%d/%m/%Y}) são
parciais em todas as seções.</p>
{tabela(perfis, {"Linhas": num, "Colunas": num, "Células nulas": pct, "Colunas 100% nulas": num,
                 "Linhas duplicadas": num, "Chave duplicada": num, "Datas inválidas": num})}
<h3>Conferência com os relatórios "Vendas" do SoftSystem</h3>
<p class="sub">{pct(bate, 2)} dos itens de venda estão em pedidos que batem com o sistema no centavo e na data/hora.
A diferença restante são os pedidos abaixo, vendidos depois da exportação do banco.</p>
{tabela(conf, f_conf)}
<h3>Pedidos divergentes</h3>{tabela(div, {"Valor no sistema": lambda v: brl(v, 2), "Pedido": str, "Loja": str})}
</section>"""


def secao_perfil_colunas(px, t, vendas):
    medidas = ["QUANTIDADE", "PRECO_UNIT", "CUSTO_UNIT", "DESCONTO_PCT", "VALOR_LIQUIDO", "MARGEM_VALOR"]
    corr = vendas[medidas].corr(method="spearman")
    campos = ["ORIGEM_TABELA", "CPF_ORIGEM", "TIPO_CLIENTE", "PRODUTO_INATIVO", "NF_CANCELADA",
              "TEVE_CANCELAMENTO_NO_CAIXA", "MARGEM_CONFIAVEL"]
    if vendas["LOJA"].nunique() > 1:
        campos.insert(0, "LOJA")
    categoricos = pd.concat([distribuicao(vendas, c) for c in campos], ignore_index=True)

    fact, outras = sem_calculadas(t["fact_vendas"]), sem_calculadas(t["fact_outras_operacoes"])
    return f"""
<section id="{px}perfil"><h2>2. Perfil das colunas</h2>
<p class="sub">Estatísticas descritivas dos itens de pedidos finalizados ({num(len(vendas))} itens).
Outliers (IQR) = fora de Q1 − 1,5·IQR e Q3 + 1,5·IQR. As medidas são muito assimétricas: a maioria dos itens é
de 1 unidade e poucos reais, com cauda longa de livros, kits e uniformes.</p>
{resumo_numerico(vendas, medidas)}
<div class="duas">
<div><h3>Correlação (Spearman) entre as medidas</h3>
<p class="sub">Por posto, porque as distribuições têm cauda longa. Azul = positiva, vermelho = negativa.</p>
{tabela_corr(corr)}</div>
<div><h3>Campos categóricos</h3>
<p class="sub">Quanto de itens e de R$ cada valor representa (pedidos finalizados).</p>
{tabela(categoricos, {"Itens": num, "R$": brl, "% itens": pct, "% valor": pct, "Valor do campo": str})}</div>
</div>
<h3>Perfil coluna a coluna</h3>
<p class="sub">Tabela inteira, como está no CSV (fact_vendas inclui as linhas de devolução). Clique para abrir.</p>
{recolher(f"fact_vendas ({fact.shape[1]} colunas)", perfil_colunas(fact))}
{recolher(f"fact_outras_operacoes ({outras.shape[1]} colunas)", perfil_colunas(outras))}
{recolher(f"dim_clientes ({t['dim_clientes'].shape[1]} colunas)", perfil_colunas(t["dim_clientes"]))}
{recolher(f"dim_produtos ({t['dim_produtos'].shape[1]} colunas)", perfil_colunas(t["dim_produtos"]))}
</section>"""


def secao_qualidade(px, t, vendas, pedido):
    produtos, clientes = t["dim_produtos"], t["dim_clientes"]
    flags = [c for c in vendas.columns if c.startswith("FLAG_")]
    fl = pd.DataFrame([{"Flag": c, "Itens": int(vendas[c].sum()), "% itens": vendas[c].mean(),
                        "R$": vendas.loc[vendas[c], "VALOR_LIQUIDO"].sum(), "Leitura": LEITURA_FLAGS.get(c, "")}
                       for c in flags]).sort_values("Itens", ascending=False)

    meses = vendas["Data"].dt.to_period("M")
    faltando = pd.period_range(meses.min(), meses.max(), freq="M").difference(meses.unique())
    hora = vendas["Data"].dt.hour
    corromp = vendas["DESCRICAO_PRODUTO"].astype(str).str.contains("?", regex=False)
    alertas = pd.DataFrame([
        ("Pedidos com cliente identificado (CPF/CNPJ)", pedido["CPF"].notna().mean(),
         f"{pct(pedido.loc[pedido['CPF'].notna(), 'Valor'].sum() / pedido['Valor'].sum())} do R$; base do RFM"),
        ("Itens sem categoria", vendas["FLAG_SEM_CATEGORIA"].mean(),
         f"{brl(vendas.loc[vendas['FLAG_SEM_CATEGORIA'], 'VALOR_LIQUIDO'].sum())} em vendas"),
        ("Itens com margem não confiável", (~vendas["MARGEM_CONFIAVEL"]).mean(), "excluídos do cálculo de margem"),
        ("Itens com NF cancelada", vendas["NF_CANCELADA"].mean(), "a venda continua valendo no sistema"),
        ("Itens com cancelamento no caixa", vendas["TEVE_CANCELAMENTO_NO_CAIXA"].mean(),
         "itens pagos; só registro do caixa"),
        ("Descrição com '?' (acento irrecuperável)", corromp.mean(),
         f"{num(vendas.loc[corromp, 'CODPRODUTO'].nunique())} produtos vendidos"),
        ("Itens fora de 6h–20h", ((hora < 6) | (hora > 20)).mean(), "horário de funcionamento"),
        ("Itens em domingos", (vendas["Data"].dt.dayofweek == 6).mean(), "loja não abre aos domingos"),
        ("Meses sem nenhuma venda", len(faltando) / max(meses.nunique() + len(faltando), 1),
         ", ".join(p.strftime("%m/%Y") for p in faltando) or "nenhum"),
    ], columns=["Verificação", "Proporção", "Observação"])

    cad = pd.DataFrame([
        ("Produtos sem grupo no cadastro (CODGRUPO)", produtos["CODGRUPO"].isna().mean()),
        ("Produtos sem fornecedor", produtos["CODFORNECEDOR"].isna().mean()),
        ("Produtos sem código de barras", produtos["CODBARRAS"].isna().mean()),
        ("Produtos com cadastro duplicado (mesma descrição)", produtos["FLAG_PRODUTO_CADASTRO_DUPLICADO"].mean()),
        ("Produtos com código de barras repetido", produtos["FLAG_CODBARRAS_DUPLICADO"].mean()),
        ("Produtos sem categoria", (produtos["CATEGORIA"] == "SEM CATEGORIA").mean()
         if "SEM CATEGORIA" in set(produtos["CATEGORIA"]) else produtos["CATEGORIA"].isna().mean()),
        ("Clientes só com CPF da nota (sem cadastro)", (clientes["ORIGEM_CLIENTE"] == "cpf_na_nota").mean()),
        ("Clientes com celular", clientes["CELULAR"].notna().mean()),
        ("Clientes com e-mail", clientes["EMAIL"].notna().mean()),
    ], columns=["Verificação", "Proporção"])

    base = sem_calculadas(vendas)
    vazias = [c for c in base.columns if base[c].isna().all()]
    nulos = base.isna().mean().sort_values(ascending=False)
    nulos = nulos[(nulos > 0) & (nulos < 1)].rename("Nulos").reset_index().rename(
        columns={"index": "Coluna (fact_vendas)"})

    return f"""
<section id="{px}qualidade"><h2>3. Qualidade e irregularidades</h2>
<p class="sub">Flags gravadas pelo ETL, nos itens de pedidos finalizados. Nenhuma linha foi apagada; cada item
pode ter mais de uma flag.</p>
{tabela(fl, {"Itens": num, "% itens": lambda v: pct(v, 2), "R$": brl})}
<h3>Verificações</h3>
{tabela(alertas, {"Proporção": lambda v: pct(v, 2)})}
<div class="duas">
<div><h3>Cadastros (dim_produtos e dim_clientes)</h3>{tabela(cad, {"Proporção": lambda v: pct(v, 1)})}</div>
<div><h3>Colunas com nulos (pedidos finalizados)</h3>{tabela(nulos, {"Nulos": pct})}
<p class="sub">100% vazias já na origem: {esc(", ".join(vazias)) or "nenhuma"}. CPF_CNPJ vazio = consumidor final
não identificado; CIDADE/UF vêm só do cadastro.</p></div>
</div></section>"""


def secao_faturamento(px, pedido, nao_fin, loja):
    p = pedido.dropna(subset=["Data"])
    fat, n = p["Valor"].sum(), len(p)
    margem = p["LB"].sum() / p["ValorM"].sum()
    ultimo = p["Data"].max()
    ped_nf = nao_fin.drop_duplicates(CHAVE_PEDIDO)

    # acumulado do ano (YTD) contra o mesmo periodo do ano anterior
    mp = p[p["Data"].dt.year.isin([ultimo.year, ultimo.year - 1])]
    md = mp["Data"].dt.month * 100 + mp["Data"].dt.day
    mp = mp[md <= ultimo.month * 100 + ultimo.day]
    atual = mp.loc[mp["Data"].dt.year == ultimo.year, "Valor"].sum()
    anterior = mp.loc[mp["Data"].dt.year == ultimo.year - 1, "Valor"].sum()
    var = atual / anterior - 1 if anterior else np.nan

    kpis = [
        ("Faturamento líquido", brl(fat, 2), f"{p['Data'].min():%m/%Y} – {ultimo:%m/%Y} · só pedidos finalizados"),
        ("Margem bruta", pct(margem), "valor − custo, só itens com margem confiável"),
        ("Pedidos finalizados", num(n), f"ticket médio {brl(fat / n, 2)}"),
        (f"Acumulado {ultimo.year}", brl(atual),
         f'<span class="{"up" if var >= 0 else "down"}">{"▲" if var >= 0 else "▼"} {pct(abs(var))}</span> '
         f"vs. mesmo período de {ultimo.year - 1}"),
        ("Pedidos não finalizados", num(len(ped_nf)), "só contagem; fora de todos os totais (seção 7)"),
    ]
    tiles = "".join(f'<div class="tile"><div class="tl">{t}</div><div class="tv">{v}</div><div class="ts">{s}</div></div>'
                    for t, v, s in kpis)

    ano = p["Data"].dt.year
    anual = pd.DataFrame({"Faturamento": p.groupby(ano)["Valor"].sum()})
    if loja is None:
        for lj in (1, 2):
            anual[f"Loja {lj}"] = p[p["LOJA"] == lj].groupby(ano[p["LOJA"] == lj])["Valor"].sum()
        anual = anual.fillna(0)
    anual["Pedidos"] = p.groupby(ano).size()
    anual["Ticket médio"] = anual["Faturamento"] / anual["Pedidos"]
    anual["Margem"] = p.groupby(ano)["LB"].sum() / p.groupby(ano)["ValorM"].sum()
    anual["Não finalizados"] = ped_nf.groupby(ped_nf["Data"].dt.year).size().reindex(anual.index).fillna(0)
    anual["Var. a/a"] = anual["Faturamento"].pct_change()
    parciais = [i for i, a in enumerate(anual.index) if a in (anual.index.min(), ultimo.year)]
    # variacao contra/sobre ano parcial nao faz sentido (o acumulado do ano esta no card acima)
    anual.loc[[anual.index[1], ultimo.year], "Var. a/a"] = np.nan
    g_anual = grafico_barras(
        [str(a) for a in anual.index], anual["Faturamento"].tolist(),
        [f"{a}: {brl(r.Faturamento)} · {num(r.Pedidos)} pedidos · margem {pct(r.Margem)}"
         + (" (parcial)" if i in parciais else "") for i, (a, r) in enumerate(anual.iterrows())],
        destaque=parciais)

    mensal = p.set_index("Data")["Valor"].resample("MS").sum()
    g_mensal = grafico_linha(mensal.index, mensal.tolist(), [f"{d:%m/%Y}: {brl(v)}" for d, v in mensal.items()])
    fracos = mensal[mensal < mensal.median() * 0.1]

    # sazonalidade: so anos completos e sem 2020 (pandemia)
    comp = p[(ano > anual.index.min()) & (ano < ultimo.year) & (ano != 2020)]
    saz = comp.groupby([comp["Data"].dt.year, comp["Data"].dt.month])["Valor"].sum().groupby(level=1).mean()
    g_saz = grafico_barras([MESES[m - 1] for m in saz.index], saz.tolist(),
                           [f"{MESES[m - 1]}: média de {brl(v)}" for m, v in saz.items()], altura=220)

    dia = p.groupby(p["Data"].dt.dayofweek).agg(Pedidos=("Valor", "size"), Valor=("Valor", "sum"))
    g_dia = grafico_barras([DIAS[d] for d in dia.index], dia["Pedidos"].tolist(),
                           [f"{DIAS[d]}: {num(r.Pedidos)} pedidos · {brl(r.Valor)}" for d, r in dia.iterrows()],
                           altura=200)
    hora = p.groupby(p["Data"].dt.hour).agg(Pedidos=("Valor", "size"), Valor=("Valor", "sum"))
    g_hora = grafico_barras([f"{h}h" for h in hora.index], hora["Pedidos"].tolist(),
                            [f"{h}h: {num(r.Pedidos)} pedidos · ticket {brl(r.Valor / r.Pedidos, 2)}"
                             for h, r in hora.iterrows()], altura=200)

    # distribuicao do valor dos pedidos
    faixas = [0, 10, 25, 50, 100, 200, 500, 1000, np.inf]
    rot = ["≤10", "10–25", "25–50", "50–100", "100–200", "200–500", "500–1 mil", "> 1 mil"]
    fx = pd.cut(p["Valor"], faixas, labels=rot, include_lowest=True)
    hist = p.groupby(fx, observed=False).agg(Pedidos=("Valor", "size"), Valor=("Valor", "sum"))
    g_hist = grafico_barras(rot, hist["Pedidos"].tolist(),
                            [f"R$ {r}: {num(x.Pedidos)} pedidos ({pct(x.Pedidos / n)}) · "
                             f"{pct(x.Valor / fat)} do R$" for r, x in hist.iterrows()], altura=200)
    itens = p["Itens"].clip(upper=10)
    g_itens = grafico_barras([str(i) if i < 10 else "10+" for i in range(1, 11)],
                             [int((itens == i).sum()) for i in range(1, 11)],
                             [f"{i if i < 10 else '10 ou mais'} itens: {num((itens == i).sum())} pedidos"
                              for i in range(1, 11)], altura=200)

    ult12 = p[p["Data"] > ultimo - pd.DateOffset(months=12)]
    vend = ult12.groupby("Vendedor").agg(Faturamento=("Valor", "sum"), Pedidos=("Valor", "size"),
                                         LB=("LB", "sum"), ValorM=("ValorM", "sum"))
    vend = vend.sort_values("Faturamento", ascending=False)
    vend["Margem"] = vend["LB"] / vend["ValorM"]
    vend["Ticket médio"] = vend["Faturamento"] / vend["Pedidos"]
    vend["Participação"] = vend["Faturamento"] / vend["Faturamento"].sum()
    vend = vend.drop(columns=["LB", "ValorM"]).reset_index()

    pag = ult12.groupby("CondPag").agg(Faturamento=("Valor", "sum"), Pedidos=("Valor", "size"))
    pag = pag.sort_values("Faturamento", ascending=False)
    pag["Ticket médio"] = pag["Faturamento"] / pag["Pedidos"]
    pag["Participação"] = pag["Faturamento"] / pag["Faturamento"].sum()
    pag = pag.head(12).reset_index().rename(columns={"CondPag": "Condição Pagto"})

    f_anual = {"Faturamento": lambda v: brl(v, 2), "Loja 1": brl, "Loja 2": brl, "Pedidos": num, "Margem": pct,
               "Ticket médio": lambda v: brl(v, 2), "Não finalizados": num, "Var. a/a": pct, "Ano": str}
    total = pd.DataFrame([{"Ano": "Total", "Faturamento": fat, **({"Loja 1": p.loc[p["LOJA"] == 1, "Valor"].sum(),
                                                                    "Loja 2": p.loc[p["LOJA"] == 2, "Valor"].sum()}
                                                                   if loja is None else {}),
                           "Pedidos": n, "Ticket médio": fat / n, "Margem": margem,
                           "Não finalizados": len(ped_nf), "Var. a/a": np.nan}])
    anual = pd.concat([anual.reset_index().rename(columns={"Data": "Ano"}).astype({"Ano": str}), total],
                      ignore_index=True)
    return f"""
<section id="{px}faturamento"><h2>4. Faturamento</h2>
<p class="sub">Só pedidos finalizados. A soma de VALOR_LIQUIDO já é o faturamento líquido (cancelados, devoluções
e orçamentos não entram) e nada é descontado dela. Não finalizados = pedidos que não viraram venda, só contados.</p>
<div class="tiles">{tiles}</div>
<h3>Faturamento por ano</h3><p class="sub">Barras claras = anos parciais.</p>{g_anual}
{tabela(anual, f_anual)}
<h3>Faturamento mensal</h3>
<p class="sub">Meses com menos de 10% da mediana: {esc(", ".join(f"{d:%m/%Y} ({brl(v)})" for d, v in fracos.items()))
                                                  or "nenhum"}.</p>{g_mensal}
<h3>Sazonalidade</h3><p class="sub">Faturamento médio por mês, só anos completos e sem 2020.
Janeiro (volta às aulas) concentra muito mais que os outros meses.</p>{g_saz}
<div class="duas">
<div><h3>Pedidos por dia da semana</h3>{g_dia}</div>
<div><h3>Pedidos por hora do dia</h3>{g_hora}</div>
<div><h3>Distribuição do valor do pedido</h3><p class="sub">Pedidos por faixa de valor (R$).</p>{g_hist}</div>
<div><h3>Itens por pedido</h3><p class="sub">Linhas de item por pedido.</p>{g_itens}</div>
</div>
<div class="duas">
<div><h3>Vendedores — últimos 12 meses</h3>
{tabela(vend, {"Faturamento": brl, "Pedidos": num, "Margem": pct, "Ticket médio": lambda v: brl(v, 2),
               "Participação": pct})}</div>
<div><h3>Condição de pagamento — últimos 12 meses</h3>
{tabela(pag, {"Faturamento": brl, "Pedidos": num, "Ticket médio": lambda v: brl(v, 2), "Participação": pct})}</div>
</div></section>"""


def secao_produtos(px, vendas):
    it = vendas
    ultimo = it["Data"].max()

    cat = it.groupby("CATEGORIA").agg(Faturamento=("VALOR_LIQUIDO", "sum"), LB=("LB", "sum"),
                                      ValorM=("VALOR_M", "sum"), Produtos=("COD_PRODUTO_UNIFICADO", "nunique"))
    cat = cat.sort_values("Faturamento", ascending=False)
    cat["Margem"] = cat["LB"] / cat["ValorM"]
    top_cat = cat.head(15)
    g_cat = grafico_barras_h(top_cat.index.tolist(), top_cat["Faturamento"].tolist(),
                             [f"{c}: {brl(r.Faturamento)} · margem {pct(r.Margem)} · {num(r.Produtos)} produtos"
                              for c, r in top_cat.iterrows()], compacto)

    # crescimento por categoria: ultimos 12 meses vs 12 anteriores
    a = it[it["Data"] > ultimo - pd.DateOffset(months=12)].groupby("CATEGORIA")["VALOR_LIQUIDO"].sum()
    b = it[(it["Data"] <= ultimo - pd.DateOffset(months=12)) &
           (it["Data"] > ultimo - pd.DateOffset(months=24))].groupby("CATEGORIA")["VALOR_LIQUIDO"].sum()
    cresc = pd.DataFrame({"Últ. 12m": a, "12m anteriores": b}).fillna(0)
    cresc = cresc[cresc["Últ. 12m"] + cresc["12m anteriores"] > 0].sort_values("Últ. 12m", ascending=False).head(15)
    cresc["Variação"] = np.where(cresc["12m anteriores"] > 0, cresc["Últ. 12m"] / cresc["12m anteriores"] - 1, np.nan)
    cresc = cresc.reset_index().rename(columns={"CATEGORIA": "Categoria"})

    # curva ABC por produto unificado (A ate 80% do faturamento acumulado, B ate 95%, C resto)
    prod = it.groupby("COD_PRODUTO_UNIFICADO").agg(
        Descrição=("DESCRICAO_PRODUTO", "last"), Categoria=("CATEGORIA", "last"),
        Faturamento=("VALOR_LIQUIDO", "sum"), LB=("LB", "sum"), ValorM=("VALOR_M", "sum"),
        Qtd=("QUANTIDADE", "sum"), Códigos=("CODPRODUTO", "nunique"))
    prod = prod[prod["Faturamento"] > 0].sort_values("Faturamento", ascending=False)
    prod["Acumulado"] = prod["Faturamento"].cumsum() / prod["Faturamento"].sum()
    prod["Classe"] = np.select([prod["Acumulado"] <= 0.80, prod["Acumulado"] <= 0.95], ["A", "B"], "C")
    abc = prod.groupby("Classe").agg(Produtos=("Faturamento", "size"), Faturamento=("Faturamento", "sum"),
                                     LB=("LB", "sum"), ValorM=("ValorM", "sum"))
    abc["% dos produtos"] = abc["Produtos"] / abc["Produtos"].sum()
    abc["% do faturamento"] = abc["Faturamento"] / abc["Faturamento"].sum()
    abc["Margem"] = abc["LB"] / abc["ValorM"]
    abc = abc.drop(columns=["LB", "ValorM"]).reset_index()

    passo = max(len(prod) // 300, 1)
    amostra = prod["Acumulado"].iloc[::passo]
    x_idx = pd.date_range("2000-01-01", periods=len(amostra), freq="D")  # eixo x ficticio p/ reusar grafico_linha
    g_abc = grafico_linha(x_idx, amostra.tolist(),
                          [f"{num((i * passo + 1) / len(prod) * 100, 1)}% dos produtos → {pct(v)} do faturamento"
                           for i, v in enumerate(amostra)],
                          altura=200, formato_y=lambda v: pct(v, 0), ymax=1.0)

    # produtos classe A sem venda nos ultimos 12 meses
    recentes = set(it.loc[it["Data"] > ultimo - pd.DateOffset(months=12), "COD_PRODUTO_UNIFICADO"])
    parados = prod[(prod["Classe"] == "A") & ~prod.index.isin(recentes)]
    cat_parados = parados["Categoria"].value_counts().head(3)

    top = prod.head(20).reset_index()
    top["Margem"] = top["LB"] / top["ValorM"]
    top = top[["COD_PRODUTO_UNIFICADO", "Descrição", "Categoria", "Faturamento", "Qtd", "Margem", "Códigos"]]
    top = top.rename(columns={"COD_PRODUTO_UNIFICADO": "Cod Produto"})

    return f"""
<section id="{px}produtos"><h2>5. Produtos e categorias</h2>
<p class="sub">Base: itens de pedidos finalizados. Produtos agrupados por COD_PRODUTO_UNIFICADO, que junta os
códigos cadastrados duas vezes com a mesma descrição ({num(len(prod))} produtos com venda,
{num(it["CODPRODUTO"].nunique())} códigos). {num(len(parados))} produtos da classe A não vendem há 12 meses
({esc(", ".join(f"{c}: {n}" for c, n in cat_parados.items())) or "—"}).</p>
<h3>Top 15 categorias por faturamento (histórico)</h3>{g_cat}
<div class="duas">
<div><h3>Categorias — últimos 12 meses vs. 12 anteriores</h3>
{tabela(cresc, {"Últ. 12m": brl, "12m anteriores": brl, "Variação": pct})}</div>
<div><h3>Curva ABC de produtos</h3>
{tabela(abc, {"Produtos": num, "Faturamento": brl, "% dos produtos": pct, "% do faturamento": pct, "Margem": pct})}</div>
</div>
<h3>Curva ABC — faturamento acumulado</h3>
<p class="sub">Produtos ordenados do mais ao menos vendido (eixo x).</p>{g_abc}
<h3>Top 20 produtos</h3>
<p class="sub">Códigos = quantos CODPRODUTO diferentes foram unificados no produto.</p>
{tabela(top, {"Faturamento": brl, "Qtd": num, "Margem": pct, "Cod Produto": str, "Códigos": num})}
</section>"""


SEGMENTOS = [  # (nome, condicao sobre scores R e FM, acao sugerida)
    ("Campeões", lambda r, fm: (r >= 4) & (fm >= 4), "Recompensar; pedir indicação"),
    ("Leais", lambda r, fm: (r >= 3) & (fm >= 3), "Oferecer programa de fidelidade / upsell"),
    ("Novos / promissores", lambda r, fm: (r >= 4) & (fm <= 2), "Incentivar a 2ª compra"),
    ("Precisam de atenção", lambda r, fm: (r == 3) & (fm <= 2), "Ofertas personalizadas"),
    ("Em risco", lambda r, fm: (r <= 2) & (fm >= 3), "Reativar com contato direto"),
    ("Hibernando", lambda r, fm: (r == 2) & (fm <= 2), "Campanha de reativação barata"),
    ("Perdidos", lambda r, fm: r <= 1, "Baixa prioridade"),
]


def secao_clientes(px, pedido, clientes):
    pv = pedido.dropna(subset=["Data"])
    ident = pv.groupby([pv["Data"].dt.year, "CPFOrigem"]).size().unstack(fill_value=0)
    ident = ident.div(ident.sum(axis=1), axis=0)
    ident = ident.reindex(columns=["cadastro_cliente", "cpf_na_nota", "nao_identificado"], fill_value=0)
    ident.columns = ["Cadastro", "CPF na nota", "Não identificado"]
    ident = ident.reset_index().rename(columns={"Data": "Ano"})

    p = pv.dropna(subset=["CPF"])
    ref = pedido["Data"].max() + pd.Timedelta(days=1)
    rfm = p.groupby("CPF").agg(Ultima=("Data", "max"), Primeira=("Data", "min"),
                               F=("CODORCAMENTO", "size"), M=("Valor", "sum"), Nome=("Nome", "last"))
    rfm["R"] = (ref - rfm["Ultima"]).dt.days
    # quintis por posto (evita empates nas bordas); R invertido: mais recente = 5
    rfm["R_s"] = pd.qcut(rfm["R"].rank(method="first"), 5, labels=[5, 4, 3, 2, 1]).astype(int)
    rfm["F_s"] = pd.qcut(rfm["F"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    rfm["M_s"] = pd.qcut(rfm["M"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    fm = np.round((rfm["F_s"] + rfm["M_s"]) / 2)
    rfm["Segmento"] = np.select([f(rfm["R_s"], fm) for _, f, _ in SEGMENTOS], [s for s, _, _ in SEGMENTOS], "Outros")

    cli = clientes.dropna(subset=["CPF_CNPJ"]).set_index("CPF_CNPJ")
    rfm["Cidade"] = rfm.index.map(cli["CIDADE"])
    rfm["Tipo"] = rfm.index.map(cli["TIPO_CLIENTE"])

    acoes = {s: a for s, _, a in SEGMENTOS}
    seg = rfm.groupby("Segmento").agg(Clientes=("M", "size"), Faturamento=("M", "sum"),
                                      **{"Recência média (dias)": ("R", "mean"), "Pedidos médios": ("F", "mean")})
    seg["% clientes"] = seg["Clientes"] / seg["Clientes"].sum()
    seg["% faturamento"] = seg["Faturamento"] / seg["Faturamento"].sum()
    ordem = [s for s, _, _ in SEGMENTOS] + ["Outros"]
    seg = seg.reindex([s for s in ordem if s in seg.index])
    seg["Ação sugerida"] = [acoes.get(s, "") for s in seg.index]
    g_seg = grafico_barras_h(seg.index.tolist(), seg["Faturamento"].tolist(),
                             [f"{s}: {num(r.Clientes)} clientes · {brl(r.Faturamento)}" for s, r in seg.iterrows()],
                             compacto)

    freq = rfm["F"].clip(upper=10).value_counts().sort_index()
    g_freq = grafico_barras([str(i) if i < 10 else "10+" for i in freq.index], freq.tolist(),
                            [f"{i if i < 10 else '10 ou mais'} pedidos: {num(n)} clientes ({pct(n / len(rfm))})"
                             for i, n in freq.items()], altura=200)

    top = rfm.sort_values("M", ascending=False).head(25).reset_index()
    top = top[["Nome", "Tipo", "Cidade", "Segmento", "Ultima", "R", "F", "M"]]
    top.columns = ["Cliente", "Tipo", "Cidade", "Segmento", "Última compra", "Recência (dias)", "Pedidos",
                   "Faturamento"]
    top["Última compra"] = top["Última compra"].dt.strftime("%d/%m/%Y")

    risco = rfm[rfm["Segmento"] == "Em risco"].sort_values("M", ascending=False).head(15).reset_index()
    risco = risco[["Nome", "Cidade", "Ultima", "F", "M"]]
    risco.columns = ["Cliente", "Cidade", "Última compra", "Pedidos", "Faturamento"]
    risco["Última compra"] = risco["Última compra"].dt.strftime("%d/%m/%Y")

    recompra = (rfm["F"] > 1).mean()
    return f"""
<section id="{px}clientes"><h2>6. Clientes e RFM</h2>
<p class="sub">Cliente = CPF/CNPJ (do cadastro ou digitado na nota), só pedidos finalizados. {num(len(rfm))} clientes
identificados, {pct(p["Valor"].sum() / pedido["Valor"].sum())} do faturamento; consumidor final sem CPF fica de
fora. Scores de 1 a 5 por quintil; data de referência {ref:%d/%m/%Y}. O segmento combina recência (R) com a média
de frequência e valor (FM). {pct(recompra)} dos clientes compraram mais de uma vez.</p>
<div class="duas">
<div><h3>Identificação do cliente nos pedidos, por ano</h3>
<p class="sub">% dos pedidos. Cerca de dois terços dos pedidos não identificam o cliente; quando identifica,
é quase sempre pelo CPF digitado na nota.</p>
{tabela(ident, {"Cadastro": pct, "CPF na nota": pct, "Não identificado": pct, "Ano": str})}</div>
<div><h3>Pedidos por cliente</h3>{g_freq}</div>
</div>
<h3>Faturamento por segmento</h3>{g_seg}
{tabela(seg.reset_index(), {"Clientes": num, "Faturamento": brl, "Recência média (dias)": num,
                            "Pedidos médios": lambda v: num(v, 1), "% clientes": pct, "% faturamento": pct})}
<div class="duas">
<div><h3>Top 25 clientes por faturamento</h3>
{tabela(top, {"Recência (dias)": num, "Pedidos": num, "Faturamento": brl})}</div>
<div><h3>Maiores clientes "Em risco"</h3><p class="sub">Compravam bem e sumiram: prioridade de contato.</p>
{tabela(risco, {"Pedidos": num, "Faturamento": brl})}</div>
</div></section>"""


def secao_nao_finalizados(px, nao_fin, pedido):
    # valores gravados muito acima de qtd x preco (ex.: orcamento em aberto de R$ 18 tri) distorcem as somas
    absurdo = nao_fin["VALOR_LIQUIDO"] > 100 * (nao_fin["QUANTIDADE"] * nao_fin["PRECO_UNIT"]).clip(lower=1)
    fora = nao_fin[absurdo]
    nf = nao_fin[~absurdo].assign(Situação=lambda d: d["TIPO_OPERACAO"].map(NAO_FINALIZADO))
    ped = nf.groupby(CHAVE_PEDIDO + ["Situação"]).agg(Data=("Data", "first"), Valor=("VALOR_LIQUIDO", "sum"),
                                                     Itens=("NUMITEM", "size")).reset_index()
    total_ped = len(pedido) + len(ped)

    tipos = ped.groupby("Situação").agg(Pedidos=("Valor", "size"), Itens=("Itens", "sum"),
                                        Valor=("Valor", "sum"), Mediana=("Valor", "median"),
                                        Desde=("Data", "min"), Até=("Data", "max"))
    tipos["% de todos os pedidos"] = tipos["Pedidos"] / total_ped
    tipos["Desde"] = tipos["Desde"].dt.strftime("%m/%Y")
    tipos["Até"] = tipos["Até"].dt.strftime("%m/%Y")
    tipos = tipos.reindex([s for s in NAO_FINALIZADO.values() if s in tipos.index]).reset_index()

    ordem = [s for s in NAO_FINALIZADO.values() if s in set(ped["Situação"])]
    ano = ped.groupby([ped["Data"].dt.year, "Situação"]).size().unstack(fill_value=0).reindex(columns=ordem)
    ano["Total não finalizados"] = ano.sum(axis=1)
    ano["Finalizados"] = pedido.groupby(pedido["Data"].dt.year).size()
    ano["% não finalizados"] = ano["Total não finalizados"] / (ano["Total não finalizados"] + ano["Finalizados"])
    ano = ano.fillna(0).reset_index().rename(columns={"Data": "Ano"})

    cat = (nf[nf["TIPO_OPERACAO"].isin(["cancelado", "devolucao_venda"])]
           .groupby(["CATEGORIA", "Situação"])["VALOR_LIQUIDO"].sum().unstack(fill_value=0))
    cat["Total"] = cat.sum(axis=1)
    cat = cat.sort_values("Total", ascending=False).head(12).reset_index().rename(columns={"CATEGORIA": "Categoria"})

    return f"""
<section id="{px}naofin"><h2>7. Pedidos não finalizados</h2>
<p class="sub">Pedidos que não viraram venda paga, por qualquer motivo. Ficam fora de todos os totais do relatório e
aparecem só aqui, para contagem. Valor = o que estava no pedido (não é receita). {num(len(fora))} item(ns) com valor
gravado mais de 100× acima de quantidade × preço ficaram fora das somas: {esc("; ".join(
        f"{NAO_FINALIZADO[r.TIPO_OPERACAO]} pedido {r.CODORCAMENTO} ({brl(r.VALOR_LIQUIDO)})"
        for r in fora.itertuples())) or "nenhum"}.</p>
{tabela(tipos, {"Pedidos": num, "Itens": num, "Valor": brl, "Mediana": lambda v: brl(v, 2),
                "% de todos os pedidos": lambda v: pct(v, 2)})}
<h3>Por ano (quantidade de pedidos)</h3>
{tabela(ano, {**{c: num for c in ordem}, "Total não finalizados": num, "Finalizados": num,
              "% não finalizados": lambda v: pct(v, 2), "Ano": str})}
<h3>Categorias com mais valor cancelado ou devolvido</h3>
{tabela(cat, {c: brl for c in cat.columns if c != "Categoria"})}
</section>"""


# ---------------------------------------------------------------- HTML

CSS = """
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--s1:#2a78d6;--s1soft:#9ec5f4;--up:#006300;--down:#d03b3b}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;
--ink:#fff;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--s1:#3987e5;
--s1soft:#184f95;--up:#0ca30c;--down:#e66767}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#fff;--ink2:#c3c2b7;--muted:#898781;
--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--s1:#3987e5;--s1soft:#184f95;--up:#0ca30c;--down:#e66767}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header,main{max-width:1180px;margin:0 auto;padding:0 16px}
header{padding-top:32px}h1{font-size:26px;margin:0 0 4px}
.barra{position:sticky;top:0;z-index:5;background:var(--page);padding:10px 0 6px;border-bottom:1px solid var(--border)}
.visoes{display:inline-flex;border:1px solid var(--border);border-radius:10px;overflow:hidden}
.visoes button{font:inherit;background:var(--surface);color:var(--ink2);border:0;padding:7px 16px;cursor:pointer}
.visoes button+button{border-left:1px solid var(--border)}
.visoes button[aria-pressed="true"]{background:var(--s1);color:#fff;font-weight:600}
nav{display:flex;gap:16px;flex-wrap:wrap;margin:10px 0 0}nav a{color:var(--s1);text-decoration:none}
section{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:20px 24px;margin:20px 0;
scroll-margin-top:110px}
h2{font-size:20px;margin:0 0 8px}h3{font-size:15px;margin:22px 0 6px}
.sub{color:var(--ink2);margin:0 0 10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:12px 0}
.tile{border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.tl{color:var(--ink2);font-size:13px}.tv{font-size:24px;font-weight:600;margin:2px 0}.ts{color:var(--muted);font-size:12px}
.up{color:var(--up);font-weight:600}.down{color:var(--down);font-weight:600}
.duas{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:24px}
@media (max-width:520px){.duas{grid-template-columns:1fr}section{padding:16px}}
.tw{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%;font-size:13px}
th{text-align:left;color:var(--ink2);font-weight:600;border-bottom:1px solid var(--axis);padding:6px 8px;white-space:nowrap}
td{border-bottom:1px solid var(--grid);padding:5px 8px}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
details{margin:6px 0}summary{cursor:pointer;color:var(--s1);padding:4px 0}
.viz{width:100%;height:auto;display:block}
.viz .grid{stroke:var(--grid);stroke-width:1}.viz .axis{stroke:var(--axis);stroke-width:1}
.viz .tick{fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
.viz .lbl{fill:var(--ink2);font-size:12px}.viz .val{fill:var(--ink2);font-size:11px;font-variant-numeric:tabular-nums}
.viz .bar{fill:var(--s1)}.viz .bar.parcial{fill:var(--s1soft)}
.viz .line{fill:none;stroke:var(--s1);stroke-width:2;stroke-linejoin:round}
.viz .dot,.viz .cross{opacity:0}.viz .dot{fill:var(--s1);stroke:var(--surface);stroke-width:2}
.viz .cross{stroke:var(--axis);stroke-width:1}
.viz .pt:hover .dot,.viz .pt:hover .cross{opacity:1}
.viz .hit{fill:transparent;cursor:default}.viz .hit:hover{fill:var(--grid);fill-opacity:.35}
.viz .pt .hit:hover{fill:transparent}
#tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--border);
border-radius:8px;padding:6px 10px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.15);display:none;max-width:320px;z-index:9}
footer{color:var(--muted);font-size:12px;text-align:center;padding:8px 16px 32px}
"""

JS = """
const tip=document.getElementById('tip');
document.addEventListener('mousemove',e=>{const t=e.target.closest('[data-tip]');
if(!t){tip.style.display='none';return}tip.textContent=t.dataset.tip;tip.style.display='block';
const w=tip.offsetWidth;tip.style.left=Math.min(e.clientX+14,innerWidth-w-8)+'px';tip.style.top=(e.clientY+14)+'px'});
function mostrar(v){
  document.querySelectorAll('.visao').forEach(d=>d.hidden=d.dataset.v!==v);
  document.querySelectorAll('.visoes button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.v===v));
  document.querySelectorAll('nav a').forEach(a=>a.href='#'+v+'-'+a.dataset.sec);
  try{localStorage.setItem('aed_visao',v)}catch(e){}
}
document.querySelectorAll('.visoes button').forEach(b=>b.addEventListener('click',()=>mostrar(b.dataset.v)));
let ini='t';try{ini=localStorage.getItem('aed_visao')||'t'}catch(e){}
mostrar(document.querySelector('.visao[data-v="'+ini+'"]')?ini:'t');
"""

SECOES_NAV = [("visao", "Visão geral"), ("perfil", "Perfil das colunas"), ("qualidade", "Qualidade"),
              ("faturamento", "Faturamento"), ("produtos", "Produtos"), ("clientes", "Clientes"),
              ("naofin", "Não finalizados")]


def gerar_visao(chave, rotulo, loja, t):
    tv = filtrar(t, loja)
    vendas, nao_fin = separar(tv)
    pedido = montar_pedidos(vendas)
    px = f"{chave}-"
    secoes = [
        secao_visao_geral(px, tv, vendas),
        secao_perfil_colunas(px, tv, vendas),
        secao_qualidade(px, tv, vendas, pedido),
        secao_faturamento(px, pedido, nao_fin, loja),
        secao_produtos(px, vendas),
        secao_clientes(px, pedido, tv["dim_clientes"]),
        secao_nao_finalizados(px, nao_fin, pedido),
    ]
    print(f"  {rotulo}: {brl(vendas['VALOR_LIQUIDO'].sum(), 2)} em {num(len(pedido))} pedidos finalizados")
    cab = (f'<p class="sub">{esc(rotulo)}: vendas de {vendas["Data"].min():%d/%m/%Y} a '
           f'{vendas["Data"].max():%d/%m/%Y}.</p>')
    return f'<div class="visao" data-v="{chave}">{cab}{"".join(secoes)}</div>'


def main():
    t = carregar()
    visoes = "".join(gerar_visao(c, r, lj, t) for c, r, lj in VISOES)
    botoes = "".join(f'<button type="button" data-v="{c}" aria-pressed="false">{esc(r)}</button>'
                     for c, r, _ in VISOES)
    nav = "".join(f'<a href="#t-{s}" data-sec="{s}">{esc(r)}</a>' for s, r in SECOES_NAV)
    doc = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Análise Exploratória (ETL v2)</title>
<style>{CSS}</style></head><body>
<header><h1>Análise Exploratória (ETL v2)</h1>
<p class="sub">Profiling e AED das tabelas de saida_etl_v2. Totais só com pedidos finalizados.
Gerado em {datetime.now():%d/%m/%Y %H:%M}.</p>
<div class="barra"><div class="visoes" role="group" aria-label="Visão">{botoes}</div><nav>{nav}</nav></div>
</header><main>{visoes}</main>
<footer>Fonte: fact_vendas, fact_outras_operacoes, dim_clientes, dim_produtos, dim_lojas, dim_status,
conferencia_por_ano, conferencia_pedidos_divergentes, ocorrencias_para_revisar (etl_papelaria_v2.py)</footer>
<div id="tip"></div><script>{JS}</script></body></html>"""
    SAIDA.write_text(doc, encoding="utf-8")
    print(f"salvo: {SAIDA}")


if __name__ == "__main__":
    main()
