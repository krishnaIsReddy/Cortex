// API client for a repo's Slack alert channels. Every call needs
// the user to be signed in; a signed-out request rejects with error.status 401.
import { fetchJson } from "./riskApi.js";

function channelsUrl(repoId) {
  return `/api/repos/${repoId}/slack-channels`;
}

// Returns a Promise of the channels that get the repo's alerts, oldest first:
//   [{ id, channelLabel, webhook, createdBy, createdAt, canRemove,
//      failureCount, lastError, lastFailedAt, lastDeliveredAt }]
// `webhook` is masked (its secret last part is hidden); `canRemove` is true
// for channels the signed-in user added. `failureCount` > 0 means messages
// aren't getting through, and `lastError` says why.
export function listSlackChannels(repoId) {
  return fetchJson(channelsUrl(repoId));
}

// Subscribes a channel by its incoming webhook. The backend sends the channel
// a "now watching" message first, and only saves it if Slack accepts it.
// Resolves to the new channel; rejects with the backend's reason otherwise
// (e.g. not a Slack webhook, already subscribed, Slack rejected the message).
export function addSlackChannel(repoId, { webhookUrl, channelLabel }) {
  return fetchJson(channelsUrl(repoId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ webhookUrl, channelLabel }),
  });
}

// Unsubscribes a channel. Only whoever added it can (others get a 403).
export function removeSlackChannel(repoId, channelId) {
  return fetchJson(`${channelsUrl(repoId)}/${channelId}`, { method: "DELETE" });
}

// Sends the channel a short test message, e.g. after fixing a broken webhook.
// Resolves to the channel with its updated delivery status, whether or not the
// message got through (check failureCount and lastError).
export function testSlackChannel(repoId, channelId) {
  return fetchJson(`${channelsUrl(repoId)}/${channelId}/test`, { method: "POST" });
}
