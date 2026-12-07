---
title: How AgriIntel's crop recommendation model works and what its numbers mean
publisher: AgriIntel project notes (authored, not peer-reviewed)
source_kind: authored
licence: Project-authored; distributed with this repository
topic: project_models
tags: crop-model,random-forest,shap,uncalibrated
---
# What the model does
The crop advisor is a Random Forest classifier trained on a public crop-recommendation dataset. It takes soil nitrogen, phosphorus, potassium, soil pH, temperature, humidity and rainfall and returns the crop whose pattern in the training data is closest, together with other crops it considered.

# What the percentages are
The percentage shown with each crop is a vote share: the fraction of the trees in the forest that voted for that crop. It is not a calibrated probability, and it must not be read as the chance that the crop will succeed on a farm. Calibration measures such as expected calibration error are reported in the model card so the reader can judge how closely vote shares track real frequencies on held-out data.

# Explanations
Explanations are SHAP (TreeSHAP) values computed from the actual trained model for the specific input. They show how much each input moved that crop's vote share up or down relative to the model's average, in percentage points. They describe the model's behaviour on the training data, not the cause of crop success in the field.

# Limits
The dataset is a recommendation dataset and not a record of measured yields on farms, so the model reflects patterns in that data and not guaranteed agronomic outcomes. Results are advisory and should be checked against local expert advice.
