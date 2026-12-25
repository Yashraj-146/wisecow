FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash cowsay fortune-mod fortunes-min socat \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin wisecow

# Debian installs fortune and cowsay in /usr/games.
ENV PATH=/usr/local/bin:/usr/bin:/bin:/usr/games

WORKDIR /app
COPY --chmod=0555 wisecow.sh ./

USER 10001:10001
EXPOSE 4499
ENTRYPOINT ["/app/wisecow.sh"]
