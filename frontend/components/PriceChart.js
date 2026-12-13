"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { getPriceSeries } from "@/lib/api";

const RANGES = [
  { label: "1M", value: "1mo" },
  { label: "3M", value: "3mo" },
  { label: "6M", value: "6mo" },
];

export default function PriceChart({ ticker }) {
  const { apiKey } = useAuth();
  const [period, setPeriod] = useState("6mo");
  const [series, setSeries] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [hoverIdx, setHoverIdx] = useState(null);

  useEffect(() => {
    if (!ticker || !apiKey) return;
    let active = true;
    setLoading(true);
    setError("");
    setHoverIdx(null);
    getPriceSeries(apiKey, ticker, period)
      .then((data) => {
        if (active) setSeries(data);
      })
      .catch((err) => {
        if (active) setError(err.message || "Unable to load price chart.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey, ticker, period]);

  if (!ticker) return null;

  const points = series?.points || [];
  const width = 680;
  const height = 220;
  const padX = 12;
  const padY = 16;

  let minVal = Infinity;
  let maxVal = -Infinity;
  for (const p of points) {
    for (const v of [p.close, p.sma_20, p.sma_50]) {
      if (v !== null && v !== undefined) {
        if (v < minVal) minVal = v;
        if (v > maxVal) maxVal = v;
      }
    }
  }
  if (!Number.isFinite(minVal) || !Number.isFinite(maxVal)) {
    minVal = 0;
    maxVal = 1;
  }
  const span = maxVal - minVal || 1;
  const xFor = (i) =>
    points.length <= 1 ? width / 2 : padX + (i / (points.length - 1)) * (width - padX * 2);
  const yFor = (v) => padY + ((maxVal - v) / span) * (height - padY * 2);

  function buildPath(key) {
    let d = "";
    points.forEach((p, i) => {
      const val = p[key];
      if (val === null || val === undefined) return;
      d += `${d ? " L " : "M "}${xFor(i).toFixed(1)} ${yFor(val).toFixed(1)}`;
    });
    return d;
  }

  const activePoint = hoverIdx !== null && points[hoverIdx] ? points[hoverIdx] : null;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">
            Closing Price &amp; Moving Averages ({ticker})
          </h3>
          <p className="text-[11px] text-slate-500">Yahoo Finance data may be delayed.</p>
        </div>

        <div className="flex items-center gap-1.5">
          {RANGES.map((r) => (
            <button
              key={r.value}
              type="button"
              onClick={() => setPeriod(r.value)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                period === r.value
                  ? "bg-emerald-500 text-slate-950"
                  : "border border-slate-700 text-slate-300 hover:border-slate-500"
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="flex h-44 items-center justify-center text-xs text-slate-400">
          Loading price chart...
        </div>
      ) : error ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      ) : points.length === 0 ? (
        <div className="flex h-44 items-center justify-center text-xs text-slate-500">
          No price data available for this range.
        </div>
      ) : (
        <div className="space-y-2">
          <div className="relative overflow-hidden rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="h-48 w-full"
              onMouseLeave={() => setHoverIdx(null)}
            >
              <path d={buildPath("sma_50")} fill="none" stroke="#fbbf24" strokeWidth="1.5" strokeDasharray="4 3" />
              <path d={buildPath("sma_20")} fill="none" stroke="#38bdf8" strokeWidth="1.5" />
              <path d={buildPath("close")} fill="none" stroke="#34d399" strokeWidth="2" />

              {activePoint && (
                <line
                  x1={xFor(hoverIdx)}
                  y1={padY}
                  x2={xFor(hoverIdx)}
                  y2={height - padY}
                  stroke="#475569"
                  strokeDasharray="3 3"
                />
              )}

              {points.map((p, i) => (
                <rect
                  key={p.date}
                  x={xFor(i) - (width / Math.max(points.length, 1)) / 2}
                  y={0}
                  width={width / Math.max(points.length, 1)}
                  height={height}
                  fill="transparent"
                  onMouseEnter={() => setHoverIdx(i)}
                />
              ))}
            </svg>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <div className="flex flex-wrap items-center gap-4">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-400" /> Close
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-sky-400" /> SMA 20
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-amber-400" /> SMA 50
              </span>
            </div>

            {activePoint ? (
              <div className="font-mono text-[11px] text-slate-200">
                {activePoint.date} | Close: {activePoint.close.toFixed(2)}
                {activePoint.sma_20 !== null ? ` | SMA20: ${activePoint.sma_20.toFixed(2)}` : ""}
                {activePoint.sma_50 !== null ? ` | SMA50: ${activePoint.sma_50.toFixed(2)}` : ""}
              </div>
            ) : (
              <div className="font-mono text-[11px] text-slate-500">
                {points[0].date} to {points[points.length - 1].date}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
