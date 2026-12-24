# StudioTrack web: static React build served by nginx, which also proxies /api to the backend.
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# docker-compose.yml passes localpreview, so the local stack never talks to the production Supabase project.
ARG BUILD_MODE=production
RUN npm run build -- --mode "$BUILD_MODE"

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD wget -qO- http://127.0.0.1/healthz || exit 1
