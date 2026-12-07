---
title: How AgriIntel's yield reference and fertilizer guidance work
publisher: AgriIntel project notes (authored, not peer-reviewed)
source_kind: authored
licence: Project-authored; distributed with this repository
topic: project_models
tags: yield,state-level,fertilizer,rule-based,interval
---
# Yield forecast is a state-level reference
The yield model is trained on state-level crop statistics by year. Its output is a reference estimate of typical yield for a crop, state and season, in tonnes per hectare. It is not a forecast of a particular farm's yield and not a measured value. Rainfall, temperature, fertilizer and pesticide inputs in the data are state-year averages, so they are not specific to an individual farm unless the user overrides them.

# Prediction interval
When shown, the interval is a range built from validation residuals so that, on held-out years, it contained the actual state-level yield about as often as the stated nominal level. It is wide by design and is not a guarantee for one farm. If coverage is not good enough, the interval is not shown.

# Unsupported combinations
If the model has no history for the crop in the chosen state, it says the estimate is unavailable. It does not guess.

# Fertilizer guidance is rule-based
The fertilizer analysis compares the farm's recorded N, P and K with the typical band of that crop's readings in the crop dataset and labels each nutrient low, adequate or high. The product ranking is derived from product composition in a fertilizer dataset. It is rule and data derived, not a machine-learning model. It gives no application rate and is not a validated dosage recommendation.
