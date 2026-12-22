# syntax=docker/dockerfile:1.7
FROM rust:1.85-bookworm AS builder
WORKDIR /app
COPY Cargo.toml ./
COPY ava-common ./ava-common
COPY ava-config ./ava-config
COPY ava-core ./ava-core
COPY ava-ai ./ava-ai
COPY ava-tts ./ava-tts
COPY ava-storage ./ava-storage
COPY ava-generation ./ava-generation
COPY ava-api ./ava-api
COPY ava-worker ./ava-worker
RUN cargo build --release -p ava-api -p ava-worker

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/target/release/ava-api /usr/local/bin/ava-api
COPY --from=builder /app/target/release/ava-worker /usr/local/bin/ava-worker
ENV LISTEN_ADDR=0.0.0.0:8080
EXPOSE 8080
CMD ["ava-api"]
