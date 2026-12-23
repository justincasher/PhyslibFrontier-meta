import { useArena } from "../lib/arena.jsx";
import Dialog from "../ui/Dialog.jsx";

// Says what the GitHub account is for before leaving for GitHub, which comes back to `signIn`.
export default function SignInDialog() {
  const { signIn, closeSignIn } = useArena();
  return (
    <Dialog id="access-dialog" open={signIn !== null} onClose={closeSignIn} title="Sign in with GitHub" titleId="access-heading"
      closeLabel="Close sign-in" aria-describedby="access-description">
      <p id="access-description">
        {signIn === "#mine/reviewer-keys" ? "Use your GitHub account to add a reviewer key and help review changes to PhyslibFrontier."
          : "Use your GitHub account to propose a goal, vote or comment. Reading is open to everyone."}
      </p>
      <a className="button primary" href={`/auth/github/start?return=${encodeURIComponent(signIn || "")}`}>Continue to GitHub</a>
    </Dialog>
  );
}
