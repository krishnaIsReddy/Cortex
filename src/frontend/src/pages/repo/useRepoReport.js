// Gives a repo tab the data RepoLayout loaded for it.
import { useOutletContext } from "react-router";

// Returns { repoId, repo, halfLifeDays, files, people, slackChannels, loading, error, reload }.
// See useRiskReport.js for the report fields, people.js for `people`, and
// useSlackChannels.js for `slackChannels`.
// Tabs only render after an error is ruled out (RepoLayout shows it instead).
export function useRepoReport() {
  return useOutletContext();
}
