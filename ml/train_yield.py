"""State-level reference yield model (t/ha).
Protocol (all choices made on validation years only; test years touched once):
  fit  <= 2012  |  validation 2013-2014 (model selection + conformal calibration)  |  test 2015-2019
Deployed model = chosen recipe refit on all cleaned years (<= 2019); metrics/intervals come from the temporal evaluation.
Feature 'crop x state history' = out-of-fold target encoding (a training row never sees its own label)."""
import io
import itertools
import time
import warnings

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import KFold

from common import PROCESSED, SEED, now_utc_iso, save_artifact, save_report, sha256_file

warnings.filterwarnings("ignore")
VERSION = "yield-v1"
NUM = ["rainfall_mm", "temp_avg", "temp_max", "temp_min", "fert_kg_per_ha", "pest_kg_per_ha"]
CAT = ["crop", "state", "season"]
ALPHA = 0.10                      # 90% nominal intervals
MIN_COVERAGE_TO_SHOW = 0.85       # committed before seeing test results
MAX_MB, MAX_SHAP_S = 40.0, 0.3    # deployability constraints, committed before seeing test results
APP_CROPS = [
    "Rice",
    "Maize",
    "Banana",
    "Urad",
    "Moong(Green Gram)",
    "Moth",
    "Gram",
    "Masoor",
    "Arhar/Tur",
    "Bajra",
    "Barley",
    "Castor seed",
    "Dry chillies",
    "Groundnut",
    "Horse-gram",
    "Jowar",
    "Linseed",
    "Potato",
    "Ragi",
    "Rapeseed &Mustard",
    "Sesamum",
    "Small millets",
    "Wheat"
]

csv = PROCESSED / "crop_yield_clean.csv"
df = pd.read_csv(csv)
df["log_y"] = np.log(df.yield_t_ha)
fit_df, val_df, test_df = df[df.year <= 2012], df[df.year.between(2013, 2014)], df[df.year >= 2015]
print(f"rows fit/val/test: {len(fit_df)}/{len(val_df)}/{len(test_df)}")
CATEGORIES = {c: sorted(df[c].unique()) for c in CAT}


# ---------- crop x state history encoding ----------
def enc_fit(train):
    g = train.groupby(["crop", "state"]).log_y.agg(["mean", "count"])
    return {"cs": {k: (float(r["mean"]), int(r["count"])) for k, r in g.iterrows()}, "crop": train.groupby("crop").log_y.mean().to_dict(), "global": float(train.log_y.mean())}


def enc_apply(enc, d):
    look = [enc["cs"].get(k, (np.nan, 0)) for k in zip(d.crop, d.state)]
    m, n = np.array([x[0] for x in look]), np.array([x[1] for x in look], float)
    return np.where(np.isnan(m), d.crop.map(enc["crop"]).fillna(enc["global"]).values, m), n


def enc_oof(train, k=5):
    m, n = np.zeros(len(train)), np.zeros(len(train))
    for tr, te in KFold(k, shuffle=True, random_state=SEED).split(train):
        m[te], n[te] = enc_apply(enc_fit(train.iloc[tr]), train.iloc[te])
    return m, n


def design(d, use_year, enc_pair):
    X = d[NUM + (["year"] if use_year else [])].astype(float).copy()
    for c in CAT:
        for v in CATEGORIES[c]:
            X[f"{c}={v}"] = (d[c] == v).astype(float)
    X["cs_mean_log_yield"], X["cs_history_n"] = enc_pair
    return X


def make(family, **kw):
    return RandomForestRegressor(n_estimators=kw.get("trees", 100), min_samples_leaf=kw.get("leaf", 3), max_features=kw.get("mf", 0.6), random_state=SEED, n_jobs=2)


def fit_model(family, kw, train, use_year):
    enc = enc_fit(train)
    return make(family, **kw).fit(design(train, use_year, enc_oof(train)), train.log_y), enc


def feats_for(enc, d, use_year): return design(d, use_year, enc_apply(enc, d))


