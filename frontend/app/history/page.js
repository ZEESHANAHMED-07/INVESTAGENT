"use client";

import { useCallback, useEffect, useState } from "react";
import AuthGate from "@/components/AuthGate";
import { useAuth } from "@/components/AuthProvider";
import { deleteHistory, listHistory } from "@/lib/api";
import { labelForSource } from "@/lib/labels";

const PAGE_SIZE = 10;

function HistoryWorkspace() {
  const { apiKey } = useAuth();
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [expandedId, setExpandedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchPage = useCallback(
    async (pageOffset) => {
      setLoading(true);
      setError("");
      try {
        const res = await listHistory(apiKey, { limit: PAGE_SIZE, offset: pageOffset });
        setItems(res.items || []);
        setTotal(res.total || 0);
      } catch (err) {
        setError(err.message || "Failed to load research history.");
      } finally {
        setLoading(false);
      }
    },
    [apiKey]
  );

  useEffect(() => {
    fetchPage(offset);
  }, [fetchPage, offset]);

  async function handleDelete(id) {
    setError("");
    try {
      await deleteHistory(apiKey, id);
      if (expandedId === id) setExpandedId(null);
      await fetchPage(offset);
    } catch (err) {
      setError(err.message || "Failed to delete history entry.");
    }
  }

  return (
    <div className="fade-in space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Research History</h1>
          <p className="mt-1 text-sm text-slate-400">
            Past research summaries for your account (newest first).
          </p>
        </div>
        <span className="text-xs text-slate-400">Total: {total}</span>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
          Loading history...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-500">
          No research history yet. Run a query on the Research page to save one.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const expanded = expandedId === item.id;
            return (
              <div key={item.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setExpandedId(expanded ? null : item.id)}
                    className="flex-1 text-left"
                  >
                    <div className="text-sm font-semibold text-slate-100 hover:text-emerald-300">
                      {item.query}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                      <span>{item.company}</span>
                      {item.ticker && (
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-emerald-400">
                          {item.ticker}
                        </span>
                      )}
                      <span>• {new Date(item.created_at).toLocaleString()}</span>
                      <span className="text-emerald-400">{expanded ? "Hide details" : "Show details"}</span>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(item.id)}
                    className="rounded-md border border-rose-500/30 px-2.5 py-1 text-xs text-rose-300 transition hover:bg-rose-500/15"
                  >
                    Delete
                  </button>
                </div>

                {expanded && (
                  <div className="space-y-2 border-t border-slate-800 pt-3">
                    {item.report_summary && (
                      <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-300">
                        {item.report_summary}
                      </p>
                    )}

                    {Array.isArray(item.sources_used) && item.sources_used.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <span className="text-[11px] text-slate-500">Sources:</span>
                        {item.sources_used.map((src) => (
                          <span
                            key={src}
                            className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300"
                          >
                            {labelForSource(src)}
                          </span>
                        ))}
                      </div>
                    )}

                    {Array.isArray(item.document_ids) && item.document_ids.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[11px] text-slate-500">Documents referenced:</span>
                        {item.document_ids.map((docId) => (
                          <span
                            key={docId}
                            className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-400"
                          >
                            {docId}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          <div className="flex items-center justify-between pt-2">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 disabled:opacity-40"
            >
              Previous
            </button>
            <span className="text-xs text-slate-400">
              Showing {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
            </span>
            <button
              type="button"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset((o) => o + PAGE_SIZE)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function HistoryPage() {
  return (
    <AuthGate>
      <HistoryWorkspace />
    </AuthGate>
  );
}
