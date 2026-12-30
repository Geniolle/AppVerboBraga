FROM node:22-bookworm-slim
ENV PUPPETEER_SKIP_DOWNLOAD=true HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends chromium ca-certificates fonts-liberation \
    && rm -rf /var/lib/apt/lists/* && install -d -m 700 -o node -g node /sessions /run/wa
WORKDIR /service
COPY package*.json ./
RUN npm ci --omit=dev --omit=optional --ignore-scripts --no-audit --no-fund && npm cache clean --force
COPY *.js ./
USER node
CMD ["node", "server.js"]
