FROM node:24-slim AS build
WORKDIR /build
COPY package*.json ./
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; npm ci --no-audit --no-fund
COPY build.mjs lazyexper.py ./
COPY ui ./ui
COPY adapters ./adapters
COPY examples/tree.json ./examples/tree.json
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-server.txt .
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install --no-cache-dir -r requirements-server.txt
COPY lazyexper.py .
COPY adapters/dsh/fleet.py adapters/dsh/fleet.py
COPY server ./server
COPY --from=build /build/dist/server ./dist/server
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd -g "$APP_GID" lx && useradd -m -u "$APP_UID" -g lx lx && \
    install -o lx -g lx -m 700 -d /data && chmod -R a+rX /app
USER lx
ENV LAZYEXPER_CONTAINER=1 PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "-m", "server", "--db", "/data/server.sqlite"]
CMD ["serve", "--config", "/config/fleet.json"]
