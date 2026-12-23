# Arena design and code

The Arena shares physlib.io's typography, colours and footer: Geist for text, STIX Two Text for page titles and section headings (`--serif`), the paper page and ink text, hairlines between entries rather than boxes, and the dark footer. A long list is a table with a few rows a page and the page numbers below it (`ui/Pages.jsx`). The home page is the Arena's own: a compact page to start from, with its grid beside the title and one row for each way to help, not physlib.io's full-screen opening and bands. A part that is dark in either mode (the footer, the notice at the top) is marked `data-tone="dark"`, which gives it the dark colours; the header follows whatever is behind it (`site/tone.js`). Keep it plain: one site with a few pages, switched by the address's `#fragment`.

It is a React site built with Vite, in [`web/src`](web/src):

| Folder | Holds |
| --- | --- |
| [`pages/`](web/src/pages) | A folder for each page: `home`, `goals`, `workflow`, `entry` (a question, a direction or a paper), `submit`, `profile`, `maintainer`, `moderate`, `about` (its short pages, and `Guide.jsx`, which they share), `reviewing` (how review works, and the handbooks), `technical`, `behaviour`. |
| [`site/`](web/src/site) | What surrounds every page: the header and its menus, the phone menu, the footer, the light/dark switch and signing in. |
| [`ui/`](web/src/ui) | Small pieces several pages use: symbols, dialogs, copy buttons, chips, Markdown, maths and Lean code. |
| [`lib/`](web/src/lib) | Everything that isn't shown: the API, addresses, dates, and reading Markdown, Lean and changes. Its tests are beside it. |
| [`keys/`](web/src/keys) | The encryption of a reviewer key in the browser. The Reviewer's tests run it too. |
| [`styles/`](web/src/styles) | `tokens.css` (fonts and colours, light and dark), `ui.css` (what pages share), then a file for each page. |

Use `--foreground` and `--muted` for text, `--accent` for interaction, and `--background`, `--surface`, `--surface-secondary` and `--border` for surfaces. Use `button primary` for the main action, `button` for others, and `text-button` for buttons that look like links.

Keep files under about 500 lines and functions under about 60.

## Add a page

1. Add a folder in `pages/` with a component that returns a `<section data-view="name">` with one `h1`.
2. Name its address in `PAGES` in `lib/route.js`, and its component in `PAGES` in `App.jsx`.
3. Add its link in `site/nav.js`, and its styles as a file imported by `styles/index.css`.

If someone may sign in from it, also allow its address in `RETURN_HASH` in `backend/github_auth.py`, so signing in comes back to it.

## Safety

Text people submitted is only ever shown as text: never use `dangerouslySetInnerHTML`. The server's Content Security Policy only allows scripts from the Arena itself, so keep all scripts in files.

## Before merging a change to the pages

Run `pnpm test:unit` and `pnpm exec playwright test` in `web/`. Check the page in light and dark mode, at phone and desktop widths, and with the keyboard alone.
