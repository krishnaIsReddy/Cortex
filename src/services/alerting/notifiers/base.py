from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass(frozen=True)
class SendResult:
    """Whether a message was delivered, and if not, why (in words a user can act on).
    Truthy when delivered, so `if not notifier.send(...)` still works."""
    ok: bool
    error: str | None = None

    def __bool__(self) -> bool:
        return self.ok

class Notifier(ABC):
    """Abstract class for an alert notifier (e.g. a Slack bot or Email client)"""
    @abstractmethod
    def send(self, destination: str, message: dict) -> SendResult:
        """Send a message to a destination (e.g. a WebHook URL)."""
