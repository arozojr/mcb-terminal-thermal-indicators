# Indicadores térmicos transitórios em minidisjuntores — dados e código

Dados e código do artigo **"Análise experimental de indicadores térmicos transitórios para identificação de condições de aperto em conexões elétricas de minidisjuntores"** (F. A. de Albuquerque Júnior, R. C. S. Gomes, A. M. Ferreira Sobrinho e I. G. Torné — PPGEEL/EST/UEA).

Bancada: minidisjuntor Siemens de 10 A, curva C, monopolar; cabo de cobre/PVC flexível de 1,5 mm² ligado ao borne de saída sem terminal; carga resistiva de 1440 W (~11 A). Cada ensaio é um reaperto do borne em um nível de torque seguido de um único pulso de carga de ~180 s. Níveis: 5, 10, 25, 50 e 100% do torque de referência de 2,5 N·m (T5 a T100).

A versão anterior do estudo (ensaios 49 a 77) está em [mcb-terminal-thermal-transients](https://github.com/arozojr/mcb-terminal-thermal-transients).

## Conteúdo

| Arquivo | Descrição |
|---|---|
| `dados/leituras_1hz.csv` | Registros de 1 Hz dos 38 ensaios (Exp 200–229 e 300–307) |
| `dados/ensaios.csv` | Nível de torque, conjunto (treino/teste) e sessão de cada ensaio |
| `codigo/analise.py` | Calcula os indicadores e todas as estatísticas e classificações do artigo |
| `resultados/` | Saída de `analise.py` (gerada novamente a cada execução) |

### `dados/leituras_1hz.csv`

| Coluna | Unidade | Descrição |
|---|---|---|
| `id` | — | Ensaio (um reaperto do borne e um pulso de carga) |
| `timestamp_local` | — | Data e hora (America/Manaus, UTC−4) |
| `volt_V`, `curr_A`, `power_W`, `pf` | V, A, W, — | Tensão, corrente, potência e fator de potência (PZEM-016) |
| `temp_1_C`, `hum_1_pct` | °C, % | SHT40 Ch1, fixado à isolação do cabo junto ao borne de saída, com *pad* térmico |
| `temp_8_C`, `hum_8_pct` | °C, % | SHT40 Ch8, ar ambiente |
| `load_state` | — | Estado do relé (ON/OFF) |

Cada registro de 1 s reúne a média de quatro leituras de cada SHT40 e a leitura de corrente do mesmo segundo. As linhas só com `load_state` marcam o acionamento e o desligamento do relé. No Exp 210 o PZEM-016 deixou de responder durante o resfriamento (depois do pulso); esse trecho não é usado na análise.

### `dados/ensaios.csv`

`torque_pct` é o percentual do torque de referência de 2,5 N·m. `conjunto`: `treino` (Exp 200–229, seis por nível, quatro sessões) ou `teste` (Exp 300–307, dois em T5, T10, T25 e T100, medidos depois do treino, numa sessão separada, em ordem sorteada). Nenhum ensaio foi excluído.

## Indicadores

O sinal é ΔT = T_Ch1 − T_Ch8. O pulso começa (t = 0) no primeiro registro com corrente acima de 1 A e termina (t_off) no primeiro registro sem corrente após o patamar. Linha de base: média de ΔT de −10 a 0 s. I² é a média dos quadrados da corrente de 10 a 90 s.

- **R_30:90** = 1000 · β(30–90 s) / I², em m°C/(min·A²), com β a inclinação de ΔT em °C/min;
- **A_90** = 1000 · (ΔT médio de 87 a 89 s − linha de base) / I², em m°C/A²;
- **Q_β** = β(90 s–t_off) / β(30–90 s), adimensional.

## Como executar

```bash
pip install -r requirements.txt
python codigo/analise.py
```

O script imprime e grava em `resultados/`:
- `indicadores_por_ensaio.csv` — indicadores e condições de cada ensaio (corrente, temperatura do ar, intervalo desde o pulso anterior, ΔT e deriva do Ch1 antes do pulso);
- `teste.csv` — probabilidades e decisões nos ensaios de teste;
- `resultados.txt` — estatísticas descritivas e de associação, dispersão entre reapertos, validação cruzada (deixando um de fora e cinco partições × 50), modelo final e teste.

Classificador: regressão logística com pesos de classe balanceados e indicadores padronizados dentro de cada partição. Decisão inconclusiva quando a probabilidade da classe prevista fica abaixo de 0,6. Os resultados das cinco partições repetidas dependem da semente (`SEMENTE = 1`); outra semente muda o segundo decimal.

## Licença

Dados sob CC BY 4.0; código sob licença MIT.
