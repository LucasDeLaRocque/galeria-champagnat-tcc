#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
etl_papelaria_v2.py  --  base unificada e auditada (Firebird cru + consulta aos relatorios)

Nao altera nenhum arquivo de origem. Le os CSVs crus desta pasta e, SOMENTE
PARA CONSULTA, a pasta ../tabelasRelatorios/saida_relatorios. Grava tudo em
./saida_etl_v2/.

Correcoes em relacao ao etl_papelaria.py (v1):
 1. TIPO_OPERACAO vem do STATUS/CFOP do PEDIDO, nao do item. Nas devolucoes
    de venda (pedido CFOP 1202/2202, STATUS 3) os itens mantem CFOP 5102, entao
    a v1 contava ~4.550 devolucoes (~R$ 510 mil) como VENDA.
 2. Inclui as vendas finalizadas que estao em ORCTEMP/ITEMSPRODTEMP (STATUS 1,
    com nota fiscal) e nao em ORCAMENTOS/ITEMSPROD. Os relatorios do SoftSystem
    ja contam essas vendas; a v1 nao.
 3. CANCELAMENTOMESA nao tira mais o item da venda: o TOTAL do pedido e sempre
    a soma de todos os itens gravados (conferido em 100% dos pedidos), entao o
    item registrado ali foi efetivamente pago. Vira so coluna informativa.
 4. Textos com acento corrompido (caractere U+FFFD) sao corrigidos com o
    texto correto dos relatorios (produto, grupo, cliente).
 5. Categoria: cadastro (GRUPOS) quando existe; senao, a classificacao por
    palavra-chave feita na consolidacao dos relatorios; senao, inferida pelo
    fornecedor do produto (editoras -> LIVROS etc.) (coluna CATEGORIA_ORIGEM
    diz de onde veio).
 6. DATA unica com hora (= "Data Status" dos relatorios), no formato 12/14/2016 09:43:55.
    7. CPF/CNPJ do cliente: cadastro; senao o CPF digitado na nota (CGCCONSUMIDOR).
 8. Nenhuma linha suspeita e apagada: tudo vira FLAG_* para decidir no
    dashboard. O relatorio de qualidade explica cada flag.
