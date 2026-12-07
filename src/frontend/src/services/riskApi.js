// API client for repos and risk data. This is the ONLY place the frontend
// gets risk data from, and where repos are sent for ingestion. It serves two
// kinds of repos:
//   - Live repos, ingested by the backend. Their IDs are UUIDs from the API.
//   - Sample datasets (services/mockData/), identified by short names like "cortex".
import { SAMPLE_HALF_LIFE_DAYS, sampleReports } from "./mockData/index.js";
import { sampleTrends } from "./mockData/trends.js";

// Fake network delay for sample data so the loading state is visible.
const MOCK_DELAY_MS = 500;

// Live repo IDs are UUIDs, e.g. "08774682-1942-4efc-9931-b3e9deed7ece".
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// True if the ID belongs to a repo ingested by the backend (not a sample).
export function isLiveRepoId(repoId) {
  return UUID_PATTERN.test(repoId);
}

// Fetches JSON from the backend (`options` are passed to fetch, e.g. method).
// Throws an Error with the API's message (e.g. "Repository not found") or the
// HTTP status if the request fails. The Error's `status` holds the HTTP status
// and `detail` the backend's message without the URL.
export async function fetchJson(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (networkError) {
    throw new Error("Could not reach the Cortex API. Is the backend running?", {
      cause: networkError,
    });
  }

  if (!response.ok) {
    // FastAPI errors look like { "detail": "..." }; fall back to the status code.
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    const error = new Error(`${detail} (${url})`);
    error.status = response.status;
    error.detail = detail; // the backend's message alone, for showing to users
    throw error;
  }

  // 204 No Content (e.g. after a delete) has no body to parse.
  if (response.status === 204) return null;
  return response.json();
}

// Returns a Promise of the risk report for a repo: { repo, files }.
// See mockData/index.js for the fields of each part. `files` is unsorted.
// Cleans up a pasted repo URL so the same repo always gets the same URL:
// trims spaces, and removes a trailing "/" or ".git".
// e.g. " https://github.com/owner/repo.git/ " -> "https://github.com/owner/repo"
export function normalizeRepoUrl(url) {
  return url.trim().replace(/\/+$/, "").replace(/\.git$/, "");
}

// Asks the backend to clone and ingest a public GitHub repo. No session needed
// for public repos. Slow for big repos: the request lasts until ingestion ends.
// Optional coupling window: { maxCommits, since } (ISO string or null).
// Returns a Promise of { status, url, repoId, couplingStatus }.
export function ingestRepo(url, { maxCommits, since } = {}) {
  const body = { url };
  if (maxCommits !== undefined) body.max_commits = maxCommits;
  if (since !== undefined) body.since = since;
  return fetchJson("/repos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Returns a Promise of the repos ingested by the backend, newest first:
// [{ id, name, url, analyzedAt }].
export function listLiveRepos() {
  return fetchJson("/api/repos");
}

// Returns a Promise of portfolio overview rows for the given live repo IDs:
// [{ id, name, url, analyzedAt, fileCount, highRiskFileCount, highRiskShare,
//    singleOwnerHighRiskCount, highRiskChangedRecentCount, worstFilePath,
//    worstFileScore, trendDelta, trendDirection }].
export function getReposOverview(repoIds) {
  const ids = repoIds.filter(Boolean).join(",");
  const query = ids ? `?ids=${encodeURIComponent(ids)}` : "";
  return fetchJson(`/api/repos/overview${query}`);
}

// Deletes a live repo and its ingested history from the backend.
// Requires the user to be signed in.
export function removeRepo(repoId) {
  return fetchJson(`/api/repos/${repoId}`, { method: "DELETE" });
}

// Returns a Promise of the risk report for a repo: { repo, halfLifeDays, files }.
// See mockData/index.js for the fields of each part.
// Rejects with an Error if there is no report for the repo.
export async function getRiskReport(repoId) {
  if (isLiveRepoId(repoId)) {
    return fetchJson(`/api/repos/${repoId}/risk-report`);
  }

  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));

  const report = sampleReports[repoId];
  if (!report) {
    throw new Error(`No risk report found for repository "${repoId}".`);
  }

  // Return copies so callers can sort/modify them without changing the mock data.
  return { repo: { ...report.repo }, halfLifeDays: SAMPLE_HALF_LIFE_DAYS, files: [...report.files] };
}


