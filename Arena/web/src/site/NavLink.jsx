import { useArena } from "../lib/arena.jsx";
import { LineIcon } from "../ui/Icon.jsx";
import { ExternalLink } from "../ui/links.jsx";

// A link of the header or the phone menu, marked when it is to the page being read.
export default function NavLink({ link, ...rest }) {
  const { route } = useArena();
  if (!link.external) {
    const current = link.href === `#${route.area}` ? "page" : undefined;
    return <a href={link.href} aria-current={current} {...rest}>{link.label}</a>;
  }
  return (
    <ExternalLink href={link.href} {...rest}>
      <span className="nav-title">{link.label}<LineIcon name="out" size={16} className="nav-out" /></span>
      <span className="nav-sub">{link.note}</span>
    </ExternalLink>
  );
}
