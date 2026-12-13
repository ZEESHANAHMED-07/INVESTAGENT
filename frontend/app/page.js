"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AuthGate from "@/components/AuthGate";
import { useAuth } from "@/components/AuthProvider";
import { getHealth } from "@/lib/api";

const EXAMPLES = [
  "Show the technical trend for Infosys",
  "Summarize revenue growth from the uploaded report",
  "Compare Reliance price history with its technical indicators",
];

const FLOW_STEPS = ["Question", "Planner", "Supervisor", "Workers", "Report"];

const WORKERS = [
  {
    name: "Price History",
    badge: "TOOL DATA",
    badgeCls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
    desc: "Daily stock prices and trading volume from Yahoo Finance.",
  },
  {
    name: "Technical Indicators",
    badge: "TOOL DATA",
    badgeCls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
    desc: "Moving averages, RSI, MACD, and Bollinger Bands from past prices.",
  },
  {
    name: "Uploaded Documents",
    badge: "TOOL DATA",
    badgeCls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
    desc: "Searches your uploaded PDFs and cites exact page numbers.",
  },
  {
    name: "Financials & News",
    badge: "UNVERIFIED",
    badgeCls: "border-amber-500/40 bg-amber-500/15 text-amber-300",
    desc: "General background context when no live feed is connected.",
  },
];

export default function HomePage() {
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const [healthStatus, setHealthStatus] = useState("checking");
  const [question, setQuestion] = useState("");

  useEffect(() => {
    let active = true;
    getHealth()
      .then((res) => {
        if (active) setHealthStatus(res?.status === "ok" ? "online" : "degraded");
      })
      .catch(() => {
        if (active) setHealthStatus("offline");
      });
    return () => {
      active = false;
    };
  }, []);

  function handleHeroSubmit(e) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      router.push("/research");
      return;
    }
    router.push(`/research?q=${encodeURIComponent(trimmed)}`);
  }

  return (
    <div className="fade-in space-y-8">
      {/* Hero */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 md:p-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs font-medium uppercase tracking-wider text-emerald-400">
            Educational Research Workspace
          </span>
          <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-950 px-3 py-1 text-xs text-slate-300">
            <span
              className={`h-2 w-2 rounded-full ${
                healthStatus === "online"
                  ? "bg-emerald-400"
                  : healthStatus === "checking"
                  ? "bg-slate-400"
                  : "bg-rose-400"
              }`}
            />
            API: {healthStatus}
          </div>
        </div>

        <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-50 md:text-3xl">
          Research NSE stocks and company reports in plain English
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
          Get structured notes backed by historical market data and page-cited PDF excerpts, with every
          source clearly labeled.
        </p>

        <form onSubmit={handleHeroSubmit} className="mt-5 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={500}
            placeholder="Ask about a company, price trend, or your uploaded PDF..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-lg bg-emerald-500 px-5 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-emerald-400 motion-safe:active:scale-[0.99]"
          >
            Open in Research
          </button>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">Try:</span>
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => setQuestion(ex)}
              className="rounded-full border border-slate-700 bg-slate-950 px-3 py-1 text-xs text-slate-300 transition hover:border-emerald-500/60 hover:text-emerald-300"
            >
              {ex}
            </button>
          ))}
        </div>

        <p className="mt-4 text-xs text-slate-500">
          For educational research only — not financial advice, price targets, or trading recommendations.
        </p>
      </section>

      {/* Flow diagram + short worker cards */}
      <section className="space-y-4">
        <h2 className="text-base font-semibold text-slate-100">How It Works</h2>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <div className="flex flex-col items-stretch gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
            {FLOW_STEPS.map((step, idx) => (
              <div key={step} className="flex items-center gap-2 sm:flex-1 sm:justify-center">
                <div className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-center text-xs font-medium text-slate-200 transition hover:border-emerald-500/50 sm:w-auto sm:min-w-[96px]">
                  {step}
                </div>
                {idx < FLOW_STEPS.length - 1 && (
                  <span className="hidden text-sm text-emerald-400 sm:inline" aria-hidden="true">
                    →
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {WORKERS.map((worker) => (
            <div
              key={worker.name}
              className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 transition hover:border-slate-700 motion-safe:hover:-translate-y-0.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-100">{worker.name}</h3>
                <span className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${worker.badgeCls}`}>
                  {worker.badge}
                </span>
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{worker.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Sign in or quick actions */}
      <section>
        {isAuthenticated ? (
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Session active</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Upload PDFs, customize report defaults, or review past runs.
              </p>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <Link
                href="/documents"
                className="rounded-lg border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-500"
              >
                Documents
              </Link>
              <Link
                href="/history"
                className="rounded-lg border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-500"
              >
                History
              </Link>
              <Link
                href="/preferences"
                className="rounded-lg border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-500"
              >
                Preferences
              </Link>
            </div>
          </div>
        ) : (
          <AuthGate />
        )}
      </section>
    </div>
  );
}
