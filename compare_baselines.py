import pandas as pd
import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
df = df.sort_values(["Region", "Crop", "Year"]).reset_index(drop=True)
train = df[df["Year"].between(1966, 2007)]
valid = df[df["Year"].between(2008, 2012)].copy()
medians = train.groupby("Crop")["Yield"].median()
valid["CropMedian"] = valid["Crop"].map(medians)
previous = df[["Region", "Crop", "Year", "Yield"]].copy()
previous["Year"] += 1
previous = previous.rename(columns={"Yield": "PreviousYearYield"})
valid = valid.merge(
    previous,
    on=["Region", "Crop", "Year"],
    how="left",
    validate="one_to_one"
)
common = valid.dropna(subset=["PreviousYearYield", "CropMedian"]).copy()
print("COMMON VALIDATION ROWS:", len(common))
for name, pred in [
    ("Crop median", common["CropMedian"]),
    ("Previous year", common["PreviousYearYield"])
]:
    actual = common["Yield"]
    print(f"\n{name}")
    print("MAE:", round(mean_absolute_error(actual, pred), 4))
    print("RMSE:", round(np.sqrt(mean_squared_error(actual, pred)), 4))
    print("R2:", round(r2_score(actual, pred), 4))
print("\n--- PER-CROP COMPARISON ---")
rows = []
for crop, group in common.groupby("Crop"):
    actual = group["Yield"]
    median_pred = group["CropMedian"]
    previous_pred = group["PreviousYearYield"]
    rows.append({
        "Crop": crop,
        "Rows": len(group),
        "Median_MAE": mean_absolute_error(actual, median_pred),
        "PreviousYear_MAE": mean_absolute_error(actual, previous_pred),
        "Median_RMSE": np.sqrt(mean_squared_error(actual, median_pred)),
        "PreviousYear_RMSE": np.sqrt(mean_squared_error(actual, previous_pred))
    })
result = pd.DataFrame(rows).sort_values("PreviousYear_MAE")
print(result.round(2).to_string(index=False))
print("\n--- PER-CROP COVERAGE ---")
print(common.groupby("Crop").size().to_string())
