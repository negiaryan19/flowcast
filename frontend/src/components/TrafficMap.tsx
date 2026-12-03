import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import mapWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { Forecast, HistoryPoint } from "../types";
import { Icon } from "./Icons";
import { number, sourceTime } from "../lib/format";
maplibregl.setWorkerUrl(mapWorkerUrl);

type Props = {
  forecast: Forecast;
  point?: HistoryPoint;
  default3D: boolean;
  reducedMotion: boolean;
  onSelect: () => void;
};

const CORRIDOR_PATH: [number, number][] = [
  [-93.072, 44.9532],
  [-93.081, 44.9536],
  [-93.09, 44.9537],
  [-93.099, 44.9539],
  [-93.109, 44.9543],
];

function interpolatePath(t: number): [number, number] {
  const scaled = Math.max(0, Math.min(0.9999, t)) * (CORRIDOR_PATH.length - 1);
  const idx = Math.floor(scaled);
  const frac = scaled - idx;
  const [x1, y1] = CORRIDOR_PATH[idx];
  const [x2, y2] = CORRIDOR_PATH[idx + 1];
  return [x1 + (x2 - x1) * frac, y1 + (y2 - y1) * frac];
}

function volumeTint(volume: number): string {
  if (volume >= 5000) return "#f59e0b";
  if (volume >= 3000) return "#a5c644";
  return "#56d4c8";
}

