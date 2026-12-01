// Alerts tab: the Slack channels that are connected to this repo's files, and a form to add one.
// Signed-in users only; anyone signed in can add a channel, and only whoever added a channel can remove it.
import { useState } from "react";
import "./alertsTab.css";
import { formatDate } from "../../components/dashboard/format.js";
import TabSkeleton from "../../components/layout/TabSkeleton.jsx";
import { useSlackChannels } from "../../hooks/useSlackChannels.js";
import { addSlackChannel, removeSlackChannel } from "../../services/alertsApi.js";
import { LOGIN_URL } from "../../services/authApi.js";
import { isLiveRepoId } from "../../services/riskApi.js";
import { useRepoReport } from "./useRepoReport.js";

const SLACK_WEBHOOK_HELP_URL = "https://api.slack.com/messaging/webhooks";

export default function AlertsTab() {
  const { repoId } = useRepoReport();
  const live = isLiveRepoId(repoId);
  const { channels, loading, error, reload } = useSlackChannels(live ? repoId : null);

  let content;
  if (!live) {
    content = (
      <p className="state-message">
        Slack alerts are for analyzed repositories, not sample data.
      </p>
    );
  } else if (loading) {
    content = <TabSkeleton label="Loading Slack channels" />;
  } else if (error?.status === 401) {
    content = (
      <p className="state-message">
        <span>
          <a href={LOGIN_URL}>Sign in with GitHub</a> to set up Slack alerts for this repository.
        </span>
      </p>
    );
  } else if (error) {
    content = (
      <div className="state-message state-message--error" role="alert">
        <p>Could not load Slack channels: {error.message}</p>
        <button type="button" className="button" onClick={reload}>
          Retry
        </button>
      </div>
    );
  } else {
    content = (
      <>
        <ChannelList repoId={repoId} channels={channels} onChange={reload} />
        <AddChannelForm repoId={repoId} onAdded={reload} />
      </>
    );
  }

  return (
    <section className="alerts-tab" aria-labelledby="alerts-title">
      <header className="dashboard__header">
        <h2 id="alerts-title" className="dashboard__title">Slack alerts</h2>
        <p className="dashboard__subtitle">
          After each analysis, Cortex posts to these channels when files newly become
          high-risk.
        </p>
      </header>
      {content}
    </section>
  );
}

function ChannelList({ repoId, channels, onChange }) {
  const [removingId, setRemovingId] = useState(null);
  const [removeError, setRemoveError] = useState(null);

  if (channels.length === 0) {
    return <p className="state-message">No channels get this repository's alerts yet.</p>;
  }

  const remove = async (channel) => {
    if (!window.confirm(`Stop sending this repository's alerts to ${channel.channelLabel}?`)) return;
    setRemovingId(channel.id);
    setRemoveError(null);
    try {
      await removeSlackChannel(repoId, channel.id);
      onChange();
    } catch (err) {
      console.error(`AlertsTab: removing channel ${channel.id} failed`, err);
      setRemoveError(`Could not remove ${channel.channelLabel}: ${err.detail ?? err.message}`);
    } finally {
      setRemovingId(null);
    }
  };

  return (
    <>
      {removeError && (
        <p className="alerts-tab__error" role="alert">
          {removeError}
        </p>
      )}
      <ul className="alert-channels">
        {channels.map((channel) => (
          <li key={channel.id} className="alert-channels__item">
            <div className="alert-channels__info">
              <strong>{channel.channelLabel}</strong>
              <code className="alert-channels__webhook">{channel.webhook}</code>
              <span className="alert-channels__meta">
                Added by {channel.createdBy} on{" "}
                <time dateTime={channel.createdAt}>{formatDate(channel.createdAt)}</time>
              </span>
            </div>
            {channel.canRemove && (
              <button
                type="button"
                className="button"
                onClick={() => remove(channel)}
                disabled={removingId === channel.id}
              >
                {removingId === channel.id ? "Removing…" : "Remove"}
              </button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function AddChannelForm({ repoId, onAdded }) {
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
      console.error("AlertsTab: adding a Slack channel failed", err);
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
