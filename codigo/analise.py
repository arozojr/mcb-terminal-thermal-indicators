"""
Indicadores térmicos transitórios em minidisjuntores — código do artigo.

Lê dados/leituras_1hz.csv e dados/ensaios.csv, calcula os indicadores de cada ensaio
(R_30:90, A_90 e Q_beta), as estatísticas descritivas e de associação, a análise da
dispersão entre reapertos, a validação cruzada dos classificadores, o modelo final e a
avaliação no conjunto de teste. Os resultados são impressos e gravados em resultados/.

Uso:  python codigo/analise.py           (a partir da raiz do repositório)
Requisitos: numpy, pandas, scipy, scikit-learn, statsmodels (só para o ICC da sessão).
"""
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.ensemble import RandomForestClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import LeaveOneOut, RepeatedStratifiedKFold, cross_val_predict
from sklearn.metrics import balanced_accuracy_score

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "resultados"
SAIDA.mkdir(exist_ok=True)
NIVEIS = [5, 10, 25, 50, 100]
SEMENTE = 1            # semente das partições repetidas e do bootstrap
LIMIAR_INC = 0.6       # decisão inconclusiva se a probabilidade da classe prevista < 0,6


# ---------------------------------------------------------------------------
# 1. Registros de 1 s e indicadores de cada ensaio
# ---------------------------------------------------------------------------
def registros_1s(g: pd.DataFrame) -> pd.DataFrame:
    """Um registro por leitura de corrente.

    Linhas sem corrente (marcas do relé e, no Exp 210, o resfriamento após falha do
    PZEM-016) são agrupadas com a leitura de corrente seguinte; grupos sem corrente
    no fim do registro são descartados. É a mesma regra da view usada no banco.
    """
    g = g.reset_index(drop=True)
    grupo = g["curr_A"].notna().cumsum().shift(fill_value=0)
    out = g.groupby(grupo).agg(
        ts=("ts", lambda s: s[g.loc[s.index, "curr_A"].notna()].max()),
        curr=("curr_A", "max"), t1=("temp_1_C", "mean"), t8=("temp_8_C", "mean"),
        n_curr=("curr_A", "count"))
    return out[out.n_curr == 1].drop(columns="n_curr").reset_index(drop=True)


def inclinacao(t, y):
    return np.polyfit(t, y, 1)[0] if len(t) >= 2 else np.nan


def indicadores(reg: pd.DataFrame) -> dict:
    """R_30:90, A_90 e Q_beta a partir de dT = T_Ch1 - T_Ch8."""
    t0 = reg.loc[reg.curr > 1, "ts"].min()
    depois = reg[(reg.ts > t0) & (reg.curr <= 1)]
    toff_ts = depois.ts.min() if len(depois) else reg.ts.max()
    r = reg[(reg.ts >= t0 - pd.Timedelta(seconds=60)) & (reg.ts <= toff_ts)].copy()
    r["t"] = (r.ts - t0).dt.total_seconds()
    t_off = (toff_ts - t0).total_seconds()
    r["dt"] = r.t1 - r.t8
    j = lambda a, b: r[(r.t >= a) & (r.t <= b)]
    i2 = (j(10, 90).curr ** 2).mean()                       # I^2 de 10 a 90 s
    b1 = inclinacao(j(30, 90).t / 60, j(30, 90).dt)         # degC/min, 30-90 s
    b2 = inclinacao(j(90, t_off).t / 60, j(90, t_off).dt)   # degC/min, 90 s - t_off
    base = r[(r.t >= -10) & (r.t < 0)].dt.mean()            # linha de base
    d90 = j(87, 89).dt.mean()
    pre = r[(r.t >= -55) & (r.t < 0)]
    return dict(t_off_s=t_off, i_rms_A=np.sqrt(i2),
                r_30_90=1000 * b1 / i2, a_90=1000 * (d90 - base) / i2, q_beta=b2 / b1,
                t_ar_C=r[(r.t >= -10) & (r.t < 0)].t8.mean(),
                dT_pre_C=pre.dt.mean(),
                deriva_ch1_C_min=inclinacao(pre.t / 60, pre.t1),
                inicio=t0, fim=toff_ts)


