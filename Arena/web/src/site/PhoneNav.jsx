import { useEffect, useRef, useState } from "react";
import { LineIcon } from "../ui/Icon.jsx";
import NavLink from "./NavLink.jsx";
import Wordmark from "./Wordmark.jsx";

function Tabs({ nav, onChoose }) {
  return nav.map((item) => (item.links ? (
    <button key={item.label} type="button" className="phone-nav-item" onClick={() => onChoose(item)}>
      {item.label}<LineIcon name="forward" size={18} />
    </button>
  ) : <NavLink key={item.label} link={item} className="phone-nav-item" />));
}

function MenuLinks({ menu, onBack }) {
  return (
    <>
      <button type="button" className="phone-nav-back" aria-label="Back" onClick={onBack}><LineIcon name="back" size={18} /></button>
      <p className="phone-nav-label">{menu.label}</p>
      {menu.links.map((link) => <NavLink key={link.href} link={link} className="phone-nav-item" />)}
    </>
  );
}

// The phone menu: the header's tabs as a full-screen list, each menu opening in place.
export default function PhoneNav({ nav, onClose }) {
  const [menu, setMenu] = useState(null);
  const body = useRef(null);

  useEffect(() => { body.current.querySelector("a, button")?.focus(); }, [menu]);
  useEffect(() => {
    document.body.style.overflow = "hidden";
    const onKey = (event) => event.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = "";
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  return (
    <div className="phone-nav" id="phone-nav" data-tone="dark" onClick={(event) => event.target.closest("a") && onClose()}>
      <div className="site-frame phone-nav-head">
        <Wordmark />
        <button className="phone-nav-close" type="button" aria-label="Close the menu" onClick={onClose}><LineIcon name="close" size={22} /></button>
      </div>
      <nav className="site-frame phone-nav-body" aria-label="Arena" ref={body}>
        {menu ? <MenuLinks menu={menu} onBack={() => setMenu(null)} /> : <Tabs nav={nav} onChoose={setMenu} />}
      </nav>
    </div>
  );
}
