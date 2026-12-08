"""
Configuração do sistema: onde estão os arquivos e os parâmetros escolhidos no TCC.

Tudo o que muda de um mês para o outro (o mês de corte, o arquivo de estoque) fica aqui
ou pode ser passado na linha de comando do executar_processamento.py.
Os parâmetros dos modelos e do estoque são os escolhidos nos notebooks 02 a 08.
"""
import json
import os
from pathlib import Path

# ---------------------------------------------------------------- pastas e arquivos
PASTA_SISTEMA = Path(__file__).resolve().parent          # .../Tabelas CSV/sistema
PASTA_BASE = PASTA_SISTEMA.parent                         # .../Tabelas CSV
PASTA_TCC = PASTA_BASE / "saida_modelagem"                # saída do preparar_modelagem.py do TCC (só leitura)
PASTA_ATUALIZACOES = PASTA_BASE / "atualizacao_mensal" / "meses"   # uma pasta por mês atualizado (aaaa-mm)


def _atualizacao_ativa():
    """Pasta do mês atualizado em uso. Padrão: o mês mais recente já preparado em atualizacao_mensal/meses.
    GALERIA_ATUALIZACAO=<pasta> força um mês; GALERIA_ATUALIZACAO=tcc volta aos dados do TCC (saida_modelagem)."""
    escolha = os.environ.get("GALERIA_ATUALIZACAO", "")
    if escolha.lower() == "tcc":
        return None
    if escolha:
        return Path(escolha)
    prontas = []
    for p in sorted(PASTA_ATUALIZACOES.glob("20[0-9][0-9]-[01][0-9]")):
        est = p / "atualizacao.json"
        if est.exists() and json.loads(est.read_text(encoding="utf-8")).get("etapa") in ("modelagem", "concluida"):
            prontas.append(p)
    return prontas[-1] if prontas else None


ATUALIZACAO = _atualizacao_ativa()
PASTA_MODELAGEM = ATUALIZACAO / "modelagem" if ATUALIZACAO else PASTA_TCC
ARQ_ERROS_TESTE = PASTA_BASE / "resultados" / "teste_todos_produtos.csv"   # erros do teste (última célula do 04)

PASTA_DADOS = PASTA_SISTEMA / "dados"                     # tudo o que o sistema grava fica aqui
BANCO = PASTA_DADOS / "galeria.db"                        # o banco SQLite do dashboard
ARQ_PREVISOES = PASTA_DADOS / "previsoes.csv"             # cópia da última previsão (para rodar sem refazê-la)
ARQ_LOG = PASTA_DADOS / "processamento.log"
ARQ_HIST_PREVISOES = PASTA_DADOS / "historico_previsoes.csv"   # previsão de 1 mês à frente feita a cada corte
PASTA_BACKTEST = PASTA_BASE / "backtest_origem_movel"    # início do histórico (previsão refeita mês a mês)


def arquivo_estoque():
    """Exportação mais recente da tabela ESTOQUE do sistema (ESTOQUE_aaaammddhhmm.csv)."""
    pasta = ATUALIZACAO / "brutos" if ATUALIZACAO else PASTA_BASE
    arquivos = sorted(pasta.glob("ESTOQUE_2*.csv"))
    if not arquivos:
        raise FileNotFoundError(f"nenhum ESTOQUE_*.csv em {pasta}")
    return arquivos[-1]


# ---------------------------------------------------------------- datas
CORTE_TCC = "2026-08"      # último mês completo com vendas no TCC (set/2026 tem só 22 dias)
CORTE = (json.loads((ATUALIZACAO / "atualizacao.json").read_text(encoding="utf-8"))["corte"]
         if ATUALIZACAO else CORTE_TCC)
MESES_PREVISAO = 16        # prever 16 meses a partir do corte (no TCC: set/2026 a dez/2027)


def fim_previsao(corte):
    """Último mês previsto para um corte aaaa-mm (corte + 16 meses)."""
    a, m = map(int, str(corte).split("-"))
    n = a * 12 + (m - 1) + MESES_PREVISAO
    return f"{n // 12}-{n % 12 + 1:02d}"


FIM_PREVISAO = fim_previsao(CORTE)
INICIO_INDICADORES = "2017-01"
PANDEMIA = ("2020-03", "2020-12")

# ---------------------------------------------------------------- previsão (notebooks 02 a 05)
TSB_ALFA, TSB_BETA = 0.4, 0.2
XGB = dict(max_depth=9, learning_rate=0.03, objective="reg:tweedie", n_estimators=400,
           subsample=0.8, colsample_bytree=0.8, min_child_weight=5,
           enable_categorical=True, tree_method="hist", random_state=42)
XGB_H_TREINO = 20          # horizontes usados no treino do XGBoost
SARIMAX = dict(season_length=12, max_p=2, max_q=2, max_P=1, max_Q=1)
LIMITE_ESTOURO_SARIMAX = 5  # previsão > 5 × maior mês do histórico = usa o ingênuo no lugar

# ---------------------------------------------------------------- estoque (notebooks 06 e 07)
AHP_CRITERIOS = ["faturamento", "margem", "item_de_lista"]
AHP_MATRIZ = [[1, 1, 3],
              [1, 1, 3],
              [1 / 3, 1 / 3, 1]]
