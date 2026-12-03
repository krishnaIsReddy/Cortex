// Printable risk report for one repo, at /repos/<id>/report. A light, paper-
// styled summary (1–3 A4 pages) for people who don't use the app.
//
// The same page produces both PDFs:
//   - ?print=1  opens the browser's print dialog once loaded ("Save as PDF")
//   - ?pdf=1    the backend's headless Chromium view (no toolbar); it waits for
//               data-report-ready="true" before printing, so that attribute is
//               only set once everything the report shows has loaded.
//
// On screen, files, people and next steps link into the app. On paper and in
// any PDF they are plain text: the links would point at wherever Cortex happens
// to be running (e.g. localhost), which is no use to whoever opens the file.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Link, useParams, useSearchParams } from "react-router";
import "../components/dashboard/dashboard.css";
import "../components/report/report.css";
import RiskBadge from "../components/dashboard/RiskBadge.jsx";
import { formatDate, formatPercent, pluralize, STALE_AFTER_DAYS } from "../components/dashboard/format.js";
import { RISK_LEVELS, getRiskLevel } from "../components/dashboard/riskLevels.js";
import Icon from "../components/layout/Icon.jsx";
import ReportTrendChart from "../components/report/ReportTrendChart.jsx";
import {
  REPORT_LIMITS,
  buildReport,
  recommendations,
  reportFileName,
  shortRepoName,
  summarySentences,
} from "../components/report/reportData.js";
import RiskMix from "../components/viz/RiskMix.jsx";
import { useRiskReport } from "../hooks/useRiskReport.js";
import { useRiskTrend } from "../hooks/useRiskTrend.js";
import { filePath, personPath, repoPath } from "../routes.js";
import { exportReportPdf } from "../services/reportExport.js";
import { isLiveRepoId } from "../services/riskApi.js";

// Wait this long after the data loads before printing, so fonts and the
// final layout have settled.
const PRINT_DELAY_MS = 300;

// Whether the report's links are live (on screen) or plain text (PDF, paper).
const LinksEnabled = createContext(true);

export default function ReportPage() {
  const { repoId } = useParams();
  const [searchParams] = useSearchParams();
  const serverView = searchParams.get("pdf") === "1";
  const autoPrint = searchParams.get("print") === "1";

  const { repo, files, halfLifeDays, loading, error } = useRiskReport(repoId);
  const trend = useRiskTrend(repoId, 12);
  const ready = !loading && !error && !trend.loading;

  const printing = usePrinting();

  usePaperTheme();

  // Name the tab after the file "Save as PDF" should suggest.
  useEffect(() => {
    if (repo) document.title = reportFileName(repo.name);
    return () => {
      document.title = "Cortex";
    };
  }, [repo]);

  // ?print=1: show the print dialog once, when the report is ready.
  const printed = useRef(false);
  useEffect(() => {
    if (!autoPrint || !ready || printed.current) return;
    printed.current = true;
    const timer = setTimeout(() => window.print(), PRINT_DELAY_MS);
    return () => clearTimeout(timer);
  }, [autoPrint, ready]);

  let body;
  if (error) {
    body = (
      <p className="report__state" role="alert">
        Could not load this repository's report: {error.message}
      </p>
    );
  } else if (!ready) {
    body = (
      <p className="report__state" aria-busy="true">
        Preparing the report…
      </p>
    );
  } else {
    body = (
      <ReportBody
        report={buildReport({ repo, files, trendPoints: trend.error ? [] : trend.points })}
        halfLifeDays={halfLifeDays}
      />
    );
  }

  return (
    <div className="report" data-report-ready={ready ? "true" : undefined}>
      {!serverView && <Toolbar repoId={repoId} repo={repo} ready={ready} />}
      <LinksEnabled.Provider value={!serverView && !printing}>
        <article className="report__page">{body}</article>
      </LinksEnabled.Provider>
    </div>
  );
}

// Light background for the whole document while the report is open (the app
// itself is dark-only), restored when leaving the page.
function usePaperTheme() {
  useEffect(() => {
    document.documentElement.classList.add("report-mode");
    return () => document.documentElement.classList.remove("report-mode");
  }, []);
}

// True while the browser prints or saves the page as a PDF, however it was
// started (our buttons, ?print=1 or Ctrl+P). flushSync because the browser
// takes its copy of the page as soon as the beforeprint handlers return.
function usePrinting() {
  const [printing, setPrinting] = useState(false);
  useEffect(() => {
    const start = () => flushSync(() => setPrinting(true));
    const end = () => setPrinting(false);
    window.addEventListener("beforeprint", start);
    window.addEventListener("afterprint", end);
    return () => {
      window.removeEventListener("beforeprint", start);
      window.removeEventListener("afterprint", end);
    };
  }, []);
  return printing;
}

// A link into the app on screen, plain text in a PDF or on paper.
function ReportLink({ to, children }) {
  return useContext(LinksEnabled) ? <Link to={to}>{children}</Link> : children;
}

