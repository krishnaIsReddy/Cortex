// Loads portfolio risk rows for the selected live repo IDs.
import { useEffect, useState } from "react";
import { getReposOverview } from "../services/riskApi.js";

// Returns { rows, loading, error, reload }.
// When selectedIds is empty, skips the fetch and returns rows=[].
export function useReposOverview(selectedIds) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(selectedIds.length > 0);
  const [error, setError] = useState(null);
  const [reloadCount, setReloadCount] = useState(0);
  const reload = () => setReloadCount((count) => count + 1);

  // Stable dependency so reordering the same IDs does not refetch.
  const idsKey = [...selectedIds].sort().join(",");

  useEffect(() => {
    let ignore = false;
    const ids = idsKey ? idsKey.split(",") : [];

    if (ids.length === 0) {
      setRows([]);
      setLoading(false);
      setError(null);
      return () => {
        ignore = true;
      };
    }

    setLoading(true);
    setError(null);

    getReposOverview(ids)
      .then((result) => {
        if (!ignore) setRows(result);
      })
      .catch((err) => {
        console.error("useReposOverview: failed to load portfolio", err);
        if (!ignore) setError(err);
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [idsKey, reloadCount]);

  return { rows, loading, error, reload };
}