export function TrafficMap({
  forecast,
  point,
  default3D,
  reducedMotion,
  onSelect,
}: Props) {
  const shellRef = useRef<HTMLDivElement>(null),
    container = useRef<HTMLDivElement>(null),
    mapRef = useRef<maplibregl.Map | null>(null),
    onSelectRef = useRef(onSelect),
    volumeRef = useRef(point?.predicted ?? forecast.predicted_volume);
  const [threeD, setThreeD] = useState(default3D),
    [buildings, setBuildings] = useState(true),
    [showFlow, setShowFlow] = useState(true),
    [fullscreen, setFullscreen] = useState(false),
    [error, setError] = useState(""),
    [ready, setReady] = useState(false);

  onSelectRef.current = onSelect;
  volumeRef.current = point?.predicted ?? forecast.predicted_volume;

  useEffect(() => {
    const onFsChange = () =>
      setFullscreen(document.fullscreenElement === shellRef.current);
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  useEffect(() => {
    if (!container.current) return;
    setReady(false);
    setError("");
    setThreeD(default3D);
    let map: maplibregl.Map;
    let disposed = false;
    try {
      map = new maplibregl.Map({
        container: container.current,
        style: "https://tiles.openfreemap.org/styles/dark",
        center: [forecast.location.longitude, forecast.location.latitude],
        zoom: 14.4,
        pitch: default3D ? 55 : 0,
        bearing: -22,
        canvasContextAttributes: { antialias: true },
        attributionControl: false,
      });
    } catch {
      setError(
        "3D rendering is unavailable on this device. Your forecast and history remain available below.",
      );
      return;
    }
    mapRef.current = map;
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(container.current);
    map.addControl(
      new maplibregl.AttributionControl({ compact: true }),
      "bottom-right",
    );
    const marker = document.createElement("button");
    marker.className = "sensor-marker";
    marker.type = "button";
    marker.setAttribute("aria-label", "Select I-94 forecast location");
    const inner = document.createElement("span");
    marker.append(inner);
    marker.addEventListener("click", () => onSelectRef.current());
    new maplibregl.Marker({ element: marker })
      .setLngLat([forecast.location.longitude, forecast.location.latitude])
      .addTo(map);
    const timeout = setTimeout(() => {
      if (!disposed && !map.isStyleLoaded())
        setError(
          "Map tiles are taking longer than expected. Check your connection; the forecast is still available.",
        );
    }, 15000);
    map.on("load", () => {
      if (disposed) return;
      clearTimeout(timeout);
      setReady(true);
      setError("");
      // Road colors are geographic styling, not measured congestion levels.
      const roadColors: Record<string, string> = {
        highway_minor: "#465347",
        highway_major_inner: "#738166",
        highway_major_subtle: "#738166",
        highway_motorway_inner: "#b8ce83",
        highway_motorway_subtle: "#b8ce83",
      };
      for (const [id, color] of Object.entries(roadColors)) {
        if (map.getLayer(id)) map.setPaintProperty(id, "line-color", color);
      }
      if (map.getLayer("background"))
        map.setPaintProperty("background", "background-color", "#17231e");
      if (map.getLayer("water"))
        map.setPaintProperty("water", "fill-color", "#122d2c");
      if (map.getLayer("landcover_wood"))
        map.setPaintProperty("landcover_wood", "fill-pattern", undefined);
      const label = map
        .getStyle()
        .layers.find(
          (l) => l.type === "symbol" && "text-field" in (l.layout ?? {}),
        );

      map.addSource("flowcast-corridor", {
        type: "geojson",
        data: {
          type: "Feature",
          properties: {},
          geometry: { type: "LineString", coordinates: CORRIDOR_PATH },
        },
      });
      map.addLayer(
        {
          id: "flowcast-corridor-line",
          type: "line",
          source: "flowcast-corridor",
          paint: {
            "line-color": volumeTint(volumeRef.current),
            "line-width": 5,
            "line-opacity": 0.78,
          },
        },
        label?.id,
      );
      map.addSource("flowcast-sim-vehicles", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "flowcast-sim-vehicles-layer",
        type: "circle",
        source: "flowcast-sim-vehicles",
        paint: {
          "circle-radius": 4.5,
          "circle-color": "#ecfccb",
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "#1a281d",
        },
      });

      if (!map.getSource("flowcast-buildings"))
        map.addSource("flowcast-buildings", {
          type: "vector",
          url: "https://tiles.openfreemap.org/planet",
        });
      map.addLayer(
        {
          id: "flowcast-3d",
          source: "flowcast-buildings",
          "source-layer": "building",
          type: "fill-extrusion",
          minzoom: 13,
          layout: { visibility: buildings ? "visible" : "none" },
          filter: ["!=", ["get", "hide_3d"], true],
          paint: {
            "fill-extrusion-color": [
              "interpolate",
              ["linear"],
              ["coalesce", ["get", "render_height"], 0],
              0,
              "#374339",
              200,
              "#6d8061",
            ],
            "fill-extrusion-height": ["coalesce", ["get", "render_height"], 8],
            "fill-extrusion-base": [
              "coalesce",
              ["get", "render_min_height"],
              0,
            ],
            "fill-extrusion-opacity": 0.86,
          },
        },
        label?.id,
      );
    });
    map.on("error", () => {
      if (!disposed && !map.isStyleLoaded())
        setError(
          "The basemap could not load. Check your connection or continue with forecast history.",
        );
    });
    return () => {
      disposed = true;
      clearTimeout(timeout);
      observer.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, [forecast.location.latitude, forecast.location.longitude, default3D]);

  useEffect(() => {
    const map = mapRef.current;
    if (map && ready && map.getLayer("flowcast-3d"))
      map.setLayoutProperty(
        "flowcast-3d",
        "visibility",
        buildings ? "visible" : "none",
      );
  }, [buildings, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    if (map.getLayer("flowcast-corridor-line")) {
      map.setPaintProperty(
        "flowcast-corridor-line",
        "line-color",
        volumeTint(volumeRef.current),
      );
      map.setLayoutProperty(
        "flowcast-corridor-line",
        "visibility",
        showFlow ? "visible" : "none",
      );
    }
    if (map.getLayer("flowcast-sim-vehicles-layer")) {
      map.setLayoutProperty(
        "flowcast-sim-vehicles-layer",
        "visibility",
        showFlow && !reducedMotion ? "visible" : "none",
      );
    }
    if (!showFlow || reducedMotion) return;

    let rafId = 0;
    const count = Math.max(
      4,
      Math.min(18, Math.round(volumeRef.current / 400)),
    );
    const render = (now: number) => {
      const src = map.getSource("flowcast-sim-vehicles") as
        maplibregl.GeoJSONSource | undefined;
      if (src) {
        const phase = (now / 9000) % 1;
        src.setData({
          type: "FeatureCollection",
          features: Array.from({ length: count }, (_, idx) => ({
            type: "Feature",
            properties: {},
            geometry: {
              type: "Point",
              coordinates: interpolatePath((phase + idx / count) % 1),
            },
          })),
        });
      }
      rafId = requestAnimationFrame(render);
    };
    rafId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(rafId);
  }, [
    ready,
    showFlow,
    reducedMotion,
    point?.predicted,
    forecast.predicted_volume,
  ]);

  function setCamera(is3D: boolean) {
    setThreeD(is3D);
    mapRef.current?.easeTo({
      pitch: is3D ? 55 : 0,
      bearing: is3D ? -22 : 0,
      duration: reducedMotion ? 0 : 700,
    });
  }

  function recenter() {
    mapRef.current?.easeTo({
      center: [forecast.location.longitude, forecast.location.latitude],
      zoom: 14.4,
      pitch: threeD ? 55 : 0,
      bearing: threeD ? -22 : 0,
      duration: reducedMotion ? 0 : 700,
    });
  }

  async function toggleFullscreen() {
    if (!shellRef.current) return;
    try {
      if (document.fullscreenElement === shellRef.current) {
        await document.exitFullscreen();
      } else {
        if (!shellRef.current.requestFullscreen)
          throw new Error("Unsupported fullscreen");
        await shellRef.current.requestFullscreen();
      }
    } catch {
      setError(
        "Fullscreen is unavailable in this browser. The embedded map remains usable.",
      );
    }
  }

  return (
    <div className="map-shell" ref={shellRef}>
      <div className="map-canvas" ref={container} />
      <div className="map-top">
        <span className="map-mode">
          <i /> HISTORICAL EXPLORER
        </span>
        <div className="map-view-switch">
          <button
            className={!threeD ? "selected" : ""}
            disabled={!ready}
            onClick={() => setCamera(false)}
          >
            2D
          </button>
          <button
            className={threeD ? "selected" : ""}
            disabled={!ready}
            onClick={() => setCamera(true)}
          >
            Isometric 3D
          </button>
        </div>
      </div>
      <div className="map-tools">
        <button
          title="Zoom in"
          aria-label="Zoom in"
          disabled={!ready}
          onClick={() =>
            mapRef.current?.zoomIn({ duration: reducedMotion ? 0 : 300 })
          }
        >
          <Icon name="plus" />
        </button>
        <button
          title="Zoom out"
          aria-label="Zoom out"
          disabled={!ready}
          onClick={() =>
            mapRef.current?.zoomOut({ duration: reducedMotion ? 0 : 300 })
          }
        >
          <Icon name="minus" />
        </button>
        <span />
        <button
          title="Recenter map"
          aria-label="Recenter map"
          disabled={!ready}
          onClick={recenter}
        >
          <Icon name="target" />
        </button>
        <button
          title="Toggle 3D buildings"
          aria-label="Toggle 3D buildings"
          aria-pressed={buildings}
          onClick={() => setBuildings(!buildings)}
        >
          <Icon name="layers" />
        </button>
        <button
          title="Toggle simulated corridor flow"
          aria-label="Toggle simulated corridor flow"
          aria-pressed={showFlow}
          onClick={() => setShowFlow(!showFlow)}
        >
          <Icon name="car" />
        </button>
        <button
          title={fullscreen ? "Exit fullscreen" : "Fullscreen map"}
          aria-label={fullscreen ? "Exit fullscreen" : "Fullscreen map"}
          onClick={toggleFullscreen}
        >
          <Icon name="expand" />
        </button>
      </div>
      {error && (
        <div className="map-error" role="status">
          <Icon name="map" />
          <p>{error}</p>
        </div>
      )}
      <button className="map-sensor-card" onClick={onSelect}>
        <span className="sensor-id">
          I-94 <i /> ATR 301
        </span>
        <strong>
          {number(point?.predicted ?? forecast.predicted_volume)}{" "}
          <small>veh/h</small>
        </strong>
        <span>Westbound · +{forecast.horizon_hours}h forecast</span>
        {point && (
          <small>{sourceTime(point.timestamp)} source local time</small>
        )}
      </button>
      <div className="map-bottom">
        <span>
          <span className="map-key" /> ATR 301 sensor · Simulated corridor
          vehicles represent volume, not live GPS tracking
        </span>
        <span>Approximate display anchor</span>
      </div>
    </div>
  );
}
