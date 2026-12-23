// PhyslibFrontier's look for Gerrit: the Physlib colours and fonts, the
// "Physlib FRONTIER" wordmark in the header, and the "experimental" notice
// at the top of every page.
//
// Core/setup/configure.py installs this file into Gerrit's plugins folder,
// and the fonts in theme/fonts into Gerrit's static folder, where Gerrit
// serves them at /static/physlib/. The colours and fonts follow the Physlib
// website (Arena/web/src/styles/tokens.css), so the Core and the Arena look
// like one site.

const BANNER_TEXT = 'PhyslibFrontier is an early-stage experiment. Features may change or break without notice.';

const FONTS = '/static/physlib';

// Gerrit reads these custom properties for its own colours, fonts and header.
// They're set on :root with Gerrit's lightTheme/darkTheme class, which takes
// precedence over Gerrit's defaults on plain `html`.
const THEME_CSS = `
@font-face {
  font-family: Geist;
  src: url("${FONTS}/geist-latin.woff2") format("woff2");
  font-weight: 100 900;
  font-display: swap;
}
@font-face {
  font-family: "Geist Mono";
  src: url("${FONTS}/geist-mono-latin.woff2") format("woff2");
  font-weight: 100 900;
  font-display: swap;
}

:root {
  --physlib-blue: #0a72d6;
  --physlib-blue-tint: #e6f1fd;
  --physlib-warning: #875900;
  --font-family: Geist, ui-sans-serif, system-ui, sans-serif;
  --header-font-family: Geist, ui-sans-serif, system-ui, sans-serif;
  --monospace-font-family: "Geist Mono", ui-monospace, monospace;
  --header-title-content: 'PhyslibFrontier';
  --header-mobile-title-content: 'PhyslibFrontier';
  --header-icon-size: 0;
  --header-padding: 0 clamp(12px, 3vw, 32px);
  --header-box-shadow: none;
}

:root:not(.darkTheme) {
  --physlib-accent: var(--physlib-blue);
  --physlib-wordmark: color-mix(in oklab, var(--physlib-blue) 60%, transparent);
  --physlib-muted: rgb(0 0 0 / 0.6);
  --physlib-background: #ffffff;
  --header-background-color: #ffffff;
  --header-text-color: #111111;
  --header-border-bottom: 1px solid rgb(0 0 0 / 0.08);
  --background-color-primary: #ffffff;
  --background-color-secondary: #ffffff;  /* the page itself: white, as on the Arena */
  --background-color-tertiary: #f2f3f5;
  --view-background-color: #ffffff;
  --table-header-background-color: #f7f7f8;
  --border-color: rgb(0 0 0 / 0.1);
  --primary-text-color: #111111;
  --link-color: var(--physlib-blue);
  --primary-button-background-color: var(--physlib-blue);
  --primary-button-text-color: #ffffff;
  --input-focus-border-color: var(--physlib-blue);
  --chip-selected-background-color: var(--physlib-blue-tint);
  --search-box-focus-bg-color: #ffffff;
}

:root.darkTheme {
  --physlib-accent: color-mix(in srgb, var(--physlib-blue) 35%, var(--physlib-blue-tint));
  --physlib-wordmark: color-mix(in oklab, var(--physlib-accent) 70%, transparent);
  --physlib-muted: rgb(255 255 255 / 0.55);
  --physlib-background: oklch(0.085 0.04 270);
  --physlib-warning: #e0b04a;
  --header-background-color: oklch(0.085 0.04 270);
  --header-text-color: #ffffff;
  --header-border-bottom: 1px solid rgb(255 255 255 / 0.12);
  --background-color-primary: oklch(0.085 0.04 270);
  --background-color-secondary: oklch(0.085 0.04 270);
  --background-color-tertiary: oklch(0.15 0.04 270);
  --view-background-color: oklch(0.085 0.04 270);
  --table-header-background-color: oklch(0.12 0.04 270);
  --border-color: rgb(255 255 255 / 0.12);
  --link-color: var(--physlib-accent);
  --primary-button-background-color: var(--physlib-accent);
  --primary-button-text-color: oklch(0.085 0.04 270);
  --input-focus-border-color: var(--physlib-accent);
  --chip-selected-background-color: color-mix(in srgb, var(--physlib-accent) 18%, transparent);
  --search-box-focus-bg-color: oklch(0.12 0.04 270);
}

body {
  background: var(--physlib-background);
}
`;