"""
import re, time, unicodedata
from pathlib import Path
import numpy as np
import pandas as pd

PASTA = Path(__file__).resolve().parent
REL = PASTA.parent / "tabelasRelatorios" / "saida_relatorios"
SAIDA = PASTA / "saida_etl_v2"
SAIDA.mkdir(exist_ok=True)
SUF = "_202609231136.csv"
T0 = time.time()
LOG = []
def log(s=""):
    print(s, flush=True); LOG.append(str(s))

def ler(nome, cols=None):
    f = PASTA / f"{nome}{SUF}"
    if cols:
        h = pd.read_csv(f, nrows=0).columns
        cols = [c for c in cols if c in h]
    return pd.read_csv(f, usecols=cols, low_memory=False)

LOJAS = {1: "Loja 1 - Silvestre R. da Silva ME", 2: "Loja 2 - Galeria Champagnat (EIRELI)"}
STATUS_DESC = {  # inferido cruzando STATUS x CFOP do pedido
    0: "indefinido", 1: "venda finalizada", 2: "devolucao a fornecedor / remessa",
    3: "devolucao de venda", 4: "orcamento em aberto (nao virou venda)",
    8: "outra entrada (CFOP 2949)", 9: "venda cancelada",
    10: "devolucao a fornecedor cancelada", 11: "devolucao de venda cancelada",
    14: "remessa / bonificacao", 15: "remessa cancelada",
}
def tipo_operacao(status, cfop):
    if status == 1 and cfop in (5102, 6102, 5405): return "venda"
    if status == 3: return "devolucao_venda"
    if status in (9, 11, 10, 15): return "cancelado"
    if status == 4: return "orcamento_aberto"
    if cfop in (5202, 6202): return "devolucao_compra"
    return "remessa_outra"

def sem_acento(s):
    s = unicodedata.normalize("NFKD", str(s))
    return "".join(ch for ch in s if not unicodedata.combining(ch))
def norm_desc(s):
    s = sem_acento(s).upper().replace("�", "")
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

# ---------------------------------------------------------------- 1. leitura
log("=== 1. Leitura ===")
C_ORC = ["LOJA","CODORCAMENTO","DATA","HORA","DATASTATUS","CGC","CGCCONSUMIDOR","TOTAL","STATUS","CFOP","DATACANCELAMENTO",
         "MOTIVOCANCELAMENTO","NUMERONOTA","OPERADOR","CODCONDPAG","CODTIPOPAG"]
C_IT = ["LOJA","CODORCAMENTO","NUMITEM","CODPRODUTO","DESCRICAO","QUANTIDADE","PRECO","PRECOCUSTO",
        "PRECOTABELA","DESCONTO","TOTALLIQUIDO","CFOP"]
orc = ler("ORCAMENTOS", C_ORC).assign(ORIGEM_TABELA="ORCAMENTOS")
orct = ler("ORCTEMP", C_ORC).assign(ORIGEM_TABELA="ORCTEMP")
it = ler("ITEMSPROD", C_IT); itt = ler("ITEMSPRODTEMP", C_IT)
log(f"  ORCAMENTOS {len(orc):,} | ORCTEMP {len(orct):,} | ITEMSPROD {len(it):,} | ITEMSPRODTEMP {len(itt):,}")
k = lambda d: list(zip(d.LOJA, d.CODORCAMENTO))
sobrepostos = pd.Series(k(orct)).isin(set(k(orc))).sum()
log(f"  pedidos presentes nas duas tabelas (ORCAMENTOS e ORCTEMP): {sobrepostos}")
ped = pd.concat([orc, orct], ignore_index=True)
itens = pd.concat([it, itt], ignore_index=True)
log(f"  duplicidade de chave pedido (LOJA+CODORCAMENTO) apos unir: {ped.duplicated(['LOJA','CODORCAMENTO']).sum()}")
log(f"  duplicidade de chave item (LOJA+CODORCAMENTO+NUMITEM): {itens.duplicated(['LOJA','CODORCAMENTO','NUMITEM']).sum()}")
log(f"  linhas de item 100% identicas: {itens.duplicated().sum()}")

produtos = ler("PRODUTOS", ["CODPRODUTO","DESCRICAO","CODGRUPO","PRECO","INATIVO","CODBARRAS","DATACADASTRO","CODFORNECEDOR"])
grupos = ler("GRUPOS", ["CODGRUPO","GRUPO"])
clientes = ler("CLIENTES", ["CGC","RAZAOSOCIAL","NOMEFANTASIA","ENDERECO","BAIRRO","CIDADE","UF","CEP","DDD","FONE",
                             "CELULAR","EMAIL","SEXO","DATACADASTRO","DATAATUALIZACAO","OPERADOR"])
fornecedores = ler("FORNECEDORES", ["CODFORNECEDOR","CGC","RAZAOSOCIAL"])
condpag = ler("CONDPAG", ["CODCONDPAG","DESCRICAO"]).drop_duplicates("CODCONDPAG")
nf = ler("NOTAFISCAL", ["LOJA","CODORCAMENTO","NUMERONOTA","CANCELADA"])
cm = ler("CANCELAMENTOMESA", ["LOJA","CODORCAMENTO","CODPRODUTO"])

# relatorios (somente leitura)
rel_it = pd.read_csv(REL / "fact_vendas_item 2.csv", low_memory=False,
                     usecols=["Cod Orçamento","Cod Produto","Descrição","Total Vendido (Com Desc. e EF)"])
rel_cat = pd.read_csv(REL / "dim_produto_categoria.csv")
rel_cli = pd.read_csv(REL / "dim_clientes.csv", low_memory=False, usecols=["CPF/CNPJ","Razão Social","Nome Fantasia"])
log(f"  relatorios (consulta): {len(rel_it):,} itens, {len(rel_cat):,} produtos, {len(rel_cli):,} clientes")

# ------------------------------------------------- 2. correcao de texto (acentos)
log("\n=== 2. Correcao de acentos corrompidos (usando texto dos relatorios) ===")
desc_rel = (rel_it.dropna(subset=["Cod Produto","Descrição"])
            .assign(c=lambda d: d["Cod Produto"].astype(int))
            .groupby("c")["Descrição"].agg(lambda s: s.value_counts().index[0]))
ruim = produtos.DESCRICAO.astype(str).str.contains("�")
produtos["DESCRICAO_CORRIGIDA"] = produtos.DESCRICAO
fix = ruim & produtos.CODPRODUTO.isin(desc_rel.index)
produtos.loc[fix, "DESCRICAO_CORRIGIDA"] = produtos.loc[fix, "CODPRODUTO"].map(desc_rel)
# os que o relatorio nao cobre: remove o caractere quebrado
produtos["DESCRICAO_CORRIGIDA"] = produtos.DESCRICAO_CORRIGIDA.astype(str).str.replace("�", "?", regex=False)
log(f"  produtos com acento quebrado: {ruim.sum()} | corrigidos pelo relatorio: {fix.sum()} | restantes (marcados com '?'): {(ruim & ~fix).sum()}")

nomes_grupo_rel = set(rel_cat.Grupo_Produto.dropna())
def corrige_grupo(g):
    if "�" not in str(g): return g
    pad = re.compile("^" + re.escape(str(g)).replace("�", ".") + "$")
    cand = [n for n in nomes_grupo_rel if pad.match(n)]
    return cand[0] if cand else str(g).replace("�", "?")
grupos["GRUPO"] = grupos.GRUPO.map(corrige_grupo)
log(f"  grupos corrigidos: {sorted(g for g in grupos.GRUPO if any(ch in g for ch in 'ÁÉÍÓÚÃÕÇÂÊ'))}")

rel_cli["CGC"] = pd.to_numeric(rel_cli["CPF/CNPJ"], errors="coerce")
nome_rel = rel_cli.dropna(subset=["CGC"]).drop_duplicates("CGC").set_index("CGC")
ruimc = clientes.RAZAOSOCIAL.astype(str).str.contains("�")
clientes["NOME_CLIENTE"] = clientes.RAZAOSOCIAL
fixc = ruimc & clientes.CGC.isin(nome_rel.index)
clientes.loc[fixc, "NOME_CLIENTE"] = clientes.loc[fixc, "CGC"].map(nome_rel["Razão Social"])
log(f"  clientes com acento quebrado: {ruimc.sum()} | corrigidos: {fixc.sum()}")

# ------------------------------------------------- 3. dimensao produto + categoria
log("\n=== 3. Produtos: categoria e cadastro duplicado ===")
produtos = produtos.merge(grupos.drop_duplicates("CODGRUPO"), on="CODGRUPO", how="left")
cat_rel = rel_cat.dropna(subset=["Cod Produto"]).assign(CODPRODUTO=lambda d: d["Cod Produto"].astype(int)).set_index("CODPRODUTO")["Grupo_Produto"]
produtos["CATEGORIA"] = produtos.GRUPO
produtos["CATEGORIA_ORIGEM"] = np.where(produtos.GRUPO.notna(), "cadastro", None)
sem = produtos.CATEGORIA.isna() & produtos.CODPRODUTO.map(cat_rel).notna()
produtos.loc[sem, "CATEGORIA"] = produtos.loc[sem, "CODPRODUTO"].map(cat_rel)
produtos.loc[sem, "CATEGORIA_ORIGEM"] = "palavra_chave_relatorio"
# 3b. ainda sem categoria: infere pelo fornecedor padrao do produto
#     (a) fornecedor cujos produtos ja categorizados sao >=80% de uma so categoria (min. 5 produtos)
#     (b) fornecedor que e editora/distribuidora de livros pelo nome -> LIVROS
fo = fornecedores.assign(RS=fornecedores.RAZAOSOCIAL.astype(str).map(sem_acento).str.upper())
ja = produtos[produtos.CATEGORIA.notna()]
dom = ja.groupby("CODFORNECEDOR").CATEGORIA.agg(lambda s: (s.value_counts(normalize=True).index[0], s.value_counts(normalize=True).iloc[0], len(s)))
cat_forn = {f: c for f, (c, pct, n) in dom.items() if pct >= 0.8 and n >= 5}
livr = set(fo[fo.RS.str.contains(r"EDITOR|LIVR|SANTILLANA|MACMILLAN|PEARSON|OXFORD|CAMBRIDGE|RICHMOND|DISAL")].CODFORNECEDOR)
falta = produtos.CATEGORIA.isna()
inf = produtos.CODFORNECEDOR.map(cat_forn)
inf = inf.where(inf.notna(), np.where(produtos.CODFORNECEDOR.isin(livr), "LIVROS", None))
m3 = falta & inf.notna()
produtos.loc[m3, "CATEGORIA"] = inf[m3]
produtos.loc[m3, "CATEGORIA_ORIGEM"] = "inferida_fornecedor"
log(f"  categorias inferidas pelo fornecedor: {m3.sum()} produtos -> {produtos[m3].CATEGORIA.value_counts().head(6).to_dict()}")
produtos["CATEGORIA"] = produtos.CATEGORIA.fillna("SEM CATEGORIA")
produtos["CATEGORIA_ORIGEM"] = produtos.CATEGORIA_ORIGEM.fillna("sem_categoria")
log(f"  origem da categoria: {produtos.CATEGORIA_ORIGEM.value_counts().to_dict()}")
conf = produtos[produtos.CATEGORIA_ORIGEM == "cadastro"]
disc = (conf.CODPRODUTO.map(cat_rel).map(norm_desc) != conf.CATEGORIA.map(norm_desc)).sum()
log(f"  produtos com categoria de cadastro diferente da do relatorio: {disc}")

produtos["_N"] = produtos.DESCRICAO_CORRIGIDA.map(norm_desc)
produtos["FLAG_DESCRICAO_DUPLICADA"] = produtos.duplicated("_N", keep=False) & (produtos._N != "")
cb = produtos.CODBARRAS.astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
cbv = ~cb.isin(["nan", "", "0"])
produtos["FLAG_CODBARRAS_DUPLICADO"] = cbv & cb.duplicated(keep=False) & cbv
log(f"  produtos com descricao identica a outro codigo: {produtos.FLAG_DESCRICAO_DUPLICADA.sum()} "
    f"({produtos[produtos.FLAG_DESCRICAO_DUPLICADA]._N.nunique()} descricoes)")
log(f"  produtos com codigo de barras repetido: {produtos.FLAG_CODBARRAS_DUPLICADO.sum()}")

# ------------------------------------------------- 4. pedido: tipo, cliente, NF
log("\n=== 4. Pedidos: tipo de operacao pelo STATUS/CFOP do pedido ===")
# DATA = DATASTATUS: e exatamente o "Data Status" dos relatorios do SoftSystem (conferido em 100% dos pedidos)
ped["DATA"] = pd.to_datetime(ped.DATASTATUS, errors="coerce").dt.floor("s")
ped["DATAHORA"] = pd.to_datetime(ped.HORA, errors="coerce")
ped["TIPO_OPERACAO"] = [tipo_operacao(s, c) for s, c in zip(ped.STATUS, ped.CFOP)]
ped["STATUS_DESCRICAO"] = ped.STATUS.map(STATUS_DESC).fillna("desconhecido") + " (inferido)"
log("  pedidos por tipo x origem:")
for (tp, og), n in ped.groupby(["TIPO_OPERACAO", "ORIGEM_TABELA"]).size().items():
    log(f"    {tp:18s} {og:10s} {n:>8,}")
nfc = nf[nf.CANCELADA.astype(str).str.upper().eq("T")]
ped["NF_CANCELADA"] = pd.Series(k(ped)).isin(set(zip(nfc.LOJA, nfc.CODORCAMENTO))).values & \
    pd.Series(list(zip(ped.LOJA, ped.NUMERONOTA))).isin(set(zip(nfc.LOJA, nfc.NUMERONOTA))).values
ped = ped.merge(condpag.rename(columns={"DESCRICAO": "CONDICAO_PAGAMENTO"}), on="CODCONDPAG", how="left")
ped["CGC"] = pd.to_numeric(ped.CGC, errors="coerce").fillna(0).astype("int64")

def dv_cpf(x):
    x = x.zfill(11)
    if x == x[0]*11: return False
    for i in (9, 10):
        if (sum(int(x[j])*((i+1)-j) for j in range(i))*10) % 11 % 10 != int(x[i]): return False
    return True
def dv_cnpj(x):
    x = x.zfill(14)
    if x == x[0]*14: return False
    w1 = [5,4,3,2,9,8,7,6,5,4,3,2]
    for w, p in ((w1, 12), ([6]+w1, 13)):
        d = 11 - sum(int(a)*b for a, b in zip(x[:p], w)) % 11
        if (0 if d >= 10 else d) != int(x[p]): return False
    return True
def classifica_doc(v):
    """devolve (tipo, digitos com zeros a esquerda) para CPF/CNPJ"""
    s = re.sub(r"\D", "", str(v).split(".")[0]) if pd.notna(v) else ""
    s = s.lstrip("0")
    if s == "": return "consumidor_final", ""
    if len(s) <= 11 and dv_cpf(s): return "cpf", s.zfill(11)
    if len(s) <= 14 and dv_cnpj(s): return "cnpj", s.zfill(14)
    return "documento_invalido", s.zfill(11 if len(s) <= 11 else 14)
def tipo_doc(v): return classifica_doc(v)[0]
def fmt_doc(d):
    if len(d) == 11: return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14: return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return d
cad = {v: classifica_doc(v) for v in ped.CGC.unique()}
con = {v: classifica_doc(v) for v in ped.CGCCONSUMIDOR.dropna().unique()}
t_cad = ped.CGC.map(lambda v: cad[v])
t_con = ped.CGCCONSUMIDOR.map(lambda v: con.get(v, ("consumidor_final", "")) if pd.notna(v) else ("consumidor_final", ""))
usa_cad = t_cad.map(lambda t: t[0] != "consumidor_final")
usa_con = ~usa_cad & t_con.map(lambda t: t[0] in ("cpf", "cnpj"))
ped["CPF_CNPJ"] = np.where(usa_cad, t_cad.map(lambda t: t[1]), np.where(usa_con, t_con.map(lambda t: t[1]), ""))
ped["TIPO_CLIENTE"] = np.where(usa_cad, t_cad.map(lambda t: t[0]), np.where(usa_con, t_con.map(lambda t: t[0]), "consumidor_final"))
ped["CPF_ORIGEM"] = np.select([usa_cad, usa_con], ["cadastro_cliente", "cpf_na_nota"], "nao_identificado")
log(f"  identificacao do cliente nos pedidos: {ped.CPF_ORIGEM.value_counts().to_dict()}")
log(f"  CPFs na nota invalidos (digito verificador errado, ignorados): {sum(1 for t in con.values() if t[0]=='documento_invalido')}")
clientes["CPF_CNPJ"] = clientes.CGC.map(lambda v: classifica_doc(v)[1])
cli = clientes.drop_duplicates("CPF_CNPJ")
ped = ped.merge(cli[["CPF_CNPJ","NOME_CLIENTE","CIDADE","UF","SEXO"]], on="CPF_CNPJ", how="left")
ped.loc[ped.CPF_ORIGEM.eq("nao_identificado"), ["NOME_CLIENTE","CPF_CNPJ"]] = ["CONSUMIDOR FINAL", ""]
ped.loc[ped.CPF_ORIGEM.eq("cpf_na_nota") & ped.NOME_CLIENTE.isna(), "NOME_CLIENTE"] = "CONSUMIDOR (CPF NA NOTA)"
forn = {classifica_doc(v)[1] for v in fornecedores.CGC.dropna()} - {""}
ped["CLIENTE_E_FORNECEDOR"] = ped.CPF_CNPJ.isin(forn)

# pedidos "gemeos": mesma loja, mesmo minuto, mesmo cliente, mesmo valor e mesmos itens
sig = (itens.assign(s=itens.CODPRODUTO.astype(str)+"x"+itens.QUANTIDADE.astype(str))
       .groupby(["LOJA","CODORCAMENTO"]).s.agg(lambda v: "|".join(sorted(v))).rename("_SIG"))
ped = ped.join(sig, on=["LOJA","CODORCAMENTO"])
ped["_MIN"] = ped.DATAHORA.dt.floor("min")
vend = ped.TIPO_OPERACAO.eq("venda")
gem = vend & ped.duplicated(["LOJA","_MIN","CGC","TOTAL","_SIG"], keep=False)
# com NF propria e distinta em cada um = foram vendas separadas de fato (ex.: 2 pais comprando o mesmo kit)
nf_ok = pd.to_numeric(ped.NUMERONOTA, errors="coerce").fillna(0) > 0
ped["FLAG_PEDIDO_GEMEO"] = gem
ped["FLAG_POSSIVEL_DUPLICIDADE"] = gem & ~nf_ok
log(f"  pedidos-gemeos (mesmo minuto/cliente/valor/itens): {gem.sum():,} | destes sem nota fiscal (possivel lancamento duplo): {ped.FLAG_POSSIVEL_DUPLICIDADE.sum():,}")
cross = ped[vend & ped.LOJA.eq(1)].merge(ped[vend & ped.LOJA.eq(2)], on=["_MIN","CGC","TOTAL","_SIG"])
log(f"  mesma venda lancada nas DUAS lojas (mesmo minuto/cliente/valor/itens): {len(cross)}")
ped["FLAG_DUPLICADA_ENTRE_LOJAS"] = False
for _, r in cross.iterrows():
    ped.loc[(ped.LOJA == 2) & (ped.CODORCAMENTO == r.CODORCAMENTO_y), "FLAG_DUPLICADA_ENTRE_LOJAS"] = True

# ------------------------------------------------- 5. itens
log("\n=== 5. Itens: juncao, sinal e checagens ===")
fact = itens.merge(ped.drop(columns=["CFOP","CGC","CGCCONSUMIDOR","HORA","DATASTATUS"]), on=["LOJA","CODORCAMENTO"], how="left", validate="many_to_one")
log(f"  itens sem pedido: {fact.DATA.isna().sum()}")
tot = fact.groupby(["LOJA","CODORCAMENTO"]).agg(s=("TOTALLIQUIDO","sum"), t=("TOTAL","first"))
log(f"  pedidos em que TOTAL != soma dos itens (> R$0,05): {((tot.s-tot.t).abs()>0.05).sum()} de {len(tot):,}")
fact = fact.merge(produtos[["CODPRODUTO","DESCRICAO_CORRIGIDA","CATEGORIA","CATEGORIA_ORIGEM","INATIVO",
                            "FLAG_DESCRICAO_DUPLICADA","_N"]], on="CODPRODUTO", how="left")
log(f"  itens sem produto no cadastro: {fact.CATEGORIA.isna().sum()}")

fact["SINAL"] = np.where(fact.TIPO_OPERACAO.eq("devolucao_venda"), -1, 1)
fact["VALOR_BRUTO"] = (fact.QUANTIDADE * fact.PRECO).round(2)
fact["VALOR_LIQUIDO"] = fact.TOTALLIQUIDO
fact["DESCONTO_VALOR"] = (fact.QUANTIDADE * fact.PRECO - fact.VALOR_LIQUIDO).round(4)
fact["CUSTO_TOTAL"] = fact.QUANTIDADE * fact.PRECOCUSTO
fact["MARGEM_VALOR"] = fact.VALOR_LIQUIDO - fact.CUSTO_TOTAL
fact["QTD_LIQ"] = fact.QUANTIDADE * fact.SINAL
fact["VALOR_LIQ"] = fact.VALOR_LIQUIDO * fact.SINAL
fact["CUSTO_LIQ"] = fact.CUSTO_TOTAL * fact.SINAL

# codigo unificado: mesma descricao normalizada -> codigo mais vendido
vendas_cod = fact[fact.TIPO_OPERACAO.eq("venda")].groupby("CODPRODUTO").QUANTIDADE.sum()
produtos["_VOL"] = produtos.CODPRODUTO.map(vendas_cod).fillna(0)
canon = (produtos[produtos._N != ""].sort_values(["_N","_VOL","CODPRODUTO"], ascending=[True, False, False])
         .drop_duplicates("_N").set_index("_N").CODPRODUTO)
produtos["COD_PRODUTO_UNIFICADO"] = produtos._N.map(canon).fillna(produtos.CODPRODUTO).astype("int64")
fact["COD_PRODUTO_UNIFICADO"] = fact.CODPRODUTO.map(produtos.set_index("CODPRODUTO").COD_PRODUTO_UNIFICADO)

# flags de item
v = fact.TIPO_OPERACAO.isin(["venda", "devolucao_venda"])
fact["FLAG_PRECO_ZERO"] = fact.PRECO.eq(0)
fact["FLAG_SEM_CUSTO"] = fact.PRECOCUSTO.eq(0)
# custo mais que o dobro do preco de venda = custo cadastrado provavelmente da CAIXA/pacote, nao da unidade vendida
fact["FLAG_CUSTO_INCONSISTENTE"] = (fact.PRECOCUSTO > 2 * fact.PRECO) & (fact.PRECO > 0)
fact["FLAG_ABAIXO_DO_CUSTO"] = (fact.VALOR_LIQUIDO < fact.CUSTO_TOTAL - 0.01) & ~fact.FLAG_SEM_CUSTO & ~fact.FLAG_CUSTO_INCONSISTENTE
fact["MARGEM_CONFIAVEL"] = ~(fact.FLAG_SEM_CUSTO | fact.FLAG_CUSTO_INCONSISTENTE | fact.FLAG_PRECO_ZERO)
fact["FLAG_ACRESCIMO_NO_PRECO"] = fact.DESCONTO_VALOR < -0.05
fact["FLAG_QTD_FRACIONADA"] = (fact.QUANTIDADE % 1) != 0
med_q = fact[v].groupby("CODPRODUTO").QUANTIDADE.median()
fact["FLAG_QTD_ATIPICA"] = v & (fact.QUANTIDADE >= 50) & (fact.QUANTIDADE > 20 * fact.CODPRODUTO.map(med_q).fillna(1))
fact["ANO"] = fact.DATA.dt.year
med_p = fact[v & (fact.PRECO > 0)].groupby(["CODPRODUTO","ANO"]).PRECO.median().rename("_MP")
fact = fact.join(med_p, on=["CODPRODUTO","ANO"])
fact["FLAG_PRECO_ATIPICO"] = v & (fact.PRECO > 0) & ((fact.PRECO > 3*fact._MP) | (fact.PRECO < fact._MP/3))
cols_ident = ["LOJA","CODORCAMENTO","CODPRODUTO","QUANTIDADE","PRECO","TOTALLIQUIDO"]
fact["FLAG_ITEM_REPETIDO_NO_PEDIDO"] = fact.duplicated(cols_ident, keep=False)
fact["FLAG_SEM_CATEGORIA"] = fact.CATEGORIA.eq("SEM CATEGORIA")
cmk = set(zip(cm.LOJA, cm.CODORCAMENTO, cm.CODPRODUTO))
fact["TEVE_CANCELAMENTO_NO_CAIXA"] = pd.Series(list(zip(fact.LOJA, fact.CODORCAMENTO, fact.CODPRODUTO))).isin(cmk).values

# ------------------------------------------------- 6. conferencia com os relatorios de vendas (pedido a pedido)
log("\n=== 6. Conferencia pedido a pedido com os relatorios 'Vendas' do SoftSystem (as 2 lojas) ===")
def brl(x):
    x = str(x).replace("R$", "").strip()
    if re.search(r",\d{2}$", x): x = x.replace(".", "").replace(",", ".")
    else: x = x.replace(",", "")
    return float(x)
r1 = pd.read_csv(REL / "fact_vendas_pedido.csv", low_memory=False, usecols=["Cod Orçamento","Data Status","Total Venda"])
r1["DS"] = pd.to_datetime(r1["Data Status"], format="%m/%d/%Y %H:%M:%S"); r1["LOJA"] = 1
r2 = pd.read_csv(PASTA / "referencia_relatorios" / "DadosVendasLoja2.csv", dtype=str)
r2 = r2[r2["Data Status"].notna()].copy()           # tira a linha de totalizacao
r2["Total Venda"] = r2["Total Venda"].map(brl)
r2["DS"] = pd.to_datetime(r2["Data Status"], format="%d/%m/%Y %H:%M:%S"); r2["LOJA"] = 2
rr = pd.concat([r1, r2])[["LOJA","Cod Orçamento","DS","Total Venda"]]
rr["CODORCAMENTO"] = rr["Cod Orçamento"].astype(int)
OFICIAL = {1: 18387821.91, 2: 2217525.56}   # faturamento informado pelo sistema, 2016 a 22/09/2026
for lj in (1, 2):
    log(f"  relatorio loja {lj}: {int((rr.LOJA==lj).sum()):,} pedidos, R$ {rr[rr.LOJA==lj]['Total Venda'].sum():,.2f} (oficial R$ {OFICIAL[lj]:,.2f})")
pv = fact[fact.TIPO_OPERACAO.eq("venda")].groupby(["LOJA","CODORCAMENTO"]).agg(V2=("VALOR_LIQUIDO","sum"), DATA=("DATA","first")).reset_index()
j = pv.merge(rr[["LOJA","CODORCAMENTO","DS","Total Venda"]], on=["LOJA","CODORCAMENTO"], how="outer", indicator=True)
dif = (j.V2 - j["Total Venda"]).abs()
j["CONFERE_RELATORIO"] = np.select([j._merge.eq("left_only"), j._merge.eq("right_only"), dif <= 0.01],
                                   ["fora_do_relatorio", "so_no_relatorio", "bate"], "valor_diferente")
j["DATA_BATE"] = j.DATA.eq(j.DS)
for lj in (1, 2):
    x = j[j.LOJA == lj]
    log(f"  loja {lj}: {x.CONFERE_RELATORIO.value_counts().to_dict()} | data/hora igual ao relatorio: {x[x._merge.eq('both')].DATA_BATE.mean():.2%}")
    so = x[x.CONFERE_RELATORIO.eq("so_no_relatorio")]
    for _, r in so.iterrows():
        log(f"     pedido {r.CODORCAMENTO} de {r.DS} (R$ {r['Total Venda']:,.2f}) so existe no relatorio -> vendido depois da exportacao do banco")
fact = fact.merge(j.loc[j._merge.ne("right_only"), ["LOJA","CODORCAMENTO","CONFERE_RELATORIO"]], on=["LOJA","CODORCAMENTO"], how="left")
fact["CONFERE_RELATORIO"] = fact.CONFERE_RELATORIO.fillna("nao_e_venda")
fact["ANO"] = fact.DATA.dt.year
rr["ANO"] = rr.DS.dt.year
cmp = pd.DataFrame({
    "loja1_v2_vendas": fact[(fact.LOJA == 1) & fact.TIPO_OPERACAO.eq("venda")].groupby("ANO").VALOR_LIQUIDO.sum(),
    "loja1_relatorio": rr[rr.LOJA == 1].groupby("ANO")["Total Venda"].sum(),
    "loja1_devolucoes": fact[(fact.LOJA == 1) & fact.TIPO_OPERACAO.eq("devolucao_venda")].groupby("ANO").VALOR_LIQUIDO.sum(),
    "loja2_v2_vendas": fact[(fact.LOJA == 2) & fact.TIPO_OPERACAO.eq("venda")].groupby("ANO").VALOR_LIQUIDO.sum(),
    "loja2_relatorio": rr[rr.LOJA == 2].groupby("ANO")["Total Venda"].sum(),
    "loja2_devolucoes": fact[(fact.LOJA == 2) & fact.TIPO_OPERACAO.eq("devolucao_venda")].groupby("ANO").VALOR_LIQUIDO.sum(),
}).fillna(0)
cmp["loja1_diferenca"] = cmp.loja1_v2_vendas - cmp.loja1_relatorio
cmp["loja2_diferenca"] = cmp.loja2_v2_vendas - cmp.loja2_relatorio
cmp.index = cmp.index.astype(int).astype(str); cmp.index.name = "ANO"
cmp.loc["TOTAL"] = cmp.sum()
cmp = cmp.round(2)
cmp.to_csv(SAIDA / "conferencia_por_ano.csv")
log(cmp.to_string())
j.loc[j.CONFERE_RELATORIO.ne("bate"), ["LOJA","CODORCAMENTO","CONFERE_RELATORIO","V2","Total Venda","DATA","DS"]] \
 .rename(columns={"V2": "VALOR_V2", "Total Venda": "VALOR_RELATORIO", "DATA": "DATA_V2", "DS": "DATA_RELATORIO"}) \
 .assign(DATA_V2=lambda d: d.DATA_V2.dt.strftime("%m/%d/%Y %H:%M:%S"), DATA_RELATORIO=lambda d: d.DATA_RELATORIO.dt.strftime("%m/%d/%Y %H:%M:%S")) \
 .to_csv(SAIDA / "conferencia_pedidos_divergentes.csv", index=False)

# ------------------------------------------------- 7. saida
log("\n=== 7. Gravando ===")
fact["NOME_LOJA"] = fact.LOJA.map(LOJAS)
fact = fact.rename(columns={"DESCRICAO_CORRIGIDA": "DESCRICAO_PRODUTO", "OPERADOR": "VENDEDOR",
                            "PRECO": "PRECO_UNIT", "PRECOCUSTO": "CUSTO_UNIT", "PRECOTABELA": "PRECO_TABELA",
                            "DESCONTO": "DESCONTO_PCT", "INATIVO": "PRODUTO_INATIVO",
                            "FLAG_DESCRICAO_DUPLICADA": "FLAG_PRODUTO_CADASTRO_DUPLICADO"})
ordem = ["LOJA","NOME_LOJA","ORIGEM_TABELA","CODORCAMENTO","NUMITEM","DATA",
         "STATUS","STATUS_DESCRICAO","TIPO_OPERACAO","SINAL",
         "CODPRODUTO","COD_PRODUTO_UNIFICADO","DESCRICAO_PRODUTO","CATEGORIA","CATEGORIA_ORIGEM","PRODUTO_INATIVO",
         "QUANTIDADE","PRECO_UNIT","PRECO_TABELA","CUSTO_UNIT","DESCONTO_PCT",
         "VALOR_BRUTO","DESCONTO_VALOR","VALOR_LIQUIDO","CUSTO_TOTAL","MARGEM_VALOR","QTD_LIQ","VALOR_LIQ","CUSTO_LIQ",
         "VENDEDOR","CODCONDPAG","CONDICAO_PAGAMENTO","CODTIPOPAG","NUMERONOTA","NF_CANCELADA",
         "CPF_CNPJ","CPF_ORIGEM","TIPO_CLIENTE","NOME_CLIENTE","CIDADE","UF","SEXO","CLIENTE_E_FORNECEDOR",
         "DATACANCELAMENTO","MOTIVOCANCELAMENTO","CONFERE_RELATORIO","TEVE_CANCELAMENTO_NO_CAIXA","MARGEM_CONFIAVEL"]
flags = [c for c in fact.columns if c.startswith("FLAG_")]
fact = fact[ordem + flags]
FMT = "%m/%d/%Y %H:%M:%S"   # padrao dos relatorios: 12/14/2016 09:43:55
def fmt_data(col):
    return pd.to_datetime(col, errors="coerce", format="mixed").dt.strftime(FMT)
for c in ["STATUS","COD_PRODUTO_UNIFICADO","CODCONDPAG","NUMERONOTA","CODPRODUTO","NUMITEM","SINAL"]:
    fact[c] = pd.to_numeric(fact[c], errors="coerce").round().astype("Int64")
fact = fact.sort_values(["DATA","LOJA","CODORCAMENTO","NUMITEM"])
fact["DATA"] = fact.DATA.dt.strftime(FMT)
fact["DATACANCELAMENTO"] = fmt_data(fact.DATACANCELAMENTO)
vendas = fact[fact.TIPO_OPERACAO.isin(["venda","devolucao_venda"])]
outras = fact[~fact.TIPO_OPERACAO.isin(["venda","devolucao_venda"])]
vendas.to_csv(SAIDA / "fact_vendas.csv", index=False, float_format="%.4f")  # CPF_CNPJ sai como texto (zeros a esquerda)
outras.to_csv(SAIDA / "fact_outras_operacoes.csv", index=False, float_format="%.4f")
log(f"  fact_vendas.csv: {len(vendas):,} itens ({vendas.TIPO_OPERACAO.value_counts().to_dict()})")
log(f"  fact_outras_operacoes.csv: {len(outras):,} itens ({outras.TIPO_OPERACAO.value_counts().to_dict()})")

dp = produtos.rename(columns={"DESCRICAO": "DESCRICAO_ORIGINAL", "DESCRICAO_CORRIGIDA": "DESCRICAO_PRODUTO",
                              "GRUPO": "GRUPO_CADASTRO", "INATIVO": "PRODUTO_INATIVO",
                              "FLAG_DESCRICAO_DUPLICADA": "FLAG_PRODUTO_CADASTRO_DUPLICADO"}).drop(columns=["_N","_VOL"])
dp["DATACADASTRO"] = fmt_data(dp.DATACADASTRO)
dp.to_csv(SAIDA / "dim_produtos.csv", index=False)
# dim_clientes: cadastro + CPFs digitados na nota (mesma logica da consolidacao dos relatorios)
vv = vendas[vendas.CPF_CNPJ.ne("")].copy()
vv["_DT"] = pd.to_datetime(vv.DATA, format=FMT)
agg = vv.groupby("CPF_CNPJ").agg(
    QTD_PEDIDOS=("CODORCAMENTO", lambda s: vv.loc[s.index][vv.loc[s.index].TIPO_OPERACAO.eq("venda")][["LOJA","CODORCAMENTO"]].drop_duplicates().shape[0]),
    FATURAMENTO_VENDAS=("VALOR_LIQUIDO", lambda s: s[vv.loc[s.index].TIPO_OPERACAO.eq("venda")].sum()),
    FATURAMENTO_LIQUIDO=("VALOR_LIQ", "sum"),
    PRIMEIRA_COMPRA=("_DT", "min"), ULTIMA_COMPRA=("_DT", "max"),
    LOJAS=("LOJA", lambda s: ",".join(str(int(x)) for x in sorted(s.unique()))),
    CPF_ORIGEM=("CPF_ORIGEM", "first")).reset_index()
dc = clientes.drop_duplicates("CPF_CNPJ").rename(columns={"RAZAOSOCIAL": "NOME_ORIGINAL", "NOMEFANTASIA": "NOME_FANTASIA",
                                                         "DATACADASTRO": "DATA_CADASTRO", "DATAATUALIZACAO": "DATA_ATUALIZACAO",
                                                         "OPERADOR": "OPERADOR_CADASTRO"}).drop(columns=["CGC"])
dc["ORIGEM_CLIENTE"] = "cadastro_cliente"
nota = agg[~agg.CPF_CNPJ.isin(dc.CPF_CNPJ)][["CPF_CNPJ"]].assign(NOME_CLIENTE="CONSUMIDOR (CPF NA NOTA)", ORIGEM_CLIENTE="cpf_na_nota")
dc = pd.concat([dc, nota], ignore_index=True).merge(agg.drop(columns=["CPF_ORIGEM"]), on="CPF_CNPJ", how="left")
dc["TIPO_CLIENTE"] = dc.CPF_CNPJ.map(lambda d: "consumidor_final" if d == "" else tipo_doc(d))
dc["CPF_CNPJ_FORMATADO"] = dc.CPF_CNPJ.map(fmt_doc)
dc["CLIENTE_E_FORNECEDOR"] = dc.CPF_CNPJ.isin(forn)
dc["QTD_PEDIDOS"] = dc.QTD_PEDIDOS.fillna(0).astype(int)
for c in ["FATURAMENTO_VENDAS","FATURAMENTO_LIQUIDO"]: dc[c] = dc[c].fillna(0).round(2)
for c in ["DATA_CADASTRO","DATA_ATUALIZACAO","PRIMEIRA_COMPRA","ULTIMA_COMPRA"]: dc[c] = fmt_data(dc[c])
# a linha "GALERIA / CONSUMIDOR FINAL" (documento 0) fica como o balcao sem identificacao
bal = dc.CPF_CNPJ.eq("")
ncf = vendas[vendas.CPF_ORIGEM.eq("nao_identificado")]
dc.loc[bal, ["QTD_PEDIDOS","FATURAMENTO_VENDAS","FATURAMENTO_LIQUIDO"]] = [
    ncf[ncf.TIPO_OPERACAO.eq("venda")][["LOJA","CODORCAMENTO"]].drop_duplicates().shape[0],
    round(ncf[ncf.TIPO_OPERACAO.eq("venda")].VALOR_LIQUIDO.sum(), 2), round(ncf.VALOR_LIQ.sum(), 2)]
dc = dc[["CPF_CNPJ","CPF_CNPJ_FORMATADO","TIPO_CLIENTE","ORIGEM_CLIENTE","NOME_CLIENTE","NOME_ORIGINAL","NOME_FANTASIA",
         "ENDERECO","BAIRRO","CIDADE","UF","CEP","DDD","FONE","CELULAR","EMAIL","SEXO",
         "DATA_CADASTRO","DATA_ATUALIZACAO","OPERADOR_CADASTRO","CLIENTE_E_FORNECEDOR",
         "QTD_PEDIDOS","FATURAMENTO_VENDAS","FATURAMENTO_LIQUIDO","PRIMEIRA_COMPRA","ULTIMA_COMPRA","LOJAS"]] \
    .sort_values("FATURAMENTO_VENDAS", ascending=False)
for c in ["CEP","DDD"]: dc[c] = pd.to_numeric(dc[c], errors="coerce").round().astype("Int64")
dc.to_csv(SAIDA / "dim_clientes.csv", index=False)
log(f"  dim_clientes: {len(dc):,} ({dc.ORIGEM_CLIENTE.value_counts().to_dict()})")
pd.DataFrame({"LOJA": list(LOJAS), "NOME_LOJA": list(LOJAS.values()),
              "CNPJ": ["26.334.072/0001-69", "30.624.728/0001-55"]}).to_csv(SAIDA / "dim_lojas.csv", index=False)
pd.DataFrame([{"STATUS": s, "DESCRICAO_INFERIDA": d} for s, d in STATUS_DESC.items()]).to_csv(SAIDA / "dim_status.csv", index=False)
log(f"  dim_produtos.csv {len(dp):,} | dim_clientes.csv {len(dc):,} | dim_lojas.csv | dim_status.csv")

# lista de ocorrencias para revisao manual
occ = []
f = vendas
INFORMATIVAS = {"FLAG_ITEM_REPETIDO_NO_PEDIDO", "FLAG_PEDIDO_GEMEO", "FLAG_PRODUTO_CADASTRO_DUPLICADO", "FLAG_SEM_CATEGORIA"}
for flag in [c for c in flags if c not in INFORMATIVAS]:
    sub = f[f[flag]]
    if len(sub):
        occ.append(sub.assign(OCORRENCIA=flag)[["OCORRENCIA","LOJA","CODORCAMENTO","NUMITEM","DATA","CODPRODUTO",
                                                "DESCRICAO_PRODUTO","QUANTIDADE","PRECO_UNIT","CUSTO_UNIT","VALOR_LIQUIDO","VENDEDOR"]])
occ = pd.concat(occ)
occ.to_csv(SAIDA / "ocorrencias_para_revisar.csv", index=False)
log("\n  ocorrencias (em fact_vendas) por flag -- itens / R$:")
for fl in flags:
    s = vendas[vendas[fl]]
    log(f"    {fl:34s} {len(s):>8,}  R$ {s.VALOR_LIQUIDO.sum():>14,.2f}")
log(f"\n  tempo total: {time.time()-T0:.0f}s")
(SAIDA / "log_etl_v2.txt").write_text("\n".join(LOG), encoding="utf-8")
