import { useArena } from "./lib/arena.jsx";
import AboutPage from "./pages/about/AboutPage.jsx";
import ProposePage from "./pages/about/ProposePage.jsx";
import WriterPage from "./pages/about/WriterPage.jsx";
import BehaviourPage from "./pages/behaviour/BehaviourPage.jsx";
import EntryPage from "./pages/entry/EntryPage.jsx";
import GoalsPage from "./pages/goals/GoalsPage.jsx";
import HomePage from "./pages/home/HomePage.jsx";
import MaintainerPage from "./pages/maintainer/MaintainerPage.jsx";
import ModeratePage from "./pages/moderate/ModeratePage.jsx";
import ProfilePage from "./pages/profile/ProfilePage.jsx";
import HandbooksPage from "./pages/reviewing/HandbooksPage.jsx";
import ReviewingPage from "./pages/reviewing/ReviewingPage.jsx";
import SubmitDialog from "./pages/submit/SubmitDialog.jsx";
import TechnicalPage from "./pages/technical/TechnicalPage.jsx";
import WorkflowPage from "./pages/workflow/WorkflowPage.jsx";
import Footer from "./site/Footer.jsx";
import Header from "./site/Header.jsx";
import SignInDialog from "./site/SignInDialog.jsx";

const PAGES = {
  home: HomePage,
  goals: GoalsPage,
  workflow: WorkflowPage,
  entry: EntryPage,
  about: AboutPage,
  propose: ProposePage,
  writer: WriterPage,
  reviewing: ReviewingPage,
  handbooks: HandbooksPage,
  technical: TechnicalPage,
  behaviour: BehaviourPage,
  mine: ProfilePage,
  maintainer: MaintainerPage,
  moderate: ModeratePage,
};

export default function App() {
  const { ready, route, notice } = useArena();
  const Page = PAGES[route.page];
  return (
    <>
      <div className="experimental-banner" data-tone="dark" role="note">
        <p className="site-frame"><strong>Experimental.</strong> PhyslibArena is an early-stage experiment. Features may change or break without notice.</p>
      </div>
      <Header />
      <main className="site-frame arena-main">
        <p className="notice" role="status" hidden={!notice}>{notice}</p>
        {/* Pages other than the home page show what the reader may do, so they wait to know who it is. */}
        {(ready || route.page === "home") && <Page route={route} />}
      </main>
      <Footer />
      <SubmitDialog />
      <SignInDialog />
    </>
  );
}
