# One installed REI package for the Adaptive and Independent servers.
FROM python:3.13-slim
LABEL org.opencontainers.image.version="1.3.0" \
      org.opencontainers.image.source="https://github.com/ted-peters/RecursiveEpistemicIntelligence"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY rei0/*.py rei0/local_ai_ui.html ./rei0/
COPY rei0/data/*.json ./rei0/data/
RUN python -m pip install --no-cache-dir .
# Import the installed wheel to exercise its packaged UI and data.
WORKDIR /srv
USER 65532:65532
EXPOSE 7861
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7861/health',timeout=2)" || exit 1
CMD ["python","-m","rei0.local_ai_cli","serve","--host","0.0.0.0","--allow-remote-bind"]
