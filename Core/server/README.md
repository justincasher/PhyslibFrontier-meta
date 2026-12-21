# Running the Core on a server

This folder runs the Core on a server: Gerrit, its [status page](../status), and HTTPS. `./Core/server/setup` installs it. From then on, the server checks GitHub every 5 minutes and applies any new commit on `main` by itself.

The Arena is set up separately, from [`Arena/server`](../../Arena/server). It can run on another machine, or on this one from a second clone of the repository (see [Sharing a machine with the Arena](#sharing-a-machine-with-the-arena)).

| File | What it is | Edit it to |
| --- | --- | --- |
| [`setup`](setup) | Installs the Core, or re-applies its settings. | change how the Core is installed |
| [`update`](update) | Applies new commits; run by the timer. | (shared: see below) |
| [`compose.yaml`](compose.yaml) | The server's additions to [`../compose.yaml`](../compose.yaml): SSH, the status page's extras, Caddy. | add or change a service on the server |
| [`caddy/Caddyfile`](caddy/Caddyfile) | HTTPS and the web routes. | change headers or routes |
| [`.env.example`](.env.example) | Every setting, explained. | add a setting |
| [`lib/common.sh`](lib/common.sh), [`update`](update), [`compose.ports.yaml`](compose.ports.yaml) | Plumbing shared with the Arena. Identical copies live in [`Arena/server`](../../Arena/server); a GitHub check fails if they differ. | change both copies together |

What the Core does once it's running is described in [`Core/README.md`](../README.md). Its settings are in [`gerrit.config`](../gerrit.config) and [`project.config`](../project.config).

## What you need

- **A Linux server** (Ubuntu 24.04 or similar) with at least 2 CPUs, 4 GB of memory and 40 GB of disk.
- **Docker** with Docker Compose 2.23 or newer (https://docs.docker.com/engine/install/), and your user in the `docker` group.
- **git.**
- **Open ports:** 80 and 443 (HTTPS). Git goes over HTTPS with an HTTP password; Gerrit's SSH port is not published.
- **DNS:** the address in [`gerrit.config`](../gerrit.config) (`canonicalWebUrl`) points at the server.
- **A GitHub OAuth app** for "Sign in with GitHub" (https://github.com/settings/developers, or under the organisation):
  - Homepage URL: `https://frontier.physlib.io/`
  - Authorization callback URL: `https://frontier.physlib.io/oauth`

## Set it up

1. **Commit the OAuth app's client ID** to [`Core/gerrit.config`](../gerrit.config) (`client-id`) through a normal pull request. Client IDs are public; never commit a secret.
2. **On the server, clone the repository and run setup once.** It creates `Core/server/.env` and stops:
   ```sh
   git clone https://github.com/physlib-community/PhyslibFrontier-meta.git physlib-core
   cd physlib-core
   ./Core/server/setup
   ```
3. **Fill in `Core/server/.env`.** Every setting is explained in the file. The one you must set is `GITHUB_OAUTH_CLIENT_SECRET`. Only your user can read the file, and git ignores it.
4. **Run setup again:**
   ```sh
   ./Core/server/setup                # import the project from the GitHub mirror
   ./Core/server/setup --from gerrit  # or from the existing Gerrit server
   ```
   The first run takes about five minutes. It finishes by installing the `physlib-core-update` timer, and asks for your password (sudo) to do that.
5. **Sign in with GitHub**, then make yourself an administrator:
   ```sh
   ./Core/server/setup --grant-admin <your-gerrit-username>
   ```
6. **Create the accounts programs use.** Each command prints the account's HTTP password once; give it to whoever runs that program, privately:
   ```sh
   ./Core/server/setup --create-account physlib-arena          # the Arena, to add approved questions, directions and papers
   ./Core/server/setup --create-reviewer-account reviewer-1    # a reviewer server; added to Certified Reviewers
   ```
   Running a command again for the same account gives it a new password, and the old one stops working.
7. **Point an uptime monitor**, such as UptimeRobot, at `https://frontier.physlib.io/status/health`. It returns 200 when everything is fine and 503 when something needs attention.

## Sharing a machine with the Arena

Clone the repository a second time, in its own folder, and set up the Arena from that clone. Only one of the two can hold ports 80 and 443, so one clone's HTTPS passes the other's address through:

| | The part that holds the ports | The other part |
| --- | --- | --- |
| `.env` | `HTTPS_FRONT=this` and `OTHER_PART_URL=<the other part's address>` | `HTTPS_FRONT=other` |
| Its Caddy | gets certificates for both addresses | serves plain HTTP on the private `physlib-front` Docker network |

The two can be set up in either order. Each part still updates itself from its own clone.

## Automatic updates

Every 5 minutes, `update` looks for new commits on `main` (`UPDATE_BRANCH` in `.env`). When it finds one:

1. **Fast-forward only.** If `main` was rewritten (force-pushed) or someone edited files on the server, it stops and changes nothing. The status page says why. Fix the cause, then run `./Core/server/update` or wait for the next run.
2. **Applies the commit** by running `setup`, which rebuilds and restarts only what changed:
   - Edits to `project.config` apply straight away.
   - Gerrit restarts only when its own settings changed.
   - Caddy reloads without dropping connections.
3. **Upgrades Gerrit safely.** If the commit changes Gerrit's version in [`Core/compose.yaml`](../compose.yaml), it first backs up Gerrit's data to `Core/server/backups/`, which keeps the last three. Then it lets Gerrit migrate its data.
4. **Never deletes data.** The code, every change and review, the accounts and the certificates live in Docker volumes named `physlib-core_*`. Nothing here removes a volume. A broken commit can't take the site down either: if applying it fails, the old containers keep running and the status page shows the failure.

Things to know:

- **Updates run with full control of this server.** Anyone who can merge to `main` on GitHub can change what runs here. Protect `main`: require pull requests and reviews, and block force pushes.
- **Logs:** `journalctl -u physlib-core-update`.
- **Pause updates:** `sudo systemctl stop physlib-core-update.timer`. Use `start` to resume.

## Everyday commands

| To | Run |
| --- | --- |
| Apply a change to `Core/server/.env` | `./Core/server/setup` |
| See what's running | `docker compose -p physlib-core ps` |
| Read a service's logs | `docker compose -p physlib-core logs gerrit` (or `status`, `caddy`) |
| Create an account for a program, or replace its password | `./Core/server/setup --create-account NAME` (or `--create-reviewer-account NAME`) |

`docker compose -p physlib-core down` stops the Core and keeps all data. Never add `-v`: that deletes the data volumes.

## Where secrets live

| Secret | Kept in | Readable by |
| --- | --- | --- |
| The OAuth secret, the mirror push token | `Core/server/.env`, then Gerrit's `secure.config` in the `physlib-core_etc` volume | your user; the Gerrit process |
| Gerrit's built-in `admin` password, used only by setup | the `physlib-core_setup-state` volume | root and the docker group |

Secrets are never put in container environment variables (where `docker inspect` would show them), in git, in logs or on the status page. Anyone in the `docker` group can read every volume, so they effectively have root: keep that group to the server's admins.

## Back up

`./setup` installs a nightly timer, `physlib-core-backup`, that runs [`backup`](backup) at about 03:30:

- **What:** a git bundle of every repository on the Core, which covers the project, its whole review history (Gerrit keeps it in git, NoteDb), and `All-Users` and `All-Projects` (accounts and settings), plus `etc.tgz`, Gerrit's site settings with `secure.config`. Gerrit keeps running.
- **Where:** `Core/server/backups/nightly-<time>/`, the newest 14 kept. Set `BACKUP_REMOTE` in `.env` (for example a Hetzner Storage Box, `u123456@u123456.your-storagebox.de:physlib-core-backups`) and each backup is also copied there with rsync over SSH, using this user's SSH key. Until it is set, the status page warns that backups are only on this disk.
- **Check:** the status page's *Backups* line says when the last one ran and whether it failed. Logs: `journalctl -u physlib-core-backup`. Run one now: `./Core/server/backup`.
- **Restore:** stop Gerrit, then for each bundle `git clone --mirror <name>.bundle` into a fresh `physlib-core_git` volume at the repository's path (the bundle's name is the path with `/` as `_`), unpack `etc.tgz` into `physlib-core_etc`, and start it again with `./setup`, which reindexes.

Gerrit upgrades also make a full copy of the volumes in `Core/server/backups/` first. Every backup holds `secure.config`, so keep all copies private.
