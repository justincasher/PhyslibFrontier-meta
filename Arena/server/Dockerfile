# The Arena website and API, as run on a server. Built by
# Arena/server/compose.yaml with Arena/ as the build context.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml ./
RUN npm install --global pnpm@9.15.9 && pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.12-slim
# git reads the PhyslibFrontier repository from the Core server.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Its one package: checking trusted reviewers' signatures.
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ ./backend/
COPY --from=web /web/dist/ ./web/dist/
COPY server/entrypoint.sh /usr/local/bin/arena-entrypoint
RUN chmod 755 /usr/local/bin/arena-entrypoint \
 && useradd --system --uid 10001 --home-dir /data arena \
 && mkdir -p /data && chown arena:arena /data
USER arena
EXPOSE 8876
ENTRYPOINT ["arena-entrypoint"]
