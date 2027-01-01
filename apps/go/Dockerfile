FROM golang:1.27.5-bookworm AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -p 2 -mod=readonly -trimpath -o /out/bench-go .
FROM debian:bookworm-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=build /out/bench-go /usr/local/bin/bench-go
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/bench-go"]
