# Machine learning methodology and evaluation

All numbers below are read from `ml/reports/*.json`, which the training scripts write. The UI shows only what exists in those files.
Reproduce everything with `scripts/train_all.sh` (seeded; datasets are hashed into each report, and a test fails if a dataset changes after training).
Verified by re-running the full pipeline: the crop, cleaning and ablation reports are bit-identical, and the yield report differs only in wall-clock timing fields (SHAP seconds per row) and in the last floating-point digit (about 1e-16, from parallel summation order). No metric changes.

## What is a model and what is not

| Feature | Derived by | Why |
|---|---|---|
| Crop recommendation | **Trained model** (random forest) | The crop dataset separates crops cleanly |
| Yield estimate | **Trained model** (random forest + crop-state history feature) | Beats strong baselines on held-out years |
| Nutrient status (N/P/K low / optimal / high) | **Data-derived rule** (inter-quartile band per crop) | Defensible without a model |
| Fertilizer product guidance | **Rule** (composition lookup), no quantities | The product model was rejected after a leakage test |
| Farm Health Indicator | **Formula** (Phase 6), never presented as ML | Transparent weighted components |

## 1. Crop recommendation (`crop-v1`)
Data: 2,200 rows, 22 crops x 100 each, no missing values or duplicates. Features: N, P, K, temperature, humidity, pH, rainfall.
Protocol: stratified 80/20 split (seed 42); models compared by 5-fold CV on the training part only; chosen by CV macro-F1, then evaluated once on the test part.

| Candidate | CV macro-F1 |
|---|---|
| Majority baseline | 0.004 |
| Logistic regression | 0.968 |
| **Random forest (chosen)** | **0.994** |
| Hist. gradient boosting | 0.992 |

Test (440 rows): accuracy **0.993**, macro precision 0.994, macro recall 0.993, macro F1 0.993, log-loss 0.053, top-3 accuracy 1.000.
Weakest classes (per-class F1 0.97): blackgram, lentil, rice.

**Caveat:** the dataset is balanced and idealised, so this is accuracy on this dataset, not field accuracy.

**Probabilities.** Isotonic calibration had the best CV log-loss (0.016 vs 0.060 uncalibrated) but was **rejected**: it set the second-choice probability to exactly 0 in 88% of test rows (alternatives become arbitrary ties), and it no longer matches the SHAP explanation. The shipped probabilities are the forest's vote shares. They rank alternatives (second choice is exactly 0 in 17% of rows) and equal *base rate + SHAP contributions* exactly (tested). They are slightly under-confident (mean top-1 probability 0.956 vs accuracy 0.993; ECE 0.040), which is the conservative direction. They are labelled "model confidence", never "suitability".

**Explanations.** Exact SHAP (TreeExplainer) per prediction, in probability points for the recommended crop, translated into sentences against that crop's own p10-p90 range in the dataset. Inputs outside the training range produce a visible warning.

## 2. Yield estimate (`yield-v1`)
**Scope: state-level reference estimate**, not a prediction for an individual farm.

Data cleaning (`ml/reports/yield_cleaning.json`), 19,689 -> 17,703 rows:

| Step | Rows | Reason |
|---|---|---|
| Non-tonne crops (coconut, cotton, jute, mesta, sunn hemp) | 1,199 | Production is in nuts or bales, so Yield is not t/ha (units per the Indian agricultural statistics handbook legend; sunn hemp unverified, so excluded) |
| Zero production / zero yield | 81 | Failed or missing record, not a 0 t/ha harvest |
| Jammu & Kashmir | 602 | All 631 negative-temperature rows are J&K (median annual mean -3 C), implausible for its cropland |
| Partial year 2020 | 37 | 37 rows vs 400-1,079 in other years |
| Yield > 10x the crop median | 67 | Entry errors (e.g. onion 381 t/ha, cashew 339 t/ha where Production/Area gives about 0.5) |

