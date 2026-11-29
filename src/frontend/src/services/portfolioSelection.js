// Persists which live repos appear in the portfolio comparison table.
// Browser-local only (no server preference); keys are repo UUIDs.

const STORAGE_KEY = "cortex.portfolioRepoIds";

// Reads the saved UUID list, or null if nothing has been saved yet.
export function readPortfolioSelection() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) return null;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return null;
    return parsed.filter((id) => typeof id === "string");
  } catch {
    return null;
  }
}

export function writePortfolioSelection(ids) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify([...ids]));
}

// Drop IDs that are no longer in the live list. When nothing was saved yet,
// select every current live repo (first-visit default).
export function reconcilePortfolioSelection(liveRepos, savedIds = readPortfolioSelection()) {
  const liveIds = liveRepos.map((repo) => repo.id);
  const liveSet = new Set(liveIds);

  if (savedIds === null) {
    return liveIds;
  }

  return savedIds.filter((id) => liveSet.has(id));
}

export function addToPortfolioSelection(repoId, currentIds) {
  if (currentIds.includes(repoId)) return currentIds;
  return [...currentIds, repoId];
}

export function removeFromPortfolioSelection(repoId, currentIds) {
  return currentIds.filter((id) => id !== repoId);
}

export function setPortfolioSelection(ids) {
  writePortfolioSelection(ids);
  return ids;
}
