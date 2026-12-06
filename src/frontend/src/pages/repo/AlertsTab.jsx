// Alerts tab: the Slack channels that are connected to this repo's files, and a form to add one.
// Signed-in users only; anyone signed in can add a channel, and only whoever added a channel can remove it.
import AddSlackChannelForm from "../../components/alerts/AddSlackChannelForm.jsx";
import SlackChannelList from "../../components/alerts/SlackChannelList.jsx";
import TabSkeleton from "../../components/layout/TabSkeleton.jsx";
import { LOGIN_URL } from "../../services/authApi.js";
import { isLiveRepoId } from "../../services/riskApi.js";
import { useRepoReport } from "./useRepoReport.js";

export default function AlertsTab() {
  // Loaded by RepoLayout, which also flags failing channels in the sidebar.
  const { repoId, slackChannels } = useRepoReport();
  const live = isLiveRepoId(repoId);
  const { channels, loading, error, reload } = slackChannels;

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
        <SlackChannelList repoId={repoId} channels={channels} onChange={reload} />
        <AddSlackChannelForm repoId={repoId} onAdded={reload} />
      </>
    );
  }

  return (
    <section className="alerts-tab" aria-labelledby="alerts-title">
      <header className="dashboard__header">
        <h2 id="alerts-title" className="dashboard__title">Slack alerts</h2>
        <p className="dashboard__subtitle">
          Every night, Cortex checks this repository for new commits and posts to these
          channels when files newly become high-risk. Nothing is posted when nothing changed.
        </p>
      </header>
      {content}
    </section>
  );
}
