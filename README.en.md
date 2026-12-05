# Transient Thermal Indicators for Classifying the Tightening Condition of Miniature Circuit Breaker Terminals

[Leia em português](README.md)

Data and code for *Triagem de aperto muito reduzido em bornes de minidisjuntores pelo transitório térmico do cabo*.

Fábio Arozo de Albuquerque Júnior, Raimundo Cláudio Souza Gomes, Angilberto Muniz Ferreira Sobrinho and Israel Gondres Torné · PPGEEL, Universidade do Estado do Amazonas, Brazil.

This repository covers 38 re-tightening trials with a **1.5 mm² copper conductor**. The study asks whether early cable heating can flag the two lowest nominal tightening settings. A negative result **does not establish compliance** with the manufacturer's 2.5–3.0 N·m range.

## Reproduce the classification results

Run from the repository root, preferably in a clean Python 3.12 environment. The validation script reads both raw CSV files directly. It does not require the exploratory analysis to run first.

```bash
python -m pip install -r requirements-loso.txt
python codigo/validacao_loso.py
python codigo/verificar_loso.py
```

The last command checks the splits, decision boundaries, classification table, sequential outcomes, final coefficients and previous threshold against this dataset. Results are written to [resultados/validacao](resultados/validacao/). Rerunning replaces those generated files only.

## Experimental design

All 38 trials used the same Siemens 10 A type C single-pole miniature circuit breaker and the same stripped conductor end. Ch1 remained attached to the PVC insulation with cable ties and a silicone thermal pad throughout the campaign. Ch1 measured cable insulation temperature near the outgoing terminal. Ch8 measured ambient air temperature. Each re-tightening was followed by a roughly 180 s pulse through a nominal 1,440 W resistive load at about 11 A.

| Subset | Trials | Sessions | Settings |
|---|---|---|---|
| Development | 200–229 | 1–4 (4, 5, 13 and 8 trials) | Six per setting |
| Later test (Block A) | 300–307 | 5 | Two per setting except T50, in randomized order |

The positive group is T5–T10. The negative group comprises T25, T50 and T100. Numbers denote percentages of the 2.5 N·m reference. The programmed settings for T5 and T10 (0.12 and 0.25 N·m) fall below the tool's specified measurement range, which starts at 0.60 N·m. Labels describe nominal settings. The experiment establishes no physical torque threshold.

## Inputs and indicators

- [ensaios.csv](dados/ensaios.csv) contains one row per trial. Join on `id`. Use `conjunto` for the development/test split and `sessao` for grouping. Treat torque values as nominal.
- [leituras_1hz.csv](dados/leituras_1hz.csv) contains local timestamps (Manaus, UTC−4), electrical measurements, temperature, humidity and relay events. Each 1 s temperature record averages four SHT40 readings. Rows containing only relay state among the measurement fields mark switching events. The script groups readings by the next available current sample. In trial 210, the PZEM-016 stopped reporting during cooling, after the analysis window. All 38 trials were retained. Each trial contributes one feature vector.

| Field | Meaning |
|---|---|
| `timestamp_local` | Local time in Manaus (UTC−4) |
| `volt_V`, `curr_A`, `power_W`, `pf` | Voltage (V), current (A), active power (W), power factor |
| `temp_1_C`, `hum_1_pct` | Ch1 temperature (°C) and relative humidity (%) |
| `temp_8_C`, `hum_8_pct` | Ch8 temperature (°C) and relative humidity (%) |
| `load_state` | Relay state (ON/OFF) |

Time zero is the first measured current above 1 A. Pulse end is the first subsequent reading at or below 1 A. Let D = Ch1 − Ch8, D₀ be its mean over [−10, 0) s and J the mean squared current over [10, 90] s. Fit slopes b₁ and b₂ in °C/min by least squares over [30, 90] s and [90, pulse end], respectively.

