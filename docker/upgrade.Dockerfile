FROM node@sha256:752ea8a2f758c34002a0461bd9f1cee4f9a3c36d48494586f60ffce1fc708e0e AS node
FROM python:3.11-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
ENV REFORGE_ANGULAR_ROOT=/opt/compiler
COPY fixtures/angular-baseline/package*.json /opt/compiler/
RUN npm ci --prefix /opt/compiler --ignore-scripts --no-audit --no-fund
WORKDIR /opt/reforge
COPY pyproject.toml README.md ./
COPY automigrate automigrate
RUN python -m pip install --no-cache-dir .
# Only reviewed package coordinates enter this networked build. Project files
# are supplied later to the offline container through stdin.
RUN for packages in 'react@18.3.1 react-dom@18.3.1' 'react@19.2.4 react-dom@19.2.4' \
    'react@16.14.0 react-dom@16.14.0' 'preact@8.5.3 preact-compat@3.19.0' \
    'preact@10.26.4' 'vue@2.7.16' 'vue@2.6.14 @vue/composition-api@1.7.2' 'vue@3.5.22'; \
    do npm install --prefix "$(mktemp -d)" --cache /opt/cache --ignore-scripts \
      --no-audit --no-fund $packages esbuild@0.25.10 || exit 1; done
ENV npm_config_offline=true npm_config_ignore_scripts=true npm_config_cache=/tmp/npm HOME=/tmp
USER 1000:1000
