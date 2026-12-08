"""
Rotas da API (FastAPI).

Rodar, de dentro da pasta sistema:
    uvicorn api.main:app --reload
e abrir http://127.0.0.1:8000/docs : o FastAPI monta sozinho uma página que lista todas as rotas
e deixa testar cada uma (botão "Try it out").

Cada rota só recebe os filtros, abre o banco e chama a função certa do consultas.py.
"""
import csv
import io
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import consultas as q
from . import consultas_visao as v
from .conexao import BancoAusente, conectar

app = FastAPI(title="Galeria Champagnat · API do dashboard",
              description="Previsão de demanda, sugestão de compra (ABC com AHP) e indicadores. Só leitura.",
              version="1.0")

Classe = Optional[Literal["A", "B", "C"]]
Status = Optional[Literal["comprar", "conferir inventário", "estoque excessivo", "ok"]]
Mes = Query(None, pattern=r"^\d{4}-\d{2}$", description="aaaa-mm")
Ano = Query("todos", pattern=r"^(todos|\d{4})$", description="'todos' ou um ano (aaaa)")
Periodo = Literal["todos", "volta", "resto"]
Metrica = Literal["faturamento", "unidades", "margem_valor", "margem_pct", "pedidos"]


def banco():
    """Dependência: cada pedido recebe uma conexão aberta, fechada no fim."""
    with conectar() as con:
        yield con


@app.exception_handler(BancoAusente)
def _sem_banco(_, erro):
    return JSONResponse(status_code=503, content={"detail": str(erro)})


# ------------------------------------------------------------------ geral
@app.get("/api/status", tags=["geral"], summary="Última atualização do banco")
def status(con=Depends(banco)):
    return q.status(con)


@app.get("/api/filtros", tags=["geral"], summary="Opções dos menus de filtro")
def filtros(con=Depends(banco)):
    return q.filtros(con)


# ------------------------------------------------------------------ início
@app.get("/api/inicio", tags=["início"], summary="O que precisa de atenção (alertas) e os números de destaque")
def inicio(con=Depends(banco)):
    return v.inicio(con)


# ------------------------------------------------------------------ visão geral (vendas)
@app.get("/api/visao/anos", tags=["visão geral"], summary="Anos com venda (e quais estão incompletos)")
def visao_anos(con=Depends(banco)):
    return v.anos(con)


@app.get("/api/visao/faturamento", tags=["visão geral"], summary="Faturamento por ano (todos) ou por mês (um ano)")
def visao_faturamento(ano: str = Ano, con=Depends(banco)):
    return v.faturamento(con, ano)


@app.get("/api/visao/produtos", tags=["visão geral"], summary="Ranking de produtos")
def visao_produtos(ano: str = Ano, periodo: Periodo = "todos", metrica: Metrica = "faturamento",
                   n: int = Query(10, ge=1, le=100), categoria: Optional[str] = None, con=Depends(banco)):
    return v.produtos_ranking(con, ano, periodo, metrica, n, categoria)


@app.get("/api/visao/categorias", tags=["visão geral"], summary="Ranking de categorias")
def visao_categorias(ano: str = Ano, periodo: Periodo = "todos", metrica: Metrica = "faturamento",
                     n: int = Query(15, ge=1, le=100), con=Depends(banco)):
    return v.categorias_ranking(con, ano, periodo, metrica, n)


@app.get("/api/visao/vendedores", tags=["visão geral"], summary="Ranking de vendedores")
def visao_vendedores(ano: str = Ano, periodo: Periodo = "todos", loja: Optional[int] = Query(None, ge=1, le=2),
                     con=Depends(banco)):
    return v.vendedores(con, ano, periodo, loja)


@app.get("/api/visao/horarios", tags=["visão geral"], summary="Pedidos por dia da semana e hora")
def visao_horarios(ano: str = Ano, periodo: Periodo = "todos", con=Depends(banco)):
    return v.horarios(con, ano, periodo)


@app.get("/api/visao/temporada", tags=["visão geral"], summary="Volta às aulas dia a dia (dez a fev) e a anterior")
def visao_temporada(ano: int = Query(..., ge=2017, le=2100), con=Depends(banco)):
    return v.temporada(con, ano)


@app.get("/api/indicadores/desempenho", tags=["indicadores"], summary="Desempenho geral pelo AHP (nota de 0 a 100)")
def indicadores_desempenho(con=Depends(banco)):
    return v.desempenho(con)


# ------------------------------------------------------------------ visão geral
@app.get("/api/visao-geral", tags=["indicadores"], summary="GMROI e os 12 cards")
def visao_geral(con=Depends(banco)):
    return q.visao_geral(con)