| Code | Indicator | Definition |
|---|---|---|
| R | R₃₀:₉₀ | 1000 b₁ / J, m°C/(min·A²) |
| A | A₉₀ | 1000 (mean D over [87, 89] s − D₀) / J, m°C/A² |
| Q | Qβ | b₂ / b₁, dimensionless |
| AQ | Joint model | A and Q as separate predictors |

## Validation and results

LOSO holds out one entire development session per fold. LOO holds out one re-tightening. Standardization and balanced class weights are fitted using only the training observations in each fold. Logistic regression uses L2 regularization, C = 1 and LBFGS. For session 5, each model is refitted on the 30 development trials.

Balanced accuracy (BA) is the mean of sensitivity and specificity computed from pooled held-out predictions at a 0.5 cutoff. In the separate abstention analysis, scores ≤ 0.4 indicate T25–T100, scores ≥ 0.6 indicate T5–T10 and intermediate scores are inconclusive. Scores are uncalibrated. Decisions use unrounded values.

| Model | LOO BA | LOSO BA | LOSO C/U/E | Session 5 C/U/E |
|---|---:|---:|---:|---:|
| R | 83.3% | 83.3% | 21/7/2 | 5/2/1 |
| A | 86.1% | 86.1% | 23/4/3 | 6/2/0 |
| Q | 72.2% | 72.2% | 18/6/6 | 8/0/0 |
| AQ | 93.1% | 90.3% | 24/4/2 | 8/0/0 |
| Sequential | — | — | 24/3/3 | 8/0/0 |

C/U/E means correct, inconclusive and erroneous decisions. The sequential rule uses A at 90 s and consults AQ at pulse end only for inconclusive trials. In LOSO, it classified 26 trials early, including all three errors. Of 12 positives, nine were detected, two were missed and one remained inconclusive. In session 5, six decisions were early and two required AQ.

Feature selection used the development data and may favor internal estimates. Session 5 evaluates a later session on the same assembly. Generalization across devices, sensor mountings and load profiles remains untested.

## Generated files

| File in resultados/validacao | Contents |
|---|---|
| [metricas.csv](resultados/validacao/metricas.csv) | Pooled metrics, coverage, confusion counts and abstentions by true class |
| [previsoes.csv](resultados/validacao/previsoes.csv) | Held-out scores, decisions, stage, actual decision time and sequential outcome for each trial |
| [coeficientes.csv](resultados/validacao/coeficientes.csv) | Training sessions and logistic coefficients in original feature units. TEST rows describe final models |
| [indicadores.csv](resultados/validacao/indicadores.csv) | Full-precision indicators and supplementary pre-pulse diagnostics, including the slope and sample SD of D over [−55, 0) s |
| [bloco_A.csv](resultados/validacao/bloco_A.csv) | Earlier fixed threshold and current sequential rule on trials 300–307 |
| [config.json](resultados/validacao/config.json) | Decision limits and SHA-256 hashes of both input files |

### Previous campaign

The [earlier study](https://github.com/arozojr/mcb-terminal-thermal-transients) (trials 49–77) used a different sensor mounting and a fixed R threshold of 11.65 m°C/(min·A²). To reproduce that comparison, the script averages squared current from 10 s to 5 s before pulse end. This historical calculation uses readings beyond 90 s. All eight Block A trials exceeded the threshold, yielding four correct classifications and four false positives. The predefined target of seven correct classifications was missed. The contribution of remounting alone cannot be isolated.

### Additional analyses

For the original exploratory comparisons and descriptive statistics, install `requirements.txt` and run `python codigo/analise.py`. Its outputs are in the top level of `resultados/`. The repeated five-fold analysis there is separate from LOSO. The original script also evaluates alternative classifiers. Use the session-based results in `resultados/validacao/` for the manuscript.

## Reuse

The authors specify CC BY 4.0 for data and MIT for code. Cite the manuscript and identify the exact release or commit used.
