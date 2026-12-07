
"""
Clean the state-level crop-yield dataset reproducibly.

Outputs:
    data/processed/crop_yield_clean.csv
    data/processed/crop_mapping.json
    ml/reports/yield_cleaning.json

Every exclusion is counted and justified in the cleaning report.
"""

import json
import numpy as np
import pandas as pd

from common import PROCESSED, RAW, REPORTS, now_utc_iso, sha256_file


# =========================================================
# 1. LOAD DATASET
# =========================================================

csv = RAW / "crop_yield.csv"

if not csv.exists():
    raise FileNotFoundError(f"Dataset not found: {csv}")

df = pd.read_csv(csv)

required_columns = [
    "Crop",
    "Crop_Year",
    "Season",
    "State",
    "Area",
    "Production",
    "Annual_Rainfall",
    "Avg_Temperature",
    "Max_Temperature",
    "Min_Temperature",
    "Fertilizer",
    "Pesticide",
    "Yield",
]

missing_columns = [
    col for col in required_columns if col not in df.columns
]

if missing_columns:
    raise ValueError(
        f"Required columns missing from dataset: {missing_columns}"
    )

log = {
    "source": csv.name,
    "source_sha256": sha256_file(csv),
    "rows_in": int(len(df)),
    "steps": [],
    "generated_at": now_utc_iso(),
}


# =========================================================
# 2. DATASET INITIAL INSPECTION
# =========================================================

log["initial_inspection"] = {
    "shape": list(df.shape),
    "columns": df.columns.tolist(),
    "data_types": df.dtypes.astype(str).to_dict(),
    "missing_values": (
        df.isna().sum().astype(int).to_dict()
    ),
    "exact_duplicate_rows": int(df.duplicated().sum()),
    "unique_crops": int(df["Crop"].nunique()),
    "unique_states": int(df["State"].nunique()),
}


# =========================================================
# 3. CLEANING FUNCTION
# =========================================================

def drop(mask, reason, why):
    """
    Remove rows matching a condition and record the
    number of removed rows and the reason.
    """
    global df

    mask = pd.Series(mask, index=df.index).fillna(False)
    removed = int(mask.sum())

    log["steps"].append({
        "reason": reason,
        "rows_removed": removed,
        "justification": why,
    })

    df = df.loc[~mask].copy()


# =========================================================
# 4. NORMALIZE CATEGORICAL COLUMNS
# =========================================================

for col in ["Crop", "Season", "State"]:
    df[col] = (
        df[col]
        .astype("string")
        .str.strip()
        .replace("", pd.NA)
    )


# =========================================================
# 5. CONVERT NUMERIC COLUMNS
# =========================================================

numeric_columns = [
    "Crop_Year",
    "Area",
    "Production",
    "Annual_Rainfall",
    "Avg_Temperature",
    "Max_Temperature",
    "Min_Temperature",
    "Fertilizer",
    "Pesticide",
    "Yield",
]

for col in numeric_columns:
    df[col] = pd.to_numeric(
        df[col],
        errors="coerce",
    )


# =========================================================
# 6. REMOVE MISSING IDENTIFIERS
# =========================================================

identifier_columns = [
    "Crop",
    "Season",
    "State",
    "Crop_Year",
]

drop(
    df[identifier_columns].isna().any(axis=1),
    "missing_identifiers",
    "Remove rows missing crop, season, state or crop year.",
)


# =========================================================
# 7. REMOVE MISSING NUMERIC VALUES
# =========================================================

drop(
    df[numeric_columns].isna().any(axis=1),
    "missing_numeric_values",
    (
        "Remove rows with missing or non-numeric required "
        "measurements. Missing target values are not imputed."
    ),
)


# =========================================================
# 8. REMOVE INFINITE NUMERIC VALUES
# =========================================================

finite_mask = np.isfinite(
    df[numeric_columns].to_numpy(dtype=float)
).all(axis=1)

