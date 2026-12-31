FROM node@sha256:f9ab18e354e6855ae56ef2b290dd225c1e51a564f87584b9bd21dd651838830e AS legacy
FROM reforge-upgrade:local AS seed
USER root
COPY docker/angular_cache.py /opt/angular_cache.py
RUN npm_config_offline=false npm_config_cache=/opt/angular-cache python /opt/angular_cache.py

FROM reforge-upgrade:local
COPY --from=legacy /usr/local/bin/node /opt/node18/node
COPY --from=seed /opt/angular-cache /opt/angular-cache
COPY --from=seed /opt/angular /opt/angular
COPY docker/angular_run.py /opt/angular_run.py
ENV NG_CLI_ANALYTICS=false NG_DISABLE_VERSION_CHECK=true
USER 1000:1000
