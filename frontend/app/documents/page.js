"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import AuthGate from "@/components/AuthGate";
import { useAuth } from "@/components/AuthProvider";
import { deleteDocument, listDocuments, searchDocuments, uploadDocument } from "@/lib/api";

function DocumentsWorkspace() {
  const { apiKey } = useAuth();
  const fileInputRef = useRef(null);

  const [docs, setDocs] = useState([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [docError, setDocError] = useState("");
  const [uploadSuccess, setUploadSuccess] = useState("");

  const [searchQuery, setSearchQuery] = useState("");
  const [selectedDocId, setSelectedDocId] = useState("");
  const [topK, setTopK] = useState(5);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [searchResults, setSearchResults] = useState(null);

  const fetchDocs = useCallback(async () => {
    setLoadingDocs(true);
    setDocError("");
    try {
      const data = await listDocuments(apiKey);
      setDocs(data.documents || []);
    } catch (err) {
      setDocError(err.message || "Failed to load documents.");
    } finally {
      setLoadingDocs(false);
    }
  }, [apiKey]);

  useEffect(() => {
    fetchDocs();
  }, [fetchDocs]);

  async function handleFile(file) {
    if (!file) return;
    setDocError("");
    setUploadSuccess("");
    setUploading(true);
    try {
      const created = await uploadDocument(apiKey, file);
      setUploadSuccess(
        `Uploaded ${created.filename} (${created.page_count} pages, ${created.chunk_count} chunks).`
      );
      await fetchDocs();
    } catch (err) {
      setDocError(err.message || "Upload failed.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function handleDelete(docId) {
    setDocError("");
    try {
      await deleteDocument(apiKey, docId);
      setDocs((prev) => prev.filter((d) => d.id !== docId));
      if (selectedDocId === docId) setSelectedDocId("");
    } catch (err) {
      setDocError(err.message || "Delete failed.");
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) {
      setSearchError("Enter a search query.");
      return;
    }
    setSearchError("");
    setSearching(true);
    try {
      const res = await searchDocuments(apiKey, {
        query: q,
        document_id: selectedDocId || null,
        top_k: Number(topK),
      });
      setSearchResults(res.results || []);
    } catch (err) {
      setSearchError(err.message || "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-slate-50">Financial Documents</h1>
        <p className="mt-1 text-sm text-slate-400">
          Upload text-based financial PDFs for page-cited RAG search. Your documents are private to your API key.
        </p>
      </div>

      {/* Drag & drop upload */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          const file = e.dataTransfer.files?.[0];
          if (file) handleFile(file);
        }}
        className={`rounded-xl border-2 border-dashed p-6 text-center transition ${
          dragActive
            ? "border-emerald-400 bg-emerald-500/10"
            : "border-slate-700 bg-slate-900/50 hover:border-slate-600"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="hidden"
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
        <p className="text-sm font-medium text-slate-200">
          {uploading ? "Uploading and indexing PDF..." : "Drag & drop a PDF here, or browse"}
        </p>
        <p className="mt-1 text-xs text-slate-500">Valid PDFs only (text-extractable, within server size/page limits)</p>
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
          className="mt-4 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-medium text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          {uploading ? "Processing..." : "Select PDF"}
        </button>
      </div>

      {docError && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {docError}
        </div>
      )}
      {uploadSuccess && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
          {uploadSuccess}
        </div>
      )}

      {/* Uploaded documents list */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-100">Your Documents</h2>
          <button
            type="button"
            onClick={fetchDocs}
            className="text-xs text-emerald-400 hover:underline"
          >
            Refresh
          </button>
        </div>

        {loadingDocs ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
            Loading documents...
          </div>
        ) : docs.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-sm text-slate-500">
            No documents uploaded yet.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-slate-400">
                <tr>
                  <th className="px-4 py-3 font-medium">Filename</th>
                  <th className="px-4 py-3 font-medium">Pages</th>
                  <th className="px-4 py-3 font-medium">Chunks</th>
                  <th className="px-4 py-3 font-medium">Uploaded</th>
                  <th className="px-4 py-3 text-right font-medium">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-900">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-100">{doc.filename}</div>
                      <div className="font-mono text-[11px] text-slate-500">{doc.id}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-300">{doc.page_count}</td>
                    <td className="px-4 py-3 text-slate-300">{doc.chunk_count}</td>
                    <td className="px-4 py-3 text-slate-400">
                      {new Date(doc.uploaded_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleDelete(doc.id)}
                        className="rounded-md border border-rose-500/30 px-2.5 py-1 text-xs text-rose-300 transition hover:bg-rose-500/15"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Document Search */}
      <section className="space-y-3">
        <h2 className="text-base font-semibold text-slate-100">Search Documents</h2>
        <form onSubmit={handleSearch} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="grid gap-3 md:grid-cols-4">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search passages (e.g. revenue growth)"
              maxLength={500}
              className="md:col-span-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
            <select
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 focus:border-emerald-500 focus:outline-none"
            >
              <option value="">All my documents</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                type="number"
                min={1}
                max={10}
                value={topK}
                onChange={(e) => setTopK(e.target.value)}
                aria-label="Top K"
                className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-slate-200 focus:border-emerald-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={searching}
                className="flex-1 rounded-lg bg-emerald-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
              >
                {searching ? "..." : "Search"}
              </button>
            </div>
          </div>

          {searchError && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {searchError}
            </div>
          )}
        </form>

        {searchResults !== null && (
          searchResults.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-sm text-slate-500">
              No matching passages found above the similarity threshold.
            </div>
          ) : (
            <div className="space-y-3">
              {searchResults.map((hit, idx) => (
                <div key={`${hit.document_id}-${hit.chunk_index}-${idx}`} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-medium text-emerald-400">
                      {hit.filename} — Page {hit.page_number}
                    </span>
                    <span className="font-mono text-slate-400">score: {hit.score.toFixed(4)}</span>
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-slate-300">{hit.text}</p>
                </div>
              ))}
            </div>
          )
        )}
      </section>
    </div>
  );
}

export default function DocumentsPage() {
  return (
    <AuthGate>
      <DocumentsWorkspace />
    </AuthGate>
  );
}
