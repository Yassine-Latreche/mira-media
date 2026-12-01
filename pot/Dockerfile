# PO token provider for YouTube (bgutil). Mints proof-of-origin tokens so
# yt-dlp can fetch from flagged datacenter IPs without login cookies.
# Pattern from driversti/ytdlp-telegram: upstream image lacks libexpat1,
# which jsdom needs — without it tokens are degraded and YouTube 403s them.
FROM brainicism/bgutil-ytdlp-pot-provider:2.0.2

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*
USER node
