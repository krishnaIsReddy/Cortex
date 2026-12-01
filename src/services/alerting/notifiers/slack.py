import logging
import httpx

from .base import Notifier, SendResult

logger = logging.getLogger(__name__)

# Errors Slack returns for incoming webhooks, in words a user can act on.
# https://api.slack.com/messaging/webhooks#handling_errors
SLACK_ERRORS = {
    "no_service": "the webhook was removed, or the Slack app was uninstalled",
    "invalid_token": "the webhook's token is no longer valid",
    "channel_not_found": "the channel no longer exists",
    "channel_is_archived": "the channel is archived",
    "action_prohibited": "a Slack admin has restricted posting to this channel",
    "posting_to_general_channel_denied": "only admins can post to this channel",
    "too_many_attachments": "the message was too large",
}

class SlackNotifier(Notifier):
    """Notifier class for a Slack application"""
    def send(self, destination: str, message: dict) -> SendResult:
        try:
            res = httpx.post(destination, json=message, timeout=10)
            res.raise_for_status()
        except httpx.HTTPStatusError as err:
            # Logs Slack's answer, never the webhook URL (a secret).
            logger.error("Slack send failed: HTTP %s %s", err.response.status_code, err.response.text)
            code = err.response.text.strip()
            reason = SLACK_ERRORS.get(code, f'Slack answered "{code[:100]}"' if code else "Slack refused it")
            return SendResult(False, f"{reason} (HTTP {err.response.status_code})")
        except httpx.HTTPError as err:
            logger.error("Slack send failed: %s", type(err).__name__)
            return SendResult(False, f"Slack couldn't be reached ({type(err).__name__})")
        return SendResult(True)
