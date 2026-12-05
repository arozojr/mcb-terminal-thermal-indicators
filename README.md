# Indicadores térmicos transitórios para identificação de torque reduzido em bornes de minidisjuntores

[Versão em inglês](README.en.md)

**Dados e código do artigo** de Fábio Arozo de Albuquerque Júnior, Raimundo Cláudio Souza Gomes, Angilberto Muniz Ferreira Sobrinho e Israel Gondres Torné. PPGEEL, Universidade do Estado do Amazonas.

O estudo avalia se o aquecimento da isolação do cabo junto ao borne permite identificar os dois menores ajustes nominais de aperto. **Uma classificação negativa ainda admite subaperto importante.**

## Como reproduzir a classificação

Execute na raiz do repositório, preferencialmente em um ambiente virtual com Python 3.12.

```bash
python -m pip install -r requirements-loso.txt
python codigo/validacao_loso.py
python codigo/verificar_loso.py
```

O primeiro script lê os registros brutos e gera os arquivos de [resultados/validacao](resultados/validacao/). O segundo executa cinco testes de consistência com o manuscrito. A execução dispensa rodar a análise exploratória previamente.

## Bancada e campanha experimental

Os 38 ensaios utilizaram o mesmo minidisjuntor Siemens monopolar de 10 A, curva C, e a mesma ponta de um cabo flexível de cobre com isolação de PVC, seção de 1,5 mm² e conexão direta ao borne de saída. O Ch1 permaneceu na mesma posição, preso à isolação com abraçadeiras e interface térmica de silicone. Cada ensaio corresponde a um reaperto seguido de um pulso de aproximadamente 180 s com carga resistiva de 1.440 W e corrente próxima de 11 A.

| Conjunto | Experimentos | Distribuição |
|---|---|---|
| Desenvolvimento | 200–229 | 30 reapertos, seis por nível, em quatro sessões de 4, 5, 13 e 8 ensaios |
| Teste posterior (Bloco A) | 300–307 | Oito reapertos na quinta sessão, em ordem sorteada, dois por nível em T5, T10, T25 e T100 |

### Classes e interpretação física

- **Positiva (T5–T10)** inclui os ajustes de 5% e 10% do torque de referência de 2,5 N·m.
- **Negativa (T25–T100)** inclui os ajustes de 25%, 50% e 100%. T25 e T50 ficam abaixo do mínimo de 2,5 N·m indicado pelo fabricante.

Os valores de 0,12 e 0,25 N·m foram programados na chave para T5 e T10. Ambos ficam abaixo da faixa de medição especificada, que começa em 0,60 N·m. Os rótulos identificam condições nominais. A triagem não determina o torque efetivamente aplicado.

## Dados de entrada

Em [ensaios.csv](dados/ensaios.csv), cada linha descreve um ensaio. O campo `id` liga os dois arquivos. Os campos `torque_pct`, `torque_Nm` e `nivel` descrevem o ajuste nominal. Os campos `conjunto` e `sessao` definem as divisões dos dados.

### [leituras_1hz.csv](dados/leituras_1hz.csv)

| Coluna | Unidade | Descrição |
|---|---|---|
| `id` | — | Ensaio (um reaperto do borne e um pulso de carga) |
| `timestamp_local` | — | Data e hora (America/Manaus, UTC−4) |
| `volt_V`, `curr_A`, `power_W`, `pf` | V, A, W, — | Tensão, corrente, potência e fator de potência (PZEM-016) |
| `temp_1_C`, `hum_1_pct` | °C, % | SHT40 Ch1, fixado à isolação do cabo junto ao borne de saída, com *pad* térmico |
| `temp_8_C`, `hum_8_pct` | °C, % | SHT40 Ch8, ar ambiente |
| `load_state` | — | Estado do relé (ON/OFF) |

Cada registro de 1 s reúne a média de quatro leituras de cada SHT40 e a leitura de corrente do mesmo segundo. As linhas só com `load_state` marcam o acionamento e o desligamento do relé. No Exp 210 o PZEM-016 deixou de responder durante o resfriamento (depois do pulso); esse trecho não é usado na análise.

## Indicadores térmicos

Define-se D como a temperatura de Ch1 menos a de Ch8. O primeiro registro acima de 1 A marca o início do pulso. O primeiro registro posterior com corrente de até 1 A marca o fim. A linha de base D₀ é a média de D nos 10 s anteriores ao pulso, excluindo o instante inicial. J é a média dos quadrados da corrente entre 10 e 90 s.

As inclinações b₁ e b₂ são estimadas por mínimos quadrados, em °C/min, de 30 a 90 s e de 90 s ao fim do pulso, respectivamente.

