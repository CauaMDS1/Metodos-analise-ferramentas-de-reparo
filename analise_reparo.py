#!/usr/bin/env python3
"""Reanalisa os registros públicos usados no trabalho de reparo automático.

Use Python 3.11 a 3.13. Instale as dependências e execute:

    python -m pip install -r requirements.txt
    python analise_reparo.py

Os caminhos padrão são relativos ao arquivo do script. Os dados públicos já
estão em dados_reparo/ no repositório, com os hashes SHA-256 conferidos a cada
execução; se algum arquivo faltar, o script o baixa da fonte original. Os
resultados são gravados em resultados_reparo/. Use --dados e --saida para
escolher outros caminhos.
Nenhuma ferramenta de reparo, submissão C ou patch Java é executado pelo script.
"""

from __future__ import annotations

import sys

if not ((3, 11) <= sys.version_info[:2] <= (3, 13)):
    sys.exit(
        f"Este script requer Python 3.11, 3.12 ou 3.13; foi iniciado com Python "
        f"{sys.version.split()[0]}. Crie o ambiente com uma dessas versões "
        "(veja o README)."
    )

import argparse
import hashlib
import json
import math
import re
import shutil
import sqlite3
import tempfile
from bisect import bisect_left, bisect_right
from contextlib import closing
from datetime import datetime, timezone
from importlib.metadata import version
from itertools import combinations, permutations
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

import lizard
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from pycparser import CParser, c_ast
from pycparser.c_parser import ParseError
from scipy.stats import binomtest, friedmanchisquare, norm, rankdata, spearmanr
from statsmodels.stats.contingency_tables import cochrans_q
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint


SEED = 2026
ALPHA = 0.05
REPETICOES = 50_000
COMMIT_JAVA = "b6cbf39373ff6133e160007014f6e42c285d2368"
RAIZ_JAVA = f"https://raw.githubusercontent.com/mutrepair/BenchmarkingAPR/{COMMIT_JAVA}"
FONTES = {
    "mentor-fonte.zip": "https://zenodo.org/records/15678692/files/MENTOR.zip?download=1",
    "c-pack-009c469.zip": "https://codeload.github.com/pmorvalho/C-Pack-IPAs/zip/009c469",
    "single_line_bug_list.txt": f"{RAIZ_JAVA}/d4j_scripts/resources/single_line_bug_list.txt",
    "result-d4j.txt": f"{RAIZ_JAVA}/patch_assessment_result/genuine/result-d4j.txt",
}
# Hashes dos arquivos usados no artigo (acesso em 30/11/2026).
SHA256 = {
    "mentor-fonte.zip": "4cd7d083fae88854fe6839d7ee64d6a6d7f120867f78562d90a6ab093f43b919",
    "c-pack-009c469.zip": "214e18298097f63fa5fdcbb59ec7c9708b04ee818756deaf8057d7e1daa00138",
    "single_line_bug_list.txt": "cea8fa8fa5fd95b94b7c08719d5da41340e4d435cca20b78d0ffbf1b8a304a02",
    "result-d4j.txt": "069b298050977bfa5ada7a198e38fc5368f847a3eb4300d036ae266b6833218d",
}
CONFIGURACOES = {
    "MENTOR": ("Granite", "Sk_De-TS"),
    "CLARA": ("Clara", "Clusters"),
    "Verifix": ("Verifix", "RI"),
}
FERRAMENTAS = tuple(CONFIGURACOES)
PARES = tuple(combinations(FERRAMENTAS, 2))
ESTADOS = {"SUCCESS": 1, "FAILED": 0, "TIMEOUT": 0, "MEMOUT": 0}
CORES = dict(zip(FERRAMENTAS, ("#2075ad", "#318775", "#be6225")))
ORIGINAIS_JAVA = {"chart", "closure", "lang", "math", "mockito", "time"}
RECORTES = {
    "quartil_nloc": ("nloc", (16, 21, 28), ("Q1", "Q2", "Q3", "Q4")),
    "tercil_nloc": ("nloc", (17, 25), ("T1", "T2", "T3")),
    "quartil_cc": ("cc_media", (2.5, 3.5, 7), ("Q1", "Q2", "Q3", "Q4")),
    "faixa_funcoes": ("funcoes", (1, 2), ("1", "2", "≥3")),
    "faixa_aninhamento": ("aninhamento", (1, 2), ("0–1", "2", "≥3")),
}


def sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def obter_fonte(pasta: Path, arquivo: str) -> Path:
    caminho = baixar_fonte(pasta, arquivo)
    if sha256(caminho) != SHA256[arquivo]:
        # Os critérios de conteúdo (1.431 programas, 25 exercícios, 140 bugs)
        # continuam sendo verificados adiante; aqui só avisamos.
        print(f"Aviso: o SHA-256 de {caminho} difere do arquivo usado no artigo.")
    return caminho


