"""Render a repo's risk report to PDF with headless Chromium.

The report's layout lives in one place: the frontend's printable report page
(src/frontend/src/pages/ReportPage.jsx). This module opens that page in
headless Chromium and prints it, so the downloaded PDF matches what the
browser's own "Save as PDF" produces.

Design notes:
- Playwright's *sync* API runs in a worker thread (render_report_pdf wraps it
  with asyncio.to_thread). The report page fetches its data from this same
  backend while it renders, so the event loop must stay free to answer; and a
  thread sidesteps the Windows event-loop limits on starting subprocesses.
- Playwright is imported lazily, so the API starts (and everything except
  PDF export works) when it isn't installed.
- At most MAX_CONCURRENT_RENDERS run at once; each launches its own browser,
  which costs about a second but can't leak state between requests.
"""

from __future__ import annotations

import asyncio
import html
import logging
import threading
import uuid

from src.api.deps.config import settings

logger = logging.getLogger(__name__)

MAX_CONCURRENT_RENDERS = 2

# How long to wait for the report page to load its data and mark itself
# ready, and for a free render slot.
READY_TIMEOUT_MS = 30_000
SLOT_TIMEOUT_S = 60

_render_slots = threading.BoundedSemaphore(MAX_CONCURRENT_RENDERS)


class PdfRendererUnavailable(RuntimeError):
    """Playwright or its Chromium build isn't installed on this server."""


class PdfRenderFailed(RuntimeError):
    """The report page didn't load or couldn't be printed."""


def report_page_url(repo_id: uuid.UUID) -> str:
    """The frontend URL Chromium prints. Built only from settings + a UUID."""
    return f"{settings.frontend_url.rstrip('/')}/repos/{repo_id}/report?pdf=1"


def _footer_template(repo_name: str) -> str:
    # Chromium fills the pageNumber/totalPages spans. Header/footer templates
    # don't inherit page styles, so the font is set inline.
    return (
        '<div style="width:100%; padding:0 14mm; font-size:8px; color:#777;'
        ' font-family:system-ui, sans-serif; display:flex; justify-content:space-between;">'
        f"<span>Cortex · {html.escape(repo_name)} · Bus-factor risk report</span>"
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>'
        "</div>"
    )


# Browsers to try, in order: Playwright's own Chromium (after
# `python -m playwright install chromium`), then Chrome or Edge if installed,
# so most machines need no extra download.
BROWSER_CHANNELS = (None, "chrome", "msedge")


def _launch_browser(playwright, playwright_error: type[Exception]):
    first_error = None
    for channel in BROWSER_CHANNELS:
        try:
            return playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
        except playwright_error as exc:
            first_error = first_error or exc
    # Usually "Executable doesn't exist": no Chromium, Chrome or Edge found.
    raise PdfRendererUnavailable(str(first_error).splitlines()[0]) from first_error


def _render_sync(repo_id: uuid.UUID, repo_name: str) -> bytes:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise PdfRendererUnavailable("Playwright is not installed") from exc

    if not _render_slots.acquire(timeout=SLOT_TIMEOUT_S):
        raise PdfRenderFailed("Too many PDF exports in progress; try again shortly")

    try:
        with sync_playwright() as playwright:
            browser = _launch_browser(playwright, PlaywrightError)

            try:
                page = browser.new_page()
                page_errors: list[str] = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))

                page.goto(report_page_url(repo_id), wait_until="domcontentloaded")
                try:
                    page.wait_for_selector('[data-report-ready="true"]', timeout=READY_TIMEOUT_MS)
                except PlaywrightError as exc:
                    detail = page_errors[0] if page_errors else "the report page never finished loading"
                    raise PdfRenderFailed(f"Report page not ready: {detail}") from exc

                page.emulate_media(media="print")
                return page.pdf(
                    format="A4",
                    print_background=True,
                    display_header_footer=True,
                    header_template="<span></span>",
                    footer_template=_footer_template(repo_name),
                    # Matches @page in report.css, with room for the footer.
                    margin={"top": "14mm", "right": "14mm", "bottom": "18mm", "left": "14mm"},
                )
            finally:
                browser.close()
    except (PdfRendererUnavailable, PdfRenderFailed):
        raise
    except PlaywrightError as exc:
        # e.g. the frontend isn't running at FRONTEND_URL (net::ERR_CONNECTION_REFUSED).
        raise PdfRenderFailed(str(exc).splitlines()[0]) from exc
    finally:
        _render_slots.release()


async def render_report_pdf(repo_id: uuid.UUID, repo_name: str) -> bytes:
    """Return the report for `repo_id` as PDF bytes.

    Raises PdfRendererUnavailable when Playwright/Chromium isn't installed,
    and PdfRenderFailed when the page can't be loaded or printed.
    """
    logger.info("Rendering PDF report for repo %s", repo_id)
    return await asyncio.to_thread(_render_sync, repo_id, repo_name)
