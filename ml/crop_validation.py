"""Crop model validation (does not change the shipped model by itself).
1. Duplicate / near-duplicate check (a leak between train and test would inflate scores).
2. Repeated stratified CV (5 x 5) on the TRAINING split only -> mean macro-F1 with a 95% interval.
3. Small random-forest hyper-parameter search by CV on the training split only; the held-out test split is scored once, at the end,
   for the default AND the tuned forest, so the choice cannot be made on test data.
4. Noise robustness: test accuracy when the inputs get realistic measurement noise (the dataset is idealised)."""
import warnings
import numpy as np, pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import RepeatedStratifiedKFold, RandomizedSearchCV, StratifiedKFold, cross_val_score, train_test_split
from common import RAW, SEED, save_report, sha256_file, now_utc_iso

warnings.filterwarnings("ignore")
FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
csv = RAW / "crop_recommendation.csv"; df = pd.read_csv(csv); X, y = df[FEATURES], df["label"]
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)   # same split as train_crop.py

# 1. duplicates (exact, and near: every feature within 1% of the feature's range)
rng_ = (X.max() - X.min()).values; tol = 0.01 * rng_; A = X.values; near = 0
for i in range(len(A)):
    d = np.abs(A[i + 1:] - A[i]) <= tol
    near += int(d.all(1).sum())
dup = {"exact_duplicate_rows": int(df.duplicated().sum()), "near_duplicate_pairs_within_1pct_of_range": near,
       "test_rows_with_a_train_row_within_1pct": int(sum((np.abs(X_tr.values - r) <= tol).all(1).any() for r in X_te.values))}
print("duplicates:", dup)

def ci(scores):
    s = np.asarray(scores); m = s.mean(); h = stats.t.ppf(0.975, len(s) - 1) * s.std(ddof=1) / np.sqrt(len(s))
    return {"mean": round(float(m), 4), "ci95": [round(float(m - h), 4), round(float(m + h), 4)], "folds": len(s)}

# 2. repeated CV, default forest
rcv = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=SEED)
default = RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1)
cv_default = cross_val_score(default, X_tr, y_tr, cv=rcv, scoring="f1_macro")
print("default RF repeated-CV macro-F1", ci(cv_default))

# 3. tuning on the training split only
space = {"n_estimators": [200, 300, 500], "max_depth": [None, 12, 20], "min_samples_leaf": [1, 2, 3], "max_features": ["sqrt", "log2", 0.5], "class_weight": [None, "balanced"]}
search = RandomizedSearchCV(RandomForestClassifier(random_state=SEED, n_jobs=-1), space, n_iter=20, cv=StratifiedKFold(5, shuffle=True, random_state=SEED),
                            scoring="f1_macro", random_state=SEED, n_jobs=1).fit(X_tr, y_tr)
best = search.best_params_; print("best params", best, round(search.best_score_, 4))
tuned = RandomForestClassifier(random_state=SEED, n_jobs=-1, **best)
cv_tuned = cross_val_score(tuned, X_tr, y_tr, cv=rcv, scoring="f1_macro")       # same folds as default -> paired comparison
t, p = stats.ttest_rel(cv_tuned, cv_default)
diff = cv_tuned - cv_default
paired = {"mean_difference_macro_f1": round(float(diff.mean()), 4), "paired_t_p_value": round(float(p), 4),
          "note": "Folds overlap (repeated CV), so this p-value is optimistic; treat it as a rough guide, not proof."}
print("tuned repeated-CV", ci(cv_tuned), paired)
ship_tuned = bool(diff.mean() > 0.002 and p < 0.05)     # committed rule: a clear, significant CV gain, otherwise keep the default

# test split scored once, both models
def test_score(m):
    m.fit(X_tr, y_tr); pr = m.predict(X_te)
    return {"accuracy": round(float(accuracy_score(y_te, pr)), 4), "macro_f1": round(float(f1_score(y_te, pr, average="macro")), 4)}
test = {"default": test_score(RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1)), "tuned": test_score(tuned)}
print("test (scored once):", test)

# 4. noise robustness on the test split (Gaussian noise = fraction of each feature's std)
final = RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1, **(best if ship_tuned else {})).fit(X_tr, y_tr)
rs = np.random.RandomState(SEED); noise = {}
for frac in (0.0, 0.05, 0.10, 0.20):
    Xn = X_te + rs.normal(0, 1, X_te.shape) * (frac * X_tr.std().values)
    noise[str(frac)] = round(float(accuracy_score(y_te, final.predict(Xn))), 4)
print("accuracy under input noise (fraction of feature std):", noise)

save_report({"task": "crop_validation", "trained_at": now_utc_iso(), "dataset": csv.name, "dataset_sha256": sha256_file(csv), "split": "same stratified 80/20 as train_crop.py",
             "duplicates": dup, "repeated_cv_5x5_default": ci(cv_default), "search": {"space": {k: [str(v) for v in vs] for k, vs in space.items()}, "n_iter": 20, "best_params": {k: str(v) for k, v in best.items()}, "best_cv_macro_f1": round(float(search.best_score_), 4)},
             "repeated_cv_5x5_tuned": ci(cv_tuned), "paired_comparison": paired, "decision_rule": "ship tuned only if mean CV gain > 0.002 and paired p < 0.05; otherwise keep the default forest",
             "ship_tuned": ship_tuned, "test_scored_once": test, "test_accuracy_under_input_noise": noise,
             "notes": ["Test split is used only for the final one-time comparison above; the decision uses training-split CV.",
                       "The dataset is balanced and idealised; differences of a few hundredths of a percent are within noise.",
                       "Noise test shows sensitivity to measurement error, which real soil readings have."]}, "crop_validation.json")
