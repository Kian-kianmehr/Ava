# syntax=docker/dockerfile:1.7
FROM rust:1.85-bookworm AS builder
WORKDIR /app
COPY Cargo.toml ./
COPY src ./src
COPY migrations ./migrations
RUN cargo build --release --bin ava-generation-api

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/target/release/ava-generation-api /usr/local/bin/ava-generation-api
ENV LISTEN_ADDR=0.0.0.0:8080
EXPOSE 8080
CMD ["ava-generation-api"]
