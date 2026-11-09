# syntax=docker/dockerfile:1
# Imagen MRED de XoneMonitorCore para UN entorno: la imagen generica + dist/<entorno>/ de
# Mred_Monitor horneado en /app/Monitor (rutas ya reescritas al contenedor) y el
# appsettings.Docker.json de ese entorno. Sin secretos: llegan en runtime por AddKeyPerFile
# (SECRETS_MOUNT_PATH) y la credencial Firebase se monta como fichero.
#
# No se construye a mano: lo hace build_image.py, que prepara y verifica el staging.
# La base corre como root (sin USER), por eso no hace falta --chown.
ARG MONITOR_VERSION
FROM registry.xonefactory.ai/mred/xone-monitor-core:${MONITOR_VERSION}

ARG MONITOR_VERSION
ARG ENTORNO
LABEL org.opencontainers.image.title="xone-monitor-core-mred" \
      org.opencontainers.image.version="${MONITOR_VERSION}-${ENTORNO}" \
      xone.mred.entorno="${ENTORNO}"

COPY Monitor/ /app/Monitor/
COPY appsettings.Docker.json /app/appsettings.Docker.json
