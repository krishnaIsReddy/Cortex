from src.services.scoring.ownership import FileOwnership

# Slack allows 50 blocks per message; keep digests short and readable
MAX_FILES_SHOWN = 10

# The "now watching" message only previews the riskiest few files
BASELINE_FILES_SHOWN = 3

def repo_display_name(repo_url: str) -> str:
    """Turn a repo URL into "owner/repo" (e.g. https://github.com/a/b.git -> a/b)"""
    path = repo_url.rstrip("/").removesuffix(".git")
    return "/".join(path.split("/")[-2:])

def _escape(text: str) -> str:
    """Escape the characters Slack treats as control characters in message text"""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"

def _file_blocks(files: list[FileOwnership], limit: int) -> list[dict]:
    """One section per file (riskiest first, up to `limit`), then "…and N more"."""
    blocks = []
    for risk in files[:limit]:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"`{_escape(risk.path)}`\n"
                    f"Risk {risk.risk_score:.0%} · *{_escape(risk.top_author)}* "
                    f"owns {risk.top_author_share:.0%} of lines"
                ),
            },
        })
    hidden = len(files) - limit
    if hidden > 0:
        blocks.append({
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"…and {hidden} more"}],
        })
    return blocks

def format_digest(repo_name: str, files: list[FileOwnership]) -> dict:
    """Build a Slack Block Kit message listing files that became high-risk"""
    count = _plural(len(files), "file")
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"{count} became high-risk"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"Repo: *{_escape(repo_name)}*"}},
        {"type": "divider"},
        *_file_blocks(files, MAX_FILES_SHOWN),
    ]

    # "text" is the fallback shown in notifications and by clients that can't render blocks
    return {"text": f"Cortex: {count} in {_escape(repo_name)} became high-risk", "blocks": blocks}

def format_baseline(repo_name: str, high_risk_files: list[FileOwnership], file_count: int) -> dict:
    """Build the first message for a repo: Cortex is now watching it, how many
    files are high-risk today, and the riskiest few. Later digests only list
    files that newly become high-risk."""
    if high_risk_files:
        summary = (
            f"*{len(high_risk_files)} of {_plural(file_count, 'file')}* are high-risk right now. "
            "The riskiest:"
        )
        fallback = f"{len(high_risk_files)} of {_plural(file_count, 'file')} are high-risk"
    else:
        summary = f"No files are high-risk right now ({_plural(file_count, 'file')} scored)."
        fallback = "no files are high-risk"

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Cortex is now watching a repo"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"Repo: *{_escape(repo_name)}*\n{summary}"}},
        *_file_blocks(high_risk_files, BASELINE_FILES_SHOWN),
        {"type": "divider"},
        {
            "type": "context",
            "elements": [{
                "type": "mrkdwn",
                "text": "From now on, this channel gets a message when a file newly becomes high-risk.",
            }],
        },
    ]
    return {"text": f"Cortex is now watching {_escape(repo_name)}: {fallback}", "blocks": blocks}

def format_test_message(repo_name: str) -> dict:
    """Build a short message that checks a channel's webhook works"""
    text = f"Test from Cortex: risk alerts for *{_escape(repo_name)}* are posted to this channel."
    return {
        "text": f"Test from Cortex: risk alerts for {_escape(repo_name)} are posted to this channel.",
        "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": text}}],
    }
