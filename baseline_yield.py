import pandas as pd
import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
df = df.sort_values(["Region", "Crop", "Year"]).reset_index(drop=True)
train = df[df["Year"].between(1966, 2007)].copy()
valid = df[df["Year"].between(2008, 2012)].copy()
def report(name, actual, predicted):
    mae = mean_absolute_error(actual, predicted)
    mse = mean_squared_error(actual, predicted)
    rmse = np.sqrt(mse)
    r2 = r2_score(actual, predicted)
    print(f"\n{name}")
    print(f"Evaluated rows: {len(actual):,}")
    print(f"MAE:  {mae:.4f}")
    print(f"MSE:  {mse:.4f}")
    print(f"RMSE: {rmse:.4f}")
    print(f"R2:   {r2:.4f}")
print("TRAINING-ONLY BASELINES")
print("Training rows:", len(train))
print("Validation rows:", len(valid))
# Baseline 1: training median yield for each crop
crop_medians = train.groupby("Crop")["Yield"].median()
fallback = train["Yield"].median()
valid["CropMedianPrediction"] = (
    valid["Crop"].map(crop_medians).fillna(fallback)
)
report(
    "BASELINE 1: CROP MEDIAN",
    valid["Yield"],
    valid["CropMedianPrediction"]
)
# Baseline 2: actual yield from the immediately preceding year
previous = df[["Region", "Crop", "Year", "Yield"]].copy()
previous["Year"] += 1
previous = previous.rename(columns={"Yield": "PreviousYearYield"})
valid = valid.merge(
    previous,
    on=["Region", "Crop", "Year"],
    how="left",
    validate="one_to_one"
)
valid_with_previous = valid.dropna(subset=["PreviousYearYield"])
report(
    "BASELINE 2: PREVIOUS YEAR",
    valid_with_previous["Yield"],
    valid_with_previous["PreviousYearYield"]
)
print("\nPrevious-year coverage:")
print(f"{len(valid_with_previous):,} / {len(valid):,} "
      f"({len(valid_with_previous) / len(valid) * 100:.2f}%)")
print("\nBaseline evaluation completed. No models trained.")
