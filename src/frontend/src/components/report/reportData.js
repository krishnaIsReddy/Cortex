// Builds the printable risk report (ReportPage.jsx) from a repo's risk report
// and trend. Pure functions over data the app already loads, reusing the
// same helpers as the Overview, so the PDF and the app always agree.
import { formatMonth, describeChange } from "../dashboard/trendSummary.js";
import { formatPercent, isStale, pluralize } from "../dashboard/format.js";
import { getRiskLevel } from "../dashboard/riskLevels.js";
import { listFolder, summarizeFiles } from "../folders/folders.js";
import { busFactor, quietOwners, summarizePeople } from "../people/people.js";
import { countByLevel } from "../viz/RiskMix.jsx";
import { folderPath, personPath, repoPath } from "../../routes.js";

// How many rows each section of the report lists.
export const REPORT_LIMITS = { files: 10, people: 8, quiet: 6, folders: 8, recommendations: 5 };

// High-risk files where one person wrote at least this share are flagged as
// single-owner (same cutoff the portfolio view uses).
const SINGLE_OWNER_SHARE = 0.9;

// A folder is called out as a hotspot when it holds at least this share of
// the repo's high-risk files (and at least MIN_HOTSPOT_FILES of them).
const HOTSPOT_SHARE = 0.25;
const MIN_HOTSPOT_FILES = 3;

const isHigh = (file) => getRiskLevel(file.riskScore).name === "high";

// Everything the report shows, worked out once:
//   repo, files, people, counts ({ high, medium, low }), highFiles, staleFiles,
//   bus ({ count, names }), owners (people who own ≥1 file), quiet,
//   folders (top-level folders + a "Top-level files" row, riskiest first),
//   riskiest (top files), singleOwnerHigh, trend ({ points, verdict, detail,
//   first, last } or null when there are fewer than two months).
export function buildReport({ repo, files, trendPoints = [] }) {
  const people = summarizePeople(files);
  const highFiles = files.filter(isHigh);
  const root = listFolder(files, "");
  const rootFiles = summarizeFiles(root.files);

  const folders = [
    ...root.folders,
    ...(root.files.length > 0 ? [{ ...rootFiles, name: "Top-level files", path: "", isRoot: true }] : []),
  ].sort((a, b) => b.highCount - a.highCount || b.files.length - a.files.length);

  let trend = null;
  if (trendPoints.length >= 2) {
    trend = {
      points: trendPoints,
      first: trendPoints[0],
      last: trendPoints[trendPoints.length - 1],
      ...describeChange(trendPoints),
    };
  }

  return {
    repo,
    files,
    people,
    counts: countByLevel(files),
    highFiles,
    staleFiles: files.filter((file) => file.lastChangedAt && isStale(file.lastChangedAt)),
    bus: busFactor(files, people),
    owners: people.filter((person) => person.ownedFiles.length > 0),
    quiet: quietOwners(people),
    hasActivityDates: people.some((person) => person.lastActiveAt),
    folders,
    riskiest: [...files].sort((a, b) => b.riskScore - a.riskScore).slice(0, REPORT_LIMITS.files),
    singleOwnerHigh: highFiles.filter((file) => file.topAuthorShare >= SINGLE_OWNER_SHARE),
    trend,
  };
}

// The repo's short name, e.g. "tartley/colorama" -> "colorama".
export function shortRepoName(name) {
  return name.slice(name.lastIndexOf("/") + 1);
}

// The report's opening paragraph, as a list of sentences.
export function summarySentences(report) {
  const { repo, files, highFiles, bus, trend, quiet } = report;
  const name = shortRepoName(repo.name);
  if (files.length === 0) {
    return [`${name} has no analyzed files yet, so there is no risk to report.`];
  }

  const sentences = [];
  if (bus.count === 1) {
    sentences.push(`${bus.names[0]} is the main owner of over half of ${name}'s files.`);
  } else {
    sentences.push(
      `${pluralize(bus.count, "person", "people")} between them are the main owners of over half of ${name}'s files.`
    );
  }

  const share = formatPercent(highFiles.length / files.length);
  let riskSentence = `${highFiles.length} of ${pluralize(files.length, "file")} (${share}) are high risk`;
  if (trend) {
    const change = trend.last.highRiskShare - trend.first.highRiskShare;
    const direction =
      trend.verdict === "About the same" ? "about the same as" : change > 0 ? "up from" : "down from";
    riskSentence += `, ${direction} ${formatPercent(trend.first.highRiskShare)} in ${formatMonth(trend.first.periodEnd)}`;
  }
  sentences.push(`${riskSentence}.`);

  if (quiet.length > 0) {
    sentences.push(
      `${pluralize(quiet.length, "owner")} of high-risk files ${quiet.length === 1 ? "hasn't" : "haven't"} committed in over a year.`
    );
  }
  return sentences;
}

