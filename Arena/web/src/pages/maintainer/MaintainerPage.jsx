import { useCallback } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { useLoad } from "../../lib/useLoad.js";
import AllKeys from "./AllKeys.jsx";
import People from "./People.jsx";
import Proposals from "./Proposals.jsx";
import { NeedsPerson, SentBack } from "./StuckChanges.jsx";

// What waits for a maintainer, the people the Arena knows of, and their reviewer keys.
export default function MaintainerPage() {
  const { state: { user }, setNotice, setWaiting } = useArena();
  const load = useCallback(async () => {
    const { submissions, stuck = [], needs_person: needsPerson = [], can_approve: canApprove } = await api("/api/submissions/pending");
    setWaiting({ proposals: submissions.length, stuck: stuck.length, needs_person: needsPerson.filter((change) => !change.asked).length });
    return { submissions, stuck, needsPerson, canApprove };
  }, [setWaiting]);
  const { data, reload } = useLoad("maintainer", load);
  // Posts what a maintainer decided, says what came of it, and looks again.
  const act = async (path, body, words) => {
    try {
      setNotice(words(await api(path, body)));
      await reload();
    } catch (error) {
      setNotice(error.message);
    }
  };
  return (
    <section data-view="maintainer" aria-labelledby="maintainer-title">
      <h1 id="maintainer-title" className="view-title">Maintainer</h1>
      <p className="view-lead">What is waiting for you, the people the Arena knows of, and the reviewer keys they have added.</p>
      {data && !data.canApprove && <p className="notice">The Arena has no Gerrit account set up, so approving, reviewing again and withdrawing are turned off. Rejecting still works.</p>}
      {data && <Proposals submissions={data.submissions} canApprove={data.canApprove} act={act} />}
      {data && <SentBack changes={data.stuck} canApprove={data.canApprove} act={act} />}
      {data && <NeedsPerson changes={data.needsPerson} act={act} />}
      {user?.maintainer && <People />}
      {user?.maintainer && <AllKeys />}
    </section>
  );
}