def metrics(t, p):
    e = p - t
    return {"mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "r2": float(1 - (e ** 2).sum() / ((t - t.mean()) ** 2).sum()), "median_ape_pct": float(np.median(np.abs(e) / t) * 100)}


def log_rmse(d, pl): return float(np.sqrt(((d.log_y.values - pl) ** 2).mean()))


# ---------- baselines ----------
def baseline_log(train, d):
    m, _ = enc_apply(enc_fit(train), d)      # crop x state mean log-yield, crop mean fallback
    return m


# ---------- stage 1: family x year ----------
results = []
for family, use_year in itertools.product(["RandomForest"], [False, True]):
    m, enc = fit_model(family, {}, fit_df, use_year)
    results.append({"family": family, "use_year": use_year, "val_log_rmse": round(log_rmse(val_df, m.predict(feats_for(enc, val_df, use_year))), 4)})

# ---------- stage 2: grid for both families with deployability constraints ----------
year_for = {f: min([r for r in results if r["family"] == f], key=lambda r: r["val_log_rmse"])["use_year"] for f in ["RandomForest"]}
grids = {"RandomForest": [{"leaf": l, "mf": 0.6} for l in (1, 3, 5)]}
grid_res = []
for family, plist in grids.items():
    uy = year_for[family]
    for kw in plist:
        m, enc = fit_model(family, kw, fit_df, uy)
        Xv = feats_for(enc, val_df, uy)
        buf = io.BytesIO(); joblib.dump(m, buf, compress=3); size_mb = buf.tell() / 1e6
        n_probe = 3 if (family == "RandomForest" and kw.get("leaf") == 1) else 10
        ex = shap.TreeExplainer(m); t0 = time.time(); ex.shap_values(Xv.iloc[:n_probe]); per_row = (time.time() - t0) / n_probe
        rec = {"family": family, "use_year": uy, "params": kw, "val_log_rmse": round(log_rmse(val_df, m.predict(Xv)), 4), "size_mb": round(size_mb, 1),
               "shap_s_per_row": round(per_row, 3), "feasible": bool(size_mb <= MAX_MB and per_row <= MAX_SHAP_S)}
        grid_res.append(rec); print(rec, flush=True)
unconstrained = min(grid_res, key=lambda r: r["val_log_rmse"])
best = min([r for r in grid_res if r["feasible"]], key=lambda r: r["val_log_rmse"])
FAMILY, USE_YEAR, PARAMS = best["family"], best["use_year"], best["params"]
print("UNCONSTRAINED BEST:", unconstrained["family"], unconstrained["params"], unconstrained["val_log_rmse"], "feasible:", unconstrained["feasible"])
print("CHOSEN (best feasible):", FAMILY, "use_year =", USE_YEAR, PARAMS, "val log-RMSE", best["val_log_rmse"], f"| {best['size_mb']} MB, {best['shap_s_per_row']} s/row SHAP")
val_base = {"crop_state_mean_log_rmse": round(log_rmse(val_df, baseline_log(fit_df, val_df)), 4)}
print("validation baseline (crop x state mean) log-RMSE:", val_base)

# ---------- conformal calibration on out-of-time validation residuals ----------
m_eval, enc_eval = fit_model(FAMILY, PARAMS, fit_df, USE_YEAR)
cal = np.abs(val_df.log_y.values - m_eval.predict(feats_for(enc_eval, val_df, USE_YEAR)))
n = len(cal); q = float(np.quantile(cal, min(1.0, np.ceil((n + 1) * (1 - ALPHA)) / n), method="higher"))

# ---------- single test evaluation (model may use validation years too, like the deployed model uses all) ----------
tv = df[df.year <= 2014]
m_test, enc_test = fit_model(FAMILY, PARAMS, tv, USE_YEAR)
Xte = feats_for(enc_test, test_df, USE_YEAR)
pl = m_test.predict(Xte); pred, truth = np.exp(pl), test_df.yield_t_ha.values
lo, hi = np.exp(pl - q), np.exp(pl + q); covered = (truth >= lo) & (truth <= hi); coverage = float(covered.mean())
bl = baseline_log(tv, test_df); base = np.exp(bl)
t = test_df.assign(pred=pred, base=base, lo=lo, hi=hi, covered=covered)
t["e_m"], t["e_b"] = (t.pred - t.yield_t_ha).abs(), (t.base - t.yield_t_ha).abs()
app = t[t.crop.isin(APP_CROPS)]
def block(s): return {"n": int(len(s)), "model": metrics(s.yield_t_ha.values, s.pred.values), "baseline_crop_state_mean": metrics(s.yield_t_ha.values, s.base.values),
                      "model_log_rmse": round(log_rmse(s, np.log(s.pred.values)), 4), "baseline_log_rmse": round(log_rmse(s, np.log(s.base.values)), 4), "interval_coverage": round(float(s.covered.mean()), 4)}
test_all, test_app = block(t), block(app)
print("TEST all 50 crops :", {k: round(v, 3) for k, v in test_all["model"].items()})
print(f"interval: q(log)={q:.3f} coverage all={coverage:.3f} app-crops={test_app['interval_coverage']:.3f} median rel. width={np.median((hi - lo) / pred):.2f}")
share = (t.groupby("crop").e_m.sum() / t.e_m.sum() * 100).sort_values(ascending=False)
concentration = {c: round(float(v), 1) for c, v in share.head(4).items()}
print("share of total absolute error by crop:", concentration)
by_crop = {c: {"n_test": int(len(g)), "mae": round(float(g.e_m.mean()), 3), "baseline_mae": round(float(g.e_b.mean()), 3),
               "median_ape_pct": round(float(np.median(g.e_m / g.yield_t_ha) * 100), 1), "interval_coverage": round(float(g.covered.mean()), 3), "app_supported": c in APP_CROPS}
           for c, g in t.groupby("crop") if len(g) >= 30}

# ---------- global SHAP importance (exact, log space), one-hot columns aggregated ----------
cols = list(Xte.columns)
groups = {"Crop": [c for c in cols if c.startswith("crop=")], "State": [c for c in cols if c.startswith("state=")], "Season": [c for c in cols if c.startswith("season=")],
          "Typical yield for this crop in this state": ["cs_mean_log_yield", "cs_history_n"], "Rainfall": ["rainfall_mm"], "Temperature": ["temp_avg", "temp_max", "temp_min"],
          "State fertilizer use": ["fert_kg_per_ha"], "State pesticide use": ["pest_kg_per_ha"]}
if USE_YEAR: groups["Year (long-term trend)"] = ["year"]
assert sorted(sum(groups.values(), [])) == sorted(cols), "every feature must belong to exactly one explanation group"
samp = Xte.sample(min(300, len(Xte)), random_state=SEED)
sv = shap.TreeExplainer(m_test).shap_values(samp); idx = {c: i for i, c in enumerate(cols)}
imp = {g: float(np.abs(sv[:, [idx[c] for c in cs]].sum(1)).mean()) for g, cs in groups.items()}
tot = sum(imp.values()); importance = {g: round(v / tot * 100, 1) for g, v in sorted(imp.items(), key=lambda kv: -kv[1])}
print("global SHAP importance (%):", importance)

# ---------- deployed model: refit on ALL cleaned years ----------
deployed, enc_dep = fit_model(FAMILY, PARAMS, df, USE_YEAR)
recent = df[df.year >= df.year.max() - 4]
defaults = {s: {k: round(float(v), 3) for k, v in g[NUM].mean().items()} for s, g in recent.groupby("state")}
combos = df.groupby(["crop", "state", "season"]).size().reset_index(name="n").to_dict("records")
artifact = {"model": deployed, "encoder": enc_dep, "columns": cols, "groups": groups, "categories": CATEGORIES, "use_year": USE_YEAR, "num_features": NUM,
            "conformal_q_log": q, "alpha": ALPHA, "interval_justified": bool(coverage >= MIN_COVERAGE_TO_SHOW and test_app["interval_coverage"] >= MIN_COVERAGE_TO_SHOW),
            "state_defaults": defaults, "combos": combos, "last_year": int(df.year.max()), "shap_space": "log", "app_crops": APP_CROPS}
path = save_artifact(artifact, f"{VERSION}.joblib"); print(f"saved {path.name} ({path.stat().st_size / 1e6:.1f} MB)")
save_report({"task": "yield", "version": VERSION, "algorithm": f"{FAMILY} + crop-state history encoding{' + year' if USE_YEAR else ''}", "params": PARAMS, "trained_at": now_utc_iso(),
             "dataset": csv.name, "dataset_sha256": sha256_file(csv), "rows": len(df), "features": NUM + (["year"] if USE_YEAR else []) + CAT + ["crop_state_history (out-of-fold target encoding)"],
             "protocol": {"fit": "<=2012", "validation": "2013-2014 (model selection, conformal calibration)", "test": "2015-2019 (evaluated once; model refit on <=2014)",
                          "deployed": "refit on all cleaned years (<=2019)", "target": "log(yield t/ha); metrics reported in t/ha"},
             "selection": {"stage1": results, "stage2": grid_res, "constraints": {"max_artifact_mb": MAX_MB, "max_shap_seconds_per_row": MAX_SHAP_S},
                           "unconstrained_best": unconstrained, "chosen": best, "validation_baseline": val_base},
             "metrics": {"test_all_crops": test_all, "test_app_supported_crops": test_app, "by_crop": by_crop, "test_rows": int(len(test_df)),
                         "abs_error_concentration_pct": concentration,
                         "note": "t/ha metrics over all crops are dominated by high-yield crops (e.g. sugarcane); app-supported-crop metrics are the primary ones for this product"},
             "interval": {"method": "split conformal on out-of-time validation residuals (multiplicative, log space)", "nominal": 1 - ALPHA, "q_log": round(q, 4),
                          "test_coverage_all": round(coverage, 4), "test_coverage_app_crops": test_app["interval_coverage"], "median_relative_width": round(float(np.median((hi - lo) / pred)), 3),
                          "show_in_ui": artifact["interval_justified"], "rule": f"shown only if test coverage >= {MIN_COVERAGE_TO_SHOW} for all crops AND app-supported crops"},
             "explainability": {"method": "SHAP TreeExplainer (exact), log space; one-hot columns aggregated to original features", "global_importance_pct": importance},
             "scope": "STATE-LEVEL annual reference estimate; not a prediction for an individual farm. Fertilizer/pesticide/climate inputs are state-year averages. Year is a trend feature and cannot extrapolate beyond the last training year."},
            f"{VERSION}.json")