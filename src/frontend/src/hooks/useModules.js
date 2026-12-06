// Loads a repo's module report: risk rolled up by directory, scored as one
// unit rather than summarized from the file scores. Used by the Folders tab.
import { useEffect, useState } from "react";
import { getModuleReport } from "../services/riskApi.js";

// Returns { modules, byPath, loading, error }:
//   modules - [{ path, riskScore, topAuthor, topAuthorShare, fileCount,
//               lastChangedAt, authors }], riskiest first; empty for samples
//   byPath  - the same modules keyed by path, for looking one folder up
//   loading - true while the first request is in flight
//   error   - an Error if the request failed, otherwise null
//
// A failed or empty report is not fatal: the Folders tab still renders from
// the risk report, just without the rolled-up score.
export function useModules(repoId) {
  const [modules, setModules] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let ignore = false;

    setLoading(true);
    setError(null);

    getModuleReport(repoId)
      .then((report) => {
        if (ignore) return;
        setModules(report.modules ?? []);
        setLoading(false);
      })
      .catch((err) => {
        console.error(`useModules: failed to load modules for "${repoId}"`, err);
        if (ignore) return;
        setModules([]);
        setError(err);
        setLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [repoId]);

  return {
    modules,
    byPath: new Map(modules.map((module) => [module.path, module])),
    loading,
    error,
  };
}