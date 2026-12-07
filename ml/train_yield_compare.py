"""Yield model comparison: LSTM vs Random Forest vs XGBoost, and their hybrid (weighted blend of all three).
SAME protocol as train_yield.py: fit <=2012 | validation 2013-14 (all choices) | test 2015-19 (scored once, models refit on <=2014).
Target: log(yield t/ha); metrics are reported in t/ha (MAE, MSE, RMSE, R2) and in log space.
Sequence model fairness: history for any row is limited to years the model could have known at the cutoff (<=2012 for validation, <=2014 for test),
exactly like the target encoding used by the tree models. The LSTM gets a 'gap' input (years between its last observation and the target year) and
is trained with random gaps 1-5 so it learns to cope with stale history. Nothing from validation/test years leaks into training."""
import itertools, json, time, warnings
import numpy as np, pandas as pd, torch, torch.nn as nn
import xgboost as xgb
from scipy.optimize import nnls
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import KFold
from common import PROCESSED, REPORTS, SEED, now_utc_iso, save_report, sha256_file

warnings.filterwarnings("ignore"); torch.set_num_threads(2)
NUM = ["rainfall_mm", "temp_avg", "temp_max", "temp_min", "fert_kg_per_ha", "pest_kg_per_ha"]; CAT = ["crop", "state", "season"]
APP_CROPS = ["Rice", "Maize", "Banana", "Urad", "Moong(Green Gram)", "Moth", "Gram", "Masoor", "Arhar/Tur"]
csv = PROCESSED / "crop_yield_clean.csv"; df = pd.read_csv(csv); df["log_y"] = np.log(df.yield_t_ha)
fit_df, val_df, test_df, tv_df = df[df.year <= 2012], df[df.year.between(2013, 2014)], df[df.year >= 2015], df[df.year <= 2014]
CATS = {c: sorted(df[c].unique()) for c in CAT}

# ---------------- shared helpers (same recipe as train_yield.py) ----------------
def enc_fit(t):
    g = t.groupby(["crop", "state"]).log_y.agg(["mean", "count"])
    return {"cs": {k: (float(r["mean"]), int(r["count"])) for k, r in g.iterrows()}, "crop": t.groupby("crop").log_y.mean().to_dict(), "global": float(t.log_y.mean())}
def enc_apply(e, d):
    look = [e["cs"].get(k, (np.nan, 0)) for k in zip(d.crop, d.state)]; m = np.array([x[0] for x in look]); n = np.array([x[1] for x in look], float)
    return np.where(np.isnan(m), d.crop.map(e["crop"]).fillna(e["global"]).values, m), n
def enc_oof(t, k=5):
    m, n = np.zeros(len(t)), np.zeros(len(t))
    for a, b in KFold(k, shuffle=True, random_state=SEED).split(t): m[b], n[b] = enc_apply(enc_fit(t.iloc[a]), t.iloc[b])
    return m, n
def design(d, pair):
    X = d[NUM + ["year"]].astype(float).copy()
    for c in CAT:
        for v in CATS[c]: X[f"{c}={v}"] = (d[c] == v).astype(float)
    X["cs_mean_log_yield"], X["cs_history_n"] = pair; return X
def metrics(t, p):
    e = p - t; return {"mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "r2": float(1 - (e ** 2).sum() / ((t - t.mean()) ** 2).sum()),
                       "median_ape_pct": float(np.median(np.abs(e) / t) * 100)}
def block(d, pred_log):
    p = np.exp(pred_log); out = {"n": int(len(d)), "t_per_ha": metrics(d.yield_t_ha.values, p), "log_rmse": float(np.sqrt(((d.log_y.values - pred_log) ** 2).mean()))}
    return out
def both(d, pl):
     return {"all_crops": block(d, pl)}

