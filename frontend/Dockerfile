# syntax=docker/dockerfile:1
# =============================================================================
# DataPrep Studio — frontend (React + Vite) served by Nginx
#
# Multi-stage build:
#   stage 1 (build)  — node:22-alpine runs `npm ci` + `npm run build`
#   stage 2 (serve)  — nginx:alpine serves the static bundle with a custom
#                      config (React Router fallback, gzip, /api proxy)
# =============================================================================


# --------------------------------------------------------------------------- #
# Stage 1 — build the static bundle
# --------------------------------------------------------------------------- #
FROM node:22-alpine AS build

WORKDIR /app

# Dependencies first → this layer is cached until package.json/lock change.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# Application source (node_modules is excluded by .dockerignore)
COPY . .

# The API base URL is a BUILD-TIME variable: Vite inlines `import.meta.env.*`
# into the bundle, so it cannot be changed at runtime.
#
#   VITE_API_BASE=""          → same-origin requests, Nginx proxies /api (default)
#   VITE_API_BASE="http://…:8000" → browser calls the API directly (needs CORS)
ARG VITE_API_BASE=""
ENV VITE_API_BASE=${VITE_API_BASE}

RUN npm run build


# --------------------------------------------------------------------------- #
# Stage 2 — serve the bundle
# --------------------------------------------------------------------------- #
FROM nginx:1.27-alpine AS serve

# Custom server block: SPA fallback, gzip, API proxy, security headers.
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Static output produced by the previous stage.
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

# Liveness probe — the nginx:alpine image ships busybox `wget`.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1/healthz >/dev/null 2>&1 || exit 1