Findings documented rather than fixed: the `Yield` column differs from `Production/Area` by more than 10% in 31.6% of kept rows (the median difference is about 0%; the dataset's own `Yield` is used).
**Fertilizer, pesticide, rainfall and temperature are state-year constants** (fertilizer per hectare is identical across all crops within every state-year), so they are state averages, not crop- or farm-specific inputs, and are labelled that way.

Protocol (temporal, so same-year patterns cannot leak): fit <= 2012, validation 2013-14 (model selection + interval calibration), test 2015-19 evaluated once. The deployed model is the same recipe refit on all years.
Features: crop, state, season, rainfall, temperatures, state fertilizer and pesticide per hectare, year, and a **crop x state history** feature (out-of-fold target encoding, so a row never sees its own label).
Selection committed in advance: deployable only if the saved model is <= 40 MB and one SHAP explanation takes <= 0.3 s. The unconstrained best (leaf size 1) is 25.8 MB and 0.53 s per explanation and was ineligible; the chosen model (leaf size 3) is 9.7 MB and 0.11 s with validation log-RMSE 0.3647 vs 0.3640 for the ineligible one.

Test results (2015-19), model vs the strongest naive baseline (crop x state historical mean):

| Scope | Metric | Model | Baseline |
|---|---|---|---|
| **9 app-supported crops** (1,353 rows) | MAE (t/ha) | **0.735** | 0.873 |
| | Median abs. % error | **13.7%** | 21.5% |
| | log-RMSE | **0.311** | 0.406 |
| | RMSE / R2 | 4.27 / 0.774 | 4.47 / 0.752 |
| All 50 crops (4,724 rows) | MAE (t/ha) | **1.081** | 1.229 |
| | Median abs. % error | **16.0%** | 21.8% |
| | RMSE / R2 | 3.81 / 0.902 | 4.08 / 0.888 |

t/ha metrics over all crops are dominated by high-yield crops (sugarcane is 25.7% of total absolute error, banana 12.2%, onion 9.8%), which is why the app-crop metrics are the primary ones. Banana is large-error in absolute terms (MAE 10.5 t/ha).
Moth beans have too few test rows (<30) to report separately.

**Prediction interval.** Split-conformal on out-of-time validation residuals, multiplicative, nominal 90%. Measured test coverage: **88.6% (all crops), 92.8% (app crops)**; shown in the UI only if both are at least 85% (they are). It is wide by design: roughly 0.58x to 1.73x the estimate (median relative width 1.15).

**What drives it (global SHAP, % of mean |contribution|):** typical yield for this crop in this state 74.5%, year trend 7.7%, crop 7.3%, season 3.3%, state fertilizer 3.1%, temperature 1.8%, rainfall 0.8%, state 0.8%, state pesticide 0.6%.
**Interpretation the UI must keep:** in this dataset the estimate is mostly the crop's historical record in that state; weather and input levels adjust it only slightly (about 6%). The model does not show that fertilizer or rainfall *cause* yield changes.
**Limits:** the year feature is a trend and cannot extrapolate beyond 2019; unsupported crops/states/seasons return an explicit "unavailable" instead of an estimate.

Crop mapping (recommender -> yield dataset): rice, maize, banana, blackgram (Urad), mungbean (Moong), mothbeans (Moth), chickpea (Gram), lentil (Masoor), pigeonpeas (Arhar/Tur). Unsupported: cotton, jute, coconut (non-tonne units), kidney beans (no matching crop), and the fruits and coffee (absent from the dataset).

## 3. Fertilizer (`fertilizer_ablation.json`): why there is no product model
5-fold stratified CV, random forest, 2,097 unique rows, 21 products (chance 4.8%):

| Features | Accuracy |
|---|---|
| All | 1.000 |
| **N, P, K only** | **0.987** |
| Soil type only | 0.381 |
| **Temperature + humidity + moisture only** | **0.107** (permutation p = 0.02: detectable, useless) |
| Environment + soil type | 0.492 |

The N/P/K columns are each *product's own composition* (e.g. urea about 96% nitrogen), so the label is encoded in the features, and the soil-type column describes the product too ("Avoid acidic soils"). Real farm conditions carry almost no signal. A model would only look accurate by reading the answer off the label.
**Decision:** no model. The feature offers (a) nutrient status against each crop's own N/P/K inter-quartile band from the crop dataset (bands for different crops mostly do not overlap: 61-82% of crop pairs), and (b) products ranked by how much of their recorded composition is the low nutrient minus the high nutrient, with no quantities. Both are labelled as rule/data-derived, with a soil-test caveat.

## 4. Known limitations
- Both datasets are public and simplified; neither replaces a soil test or local agronomy advice.
- Crop accuracy reflects an idealised, balanced dataset.
- Yield is a state-level annual reference; it has no information about the user's own farm management.
- The yield interval is wide and valid in aggregate, not per crop.
- Probabilities are model confidence, not agronomic suitability.
