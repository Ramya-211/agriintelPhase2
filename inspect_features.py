import pandas as pd
import numpy as np
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
print("\n--- UNIQUE VALUES IN IMPORTANT FEATURES ---")
for col in ["Temperature", "Rainfall", "Humidity", "pH",
            "Nitrogen", "Phosphorus", "Potassium",
            "Fertilizer", "Pesticide"]:
    print(f"{col}: {df[col].nunique()}")
print("\n--- PESTICIDE BY YEAR ---")
print(df.groupby("Year")["Pesticide"].agg(
    ["count", "nunique", "min", "max", "mean"]
).to_string())
print("\n--- FERTILIZER VS NPK ---")
df["NPK_Sum"] = df["Nitrogen"] + df["Phosphorus"] + df["Potassium"]
df["Fertilizer_Diff"] = (df["Fertilizer"] - df["NPK_Sum"]).abs()
print(df["Fertilizer_Diff"].describe().to_string())
print("Rows with difference > 1:", (df["Fertilizer_Diff"] > 1).sum())
print("\n--- ZERO OR VERY LOW VALUES ---")
for col in ["Yield", "Rainfall", "Nitrogen", "Phosphorus",
            "Potassium", "Fertilizer", "Pesticide"]:
    print(f"{col}: zero={(df[col] == 0).sum()}, "
          f"below 1={(df[col] < 1).sum()}")
print("\n--- EXTREME YIELD RECORDS ---")
print(df.nlargest(20, "Yield")[
    ["Year", "Region", "Crop", "Yield", "Temperature",
     "Rainfall", "Nitrogen", "Phosphorus", "Potassium"]
].to_string(index=False))
print("\n--- LOW YIELD RECORDS ---")
print(df.nsmallest(20, "Yield")[
    ["Year", "Region", "Crop", "Yield"]
].to_string(index=False))
print("\n--- CROP-SEASON CONSISTENCY ---")
print(df.groupby("Crop")["Season"].nunique().sort_values(ascending=False).to_string())
print("\n--- YEARLY ROW COUNTS ---")
print(df.groupby("Year").size().tail(10).to_string())
