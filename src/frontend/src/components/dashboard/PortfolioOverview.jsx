// Portfolio view: pick which live repos to compare and scan their risk summaries.
import { useMemo, useState } from "react";
import { Link } from "react-router";
import "./dashboard.css";
import { formatDate, formatPercent } from "./format.js";
import { useReposOverview } from "../../hooks/useReposOverview.js";
import { repoPath } from "../../routes.js";

const TREND_LABELS = {
  rising: "Rising",
  stable: "Stable",
  falling: "Falling",
  unknown: "—",
};

function formatTrendDelta(delta) {
  if (delta === null || delta === undefined) return "—";
  const pct = Math.round(delta * 100);
  if (pct === 0) return "0%";
  return `${pct > 0 ? "+" : ""}${pct}%`;
}

function sortRows(rows, sortKey, ascending) {
  const sorted = [...rows].sort((a, b) => {
    const av = a[sortKey];
    const bv = b[sortKey];
    if (av === null || av === undefined) return 1;
    if (bv === null || bv === undefined) return -1;
    if (typeof av === "string") return av.localeCompare(bv);
    return av - bv;
  });
  return ascending ? sorted : sorted.reverse();
}

function formatWorstFile(path, score) {
  if (!path) return "—";
  const label = `${path} (${formatPercent(score ?? 0)})`;
  const short = path.length > 48 ? `…${path.slice(-45)}` : path;
  return { label, short: `${short} (${formatPercent(score ?? 0)})` };
}

