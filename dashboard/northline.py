"""Run: streamlit run dashboard/northline.py (from the repository root)."""

import json
import sys
import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.northline import jobs, service  # noqa: E402
from ml.northline.data import FILES, prepare  # noqa: E402

st.set_page_config(page_title="FlowCast · Northline", layout="wide")
st.title("FlowCast · Northline corridor")
st.caption("Historical assignment data • no live sensor connection • volumes per 30-minute window")
try:
    summary = service.summary()
except FileNotFoundError:
    st.error("Prepare the three source tables with python -m ml.northline.data --source PATH")
    st.stop()
views = [
    "Prediction",
    "Historical trends",
    "Congestion heatmap",
    "Road comparison",
    "Model performance",
    "Feature importance",
    "Forecast visualisation",
    "Prediction confidence",
    "Weather vs traffic",
    "Data quality",
    "Upload and predict",
    "Local training",
]
view = st.sidebar.radio("View", views)
road = st.sidebar.selectbox("Road segment", [item["road_id"] for item in summary["segments"]])
horizon = st.sidebar.selectbox("Horizon (minutes)", summary["horizons_minutes"])
data = service.observations()
segment = data.loc[data.road_id.eq(road)].copy()
frame = service.feature_table(horizon)
times = frame.loc[frame.road_id.eq(road) & frame.target_traffic_volume.notna(), "issue_time"]
try:
    test_start = pd.Timestamp(
        service.artifact(horizon, "traffic_volume")["boundaries"]["test_start"]
    )
    times = times.loc[times.ge(test_start)]
except FileNotFoundError:
    st.warning("Models for this horizon are not trained yet.")
    st.stop()
