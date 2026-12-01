// Form for connecting a Slack channel to a repo by its incoming webhook. The
// backend sends the channel a first message and only saves it if that works.
// `onAdded` is called after a channel is connected, to reload the list.
import { useState } from "react";
import "./alerts.css";
import { addSlackChannel } from "../../services/alertsApi.js";

const SLACK_WEBHOOK_HELP_URL = "https://api.slack.com/messaging/webhooks";

export default function AddSlackChannelForm({ repoId, onAdded }) {
  const [channelLabel, setChannelLabel] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [working, setWorking] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setWorking(true);
    setStatus("");
    setError(null);
    try {
      const channel = await addSlackChannel(repoId, { webhookUrl, channelLabel });
      setStatus(`Connected ${channel.channelLabel}. Cortex sent it a first message.`);
      setChannelLabel("");
      setWebhookUrl("");
      onAdded();
    } catch (err) {
      console.error("AddSlackChannelForm: adding a Slack channel failed", err);
      setError(err.detail ?? err.message);
    } finally {
      setWorking(false);
    }
  };

  const incomplete = channelLabel.trim() === "" || webhookUrl.trim() === "";

  return (
    <form className="alert-form" onSubmit={handleSubmit}>
      <h3 className="alert-form__title">Add a channel</h3>
      <p className="alert-form__hint">
        In Slack, create an incoming webhook for the channel (
        <a href={SLACK_WEBHOOK_HELP_URL} target="_blank" rel="noreferrer">
          how to
        </a>
        ) and paste its URL here. Cortex sends the channel a summary of this repository
        right away to check if the webhook works.
      </p>

      <label className="alert-form__field">
        <span>Channel name</span>
        <input
          type="text"
          value={channelLabel}
          onChange={(event) => setChannelLabel(event.target.value)}
          placeholder="#backend-team"
          maxLength={80}
          disabled={working}
        />
      </label>

      <label className="alert-form__field">
        <span>Webhook URL</span>
        {/* Hidden like a password: anyone with this URL can post to the channel. */}
        <input
          type="password"
          value={webhookUrl}
          onChange={(event) => setWebhookUrl(event.target.value)}
          placeholder="https://hooks.slack.com/services/…"
          autoComplete="off"
          spellCheck={false}
          disabled={working}
        />
      </label>

      <button type="submit" className="button alert-form__submit" disabled={working || incomplete}>
        {working ? "Connecting…" : "Connect channel"}
      </button>

      <p className="alert-form__status" aria-live="polite">
        {status}
      </p>
      {error && (
        <p className="alerts-tab__error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
