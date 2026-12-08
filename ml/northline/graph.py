"""Spatio-temporal corridor graph adjacency and Graph WaveNet-style prototype.

Edges built from segment coordinates represent geographic proximity only;
upstream/downstream lane directionality requires verified DOT or OSM topology.
"""

from __future__ import annotations

import importlib
import importlib.util
import math
from typing import Any

import numpy as np
import pandas as pd


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    radius_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * radius_km * math.asin(min(1.0, math.sqrt(a)))


def build_proximity_adjacency(
    segments: pd.DataFrame,
    *,
    k_neighbors: int = 3,
    self_loops: bool = True,
) -> dict[str, Any]:
    """Build symmetric degree-normalized proximity adjacency over corridor segments."""
    required = {"road_id", "latitude", "longitude"}
    missing = required - set(segments.columns)
    if missing:
        raise ValueError(f"Segments table missing required columns: {sorted(missing)}")
    unique = (
        segments[["road_id", "latitude", "longitude"]]
        .drop_duplicates(subset=["road_id"])
        .sort_values("road_id")
        .reset_index(drop=True)
    )
    n = len(unique)
    if n == 0:
        raise ValueError("Cannot build adjacency graph from zero segments")
    road_ids = unique["road_id"].astype(str).tolist()
    lats = unique["latitude"].to_numpy(dtype=float)
    lons = unique["longitude"].to_numpy(dtype=float)

    distances = np.zeros((n, n), dtype=float)
    raw_adj = np.zeros((n, n), dtype=float)
    k = min(max(1, k_neighbors), max(1, n - 1))
    for i in range(n):
        for j in range(i + 1, n):
            dist = haversine_km(lats[i], lons[i], lats[j], lons[j])
            distances[i, j] = distances[j, i] = dist
    for i in range(n):
        neighbors = np.argsort([distances[i, j] if i != j else float("inf") for j in range(n)])[:k]
        for j in neighbors:
            if i != j:
                weight = math.exp(-distances[i, j])
                raw_adj[i, j] = max(raw_adj[i, j], weight)
                raw_adj[j, i] = max(raw_adj[j, i], weight)
    if self_loops:
        np.fill_diagonal(raw_adj, 1.0)

    degree = raw_adj.sum(axis=1)
    inv_sqrt = np.where(degree > 0, 1.0 / np.sqrt(np.maximum(degree, 1e-12)), 0.0)
    normalized = raw_adj * inv_sqrt[:, None] * inv_sqrt[None, :]
    return {
        "road_ids": road_ids,
        "adjacency": normalized.astype(np.float32),
        "distances_km": distances.astype(np.float32),
        "topology_status": "geographic_proximity_only",
    }


def build_st_graph_net(
    num_nodes: int,
    in_features: int,
    *,
    hidden_size: int = 32,
    kernel_size: int = 3,
    static_adjacency: np.ndarray | None = None,
) -> Any:
    """Instantiate a Graph WaveNet-style spatio-temporal convolutional network."""
    if importlib.util.find_spec("torch") is None:
        raise RuntimeError("PyTorch is required for SpatioTemporalGraphNet")
    if importlib.util.find_spec("xgboost") is not None:
        # Preserve macOS ARM64 OpenMP load order cleanly when XGBoost is present.
        importlib.import_module("xgboost")
    torch = importlib.import_module("torch")
    nn = torch.nn

    class _SpatioTemporalGraphNet(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.pad = kernel_size - 1
            self.input_proj = nn.Linear(in_features, hidden_size)
            self.filter_conv = nn.Conv1d(hidden_size, hidden_size, kernel_size)
            self.gate_conv = nn.Conv1d(hidden_size, hidden_size, kernel_size)
            self.node_emb1 = nn.Parameter(torch.randn(num_nodes, 8) * 0.1)
            self.node_emb2 = nn.Parameter(torch.randn(8, num_nodes) * 0.1)
            self.graph_proj = nn.Linear(hidden_size * 2, hidden_size)
            self.head = nn.Linear(hidden_size, 1)
            adj = (
                np.eye(num_nodes, dtype=np.float32)
                if static_adjacency is None
                else np.asarray(static_adjacency, dtype=np.float32)
            )
            self.register_buffer("static_adj", torch.from_numpy(adj))

        def forward(self, x: Any) -> Any:
            # Expected shape: (batch, seq_len, num_nodes, in_features)
            batch, seq_len, nodes, _ = x.shape
            h = self.input_proj(x)
            flat = h.permute(0, 2, 3, 1).reshape(batch * nodes, -1, seq_len)
            padded = torch.nn.functional.pad(flat, (self.pad, 0))
            temporal = torch.tanh(self.filter_conv(padded)) * torch.sigmoid(self.gate_conv(padded))
            last_step = temporal[:, :, -1].reshape(batch, nodes, -1)

            adaptive_adj = torch.softmax(torch.relu(self.node_emb1 @ self.node_emb2), dim=1)
            static_prop = torch.einsum("nm,bmd->bnd", self.static_adj, last_step)
            adaptive_prop = torch.einsum("nm,bmd->bnd", adaptive_adj, last_step)
            combined = torch.relu(self.graph_proj(torch.cat([static_prop, adaptive_prop], dim=-1)))
            return torch.relu(self.head(combined + last_step).squeeze(-1))

    return _SpatioTemporalGraphNet()