lei = pd.read_csv(RAIZ / "dados" / "leituras_1hz.csv")
lei["ts"] = pd.to_datetime(lei.timestamp_local)
ens = pd.read_csv(RAIZ / "dados" / "ensaios.csv")
ind = pd.DataFrame([dict(id=i, **indicadores(registros_1s(g.sort_values("ts", kind="stable"))))
                    for i, g in lei.groupby("id")])
d = ens.merge(ind, on="id").sort_values("inicio").reset_index(drop=True)
d["intervalo_min"] = (d.inicio - d.fim.shift()).dt.total_seconds() / 60
d["nivel_anterior"] = d.torque_pct.shift()
d["posicao_sessao"] = d.groupby("sessao").cumcount() + 1
d = d.sort_values("id").reset_index(drop=True)
d.drop(columns=["inicio", "fim"]).round(4).to_csv(SAIDA / "indicadores_por_ensaio.csv", index=False)
tr, te = d[d.conjunto == "treino"].copy(), d[d.conjunto == "teste"].copy()

VARS = {"R30:90": "r_30_90", "A90": "a_90", "Qb": "q_beta"}
linhas = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); linhas.append(s)

p(f"Ensaios: {len(tr)} de treino e {len(te)} de teste")
p(f"Corrente de patamar (treino): {tr.i_rms_A.min():.2f} a {tr.i_rms_A.max():.2f} A; "
  f"teste: {te.i_rms_A.min():.2f} a {te.i_rms_A.max():.2f} A; t_off {d.t_off_s.min():.0f} a {d.t_off_s.max():.0f} s")

# ---------------------------------------------------------------------------
# 2. Estatística descritiva e associação com o nível (treino)
# ---------------------------------------------------------------------------
p("\n=== Tabela de indicadores por nível (treino: média ± DP, CV%; teste: média) ===")
for n in NIVEIS:
    a, b = tr[tr.torque_pct == n], te[te.torque_pct == n]
    cel = []
    for v in VARS.values():
        cel.append(f"{a[v].mean():.3f}±{a[v].std():.3f} ({100*a[v].std()/a[v].mean():.1f}%)")
    tst = " | ".join(f"{b[v].mean():.3f}" if len(b) else "---" for v in VARS.values())
    p(f"T{n:<4} " + "  ".join(cel) + f"   teste: {tst}")

def eps2(h, n):  # tamanho de efeito de Kruskal-Wallis (Tomczak & Tomczak, 2014)
    return h * (n + 1) / (n ** 2 - 1)

rng = np.random.default_rng(SEMENTE)
p("\n=== Associação com o nível (treino) ===")
for nome, v in VARS.items():
    rho = stats.spearmanr(tr.torque_pct, tr[v]).statistic
    boot = []
    idx = np.arange(len(tr))
    for _ in range(10000):
        k = rng.choice(idx, len(idx))
        if tr.torque_pct.values[k].std() > 0:
            boot.append(stats.spearmanr(tr.torque_pct.values[k], tr[v].values[k]).statistic)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    kw = stats.kruskal(*[tr.loc[tr.torque_pct == n, v] for n in NIVEIS])
    s = tr[tr.torque_pct >= 25]
    rho3 = stats.spearmanr(s.torque_pct, s[v])
    kw3 = stats.kruskal(*[s.loc[s.torque_pct == n, v] for n in (25, 50, 100)])
    mw = stats.mannwhitneyu(tr.loc[tr.torque_pct == 5, v], tr.loc[tr.torque_pct == 10, v])
    p(f"{nome:7s} rho={rho:+.2f} [IC95% {lo:+.2f}; {hi:+.2f}]  eps2={eps2(kw.statistic, len(tr)):.2f}  |  "
      f"T25-T100: rho={rho3.statistic:+.2f} (p={rho3.pvalue:.2f}) eps2={eps2(kw3.statistic, len(s)):.2f}  |  "
      f"T5 x T10 Mann-Whitney p={mw.pvalue:.3f}")