| Código | Indicador | Cálculo |
|---|---|---|
| R | R₃₀:₉₀ | 1.000 × b₁ / J, em m°C/(min·A²) |
| A | A₉₀ | 1.000 × (média de D entre 87 e 89 s − D₀) / J, em m°C/A² |
| Q | Qβ | b₂ / b₁, adimensional |
| AQ | Modelo conjunto | A e Q como dois preditores |

## Validação e resultados esperados

A regressão logística binária usa regularização L2, C = 1 e pesos de classe balanceados. A padronização, os pesos e os coeficientes são ajustados apenas com a parcela de treino de cada partição.

- **LOSO** reserva uma sessão inteira de desenvolvimento por vez.
- **LOO** reserva um reaperto por vez.
- **TEST** ajusta os modelos com os 30 ensaios de desenvolvimento e aplica-os aos oito da quinta sessão.

A acurácia balanceada (AB) é a média da sensibilidade e da especificidade calculadas sobre as previsões reunidas, com corte de 0,5 e sem rejeição. Na análise com rejeição, os escores até 0,4 indicam a classe negativa e os escores a partir de 0,6 indicam a positiva. Os demais são inconclusivos. Os escores não foram calibrados para uso em campo.

A/I/E representa acertos, inconclusivos e erros, nessa ordem.

| Modelo | LOO AB | LOSO AB | LOSO A/I/E | Sessão 5 A/I/E |
|---|---:|---:|---:|---:|
| R | 83,3% | 83,3% | 21/7/2 | 5/2/1 |
| A | 86,1% | 86,1% | 23/4/3 | 6/2/0 |
| Q | 72,2% | 72,2% | 18/6/6 | 8/0/0 |
| AQ | 93,1% | 90,3% | 24/4/2 | 8/0/0 |
| Sequencial | — | — | 24/3/3 | 8/0/0 |

A regra sequencial usa A aos 90 s e aplica AQ ao fim do pulso somente nos casos inconclusivos. Em LOSO, houve 26 decisões antecipadas, incluindo os três erros. Dos 12 positivos, nove foram identificados, dois receberam classificação negativa e um permaneceu inconclusivo. Na quinta sessão, seis decisões ocorreram aos 90 s e duas ao fim do pulso.

A escolha de indicadores com os dados de desenvolvimento pode favorecer as estimativas internas. A quinta sessão avalia a mesma montagem em outro momento. A transferência para outros dispositivos e condições de carga permanece por investigar.

## Arquivos gerados em resultados/validacao

| Arquivo | Conteúdo |
|---|---|
| [metricas.csv](resultados/validacao/metricas.csv) | Acurácia balanceada, sensibilidade e especificidade sem rejeição, além de cobertura e contagens por classe com rejeição |
| [previsoes.csv](resultados/validacao/previsoes.csv) | Escores, decisões e etapa de classificação por ensaio |
| [coeficientes.csv](resultados/validacao/coeficientes.csv) | Coeficientes nas unidades originais e sessões de treino. As linhas TEST correspondem ao ajuste final |
| [indicadores.csv](resultados/validacao/indicadores.csv) | Indicadores por ensaio, inclinação e desvio-padrão de D entre −55 s e o início do pulso, excluindo o instante zero |
| [bloco_A.csv](resultados/validacao/bloco_A.csv) | Comparação com o limiar da campanha anterior |
| [config.json](resultados/validacao/config.json) | Limites de decisão e identificadores SHA-256 dos arquivos de entrada |

## Comparação com a campanha anterior

Na [campanha anterior](https://github.com/arozojr/mcb-terminal-thermal-transients), ensaios 49–77, a rampa foi normalizada pela média dos quadrados da corrente entre 10 s e 5 s antes do desligamento. A reprodução do critério original exige, portanto, leituras posteriores aos 90 s.

Na nova montagem, os oito ensaios do Bloco A excederam o limiar anterior de 11,65 m°C/(min·A²). Houve quatro acertos e quatro falsos positivos, abaixo da meta de sete acertos. Os dados não permitem atribuir essa diferença exclusivamente à remontagem do sensor.

## Análises exploratórias

```bash
python -m pip install -r requirements.txt
python codigo/analise.py
```

Essa rotina mantém as comparações exploratórias, incluindo outros classificadores e validação em cinco partições repetida 50 vezes. Grava `indicadores_por_ensaio.csv`, `teste.csv` e `resultados.txt` diretamente em `resultados/`. Para a validação por sessão do artigo, consulte a subpasta `validacao/`.

## Licença e citação

Os autores indicam CC BY 4.0 para os dados e MIT para o código. Ao utilizar o material, cite o artigo e informe a versão ou o commit consultado.
