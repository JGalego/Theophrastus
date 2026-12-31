FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS download
ADD --checksum=sha256:2c4bf79b845b1b8b53762ab16326ba1833221b7d169df0c3a58999d9340d9d23 https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2026-12-31/oss-cad-suite-linux-x64-20261231.tgz /suite.tgz
WORKDIR /opt
SHELL ["/bin/bash", "-euc"]
RUN tar --extract --gzip --file /suite.tgz --no-same-owner --exclude '*/python3.11/test' --exclude '*/python3.11/config-*' \
        oss-cad-suite/bin/{bitwuzla,iverilog,sby,tabbypy3,yosys,yosys-abc,yosys-smtbmc,yosys-witness,vvp,z3} \
        oss-cad-suite/lib/{ivl,ld-linux-x86-64.so.2,libbz2.so.1.0,libc.so.6,libffi.so.8,libgcc_s.so.1,libm.so.6,libpython3.11.so.1.0,libreadline.so.8,libsqlite3.so.0,libstdc++.so.6,libtcl8.6.so,libtinfo.so.6,libvvp.so.1,libvvp.so.1.14.0,libz.so.1,python3.11,tcl8.6} \
        oss-cad-suite/libexec/{iverilog,ivl,ivlpp,python3.11,sby,yosys,yosys-abc,yosys-smtbmc,yosys-witness,vvp,z3} \
        oss-cad-suite/license/LICENSE.{bitwuzla,cadical,iverilog,python3,sby,symfpu,yosys,z3} \
        oss-cad-suite/share/yosys \
    && find oss-cad-suite/lib/python3.11/site-packages -mindepth 1 -maxdepth 1 ! -name 'click*' -exec rm -rf {} +

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
COPY --from=download /opt/oss-cad-suite /opt/oss-cad-suite
ENV PATH=/opt/oss-cad-suite/bin:$PATH
USER nobody
RUN sby --version && yosys --version && bitwuzla --version && iverilog -V > /dev/null && vvp -V > /dev/null
WORKDIR /work
