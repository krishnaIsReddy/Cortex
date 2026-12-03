"""Endpoints that serve ownership risk to the dashboard.

  GET    /api/repos                          -> list of ingested repos
  GET    /api/repos/overview                 -> portfolio risk rows (?ids=...)
  GET    /api/repos/{repo_id}/risk-report    -> repo details + per-file risk
  GET    /api/repos/{repo_id}/modules        -> per-directory risk, riskiest 
  GET    /api/repos/{repo_id}/file-detail    -> one file's authors + commits (?path=...)
  GET    /api/repos/{repo_id}/report.pdf     -> the printable risk report as a PDF
  DELETE /api/repos/{repo_id}                -> remove a repo (signed-in users only)

Ingesting a repo is still POST /repos (see repos.py).

The GET endpoints don't require sign-in because only public repos can be
ingested so far. Before private repos are supported, they must check that the
user has access to the repo.
"""

import datetime
import re
import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps.auth import get_current_user
from src.api.schemas.risk import (
    FileCommitOut,
    FileDetail,
    ModuleReport,
    RepoDetails,
    RepoRiskOverview,
    RepoSummary,
    RiskReport,
)
from src.db.models.repo import Repo
from src.db.repositories.risk_repository import (
    count_file_commits,
    delete_repo,
    get_contributions,
    get_file_history,
    get_repo,
    get_repo_stats,
    list_repos,
)
from src.db.repositories.trend_repository import (
    get_commits_per_month,
    get_monthly_contributions,
    get_monthly_last_changes,
)
from src.db.session import get_db
from src.services.report.pdf import PdfRenderFailed, PdfRendererUnavailable, render_report_pdf
from src.services.scoring.modules import score_modules
from src.services.scoring.overview import build_overview_metrics
from src.services.scoring.ownership import HALF_LIFE_DAYS, normalize_path, score_files
from src.services.scoring.trend import score_trend

router = APIRouter(prefix="/api/repos", tags=["risk"])

# The drill-down lists this many of a file's most recent commits.
MAX_DETAIL_COMMITS = 50


def repo_display_name(url: str) -> str:
    """Turn "https://github.com/owner/repo(.git)" into "owner/repo"."""
    path = url.rstrip("/").removesuffix(".git")
    return "/".join(path.split("/")[-2:])


def report_filename(repo_name: str, today: datetime.date | None = None) -> str:
    """e.g. "cortex-tartley-colorama-risk-report-2026-11-29.pdf".

    Keep in sync with reportFileName() in the frontend's reportData.js.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", repo_name.lower()).strip("-")
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    return f"cortex-{slug}-risk-report-{today.isoformat()}.pdf"


def to_summary(repo: Repo) -> RepoSummary:
    return RepoSummary(
        id=repo.id,
        name=repo_display_name(repo.url),
        url=repo.url,
        analyzed_at=repo.last_synced_at,
    )


def _parse_overview_ids(ids: str | None) -> set[uuid.UUID] | None:
    """Parse a comma-separated list of repo UUIDs. None means "all repos"."""
    if ids is None or ids.strip() == "":
        return None

    parsed: set[uuid.UUID] = set()
    for part in ids.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            parsed.add(uuid.UUID(part))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail=f"Invalid repository id: {part}"
            ) from exc
    return parsed


async def _repo_overview_row(db: AsyncSession, repo: Repo) -> RepoRiskOverview:
    """Score one repo's files + trend and return a portfolio table row."""
    files = score_files(await get_contributions(db, repo.id))
    trend_points = score_trend(
        await get_monthly_contributions(db, repo.id, since=None),
        await get_monthly_last_changes(db, repo.id, since=None),
        await get_commits_per_month(db, repo.id, since=None),
    )
    metrics = build_overview_metrics(files, trend_points)
    return RepoRiskOverview(
        id=repo.id,
        name=repo_display_name(repo.url),
        url=repo.url,
        analyzed_at=repo.last_synced_at,
        file_count=metrics.file_count,
        high_risk_file_count=metrics.high_risk_file_count,
        high_risk_share=round(metrics.high_risk_share, 4),
        single_owner_high_risk_count=metrics.single_owner_high_risk_count,
        high_risk_changed_recent_count=metrics.high_risk_changed_recent_count,
        worst_file_path=metrics.worst_file_path,
        worst_file_score=(
            None if metrics.worst_file_score is None else round(metrics.worst_file_score, 4)
        ),
        trend_delta=(
            None if metrics.trend_delta is None else round(metrics.trend_delta, 4)
        ),
        trend_direction=metrics.trend_direction,
    )


@router.get("", response_model=list[RepoSummary])
async def get_repos(db: AsyncSession = Depends(get_db)) -> list[RepoSummary]:
    """List every ingested repo, most recently analyzed first."""
    return [to_summary(repo) for repo in await list_repos(db)]