function addThemeStyle() {
  if (document.getElementById('physlib-frontier-theme')) return;
  const style = document.createElement('style');
  style.id = 'physlib-frontier-theme';
  style.textContent = THEME_CSS;
  document.head.append(style);
}

// "Physlib FRONTIER", as on the Arena: "lib" in monospace and blue, then the
// part's name in small spaced capitals.
class PhyslibFrontierWordmark extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode: 'open'});
    const style = document.createElement('style');
    style.textContent = `
      :host { display: inline-flex; align-items: baseline; white-space: nowrap; }
      .name {
        color: var(--header-text-color);
        font: 550 22px/1 var(--header-font-family);
        letter-spacing: -0.04em;
      }
      .lib { font-family: var(--monospace-font-family); color: var(--physlib-wordmark); }
      .part {
        margin-inline-start: 0.5em;
        color: var(--physlib-muted);
        font: 500 16px/1 var(--monospace-font-family);
        letter-spacing: 0.075em;
      }
    `;
    const name = document.createElement('span');
    name.className = 'name';
    const lib = document.createElement('span');
    lib.className = 'lib';
    lib.textContent = 'lib';
    name.append('Phys', lib);
    const part = document.createElement('span');
    part.className = 'part';
    part.textContent = 'FRONTIER';
    root.append(style, name, part);
    this.setAttribute('aria-label', 'PhyslibFrontier');
  }
}

class PhyslibExperimentalBanner extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode: 'open'});
    const style = document.createElement('style');
    style.textContent = `
      p {
        margin: 0;
        padding: 7px 16px;
        text-align: center;
        font: 400 0.875rem/1.4 var(--font-family);
        color: var(--primary-text-color);
        background: color-mix(in oklch, var(--physlib-warning) 12%, var(--background-color-primary));
        border-bottom: 1px solid color-mix(in oklch, var(--physlib-warning) 35%, transparent);
      }
      strong { color: var(--physlib-warning); font-weight: 600; }
    `;
    const notice = document.createElement('p');
    notice.setAttribute('role', 'note');
    const label = document.createElement('strong');
    label.textContent = 'Experimental.';
    notice.append(label, ' ' + BANNER_TEXT);
    root.append(style, notice);
  }
}

// Settings > HTTP Credentials: suggest a token name and a lifetime, so a token
// isn't made without an expiry by accident, and the name is one Gerrit accepts
// (a letter, then letters, numbers, - or _). Both fields stay editable. The
// form is Gerrit's own gr-auth-token element; its newTokenId and newLifetime
// properties are the two text fields.
const TOKEN_NAME = 'writer';
const TOKEN_LIFETIME = '180d';

function suggestTokenDefaults(form) {
  const taken = new Set((Array.isArray(form.tokens) ? form.tokens : []).map(token => token.id));
  const name = form.newTokenId || '';
  if (!name || (name.startsWith(TOKEN_NAME) && taken.has(name))) {
    let suggestion = TOKEN_NAME;
    for (let n = 2; taken.has(suggestion); n++) suggestion = `${TOKEN_NAME}-${n}`;
    form.newTokenId = suggestion;
  }
  if (!form.newLifetime) form.newLifetime = TOKEN_LIFETIME;
}

customElements.whenDefined('gr-auth-token').then(() => {
  const AuthToken = customElements.get('gr-auth-token');
  const updated = AuthToken.prototype.updated;
  // The token list loads when the page opens and again after each new token:
  // fill in the suggestions then, without overriding what someone typed.
  AuthToken.prototype.updated = function (changed) {
    if (updated) updated.call(this, changed);
    if (changed.has('tokens')) suggestTokenDefaults(this);
  };
});

customElements.define('physlib-frontier-wordmark', PhyslibFrontierWordmark);
customElements.define('physlib-experimental-banner', PhyslibExperimentalBanner);
addThemeStyle();

Gerrit.install(plugin => {
  plugin.registerCustomComponent('header-title', 'physlib-frontier-wordmark', {replace: true});
  plugin.registerCustomComponent('banner', 'physlib-experimental-banner');
});
