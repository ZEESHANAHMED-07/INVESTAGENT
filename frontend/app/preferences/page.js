"use client";

import { useEffect, useState } from "react";
import AuthGate from "@/components/AuthGate";
import { useAuth } from "@/components/AuthProvider";
import { getPreferences, updatePreferences } from "@/lib/api";
import { labelForPreference, labelForSource } from "@/lib/labels";

const REPORT_DETAILS = ["brief", "standard", "detailed"];
const DISCLAIMER_LEVELS = ["standard", "extended"];
const CURRENCIES = ["INR", "USD", "EUR", "GBP"];
const SOURCES = ["financials", "price_history", "technical_indicators", "documents", "news"];

function PreferencesWorkspace() {
  const { apiKey } = useAuth();
  const [prefs, setPrefs] = useState({
    report_detail: "standard",
    risk_disclaimer_level: "standard",
    default_currency: "INR",
    preferred_sources: [],
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [savedMsg, setSavedMsg] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    getPreferences(apiKey)
      .then((data) => {
        if (active) setPrefs(data);
      })
      .catch((err) => {
        if (active) setError(err.message || "Failed to load preferences.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey]);

  function toggleSource(src) {
    setPrefs((prev) => {
      const exists = prev.preferred_sources.includes(src);
      return {
        ...prev,
        preferred_sources: exists
          ? prev.preferred_sources.filter((s) => s !== src)
          : [...prev.preferred_sources, src],
      };
    });
  }

  async function handleSave(e) {
    e.preventDefault();
    setError("");
    setSavedMsg("");
    setSaving(true);
    try {
      const updated = await updatePreferences(apiKey, prefs);
      setPrefs(updated);
      setSavedMsg("Preferences saved.");
    } catch (err) {
      setError(err.message || "Failed to save preferences.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
        Loading preferences...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-50">Preferences</h1>
        <p className="mt-1 text-sm text-slate-400">
          Validated display and planning defaults saved to your account.
        </p>
      </div>

      <form onSubmit={handleSave} className="max-w-xl space-y-5 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <div>
          <label htmlFor="report-detail" className="block text-xs font-medium text-slate-300">
            Report Detail
          </label>
          <select
            id="report-detail"
            value={prefs.report_detail}
            onChange={(e) => setPrefs((p) => ({ ...p, report_detail: e.target.value }))}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
          >
            {REPORT_DETAILS.map((v) => (
              <option key={v} value={v}>
                {labelForPreference(v)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="risk-level" className="block text-xs font-medium text-slate-300">
            Risk Disclaimer Level
          </label>
          <select
            id="risk-level"
            value={prefs.risk_disclaimer_level}
            onChange={(e) => setPrefs((p) => ({ ...p, risk_disclaimer_level: e.target.value }))}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
          >
            {DISCLAIMER_LEVELS.map((v) => (
              <option key={v} value={v}>
                {labelForPreference(v)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="default-currency" className="block text-xs font-medium text-slate-300">
            Default Currency
          </label>
          <select
            id="default-currency"
            value={prefs.default_currency}
            onChange={(e) => setPrefs((p) => ({ ...p, default_currency: e.target.value }))}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
          >
            {CURRENCIES.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </div>

        <div>
          <span className="block text-xs font-medium text-slate-300">Preferred Sources</span>
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {SOURCES.map((src) => {
              const checked = prefs.preferred_sources.includes(src);
              return (
                <label
                  key={src}
                  className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-200"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleSource(src)}
                    className="accent-emerald-500"
                  />
                  <span>{labelForSource(src)}</span>
                </label>
              );
            })}
          </div>
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}
        {savedMsg && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
            {savedMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-emerald-500 px-5 py-2 text-sm font-medium text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          {saving ? "Saving..." : "Save Preferences"}
        </button>
      </form>
    </div>
  );
}

export default function PreferencesPage() {
  return (
    <AuthGate>
      <PreferencesWorkspace />
    </AuthGate>
  );
}
