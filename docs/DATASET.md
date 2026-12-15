# Metro Interstate Traffic Volume dataset card

## Intended use

FlowCast uses this dataset to evaluate traffic-volume forecasting at 1, 3, 6, 12 and 24 hours ahead for one historical US interstate corridor. It is suitable for a reproducible internship demonstration and model comparison. It does not validate live, citywide, Indian-road, congestion, route travel-time, or collision-risk claims.

## Source and license

- **Creator:** John Hogue
- **Repository:** [UCI Machine Learning Repository, dataset 492](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume)
- **DOI:** 10.24432/C5X60B
- **License:** CC BY 4.0
- **Coverage:** westbound I-94 ATR 301 between Minneapolis and St Paul, Minnesota, 2012–2018
- **Target:** hourly traffic volume in vehicles per hour

## Inputs used

The models use current and lagged traffic volume, temperature, hourly rain and snow, cloud cover, holiday status, and calendar cycles. Text weather descriptions are excluded from these models.

## Processing decisions

The source can contain multiple weather descriptions for a timestamp. FlowCast collapses these to one hourly record, preserving the median traffic volume and aggregated numeric weather values. It creates a regular hourly index, records whether traffic was observed, and forward-fills weather for at most three hours using past observations only. Leading missing weather and longer gaps stay missing; no backward fill or interpolation is used. Implausible temperature and precipitation values are marked missing before hourly aggregation so they cannot contaminate the aggregates. The literal holiday value `None` is retained, rather than parsed as a missing value.

The actual observed source range is 2012-10-02 09:00:00 to 2018-09-30 23:00:00 (48,204 raw records; 52,551 regular hourly slots). All timestamps remain source-local wall-clock values; DST ambiguities are not silently converted to UTC.

Current `0.6.0` CQR evaluation (and `0.5.0` residual baseline) use chronological training (70%), model-selection validation (7.5%), independent interval calibration (7.5%) and final test (15%). Each earlier row is purged unless its target is strictly before the next partition's first issue time. At +1h, 27,519 eligible rows yield 19,262 train / 2,063 validation / 2,063 calibration / 4,128 test after three purged boundary rows. Other horizons have their own eligibility counts and boundaries; see [the model card](../MODEL_CARD.md) and [the historical snapshot](evaluation-2026-12-02.json).

Feature creation uses observations at or before issue time; shifts run on a regular hourly index so gaps do not shorten a horizon. No target-hour observed weather is used. Persistence, weekly seasonal (target minus 168h) and all learned models share eligible samples per horizon. Missing-data exclusion limits conclusions for periods with unavailable measurements. The dataset does not establish ingestion latency, so observation availability at its timestamp is an evaluation assumption.

## Limitations

The dataset represents one direction at one interstate recorder and ends in 2018. Traffic patterns may have changed. It lacks route geometry, free-flow speed, observed travel time, collisions, exposure, and current forecast weather. Results cannot be generalized to another corridor without collecting and evaluating matching data.