p(f"Pearson R30:90 x A90 = {stats.pearsonr(tr.r_30_90, tr.a_90).statistic:.2f}; "
  f"Spearman Qb x A90 = {stats.spearmanr(tr.q_beta, tr.a_90).statistic:+.2f}, "
  f"Qb x R30:90 = {stats.spearmanr(tr.q_beta, tr.r_30_90).statistic:+.2f}")

# ---------------------------------------------------------------------------
# 3. Dispersão entre reapertos (treino)
# ---------------------------------------------------------------------------
p("\n=== Dispersão entre reapertos (resíduo em relação à média do nível, treino) ===")
for v in VARS.values():
    tr[f"res_{v}"] = tr[v] - tr.groupby("torque_pct")[v].transform("mean")
for col, rot in [("intervalo_min", "intervalo desde o pulso anterior"), ("deriva_ch1_C_min", "deriva do Ch1 antes do pulso"),
                 ("dT_pre_C", "dT antes do pulso"), ("t_ar_C", "temperatura do ar"),
                 ("posicao_sessao", "posição na sessão"), ("nivel_anterior", "nível do ensaio anterior")]:
    m = tr[col].notna()
    r = stats.spearmanr(tr.loc[m, col], tr.loc[m, "res_a_90"])
    p(f"A90 x {rot:34s} rho={r.statistic:+.2f} p={r.pvalue:.2f}  (n={m.sum()})")
curto = tr.intervalo_min < 35
p(f"Levene (intervalo < 35 min x demais), resíduo de A90: p={stats.levene(tr.loc[curto, 'res_a_90'], tr.loc[~curto, 'res_a_90']).pvalue:.2f}")
X = np.column_stack([np.ones(len(tr)), pd.get_dummies(tr.torque_pct, drop_first=True).astype(float), tr.t_ar_C])
for nome, v in VARS.items():
    y = tr[v].values
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ b; dof = len(y) - X.shape[1]
    se = np.sqrt(res @ res / dof * np.linalg.inv(X.T @ X)[-1, -1])
    tq = stats.t.ppf(.975, dof)
    p(f"Regressão {nome:7s} ~ nível + T_ar: {b[-1]:+.3f} por degC (IC95% {b[-1]-tq*se:+.3f} a {b[-1]+tq*se:+.3f}; "
      f"p={2*stats.t.sf(abs(b[-1]/se), dof):.2f})")
s34 = tr[tr.sessao.isin([3, 4])]
p(f"Só sessões 3 e 4: A90 x T_ar rho={stats.spearmanr(s34.t_ar_C, s34.res_a_90).statistic:+.2f} (n={len(s34)})")
try:
    import statsmodels.formula.api as smf
    for nome, v in VARS.items():
        mm = smf.mixedlm(f"{v} ~ C(torque_pct)", tr, groups=tr["sessao"]).fit(reml=True)
        var_s, var_e = float(mm.cov_re.iloc[0, 0]), mm.scale
        p(f"ICC da sessão ({nome}): {var_s/(var_s+var_e):.2f}")
except ImportError:
    p("statsmodels não instalado: ICC da sessão não calculado")

# ---------------------------------------------------------------------------
# 4. Classificação
# ---------------------------------------------------------------------------
def logistica():
    return make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced"))