@app.get("/api/indicadores", tags=["indicadores"], summary="Nomes dos indicadores com série mensal")
def indicadores(con=Depends(banco)):
    return q.indicadores_nomes(con)


@app.get("/api/indicadores/serie", tags=["indicadores"], summary="Série mensal de um indicador")
def indicador_serie(nome: str, desde: Optional[str] = Mes, con=Depends(banco)):
    serie = q.indicador_serie(con, nome, desde)
    if not serie:
        raise HTTPException(404, f"indicador '{nome}' não encontrado (veja /api/indicadores)")
    return serie


# ------------------------------------------------------------------ compras
@app.get("/api/compras/resumo", tags=["compras"], summary="Totais da reposição, da volta às aulas e do estoque parado")
def compras_resumo(categoria: Optional[str] = None, con=Depends(banco)):
    return q.compras_resumo(con, categoria)


@app.get("/api/compras/reposicao", tags=["compras"], summary="Sugestão de reposição do mês de referência")
def compras_reposicao(status: Status = None, classe: Classe = None, categoria: Optional[str] = None,
                      busca: Optional[str] = None, ordenar: str = "", limite: int = Query(100, ge=1, le=5000),
                      pagina: int = Query(1, ge=1), con=Depends(banco)):
    return q.compras_lista(con, status, classe, categoria, busca, ordenar, limite, pagina)


@app.get("/api/compras/volta-aulas", tags=["compras"], summary="Compra da volta às aulas (dez a fev)")
def compras_volta(classe: Classe = None, categoria: Optional[str] = None, busca: Optional[str] = None,
                  ordenar: str = "", limite: int = Query(100, ge=1, le=5000), pagina: int = Query(1, ge=1),
                  con=Depends(banco)):
    return q.compras_lista(con, None, classe, categoria, busca, ordenar, limite, pagina, volta=True)


@app.get("/api/compras/por-mes", tags=["compras"], summary="Plano de compras de um mês (o 1º é a reposição de hoje)")
def compras_por_mes(mes: str = Query(..., pattern=r"^\d{4}-\d{2}$"), classe: Classe = None,
                    categoria: Optional[str] = None, busca: Optional[str] = None,
                    limite: int = Query(100, ge=1, le=5000), pagina: int = Query(1, ge=1), con=Depends(banco)):
    return q.compras_por_mes(con, mes, classe, categoria, busca, limite, pagina)


@app.get("/api/compras/meses", tags=["compras"], summary="Total a comprar em cada mês previsto")
def compras_meses(classe: Classe = None, categoria: Optional[str] = None, con=Depends(banco)):
    return q.compras_plano_meses(con, classe, categoria)


