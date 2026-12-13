"use client";

import { useState } from "react";
import Image from "next/image";
import { useAuth } from "@/components/AuthProvider";

export default function AuthGate({ children }) {
  const { ready, isAuthenticated, login } = useAuth();
  const [inputKey, setInputKey] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!ready) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-400">
        Checking session...
      </div>
    );
  }

  if (isAuthenticated) {
    return children;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await login(inputKey);
      setInputKey("");
    } catch (err) {
      setError(err.message || "Invalid API key.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md rounded-xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg">
      <div className="flex items-center gap-2.5">
        <Image src="/logo.png" alt="InvestAgent logo" width={32} height={32} className="rounded-md" />
        <h2 className="text-lg font-semibold text-slate-100">Sign in with your API Key</h2>
      </div>
      <p className="mt-1 text-sm text-slate-400">
        Your <code className="rounded bg-slate-800 px-1 py-0.5 text-emerald-400">X-API-Key</code> is stored only in{" "}
        <code className="rounded bg-slate-800 px-1 py-0.5 text-slate-300">sessionStorage</code> for this browser tab.
      </p>

      <form onSubmit={handleSubmit} className="mt-4 space-y-3">
        <div>
          <label htmlFor="api-key-input" className="block text-xs font-medium text-slate-300">
            InvestAgent API Key
          </label>
          <input
            id="api-key-input"
            type="password"
            value={inputKey}
            onChange={(e) => setInputKey(e.target.value)}
            placeholder="ia_..."
            autoComplete="off"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
          />
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg bg-emerald-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          {submitting ? "Verifying key..." : "Connect"}
        </button>
      </form>
    </div>
  );
}