// 0–REPORT_LIMITS.recommendations concrete next steps, most important first.
// Each is { text, to } where `to` is the app page with the detail.
export function recommendations(report) {
  const { repo, files, highFiles, bus, owners, quiet, folders, singleOwnerHigh, staleFiles, trend } = report;
  const items = [];
  if (files.length === 0) return items;

  if (highFiles.length === 0) {
    items.push({
      text: "No files are high risk. Keep reviews spread across the team to keep it that way.",
      to: repoPath(repo.id),
    });
  }

  const topOwner = owners[0];
  if (topOwner && topOwner.highRiskFiles.length > 0) {
    items.push({
      text:
        `Pair someone with ${topOwner.name} on their ${pluralize(topOwner.highRiskFiles.length, "high-risk file")}. ` +
        `They are the main owner of ${topOwner.ownedFiles.length} of ${pluralize(files.length, "file")}` +
        (bus.count <= 2 ? `, and the bus factor is ${bus.count}.` : "."),
      to: personPath(repo.id, topOwner.name),
    });
  }

  if (quiet.length > 0) {
    const names = quiet.slice(0, 3).map((person) => person.name).join(", ");
    const more = quiet.length > 3 ? ` and ${quiet.length - 3} more` : "";
    items.push({
      text:
        `Hand over knowledge from owners who've gone quiet (${names}${more}). ` +
        `Between them they own ${pluralize(quiet.reduce((sum, p) => sum + p.highRiskFiles.length, 0), "high-risk file")} ` +
        "and haven't committed in over a year.",
      to: repoPath(repo.id, "people"),
    });
  }

  const hotspot = folders.find((folder) => !folder.isRoot);
  if (
    hotspot &&
    hotspot.highCount >= MIN_HOTSPOT_FILES &&
    hotspot.highCount / Math.max(highFiles.length, 1) >= HOTSPOT_SHARE
  ) {
    items.push({
      text: `Start with ${hotspot.name}/: it holds ${hotspot.highCount} of the ${highFiles.length} high-risk files.`,
      to: folderPath(repo.id, hotspot.path),
    });
  }

  if (singleOwnerHigh.length > 0) {
    items.push({
      text:
        `Require a second reviewer on ${pluralize(singleOwnerHigh.length, "file")} that one person wrote ` +
        `${formatPercent(SINGLE_OWNER_SHARE)} or more of.`,
      to: `${repoPath(repo.id, "files")}?level=high`,
    });
  }

  if (trend && trend.verdict === "Getting worse") {
    items.push({
      text: `Risk is rising (${trend.detail.replace(/\.$/, "")}). Re-check after pairing to confirm it turns around.`,
      to: repoPath(repo.id, "history"),
    });
  }

  if (staleFiles.length > 0 && staleFiles.length >= files.length / 4) {
    items.push({
      text: `${pluralize(staleFiles.length, "file")} ${staleFiles.length === 1 ? "hasn't" : "haven't"} changed in over a year. Confirm someone still understands the ones that matter.`,
      to: repoPath(repo.id, "files"),
    });
  }

  return items.slice(0, REPORT_LIMITS.recommendations);
}

// "cortex-tartley-colorama-risk-report-2026-11-29" (no extension). Keep in
// sync with report_filename() in src/api/routes/risk.py.
export function reportFileName(repoName, date = new Date()) {
  const slug = repoName
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  const day = date.toISOString().slice(0, 10);
  return `cortex-${slug}-risk-report-${day}`;
}
