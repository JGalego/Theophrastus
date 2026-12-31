# Compiles CBMC to WebAssembly for the playground.
FROM scratch AS download
ADD --checksum=sha256:217e5ed631bbd4b39659fde37a603482003605abd4cb2586b09c2da344d925db https://github.com/diffblue/cbmc/archive/refs/tags/cbmc-6.11.0.tar.gz /cbmc.tar.gz
ADD --checksum=sha256:e54afa3c192c1753bc8075c0c7e126d5c495d9066e3f90a2588091149ac9ca40 https://deb.debian.org/debian/pool/main/m/minisat2/minisat2_2.2.1.orig.tar.gz /minisat.tar.gz

FROM emscripten/emsdk:7.0.5@sha256:b65cf3fb6a6737d45401458342164e1e5a1f20b5917bc4dc6c445bae6a0f10c1 AS build
RUN apt-get update && apt-get install --yes --no-install-recommends bison flex patch
WORKDIR /cbmc
RUN --mount=from=download,target=/download \
    tar xf /download/cbmc.tar.gz --strip-components=1 \
    && mkdir minisat-2.2.1 \
    && tar xf /download/minisat.tar.gz --strip-components=1 --directory minisat-2.2.1 \
    && patch --directory minisat-2.2.1 --strip=1 < scripts/minisat-2.2.1-patch
COPY library.patch library.py /
RUN patch --strip=1 < /library.patch && cd src && python3 /library.py
# The standard library of Emscripten no longer includes these headers by itself.
RUN make --directory src --jobs 4 cbmc.dir BUILD_ENV=Unix EXEEXT=.mjs CXXFLAGS="-O2 -w" \
    CC=emcc CXX="em++ -fwasm-exceptions -include algorithm -include fstream -include iterator" \
    AR=emar LINKLIB='emar rcs $@ $^' HOSTCXX=g++ HOSTLINKFLAGS= \
    LINKFLAGS="-O2 -sMODULARIZE -sEXPORT_ES6 -sENVIRONMENT=worker -sINVOKE_RUN=0 \
        -sINITIAL_MEMORY=64MB -sALLOW_MEMORY_GROWTH -sMAXIMUM_MEMORY=2GB -sSTACK_SIZE=16MB \
        -sFORCE_FILESYSTEM -sEXPORTED_RUNTIME_METHODS=FS,callMain"

FROM scratch
COPY --from=build /cbmc/src/cbmc/cbmc.mjs /cbmc/src/cbmc/cbmc.wasm /
