// Folders: browse the repo one folder at a time, with each subfolder's risk
// mix and main owner, so you can see which part of the codebase the risk sits
// in. The open folder is in the URL (?path=src/api), so it can be linked to
// and the back button walks back up.
//
// Each folder's risk is the backend's module score: every contribution under
// the directory pooled and scored once, not a summary of its files' scores.
// The two disagree in both directions. Ten files each written entirely by a
// different person all score 1.0 while ten people know the module; one person
// writing most of the lines across every file owns the module while no single
// file looks High. Sample datasets have no commit history to pool, so they
// fall back to summarizing their files.
import { Link, useSearchParams } from "react-router";
import RiskBadge from "../../components/dashboard/RiskBadge.jsx";
import { formatPercent, pluralize } from "../../components/dashboard/format.js";
import { getRiskLevel, riskClassName } from "../../components/dashboard/riskLevels.js";
import { baseName, listFolder, summarizeFiles } from "../../components/folders/folders.js";
import Icon from "../../components/layout/Icon.jsx";
import TabSkeleton from "../../components/layout/TabSkeleton.jsx";
import Avatar from "../../components/viz/Avatar.jsx";
import RiskMix from "../../components/viz/RiskMix.jsx";
import ShareBar from "../../components/viz/ShareBar.jsx";
import { useModules } from "../../hooks/useModules.js";
import { filePath, folderPath, personPath } from "../../routes.js";
import { useRepoReport } from "./useRepoReport.js";