PROBLEMAS = {
    "T5-T10 x T25-T100": (lambda df: df, lambda df: (df.torque_pct <= 10).astype(int)),
    "T5 x T25-T100 (sem T10)": (lambda df: df[df.torque_pct != 10], lambda df: (df.torque_pct == 5).astype(int)),
    "T5-T50 x T100": (lambda df: df, lambda df: (df.torque_pct < 100).astype(int)),
}
CONJUNTOS = {
    "T5-T10 x T25-T100": {"A90": ["a_90"], "R30:90": ["r_30_90"], "Qb": ["q_beta"], "A90+Qb": ["a_90", "q_beta"],
                          "R30:90+Qb": ["r_30_90", "q_beta"], "A90+R30:90+Qb": ["a_90", "r_30_90", "q_beta"],
                          "A90+R30:90+Qb+T_ar": ["a_90", "r_30_90", "q_beta", "t_ar_C"]},
    "T5 x T25-T100 (sem T10)": {"A90": ["a_90"], "A90+Qb": ["a_90", "q_beta"]},
    "T5-T50 x T100": {"A90": ["a_90"], "A90+Qb": ["a_90", "q_beta"], "R30:90+Qb": ["r_30_90", "q_beta"]},
}
cv5 = RepeatedStratifiedKFold(n_splits=5, n_repeats=50, random_state=SEMENTE)

def acur_5x50(modelo, X, y):
    """Acurácia balanceada em cada uma das 250 partições de teste."""
    s = []
    for a, b in cv5.split(X, y):
        m = modelo().fit(X[a], y[a])
        s.append(balanced_accuracy_score(y[b], m.predict(X[b])))
    return np.mean(s), np.std(s)

def cie(prob, y):
    """Certos, inconclusivos e errados com a regra de inconclusão."""
    conf = np.maximum(prob, 1 - prob)
    inc = conf < LIMIAR_INC
    ok = (prob >= .5).astype(int) == y
    return int((ok & ~inc).sum()), int(inc.sum()), int((~ok & ~inc).sum())

p("\n=== Validação cruzada (treino) e teste — regressão logística ===")
p("problema / indicadores: LOO | 5x50 (média ± DP) | teste certos/inconcl./errados")
for prob_nome, (filtro, rotulo) in PROBLEMAS.items():
    a, b = filtro(tr), filtro(te)
    ya, yb = rotulo(a).values, rotulo(b).values
    p(f"-- {prob_nome} (treino {len(a)}, teste {len(b)})")
    for nome, cols in CONJUNTOS[prob_nome].items():
        Xa, Xb = a[cols].values, b[cols].values
        loo = balanced_accuracy_score(ya, cross_val_predict(logistica(), Xa, ya, cv=LeaveOneOut()))
        mu, sd = acur_5x50(logistica, Xa, ya)
        c, i, e = cie(logistica().fit(Xa, ya).predict_proba(Xb)[:, 1], yb)
        p(f"   {nome:20s} {loo:.2f} | {mu:.2f} ± {sd:.2f} | {c}/{i}/{e}")

y3 = np.select([tr.torque_pct <= 10, tr.torque_pct < 100], [0, 1], 2)
p("-- Três classes (T5-T10 | T25-T50 | T100)")
for nome, cols in {"A90+Qb": ["a_90", "q_beta"], "R30:90+Qb": ["r_30_90", "q_beta"]}.items():
    X = tr[cols].values
    loo = balanced_accuracy_score(y3, cross_val_predict(logistica(), X, y3, cv=LeaveOneOut()))
    mu, sd = acur_5x50(logistica, X, y3)
    p(f"   {nome:20s} {loo:.2f} | {mu:.2f} ± {sd:.2f}")

y = (tr.torque_pct <= 10).astype(int).values
Xaq = tr[["a_90", "q_beta"]].values
p("-- Outros classificadores com A90+Qb (T5-T10 x T25-T100, 5x50)")
for nome, mk in {"SVM RBF": lambda: make_pipeline(StandardScaler(), SVC(class_weight="balanced")),
                 "Floresta aleatória": lambda: RandomForestClassifier(300, class_weight="balanced", random_state=0),
                 "k-NN (k=5)": lambda: make_pipeline(StandardScaler(), KNeighborsClassifier(5))}.items():
    mu, sd = acur_5x50(mk, Xaq, y)
    p(f"   {nome:20s} {mu:.2f} ± {sd:.2f}")

