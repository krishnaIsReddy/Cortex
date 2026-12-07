import httpx
import respx

from src.services.alerting.notifiers.slack import SlackNotifier

URL = "https://hooks.slack.com/services/T000/B000/XXXX"

@respx.mock
def test_send_succeeds():
    route = respx.post(URL).mock(return_value=httpx.Response(200, text="ok"))

    result = SlackNotifier().send(URL, {"text": "hi"})

    assert result.ok and result.error is None
    assert route.called

@respx.mock
def test_slack_errors_are_explained():
    for status, body, expected in [
        (404, "no_service", "the webhook was removed, or the Slack app was uninstalled (HTTP 404)"),
        (404, "channel_not_found", "the channel no longer exists (HTTP 404)"),
        (410, "channel_is_archived", "the channel is archived (HTTP 410)"),
        (500, "something_new", 'Slack answered "something_new" (HTTP 500)'),
        (400, "", "Slack refused it (HTTP 400)"),
    ]:
        respx.post(URL).mock(return_value=httpx.Response(status, text=body))

        result = SlackNotifier().send(URL, {"text": "hi"})

        assert not result.ok
        assert result.error == expected

@respx.mock
def test_network_error_is_explained():
    respx.post(URL).mock(side_effect=httpx.ConnectError("boom"))

    result = SlackNotifier().send(URL, {"text": "hi"})

    assert not result
    assert result.error == "Slack couldn't be reached (ConnectError)"

@respx.mock
def test_result_works_in_if_statements():
    respx.post(URL).mock(return_value=httpx.Response(200, text="ok"))

    assert SlackNotifier().send(URL, {"text": "hi"})  # e.g. send_test_alert.py's `if not ...send(...)`