// Screen-only bar: back to the app, print, and (live repos) a direct download.
function Toolbar({ repoId, repo, ready }) {
  const [working, setWorking] = useState(false);
  const download = async () => {
    setWorking(true);
    try {
      await exportReportPdf(repoId, repo.name);
    } finally {
      setWorking(false);
    }
  };

  return (
    <div className="report-toolbar">
      <Link to={repoPath(repoId)} className="report-toolbar__back">
        ← Back to {repo ? shortRepoName(repo.name) : "the repository"}
      </Link>
      <div className="report-toolbar__actions">
        <button type="button" className="report-button" onClick={() => window.print()} disabled={!ready}>
          Print
        </button>
        {isLiveRepoId(repoId) && (
          <button
            type="button"
            className="report-button report-button--primary"
            onClick={download}
            disabled={!ready || working}
          >
            <Icon name="download" size={14} />
            {working ? "Preparing PDF…" : "Download PDF"}
          </button>
        )}
      </div>
    </div>
  );
}

function ReportBody({ report, halfLifeDays }) {
  const { repo, files, highFiles, staleFiles, bus, trend, owners, quiet, folders, riskiest } = report;
  const steps = recommendations(report);
  const generatedAt = new Date().toISOString();

  return (
    <>
      <header className="report__cover">
        <p className="report__kicker">Cortex · Bus-factor risk report</p>
        <h1 className="report__title">{repo.name}</h1>
        <ul className="report__facts">
          {repo.analyzedAt && (
            <li>
              Analyzed <time dateTime={repo.analyzedAt}>{formatDate(repo.analyzedAt)}</time>
            </li>
          )}
          <li>{pluralize(repo.commitCount, "commit")}</li>
          <li>{pluralize(repo.contributorCount, "contributor")}</li>
          <li>{pluralize(files.length, "file")}</li>
          <li>
            Generated <time dateTime={generatedAt}>{formatDate(generatedAt)}</time>
          </li>
          {repo.isSample && <li>Sample data</li>}
        </ul>
      </header>

      <section className="report__section">
        <h2 className="report__heading">Summary</h2>
        <p className="report__summary">{summarySentences(report).join(" ")}</p>
      </section>

      {files.length > 0 && (
        <>
          <ul className="report-stats" aria-label="Key numbers">
            <Stat
              label="Bus factor"
              value={bus.count}
              detail="people own over half the files"
              risky={bus.count <= 2}
            />
            <Stat
              label="High-risk files"
              value={highFiles.length}
              detail={`${formatPercent(highFiles.length / files.length)} of ${pluralize(files.length, "file")}`}
              risky={highFiles.length > 0}
            />
            <Stat
              label="12-month change"
              value={trend ? signedPoints(trend.last.highRiskShare - trend.first.highRiskShare) : "—"}
              detail={trend ? trend.verdict.toLowerCase() : "not enough history"}
            />
            <Stat
              label="Stale files"
              value={staleFiles.length}
              detail={`unchanged for over ${STALE_AFTER_DAYS} days`}
            />
          </ul>

          <section className="report__section">
            <h2 className="report__heading">Risk mix</h2>
            <RiskMix files={files} legend />
          </section>

          {trend && (
            <section className="report__section">
              <h2 className="report__heading">High-risk files over the last 12 months</h2>
              <ReportTrendChart points={trend.points} />
              <p className="report__caption">{trend.detail}</p>
            </section>
          )}

          {steps.length > 0 && (
            <section className="report__section">
              <h2 className="report__heading">Recommended next steps</h2>
              <ol className="report__steps">
                {steps.map((step) => (
                  <li key={step.text}>
                    <ReportLink to={step.to}>{step.text}</ReportLink>
                  </li>
                ))}
              </ol>
            </section>
          )}

          <section className="report__section">
            <h2 className="report__heading">Riskiest files</h2>
            <table className="report-table">
              <thead>
                <tr>
                  <th scope="col">File</th>
                  <th scope="col">Risk</th>
                  <th scope="col">Main owner</th>
                  <th scope="col" className="num">Share</th>
                  <th scope="col">Last changed</th>
                </tr>
              </thead>
              <tbody>
                {riskiest.map((file) => (
                  <tr key={file.path}>
                    <td className="report-table__path">
                      <ReportLink to={filePath(repo.id, file.path)}>{file.path}</ReportLink>
                    </td>
                    <td>
                      <RiskBadge level={getRiskLevel(file.riskScore)} />
                    </td>
                    <td>{file.topAuthor}</td>
                    <td className="num">{formatPercent(file.topAuthorShare)}</td>
                    <td>{file.lastChangedAt ? formatDate(file.lastChangedAt) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {files.length > riskiest.length && (
              <p className="report__caption">
                Top {riskiest.length} of {pluralize(files.length, "file")}, by risk score.
              </p>
            )}
          </section>

          <section className="report__section">
            <h2 className="report__heading">Who to talk to</h2>
            <table className="report-table">
              <thead>
                <tr>
                  <th scope="col">Person</th>
                  <th scope="col" className="num">High-risk files owned</th>
                  <th scope="col" className="num">Files owned</th>
                  <th scope="col" className="num">Files worked on</th>
                  <th scope="col">Last active</th>
                </tr>
              </thead>
              <tbody>
                {owners.slice(0, REPORT_LIMITS.people).map((person) => (
                  <tr key={person.name}>
                    <td>
                      <ReportLink to={personPath(repo.id, person.name)}>{person.name}</ReportLink>
                    </td>
                    <td className="num">
                      <span className={person.highRiskFiles.length > 0 ? "risk--high report__risk-number" : undefined}>
                        {person.highRiskFiles.length}
                      </span>
                    </td>
                    <td className="num">{person.ownedFiles.length}</td>
                    <td className="num">{person.touchedFiles.length}</td>
                    <td>{person.lastActiveAt ? formatDate(person.lastActiveAt) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="report__caption">
              Main owners, most high-risk files first. A main owner has the largest recency-weighted
              share of a file.
            </p>
          </section>

          {report.hasActivityDates && (
            <section className="report__section">
              <h2 className="report__heading">Owners who've gone quiet</h2>
              {quiet.length === 0 ? (
                <p>Everyone who owns a high-risk file has committed in the last year.</p>
              ) : (
                <table className="report-table">
                  <thead>
                    <tr>
                      <th scope="col">Person</th>
                      <th scope="col">Last commit</th>
                      <th scope="col" className="num">High-risk files owned</th>
                    </tr>
                  </thead>
                  <tbody>
                    {quiet.slice(0, REPORT_LIMITS.quiet).map((person) => (
                      <tr key={person.name}>
                        <td>{person.name}</td>
                        <td>{formatDate(person.lastActiveAt)}</td>
                        <td className="num">{person.highRiskFiles.length}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          )}

          <section className="report__section">
            <h2 className="report__heading">Risk by folder</h2>
            <table className="report-table">
              <thead>
                <tr>
                  <th scope="col">Folder</th>
                  <th scope="col" className="report-table__mix">Risk mix</th>
                  <th scope="col" className="num">High-risk</th>
                  <th scope="col" className="num">Files</th>
                  <th scope="col">Main owner of most files</th>
                </tr>
              </thead>
              <tbody>
                {folders.slice(0, REPORT_LIMITS.folders).map((folder) => (
                  <tr key={folder.path || "(root)"}>
                    <td className={folder.isRoot ? undefined : "report-table__path"}>
                      {folder.isRoot ? folder.name : `${folder.name}/`}
                    </td>
                    <td className="report-table__mix">
                      <RiskMix files={folder.files} thin />
                    </td>
                    <td className="num">{folder.highCount}</td>
                    <td className="num">{folder.files.length}</td>
                    <td>{folder.topOwner?.name ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}

      <footer className="report__method">
        <h2 className="report__heading">How to read this report</h2>
        <p>
          Every number comes from the repository's git history. A file's risk score is its main
          owner's share of the code, from 0 to 1, with recent work counting for more (a commit{" "}
          {halfLifeDays ?? 365} days older counts half as much). Risk levels:{" "}
          {RISK_LEVELS.map((level, index) => (
            <span key={level.name}>
              {index > 0 && ", "}
              {level.label} {describeLevelRange(index)}
            </span>
          ))}
          . The bus factor is the fewest people who are main owners of over half the files. A file
          is stale when nobody has changed it in over {STALE_AFTER_DAYS} days.
        </p>
      </footer>
    </>
  );
}

function Stat({ label, value, detail, risky = false }) {
  return (
    <li className={`report-stat${risky ? " risk--high" : ""}`}>
      <span className="report-stat__label">{label}</span>
      <span className="report-stat__value">{value}</span>
      <span className="report-stat__detail">{detail}</span>
    </li>
  );
}

// A level's score range, e.g. "0.70 and above", "0.40 to 0.69", "below 0.40".
// Levels are ordered highest first, so the previous level is the upper limit.
function describeLevelRange(index) {
  const level = RISK_LEVELS[index];
  if (index === 0) return `${level.min.toFixed(2)} and above`;
  const upper = RISK_LEVELS[index - 1].min;
  if (level.min === 0) return `below ${upper.toFixed(2)}`;
  return `${level.min.toFixed(2)} to ${(upper - 0.01).toFixed(2)}`;
}

// A change in share as percentage points, e.g. 0.023 -> "+2 pts".
function signedPoints(change) {
  const points = Math.round(change * 100);
  if (points === 0) return "0 pts";
  return `${points > 0 ? "+" : "−"}${Math.abs(points)} pts`;
}