CORTES_CLASSE = (0.20, 0.50)                          # 20% de cima = A; até 50% = B; resto = C
NIVEL_SERVICO = {"A": 0.95, "B": 0.90, "C": 0.85}     # meta de taxa de atendimento
Z = {0.95: 1.645, 0.90: 1.282, 0.85: 1.036}
K_CLASSE = {"A": 1.5, "B": 1.0, "C": 1.0}             # multiplicador da folga (curva de troca do 07)
PRAZO_MESES = 0.5                                     # prazo de reposição: 15 dias
COBERTURA_MESES = 1.0                                 # cada compra normal cobre 1 mês
CORRIGIR_VIES = False      # viés do grupo no teste do TCC: substituído pela correção mensal (abaixo) em 13/11/2026

# ---------------------------------------------------------------- correção mensal do viés (backtest de origem móvel)
CORR_MESES_GRUPO, CORR_MIN_MESES_GRUPO, CORR_LIMITES_GRUPO = 12, 6, (0.5, 1.5)
CORR_MESES_PRODUTO, CORR_MIN_MESES_PRODUTO, CORR_LIMITES_PRODUTO = 6, 3, (0.5, 2.0)
CORR_SUAVIZACAO = 20       # puxa o fator do produto para 1 quando o volume é pequeno
MESES_VOLTA = [12, 1, 2]                              # época da volta às aulas
LIMITE_EXCESSO_MESES = 12                             # estoque para mais de 12 meses = excessivo

# ---------------------------------------------------------------- desempenho geral (AHP sobre os indicadores)
# Comparação par a par dos setores (escala de Saaty: 1 = igual, 3 = um pouco mais importante, 5 = bem mais...).
# Linha × coluna: quanto o setor da linha é mais importante que o da coluna. PROPOSTA INICIAL: revisar com a loja.
AHP_IND_SETORES = ["Vendas", "Clientes", "Estoque", "Previsão"]
AHP_IND_MATRIZ = [[1,     2,   1,     3],
                  [1 / 2, 1,   1 / 2, 2],
                  [1,     2,   1,     3],
                  [1 / 3, 1 / 2, 1 / 3, 1]]
# Dentro de cada setor, os indicadores também têm pesos pelo AHP (mesma escala de Saaty).
# Ordem das linhas/colunas = ordem dos nomes. (Planilha: Planilha_AHP_desempenho_TCC.xlsx, abas TCC_*.)
AHP_IND_INTERNO = {
    "Vendas": (["Crescimento do faturamento (12m)", "Margem bruta", "Crescimento do ticket médio"],
               [[1, 1, 3], [1, 1, 3], [1 / 3, 1 / 3, 1]]),
    "Clientes": (["Taxa de recompra (12m)", "Intervalo médio entre compras", "Crescimento do lifetime value"],
                 [[1, 3, 1], [1 / 3, 1, 1 / 3], [1, 3, 1]]),
    "Estoque": (["GMROI", "Disponibilidade", "Giro do estoque", "Capital parado (% do estoque)"],
                [[1, 2, 3, 3], [1 / 2, 1, 2, 2], [1 / 3, 1 / 2, 1, 1], [1 / 3, 1 / 2, 1, 1]]),
    "Previsão": (["Erro da previsão (WAPE trimestral)", "Viés da previsão (absoluto)", "Sinal de rastreamento (absoluto)"],
                 [[1, 2, 3], [1 / 2, 1, 2], [1 / 3, 1 / 2, 1]]),
}
# Escala de desempenho de cada indicador: (pior = nota 0, melhor = nota 1, de onde veio).
# Notas entre os dois são proporcionais (normalização linear, como na planilha de IDS).
REFERENCIAS_DESEMPENHO = {
    "Crescimento do faturamento (12m)": (-0.05, 0.10, "abaixo da inflação (IPCA ~4-5% a.a.) é perda real; +10% = crescimento forte"),
    "Margem bruta": (0.40, 0.55, "papelarias: margem bruta típica de 40% a 55%"),
    "Crescimento do ticket médio": (-0.05, 0.05, "manter o ticket ao menos com a inflação"),
    "Taxa de recompra (12m)": (0.30, 0.63, "retenção anual: ~30% no e-commerce, ~63% no varejo físico"),
    "Intervalo médio entre compras": (120, 60, "referência da loja: 1 visita a cada 2 meses (bom) a 4 meses (só volta às aulas)"),
    "Crescimento do lifetime value": (-0.10, 0.10, "variação em 12 meses: cair 10% é ruim, subir 10% é bom"),
    "GMROI": (1.0, 3.0, "abaixo de 1 o estoque não se paga; 2 a 3 é bom no varejo"),
    "Disponibilidade": (0.80, 0.95, "ruptura média no varejo ~8%; 95% ou mais é bom"),
    "Giro do estoque": (1.0, 4.0, "papelaria: 4 a 6 giros/ano; mediana do varejo 3 a 5"),
    "Capital parado (% do estoque)": (0.30, 0.05, "estoque parado: abaixo de 5% saudável, 20-30% problema"),
    "Erro da previsão (WAPE trimestral)": (0.768, 0.40, "pior = WAPE do sazonal ingênuo no teste; produto a produto, 30-60% é o comum"),
    "Viés da previsão (absoluto)": (0.20, 0.05, "boa prática: viés dentro de ±5%"),
    "Sinal de rastreamento (absoluto)": (8.0, 4.0, "limite de controle usual: ±4"),
}