// `liveRepos` is the full ingested list; `selectedIds` are compared in the table.
export default function PortfolioOverview({
  liveRepos,
  selectedIds,
  onSelectionChange,
}) {
  const { rows, loading, error, reload } = useReposOverview(selectedIds);
  const [sortKey, setSortKey] = useState("highRiskShare");
  const [ascending, setAscending] = useState(false);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const sortedRows = useMemo(
    () => sortRows(rows, sortKey, ascending),
    [rows, sortKey, ascending]
  );

  const toggleSort = (key) => {
    if (key === sortKey) {
      setAscending((value) => !value);
    } else {
      setSortKey(key);
      setAscending(false);
    }
  };

  const toggleRepo = (repoId, checked) => {
    if (checked) {
      onSelectionChange([...selectedIds, repoId]);
    } else {
      onSelectionChange(selectedIds.filter((id) => id !== repoId));
    }
  };

  const sortIndicator = (key) => {
    if (key !== sortKey) return "";
    return ascending ? " ↑" : " ↓";
  };

  let tableBody;
  if (selectedIds.length === 0) {
    tableBody = (
      <p className="state-message">
        Select at least one repository to compare. Use the checkboxes below.
      </p>
    );
  } else if (loading) {
    tableBody = (
      <div className="risk-table-wrapper" aria-busy="true" aria-label="Loading portfolio">
        {Array.from({ length: 3 }, (_, index) => (
          <div key={index} className="skeleton-row" />
        ))}
      </div>
    );
  } else if (error) {
    tableBody = (
      <div className="state-message state-message--error" role="alert">
        <p>Could not load the portfolio: {error.message}</p>
        <button type="button" className="button" onClick={reload}>
          Retry
        </button>
      </div>
    );
  } else if (sortedRows.length === 0) {
    tableBody = (
      <p className="state-message">
        No overview data yet for the selected repositories.
      </p>
    );
  } else {
    tableBody = (
      <div className="risk-table-wrapper">
        <table className="risk-table portfolio-table">
          <thead>
            <tr>
              <th scope="col">
                <button type="button" className="portfolio-table__sort" onClick={() => toggleSort("name")}>
                  Repository{sortIndicator("name")}
                </button>
              </th>
              <th scope="col" className="col-number">
                <button type="button" className="portfolio-table__sort" onClick={() => toggleSort("highRiskShare")}>
                  % high risk{sortIndicator("highRiskShare")}
                </button>
              </th>
              <th scope="col" className="col-number">
                <button type="button" className="portfolio-table__sort" onClick={() => toggleSort("fileCount")}>
                  Files{sortIndicator("fileCount")}
                </button>
              </th>
              <th scope="col" className="col-number">
                <button
                  type="button"
                  className="portfolio-table__sort"
                  onClick={() => toggleSort("highRiskFileCount")}
                >
                  High-risk files{sortIndicator("highRiskFileCount")}
                </button>
              </th>
              <th scope="col" className="col-number">
                <button
                  type="button"
                  className="portfolio-table__sort"
                  onClick={() => toggleSort("highRiskChangedRecentCount")}
                >
                  High-risk changed (90d){sortIndicator("highRiskChangedRecentCount")}
                </button>
              </th>
              <th scope="col" className="col-number">
                <button
                  type="button"
                  className="portfolio-table__sort"
                  onClick={() => toggleSort("singleOwnerHighRiskCount")}
                >
                  Single-owner high-risk{sortIndicator("singleOwnerHighRiskCount")}
                </button>
              </th>
              <th scope="col">
                <button
                  type="button"
                  className="portfolio-table__sort"
                  onClick={() => toggleSort("worstFileScore")}
                >
                  Worst file{sortIndicator("worstFileScore")}
                </button>
              </th>
              <th scope="col">
                <button
                  type="button"
                  className="portfolio-table__sort"
                  onClick={() => toggleSort("trendDelta")}
                >
                  Trend{sortIndicator("trendDelta")}
                </button>
              </th>
              <th scope="col">Last analyzed</th>
            </tr>
          </thead>
          <tbody>
            {sortedRows.map((row) => (
              <tr key={row.id}>
                <td>
                  <Link to={repoPath(row.id)} className="portfolio-table__repo">
                    {row.name}
                  </Link>
                </td>
                <td className="col-number">{formatPercent(row.highRiskShare)}</td>
                <td className="col-number">{(row.fileCount ?? 0).toLocaleString()}</td>
                <td className="col-number">{row.highRiskFileCount.toLocaleString()}</td>
                <td className="col-number">
                  {(row.highRiskChangedRecentCount ?? 0).toLocaleString()}
                </td>
                <td className="col-number">{row.singleOwnerHighRiskCount.toLocaleString()}</td>
                <td className="portfolio-table__worst">
                  {row.worstFilePath ? (
                    <span title={formatWorstFile(row.worstFilePath, row.worstFileScore).label}>
                      {formatWorstFile(row.worstFilePath, row.worstFileScore).short}
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  <span className={`portfolio-trend portfolio-trend--${row.trendDirection}`}>
                    {TREND_LABELS[row.trendDirection] ?? "—"}
                    {row.trendDirection !== "unknown" && (
                      <span className="portfolio-trend__delta">
                        {" "}
                        ({formatTrendDelta(row.trendDelta)})
                      </span>
                    )}
                  </span>
                </td>
                <td>
                  {row.analyzedAt ? (
                    <time dateTime={row.analyzedAt}>{formatDate(row.analyzedAt)}</time>
                  ) : (
                    "—"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <section className="dashboard portfolio" aria-labelledby="portfolio-title">
      <header className="dashboard__header">
        <h2 id="portfolio-title" className="dashboard__title">
          Risk comparison
        </h2>
        <p className="dashboard__subtitle">
          Compare bus-factor risk across the repositories you select. Open a row
          for that repository&apos;s overview.
        </p>
      </header>

      {liveRepos.length === 0 ? (
        <p className="state-message">
          No repositories have been ingested yet. Connect a public GitHub repo
          above to start tracking risk here.
        </p>
      ) : (
        <>
          <div className="portfolio-available">
            <h3 className="portfolio-available__title">Available repositories</h3>
            <ul className="portfolio-available__list">
              {liveRepos.map((repo) => (
                <li key={repo.id} className="portfolio-available__item">
                  <label className="portfolio-available__label">
                    <input
                      type="checkbox"
                      checked={selectedSet.has(repo.id)}
                      onChange={(event) => toggleRepo(repo.id, event.target.checked)}
                    />
                    <span>{repo.name}</span>
                  </label>
                </li>
              ))}
            </ul>
          </div>

          <p className="dashboard__count" aria-live="polite">
            Comparing {selectedIds.length} of {liveRepos.length}{" "}
            {liveRepos.length === 1 ? "repository" : "repositories"}
          </p>

          {tableBody}
        </>
      )}
    </section>
  );
}
