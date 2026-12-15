FROM node:24-alpine AS build
WORKDIR /workspace
COPY package.json package-lock.json ./
COPY packages/contracts/package.json ./packages/contracts/package.json
COPY apps/web/package.json ./apps/web/package.json
RUN npm ci --workspace @cap/web --workspace @cap/contracts
COPY packages/contracts ./packages/contracts
COPY apps/web ./apps/web
WORKDIR /workspace/apps/web
# The image's nginx forwards /api/ to the API container (infra/nginx), so
# the app calls its own origin. Override only to point at another API.
ARG VITE_API_URL=/api
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:stable-alpine
RUN apk upgrade --no-cache
COPY --from=build /workspace/apps/web/dist /usr/share/nginx/html
COPY infra/nginx/default.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
