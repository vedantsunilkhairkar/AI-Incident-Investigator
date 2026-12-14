"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { getAuditLogs, AuditLogFilterOptions } from "../../services/api";

interface AuditLogItem {
  id: number;
  user_id: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  metadata: any;
  ip_address: string | null;
  company_id: string | null;
  timestamp: string | null;
}

const ACTION_ICONS: Record<string, string> = {
  file_uploaded: "📁",
  file_rejected: "🚫",
  incident_created_from_upload: "⚡",
  incident_created: "📝",
  investigation_started: "🔍",
  investigation_completed: "✅",
  incident_status_changed: "🔄",
  login_success: "🔑",
  login_failed: "❌",
  login_google_success: "🌐",
};

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [limit] = useState<number>(15);
  const [actionFilter, setActionFilter] = useState<string>("");
  const [userFilter, setUserFilter] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>("");

  const fetchLogs = async (p = 1) => {
    setLoading(true);
    setError("");
    try {
      const opts: AuditLogFilterOptions = {
        page: p,
        limit,
        action: actionFilter || undefined,
        user_id: userFilter || undefined,
      };
      const res = await getAuditLogs(opts);
      setLogs(res.items || []);
      setTotal(res.total || 0);
      setPage(res.page || 1);
    } catch (err: any) {
      setError(err?.message || "Failed to load audit logs");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const token = localStorage.getItem("token") || localStorage.getItem("access_token");
    if (!token) {
      window.location.href = "/login";
      return;
    }
    fetchLogs(1);
  }, [actionFilter]);

  const handleFilterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchLogs(1);
  };

  const totalPages = Math.ceil(total / limit) || 1;

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return "N/A";
    try {
      const d = new Date(dateStr);
      return d.toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    } catch {
      return dateStr;
    }
  };

  return (
    <div className="min-h-screen bg-[#060a12] text-slate-100 antialiased selection:bg-cyan-500 selection:text-black">
      {/* HEADER */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#060a12]/90 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex h-10 w-10 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-400 hover:border-slate-700 hover:text-white transition"
            >
              ←
            </Link>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-cyan-400">
                Security & Compliance
              </p>
              <h1 className="text-xl font-bold text-white">System Audit Logs</h1>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              href="/upload"
              className="flex items-center gap-1.5 rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/20 transition"
            >
              <span>📁</span>
              <span>Upload Logs</span>
            </Link>
            <Link
              href="/history"
              className="flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/80 px-3.5 py-2 text-xs font-semibold text-slate-300 hover:border-slate-700 hover:text-white transition"
            >
              <span>🕒</span>
              <span>History</span>
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-6">
        {/* SUMMARY / FILTER BAR */}
        <div className="rounded-3xl border border-slate-800/80 bg-[#0a101d] p-6 shadow-xl">
          <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-bold text-white">Immutable Event History</h2>
              <p className="text-xs text-slate-400 mt-1">
                Showing {logs.length} of {total} recorded security and operational actions.
              </p>
            </div>

            {/* Filter Form */}
            <form onSubmit={handleFilterSubmit} className="flex flex-wrap items-center gap-3 w-full md:w-auto">
              <select
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
                className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs text-white outline-none focus:border-cyan-400"
              >
                <option value="">All Actions</option>
                <option value="file_uploaded">File Uploaded</option>
                <option value="file_rejected">File Rejected</option>
                <option value="incident_created_from_upload">Created From Upload</option>
                <option value="investigation_started">Investigation Started</option>
                <option value="investigation_completed">Investigation Completed</option>
                <option value="incident_created">Manual Incident Created</option>
                <option value="incident_status_changed">Status Changed</option>
                <option value="login_success">Login Success</option>
                <option value="login_failed">Login Failed</option>
              </select>

              <input
                type="text"
                placeholder="Filter by user..."
                value={userFilter}
                onChange={(e) => setUserFilter(e.target.value)}
                className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs text-white placeholder-slate-500 outline-none focus:border-cyan-400"
              />

              <button
                type="submit"
                className="rounded-xl bg-slate-800 hover:bg-slate-700 px-4 py-2 text-xs font-semibold text-slate-200 transition"
              >
                Filter
              </button>
            </form>
          </div>
        </div>

        {/* ERROR STATE */}
        {error && (
          <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-xs text-red-300">
            {error}
          </div>
        )}

        {/* AUDIT TABLE */}
        <div className="overflow-hidden rounded-3xl border border-slate-800/90 bg-[#0a101d] shadow-2xl">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-[#080d18] text-[10px] font-bold uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-6 py-4">ID</th>
                  <th className="px-6 py-4">Action</th>
                  <th className="px-6 py-4">User</th>
                  <th className="px-6 py-4">Entity</th>
                  <th className="px-6 py-4">Metadata</th>
                  <th className="px-6 py-4">IP Address</th>
                  <th className="px-6 py-4">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {loading ? (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-slate-500">
                      <div className="flex items-center justify-center gap-2">
                        <div className="h-4 w-4 animate-spin rounded-full border-2 border-slate-700 border-t-cyan-400" />
                        <span>Loading audit records...</span>
                      </div>
                    </td>
                  </tr>
                ) : logs.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-slate-500">
                      No audit events found matching query.
                    </td>
                  </tr>
                ) : (
                  logs.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-900/40 transition">
                      <td className="px-6 py-3.5 text-slate-500 font-medium">#{item.id}</td>
                      <td className="px-6 py-3.5">
                        <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-slate-200">
                          <span>{ACTION_ICONS[item.action] || "⚡"}</span>
                          <span>{item.action.replace(/_/g, " ")}</span>
                        </span>
                      </td>
                      <td className="px-6 py-3.5 text-slate-300 font-sans">
                        {item.user_id ? (
                          <span className="text-cyan-300 font-medium">{item.user_id}</span>
                        ) : (
                          <span className="text-slate-600">Anonymous / System</span>
                        )}
                      </td>
                      <td className="px-6 py-3.5 text-slate-400">
                        {item.entity_type ? (
                          <span>
                            {item.entity_type} {item.entity_id ? `(#${item.entity_id})` : ""}
                          </span>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                      <td className="px-6 py-3.5 max-w-xs truncate text-[11px] text-slate-400 font-mono">
                        {item.metadata ? (
                          <span title={JSON.stringify(item.metadata, null, 2)}>
                            {JSON.stringify(item.metadata)}
                          </span>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                      <td className="px-6 py-3.5 text-slate-400">{item.ip_address || "127.0.0.1"}</td>
                      <td className="px-6 py-3.5 text-slate-400 font-sans">{formatDate(item.timestamp)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* PAGINATION */}
          <div className="flex items-center justify-between border-t border-slate-800 px-6 py-4 text-xs text-slate-400 bg-[#080d18]">
            <p>
              Page <span className="font-bold text-white">{page}</span> of{" "}
              <span className="font-bold text-white">{totalPages}</span>
            </p>

            <div className="flex items-center gap-2">
              <button
                disabled={page <= 1 || loading}
                onClick={() => fetchLogs(page - 1)}
                className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:bg-slate-800 disabled:opacity-40 transition"
              >
                Previous
              </button>
              <button
                disabled={page >= totalPages || loading}
                onClick={() => fetchLogs(page + 1)}
                className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:bg-slate-800 disabled:opacity-40 transition"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