# ---------------- tree models ----------------
def tree_fit_predict(kind, params, train, targets):
    enc = enc_fit(train); X = design(train, enc_oof(train))
    if kind == "rf": m = RandomForestRegressor(n_estimators=100, min_samples_leaf=3, max_features=0.6, random_state=SEED, n_jobs=2)
    else: m = xgb.XGBRegressor(random_state=SEED, n_jobs=2, tree_method="hist", **params)
    m.fit(X, train.log_y); return [m.predict(design(t, enc_apply(enc, t))) for t in targets]

# ---------------- LSTM ----------------
L = 6; GAPS = (1, 2, 3, 5)
SEQ_COLS = ["log_y", "rainfall_mm", "temp_avg", "fert_kg_per_ha", "pest_kg_per_ha"]
def build(rows, pool, cutoff, gaps=None, rng=None):
    """Sequence tensors for `rows`. History = rows of the same crop-state-season in `pool` with year <= min(cutoff, row.year - gap)."""
    by = {k: g.sort_values("year") for k, g in pool.groupby(CAT)}
    S, G, H = [], [], []; Xs, Xe, Xc, y = [], [], [], []
    for r in rows.itertuples(index=False):
        g_use = [int(rng.choice(gaps))] if gaps else [1]
        h = by.get((r.crop, r.state, r.season)); seq = np.zeros((L, len(SEQ_COLS) + 1), np.float32); gap, has = 0.0, 0.0
        if h is not None:
            hh = h[h.year <= min(cutoff, r.year - g_use[0])].tail(L)
            if len(hh):
                seq[-len(hh):, :-1] = hh[SEQ_COLS].values; seq[-len(hh):, -1] = 1.0; gap = (r.year - hh.year.iloc[-1]) / 5.0; has = 1.0
        S.append(seq); Xc.append([CATS["crop"].index(r.crop), CATS["state"].index(r.state), CATS["season"].index(r.season)])
        Xe.append(list(getattr(r, c) for c in NUM) + [gap, has]); y.append(r.log_y)
    return np.array(S), np.array(Xc), np.array(Xe, np.float32), np.array(y, np.float32)

class Net(nn.Module):
    def __init__(s, hid=48, emb=8):
        super().__init__(); s.ec, s.es, s.ez = nn.Embedding(len(CATS["crop"]), emb), nn.Embedding(len(CATS["state"]), emb), nn.Embedding(len(CATS["season"]), emb)
        s.lstm = nn.LSTM(len(SEQ_COLS) + 1, hid, batch_first=True)
        s.head = nn.Sequential(nn.Linear(hid + 3 * emb + len(NUM) + 2, 96), nn.ReLU(), nn.Dropout(0.1), nn.Linear(96, 1))
    def forward(s, seq, cat, ex):
        _, (h, _) = s.lstm(seq); return s.head(torch.cat([h[-1], s.ec(cat[:, 0]), s.es(cat[:, 1]), s.ez(cat[:, 2]), ex], 1)).squeeze(1)

def scaler(train):
    cols = list(dict.fromkeys(SEQ_COLS + NUM)); return train[cols].mean(), train[cols].std().replace(0, 1)
def norm(S, Xe, mu, sd):
    S = S.copy(); m = S[:, :, -1:] > 0
    for i, c in enumerate(SEQ_COLS): S[:, :, i] = np.where(m[:, :, 0], (S[:, :, i] - mu[c]) / sd[c], 0)
    Xe = Xe.copy()
    for i, c in enumerate(NUM): Xe[:, i] = (Xe[:, i] - mu[c]) / sd[c]
    return S.astype(np.float32), Xe.astype(np.float32)

