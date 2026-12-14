"use client";

import { useState, useRef, useEffect, DragEvent, ChangeEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { uploadLogFile } from "../../services/api";

const DEVOPS_TOOLS = [
  { id: "Kubernetes", label: "Kubernetes", icon: "☸️" },
  { id: "Docker", label: "Docker", icon: "🐳" },
  { id: "AWS / Cloud", label: "AWS / Cloud", icon: "☁️" },
  { id: "Terraform", label: "Terraform", icon: "🟣" },
  { id: "CI/CD", label: "CI/CD Pipelines", icon: "🚀" },
  { id: "NGINX", label: "NGINX / Ingress", icon: "🌐" },
  { id: "Database", label: "PostgreSQL / DB", icon: "🗄️" },
];

const ACCEPTED_EXTENSIONS = [".log", ".txt", ".json", ".csv"];
const MAX_FILE_SIZE_MB = 5;
const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024;

export default function UploadLogPage() {
  const router = useRouter();

  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState<boolean>(false);
  const [environment, setEnvironment] = useState<string>("Production");
  const [devopsTool, setDevopsTool] = useState<string>("Kubernetes");
  const [serviceOrCluster, setServiceOrCluster] = useState<string>("");

  const [uploading, setUploading] = useState<boolean>(false);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [uploadStage, setUploadStage] = useState<string>("");
  const [error, setError] = useState<string>("");
  const [uploadResult, setUploadResult] = useState<any>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const token = localStorage.getItem("token") || localStorage.getItem("access_token");
    if (!token) {
      router.replace("/login");
    }
  }, [router]);

  // Validate file client-side
  const validateFile = (selectedFile: File): string | null => {
    const ext = "." + selectedFile.name.split(".").pop()?.toLowerCase();
    if (!ACCEPTED_EXTENSIONS.includes(ext)) {
      return `Unsupported file format '${ext}'. Please upload .log, .txt, .json, or .csv files.`;
    }
    if (selectedFile.size > MAX_FILE_SIZE_BYTES) {
      return `File size (${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB) exceeds maximum allowed limit of ${MAX_FILE_SIZE_MB} MB.`;
    }
    if (selectedFile.size === 0) {
      return "Selected file is empty.";
    }
    return null;
  };

  const handleFileSelection = (selectedFile: File) => {
    setError("");
    const validationError = validateFile(selectedFile);
    if (validationError) {
      setError(validationError);
      setFile(null);
      return;
    }
    setFile(selectedFile);
  };

  const handleDrag = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setDragActive(true);
    } else if (e.type === "dragleave") {
      setDragActive(false);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileSelection(e.dataTransfer.files[0]);
    }
  };

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileSelection(e.target.files[0]);
    }
  };

  const handleUploadAndInvestigate = async () => {
    if (!file) {
      setError("Please select a log file to upload.");
      return;
    }

    setUploading(true);
    setError("");
    setUploadProgress(15);
    setUploadStage("Validating file & scanning for sensitive credentials...");

    try {
      const progressTimer = setInterval(() => {
        setUploadProgress((prev) => {
          if (prev < 40) return prev + 15;
          if (prev < 70) {
            setUploadStage("Parsing logs & extracting stack traces...");
            return prev + 10;
          }
          if (prev < 90) {
            setUploadStage("Executing Autonomous SRE AI Investigation...");
            return prev + 5;
          }
          return prev;
        });
      }, 700);

      const result = await uploadLogFile(file, {
        environment,
        devops_tool: devopsTool,
        service_or_cluster: serviceOrCluster || undefined,
      });

      clearInterval(progressTimer);
      setUploadProgress(100);
      setUploadStage("Investigation complete!");
      setUploadResult(result);
    } catch (err: any) {
      setError(err?.message || "Failed to upload and investigate log file.");
    } finally {
      setUploading(false);
    }
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  };

  const getRedactionCountTotal = (summary: Record<string, number> = {}) => {
    return Object.values(summary).reduce((acc, curr) => acc + curr, 0);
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
                Log Intelligence & AI Triage
              </p>
              <h1 className="text-xl font-bold text-white">Upload Log File</h1>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              href="/audit-logs"
              className="flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/80 px-3.5 py-2 text-xs font-semibold text-slate-300 hover:border-slate-700 hover:text-white transition"
            >
              <span>🛡️</span>
              <span>Audit Logs</span>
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

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6 lg:px-8 space-y-8">
        {/* HERO INTRO */}
        <div className="rounded-3xl border border-slate-800/80 bg-gradient-to-br from-slate-900/80 via-[#0a101d] to-[#080d18] p-6 sm:p-8">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
            <div>
              <span className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
                <span className="h-1.5 w-1.5 rounded-full bg-cyan-400 animate-pulse" />
                Zero-Leak Redaction Pipeline
              </span>
              <h2 className="mt-3 text-2xl font-bold text-white tracking-tight sm:text-3xl">
                Upload Raw Logs → Auto Redact → Instant Root Cause
              </h2>
              <p className="mt-2 text-sm text-slate-400 max-w-2xl leading-relaxed">
                Drop your application, container, or server logs here. Our edge sanitization layer strips
                passwords, tokens, database URIs, and cloud keys before dispatching the incident to Gemini
                for autonomous SRE investigation.
              </p>
            </div>
          </div>
        </div>

        {/* ERROR NOTIFICATION */}
        {error && (
          <div className="flex items-start gap-3 rounded-2xl border border-red-500/30 bg-red-500/10 p-4">
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-red-500/20 text-xs font-bold text-red-400">
              !
            </span>
            <div className="text-sm">
              <p className="font-semibold text-red-300">Upload Issue</p>
              <p className="text-red-400/90">{error}</p>
            </div>
          </div>
        )}

        {/* IF UPLOAD RESULT IS READY, SHOW RESULTS CARD */}
        {uploadResult ? (
          <div className="space-y-6">
            {/* Success Header */}
            <div className="rounded-3xl border border-emerald-500/30 bg-emerald-950/20 p-6 sm:p-8">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-500/20 text-2xl">
                    🎉
                  </div>
                  <div>
                    <h3 className="text-xl font-bold text-emerald-200">
                      Incident #{uploadResult.incident.id} Created & Resolved
                    </h3>
                    <p className="text-xs text-emerald-400/80">
                      Successfully parsed from file <span className="font-mono text-white">{uploadResult.incident.original_filename}</span>
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={() => router.push(`/incidents/${uploadResult.incident.id}`)}
                    className="rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 px-5 py-2.5 text-xs font-bold shadow-lg shadow-cyan-500/20 transition"
                  >
                    Open Incident Mission Control →
                  </button>
                  <button
                    onClick={() => {
                      setUploadResult(null);
                      setFile(null);
                    }}
                    className="rounded-xl border border-slate-700 bg-slate-800 hover:bg-slate-700 px-4 py-2.5 text-xs font-medium text-slate-300 transition"
                  >
                    Upload Another
                  </button>
                </div>
              </div>

              {/* Redaction Summary Pill Badges */}
              <div className="mt-6 border-t border-emerald-500/20 pt-4">
                <p className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                  🛡️ Sensitive Data Redaction Summary
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-3 py-1 text-xs font-semibold text-emerald-200">
                    Total Masked: {getRedactionCountTotal(uploadResult.redaction_summary)} secrets
                  </span>
                  {Object.entries(uploadResult.redaction_summary as Record<string, number>).map(([type, count]) => (
                    <span
                      key={type}
                      className="rounded-full border border-slate-700 bg-slate-900/80 px-2.5 py-1 text-xs text-slate-300"
                    >
                      {type.replace("_", " ")}: <span className="font-bold text-cyan-300">{count}</span>
                    </span>
                  ))}
                  {getRedactionCountTotal(uploadResult.redaction_summary) === 0 && (
                    <span className="text-xs text-slate-400 italic">No sensitive credentials detected in log text.</span>
                  )}
                </div>
              </div>
            </div>

            {/* AI Investigation Quick Overview */}
            <div className="rounded-3xl border border-slate-800 bg-[#0a101d] p-6 space-y-6">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Detected Service
                </span>
                <h4 className="text-lg font-bold text-white">{uploadResult.incident.application}</h4>
                <div className="mt-2 rounded-xl border border-amber-500/20 bg-amber-500/5 p-3">
                  <p className="font-mono text-xs text-amber-300">{uploadResult.incident.error}</p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-2xl border border-slate-800/90 bg-[#080d18] p-4">
                  <p className="text-xs font-bold text-cyan-300 uppercase tracking-wide">Root Cause</p>
                  <p className="mt-1 text-xs text-slate-300 leading-relaxed">
                    {uploadResult.investigation.root_cause || "Analyzing error anomalies..."}
                  </p>
                </div>

                <div className="rounded-2xl border border-slate-800/90 bg-[#080d18] p-4">
                  <p className="text-xs font-bold text-emerald-300 uppercase tracking-wide">Suggested Solution</p>
                  <p className="mt-1 text-xs text-slate-300 leading-relaxed">
                    {uploadResult.investigation.suggested_solution || "Review logs and restart service."}
                  </p>
                </div>
              </div>

              {uploadResult.investigation.remediation_commands && (
                <div className="rounded-2xl border border-slate-800 bg-black/50 p-4 font-mono text-xs text-cyan-300">
                  <p className="text-[10px] uppercase font-bold text-slate-500 mb-2">Remediation Script</p>
                  <pre className="overflow-x-auto whitespace-pre-wrap">{uploadResult.investigation.remediation_commands}</pre>
                </div>
              )}
            </div>
          </div>
        ) : (
          /* UPLOAD FORM */
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
            {/* Left 2 Cols: Drag and drop zone */}
            <div className="lg:col-span-2 space-y-6">
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`relative flex flex-col items-center justify-center rounded-3xl border-2 border-dashed p-10 text-center transition cursor-pointer ${
                  dragActive
                    ? "border-cyan-400 bg-cyan-500/10 scale-[1.01]"
                    : file
                    ? "border-emerald-500/40 bg-emerald-500/5 hover:border-emerald-500/60"
                    : "border-slate-800 bg-slate-900/40 hover:border-slate-700 hover:bg-slate-900/60"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".log,.txt,.json,.csv"
                  onChange={handleInputChange}
                  className="hidden"
                />

                <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-cyan-500/10 border border-cyan-500/20 text-3xl">
                  {file ? "📄" : "☁️"}
                </div>

                <div className="mt-4">
                  {file ? (
                    <div>
                      <p className="text-base font-bold text-emerald-300">{file.name}</p>
                      <p className="text-xs text-slate-400 mt-1">
                        {formatFileSize(file.size)} • Click or drop a different file to replace
                      </p>
                    </div>
                  ) : (
                    <div>
                      <p className="text-sm font-semibold text-slate-200">
                        Drag and drop your log file here, or <span className="text-cyan-400 underline">browse</span>
                      </p>
                      <p className="text-xs text-slate-500 mt-1">
                        Supports <span className="text-slate-300 font-mono">.log, .txt, .json, .csv</span> up to {MAX_FILE_SIZE_MB} MB
                      </p>
                    </div>
                  )}
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                  {ACCEPTED_EXTENSIONS.map((ext) => (
                    <span
                      key={ext}
                      className="rounded-md border border-slate-800 bg-slate-900/80 px-2 py-0.5 text-[10px] font-mono text-slate-400"
                    >
                      {ext}
                    </span>
                  ))}
                </div>
              </div>

              {/* Progress Indicator */}
              {uploading && (
                <div className="rounded-2xl border border-cyan-500/30 bg-cyan-950/20 p-5 space-y-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-cyan-300 flex items-center gap-2">
                      <span className="h-2 w-2 rounded-full bg-cyan-400 animate-ping" />
                      {uploadStage}
                    </span>
                    <span className="font-mono text-cyan-400">{uploadProgress}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 transition-all duration-300"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Action Button */}
              <button
                type="button"
                disabled={!file || uploading}
                onClick={handleUploadAndInvestigate}
                className="w-full rounded-2xl bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 disabled:cursor-not-allowed text-slate-950 py-4 font-bold text-sm tracking-wide transition shadow-xl shadow-cyan-500/10"
              >
                {uploading ? "Analyzing & Redacting Logs..." : "Upload & Run AI Investigation →"}
              </button>
            </div>

            {/* Right 1 Col: Environment & DevOps Options */}
            <div className="space-y-6">
              <div className="rounded-3xl border border-slate-800/80 bg-slate-900/50 p-6 space-y-5">
                <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                  Target Infrastructure
                </h3>

                {/* Environment */}
                <div>
                  <label className="text-xs font-semibold text-slate-400">Environment</label>
                  <div className="mt-1.5 grid grid-cols-3 gap-2">
                    {["Production", "Staging", "Development"].map((env) => (
                      <button
                        key={env}
                        type="button"
                        onClick={() => setEnvironment(env)}
                        className={`rounded-xl border py-2 text-xs font-semibold transition ${
                          environment === env
                            ? "border-cyan-400 bg-cyan-500/10 text-cyan-300"
                            : "border-slate-800 bg-slate-900 text-slate-400 hover:border-slate-700 hover:text-white"
                        }`}
                      >
                        {env}
                      </button>
                    ))}
                  </div>
                </div>

                {/* DevOps Tool */}
                <div>
                  <label className="text-xs font-semibold text-slate-400">DevOps Tool / Ecosystem</label>
                  <select
                    value={devopsTool}
                    onChange={(e) => setDevopsTool(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-slate-800 bg-slate-900 px-3 py-2.5 text-xs text-white outline-none focus:border-cyan-400"
                  >
                    {DEVOPS_TOOLS.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.icon} {t.label}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Service or Cluster optional */}
                <div>
                  <label className="text-xs font-semibold text-slate-400">
                    Cluster / Host Identifier <span className="text-slate-600">(Optional)</span>
                  </label>
                  <input
                    type="text"
                    value={serviceOrCluster}
                    onChange={(e) => setServiceOrCluster(e.target.value)}
                    placeholder="e.g. k8s-us-east-1 / payment-pod"
                    className="mt-1.5 w-full rounded-xl border border-slate-800 bg-slate-900 px-3 py-2.5 text-xs text-white placeholder-slate-600 outline-none focus:border-cyan-400"
                  />
                </div>

                {/* Privacy Guarantee Card */}
                <div className="rounded-2xl border border-slate-800 bg-[#080d18] p-4 text-xs text-slate-400 space-y-1.5">
                  <p className="font-semibold text-slate-300 flex items-center gap-1.5">
                    <span>🛡️</span> Zero-Leak Privacy Guarantee
                  </p>
                  <p className="text-[11px] leading-relaxed text-slate-400">
                    Passwords, JWT tokens, AWS credentials, and database connection strings are masked locally in-memory
                    prior to AI prompt compilation.
                  </p>
                </div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
