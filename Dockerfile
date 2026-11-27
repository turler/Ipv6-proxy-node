FROM debian:bookworm-slim AS build
RUN apt-get update \
 && apt-get install -y --no-install-recommends git build-essential ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch 0.9.4 https://github.com/z3apa3a/3proxy.git /src
WORKDIR /src
RUN make -f Makefile.Linux

FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends iproute2 python3 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/bin/3proxy /usr/local/bin/3proxy
COPY entrypoint.py /entrypoint.py
ENTRYPOINT ["python3", "/entrypoint.py"]