drop(
    ~finite_mask,
    "non_finite_values",
    "Remove rows containing positive or negative infinity.",
)


# =========================================================
# 9. REMOVE EXACT DUPLICATE ROWS
# =========================================================

drop(
    df.duplicated(),
    "exact_duplicate_rows",
    (
        "Remove records that are identical across all "
        "columns, retaining the first occurrence."
    ),
)


# =========================================================
# 10. IDENTIFY REPEATED NATURAL KEYS
# =========================================================

natural_key = [
    "Crop",
    "Crop_Year",
    "Season",
    "State",
]

repeated_records = df[
    df.duplicated(
        subset=natural_key,
        keep=False,
    )
]

log["repeated_natural_keys"] = {
    "rows_involved": int(len(repeated_records)),
    "unique_combinations": int(
        repeated_records[natural_key].drop_duplicates().shape[0]
    ),
    "note": (
        "Repeated crop-year-season-state combinations are "
        "reported but retained because their measurements "
        "may differ. They require domain-level verification."
    ),
}


# =========================================================
# 11. REMOVE CROPS WITH INCOMPATIBLE PRODUCTION UNITS
# =========================================================

NON_TONNE = {
    "Coconut": "nuts",
    "Cotton(lint)": "bales (170 kg)",
    "Jute": "bales (180 kg)",
    "Mesta": "bales (180 kg)",
    "Sannhamp": "unit unverified (likely bales)",
}

drop(
    df["Crop"].isin(NON_TONNE),
    "non_tonne_crops",
    (
        "Yield is not consistently tonnes per hectare for "
        f"these crops: {NON_TONNE}"
    ),
)


# =========================================================
# 12. REMOVE INVALID AREA, PRODUCTION AND YIELD
# =========================================================

drop(
    df["Production"] <= 0,
    "zero_production",
    "Production must be positive; zero or negative production is invalid.",
)

drop(
    df["Yield"] <= 0,
    "zero_yield",
    (
        "Yield must be positive because the training scripts "
        "use the logarithm of yield."
    ),
)

drop(
    df["Area"] <= 0,
    "non_positive_area",
    "Area must be positive for per-hectare calculations.",
)


# =========================================================
# 13. PRESERVE ORIGINAL DOMAIN-SPECIFIC EXCLUSIONS
# =========================================================

drop(
    df["State"] == "Jammu and Kashmir",
    "jk_implausible_climate",
    (
        "Preserves the original project exclusion: the identified "
        "negative-temperature records were concentrated in J&K "
        "and were considered unsuitable for this analysis."
    ),
)

drop(
    df["Crop_Year"] == 2020,
    "partial_year_2020",
    (
        "Preserves the original project exclusion of 2020, "
        "which contains substantially fewer records than other years."
    ),
)


# =========================================================
# 14. FEATURE ENGINEERING
# =========================================================

# These are state-year average input intensities,
# not farm-specific measurements.

df["fert_kg_per_ha"] = (
    df["Fertilizer"] / df["Area"]
)

df["pest_kg_per_ha"] = (
    df["Pesticide"] / df["Area"]
)

derived_columns = [
    "fert_kg_per_ha",
    "pest_kg_per_ha",
]


# =========================================================
# 15. VALIDATE DERIVED FEATURES
# =========================================================

derived_finite = np.isfinite(
    df[derived_columns].to_numpy(dtype=float)
).all(axis=1)

drop(
    ~derived_finite,
    "invalid_derived_features",
    (
        "Remove rows where fertilizer or pesticide per-hectare "
        "calculations produce non-finite values."
    ),
)


# =========================================================
# 16. CROP-WISE EXTREME-YIELD OUTLIER DETECTION
# =========================================================

# Preserve the original project rule:
# Remove yields greater than 10 times their crop median.

crop_median = (
    df.groupby("Crop")["Yield"]
    .transform("median")
)

outlier_threshold = 10 * crop_median

