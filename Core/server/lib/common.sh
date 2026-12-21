# shellcheck shell=bash
# Plumbing shared by every part's server scripts (setup and update).
#
# This file is identical in Core/server/lib/ and Arena/server/lib/, so each
# part's server folder works on its own. Change both copies together; a
# GitHub check fails if they differ.
#
# Source it from a script in <Part>/server/. It sets:
#   SERVER_DIR  <Part>/server         PART_DIR  <Part>
#   REPO_DIR    the repository        PART      core | arena
#   STATE_DIR   public run record     SECRETS_DIR  private files for containers
#   ENV_FILE    <Part>/server/.env

SERVER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PART_DIR="$(dirname "$SERVER_DIR")"
REPO_DIR="$(dirname "$PART_DIR")"
PART="$(basename "$PART_DIR" | tr 'A-Z' 'a-z')"
ENV_FILE="$SERVER_DIR/.env"
STATE_DIR="$SERVER_DIR/.state"
# shellcheck disable=SC2034  # used by the scripts that source this file
SECRETS_DIR="$SERVER_DIR/.secrets"
DOCKER_PROJECT="physlib-$PART"
UNIT="physlib-$PART-update"
FRONT_NETWORK="physlib-front"   # shared by both parts' Caddy when they run on one machine

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

check_tools() {
  command -v git >/dev/null || die "git is not installed."
  command -v docker >/dev/null || die "Docker is not installed. See $PART_DIR/server/README.md."
  docker info >/dev/null 2>&1 || die "Docker is not running, or this user can't use it (add it to the docker group)."
  local version major rest minor
  version="$(docker compose version --short 2>/dev/null)" || die "The Docker compose plugin is missing."
  version="${version#v}"; major="${version%%.*}"; rest="${version#*.}"; minor="${rest%%.*}"
  if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 23 ]; }; then
    die "Docker Compose $version is too old; 2.23 or newer is needed."
  fi
}

# Load server/.env (private: it holds secrets). Returns 1 if it is missing.
load_env_file() {
  [ -f "$ENV_FILE" ] || return 1
  if [ -n "$(find "$ENV_FILE" -perm -004 -o -perm -040 2>/dev/null)" ]; then
    chmod 600 "$ENV_FILE"
  fi
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
  UPDATE_BRANCH="${UPDATE_BRANCH:-main}"
  HTTPS_FRONT="${HTTPS_FRONT:-this}"
  case "$HTTPS_FRONT" in this|other) ;; *) die "HTTPS_FRONT must be this or other." ;; esac
  return 0
}

# Host (and port, if not 443) from a URL: https://a.b:8443/x -> a.b:8443
site_address() { printf '%s' "$1" | sed -E 's#^[a-z]+://##; s#/.*$##; s#:443$##'; }

# --- HTTPS front door --------------------------------------------------------
# Each part has its own Caddy. Normally it holds ports 80 and 443 and gets
# certificates (HTTPS_FRONT=this). When both parts share a machine, only one
# can: the other sets HTTPS_FRONT=other and its Caddy serves plain HTTP on
# the private physlib-front network, and the front one sets OTHER_PART_URL
# so its Caddy passes that address through.

# Sets SITE_ADDRESS for this part's Caddyfile and writes the pass-through
# site, if any. Call with this part's public URL.
prepare_front_door() {
  local url="$1" other
  if [ "$HTTPS_FRONT" = this ]; then
    SITE_ADDRESS="$(site_address "$url")"
  else
    SITE_ADDRESS="http://$(site_address "$url" | sed 's/:.*//'):80"
  fi
  DEFAULT_SNI="$(site_address "$url" | sed 's/:.*//')"
  export SITE_ADDRESS DEFAULT_SNI
  mkdir -p "$SERVER_DIR/caddy/sites"
  rm -f "$SERVER_DIR/caddy/sites/"*.caddy
  if [ "$HTTPS_FRONT" = this ] && [ -n "${OTHER_PART_URL:-}" ]; then
    case "$PART" in core) other=arena ;; *) other=core ;; esac
    other_site="$(site_address "$OTHER_PART_URL")"
    cat > "$SERVER_DIR/caddy/sites/other-part.caddy" <<EOF
# Written by $PART/server/setup from OTHER_PART_URL: the $other part runs on
# this machine behind this Caddy (its HTTPS_FRONT=other).
$other_site {
	reverse_proxy physlib-$other-caddy:80
}
EOF
  fi
  docker network inspect "$FRONT_NETWORK" >/dev/null 2>&1 || docker network create "$FRONT_NETWORK" >/dev/null
}

# docker compose for this part: the part's own compose.yaml (if any), the
# server additions, and the public ports when this part is the front door.
compose_args() {
  COMPOSE_ARGS=(--project-name "$DOCKER_PROJECT" --project-directory "$PART_DIR" --env-file /dev/null)
  [ -f "$PART_DIR/compose.yaml" ] && COMPOSE_ARGS+=(-f "$PART_DIR/compose.yaml")
  COMPOSE_ARGS+=(-f "$SERVER_DIR/compose.yaml")
  [ "${HTTPS_FRONT:-this}" = this ] && COMPOSE_ARGS+=(-f "$SERVER_DIR/compose.ports.yaml")
  return 0
}

