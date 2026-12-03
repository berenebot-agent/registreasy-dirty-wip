# syntax=docker/dockerfile:1
# The upstream Docker Distribution v3 binary does all image storage and transfer.
FROM registry:3 AS distribution
FROM nginx:1.28-alpine

RUN apk add --no-cache apache2-utils bash tini python3 py3-cryptography ca-certificates tzdata
COPY --from=distribution /bin/registry /usr/local/bin/registry
COPY registry.yml /etc/distribution/config.yml
COPY nginx.conf /etc/nginx/nginx.conf
COPY registry-proxy.conf /etc/nginx/registry-proxy.conf
COPY app-proxy.conf /etc/nginx/app-proxy.conf
COPY entrypoint.sh /usr/local/bin/registreasy-entrypoint
COPY inventory.py maintenance.py telemetry.py /opt/registreasy/
COPY quollcall/ /opt/registreasy/quollcall/
COPY web/ /opt/registreasy/web/
RUN chmod 0755 /usr/local/bin/registreasy-entrypoint \
    && mkdir -p /data /run/registreasy

ARG REGISTREASY_VERSION=dev
ENV OTEL_TRACES_EXPORTER=none REGISTREASY_VERSION=$REGISTREASY_VERSION
EXPOSE 5000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:5003/healthz || exit 1

ENTRYPOINT ["/sbin/tini", "--", "/usr/local/bin/registreasy-entrypoint"]