@router.get("/overview", response_model=list[RepoRiskOverview])
async def get_repos_overview(
    ids: str | None = Query(
        default=None,
        description="Comma-separated repo UUIDs to include (default: all).",
    ),
    db: AsyncSession = Depends(get_db),
) -> list[RepoRiskOverview]:
    """Portfolio rows: high-risk %, counts, single-owner hotspots, and trend.

    Static path registered before /{repo_id}/... so "overview" is not parsed
    as a UUID. Unknown ids in `ids` are skipped.
    """
    wanted = _parse_overview_ids(ids)
    repos = await list_repos(db)
    if wanted is not None:
        repos = [repo for repo in repos if repo.id in wanted]

    rows = [await _repo_overview_row(db, repo) for repo in repos]
    # Riskiest share first so the table is useful before the UI sorts.
    rows.sort(
        key=lambda row: (row.high_risk_share, row.high_risk_file_count),
        reverse=True,
    )
    return rows


@router.get("/{repo_id}/risk-report", response_model=RiskReport)
async def get_risk_report(repo_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> RiskReport:
    """Score every file in the repo and return the dashboard's report.

    Scores are computed on each request from the stored history (fast enough
    for the demo; they could be cached or stored later).
    """
    repo = await get_repo(db, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    commit_count, contributor_count = await get_repo_stats(db, repo_id)
    files = score_files(await get_contributions(db, repo_id))

    return RiskReport(
        repo=RepoDetails(
            **to_summary(repo).model_dump(),
            branch=None,
            commit_count=commit_count,
            contributor_count=contributor_count,
        ),
        half_life_days=HALF_LIFE_DAYS,
        # Scoring results use the same field names, so asdict() converts them
        # (including the nested author shares) straight into the response model.
        files=[asdict(file) for file in files],
    )


@router.get("/{repo_id}/modules", response_model=ModuleReport)
async def get_module_report(repo_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ModuleReport:
    """Score every directory in the repo as one unit, riskiest first.

    This is not a summary of the per-file scores: the contributions are pooled
    across each directory and scored once, so a module owned by one person
    reads as risky even when no single file does. See services/scoring/modules.
    """
    repo = await get_repo(db, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    return ModuleReport(
        repo=to_summary(repo),
        half_life_days=HALF_LIFE_DAYS,
        modules=[asdict(module) for module in score_modules(await get_contributions(db, repo_id))],
    )


@router.get("/{repo_id}/file-detail", response_model=FileDetail)
async def get_file_detail(
    repo_id: uuid.UUID,
    path: str = Query(description='File path from the risk report, e.g. "src/api/auth.py"'),
    db: AsyncSession = Depends(get_db),
) -> FileDetail:
    """Score one file and list its recent commits, for the dashboard's drill-down.

    The path is a query parameter because file paths contain "/".
    """
    if await get_repo(db, repo_id) is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    path = normalize_path(path)
    # Score the whole repo, exactly like the risk report, rather than this file
    # alone. Shares would match either way, but an author's display name is
    # picked across every file, so this keeps the names identical too.
    scored = next(
        (file for file in score_files(await get_contributions(db, repo_id)) if file.path == path),
        None,
    )
    if scored is None:
        # Never seen, deleted, or not scored (e.g. a lock file or binary file).
        raise HTTPException(status_code=404, detail="File not found in this repository")

    history = await get_file_history(db, repo_id, path, limit=MAX_DETAIL_COMMITS)

    return FileDetail(
        **asdict(scored),
        half_life_days=HALF_LIFE_DAYS,
        commit_count=await count_file_commits(db, repo_id, path),
        commits=[
            FileCommitOut(
                sha=commit.sha,
                author_name=commit.author_name,
                committed_at=commit.committed_at,
                summary=commit.message.splitlines()[0] if commit.message else "",
                change_type=commit.change_type,
                lines_added=commit.lines_added,
                lines_removed=commit.lines_removed,
            )
            for commit in history
        ],
    )


@router.get(
    "/{repo_id}/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def get_report_pdf(repo_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    """Download the repo's printable risk report as a PDF.

    Headless Chromium prints the frontend's report page (see
    src/services/report/pdf.py), so the frontend must be reachable at
    FRONTEND_URL. 503 means PDF export isn't set up on this server (Playwright
    or Chromium missing); the frontend then falls back to the browser's print
    dialog.
    """
    repo = await get_repo(db, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    name = repo_display_name(repo.url)
    try:
        pdf = await render_report_pdf(repo_id, name)
    except PdfRendererUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="PDF export isn't set up on this server. Run `python -m playwright install chromium`.",
        ) from exc
    except PdfRenderFailed as exc:
        raise HTTPException(status_code=502, detail=f"Could not render the PDF: {exc}") from exc

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{report_filename(name)}"'},
    )


@router.delete("/{repo_id}", status_code=204)
async def remove_repo(
    repo_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a repo and all of its ingested history. Requires sign-in.

    The local clone in repos/ is kept, so re-analyzing it later is faster.
    """
    if not await delete_repo(db, repo_id):
        raise HTTPException(status_code=404, detail="Repository not found")