export default function FoldersTab() {
  const { repoId, repo, files, loading } = useRepoReport();
  const { byPath: moduleByPath, loading: modulesLoading } = useModules(repoId);
  const [searchParams] = useSearchParams();
  const dir = (searchParams.get("path") ?? "").replace(/^\/+|\/+$/g, "");

  if (loading || modulesLoading) return <TabSkeleton label="Loading folders" />;

  const contents = listFolder(files, dir);
  const inFolder = dir ? files.filter((file) => file.path.startsWith(`${dir}/`)) : files;
  const summary = summarizeFiles(inFolder);
  const openModule = moduleByPath.get(dir);

  // Modules are absent for sample datasets, which have no commit history to
  // pool, and if the request failed. The table summarizes files instead.
  const hasModules = moduleByPath.size > 0;

  // Order by the folder's own score rather than by how many risky files it
  // holds, so the table agrees with the Risk column next to it.
  const folders = hasModules
    ? [...contents.folders].sort(
        (a, b) =>
          (moduleByPath.get(b.path)?.riskScore ?? 0) -
            (moduleByPath.get(a.path)?.riskScore ?? 0) || a.name.localeCompare(b.name)
      )
    : contents.folders;

  // "src/api" -> [{ name: "src", path: "src" }, { name: "api", path: "src/api" }]
  const crumbs = dir
    ? dir.split("/").map((name, index, parts) => ({ name, path: parts.slice(0, index + 1).join("/") }))
    : [];
  const rootName = repo?.name?.split("/").pop() ?? "Repository";

  return (
    <section className="tab-panel" aria-labelledby="folders-title">
      <header className="dashboard__header">
        <h2 id="folders-title" className="dashboard__title">Folders</h2>
        <nav aria-label="Folder path">
          <ol className="breadcrumbs">
            <li>
              {dir ? <Link to={folderPath(repoId)}>{rootName}</Link> : <span aria-current="page">{rootName}</span>}
            </li>
            {crumbs.map((crumb, index) => (
              <li key={crumb.path}>
                {index === crumbs.length - 1 ? (
                  <span aria-current="page">{crumb.name}</span>
                ) : (
                  <Link to={folderPath(repoId, crumb.path)}>{crumb.name}</Link>
                )}
              </li>
            ))}
          </ol>
        </nav>
      </header>

      {inFolder.length === 0 ? (
        <div className="state-message">
          <p>No scored files in “{dir}”.</p>
          <Link to={folderPath(repoId)} className="button">
            Back to the top
          </Link>
        </div>
      ) : (
        <>
          <div className="folder-summary">
            <div className="folder-summary__mix">
              <RiskMix files={inFolder} legend />
            </div>
            <p className="folder-summary__text">
              {pluralize(inFolder.length, "file")}
              {summary.highCount > 0 && (
                <>
                  , <span className="risk--high risk-text">{summary.highCount} high-risk</span>
                </>
              )}
              {openModule ? (
                <>
                  . Taken as one unit, <strong>{dir}</strong> is{" "}
                  <span className={`${riskClassName(getRiskLevel(openModule.riskScore))} risk-text`}>
                    {formatPercent(openModule.topAuthorShare)} written by{" "}
                    <Link to={personPath(repoId, openModule.topAuthor)} className="plain-link">
                      {openModule.topAuthor}
                    </Link>
                  </span>
                  , with {pluralize(openModule.authors.length, "contributor")} in all.
                </>
              ) : (
                summary.topOwner && (
                  <>
                    . Main owner of the most files here:{" "}
                    <Link to={personPath(repoId, summary.topOwner.name)} className="plain-link">
                      <strong>{summary.topOwner.name}</strong>
                    </Link>{" "}
                    ({summary.topOwner.count} of {inFolder.length})
                  </>
                )
              )}
            </p>
          </div>

          <div className="risk-table-wrapper">
            <table className="risk-table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col" className="col-mix">Risk mix</th>
                                    <th scope="col" className="col-number">{hasModules ? "Risk" : "High-risk"}</th>
                  <th scope="col">Main owner</th>
                </tr>
              </thead>
              <tbody>
                  {folders.map((folder) => {
                  // The rolled-up score for the folder itself. Absent for
                  // sample repos, which fall back to counting risky files.
                  const module = moduleByPath.get(folder.path);
                  return (
                    <tr key={folder.path}>
                      <th scope="row">
                        <Link to={folderPath(repoId, folder.path)} className="entry-link">
                          <Icon name="folder" />
                          {folder.name}
                          <span className="entry-link__count">{folder.files.length}</span>
                        </Link>
                      </th>
                      <td className="col-mix">
                        <RiskMix files={folder.files} thin />
                      </td>
                      <td className="col-number">
                        {module ? (
                          <RiskBadge level={getRiskLevel(module.riskScore)} />
                        ) : (
                          <span className={folder.highCount > 0 ? "risk--high risk-text" : "text-muted"}>
                            {folder.highCount}
                          </span>
                        )}
                      </td>
                      <td>
                        {module ? (
                          <Link to={personPath(repoId, module.topAuthor)} className="person-chip plain-link">
                            <Avatar name={module.topAuthor} size={22} />
                            {module.topAuthor}
                            <span className="text-muted">{formatPercent(module.topAuthorShare)}</span>
                          </Link>
                        ) : (
                          folder.topOwner && (
                            <Link to={personPath(repoId, folder.topOwner.name)} className="person-chip plain-link">
                              <Avatar name={folder.topOwner.name} size={22} />
                              {folder.topOwner.name}
                              <span className="text-muted">
                                {formatPercent(folder.topOwner.count / folder.files.length)}
                              </span>
                            </Link>
                          )
                        )}
                      </td>
                    </tr>
                  );
                })}
                {contents.files.map((file) => {
                  const level = getRiskLevel(file.riskScore);
                  return (
                    <tr key={file.path}>
                      <th scope="row">
                        <Link to={filePath(repoId, file.path)} className="entry-link entry-link--file">
                          <Icon name="file" />
                          {baseName(file.path)}
                        </Link>
                      </th>
                      <td className="col-mix">
                        <ShareBar
                          share={file.topAuthorShare}
                          level={level.name === "low" ? undefined : level.name}
                        />
                      </td>
                      <td className="col-number">
                        <RiskBadge level={level} />
                      </td>
                      <td>
                        <Link to={personPath(repoId, file.topAuthor)} className="person-chip plain-link">
                          <Avatar name={file.topAuthor} size={22} />
                          {file.topAuthor}
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="dashboard__count">
            {hasModules
              ? "A folder's risk is its whole directory scored as one unit, so it can be lower than the files inside it when several people share the work. Risk mix shows how those files are spread."
              : "This dataset has no commit history to pool, so folders show how many of their files are high-risk rather than a score for the folder itself."}
          </p>
        </>
      )}
    </section>
  );
}