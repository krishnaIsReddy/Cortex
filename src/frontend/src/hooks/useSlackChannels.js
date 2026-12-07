// React hook that loads a repo's Slack alert channels.
import { useEffect, useState } from "react";
import { listSlackChannels } from "../services/alertsApi.js";

// Returns { channels, loading, error, reload }:
//   channels - the subscribed channels (empty until loaded)
//   loading  - true while the request is in progress
//   error    - an Error if the request failed (error.status 401 = signed out)
//   reload   - call after adding or removing a channel
export function useSlackChannels(repoId) {
  const [channels, setChannels] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [reloadCount, setReloadCount] = useState(0);
  const reload = () => setReloadCount((count) => count + 1);

  useEffect(() => {
    if (!repoId) {
      setLoading(false);
      return undefined;
    }
    let ignore = false;

    setLoading(true);
    setError(null);

    listSlackChannels(repoId)
      .then((result) => {
        if (!ignore) setChannels(result);
      })
      .catch((err) => {
        if (err.status !== 401) {
          console.error(`useSlackChannels: failed to load channels for repo "${repoId}"`, err);
        }
        if (!ignore) setError(err);
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [repoId, reloadCount]);

  return { channels, loading, error, reload };
}
