"""How well do SHAP (exact) and LIME (local approximation) agree on the deployed models? Measured on real dataset rows (not synthetic):
60 random crop-dataset rows and 40 random yield-dataset rows from the held-out period (2015-19), fixed seed. Writes ml/reports/explain_agreement.json."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "backend"))
from app.ml import explain, registry, yield_model, crop
from common import REPORTS, SEED, now_utc_iso

rs = np.random.RandomState(SEED)
cdf = pd.read_csv(ROOT / "data/raw/crop_recommendation.csv").sample(60, random_state=SEED)
c_dir, c_top3, c_rho, c_r2 = [], [], [], []
for _, r in cdf.iterrows():
    d = explain.explain_crop({f: float(r[f]) for f in crop.FEATURES}); a = d["agreement"]
    if a["direction_agreement"] is not None: c_dir.append(a["direction_agreement"])
    c_top3.append(a["top3_overlap"]); c_r2.append(d["lime"]["local_r2"])
    if a["rank_correlation_spearman"] is not None: c_rho.append(a["rank_correlation_spearman"])
ydf = pd.read_csv(registry.PROCESSED_DIR / "crop_yield_clean.csv"); art = registry.artifact("yield")
app = {v: k for k, v in yield_model.crop_map()["supported"].items()}
ydf = ydf[(ydf.year >= 2015) & ydf.crop.isin(app)]
ydf = ydf[[(r.crop, r.state, r.season) in {(c["crop"], c["state"], c["season"]) for c in art["combos"]} and r.state in art["state_defaults"] for r in ydf.itertuples()]].drop_duplicates(["crop", "state", "season"]).sample(40, random_state=SEED)
y_dir, y_top3, y_rho, y_r2, same_top = [], [], [], [], 0
for r in ydf.itertuples():
    d = explain.explain_yield(app[r.crop], r.state, r.season); a = d["agreement"]
    if a["direction_agreement"] is not None: y_dir.append(a["direction_agreement"])
    y_top3.append(a["top3_overlap"]); y_r2.append(d["lime"]["local_r2"]); same_top += a["top_shap"] == a["top_lime"]
    if a["rank_correlation_spearman"] is not None: y_rho.append(a["rank_correlation_spearman"])
m = lambda v: round(float(np.mean(v)), 3)
out = {"trained_at": now_utc_iso(), "models": {"crop": registry.active_version("crop"), "yield": registry.active_version("yield")}, "lime_version": explain.LIME_VERSION, "seed": 0,
       "crop": {"n": len(c_top3), "mean_direction_agreement": m(c_dir), "mean_top3_overlap_of_3": m(c_top3), "mean_spearman": m(c_rho), "mean_lime_local_r2": m(c_r2), "share_of_instances_with_weak_lime_fit": round(float(np.mean(np.array(c_r2) < 0.4)), 3)},
       "yield": {"n": len(y_top3), "mean_direction_agreement": m(y_dir), "mean_top3_overlap_of_3": m(y_top3), "mean_spearman": m(y_rho), "mean_lime_local_r2": m(y_r2), "same_strongest_factor_share": round(same_top / len(y_top3), 3),
                 "share_of_instances_with_weak_lime_fit": round(float(np.mean(np.array(y_r2) < 0.4)), 3)},
       "reading": "SHAP is exact for these tree models; LIME is a sampled local linear approximation. Low LIME local R2 means its weights are a rough cross-check only. Agreement numbers describe how often the two methods tell the same story, not which is 'right'."}
(REPORTS / "explain_agreement.json").write_text(json.dumps(out, indent=2)); print(json.dumps(out, indent=2))