outlier_mask = (
    df["Yield"] > outlier_threshold
)

drop(
    outlier_mask,
    "extreme_yield_outliers",
    (
        "Remove yield values exceeding 10 times the "
        "corresponding crop's median yield. This preserves "
        "the original project outlier rule."
    ),
)


# =========================================================
# 17. FINAL DATA VALIDATION
# =========================================================

if df.empty:
    raise ValueError(
        "No records remain after data cleaning."
    )

final_numeric_columns = (
    numeric_columns + derived_columns
)

if df[final_numeric_columns].isna().any().any():
    raise ValueError(
        "Missing numeric values remain after cleaning."
    )

if not np.isfinite(
    df[final_numeric_columns].to_numpy(dtype=float)
).all():
    raise ValueError(
        "Infinite numeric values remain after cleaning."
    )

if (df["Area"] <= 0).any():
    raise ValueError(
        "Non-positive area values remain after cleaning."
    )

if (df["Production"] <= 0).any():
    raise ValueError(
        "Non-positive production values remain after cleaning."
    )

if (df["Yield"] <= 0).any():
    raise ValueError(
        "Non-positive yield values remain after cleaning."
    )


# =========================================================
# 18. DATA QUALITY ANALYSIS
# =========================================================

check_df = df[
    (df["Production"] > 0)
    & (df["Area"] > 0)
]

relative_difference = (
    check_df["Yield"]
    / (check_df["Production"] / check_df["Area"])
) - 1

deviation_percentage = round(
    float(
        (relative_difference.abs() > 0.10).mean()
    ) * 100,
    1,
)

log["notes"] = [
    (
        f"Yield differs from Production/Area by more than "
        f"10% in {deviation_percentage}% of retained rows. "
        "The dataset's original Yield column remains the target."
    ),
    (
        "Fertilizer/Pesticide per hectare are derived from "
        "state-year measurements. Rainfall and temperature "
        "are also state-year-level averages, not farm-specific inputs."
    ),
    (
        "Missing required values are handled using complete-case "
        "row removal. No target or predictor imputation is performed."
    ),
    (
        "Exact duplicates are removed. Repeated natural-key "
        "combinations are reported but retained for verification."
    ),
    (
        "Extreme yields are filtered using the original "
        "10-times-crop-median threshold."
    ),
]


# =========================================================
# 19. FINAL DATASET SUMMARY
# =========================================================

log["rows_out"] = int(len(df))

log["crops_kept"] = int(
    df["Crop"].nunique()
)

log["states_kept"] = int(
    df["State"].nunique()
)

log["years"] = [
    int(df["Crop_Year"].min()),
    int(df["Crop_Year"].max()),
]

log["final_inspection"] = {
    "shape": list(df.shape),
    "missing_values": (
        df.isna().sum().astype(int).to_dict()
    ),
    "exact_duplicate_rows": int(df.duplicated().sum()),
    "crop_counts": (
        df["Crop"].value_counts().to_dict()
    ),
    "year_counts": (
        df["Crop_Year"]
        .value_counts()
        .sort_index()
        .to_dict()
    ),
}


# =========================================================
# 20. RENAME COLUMNS AND SAVE CLEANED DATASET
# =========================================================

PROCESSED.mkdir(
    parents=True,
    exist_ok=True,
)

out = df.rename(
    columns={
        "Crop_Year": "year",
        "Annual_Rainfall": "rainfall_mm",
        "Avg_Temperature": "temp_avg",
        "Max_Temperature": "temp_max",
        "Min_Temperature": "temp_min",
        "Crop": "crop",
        "Season": "season",
        "State": "state",
        "Area": "area_ha",
        "Yield": "yield_t_ha",
    }
)

cols = [
    "crop",
    "year",
    "season",
    "state",
    "area_ha",
    "Production",
    "yield_t_ha",
    "rainfall_mm",
    "temp_avg",
    "temp_max",
    "temp_min",
    "fert_kg_per_ha",
    "pest_kg_per_ha",
]