# erros e inconclusivos na LOO do modelo adotado e decisão em duas etapas
pa = cross_val_predict(logistica(), tr[["a_90"]].values, y, cv=LeaveOneOut(), method="predict_proba")[:, 1]
paq = cross_val_predict(logistica(), Xaq, y, cv=LeaveOneOut(), method="predict_proba")[:, 1]
inc_aq = np.maximum(paq, 1 - paq) < LIMIAR_INC
p(f"LOO A90+Qb: errados {tr.id.values[((paq >= .5) != y) & ~inc_aq].tolist()}, inconclusivos {tr.id.values[inc_aq].tolist()}")

def duas_etapas(pa, paq):
    """Aos 90 s com A90; se inconclusivo, no desligamento com A90+Qb."""
    dec, quando = [], []
    for x, z in zip(pa, paq):
        if max(x, 1 - x) >= LIMIAR_INC:
            dec.append(int(x >= .5)); quando.append(90)
        elif max(z, 1 - z) >= LIMIAR_INC:
            dec.append(int(z >= .5)); quando.append(180)
        else:
            dec.append(-1); quando.append(180)
    return np.array(dec), np.array(quando)

dec, quando = duas_etapas(pa, paq)
p(f"Duas etapas (LOO, treino): {int((quando == 90).sum())} decididos aos 90 s; "
  f"corretos {int((dec == y).sum())}, inconclusivos {tr.id.values[dec == -1].tolist()}, "
  f"errados {tr.id.values[(dec != y) & (dec != -1)].tolist()}")

# ---------------------------------------------------------------------------
# 5. Modelo final, limiar equivalente de A90 e teste
# ---------------------------------------------------------------------------
def coef_originais(m):
    sc, lr = m[0], m[-1]
    b = lr.coef_[0] / sc.scale_
    return lr.intercept_[0] - np.sum(lr.coef_[0] * sc.mean_ / sc.scale_), b

m_aq = logistica().fit(Xaq, y)
b0, b = coef_originais(m_aq)
p(f"\n=== Modelo adotado (30 ensaios) ===\nlogit p = {b[0]:.3f}*A90 {b[1]:+.2f}*Qb {b0:+.2f}")
m_a = logistica().fit(tr[["a_90"]].values, y)
c0, c = coef_originais(m_a)
lim = lambda pr: (np.log(pr / (1 - pr)) - c0) / c[0]
p(f"Modelo de A90: limiar {lim(.5):.2f} m°C/A², zona inconclusiva {lim(.4):.2f} a {lim(.6):.2f}")

yt = (te.torque_pct <= 10).astype(int).values
te["p_A"] = m_a.predict_proba(te[["a_90"]].values)[:, 1]
te["p_AQ"] = m_aq.predict_proba(te[["a_90", "q_beta"]].values)[:, 1]
dec_t, quando_t = duas_etapas(te.p_A.values, te.p_AQ.values)
te["decisao"] = np.where(dec_t == 1, "reduzido", np.where(dec_t == 0, "adequado", "inconclusivo"))
te["instante_s"] = quando_t
te["correta"] = dec_t == yt
c, i, e = cie(te.p_AQ.values, yt)
lo, hi = (lambda k, n, z=1.96: ((k/n + z*z/(2*n) - z*np.sqrt(k/n*(1-k/n)/n + z*z/(4*n*n))) / (1+z*z/n),
                                (k/n + z*z/(2*n) + z*np.sqrt(k/n*(1-k/n)/n + z*z/(4*n*n))) / (1+z*z/n)))(c, len(te))
p(f"\n=== Teste (Exp {te.id.min()}–{te.id.max()}) ===\nA90+Qb: {c} certos, {i} inconclusivos, {e} errados (IC95% Wilson {100*lo:.0f}–{100*hi:.0f}%)")
cols = ["id", "nivel", "a_90", "q_beta", "p_A", "p_AQ", "decisao", "instante_s", "correta"]
p(te.sort_values("inicio" if "inicio" in te else "id")[cols].round(3).to_string(index=False))
te[cols].round(4).to_csv(SAIDA / "teste.csv", index=False)

(SAIDA / "resultados.txt").write_text("\n".join(linhas), encoding="utf-8")
print(f"\nResultados gravados em {SAIDA}")
