---
title: How AgriIntel weather risks and alerts are determined
publisher: AgriIntel project notes (authored, not peer-reviewed)
source_kind: authored
licence: Project-authored; distributed with this repository
topic: project_weather
tags: alerts
---
# Source and freshness
Weather comes from a weather data provider as a model-analysed current condition for the farm's coordinates plus a multi-day forecast. The current block is an analysis for the location, not a reading from a station on the farm, and forecast values are predictions. Each stored snapshot records its provider and retrieval time. A snapshot older than the freshness window is called cached and is never presented as current.

# Documented thresholds
Risks are flagged only when forecast values cross documented thresholds: heavy rain at 64.5, 115.6 and 204.5 millimetres per day (the India Meteorological Department's heavy, very heavy and extremely heavy classes), heat at 40 and 45 degrees Celsius daily maximum, frost at or below 2 and 0 degrees Celsius daily minimum, wind gusts at 62, 75 and 89 kilometres per hour, and a dry week when less than 2 millimetres of rain is forecast over seven days for a rainfed farm. A further rule compares forecast temperature with the usual range for the farm's current crop in the crop dataset.

# Alerts
An alert records what happened, why it matters, what the farmer could consider, and the evidence and threshold it was based on. Alerts are advisory. They are created only from fresh data and are resolved automatically when the condition no longer holds.
