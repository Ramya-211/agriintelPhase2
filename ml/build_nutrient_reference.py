"""Nutrient reference for the Fertilizer feature (rule/data-derived, NOT a trained model).
For each crop, the N/P/K readings of the crop-recommendation dataset's rows for that crop describe the conditions
under which the dataset associates the crop with good suitability. A user's reading is classed against that crop's
own distribution:  low < P25 <= optimal <= P75 < high   (inter-quartile band), with distance reported in plain units.
Limits: reference values come from one idealised dataset and are NOT soil-test-lab agronomic thresholds."""
import json

import pandas as pd

from common import PROCESSED, RAW, now_utc_iso, save_report, sha256_file

csv = RAW / "crop_recommendation.csv"
df = pd.read_csv(csv)
NUTR = {"N": "nitrogen", "P": "phosphorus", "K": "potassium"}
ref = {}
for crop, g in df.groupby("label"):
    ref[crop] = {n: {"p10": round(float(g[n].quantile(.10)), 1), "p25": round(float(g[n].quantile(.25)), 1), "median": round(float(g[n].median()), 1),
                     "p75": round(float(g[n].quantile(.75)), 1), "p90": round(float(g[n].quantile(.90)), 1),
                     "min": float(g[n].min()), "max": float(g[n].max()), "n": int(len(g))} for n in NUTR}
out = {"generated_at": now_utc_iso(), "source": csv.name, "source_sha256": sha256_file(csv), "method": "inter-quartile band of each crop's own N/P/K readings",
       "units": "same units as the dataset (kg/ha-equivalent index); not lab soil-test units", "nutrients": NUTR, "crops": ref,
       "limitations": ["Derived from one idealised, balanced dataset; not an agronomic standard.",
                       "Status describes how a reading compares with conditions the dataset associates with the crop, not a measured deficiency.",
                       "The product-recommendation model was rejected after a leakage ablation (see fertilizer_ablation.json); no fertilizer product is recommended by a model."]}
(PROCESSED / "nutrient_reference.json").write_text(json.dumps(out, indent=2))
print("crops:", len(ref)); r = ref["rice"]
print("rice N P25-P75:", r["N"]["p25"], r["N"]["p75"], "| P:", r["P"]["p25"], r["P"]["p75"], "| K:", r["K"]["p25"], r["K"]["p75"])
# sanity: how well-separated are crops by their own N/P/K bands? (share of crops whose IQR bands overlap heavily would weaken status meaning)
import itertools
def overlap(a, b): lo, hi = max(a["p25"], b["p25"]), min(a["p75"], b["p75"]); return max(0.0, hi - lo) / max(1e-9, min(a["p75"] - a["p25"], b["p75"] - b["p25"]))
for n in NUTR:
    ov = [overlap(ref[a][n], ref[b][n]) for a, b in itertools.combinations(ref, 2)]
    print(f"{n}: median pairwise IQR overlap = {sorted(ov)[len(ov)//2]:.2f}  (share of crop pairs with no overlap: {sum(o == 0 for o in ov)/len(ov):.2f})")

# ---- product composition (factual profile of each product in the fertilizer dataset; used for guidance, not prediction) ----
fz = pd.read_csv(RAW / "fertilizers.csv").drop_duplicates()
comp = {}
for prod, g in fz.groupby("Fertilizer"):
    n, p, k = (float(g["Nitrogen"].mean()), float(g["Phosphorus"].mean()), float(g["Potassium"].mean()))
    tot = n + p + k
    comp[prod] = {"N": round(n, 1), "P": round(p, 1), "K": round(k, 1), "share": {"N": round(n / tot, 3), "P": round(p / tot, 3), "K": round(k / tot, 3)},
                  "dataset_soil_note": "; ".join(sorted(g["Soil Type"].unique())), "rows": int(len(g))}
(PROCESSED / "product_composition.json").write_text(json.dumps({
    "generated_at": now_utc_iso(), "source": "fertilizers.csv", "source_sha256": sha256_file(RAW / "fertilizers.csv"),
    "meaning": "Relative N/P/K make-up of each product as recorded in the dataset. This describes the PRODUCT, not any farm; share = nutrient / (N+P+K).",
    "products": comp}, indent=2))
print("products:", len(comp), "| Urea share:", comp["Urea"]["share"], "| DAP share:", comp["DAP"]["share"])
