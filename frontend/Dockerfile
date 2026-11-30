FROM node:22-alpine AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM alpine:3.20
COPY --from=build /src/dist /opt/dist
# The dist is copied onto the shared volume at start. A volume mount would
# hide files copied in this image, so the copy has to happen at runtime.
CMD ["sh", "-c", "mkdir -p /shared && find /shared -mindepth 1 -delete && cp -a /opt/dist/. /shared/ && exec sleep infinity"]