def baixar_fonte(pasta: Path, arquivo: str) -> Path:
    caminho = pasta / arquivo
    if caminho.is_file() and caminho.stat().st_size:
        return caminho
    print(f"Baixando {arquivo}...")
    url = FONTES[arquivo]
    try:
        req = Request(url, headers={"User-Agent": "reanalise-academica-reparo/1.0"})
        temporario = None
        try:
            with urlopen(req, timeout=90) as response:
                with tempfile.NamedTemporaryFile(dir=pasta, delete=False) as destino:
                    temporario = Path(destino.name)
                    shutil.copyfileobj(response, destino)
            if arquivo.endswith(".zip"):
                with ZipFile(temporario):
                    pass
            temporario.replace(caminho)
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)
    except (URLError, OSError) as exc:
        raise RuntimeError(
            f"Falha ao obter {arquivo}. Baixe {url} e salve em {caminho}."
        ) from exc
    return caminho


def carregar_programas(mentor: Path) -> pd.DataFrame:
    with ZipFile(mentor) as pacote, closing(sqlite3.connect(":memory:")) as conexao:
        dados = pacote.read("MENTOR/database/aaai25-results.db")
        conexao.deserialize(dados)
        conexao.execute("PRAGMA query_only = ON")
        programas = pd.read_sql_query(
            "SELECT program_id, year, lab, exercise FROM programs ORDER BY program_id",
            conexao,
        ).set_index("program_id")
        if not programas.index.is_unique:
            raise ValueError("Há IDs duplicados no cadastro de programas.")
        for ferramenta, parametros in CONFIGURACOES.items():
            resultados = pd.read_sql_query(
                """SELECT program_id, state FROM CPackIPAs
                   WHERE llm_model = ? AND configuration = ?""",
                conexao,
                params=parametros,
            ).set_index("program_id")
            if not resultados.index.is_unique:
                raise ValueError(f"{ferramenta}: há IDs duplicados nos resultados.")
            if set(resultados.index) != set(programas.index):
                raise ValueError(f"{ferramenta}: os IDs não formam trios completos.")
            sucesso = resultados["state"].map(ESTADOS)
            if sucesso.isna().any():
                raise ValueError(f"{ferramenta}: há estados ausentes ou desconhecidos.")
            programas[ferramenta] = sucesso.astype("int8")
    programas["exercicio"] = programas["lab"] + "/" + programas["exercise"]
    if len(programas) != 1431 or programas["exercicio"].nunique() != 25:
        raise ValueError("A versão pública esperada contém 1.431 programas e 25 exercícios.")
    return programas


# Preserva aspas e mantém as quebras de linha ao remover comentários.
TOKENS_C = re.compile(
    r'''(["'])(?:\\.|(?!\1)[^\\])*\1|/\*[\s\S]*?\*/|//[^\r\n]*'''
)
DIRETIVA_C = re.compile(r"^[ \t]*\#[^\r\n]*(?:\r?\n|$)", re.MULTILINE)
CONTROLES = (c_ast.If, c_ast.For, c_ast.While, c_ast.DoWhile, c_ast.Switch)


def retirar_comentarios(codigo: str) -> str:
    return TOKENS_C.sub(
        lambda token: token[0] if token[1] else " " + "\n" * token[0].count("\n"),
        codigo,
    )


def profundidade_controles(no: c_ast.Node, nivel: int = 0) -> int:
    novo_nivel = nivel + isinstance(no, CONTROLES)
    return max(
        (profundidade_controles(filho, novo_nivel) for _, filho in no.children()),
        default=novo_nivel,
    )


def analise_estatica(programas: pd.DataFrame, fonte_c: Path) -> pd.DataFrame:
    parser = CParser()
    medidas = []
    with ZipFile(fonte_c) as pacote:
        raiz = pacote.namelist()[0].split("/")[0]
        for program_id in programas.index:
            nome = f"{raiz}/semantically_incorrect_submissions/{program_id}.c"
            codigo = pacote.read(nome).decode("utf-8-sig", errors="replace")
            analise = lizard.analyze_file.analyze_source_code(nome, codigo)
            funcoes = analise.function_list
            limpo = retirar_comentarios(codigo)
            entrada_ast = DIRETIVA_C.sub("\n", re.sub(r"\\\r?\n", "", limpo))
            profundidade = None
            erro = ""
            try:
                # Conserva as demais quebras do arquivo. Sem cabeçalhos
                # simulados, as falhas de AST ficam registradas à parte.
                arvore = parser.parse(entrada_ast, filename=program_id)
                profundidade = profundidade_controles(arvore)
            except ParseError as falha:
                erro = str(falha)
            medidas.append(
                {
                    "program_id": program_id,
                    "nloc": analise.nloc,
                    "cc_media": np.mean([f.cyclomatic_complexity for f in funcoes]) if funcoes else np.nan,
                    "funcoes": len(funcoes),
                    "aninhamento": profundidade,
                    "erro_ast": erro,
                }
            )
    resultado = programas.join(pd.DataFrame(medidas).set_index("program_id"))
    for nome, (coluna, cortes, rotulos) in RECORTES.items():
        resultado[nome] = pd.cut(
            resultado[coluna], [-np.inf, *cortes, np.inf], labels=rotulos, right=True
        )
    return resultado


