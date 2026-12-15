# Standalone Node build of the frontend, used for staging on Orchard.
# Production is built by Vercel and doesn't use this.
FROM oven/bun:1.3 AS build
WORKDIR /app
COPY package.json bun.lock .npmrc ./
RUN bun install --frozen-lockfile
COPY . .
ENV BUILD_TARGET=node
RUN bunx svelte-kit sync && bun run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production PORT=3000
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/build ./build
USER node
EXPOSE 3000
# PUBLIC_API_URL and friends are read at runtime, so one image fits any environment
CMD ["node", "build"]