compose() {
  compose_args
  docker compose "${COMPOSE_ARGS[@]}" "$@"
}

# Pull images, but don't fail if Docker Hub is slow or down: images already
# on the machine keep working.
pull_images() {
  compose_args
  local runner=()
  command -v timeout >/dev/null && runner=(timeout 600)
  "${runner[@]+"${runner[@]}"}" docker compose "${COMPOSE_ARGS[@]}" pull --quiet --ignore-buildable "$@" \
    || echo "Warning: couldn't fetch new images; using the ones already on this machine."
}

# Pick up Caddyfile changes without dropping connections.
reload_caddy() {
  local output
  if ! output="$(compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile 2>&1)"; then
    printf '%s\n' "$output" >&2
    return 1
  fi
}

# --- Locking and the update record ----------------------------------------------

# One setup or update at a time. update holds the lock and tells setup
# (which it runs) through PHYSLIB_LOCK_HELD.
take_lock() {
  [ -z "${PHYSLIB_LOCK_HELD:-}" ] || return 0
  mkdir -p "$STATE_DIR"
  if command -v flock >/dev/null; then
    exec 9>"$STATE_DIR/lock"
    flock -n 9 || { echo "Another setup or update is running; try again shortly." >&2; exit 75; }
  else
    # macOS has no flock; a directory is an atomic lock.
    if ! mkdir "$STATE_DIR/lock.d" 2>/dev/null; then
      echo "Another setup or update is running (remove $STATE_DIR/lock.d if not)." >&2; exit 75
    fi
    trap 'rmdir "$STATE_DIR/lock.d" 2>/dev/null || true' EXIT
  fi
  export PHYSLIB_LOCK_HELD=1
}

# Leave a record that the status page shows publicly. Messages are fixed
# text chosen by these scripts, never command output.
#   record_update ok|failed "message" [deployed]
record_update() {
  local result="$1" message="$2" deployed_now="${3:-}" file="$STATE_DIR/update.json"
  local now commit deployed=""
  now="$(date -u +%Y-%m-%dT%H:%M:%S+00:00)"
  commit="$(git -C "$REPO_DIR" rev-parse HEAD)"
  if [ -n "$deployed_now" ]; then
    deployed="$now"
  elif [ -f "$file" ]; then
    deployed="$(sed -n 's/.*"deployed": *"\([^"]*\)".*/\1/p' "$file")"
  fi
  mkdir -p "$STATE_DIR"
  printf '{"part": "%s", "checked": "%s", "result": "%s", "message": "%s", "commit": "%s", "deployed": "%s"}\n' \
    "$PART" "$now" "$result" "$(printf '%s' "$message" | tr -d '"\\')" "$commit" "$deployed" > "$file.tmp"
  mv "$file.tmp" "$file"
}

last_update_result() {
  sed -n 's/.*"result": *"\([^"]*\)".*/\1/p' "$STATE_DIR/update.json" 2>/dev/null || true
}

# --- Automatic updates --------------------------------------------------------------

# Run <Part>/server/update every 5 minutes as this user (systemd).
install_update_timer() {
  if ! command -v systemctl >/dev/null || [ ! -d /run/systemd/system ]; then
    say "Automatic updates"
    echo "This machine has no systemd. Run $SERVER_DIR/update every 5 minutes some other way, e.g. crontab -e:"
    echo "  */5 * * * * $SERVER_DIR/update >> $STATE_DIR/update.log 2>&1"
    return 0
  fi
  local sudo=""
  [ "$(id -u)" -eq 0 ] || sudo="sudo"
  if [ -n "$sudo" ] && ! command -v sudo >/dev/null; then
    echo "Install the update timer as root: see $PART_DIR/server/README.md." >&2
    return 0
  fi
  say "Installing the automatic-update timer ($UNIT, every 5 minutes)"
  $sudo tee "/etc/systemd/system/$UNIT.service" >/dev/null <<EOF
[Unit]
Description=Apply new commits on $UPDATE_BRANCH to the PhyslibFrontier $PART server ($REPO_DIR)
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$(id -un)
WorkingDirectory=$REPO_DIR
ExecStart=$SERVER_DIR/update
# A Gerrit upgrade can take a while, and an update waits for the reviewer to
# finish the review under way (up to its 45-minute stop_grace_period).
TimeoutStartSec=2h
EOF
  $sudo tee "/etc/systemd/system/$UNIT.timer" >/dev/null <<EOF
[Unit]
Description=Check for PhyslibFrontier $PART updates every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
RandomizedDelaySec=30
Persistent=true

[Install]
WantedBy=timers.target
EOF
  $sudo systemctl daemon-reload
  $sudo systemctl enable --now "$UNIT.timer" >/dev/null
  echo "Logs: journalctl -u $UNIT"
}
