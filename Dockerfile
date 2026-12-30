# Bullet as a small server: open http://localhost:8642/<repo>/pull/<number>
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
# a clone mounted from the host belongs to another user; reading it is all the server does
RUN git config --system --add safe.directory '*'
# the TypeScript reader; Python repos are read without it
RUN pip install --no-cache-dir tree-sitter tree-sitter-typescript
WORKDIR /app
# draws the charts written in a pull request's description; kept in the image, so the page asks nothing outside
ADD https://cdn.jsdelivr.net/npm/mermaid@13.0.0/dist/mermaid.min.js static/mermaid.min.js
COPY bullet/ bullet/
ENV BULLET_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8642
CMD ["python", "-m", "bullet", "serve", "--host", "0.0.0.0", "--port", "8642"]