@app.get("/api/compras/exportar", tags=["compras"], summary="Planilha (CSV) da sugestão, para mandar ao fornecedor")
def compras_exportar(tipo: Literal["reposicao", "volta-aulas", "mes"] = "reposicao", status: Status = None,
                     classe: Classe = None, categoria: Optional[str] = None,
                     mes: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"), con=Depends(banco)):
    if tipo == "mes" and mes:
        itens = q.compras_por_mes(con, mes, classe, categoria, None, 5000, 1)["itens"]
        colunas = ["cod_previsao", "descricao_produto", "categoria", "classe_ahp", "previsao_ajustada",
                   "estoque_inicio_previsto", "quanto_ter", "compra_prevista", "custo_unit", "valor_compra"]
        return _csv(itens, colunas, f"plano_compras_{mes}.csv")
    volta = tipo == "volta-aulas"
    if not volta and status is None:
        status = "comprar"
    itens = q.compras_lista(con, status, classe, categoria, None, "", 5000, 1, volta=volta)["itens"]
    colunas = (["cod_previsao", "descricao_produto", "categoria", "classe_ahp", "volta_precisa_ter",
                "estoque_banco", "volta_falta_comprar", "custo_unit", "valor_volta"] if volta else
               ["cod_previsao", "descricao_produto", "categoria", "classe_ahp", "status", "precisa_ter",
                "estoque_banco", "falta_comprar", "custo_unit", "valor_falta", "alerta_estoque"])
    return _csv(itens, colunas, f"sugestao_{tipo}.csv")


def _csv(itens, colunas, nome):
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";")            # ";" e vírgula decimal: abre direto no Excel em português
    w.writerow(colunas)
    for i in itens:
        w.writerow([f"{i[c]:.2f}".replace(".", ",") if isinstance(i[c], float) else ("" if i[c] is None else i[c])
                    for c in colunas])
    return Response(saida.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# ------------------------------------------------------------------ produtos
@app.get("/api/produtos", tags=["produto"], summary="Busca de produtos (código ou parte da descrição)")
def produtos(busca: Optional[str] = None, categoria: Optional[str] = None, metodo: Optional[str] = None,
             classe: Classe = None, ordenar: str = "descricao", limite: int = Query(50, ge=1, le=5000),
             pagina: int = Query(1, ge=1), alarme: bool = False, con=Depends(banco)):
    return q.produtos_busca(con, busca, categoria, metodo, classe, ordenar, limite, pagina, alarme)


@app.get("/api/produtos/{cod}", tags=["produto"], summary="Ficha completa de um produto")
def produto(cod: int, desde: str = Query("2023-01", pattern=r"^\d{4}-\d{2}$"), con=Depends(banco)):
    ficha = q.produto_ficha(con, cod, desde)
    if ficha is None:
        raise HTTPException(404, f"produto {cod} não encontrado")
    return ficha


# ------------------------------------------------------------------ previsão
@app.get("/api/previsao/total", tags=["previsão"], summary="Histórico e previsão somados por mês")
def previsao_total(categoria: Optional[str] = None, desde: str = Query("2023-01", pattern=r"^\d{4}-\d{2}$"),
                   con=Depends(banco)):
    return q.previsao_total(con, categoria, desde)


@app.get("/api/previsao/mes", tags=["previsão"], summary="Venda prevista de um mês: produtos, estoque e o que falta comprar")
def previsao_mes(mes: str = Query(..., pattern=r"^\d{4}-\d{2}$"), classe: Classe = None, categoria: Optional[str] = None,
                 busca: Optional[str] = None, ordenar: str = "-previsao",
                 limite: int = Query(50, ge=1, le=5000), pagina: int = Query(1, ge=1), con=Depends(banco)):
    return q.previsao_mes(con, mes, classe, categoria, busca, ordenar, limite, pagina)


@app.get("/api/previsao/categorias", tags=["previsão"], summary="Previsto (próximos meses) × real (últimos 12) por categoria")
def previsao_categorias(meses: int = Query(12, ge=1, le=16), con=Depends(banco)):
    return q.previsao_categorias(con, meses)


@app.get("/api/previsao/modelos", tags=["previsão"], summary="Regulares: XGBoost, SARIMAX, ingênuo, média e final, mês a mês")
def previsao_modelos(con=Depends(banco)):
    return q.previsao_modelos(con)


@app.get("/api/previsao/comparacao", tags=["previsão"], summary="Próximos 12 meses × mesmos meses do ano anterior")
def previsao_comparacao(categoria: Optional[str] = None, con=Depends(banco)):
    return q.previsao_comparacao(con, categoria)


@app.get("/api/previsao/acerto", tags=["previsão"],
         summary="Erro (WAPE) e viés por grupo: previsão em uso (últimos 12 meses) ou teste do TCC")
def previsao_acerto(fonte: str = Query("uso", pattern="^(uso|teste)$"), con=Depends(banco)):
    return q.previsao_acerto(con, fonte)


# ------------------------------------------------------------------ encomendas
@app.get("/api/encomendas/resumo", tags=["encomendas"], summary="Encomendas do colégio por ano, mês e produto")
def encomendas_resumo(con=Depends(banco)):
    return q.encomendas_resumo(con)


@app.get("/api/encomendas", tags=["encomendas"], summary="Lista de pedidos do colégio")
def encomendas(ano: Optional[int] = None, con=Depends(banco)):
    return q.encomendas_pedidos(con, ano)


@app.get("/api/encomendas/{loja}/{codorcamento}", tags=["encomendas"], summary="Itens de um pedido")
def encomenda_itens(loja: int, codorcamento: int, con=Depends(banco)):
    itens = q.encomendas_itens(con, loja, codorcamento)
    if not itens:
        raise HTTPException(404, "pedido não encontrado")
    return itens


# ------------------------------------------------------------------ configurações
@app.get("/api/configuracoes", tags=["configurações"], summary="Parâmetros, pesos do AHP e histórico de execuções")
def configuracoes(con=Depends(banco)):
    return q.configuracoes(con)


# ------------------------------------------------------------------ site (front-end)
PASTA_FRONT = Path(__file__).resolve().parent.parent / "frontend"
if PASTA_FRONT.exists():
    app.mount("/", StaticFiles(directory=PASTA_FRONT, html=True), name="frontend")
