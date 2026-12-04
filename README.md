# Taxas de sucesso de ferramentas de reparo de código

Projeto final de Métodos de Computação Experimental e Quantitativa, Engenharia de Software, PUC-Campinas.

## Pergunta de pesquisa

Nos exercícios introdutórios em C, qual é a diferença na taxa de sucesso do MENTOR em relação ao CLARA quando as ferramentas são avaliadas nos mesmos programas? O estudo também compara as duas ferramentas ao Verifix e apresenta, separadamente, uma análise descritiva de AlphaRepair e TBar em Java.

## Fontes dos dados

Data de acesso registrada no artigo: 30/11/2026. O script baixa os arquivos das fontes abaixo e registra URLs, hashes SHA-256 e versões das dependências em `resultados_reparo/fontes_e_versoes.json`.

| Fonte | Versão e conteúdo utilizado | Licença da fonte |
| --- | --- | --- |
| [Artefato MENTOR](https://doi.org/10.5281/zenodo.15678692) | Versão `jss26`. Banco SQLite com o status de reparo de MENTOR, CLARA e Verifix para cada programa em C. | CC BY 4.0 nos metadados do Zenodo e MIT no código do pacote. |
| [C-Pack-IPAs](https://github.com/pmorvalho/C-Pack-IPAs/tree/009c469) | Commit `009c469`. Código C original usado para medir tamanho, complexidade, funções e aninhamento. | [MIT](https://github.com/pmorvalho/C-Pack-IPAs/blob/009c469/LICENSE.md) |
| [BenchmarkingAPR](https://github.com/mutrepair/BenchmarkingAPR/tree/b6cbf39373ff6133e160007014f6e42c285d2368) | Commit `b6cbf39373ff6133e160007014f6e42c285d2368`. Lista de bugs com correção de uma linha e registros de avaliação dos patches em Defects4J 2.0.0. | [MIT](https://github.com/mutrepair/BenchmarkingAPR/blob/b6cbf39373ff6133e160007014f6e42c285d2368/LICENSE) |

## Como reproduzir

Clone ou baixe este repositório e abra a pasta no terminal. Use Python 3.11 a 3.13. A primeira execução precisa de acesso ao Zenodo e ao GitHub. O script lê os resultados publicados e calcula as métricas sobre os arquivos C. Basta Python para rodar a análise.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe analise_reparo.py
```

**Linux e macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python analise_reparo.py
```

As bases baixadas ficam em `dados_reparo/` e são reutilizadas nas próximas execuções. Use `--dados PASTA` ou `--saida PASTA` para escolher outros caminhos, ou `--apenas-c` para rodar só a análise em C. Se um download falhar, a mensagem indica a URL de origem, a pasta e o nome com que o arquivo deve ser salvo.

## Arquivos gerados e conferência

| Arquivo em `resultados_reparo/` | Conteúdo |
| --- | --- |
| `programas_c_metricas_e_resultados.csv` | Dados derivados por programa, com métricas e resultados das três ferramentas. |
| `taxas_globais_c.csv`, `taxas_por_exercicio.csv` e `contrastes_pareados_por_exercicio.csv` | Taxas, diferenças em pontos percentuais, IC95%, tamanho de efeito e valores de p exatos e ajustados por Holm. |
| `resumo_estatistico.json` | Contagens, teste de Friedman por exercício, correlação de Spearman e modelo GEE. |
| `java_descritiva_defects4j.csv` e `java_pareado_por_bug.csv` | Contagens em Java e resultado de cada ferramenta por bug. |
| `graficos/` | Duas figuras do artigo e quatro gráficos da apresentação, em PNG. |

A unidade do contraste principal é o exercício, com o mesmo peso para cada um dos 25 exercícios. O bootstrap percentil e o teste de Friedman por permutação usam 50.000 reamostragens ou permutações com semente 2026. Confira estes resultados na execução completa:

- C: 1.431 programas em 25 exercícios.
- MENTOR − CLARA: +9,7 pontos percentuais, IC95% de −4,4 a +24,0, p = 0,202.
- Friedman: Q = 18,84, p < 0,0001.
- Java: 140 bugs, com 47 reparados pelo AlphaRepair e 37 pelo TBar.

O limite inferior e o superior do IC95% para MENTOR − Verifix arredondam para +22,9 e +51,0 pontos percentuais nesta implementação, que compartilha as reamostragens entre os contrastes. A Tabela 2 do artigo registra +22,8 e +50,8. A diferença estimada de +37,0 pontos percentuais e o p ajustado por Holm de 0,00022 coincidem.