issue = st.sidebar.select_slider(
    "Issue time (source local)", options=times.tolist(), value=times.iloc[-1]
)
try:
    if view in ("Prediction", "Prediction confidence"):
        forecast = service.forecast(road, horizon, issue.isoformat())
        st.write(f"Target window: {forecast['identity']['target_time']}")
        rows = [{"target": target, **values} for target, values in forecast["targets"].items()]
        display = pd.DataFrame(rows).drop(columns=["class_probabilities"])
        display[["forecast", "observed"]] = display[["forecast", "observed"]].astype(str)
        st.dataframe(display, width="stretch")
        st.info(
            "Recorded target is shown for retrospective comparison. "
            "It was unavailable at issue time."
        )
        st.download_button(
            "Export this forecast",
            json.dumps(forecast, indent=2),
            file_name="northline-forecast.json",
            mime="application/json",
        )
        if view == "Prediction confidence":
            evaluation_data = service.evaluation(horizon)
            interval_rows = [
                {
                    "target": target_name,
                    "coverage_level": f"{int(float(lvl) * 100)}%",
                    "empirical_test_coverage": f"{stats['coverage']:.2%}",
                    "mean_interval_width": round(float(stats["mean_width"]), 3),
                    "calibration_samples": stats["calibration_count"],
                }
                for target_name, target_info in evaluation_data["targets"].items()
                for lvl, stats in target_info.get("intervals", {}).items()
            ]
            if interval_rows:
                st.subheader(f"Held-out conformal interval calibration (+{horizon} min)")
                st.dataframe(pd.DataFrame(interval_rows), width="stretch")
        if view == "Prediction":
            with st.form("weather"):
                temperature = st.number_input(
                    "Temperature °C", min_value=-60.0, max_value=60.0, value=25.0
                )
                rainfall = st.number_input(
                    "Hourly rainfall mm", min_value=0.0, max_value=300.0, value=0.0
                )
                visibility = st.number_input(
                    "Visibility m", min_value=0.0, max_value=100000.0, value=5000.0
                )
                if st.form_submit_button("Estimate weather scenario"):
                    scenario = service.forecast(
                        road,
                        horizon,
                        issue.isoformat(),
                        {
                            "temperature": temperature,
                            "rainfall": rainfall,
                            "visibility": visibility,
                        },
                    )
                    st.json(
                        {
                            key: value.get("scenario")
                            for key, value in scenario["targets"].items()
                            if value.get("scenario")
                        }
                    )
                    st.caption("Model estimate under changed inputs, not a causal weather effect.")
    elif view == "Historical trends":
        segment_tail = segment.set_index("timestamp")[
            ["traffic_volume", "avg_speed", "congestion_level", "travel_time", "accident_count"]
        ].tail(336)
        st.line_chart(segment_tail[["traffic_volume", "avg_speed"]])
        st.caption("Separate units: traffic volume vehicles/30 minutes; speed km/h.")
        st.download_button(
            "Export selected segment range CSV",
            service.sanitize_csv_frame(segment_tail).to_csv().encode("utf-8"),
            file_name=f"northline-{road}-recent.csv",
            mime="text/csv",
        )
    elif view == "Congestion heatmap":
        recent = data.loc[data.timestamp.ge(segment.timestamp.iloc[-96])].copy()
        st.altair_chart(
            alt.Chart(recent)
            .mark_rect()
            .encode(
                x="timestamp:O",
                y="road_id:N",
                color="congestion_level:N",
                tooltip=["road_id", "timestamp", "congestion_level"],
            ),
            width="stretch",
        )
    elif view == "Road comparison":
        comparison = data.groupby("road_id").agg(
            mean_volume=("traffic_volume", "mean"),
            mean_speed=("avg_speed", "mean"),
            mean_travel_minutes=("travel_time", "mean"),
            incident_rate_pct=("accident_count", lambda s: float(s.gt(0).mean() * 100)),
            observed_windows=("observed_window", "sum"),
        )
        st.dataframe(comparison.sort_values("incident_rate_pct", ascending=False), width="stretch")
        st.bar_chart(comparison.mean_travel_minutes)
    elif view == "Model performance":
        evaluation = service.evaluation(horizon)
        rows = [
            {"target": target, "model": name, **scores["test"]}
            for target, result in evaluation["targets"].items()
            for name, scores in result["candidates"].items()
        ]
        st.dataframe(pd.DataFrame(rows).drop(columns=["confusion_matrix"]), width="stretch")
        sequence_path = service.ARTIFACTS / f"h{horizon}" / "sequences/evaluation.json"
        if sequence_path.exists():
            sequences = json.loads(sequence_path.read_text())
            st.dataframe(
                pd.DataFrame(
                    {name: item["scores"]["test"] for name, item in sequences["models"].items()}
                ).T
            )
            for name, item in sequences["models"].items():
                st.write(name)
                st.line_chart(pd.DataFrame(item["training_curve"]).set_index("epoch"))
        else:
            st.warning("Recurrent benchmark not yet complete for this horizon.")
    elif view == "Feature importance":
        bundle = service.artifact(horizon, "traffic_volume")
        summary_importance = service.global_importance(horizon)
        if summary_importance["available"]:
            importance = pd.Series(
                {item["feature"]: item["importance"] for item in summary_importance["items"]}
            )
            st.bar_chart(importance)
            st.caption(
                f"{summary_importance['method']} for {bundle['champion']}; "
                "not a selected-forecast SHAP explanation."
            )
        else:
            st.info(f"{bundle['champion']} has no tree-based global feature importance.")
    elif view == "Forecast visualisation":
        predictions = pd.read_csv(service.ARTIFACTS / f"h{horizon}" / "test_predictions.csv")
        selected = predictions.loc[
            predictions.road_id.eq(road) & predictions.target.eq("traffic_volume")
        ]
        st.line_chart(selected.set_index("target_time")[["observed", "forecast"]].tail(96))
    elif view == "Weather vs traffic":
        st.dataframe(
            data.groupby("weather_condition").agg(
                mean_volume=("traffic_volume", "mean"),
                mean_speed=("avg_speed", "mean"),
                recorded_windows=("traffic_volume", "count"),
            )
        )
        st.caption("Descriptive associations across recorded weather; no causal inference.")
    elif view == "Upload and predict":
        st.info(
            "Uploads are processed in temporary local storage and deleted after this run. "
            "Provide the three CSVs with at least eight days of history. No model is retrained."
        )
        uploads = {name: st.file_uploader(name, type="csv", key=name) for name in FILES}
        if st.button("Validate uploaded data and predict"):
            if not all(uploads.values()):
                st.error("All three CSV files are required.")
            elif sum(upload.size for upload in uploads.values()) > 45_000_000:
                st.error("Combined upload limit is 45 MB.")
            else:
                with tempfile.TemporaryDirectory(prefix="flowcast-upload-") as directory:
                    for name, upload in uploads.items():
                        (Path(directory) / name).write_bytes(upload.getvalue())
                    cleaned, quality, rejected = prepare(Path(directory))
                    prediction = service.forecast_uploaded(cleaned, road, horizon)
                    st.write(prediction["identity"])
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "target": name,
                                    "forecast": str(value["forecast"]),
                                    "units": value["units"],
                                }
                                for name, value in prediction["targets"].items()
                            ]
                        )
                    )
                    st.write(f"Rejected-field/duplicate records: {len(rejected)}")
                    st.download_button(
                        "Download upload quality report",
                        json.dumps(quality, indent=2),
                        file_name="upload-quality.json",
                        mime="application/json",
                    )
    elif view == "Local training":
        st.info(
            "Training is an explicit local developer operation. Viewing this dashboard never "
            "starts training or modifies published models."
        )
        st.code(
            "python scripts/reproduce_northline.py --source /path/to/supplied-folder",
            language="bash",
        )
        status = jobs.status()
        st.write("Running" if status["running"] else "Idle")
        st.caption(
            "Set FLOWCAST_LOCAL_TRAINING_SOURCE to the allowed input directory before "
            "starting Streamlit to enable this control. Bind Streamlit to localhost."
        )
        if st.button(
            "Start local retraining", disabled=not status["configured"] or status["running"]
        ):
            jobs.start()
            st.success(
                "Training started. Logs: artifacts/northline/training.log. "
                "Restart API and Streamlit after success to reload artifacts."
            )
        if st.button("Refresh training status"):
            st.rerun()
        if status["exit_code"] is not None:
            st.write(f"Last exit code: {status['exit_code']}")
    else:
        st.json(summary["quality"])
        st.caption(
            "Original source files remain unchanged. Missing observations are retained as unknown."
        )
except FileNotFoundError:
    st.warning("This horizon's training is not complete. Run python -m ml.northline.train locally.")
except ValueError as error:
    st.error(str(error))