out[cols].to_csv(
    PROCESSED / "crop_yield_clean.csv",
    index=False,
)


# =========================================================
# 21. RECOMMENDER CROP -> YIELD DATASET CROP MAPPING
# =========================================================

supported = set(df["Crop"])


MAP = {
    # Existing supported crops
    "rice": "Rice",
    "maize": "Maize",
    "banana": "Banana",
    "blackgram": "Urad",
    "mungbean": "Moong(Green Gram)",
    "mothbeans": "Moth",
    "chickpea": "Gram",
    "lentil": "Masoor",
    "pigeonpeas": "Arhar/Tur",

    # Additional yield-supported crops
    "bajra": "Bajra",
    "barley": "Barley",
    "castor": "Castor seed",
    "dry_chillies": "Dry chillies",
    "groundnut": "Groundnut",
    "horsegram": "Horse-gram",
    "jowar": "Jowar",
    "linseed": "Linseed",
    "potato": "Potato",
    "ragi": "Ragi",
    "rapeseed_mustard": "Rapeseed &Mustard",
    "sesamum": "Sesamum",
    "small_millets": "Small millets",
    "wheat": "Wheat",
}


missing_mapped_crops = [
    value for value in MAP.values()
    if value not in supported
]

if missing_mapped_crops:
    raise ValueError(
        "Mapped crops are missing after cleaning: "
        f"{missing_mapped_crops}"
    )

reasons = {
    "kidneybeans": (
        "no matching crop (dataset has only generic 'Peas & beans')"
    ),
    "cotton": (
        "dataset reports cotton in bales, not tonnes"
    ),
    "jute": (
        "dataset reports jute in bales, not tonnes"
    ),
    "coconut": (
        "dataset reports coconut in nuts, not tonnes"
    ),
}

recommendation_csv = RAW / "crop_recommendation.csv"

if not recommendation_csv.exists():
    raise FileNotFoundError(
        f"Recommendation dataset not found: {recommendation_csv}"
    )

rec_crops = sorted(
    pd.read_csv(recommendation_csv)["label"]
    .dropna()
    .unique()
)

unsupported = {
    crop: reasons.get(
        crop,
        "crop not present in the yield dataset",
    )
    for crop in rec_crops
    if crop not in MAP
}

crop_mapping = {
    "supported": MAP,
    "unsupported": unsupported,
}

(PROCESSED / "crop_mapping.json").write_text(
    json.dumps(crop_mapping, indent=2),
    encoding="utf-8",
)

log["crop_mapping"] = crop_mapping


# =========================================================
# 22. SAVE CLEANING REPORT
# =========================================================

REPORTS.mkdir(
    parents=True,
    exist_ok=True,
)

report_path = REPORTS / "yield_cleaning.json"

report_path.write_text(
    json.dumps(log, indent=2),
    encoding="utf-8",
)


# =========================================================
# 23. PRINT CLEANING SUMMARY
# =========================================================

print("\n========== YIELD DATA CLEANING REPORT ==========\n")

for step in log["steps"]:
    print(
        f"{step['reason']:30s} "
        f"-{step['rows_removed']} rows"
    )

print("\nRows:", log["rows_in"], "->", log["rows_out"])
print("Crops:", log["crops_kept"])
print("States:", log["states_kept"])
print("Years:", log["years"])

print(
    "Repeated natural-key rows:",
    log["repeated_natural_keys"]["rows_involved"],
)

print("Mapped crops:", len(MAP))
print("Unsupported crops:", len(unsupported))

print("\nData quality notes:")
for note in log["notes"]:
    print("-", note)

print("\nCleaned dataset:", PROCESSED / "crop_yield_clean.csv")
print("Crop mapping:", PROCESSED / "crop_mapping.json")
print("Cleaning report:", report_path)

print("\nPreprocessing completed successfully.")
