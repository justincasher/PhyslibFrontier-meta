# Running the Arena on a server

This folder runs the Arena on a server: the website and its API, and HTTPS. `./Arena/server/setup` installs it. From then on, the server checks GitHub every 5 minutes and applies any new commit on `main` by itself.

The Core is set up separately, from [`Core/server`](../../Core/server). It can run on another machine, or on this one from a second clone of the repository (see [Sharing a machine with the Core](#sharing-a-machine-with-the-core)).

| File | What it is | Edit it to |
| --- | --- | --- |
| [`setup`](setup) | Installs the Arena, or re-applies its settings. | change how the Arena is installed |
| [`update`](update) | Applies new commits; run by the timer. | (shared: see below) |
| [`compose.yaml`](compose.yaml) | The Arena and Caddy containers. | add or change a service on the server |
| [`Dockerfile`](Dockerfile), [`entrypoint.sh`](entrypoint.sh) | How the Arena is packaged and started. | change the image or its start-up options |
| [`caddy/Caddyfile`](caddy/Caddyfile) | HTTPS, security headers and the web routes. | change headers or routes |
| [`.env.example`](.env.example) | Every setting, explained. | add a setting |
| [`lib/common.sh`](lib/common.sh), [`update`](update), [`compose.ports.yaml`](compose.ports.yaml) | Plumbing shared with the Core. Identical copies live in [`Core/server`](../../Core/server); a GitHub check fails if they differ. | change both copies together |

The Arena's own code is in [`../backend`](../backend) and [`../web`](../web); see [`Arena/README.md`](../README.md).

## What you need

- **A Linux server** (Ubuntu 24.04 or similar) with at least 1 CPU, 1 GB of memory and 10 GB of disk.
- **Docker** with Docker Compose 2.23 or newer (https://docs.docker.com/engine/install/), and your user in the `docker` group.
- **git.**
- **Open ports:** 80 and 443.
- **DNS:** the Arena's address points at the server.
- **For sign-in only:** a GitHub OAuth app (https://github.com/settings/developers, or under the organisation):
  - Homepage URL: `https://arena.physlib.io/`
  - Authorization callback URL: `https://arena.physlib.io/auth/github/callback`

## Set it up

1. **On the server, clone the repository and run setup once.** It creates `Arena/server/.env` and stops:
   ```sh
   git clone https://github.com/physlib-community/PhyslibFrontier-meta.git physlib-arena
   cd physlib-arena
   ./Arena/server/setup
   ```
2. **Create the Arena's Gerrit account** on the Core server. Approved submissions are added to the repository as changes from this account. On the Core's machine, run:
   ```sh
   ./Core/server/setup --create-account physlib-arena
   ```
   It prints an HTTP password once. You'll put it in the settings file next.
3. **Fill in `Arena/server/.env`.** Every setting is explained in the file:
   - `ARENA_URL`: the Arena's address. `CORE_URL`: the Core's address.
   - `ARENA_MODE`: `read-only` (anyone can browse the questions, directions and papers, nobody can submit) or `sign-in` (people sign in with GitHub to submit). For `sign-in`, also set the OAuth app's ID and secret.
   - `ARENA_MAINTAINERS`: the GitHub logins who approve or reject submissions.
   - `ARENA_GERRIT_HTTP_PASSWORD`: the password from step 2.

   Only your user can read the file, and git ignores it.
4. **Run setup again:** `./Arena/server/setup`. It finishes by installing the `physlib-arena-update` timer, and asks for your password (sudo) to do that.
5. **Point an uptime monitor**, such as UptimeRobot, at `https://arena.physlib.io/healthz`. The Core's status page also shows the Arena when the Core's `ARENA_URL` is set.

## Sharing a machine with the Core

Clone the repository a second time, in its own folder, and set up the Core from that clone. Only one of the two can hold ports 80 and 443, so one clone's HTTPS passes the other's address through:

| | The part that holds the ports | The other part |
| --- | --- | --- |
| `.env` | `HTTPS_FRONT=this` and `OTHER_PART_URL=<the other part's address>` | `HTTPS_FRONT=other` |
| Its Caddy | gets certificates for both addresses | serves plain HTTP on the private `physlib-front` Docker network |

The two can be set up in either order. Each part still updates itself from its own clone. Also set `CORE_API_URL=http://physlib-core-gerrit:8080/` in the Arena's `.env`, so the Arena reaches Gerrit directly over the private network.

## Automatic updates

Every 5 minutes, `update` looks for new commits on `main` (`UPDATE_BRANCH` in `.env`). When it finds one:

1. **Fast-forward only.** If `main` was rewritten (force-pushed) or someone edited files on the server, it stops and changes nothing. Fix the cause, then run `./Arena/server/update` or wait for the next run.
2. **Applies the commit** by running `setup`. That rebuilds the Arena only if its code changed, and reloads Caddy without dropping connections.
3. **Never deletes data.** Submissions, sign-ins and the certificates live in Docker volumes named `physlib-arena_*`. Nothing here removes a volume. If applying a commit fails, the old containers keep running.

Each run's result is published at `https://arena.physlib.io/server/update.json`, which the Core's status page reads.

Things to know:

- **Updates run with full control of this server.** Anyone who can merge to `main` on GitHub can change what runs here. Protect `main`: require pull requests and reviews, and block force pushes.
- **Logs:** `journalctl -u physlib-arena-update`.
- **Pause updates:** `sudo systemctl stop physlib-arena-update.timer`. Use `start` to resume.

## Everyday commands

| To | Run |
| --- | --- |
| Apply a change to `Arena/server/.env` | `./Arena/server/setup` |
| See what's running | `docker compose -p physlib-arena ps` |
| Read the logs | `docker compose -p physlib-arena logs arena` (or `caddy`) |

`docker compose -p physlib-arena down` stops the Arena and keeps all data. Never add `-v`: that deletes the data volumes.

## How it's kept safe

- **Public mode only.** The Arena runs read-only or with GitHub sign-in, never in its local preview mode, which lets anyone write. It refuses to listen beyond the machine without one of those two modes.
- **Secrets as files.** The OAuth ID and secret and the Arena's Gerrit password go from `Arena/server/.env` into `Arena/server/.secrets/` (a directory only your user can open), and are mounted read-only into the container. They are never environment variables, so `docker inspect` doesn't show them.
- **A locked-down container.** It runs as an unprivileged user, on a read-only filesystem, with no Linux capabilities.
- **Browser protections.** Caddy adds a Content Security Policy (scripts only from the Arena itself), HSTS and frame blocking, and drops clients that send requests too slowly.

Anyone in the `docker` group can read every volume, so they effectively have root: keep that group to the server's admins.

## Back up

All of the Arena's own data is in the `physlib-arena_arena-data` volume: the holding area (submissions and decisions) and sign-in sessions. Back it up off the machine, and keep any copy private. Approved questions, directions and papers are in the repository on the Core, not here.
