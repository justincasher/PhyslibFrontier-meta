import { useCallback, useEffect, useRef, useState } from "react";
import { useArena } from "../lib/arena.jsx";
import { LineIcon } from "../ui/Icon.jsx";
import HeaderMenus, { useMenus } from "./HeaderMenus.jsx";
import { useNav } from "./nav.js";
import PhoneNav from "./PhoneNav.jsx";
import ThemeToggle from "./ThemeToggle.jsx";
import { useTone } from "./tone.js";
import Wordmark from "./Wordmark.jsx";

function Account() {
  const { state, askToSignIn } = useArena();
  const className = "button button--blue-dark site-nav-type";
  return (
    <div className="arena-header-auth">
      {state.user ? <a className={className} id="account" href="#mine">Profile</a>
        : state.sign_in && <button type="button" className={className} id="sign-in" onClick={() => askToSignIn()}>Sign in</button>}
    </div>
  );
}

export default function Header() {
  const { route } = useArena();
  const nav = useNav();
  const header = useRef(null);
  const burger = useRef(null);
  const menus = useMenus(header);
  const tone = useTone(header, route.page);
  const [phone, setPhone] = useState(false);
  const closePhone = useCallback(() => {
    setPhone(false);
    burger.current?.focus();
  }, []);
  useEffect(() => setPhone(false), [route]);

  return (
    <>
      <header className="arena-header" data-tone={tone} ref={header}>
        <div className="site-frame arena-header-inner">
          <Wordmark />
          <HeaderMenus nav={nav} menus={menus} />
          <Account />
          <ThemeToggle />
          <button className={`nav-burger${nav.some((item) => item.count) ? " has-waiting" : ""}`} type="button" ref={burger} aria-label="Open the menu" aria-expanded={phone}
            aria-controls="phone-nav" onClick={() => setPhone(true)}><LineIcon name="menu" size={22} /></button>
        </div>
      </header>
      {phone && <PhoneNav nav={nav} onClose={closePhone} />}
    </>
  );
}
