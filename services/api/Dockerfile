FROM node:24-alpine AS build
WORKDIR /workspace
COPY package.json package-lock.json ./
COPY packages/contracts/package.json ./packages/contracts/package.json
COPY services/api/package.json ./services/api/package.json
RUN npm ci --workspace @cap/api --workspace @cap/contracts
COPY packages/contracts ./packages/contracts
COPY services/api ./services/api
RUN npm run build --workspace @cap/api \
 && npm exec --workspace @cap/contracts -- tsc --noEmit false --outDir dist \
 && npm pkg set main=dist/index.js types=dist/index.d.ts --workspace @cap/contracts

FROM node:24-alpine AS runtime-dependencies
WORKDIR /workspace
COPY package.json package-lock.json ./
COPY --from=build /workspace/packages/contracts/package.json ./packages/contracts/package.json
COPY services/api/package.json ./services/api/package.json
RUN npm ci --omit=dev --workspace @cap/api --workspace @cap/contracts
COPY --from=build /workspace/packages/contracts/dist ./packages/contracts/dist
COPY --from=build /workspace/services/api/dist ./services/api/dist

FROM alpine:3.25
RUN apk add --no-cache libstdc++ ca-certificates \
 && addgroup -S app && adduser -S -G app app \
 && mkdir -p /data/uploads && chown app:app /data/uploads
COPY --from=runtime-dependencies /usr/local/bin/node /usr/local/bin/node
COPY --from=runtime-dependencies /workspace /workspace
WORKDIR /workspace/services/api
USER app
EXPOSE 4000
CMD ["node", "dist/server.js"]
