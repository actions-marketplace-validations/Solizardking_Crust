#!/bin/sh
# qemu.sh [DIR]: builds qemu-aarch64 in DIR (build/qemu); needs ninja-build pkg-config libglib2.0-dev flex bison python3-venv.
set -e; dir=$(realpath -m "${1:-$(dirname "$0")/build/qemu}"); v=qemu-11.1.1; mkdir -p "$dir"; cd "$dir"
curl -fsSLO https://download.qemu.org/$v.tar.xz
echo "079ffbff8a7111bbc89022107cbabf3bbfd614d5fc9d7cc675991196aca12482  $v.tar.xz" | sha256sum -c --quiet
tar xJf $v.tar.xz; cd "$v"
./configure --prefix="$dir" --target-list=aarch64-linux-user --disable-docs --disable-tools > ../log
make -j8 install >> ../log; cd ..; rm -r "$v" "$v.tar.xz"