def lstm_run(train, pool, cutoff, evals, seed, epochs=None, val_for_stop=None, max_epochs=60):
    """Train on `train`; return (predictions for each (rows, cutoff) in evals, best_epoch). If val_for_stop given -> early stopping on it."""
    torch.manual_seed(seed); rng = np.random.RandomState(seed); mu, sd = scaler(train)
    ymu, ysd = float(train.log_y.mean()), float(train.log_y.std())
    S, C, E, y = build(train, pool, cutoff, GAPS, rng); S, E = norm(S, E, mu, sd); y = (y - ymu) / ysd
    ev = []
    for r, c in evals:
        s_, c_, e_, _ = build(r, pool, c); s_, e_ = norm(s_, e_, mu, sd); ev.append((s_, e_, c_))
    net = Net(); opt = torch.optim.Adam(net.parameters(), lr=2e-3, weight_decay=1e-5); T = lambda a, dt=torch.float32: torch.tensor(a, dtype=dt)
    tS, tC, tE, tY = T(S), T(C, torch.long), T(E), T(y); best, bad, best_ep, state = 1e9, 0, 0, None
    def predict(i):
        net.eval()
        with torch.no_grad(): return net(T(ev[i][0]), T(ev[i][2], torch.long), T(ev[i][1])).numpy() * ysd + ymu
    n_ep = epochs or max_epochs
    for ep in range(1, n_ep + 1):
        net.train(); perm = torch.randperm(len(tY))
        for i in range(0, len(perm), 256):
            b = perm[i:i + 256]; opt.zero_grad(); loss = nn.functional.mse_loss(net(tS[b], tC[b], tE[b]), tY[b]); loss.backward(); opt.step()
        if val_for_stop is not None:
            vp = predict(0); v = float(np.sqrt(((val_for_stop - vp) ** 2).mean()))
            if v < best - 1e-4: best, bad, best_ep, state = v, 0, ep, {k: x.clone() for k, x in net.state_dict().items()}
            else:
                bad += 1
                if bad >= 8: break
    if val_for_stop is not None: net.load_state_dict(state)
    return [predict(i) for i in range(len(evals))], best_ep