def quantidades_por_exercicio(programas: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    grupos = programas.groupby("exercicio", sort=True)
    return grupos.size().rename("n_programas"), grupos[list(FERRAMENTAS)].sum()


def somas_com_sinais(valores: list[int]) -> list[int]:
    somas = [0]
    for valor in valores:
        somas = [s + valor for s in somas] + [s - valor for s in somas]
    return somas


def permutacao_exata(diferencas: np.ndarray, denominadores: np.ndarray) -> float:
    """Conta os 2**n sinais com duas meias enumerações e aritmética inteira."""
    escala = math.lcm(*(int(n) for n in denominadores))
    inteiros = [
        int(d) * (escala // int(n)) for d, n in zip(diferencas, denominadores, strict=True)
    ]
    observado = abs(sum(inteiros))
    if observado == 0:
        return 1.0
    meio = len(inteiros) // 2
    direita = sorted(somas_com_sinais(inteiros[meio:]))
    extremos = sum(
        bisect_right(direita, -observado - s) + len(direita) - bisect_left(direita, observado - s)
        for s in somas_com_sinais(inteiros[:meio])
    )
    return extremos / (2 ** len(inteiros))


def contrastes_por_exercicio(ns: pd.Series, contagens: pd.DataFrame) -> pd.DataFrame:
    n = ns.to_numpy()
    amostras = np.random.default_rng(SEED).integers(0, len(n), (REPETICOES, len(n)))
    linhas = []
    for a, b in PARES:
        diferencas = (contagens[a] - contagens[b]).to_numpy()
        taxas = diferencas / n
        inferior, superior = np.quantile(taxas[amostras].mean(axis=1), [0.025, 0.975])
        dp = taxas.std(ddof=1)
        linhas.append(
            {
                "ferramenta_a": a,
                "ferramenta_b": b,
                "n_exercicios": len(n),
                "delta_pp": taxas.mean() * 100,
                "mediana_pp": np.median(taxas) * 100,
                "dp_pp": dp * 100,
                "ic95_inf_pp": inferior * 100,
                "ic95_sup_pp": superior * 100,
                "d_z": taxas.mean() / dp if dp else np.nan,
                "p_exato": permutacao_exata(diferencas, n),
            }
        )
    resultado = pd.DataFrame(linhas)
    resultado["p_holm"] = multipletests(resultado["p_exato"], method="holm")[1]
    return resultado


def friedman_permutado(taxas: pd.DataFrame) -> dict:
    matriz = taxas.to_numpy()
    n, k = matriz.shape
    q, assintotico = friedmanchisquare(*matriz.T)
    postos = rankdata(matriz, axis=1)
    # Empates permanecem iguais em cada permutação. Comparar a soma de
    # quadrados dos postos equivale a comparar Q com a mesma correção.
    alvo = np.square(postos.sum(axis=0)).sum()
    perm = np.array(list(permutations(range(k))))
    arranjos = postos[np.arange(n)[:, None, None], perm[None, :, :]]
    rng = np.random.default_rng(SEED)
    extremos = 0
    for inicio in range(0, REPETICOES, 2000):
        tamanho = min(2000, REPETICOES - inicio)
        sorteio = rng.integers(0, len(perm), (tamanho, n))
        somas = arranjos[np.arange(n)[None, :], sorteio].sum(axis=1)
        extremos += np.count_nonzero(np.square(somas).sum(axis=1) >= alvo)
    return {
        "q": float(q),
        "w_kendall": float(q / (n * (k - 1))),
        "p_permutacao": (int(extremos) + 1) / (REPETICOES + 1),
        "p_assintotico": float(assintotico),
        "extremos_monte_carlo": int(extremos),
        "repeticoes": REPETICOES,
    }


def contagens_pareadas(a: pd.Series, b: pd.Series) -> dict[str, int]:
    return {
        "ambos": int(((a == 1) & (b == 1)).sum()),
        "somente_a": int(((a == 1) & (b == 0)).sum()),
        "somente_b": int(((a == 0) & (b == 1)).sum()),
        "nenhum": int(((a == 0) & (b == 0)).sum()),
    }


def analises_por_faixa(programas: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    taxas, globais, contrastes = [], [], []
    z = norm.ppf(1 - ALPHA / 2)
    for medida in RECORTES:
        pos_testes = []
        for faixa, dados in programas.groupby(medida, observed=True, sort=True):
            n = len(dados)
            info = {"classificacao": medida, "faixa": str(faixa), "n_programas": n}
            for ferramenta in FERRAMENTAS:
                sucessos = int(dados[ferramenta].sum())
                ci = proportion_confint(sucessos, n, alpha=ALPHA, method="wilson")
                taxas.append(
                    {**info, "ferramenta": ferramenta, "aceitos": sucessos, "taxa": sucessos / n,
                     "ic95_inf": ci[0], "ic95_sup": ci[1]}
                )
            matriz = dados[list(FERRAMENTAS)].to_numpy()
            discordancia = ((matriz.sum(axis=1) > 0) & (matriz.sum(axis=1) < len(FERRAMENTAS))).any()
            q, p = 0.0, 1.0
            if discordancia:
                omnibus = cochrans_q(matriz)
                q, p = float(omnibus.statistic), float(omnibus.pvalue)
            globais.append({**info, "q_cochran": q, "p_omnibus": p, "w_kendall": q / (n * 2)})
            for a, b in PARES:
                pareadas = contagens_pareadas(dados[a], dados[b])
                discordantes = pareadas["somente_a"] + pareadas["somente_b"]
                p_par = binomtest(pareadas["somente_a"], discordantes, 0.5).pvalue if discordantes else 1.0
                delta = (dados[a] - dados[b]).to_numpy()
                media = delta.mean()
                # Variância empírica do desfecho pareado {-1, 0, 1}.
                margem = z * delta.std(ddof=0) / math.sqrt(n)
                pos_testes.append(
                    {**info, "ferramenta_a": a, "ferramenta_b": b, **pareadas,
                     "delta_pp": media * 100, "ic95_inf_pp": (media - margem) * 100,
                     "ic95_sup_pp": (media + margem) * 100, "p_mcnemar_exato": p_par}
                )
        # Uma família por classificação: 4 quartis NLOC × 3 pares = 12 testes.
        ps_ajustados = multipletests([r["p_mcnemar_exato"] for r in pos_testes], method="holm")[1]
        for linha, p_holm in zip(pos_testes, ps_ajustados, strict=True):
            contrastes.append({**linha, "p_holm": p_holm})
    return pd.DataFrame(taxas), pd.DataFrame(globais), pd.DataFrame(contrastes)


def ajustar_gee(programas: pd.DataFrame) -> dict:
    longos = programas.melt(
        id_vars=["exercicio", "quartil_nloc", "tercil_nloc"],
        value_vars=["CLARA", "MENTOR"],
        var_name="ferramenta",
        value_name="sucesso",
    )
    longos["mentor"] = longos["ferramenta"].eq("MENTOR").astype(int)

    def ajuste(formula: str):
        return smf.gee(
            formula, groups="exercicio", data=longos,
            family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable(),
        ).fit(cov_type="robust")

    global_ = ajuste("sucesso ~ mentor")
    intervalo = global_.conf_int().loc["mentor"]
    resultado = {
        "global": {
            "or": float(np.exp(global_.params["mentor"])),
            "ic95_inf": float(np.exp(intervalo.iloc[0])),
            "ic95_sup": float(np.exp(intervalo.iloc[1])),
            "p": float(global_.pvalues["mentor"]),
            "convergiu": bool(global_.converged),
        }
    }
    for faixa in ("quartil_nloc", "tercil_nloc"):
        modelo = ajuste(f"sucesso ~ mentor * C({faixa})")
        termos = [i for i, n in enumerate(modelo.params.index) if ":" in n]
        contraste = np.eye(len(modelo.params))[termos]
        wald = modelo.wald_test(contraste, scalar=True)
        resultado[faixa] = {
            "chi2": float(wald.statistic), "gl": len(termos), "p": float(wald.pvalue),
            "convergiu": bool(modelo.converged),
        }
    return resultado


def analise_java(manifesto: Path, registros: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    ids = [linha.strip().lower() for linha in manifesto.read_text(encoding="utf-8").splitlines() if linha.strip()]
    if len(ids) != 140 or len(set(ids)) != len(ids):
        raise ValueError("O manifesto de Java deve conter 140 IDs únicos.")
    chave_patch = re.compile(r"^(alpharepair|tbar)-([^-]+)-(\d+)-\d+$", re.IGNORECASE)
    aceitos = {"AlphaRepair": set(), "TBar": set()}
    nomes = {"alpharepair": "AlphaRepair", "tbar": "TBar"}
    for linha in registros.read_text(encoding="utf-8").splitlines():
        chave, _, estado = linha.strip().partition(":")
        match = chave_patch.fullmatch(chave)
        if match and estado == "correct":
            ferramenta, projeto, identificador = match.groups()
            aceitos[nomes[ferramenta.lower()]].add(f"{projeto.lower()}_{identificador}")
    for ferramenta, conjunto in aceitos.items():
        if not conjunto or not conjunto.issubset(ids):
            raise ValueError(f"Registros inválidos ou incompatíveis com o manifesto para {ferramenta}.")
    bugs = pd.DataFrame({"bug_id": ids})
    bugs["projeto"] = bugs["bug_id"].str.split("_", n=1).str[0]
    bugs["grupo"] = np.where(bugs["projeto"].isin(ORIGINAIS_JAVA), "originais", "adicionais")
    for ferramenta, conjunto in aceitos.items():
        bugs[ferramenta] = bugs["bug_id"].isin(conjunto).astype("int8")
    linhas = []
    for grupo, recorte in [*bugs.groupby("grupo", sort=False), ("total", bugs)]:
        a, b = recorte["AlphaRepair"], recorte["TBar"]
        linhas.append(
            {"grupo": grupo, "n_bugs": len(recorte), "AlphaRepair": int(a.sum()),
             "TBar": int(b.sum()), **contagens_pareadas(a, b)}
        )
    return bugs, pd.DataFrame(linhas)


def numero(valor: float, casas: int = 1, sinal: bool = False) -> str:
    return f"{valor:{'+' if sinal else ''}.{casas}f}".replace(".", ",").replace("-", "−")


def valor_p(valor: float, casas: int = 4) -> str:
    if valor < 0.0001:
        return "<0,0001"
    return numero(valor, casas)


def estilo_grafico(eixo, grade: str) -> None:
    eixo.spines[["top", "right"]].set_visible(False)
    eixo.spines[["left", "bottom"]].set_color("#667581")
    eixo.set_axisbelow(True)
    eixo.grid(axis=grade, color="#dbe2e9", alpha=0.9, linewidth=0.7)


def salvar(figura, pasta: Path, nome: str) -> None:
    figura.savefig(pasta / f"{nome}.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(figura)


def boxplot_exercicios(ax, taxas: pd.DataFrame, exemplo: str | None = None,
                       caixas_artigo: bool = False) -> None:
    posicoes = np.arange(len(FERRAMENTAS))
    for _, linha in taxas.iterrows():
        ax.plot(posicoes, linha.to_numpy() * 100, color="#8498b0", alpha=0.42, lw=0.85, zorder=1)
    contorno = "#1f4e79"
    estilo_linhas = {"color": contorno, "linewidth": 1.1} if caixas_artigo else {}
    caixas = ax.boxplot(
        [taxas[nome].to_numpy() * 100 for nome in FERRAMENTAS],
        positions=posicoes, widths=0.45, patch_artist=True, showfliers=False,
        medianprops={"color": "#111111" if caixas_artigo else "#172b3d", "linewidth": 1.9 if caixas_artigo else 1.7},
        whiskerprops=estilo_linhas, capprops=estilo_linhas,
    )
    for i, ferramenta in enumerate(FERRAMENTAS):
        cor = CORES[ferramenta]
        if caixas_artigo:
            # Figura 1 do artigo: caixas iguais e pontos com a cor da ferramenta.
            caixas["boxes"][i].set(facecolor="#d6e4f0", edgecolor=contorno, linewidth=1.1, alpha=1)
        else:
            caixas["boxes"][i].set(facecolor=cor, edgecolor=cor, alpha=0.22)
        ax.scatter(np.full(len(taxas), i), taxas[ferramenta] * 100, s=16 if caixas_artigo else 25,
                   facecolor=cor, edgecolor="white", linewidth=0.5, zorder=3)
    rotulos = list(FERRAMENTAS)
    if exemplo is not None:
        pontos = taxas.loc[exemplo].to_numpy() * 100
        ax.plot(posicoes, pontos, "-o", color="#183b53", markerfacecolor="white",
                lw=2.1, markersize=7, zorder=5, label="Laboratório 2, exercício 9")
        ax.legend(loc="upper right", frameon=False)
        rotulos = [f"{nome}\n{numero(pontos[i])}% no exercício destacado"
                   for i, nome in enumerate(FERRAMENTAS)]
    ax.set_xticks(posicoes, rotulos)
    ax.set(ylim=(-3, 104), yticks=[0, 25, 50, 75, 100], ylabel="Reparos aceitos (%)")
    estilo_grafico(ax, "y")


def figura_1(programas: pd.DataFrame, taxas: pd.DataFrame, rho: float, pasta: Path) -> None:
    fig = plt.figure(figsize=(10, 4.85), layout="constrained")
    grade = fig.add_gridspec(2, 2, height_ratios=[1, 0.95])
    ax = fig.add_subplot(grade[0, 0])
    limite = int(programas["nloc"].max())
    ax.hist(programas["nloc"], bins=np.arange(0, limite + 3, 2), color="#5e7c9b",
            edgecolor="white", linewidth=0.45)
    for corte in RECORTES["quartil_nloc"][1]:
        ax.axvline(corte, color="#173957", linestyle="--", linewidth=1)
    ax.text(0.98, 0.97, "Cortes: 16, 21, 28", transform=ax.transAxes,
            ha="right", va="top")
    ax.set(xlabel="Linhas de código (NLOC)", ylabel="Programas", ylim=(0, 150), yticks=[0, 75, 150],
           title=f"(a) Tamanho: {len(programas):,} programas".replace(",", "."))
    estilo_grafico(ax, "y")

    ax = fig.add_subplot(grade[0, 1])
    densidade = ax.hexbin(programas["nloc"], programas["cc_media"], gridsize=27,
                         bins="log", mincnt=1, cmap="Blues", linewidths=0.25)
    densidade.set_norm(LogNorm(vmin=1, vmax=max(100, densidade.get_array().max())))
    barra = fig.colorbar(densidade, ax=ax, label="Programas/célula (log)")
    barra.set_ticks([1, 10, 100], labels=["1", "10", "100"])
    ax.text(0.93, 0.95, f"ρ = {numero(rho, 2)}", transform=ax.transAxes, ha="right", va="top")
    ax.set(xlabel="Linhas de código (NLOC)", ylabel="CC média", yticks=[0, 10, 20],
           title="(b) Tamanho e complexidade")
    ax.spines[["top", "right"]].set_visible(False)

    ax = fig.add_subplot(grade[1, :])
    boxplot_exercicios(ax, taxas, caixas_artigo=True)
    ax.set_title("(c) Comparação pareada: os mesmos 25 exercícios")
    salvar(fig, pasta, "figura_1_tamanho_complexidade_e_pareamento")


def barra_intervalo(ax, x, y, inferior, superior, cor: str) -> None:
    x = np.atleast_1d(x)
    y = np.atleast_1d(y)
    erros = np.vstack((x - inferior, superior - x))
    ax.errorbar(
        x, y, xerr=erros,
        fmt="o", color=cor, markersize=5, capsize=4, linewidth=1.6, zorder=3,
    )


def figura_2(taxas: pd.DataFrame, contrastes: pd.DataFrame, pasta: Path) -> None:
    quartis = list(RECORTES["quartil_nloc"][2])
    legenda = ["Q1: ≤16", "Q2: 17–21", "Q3: 22–28", "Q4: >28"]
    t = taxas[taxas["classificacao"].eq("quartil_nloc")]
    pares = contrastes[
        contrastes["classificacao"].eq("quartil_nloc")
        & contrastes["ferramenta_a"].eq("MENTOR") & contrastes["ferramenta_b"].eq("CLARA")
    ].set_index("faixa").reindex(quartis)
    fig = plt.figure(figsize=(10, 4.4), layout="constrained")
    grade = fig.add_gridspec(2, 2, width_ratios=[1.25, 1], height_ratios=[0.85, 1])
    ax = fig.add_subplot(grade[0, :])
    posicoes = np.arange(len(quartis))
    for offset, ferramenta, marca in zip((-0.17, 0, 0.17), FERRAMENTAS, ("o", "s", "^"), strict=True):
        recorte = t[t["ferramenta"].eq(ferramenta)].set_index("faixa").reindex(quartis)
        v = recorte["taxa"] * 100
        ax.errorbar(posicoes + offset, v,
                    yerr=[v - recorte["ic95_inf"] * 100, recorte["ic95_sup"] * 100 - v],
                    color=CORES[ferramenta], fmt=marca, capsize=3, label=ferramenta)
    ax.set_xticks(posicoes, [f"{nome}\nn={n}" for nome, n in zip(legenda, pares["n_programas"], strict=True)])
    ax.set(ylim=(-3, 104), yticks=[0, 50, 100], ylabel="Aceitos (%)",
           title="(a) Sucesso por programa nas mesmas faixas de NLOC")
    ax.legend(frameon=False, ncol=3, loc="upper right")
    estilo_grafico(ax, "y")

    ax = fig.add_subplot(grade[1, 0])
    ax.axvline(0, color="#52616f", linestyle="--", linewidth=1.1)
    barra_intervalo(ax, pares["delta_pp"].to_numpy(), posicoes,
                    pares["ic95_inf_pp"].to_numpy(), pares["ic95_sup_pp"].to_numpy(), CORES["MENTOR"])
    ax.set_yticks(posicoes, quartis)
    ax.tick_params(axis="y", length=0)
    ax.set(ylim=(3.55, -0.57), xticks=[0, 10, 20, 30], xlabel="MENTOR − CLARA (p.p.)")
    ax.set_title("(b) Diferenças pareadas e IC95%", loc="left")
    estilo_grafico(ax, "x")
    ax.spines["left"].set_visible(False)

    tabela = fig.add_subplot(grade[1, 1], sharey=ax)
    tabela.set(xlim=(0, 1))
    tabela.axis("off")
    tabela.text(0.45, -0.45, "Δ [IC95%], p.p.", weight="bold", va="center", ha="center")
    tabela.text(0.94, -0.45, "p Holm", weight="bold", va="center", ha="right")
    for y, linha in zip(posicoes, pares.itertuples(), strict=True):
        tabela.text(0.45, y, f"{numero(linha.delta_pp)} [{numero(linha.ic95_inf_pp)}; {numero(linha.ic95_sup_pp)}]",
                    va="center", ha="center")
        tabela.text(0.94, y, valor_p(linha.p_holm), va="center", ha="right")
    salvar(fig, pasta, "figura_2_sucesso_e_contrastes_por_quartil")


def graficos_dos_slides(taxas: pd.DataFrame, contrastes: pd.DataFrame,
                       faixas: pd.DataFrame, pasta: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.5), layout="constrained")
    boxplot_exercicios(ax, taxas, exemplo="lab02/ex09")
    ax.set_title("Cada linha liga as taxas do mesmo exercício")
    salvar(fig, pasta, "slide_5_pareamento_com_exemplo")

    principal = contrastes.iloc[0]
    fig, ax = plt.subplots(figsize=(9.4, 2.9), layout="constrained")
    barra_intervalo(ax, principal.delta_pp, 0, principal.ic95_inf_pp, principal.ic95_sup_pp, CORES["MENTOR"])
    ax.axvline(0, color="#516477", linestyle="--", linewidth=1)
    ax.set(xlim=(-10, 30), ylim=(-0.4, 0.48), yticks=[], xlabel="MENTOR − CLARA (p.p.)",
           title=f"Estimativa por exercício e IC95% (p = {valor_p(principal.p_exato, 3)})")
    for valor in (principal.ic95_inf_pp, principal.delta_pp, principal.ic95_sup_pp):
        ax.annotate(numero(valor, sinal=True), (valor, 0), xytext=(0, 14),
                    textcoords="offset points", ha="center")
    estilo_grafico(ax, "x")
    salvar(fig, pasta, "slide_6_intervalo_da_hipotese_principal")

    fig, ax = plt.subplots(figsize=(11.7, 4.2), layout="constrained")
    ordenado = contrastes.sort_values("p_holm")
    ax.axvline(0, color="#52616f", linestyle="--", linewidth=1.1)
    rotulos = []
    for y, linha in enumerate(ordenado.itertuples()):
        sig = linha.p_holm < ALPHA
        cor = "#137265" if sig else "#6a7d8c"
        barra_intervalo(ax, linha.delta_pp, y, linha.ic95_inf_pp, linha.ic95_sup_pp, cor)
        p_formatado = valor_p(linha.p_holm, 5 if linha.p_holm < 0.001 else 3)
        ax.text(55, y, f"p {p_formatado}" if p_formatado.startswith("<") else f"p = {p_formatado}",
                color=cor, va="center", fontweight="bold")
        ax.text(70, y, "Significativo" if sig else "Inconclusivo", color=cor, va="center")
        rotulos.append(f"{linha.ferramenta_a} × {linha.ferramenta_b}\n{numero(linha.delta_pp, sinal=True)} p.p.")
    ax.set_yticks(range(len(rotulos)), rotulos)
    ax.set(xlim=(-10, 87), ylim=(2.55, -0.55), xticks=range(-10, 51, 10),
           xlabel="Diferença média nos 25 exercícios e IC95% (p.p.)",
           title="Comparações pareadas com ajuste de Holm")
    estilo_grafico(ax, "x")
    salvar(fig, pasta, "slide_7_contrastes_com_holm")

    nloc = faixas[
        faixas["classificacao"].eq("quartil_nloc")
        & faixas["ferramenta_a"].eq("MENTOR") & faixas["ferramenta_b"].eq("CLARA")
    ]
    fig, ax = plt.subplots(figsize=(9, 3.8), layout="constrained")
    marca = nloc["delta_pp"].idxmax()
    barras = ax.bar(nloc["faixa"], nloc["delta_pp"],
                    color=["#c76c2b" if i == marca else "#318775" for i in nloc.index])
    ax.bar_label(barras, labels=[numero(v, sinal=True) for v in nloc["delta_pp"]], padding=4)
    ax.set(ylim=(0, max(nloc["delta_pp"]) * 1.2), ylabel="Diferença MENTOR − CLARA (p.p.)",
           xlabel="Quartis de linhas de código", title="Diferença pareada por tamanho")
    estilo_grafico(ax, "y")
    salvar(fig, pasta, "slide_8_diferenca_por_tamanho")


def salvar_csv(pasta: Path, nome: str, dados: pd.DataFrame, index: bool = False) -> None:
    dados.to_csv(pasta / f"{nome}.csv", index=index, encoding="utf-8-sig", float_format="%.12g")


def salvar_json(pasta: Path, nome: str, dados: dict) -> None:
    (pasta / f"{nome}.json").write_text(
        json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def metadados(fontes: dict[str, Path]) -> dict:
    return {
        "execucao_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "semente": SEED,
        "repeticoes_bootstrap_e_friedman": REPETICOES,
        "alpha": ALPHA,
        "arquivos": {
            nome: {"url": FONTES[nome], "sha256": sha256(path), "confere_com_artigo": sha256(path) == SHA256[nome]}
            for nome, path in fontes.items()
        },
        "dependencias": {
            pacote: version(pacote)
            for pacote in ("numpy", "pandas", "scipy", "statsmodels", "matplotlib", "lizard", "pycparser")
        },
        "criterios": {
            "bloco_em_c": "lab/exercise, com o mesmo peso para cada um dos 25 enunciados",
            "sucesso_em_c": ESTADOS,
            "nloc_cc_funcoes": "Lizard sobre o código C original",
            "aninhamento": "profundidade de if, for, while, do-while e switch com pycparser, sem expansão de macros",
            "faixas": "ICs pareados normais com variância empírica e testes por programa sem ajuste de agrupamento",
            "bootstrap": "reamostragem percentil de exercícios com os mesmos sorteios nos três contrastes",
            "gee": "MENTOR e CLARA, binomial, troca constante, covariância robusta por exercício",
            "java": "um bug conta como reparado quando existe ao menos um patch marcado correct",
        },
    }


def executar(dados: Path, saida: Path, apenas_c: bool) -> None:
    dados.mkdir(parents=True, exist_ok=True)
    saida.mkdir(parents=True, exist_ok=True)
    graficos = saida / "graficos"
    graficos.mkdir(exist_ok=True)
    nomes = list(FONTES)[:2] if apenas_c else list(FONTES)
    fontes = {nome: obter_fonte(dados, nome) for nome in nomes}
    programas = analise_estatica(
        carregar_programas(fontes["mentor-fonte.zip"]), fontes["c-pack-009c469.zip"]
    )
    n, aceitos = quantidades_por_exercicio(programas)
    taxas_ex = aceitos.div(n, axis=0)
    totais = programas[list(FERRAMENTAS)].sum()
    global_ = pd.DataFrame(
        {"ferramenta": FERRAMENTAS, "aceitos": totais.to_numpy(), "n_programas": len(programas),
         "taxa_global": totais.to_numpy() / len(programas), "taxa_media_por_exercicio": taxas_ex.mean().to_numpy()}
    )
    pares = contrastes_por_exercicio(n, aceitos)
    friedman = friedman_permutado(taxas_ex)
    taxas_faixa, testes_faixa, pares_faixa = analises_por_faixa(programas)
    gee = ajustar_gee(programas)
    rho = spearmanr(programas["nloc"], programas["cc_media"], nan_policy="omit")
    cruzamento = contagens_pareadas(programas["MENTOR"], programas["CLARA"])

    salvar_csv(saida, "programas_c_metricas_e_resultados", programas, index=True)
    salvar_csv(saida, "taxas_globais_c", global_)
    salvar_csv(saida, "taxas_por_exercicio", pd.concat([n, taxas_ex], axis=1), index=True)
    salvar_csv(saida, "contagens_por_exercicio", pd.concat([n, aceitos], axis=1), index=True)
    salvar_csv(saida, "contrastes_pareados_por_exercicio", pares)
    salvar_csv(saida, "taxas_por_faixa_wilson", taxas_faixa)
    salvar_csv(saida, "testes_globais_por_faixa", testes_faixa)
    salvar_csv(saida, "contrastes_por_faixa_mcnemar_holm", pares_faixa)
    salvar_csv(saida, "descritivas_por_ferramenta_e_exercicio", taxas_ex.describe(), index=True)

    resumo = {
        "n_programas": len(programas),
        "n_exercicios": len(n),
        "pareamento_mentor_clara_por_programa": cruzamento,
        "delta_global_pp": float((totais["MENTOR"] - totais["CLARA"]) * 100 / len(programas)),
        "friedman_por_exercicio": friedman,
        "gee": gee,
        "tamanho_complexidade_spearman": {"rho": float(rho.statistic), "p_descritivo": float(rho.pvalue)},
        "falhas_ast": int(programas["aninhamento"].isna().sum()),
        "cortes": {nome: list(cortes) for nome, (_, cortes, _) in RECORTES.items()},
        "n_por_classificacao": {
            nome: {str(faixa): int(qtd) for faixa, qtd in programas[nome].value_counts(sort=False).items()}
            for nome in RECORTES
        },
    }
    if not apenas_c:
        bugs, java = analise_java(fontes["single_line_bug_list.txt"], fontes["result-d4j.txt"])
        salvar_csv(saida, "java_pareado_por_bug", bugs)
        salvar_csv(saida, "java_descritiva_defects4j", java)
        resumo["java"] = {
            "arquivo_por_bug": java.to_dict("records"),
            "totais_publicados_nos_artigos": {"AlphaRepair": 50, "TBar": 40},
        }
    salvar_json(saida, "resumo_estatistico", resumo)
    salvar_json(saida, "fontes_e_versoes", metadados(fontes))

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.titleweight": "bold"})
    figura_1(programas, taxas_ex, float(rho.statistic), graficos)
    figura_2(taxas_faixa, pares_faixa, graficos)
    graficos_dos_slides(taxas_ex, pares, pares_faixa, graficos)

    linha = pares.iloc[0]
    print(f"C: {len(programas)} programas, {len(n)} exercícios e {resumo['falhas_ast']} falhas de AST.")
    print(f"MENTOR – CLARA: {numero(linha.delta_pp, sinal=True)} p.p., "
          f"IC95% {numero(linha.ic95_inf_pp)} a {numero(linha.ic95_sup_pp)}, p = {valor_p(linha.p_exato, 3)}.")
    print(f"Friedman: Q = {numero(friedman['q'], 2)}, p {valor_p(friedman['p_permutacao'])}.")
    if not apenas_c:
        total = java[java["grupo"].eq("total")].iloc[0]
        print(f"Java: {total.n_bugs} bugs, AlphaRepair {total.AlphaRepair}, TBar {total.TBar}.")
    print(f"Arquivos e gráficos em {saida.resolve()}")


def main() -> None:
    # Evita UnicodeEncodeError ao imprimir "−" em consoles ou arquivos cp1252.
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    pasta_script = Path(__file__).resolve().parent
    dados_padrao, saida_padrao = pasta_script / "dados_reparo", pasta_script / "resultados_reparo"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dados", type=Path, default=dados_padrao,
                        help="Pasta de download ou cache dos dados públicos.")
    parser.add_argument("--saida", type=Path, default=saida_padrao,
                        help="Pasta dos resultados e figuras.")
    parser.add_argument("--apenas-c", action="store_true", help="Executa somente a análise da base em C.")
    args = parser.parse_args()
    executar(args.dados, args.saida, args.apenas_c)


if __name__ == "__main__":
    main()
