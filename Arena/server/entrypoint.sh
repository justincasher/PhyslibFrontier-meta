#!/bin/sh
# Start the Arena with the settings from Arena/server/.env.
# Secrets arrive as files under /run/secrets, never as environment
# variables of the container.
set -eu

: "${ARENA_PUBLIC_ORIGIN:?ARENA_PUBLIC_ORIGIN is not set}"
: "${CORE_URL:?CORE_URL is not set}"
set -- python -u /app/backend/server.py --host 0.0.0.0 --port 8876 \
  --data-dir /data --frontend-dir /app/web/dist --reviewer-dir /meta/Reviewer \
  --public-origin "$ARENA_PUBLIC_ORIGIN" \
  --core-url "$CORE_URL" --core-api-url "${CORE_API_URL:-$CORE_URL}" \
  --maintainers "${ARENA_MAINTAINERS:-}"

# The Arena's own Gerrit account, used to open a change when a maintainer
# approves a submission. Without it, approving is turned off.
if [ -n "${ARENA_GERRIT_USER:-}" ] && [ -s /run/secrets/arena_gerrit_http_password ]; then
  set -- "$@" --gerrit-user "$ARENA_GERRIT_USER" --gerrit-password-file /run/secrets/arena_gerrit_http_password
fi

case "${ARENA_MODE:-read-only}" in
  read-only)
    set -- "$@" --public-read-only ;;
  sign-in)
    [ -s /run/secrets/arena_github_client_id ] || { echo "ARENA_GITHUB_CLIENT_ID is not set" >&2; exit 1; }
    [ -s /run/secrets/arena_github_client_secret ] || { echo "ARENA_GITHUB_CLIENT_SECRET is not set" >&2; exit 1; }
    set -- "$@" --github-client-id-file /run/secrets/arena_github_client_id \
                --github-client-secret-file /run/secrets/arena_github_client_secret ;;
  *)
    echo "ARENA_MODE must be read-only or sign-in" >&2; exit 1 ;;
esac
exec "$@"
