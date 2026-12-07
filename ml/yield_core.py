"""Yield-model recipe (same as ml/train_yield.py: Random Forest + out-of-fold crop x state history encoding), as importable functions.
Used by the online-learning retrainer so a retrained candidate is built exactly like the shipped model."""
import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import KFold

SEED = 42
NUM = ["rainfall_mm", "temp_avg", "temp_max", "temp_min", "fert_kg_per_ha", "pest_kg_per_ha"]
CAT = ["crop", "state", "season"]


def enc_fit(t):
    g = t.groupby(["crop", "state"]).log_y.agg(["mean", "count"])
    return {"cs": {k: (float(r["mean"]), int(r["count"])) for k, r in g.iterrows()}, "crop": t.groupby("crop").log_y.mean().to_dict(), "global": float(t.log_y.mean())}


def enc_apply(e, d):
    look = [e["cs"].get(k, (np.nan, 0)) for k in zip(d.crop, d.state)]
    m, n = np.array([x[0] for x in look]), np.array([x[1] for x in look], float)
    return np.where(np.isnan(m), d.crop.map(e["crop"]).fillna(e["global"]).values, m), n


def enc_oof(t, k=5):
    m, n = np.zeros(len(t)), np.zeros(len(t))
    for a, b in KFold(k, shuffle=True, random_state=SEED).split(t):
        m[b], n[b] = enc_apply(enc_fit(t.iloc[a]), t.iloc[b])
    return m, n


def design(d, categories, columns, use_year, pair):
    X = pd.DataFrame(0.0, index=range(len(d)), columns=columns)
    for k in NUM + (["year"] if use_year else []):
        X[k] = d[k].astype(float).values
    for c in CAT:
        for v in categories[c]:
            col = f"{c}={v}"
            if col in X: X[col] = (d[c] == v).astype(float).values
    X["cs_mean_log_yield"], X["cs_history_n"] = pair
    return X


def fit(train, categories, columns, use_year, params):
    enc = enc_fit(train)
    m = RandomForestRegressor(n_estimators=100, min_samples_leaf=params.get("leaf", 3), max_features=params.get("mf", 0.6), random_state=SEED, n_jobs=2)
    m.fit(design(train, categories, columns, use_year, enc_oof(train)), train.log_y)
    return m, enc


def predict_log(model, enc, d, categories, columns, use_year):
    return model.predict(design(d, categories, columns, use_year, enc_apply(enc, d)))
