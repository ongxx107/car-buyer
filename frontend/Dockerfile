FROM node:24-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# ---- dev: Vite dev server; the source tree is bind-mounted over /app ----------
FROM deps AS dev
ENV VITE_USE_POLLING=true
COPY . .
EXPOSE 5173
# The node_modules volume outlives image rebuilds, so bring it up to date first.
CMD ["sh", "-c", "npm install --no-audit --no-fund && npm run dev -- --host 0.0.0.0"]

# ---- build: type-check and bundle ---------------------------------------------
FROM deps AS build
COPY . .
RUN npm run build

# ---- prod: static files behind nginx, which also proxies /api ------------------
FROM nginx:1.29-alpine AS prod
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
