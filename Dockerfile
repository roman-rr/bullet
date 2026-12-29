# PRism as a small server: open http://localhost:8642/<repo>/pull/<number>
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
# a clone mounted from the host belongs to another user; reading it is all the server does
RUN git config --system --add safe.directory '*'
# the TypeScript reader; Python repos are read without it
RUN pip install --no-cache-dir tree-sitter tree-sitter-typescript
WORKDIR /app
COPY prism/ prism/
ENV PRISM_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8642
CMD ["python", "-m", "prism", "serve", "--host", "0.0.0.0", "--port", "8642"]
