# Northline Data Quality Report

Generated directly from cleaned Northline ingestion telemetry (`quality.json` and `rejected.csv`). Original raw CSVs remain untouched outside Git; missing evaluation targets and labels are never fabricated.

## 1. Source Integrity & Grid Coverage

- **Date range**: `2025-01-01 00:00:00` to `2025-05-31 23:30:00` (30-minute cadence).
- **Segments & complete grid**: `25` segments, `181,200` regular grid rows.
- **Duplicates removed**: `1,767` (policy: most-complete record wins, source row order breaks ties).
- **Explicit missing windows retained**: `4,499`.
- **Congestion labels derived**: `25,943` (disagreements with supplied labels: `0`).
- **Join coverage**: weather `100.0%`, calendar `100.0%`.

| Source File | Raw Rows | SHA-256 |
|---|---:|---|
| `traffic_sensor_log.csv` | 178,468 | `8f793f3643c891d4fdda7b66c5c4792d24f4db3f26a07cccb8f1d613e254062a` |
| `weather_observations.csv` | 10,872 | `63f3dc54a491dfd5d4663d8bf0602779084c30a1396f0c7b4fd177e132bc8a31` |
| `calendar_events.csv` | 151 | `60d3de6b731486e02f6edaa3515af87c2472231a211b48d94d7a3cad38799b9c` |

## 2. Rejected & Masked Input Audit

| Source File | Reason | Records Flagged |
|---|---|---:|
| `traffic_sensor_log.csv` | duplicate segment timestamp | 1,767 |
| `traffic_sensor_log.csv` | invalid traffic_volume | 239 |
| `traffic_sensor_log.csv` | invalid avg_speed | 236 |
| `traffic_sensor_log.csv` | invalid occupancy | 229 |

## 3. Before vs After Missing Values

Because missing segment/time windows (`4,499` rows) are inserted explicitly onto the complete grid rather than interpolated across gaps, `missing_after` includes both missing raw fields and inserted grid gaps.

| Field | Missing Before (Raw) | Missing After (Complete Grid) | Cleaning / Mask Rule |
|---|---:|---:|---|
| `traffic_volume` | 4,387 | 9,086 | Negative/non-finite masked; grid gaps preserved as NaN |
| `avg_speed` | 4,382 | 9,078 | Values outside [0, 200] masked; grid gaps preserved as NaN |
| `occupancy` | 4,383 | 9,072 | Values outside [0, 100] masked; grid gaps preserved as NaN |
| `congestion_level` | 26,883 | 5,180 | Missing derived strictly from V/C bands when volume is valid |
| `travel_time` | 0 | 4,499 | Non-positive masked; grid gaps preserved as NaN |
| `accident_count` | 0 | 4,499 | Negative/fractional masked; grid gaps preserved as NaN |
| `temperature` | 167 | 2,790 | Values outside [-90, 60] C masked; weather gaps un-imputed |
| `rainfall` | 0 | 0 | Negative values masked |
| `visibility` | 111 | 1,856 | Negative values masked; weather gaps un-imputed |

## 4. Statistical Outlier Audit (Descriptive Only)

Physical range violations are masked above; statistical extremes (IQR / Z-score) are audited here without silently deleting real traffic spikes.

| Field | Q1 | Q3 | IQR Fences | IQR Flags | |Z| > 3 Flags |
|---|---:|---:|---|---:|---:|
| `traffic_volume` | 195.00 | 601.00 | [-414.00, 1210.00] | 2,079 | 1,194 |
| `avg_speed` | 36.20 | 50.90 | [14.15, 72.95] | 4,705 | 898 |
| `occupancy` | 14.20 | 43.70 | [-30.05, 87.95] | 999 | 780 |
| `travel_time` | 2.20 | 4.09 | [-0.63, 6.92] | 10,996 | 3,558 |

## 5. Causal Imputation & IQR Feature Treatment Evaluation

Evaluated strictly on chronological `validation` (`h=30m`, `targets_imputed=False`). Training-partition IQR bounds are fitted solely before validation start and applied only to historical input features.

| Variant | Ffill | IQR Cap | Imputed | Capped | Val MAE | Val RMSE | Val R² |
|---|---:|---|---:|---:|---:|---:|---:|
| `raw_missing_indicators` | 0 | No | 0 | 0 | 42.67 | 62.95 | 0.9490 |
| `causal_ffill_gap2` | 2 | No | 31,675 | 0 | 43.33 | 63.41 | 0.9482 |
| `iqr_capped_features` | 0 | Yes | 0 | 18,545 | 42.95 | 63.41 | 0.9482 |
| `causal_ffill_gap2_and_iqr_cap` | 2 | Yes | 31,675 | 18,545 | 43.12 | 63.35 | 0.9483 |

- **Validation-lowest RMSE variant**: `raw_missing_indicators`.

## 6. Alignment Rules & Unresolved Limitations

- **Sensor timing**: Raw timestamps indicate 30-minute window start; features treat readings as available strictly at window end (`+30 min`).
- **Weather timing**: Descriptive EDA uses the same clock hour; forecasting lags weather conservatively until hour end (`+1h`).
- **Unresolved provenance limits**: Real-world origin/timezone is unverified; `travel_time` is supplied/derived rather than independent GPS telemetry; and no validated road-network order exists for end-to-end corridor travel-time summation.
