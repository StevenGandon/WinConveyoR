# Build context: the repository root (see hosting/docker-compose.yaml)
FROM python:3.12-slim

WORKDIR /opt/wcr

COPY hosting/mirror-server/requirements.txt hosting/mirror-server/requirements.txt
RUN pip install --no-cache-dir -r hosting/mirror-server/requirements.txt

COPY assets/wizard assets/wizard
COPY hosting/mirror-server hosting/mirror-server
COPY hosting/source hosting/source

RUN for tool in wcrmirror wcrmgr wcrpackager wcrgenkey wcrgencert; do \
        printf '#!/bin/sh\nexec python /opt/wcr/hosting/mirror-server/%s.py "$@"\n' "$tool" > "/usr/local/bin/$tool"; \
    done && \
    printf '#!/bin/sh\nexec python /opt/wcr/hosting/source/wcrsource.py "$@"\n' > /usr/local/bin/wcrsource && \
    chmod +x /usr/local/bin/wcr*

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 WCR_DIR=/mnt/mirror
USER 1000:1000
WORKDIR /mnt/mirror

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 1674), 3).close()"

EXPOSE 1674

CMD ["wcrmirror"]
