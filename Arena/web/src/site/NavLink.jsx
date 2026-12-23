import { useArena } from "../lib/arena.jsx";
import { LineIcon } from "../ui/Icon.jsx";
import { ExternalLink } from "../ui/links.jsx";

// A link of the header or the phone menu, marked when it is to the page being read.
export default function NavLink({ link, onClick, ...rest }) {
  const { route } = useArena();
  if (!link.external) {
    const current = link.href === `#${route.area}` ? "page" : undefined;
    // The page being read, chosen again, goes back to its top.
    const follow = (event) => {
      if (window.location.hash === link.href) window.scrollTo(0, 0);
      onClick?.(event);
    };
    return (
      <a href={link.href} aria-current={current} aria-label={link.count ? `${link.label}: ${link.count} waiting for you` : undefined} onClick={follow} {...rest}>
        {link.label}{link.count > 0 && <span className="nav-count">{link.count}</span>}
      </a>
    );
  }
  return (
    <ExternalLink href={link.href} onClick={onClick} {...rest}>
      <span className="nav-title">{link.label}<LineIcon name="out" size={16} className="nav-out" /></span>
      <span className="nav-sub">{link.note}</span>
    </ExternalLink>
  );
}
