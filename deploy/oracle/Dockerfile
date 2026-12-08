# Cloud 360 public showcase: read-only dashboard served from a reviewed snapshot (no kits, no credentials).
# Multi-arch base pinned by digest (resolved to linux/arm64 on the Oracle A1 VPS).
FROM python:3.10-slim@sha256:6ff506466f8b1e981719b468cc0023b8ef000b983cdec0eafe119d01f379e31d
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --chown=0:0 . /app
RUN find /app -type d -exec chmod 555 {} + && find /app -type f -exec chmod 444 {} +
USER 65534:65534
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8765/metrics', headers={'Host': '127.0.0.1:8765'}), timeout=4)"]
ENTRYPOINT ["python", "-B", "-m", "cloud360.showcase", "serve"]
