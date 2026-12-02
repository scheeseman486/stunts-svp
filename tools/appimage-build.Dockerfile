FROM rust:1.97-bookworm@sha256:0e2bcaef56d041a486784e54104a81aebe0da44bd03019bd70bc0401e42e4a97 AS rust

FROM ubuntu:24.04@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2 AS appimage
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
    build-essential ca-certificates cargo cmake curl file gdb git ninja-build patchelf \
    pkg-config python3 python3-pip python3-tk squashfs-tools xz-utils zstd \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m pip install --break-system-packages --no-cache-dir --only-binary=:all: \
    numpy==2.2.6 Pillow==13.0.0
# The distribution's Node executable loads builtins from fixed host paths.
RUN curl --fail --location --retry 3 https://nodejs.org/dist/v22.15.0/node-v22.15.0-linux-x64.tar.xz -o /tmp/node.tar.xz \
    && echo 'dafe2e8f82cb97de1bd10db9e2ec4c07bbf53389b0799b1e095a918951e78fd4  /tmp/node.tar.xz' | sha256sum -c - \
    && tar -xJOf /tmp/node.tar.xz node-v22.15.0-linux-x64/bin/node > /usr/local/bin/node \
    && chmod 755 /usr/local/bin/node && rm /tmp/node.tar.xz
COPY build_resources.py /tmp/stunts-build-resources.py
RUN curl --fail --location --retry 3 https://github.com/libsdl-org/SDL/releases/download/release-3.4.0/SDL3-3.4.0.tar.gz -o /tmp/sdl.tar.gz \
    && echo '082cbf5f429e0d80820f68dc2b507a94d4cc1b4e70817b119bbb8ec6a69584b8  /tmp/sdl.tar.gz' | sha256sum -c - \
    && tar -xf /tmp/sdl.tar.gz -C /tmp \
    && python3 /tmp/stunts-build-resources.py -- cmake -S /tmp/SDL3-3.4.0 -B /tmp/sdl-build -G Ninja \
       -DCMAKE_BUILD_TYPE=Release -DSDL_UNIX_CONSOLE_BUILD=ON -DSDL_TEST_LIBRARY=OFF \
       -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF \
    && python3 /tmp/stunts-build-resources.py -- cmake --build /tmp/sdl-build -j1 \
    && cmake --install /tmp/sdl-build && ldconfig \
    && rm -rf /tmp/SDL3-3.4.0 /tmp/sdl.tar.gz /tmp/sdl-build /tmp/stunts-build-resources.py

# The assembler's lockfile uses Cargo format 4.
COPY --from=rust /usr/local/rustup/toolchains/1.97.1-x86_64-unknown-linux-gnu/bin /opt/rust/bin
COPY --from=rust /usr/local/rustup/toolchains/1.97.1-x86_64-unknown-linux-gnu/lib /opt/rust/lib
ENV PATH="/opt/rust/bin:${PATH}"

# The artwork manifest validates PNG containers byte for byte.
COPY build_resources.py /tmp/stunts-build-resources.py
RUN curl --fail --location --retry 3 https://github.com/zlib-ng/zlib-ng/archive/refs/tags/2.3.3.tar.gz -o /tmp/zlib-ng.tar.gz \
    && echo 'f9c65aa9c852eb8255b636fd9f07ce1c406f061ec19a2e7d508b318ca0c907d1  /tmp/zlib-ng.tar.gz' | sha256sum -c - \
    && tar -xf /tmp/zlib-ng.tar.gz -C /tmp \
    && python3 /tmp/stunts-build-resources.py -- cmake -S /tmp/zlib-ng-2.3.3 -B /tmp/zlib-ng-build -G Ninja \
       -DCMAKE_BUILD_TYPE=Release -DZLIB_COMPAT=ON -DZLIB_ENABLE_TESTS=OFF \
    && python3 /tmp/stunts-build-resources.py -- cmake --build /tmp/zlib-ng-build -j1 \
    && cmake --install /tmp/zlib-ng-build && ldconfig \
    && rm -rf /tmp/zlib-ng-2.3.3 /tmp/zlib-ng.tar.gz /tmp/zlib-ng-build /tmp/stunts-build-resources.py

FROM rust AS windows-rust
RUN rustup target add --toolchain 1.97.1 x86_64-pc-windows-gnu

FROM appimage AS windows
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
    gcc-mingw-w64-x86-64 g++-mingw-w64-x86-64 msitools p7zip-full \
    && rm -rf /var/lib/apt/lists/*
COPY --from=windows-rust /usr/local/rustup/toolchains/1.97.1-x86_64-unknown-linux-gnu/lib/rustlib/x86_64-pc-windows-gnu /opt/rust/lib/rustlib/x86_64-pc-windows-gnu
