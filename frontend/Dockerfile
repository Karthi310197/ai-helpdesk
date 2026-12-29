# Production image: build the React app, then serve it with Caddy (HTTPS and /api proxy)
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# The browser calls the API on the same address, under /api
RUN VITE_API_URL=/api npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
