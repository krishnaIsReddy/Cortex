// "Export PDF" for one repo. Two ways to get the same report (ReportPage.jsx):
//   1. Live repos: the backend prints the report page with headless Chromium
//      and returns a .pdf, which is saved straight to the user's downloads.
//   2. Fallback (sample data, PDF export not set up on the server, or any
//      error): open the report page in a new tab and show the browser's print
//      dialog, where the user picks "Save as PDF".
import { reportFileName } from "../components/report/reportData.js";
import { reportPath } from "../routes.js";
import { isLiveRepoId } from "./riskApi.js";

// Rendering takes a few seconds; give up well before the user does.
const DOWNLOAD_TIMEOUT_MS = 60_000;

// Returns a Promise of { method: "download" | "print" }.
export async function exportReportPdf(repoId, repoName) {
  if (isLiveRepoId(repoId)) {
    try {
      await downloadServerPdf(repoId, repoName);
      return { method: "download" };
    } catch (err) {
      // 503 = Chromium isn't installed on the server; anything else is a
      // real failure. Either way the print page still gets the user a PDF.
      console.warn(`exportReportPdf: server PDF failed for ${repoId}, opening print view`, err);
    }
  }
  openPrintView(repoId);
  return { method: "print" };
}

async function downloadServerPdf(repoId, repoName) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), DOWNLOAD_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(`/api/repos/${repoId}/report.pdf`, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok) {
    const error = new Error(`PDF export failed (HTTP ${response.status})`);
    error.status = response.status;
    throw error;
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${reportFileName(repoName)}.pdf`;
  document.body.append(link);
  link.click();
  link.remove();
  // Let the download start before the URL is released.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// Opens the report with ?print=1, which shows the print dialog once it has
// loaded. If a popup blocker stops the new tab, open it in this tab instead.
function openPrintView(repoId) {
  const url = `${reportPath(repoId)}?print=1`;
  // No "noopener" feature: with it, window.open always returns null and the
  // blocked-popup check below couldn't tell. Same-origin page, so no risk.
  const opened = window.open(url, "_blank");
  if (!opened) window.location.assign(url);
}
