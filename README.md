# Taxas de sucesso de ferramentas de reparo de código

Projeto final de Métodos de Computação Experimental e Quantitativa, Engenharia de Software, PUC-Campinas.

## Pergunta de pesquisa

Nos exercícios introdutórios em C, qual é a diferença na taxa de sucesso do MENTOR em relação ao CLARA quando as ferramentas são avaliadas nos mesmos programas? O estudo também compara as duas ferramentas ao Verifix e apresenta, separadamente, uma análise descritiva de AlphaRepair e TBar em Java.

## Como reproduzir

São três comandos, e a execução leva cerca de 1 a 2 minutos. Os dados públicos já estão neste repositório, em `dados_reparo/`, então a análise não depende de internet. A internet só é necessária para instalar as bibliotecas Python. O script não executa ferramentas de reparo nem programas dos estudantes: ele lê os resultados publicados e mede os arquivos C.

**Requisito:** Python **3.11, 3.12 ou 3.13** (recomendamos 3.12). O Python 3.14 **não** funciona, porque as versões fixadas das bibliotecas não têm instaladores para ele. Para conferir a versão instalada:

- Windows: `py -3.12 --version`
- Linux e macOS: `python3.12 --version`

Se o comando não for encontrado, instale o Python 3.12 em <https://www.python.org/downloads/>. No Windows, mantenha marcada a opção do inicializador `py` durante a instalação.

**1. Obtenha o repositório.** Use `git clone https://github.com/CauaMDS1/Metodos-analise-ferramentas-de-reparo.git` ou, no GitHub, clique em **Code → Download ZIP** e extraia o arquivo. Depois abra um terminal **dentro da pasta extraída**, onde está o arquivo `analise_reparo.py`.

**2. Crie o ambiente, instale as bibliotecas e rode a análise.**

Windows (PowerShell ou Prompt de Comando):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe analise_reparo.py
```

Linux e macOS:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python analise_reparo.py
```

Com Python 3.11 ou 3.13, troque `3.12` pela versão instalada. Não é preciso ativar o ambiente virtual: os comandos acima chamam o Python do ambiente diretamente.

**3. Confira a saída.** O terminal deve terminar exatamente com estas linhas (o caminho da última linha muda conforme a pasta):

```text
C: 1431 programas, 25 exercícios e 66 falhas de AST.
MENTOR – CLARA: +9,7 p.p., IC95% −4,4 a 24,0, p = 0,202.
Friedman: Q = 18,84, p <0,0001.
Java: 140 bugs, AlphaRepair 47, TBar 37.
Arquivos e gráficos em .../resultados_reparo
```

Na primeira execução, o matplotlib pode mostrar a mensagem `Matplotlib is building the font cache`. Ela é normal e não indica erro.

Os resultados são determinísticos: o bootstrap e o teste de Friedman por permutação usam 50.000 reamostragens com semente 2026, e duas execuções geram arquivos idênticos. Os números da saída coincidem com o Resumo, as Tabelas 1 e 2 e as Seções 4.2 e 4.3 do artigo.

## Arquivos gerados

| Arquivo em `resultados_reparo/` | Conteúdo | No artigo |
| --- | --- | --- |
| `taxas_globais_c.csv` | Reparos aceitos e taxas das três ferramentas. | Tabela 1 |
| `contrastes_pareados_por_exercicio.csv` | Diferenças em p.p., IC95% bootstrap, d_z e valores de p exatos e ajustados por Holm. | Tabela 2 e Resumo |
| `resumo_estatistico.json` | Contagens pareadas, Friedman por exercício, Spearman, falhas de AST, tamanho das faixas e modelo GEE. | Seções 4.1 e 4.2 |
| `contrastes_por_faixa_mcnemar_holm.csv`, `taxas_por_faixa_wilson.csv` e `testes_globais_por_faixa.csv` | Análises por quartil de NLOC e demais classificações. | Seção 4.2 e Figura 2 |
| `java_descritiva_defects4j.csv` e `java_pareado_por_bug.csv` | Contagens em Java e resultado de cada ferramenta por bug. | Seção 4.3 |
| `programas_c_metricas_e_resultados.csv`, `taxas_por_exercicio.csv`, `contagens_por_exercicio.csv` e `descritivas_por_ferramenta_e_exercicio.csv` | Dados derivados por programa e por exercício. | Suplemento |
| `fontes_e_versoes.json` | URLs, hashes SHA-256 dos dados, versões das bibliotecas e critérios usados. | Disponibilidade de dados |
| `graficos/figura_1_*.png` e `graficos/figura_2_*.png` | Figuras do artigo. | Figuras 1 e 2 |
| `graficos/slide_*.png` | Gráficos da apresentação. | Vídeo |

A unidade do contraste principal é o exercício, com o mesmo peso para cada um dos 25 exercícios.

## Fontes dos dados

Data de acesso registrada no artigo: 30/11/2026. Cópias exatas dos arquivos estão em `dados_reparo/`. A cada execução, o script confere o SHA-256 de cada arquivo e avisa se algum diferir do usado no artigo. Se um arquivo for apagado, o script o baixa novamente da fonte original. Licenças e hashes estão em [`dados_reparo/LEIA-ME.md`](dados_reparo/LEIA-ME.md).

| Fonte | Versão e conteúdo utilizado | Licença da fonte |
| --- | --- | --- |
| [Artefato MENTOR](https://doi.org/10.5281/zenodo.15678692) | Versão `jss26`. Banco SQLite com o status de reparo de MENTOR, CLARA e Verifix para cada programa em C. | CC BY 4.0 nos metadados do Zenodo e MIT no código do pacote. |
| [C-Pack-IPAs](https://github.com/pmorvalho/C-Pack-IPAs/tree/009c469) | Commit `009c469`. Código C original usado para medir tamanho, complexidade, funções e aninhamento. | [MIT](https://github.com/pmorvalho/C-Pack-IPAs/blob/009c469/LICENSE.md) |
| [BenchmarkingAPR](https://github.com/mutrepair/BenchmarkingAPR/tree/b6cbf39373ff6133e160007014f6e42c285d2368) | Commit `b6cbf39373ff6133e160007014f6e42c285d2368`. Lista de bugs com correção de uma linha e registros de avaliação dos patches em Defects4J 2.0.0. | [MIT](https://github.com/mutrepair/BenchmarkingAPR/blob/b6cbf39373ff6133e160007014f6e42c285d2368/LICENSE) |

## Opções

- `--apenas-c`: roda só a análise em C.
- `--dados PASTA` e `--saida PASTA`: escolhem outras pastas para os dados e os resultados.
