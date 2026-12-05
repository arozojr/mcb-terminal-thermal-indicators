"""Reproduce the article from raw 1 Hz records. Run python codigo/validacao_loso.py."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import LeaveOneGroupOut, LeaveOneOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resultados" / "validacao"
FEATURES = {"R": ["r_30_90"], "A": ["a_90"], "Q": ["q_beta"], "AQ": ["a_90", "q_beta"]}
LABEL = {1: "T5-T10", 0: "T25-T100", -1: "inconclusivo"}
LOW, HIGH = 0.4, 0.6
OLD_THRESHOLD = 11.65  # Previous campaign only. Different current normalization.

# Standalone copy of the repository's original 1 Hz grouping and feature definitions.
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


def extract(g):
    reg = registros_1s(g.sort_values("ts", kind="stable"))
    f = indicadores(reg)
    t = (reg.ts - f["inicio"]).dt.total_seconds()
    d = reg.t1 - reg.t8
    # Supplementary diagnostic: differential drift, independent of the model.
    pre = (t >= -55) & (t < 0)
    f["pre_n"] = int(pre.sum())
    f["pre_slope_C_min"] = inclinacao(t[pre] / 60, d[pre])
    f["pre_sd_C"] = d[pre].std()
    # Reconstruct the earlier rule using the entire 10 s to switch-off minus 5 s window.
    old = t.between(10, f["t_off_s"] - 5)
    f["r_original"] = f["r_30_90"] * f["i_rms_A"]**2 / reg.curr[old].pow(2).mean()
    return f


def load_data():
    meta = pd.read_csv(ROOT / "dados/ensaios.csv")
    raw = pd.read_csv(ROOT / "dados/leituras_1hz.csv")
    raw["ts"] = pd.to_datetime(raw.timestamp_local, format="mixed")
    if set(meta.id) != set(raw.id) or not meta.id.is_unique:
        raise ValueError("Trial IDs must match between files and be unique in ensaios.csv")
    if not meta.torque_pct.isin([5, 10, 25, 50, 100]).all() or meta.sessao.isna().any():
        raise ValueError("Invalid nominal torque or missing session")
    data = pd.DataFrame([dict(id=i, **extract(g)) for i, g in raw.groupby("id")])
    data = meta.merge(data, on="id", validate="one_to_one").sort_values("id")
    data["y"] = data.torque_pct.isin([5, 10]).astype(int)
    if not np.isfinite(data[["r_30_90", "a_90", "q_beta", "r_original"]]).all().all():
        raise ValueError("Non-finite indicator")
    return data


def decide(p):
    return np.select([p <= LOW, p >= HIGH], [0, 1], default=-1)


def predict(train, test, scheme, fold, models):
    if set(train.id) & set(test.id):
        raise ValueError("Trial overlap")
    if scheme != "LOO" and set(train.sessao) & set(test.sessao):
        raise ValueError("Session overlap")
    out = test[["id", "sessao", "nivel", "y"]].copy()
    out["scheme"], out["fold"] = scheme, fold
    out["actual"] = out.y.map(LABEL)
    for name, cols in FEATURES.items():
        # Scaling, balanced class weights and coefficients are fitted anew in each fold.
        pipe = make_pipeline(StandardScaler(), LogisticRegression(
            C=1.0, solver="lbfgs", class_weight="balanced", max_iter=1000, tol=1e-4))
        pipe.fit(train[cols], train.y)
        out["p_"+name] = pipe.predict_proba(test[cols])[:, 1]
        out["label_"+name] = pd.Series(decide(out["p_"+name]), index=out.index).map(LABEL)
        scaler, lr = pipe.steps[0][1], pipe.steps[1][1]
        b = lr.coef_[0] / scaler.scale_
        models.append(dict(scheme=scheme, fold=fold, model=name, n_train=len(train),
                           train_sessions="|".join(map(str, sorted(train.sessao.unique()))),
                           intercept=lr.intercept_[0] - b @ scaler.mean_, **dict(zip(cols, b))))
    first = decide(out.p_A)
    final = np.where(first == -1, decide(out.p_AQ), first)
    out["stage"] = np.where(first == -1, "pulse_end", "90s")
    out["time_s"] = np.where(first == -1, test.t_off_s, 90.)
    out["label_SEQ"] = pd.Series(final, index=out.index).map(LABEL)
    out["outcome"] = np.select(
        [final == -1, (final == 1) & (out.y == 1), (final == 0) & (out.y == 0), final == 1],
        ["inconclusive", "TP", "TN", "FP"], default="FN")
    return out


def summarize(g, name):
    y = g.y.to_numpy()
    pred = g["label_"+name].map({v:k for k,v in LABEL.items()}).to_numpy()
    row = dict(scheme=g.scheme.iloc[0], model=name, n=len(g))
    if name != "SEQ":
        forced = (g["p_"+name].to_numpy() >= 0.5).astype(int)
        sen = np.mean(forced[y == 1] == 1)
        spe = np.mean(forced[y == 0] == 0)
        row.update(sensitivity_forced=sen, specificity_forced=spe, BA_forced=(sen+spe)/2)
    # Counts below always allow abstention. Denominators include all trials.
    row.update(correct=int(sum(pred == y)), inconclusive=int(sum(pred == -1)),
               errors=int(sum((pred != -1) & (pred != y))), coverage=np.mean(pred != -1))
    for label, real, assigned in [("TP",1,1),("FN",1,0),("U_pos",1,-1),
                                  ("TN",0,0),("FP",0,1),("U_neg",0,-1)]:
        row[label] = int(sum((y == real) & (pred == assigned)))
    return row


def run():
    data = load_data()
    train = data[data.conjunto == "treino"].reset_index(drop=True)
    test = data[data.conjunto == "teste"].reset_index(drop=True)
    if (len(train),len(test),len(data)) != (30,8,38) or set(train.sessao) != {1,2,3,4} or set(test.sessao) != {5}:
        raise ValueError("Expected the article split: sessions 1–4 for development, session 5 for testing")
    models, predictions = [], []
    for a,b in LeaveOneGroupOut().split(train, groups=train.sessao):
        predictions.append(predict(train.iloc[a],train.iloc[b],"LOSO",int(train.sessao.iloc[b[0]]),models))
    for a,b in LeaveOneOut().split(train):
        predictions.append(predict(train.iloc[a],train.iloc[b],"LOO",int(train.id.iloc[b[0]]),models))
    predictions.append(predict(train,test,"TEST",5,models))
    pred = pd.concat(predictions,ignore_index=True)
    groups = pred.groupby("scheme",sort=False)
    metrics = pd.DataFrame([summarize(g,m) for _,g in groups for m in [*FEATURES,"SEQ"]])
    if pred.duplicated(["scheme","id"]).any():
        raise ValueError("Duplicate out-of-fold prediction")
    block = test[["id","nivel","r_original"]].copy()
    block["threshold"] = OLD_THRESHOLD
    block["original_decision"] = np.where(block.r_original > OLD_THRESHOLD,LABEL[1],LABEL[0])
    block["original_correct"] = block.original_decision == test.y.map(LABEL)
    block = block.merge(pred.loc[pred.scheme == "TEST",["id","label_SEQ","stage","outcome"]],on="id")
    OUT.mkdir(parents=True,exist_ok=True)
    for name,df in [("indicadores",data),("previsoes",pred),("metricas",metrics),
                    ("coeficientes",pd.DataFrame(models)),("bloco_A",block)]:
        df.to_csv(OUT/(name+".csv"),index=False)
    config = dict(low_inclusive=LOW, high_inclusive=HIGH, forced_cutoff=0.5,
                  previous_campaign_threshold=OLD_THRESHOLD,
                  input_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [ROOT/"dados/ensaios.csv",ROOT/"dados/leituras_1hz.csv"]})
    (OUT/"config.json").write_text(json.dumps(config,indent=2)+"\n",encoding="utf-8")
    print(metrics[["scheme","model","BA_forced","correct","inconclusive","errors","FN"]].to_string(index=False))
    print("Results:",OUT)


if __name__ == "__main__":
    run()
