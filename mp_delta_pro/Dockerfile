# Local Build by HAOS Supervisor, amd64. No pre-built community app required.
FROM debian:bookworm-slim
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bash build-essential ca-certificates curl gzip patch python3 python3-venv tar util-linux \
    && groupadd -g 1000 mp && useradd --home-dir /data --no-create-home --uid 1000 --gid 1000 --shell /usr/sbin/nologin mp \
    && install -d /opt/mp /run/mp && rm -rf /var/lib/apt/lists/*

COPY klipper/ /build/klipper/
RUN bash /build/klipper/build.sh
COPY web/ /build/web/
RUN bash /build/web/build.sh
COPY screen/ /build/screen/
RUN bash /build/screen/build.sh && rm -rf /var/lib/apt/lists/*
COPY runtime/ /opt/mp/runtime/
# Keep the tested Pi port and UI build reproducible. Exercise the final,
# patched versions against the same dictionaries and the offline test cases.
RUN bash /opt/mp/runtime/check_build.sh
# Moonraker writes its last-known-good config next to the read-only template.
# Only this one file is writable by mp. Force a fresh backup on the first test.
RUN install -o mp -g mp -m 0600 /opt/mp/moonraker-test.conf /opt/mp/.moonraker-test.conf.bkp \
    && touch -d @0 /opt/mp/.moonraker-test.conf.bkp \
    && setpriv --reuid=mp --regid=mp --clear-groups sh -ec \
        'test -w /opt/mp/.moonraker-test.conf.bkp && test ! -w /opt/mp/moonraker-test.conf && test ! -w /opt/mp'
RUN python3 -m compileall -q /opt/mp/runtime && test -x /opt/mp/start-web \
    && test -x /opt/mp/start-moonraker && test -x /opt/mp/start-screen
WORKDIR /opt/mp
ENTRYPOINT ["/usr/bin/python3", "/opt/mp/runtime/start.py"]
