// The Slack channels that get a repo's alerts: each one's delivery status, a
// test-message button, and Remove for the channels the signed-in user added.
// `onChange` is called after a channel is removed or tested, to reload the list.
import { useState } from "react";
import "./alerts.css";
import { formatDate, formatRelative, pluralize } from "../dashboard/format.js";
import { removeSlackChannel, testSlackChannel } from "../../services/alertsApi.js";

export default function SlackChannelList({ repoId, channels, onChange }) {
  const [removingId, setRemovingId] = useState(null);
  const [removeError, setRemoveError] = useState(null);
  const [testingId, setTestingId] = useState(null);
  // The outcome of the latest test, by channel id. Either "delivered" or an error message.
  const [testResults, setTestResults] = useState({});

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
      console.error(`SlackChannelList: removing channel ${channel.id} failed`, err);
      setRemoveError(`Could not remove ${channel.channelLabel}: ${err.detail ?? err.message}`);
    } finally {
      setRemovingId(null);
    }
  };

  const sendTest = async (channel) => {
    setTestingId(channel.id);
    try {
      const updated = await testSlackChannel(repoId, channel.id);
      setTestResults((results) => ({
        ...results,
        [channel.id]: updated.failureCount === 0 ? "delivered" : updated.lastError,
      }));
      onChange(); // refresh every channel's status, and the sidebar's count
    } catch (err) {
      console.error(`SlackChannelList: test message to channel ${channel.id} failed`, err);
      setTestResults((results) => ({ ...results, [channel.id]: err.detail ?? err.message }));
    } finally {
      setTestingId(null);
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
              <DeliveryStatus channel={channel} testResult={testResults[channel.id]} />
            </div>
            <div className="alert-channels__actions">
              <button
                type="button"
                className="button"
                onClick={() => sendTest(channel)}
                disabled={testingId === channel.id}
              >
                {testingId === channel.id ? "Sending…" : "Send test message"}
              </button>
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
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

// Whether the channel's messages are getting through.
function DeliveryStatus({ channel, testResult }) {
  if (channel.failureCount > 0) {
    return (
      <div className="alert-channels__status alert-channels__status--failing">
        <p>
          <strong>Not delivering:</strong> {channel.lastError}.{" "}
          {pluralize(channel.failureCount, "message")} in a row failed, most recently{" "}
          <time dateTime={channel.lastFailedAt}>{formatRelative(channel.lastFailedAt)}</time>.
        </p>
        <p>
          If the channel or the Slack app was removed, create a new webhook, connect it
          above, and remove this one. Otherwise, fix it in Slack and send a test message.
        </p>
      </div>
    );
  }
  return (
    <span className="alert-channels__status">
      {testResult === "delivered" && "Test message delivered. "}
      {channel.lastDeliveredAt ? (
        <>
          Last message delivered{" "}
          <time dateTime={channel.lastDeliveredAt}>{formatRelative(channel.lastDeliveredAt)}</time>
        </>
      ) : (
        "No messages delivered yet"
      )}
      {testResult && testResult !== "delivered" && (
        <span className="alerts-tab__error"> Test failed: {testResult}</span>
      )}
    </span>
  );
}