// Returns a Promise of a repo's module report: { repo, halfLifeDays, modules }.
// Each module is one directory scored as a single unit, riskiest first:
//   [{ path, riskScore, topAuthor, topAuthorShare, fileCount, lastChangedAt, authors }]
// This is not a summary of the file scores: the backend pools every
// contribution under a directory and scores it once, so a module one person
// wrote reads as risky even when no single file in it does.
//
// Sample datasets have no per-commit history to pool, so they report no
// modules and the Folders tab falls back to summarizing their files.
export async function getModuleReport(repoId) {
  if (isLiveRepoId(repoId)) {
    return fetchJson(`/api/repos/${repoId}/modules`);
  }

  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));

  if (!sampleReports[repoId]) {
    throw new Error(`No risk report found for repository "${repoId}".`);
  }
  return { halfLifeDays: SAMPLE_HALF_LIFE_DAYS, modules: [] };
}


// Returns a Promise of one file's drill-down: the file's risk fields (as in
// the report) plus { halfLifeDays, commitCount, commits }. `commits` holds the
// newest commits that changed the file:
//   [{ sha, authorName, committedAt, summary, changeType, linesAdded, linesRemoved }]
// Sample data has no commit history, so its `commits` is empty.
export async function getFileDetail(repoId, path) {
  if (isLiveRepoId(repoId)) {
    return fetchJson(`/api/repos/${repoId}/file-detail?path=${encodeURIComponent(path)}`);
  }

  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));

  const file = sampleReports[repoId]?.files.find((f) => f.path === path);
  if (!file) {
    throw new Error(`No file "${path}" in repository "${repoId}".`);
  }
  return { ...file, halfLifeDays: SAMPLE_HALF_LIFE_DAYS, commitCount: null, commits: [] };
}

// Asks the backend for a 2-3 sentence explanation of why a live repo's file
// has its risk score. Returns a Promise of { text, authors, source, reason }:
//   text    - refers to authors by label, e.g. "Author A wrote 92%..."
//   authors - the real name behind each label: [{ label, name }]
//   source  - "ai" (written by Gemini) or "template" (plain summary of the numbers)
//   reason  - why the template was used: "not_configured", "misconfigured",
//            "rate_limited", "failed" or "invalid_output"; null for AI summaries
// Only for live repos: sample data isn't stored on the backend.
export function summarizeFile(repoId, path) {
  return fetchJson(`/api/repos/${repoId}/file-summary?path=${encodeURIComponent(path)}`, {
    method: "POST",
  });
}

// Returns a Promise of a repo's risk history, oldest month first:
// [{ periodEnd, highRiskShare, highRiskFileCount, fileCount, commitCount }]
// (see mockData/trends.js for the fields), one per month from the first
// commit to the latest. An empty array means the repo has no commits yet.
// `months` keeps only the latest N months (null = all of the history).
// Rejects with an Error if there is no history for the repo.
export async function getRiskTrend(repoId, months = null) {
  if (isLiveRepoId(repoId)) {
    const query = months ? `?months=${months}` : "";
    return fetchJson(`/api/repos/${repoId}/risk-trend${query}`);
  }

  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));

  const trend = sampleTrends[repoId];
  if (!trend) {
    throw new Error(`No risk history found for repository "${repoId}".`);
  }

  // Return copies so callers can't change the mock data.
  const latest = months ? trend.slice(-months) : trend;
  return latest.map((point) => ({ ...point }));
}

// Returns a Promise of { status, couplings } for a live repo.
//   status     - "pending" | "ready" | "failed"
//   couplings  - file pairs (empty while pending/failed)
// Sample repos have no coupling data, so they report ready with an empty list.
export async function getCouplings(repoId) {
  if (!isLiveRepoId(repoId)) {
    return { status: "ready", couplings: [] };
  }
  return fetchJson(`/api/repos/${repoId}/couplings`);
}

// Re-runs coupling for a live repo with an optional commit window.
//   maxCommits - max recent commits to score (null = unlimited)
//   since      - ISO date/datetime; only score commits at or after this
// Returns a Promise of { status: "pending", repoId }.
export function recomputeCouplings(repoId, { maxCommits, since } = {}) {
  const body = {};
  if (maxCommits !== undefined) body.max_commits = maxCommits;
  if (since !== undefined) body.since = since;
  return fetchJson(`/api/repos/${repoId}/couplings/recompute`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