if __name__ == "__main__":
    t0 = time.time(); out = {"task": "yield_comparison", "trained_at": now_utc_iso(), "dataset": csv.name, "dataset_sha256": sha256_file(csv),
                             "protocol": {"fit": "<=2012", "validation": "2013-2014 (all choices)", "test": "2015-2019 (once; models refit on <=2014)", "history_cutoff_for_test": 2014,
                                          "target": "log(yield t/ha), metrics in t/ha and log space"}, "rows": {"fit": len(fit_df), "val": len(val_df), "test": len(test_df)}}
    vy = val_df.log_y.values
    # ---- Random Forest (recipe shipped in yield-v1) ----
    rf_val, = tree_fit_predict("rf", None, fit_df, [val_df]); rf_test, = tree_fit_predict("rf", None, tv_df, [test_df]); print("RF done", round(time.time() - t0), flush=True)
    # ---- XGBoost: small grid chosen on validation ----
    grid = [dict(n_estimators=n, learning_rate=lr, max_depth=d, subsample=0.8, colsample_bytree=0.8, min_child_weight=mcw) for n, lr, d, mcw in itertools.product([300, 600], [0.05], [4, 6, 8], [1, 5])]
    xres = []
    for p in grid:
        v, = tree_fit_predict("xgb", p, fit_df, [val_df]); xres.append({"params": p, "val_log_rmse": float(np.sqrt(((vy - v) ** 2).mean()))}); print("xgb", xres[-1]["val_log_rmse"], p, flush=True)
    xbest = min(xres, key=lambda r: r["val_log_rmse"]); xgb_val, = tree_fit_predict("xgb", xbest["params"], fit_df, [val_df]); xgb_test, = tree_fit_predict("xgb", xbest["params"], tv_df, [test_df])
    print("XGB done", round(time.time() - t0), flush=True)
    # ---- LSTM: 3 seeds, early stopping on validation; test models retrained on <=2014 for the same number of epochs ----
    lv, lt, eps = [], [], []
    for seed in (SEED, SEED + 1, SEED + 2):
        (pv,), ep = lstm_run(fit_df, fit_df, 2012, [(val_df, 2012)], seed, val_for_stop=vy); lv.append(pv); eps.append(ep); print("lstm val seed", seed, "best epoch", ep, round(float(np.sqrt(((vy - pv) ** 2).mean())), 4), round(time.time() - t0), flush=True)
        (pt,), _ = lstm_run(tv_df, tv_df, 2014, [(test_df, 2014)], seed, epochs=max(ep, 3)); lt.append(pt)
    lstm_val, lstm_test = np.mean(lv, 0), np.mean(lt, 0)
    # ---- Hybrid (LSTM + Random Forest + XGBoost): weights fitted on VALIDATION predictions only, every model keeps at least MIN_W ----
    V = np.column_stack([rf_val, xgb_val, lstm_val]); Tt = np.column_stack([rf_test, xgb_test, lstm_test]); names = ["RandomForest", "XGBoost", "LSTM"]
    MIN_W = 0.05
    u, _ = nnls((1 - 3 * MIN_W) * V, vy - MIN_W * V.sum(1)); u = u / u.sum()
    w = MIN_W + (1 - 3 * MIN_W) * u
    HYB = "Hybrid (LSTM + Random Forest + XGBoost)"
    cands = {"RandomForest": (V[:, 0], Tt[:, 0]), "XGBoost": (V[:, 1], Tt[:, 1]), "LSTM": (V[:, 2], Tt[:, 2]), HYB: (V @ w, Tt @ w)}
    vr = {k: float(np.sqrt(((vy - v) ** 2).mean())) for k, (v, _) in cands.items()}
    chosen = HYB
    out["hybrid_definition"] = "weighted average of the three models' log-yield predictions; weights fitted on validation years only (non-negative, sum to 1, each model at least 5%)"
    out["models"] = {k: {"validation": both(val_df, v), "test": both(test_df, t)} for k, (v, t) in cands.items()}
    out["details"] = {"xgboost_grid": xres, "xgboost_chosen": xbest["params"], "lstm": {"seeds": 3, "best_epochs": eps, "hidden": 48, "seq_len": L, "train_gaps": list(GAPS), "inputs": SEQ_COLS + ["mask", "gap", "has_history", "crop/state/season embeddings", "current-year climate/fertilizer/pesticide"]},
                      "hybrid_weights_from_validation": dict(zip(names, [round(float(x), 4) for x in w]))}
    out["validation_log_rmse"] = {k: round(v, 4) for k, v in vr.items()}; out["model_served_in_comparison"] = chosen
    # paired bootstrap on test: is each model's squared log error different from RF's?
    rng = np.random.RandomState(SEED); ty = test_df.log_y.values; boot = {}
    for k, (_, t) in cands.items():
        d = (ty - t) ** 2 - (ty - cands["RandomForest"][1]) ** 2; idx = rng.randint(0, len(d), (2000, len(d))); m = d[idx].mean(1)
        boot[k] = {"mean_sq_log_err_diff_vs_RF": round(float(d.mean()), 5), "ci95": [round(float(np.percentile(m, 2.5)), 5), round(float(np.percentile(m, 97.5)), 5)]}
    out["paired_bootstrap_vs_RF_test"] = boot
    out["notes"] = ["Negative differences mean lower error than Random Forest. A CI containing 0 means no demonstrated difference.",
                    "The LSTM only sees per-(crop,state,season) yearly sequences (median ~12 observations) so it has little sequence data to learn from.",
                    "Test years use history up to 2014 for every model (frozen history), which is how a real forecast for 2015+ would look if models were not updated with new harvests.",
                    "This does not reproduce any published paper protocol; compare to a paper only if its split, target and scaling are the same."]
    out["runtime_seconds"] = round(time.time() - t0); save_report(out, "yield-compare.json")
    print(json.dumps({"validation_log_rmse": out["validation_log_rmse"], "chosen": chosen, "weights": out["details"]["hybrid_weights_from_validation"]}, indent=1))
    for k in cands: a = out["models"][k]["test"]; print(f"{k:34s} all R2 {a['all_crops']['t_per_ha']['r2']:.4f} RMSE {a['all_crops']['t_per_ha']['rmse']:.3f} MAE {a['all_crops']['t_per_ha']['mae']:.3f} ")