import { useEffect, useRef, useState } from "react";
import { useArena } from "../lib/arena.jsx";
import { LineIcon } from "../ui/Icon.jsx";
import NavLink from "./NavLink.jsx";

const hasPointer = () => window.matchMedia("(hover: hover) and (pointer: fine)").matches;

// Which menu is open, by its label. Pointing at a tab, or clicking it, opens its links in a panel
// under it. Escape, a click elsewhere, leaving the tab and its panel, or changing page closes it.
export function useMenus(header) {
  const { route } = useArena();
  const [open, setOpen] = useState(null);
  const timer = useRef(0);

  useEffect(() => setOpen(null), [route]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => event.key === "Escape" && setOpen(null);
    const onClick = (event) => !header.current.contains(event.target) && setOpen(null);
    document.addEventListener("keydown", onKey);
    document.addEventListener("click", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("click", onClick);
    };
  }, [open, header]);
  useEffect(() => () => clearTimeout(timer.current), []);

  return {
    open,
    setOpen,
    point: (label) => {
      clearTimeout(timer.current);
      if (hasPointer()) setOpen(label);
    },
    // With a mouse, the tab opened on pointing at it, so a click keeps it open.
    press: (label) => setOpen((now) => (now === label && !hasPointer() ? null : label)),
    leave: () => { if (hasPointer()) timer.current = setTimeout(() => setOpen(null), 180); },
    stay: () => clearTimeout(timer.current),
  };
}

function Menu({ item, menus }) {
  const { route } = useArena();
  const open = menus.open === item.label;
  const current = item.also === route.area || item.links.some((link) => link.href === `#${route.area}`);
  const onPress = (event) => {
    event.preventDefault();   // the state says whether it is open, not the browser
    menus.press(item.label);
  };
  return (
    <details className={`nav-menu${current ? " current" : ""}`} open={open} onMouseLeave={menus.leave}>
      <summary className="site-nav-type" onMouseEnter={() => menus.point(item.label)} onClick={onPress}>{item.label}<LineIcon name="forward" size={13} className="nav-chevron" /></summary>
      <div className="nav-menu-list" onMouseEnter={menus.stay}>
        {item.links.map((link) => <NavLink key={link.href} link={link} onClick={() => menus.setOpen(null)} />)}
      </div>
    </details>
  );
}

export default function HeaderMenus({ nav, menus }) {
  return (
    <nav className="arena-header-links" id="arena-nav" aria-label="Arena">
      {nav.map((item) => (item.links ? <Menu key={item.label} item={item} menus={menus} />
        : <NavLink key={item.label} link={item} className="site-nav-type" onMouseEnter={() => menus.point(null)} />))}
    </nav>
  );
}
