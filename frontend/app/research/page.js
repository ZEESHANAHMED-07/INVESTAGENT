"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import AuthGate from "@/components/AuthGate";
import { useAuth } from "@/components/AuthProvider";
import PriceChart from "@/components/PriceChart";
import SafeReportRenderer from "@/components/SafeReportRenderer";
import { runResearch } from "@/lib/api";
import { labelForSource } from "@/lib/labels";

const EXAMPLES = [
  "Show the technical trend for Infosys",
  "Summarize revenue growth and operating margins from the uploaded report",
  "Compare Reliance price history with its technical indicators",
];

function classifyFinding(text) {
  if (!text) return { label: "NOT AVAILABLE", cls: "border-slate-700 bg-slate-800 text-slate-300" };
  if (text.startsWith("[TOOL DATA")) {
    return { label: "TOOL DATA", cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300" };
  }
  if (text.startsWith("[UNVERIFIED")) {
    return { label: "UNVERIFIED", cls: "border-amber-500/40 bg-amber-500/15 text-amber-300" };
  }
  return { label: "NOT AVAILABLE", cls: "border-rose-500/30 bg-rose-500/10 text-rose-300" };
}

function extractKeyNumbers(findings) {
  const tech = findings?.technical_indicators || "";
  const price = findings?.price_history || "";

  const closeMatch =
    tech.match(/Latest close:\s*([0-9]+(?:\.[0-9]+)?)/i) ||
    price.match(/last close\s+([0-9]+(?:\.[0-9]+)?)/i);
  const changeMatch = price.match(/\(([+-][0-9]+(?:\.[0-9]+)?%)\s+over the period\)/i);
  const rsiMatch = tech.match(/RSI\(14\):\s*([0-9]+(?:\.[0-9]+)?)/i);

  return {
    lastClose: closeMatch ? closeMatch[1] : null,
    periodChange: changeMatch ? changeMatch[1] : null,
    rsi: rsiMatch ? rsiMatch[1] : null,
  };
}

function ResearchWorkspace() {
  const { apiKey } = useAuth();
  const searchParams = useSearchParams();
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [copied, setCopied] = useState(false);
  const [openFindings, setOpenFindings] = useState({});

  useEffect(() => {
    const initial = searchParams.get("q");
    if (initial) {
      setQuery(initial);
    }
  }, [searchParams]);

  async function handleSubmit(e) {
    e.preventDefault();
    const trimmed = query.trim();
    if (trimmed.length < 3) {
      setError("Please enter at least 3 characters.");
      return;
    }
    setError("");
    setLoading(true);
    setCopied(false);
    try {
      const data = await runResearch(apiKey, trimmed);
      setResult(data);
    } catch (err) {
      setError(err.message || "Research request failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCopy() {
    if (!result?.report) return;
    try {
      await navigator.clipboard.writeText(result.report);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Unable to copy to clipboard.");
    }
  }

  function handleDownload() {
    if (!result?.report) return;
    const blob = new Blob([result.report], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "investagent-report.md";
    a.click();
    URL.revokeObjectURL(url);
  }

  const findingsEntries = result?.findings ? Object.entries(result.findings) : [];
  const metrics = result?.findings ? extractKeyNumbers(result.findings) : {};
  const hasMetrics = Boolean(metrics.lastClose || metrics.periodChange || metrics.rsi);

  return (
    <div className="fade-in space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-50">Research</h1>
        <p className="mt-1 text-sm text-slate-400">
          Ask about an NSE stock, technical indicators, or your uploaded financial PDFs.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
        <div>
          <label htmlFor="research-query" className="block text-xs font-medium text-slate-300">
            Research Question (3–500 characters)
          </label>
          <textarea
            id="research-query"
            rows={3}
            maxLength={500}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. Show the technical trend for Infosys"
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">Examples:</span>
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => setQuery(ex)}
              className="rounded-full border border-slate-700 bg-slate-950 px-3 py-1 text-xs text-slate-300 transition hover:border-emerald-500/60 hover:text-emerald-300"
            >
              {ex}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-slate-500">{query.length}/500</span>
          <button
            type="submit"
            disabled={loading}
            className="rounded-lg bg-emerald-500 px-5 py-2 text-sm font-medium text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            {loading ? "Running..." : "Run Research"}
          </button>
        </div>
      </form>

      {loading && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-300">
          Running research...
        </div>
      )}

      {!loading && !result && (
        <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-500">
          Submit a research question above to generate a structured report with source labels.
        </div>
      )}

      {!loading && result && (
        <div className="space-y-6">
          {/* Plan metadata */}
          {result.plan && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-sm font-semibold text-slate-100">
                Plan: {result.plan.company}
                {result.plan.ticker ? (
                  <span className="ml-2 rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-emerald-400">
                    {result.plan.ticker}
                  </span>
                ) : null}
              </div>
              {Array.isArray(result.plan.tasks) && result.plan.tasks.length > 0 && (
                <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-400">
                  {result.plan.tasks.map((t, i) => (
                    <li key={i}>{t}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Price chart when ticker is available */}
          {result.plan?.ticker && <PriceChart ticker={result.plan.ticker} />}

          {/* Key numbers cards above the report */}
          {hasMetrics && (
            <div className="grid gap-3 sm:grid-cols-3">
              {metrics.lastClose && (
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Last Close</div>
                  <div className="mt-1 font-mono text-xl font-semibold text-slate-100">
                    {metrics.lastClose}
                  </div>
                </div>
              )}
              {metrics.periodChange && (
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Period Change (6M)</div>
                  <div
                    className={`mt-1 font-mono text-xl font-semibold ${
                      metrics.periodChange.startsWith("-") ? "text-rose-300" : "text-emerald-400"
                    }`}
                  >
                    {metrics.periodChange}
                  </div>
                </div>
              )}
              {metrics.rsi && (
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">RSI (14)</div>
                  <div className="mt-1 font-mono text-xl font-semibold text-slate-100">
                    {metrics.rsi}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Report */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <h2 className="text-base font-semibold text-slate-100">Research Report</h2>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={handleCopy}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-500"
                >
                  {copied ? "Copied!" : "Copy"}
                </button>
                <button
                  type="button"
                  onClick={handleDownload}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-500"
                >
                  Download .md
                </button>
              </div>
            </div>
            <SafeReportRenderer content={result.report} />
          </div>

          {/* Tagged Findings (collapsible with readable rows) */}
          {findingsEntries.length > 0 && (
            <div className="space-y-3">
              <h2 className="text-base font-semibold text-slate-100">Source Findings</h2>
              {findingsEntries.map(([source, text]) => {
                const badge = classifyFinding(text);
                const isOpen = Boolean(openFindings[source]);
                const rows = (text || "")
                  .replace(/^\[[^\]]+\]\s*/, "")
                  .split(/\.\s+|\n+/)
                  .map((r) => r.trim())
                  .filter(Boolean);
                return (
                  <div key={source} className="rounded-xl border border-slate-800 bg-slate-900/70">
                    <button
                      type="button"
                      onClick={() =>
                        setOpenFindings((prev) => ({ ...prev, [source]: !prev[source] }))
                      }
                      className="flex w-full items-center justify-between gap-2 p-4 text-left"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold text-slate-200">
                          {labelForSource(source)}
                        </span>
                        <span className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${badge.cls}`}>
                          {badge.label}
                        </span>
                      </div>
                      <span className="text-xs text-emerald-400">
                        {isOpen ? "Hide" : "Show"}
                      </span>
                    </button>
                    {isOpen && (
                      <ul className="divide-y divide-slate-800/80 border-t border-slate-800 px-4 py-2 text-xs text-slate-300">
                        {rows.map((row, idx) => (
                          <li key={idx} className="py-2 leading-relaxed">
                            {row}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function ResearchPage() {
  return (
    <AuthGate>
      <Suspense fallback={<div className="text-sm text-slate-400">Loading workspace...</div>}>
        <ResearchWorkspace />
      </Suspense>
    </AuthGate>
  );
}
