#!/usr/bin/env bash
# Prepare a checkout for the wired RE-SS-01 build, locally and in CI.
set -euo pipefail
cd "$(dirname "$0")/.."

cp arthur/feeds.lock feeds.conf
./scripts/feeds update -a
while read -r kind name source || [[ -n $kind ]]; do
    [[ -z $kind || $kind == \#* ]] && continue
    pin="${source##*^}"
    actual=$(git -C "feeds/$name" rev-parse HEAD)
    if [[ $actual != "$pin" ]]; then
        echo "Unexpected $name revision: $actual (expected $pin)" >&2
        exit 1
    fi
done < arthur/feeds.lock

python3 arthur/wired_luci.py
python3 arthur/wired_samba.py
./scripts/feeds update -i luci
./scripts/feeds install -p istore luci-app-store
./scripts/feeds install -a
if [[ ! -f package/feeds/istore/luci-app-store/Makefile ]]; then
    echo "iStore feed installation failed" >&2
    exit 1
fi

install -Dm644 arthur/kernel.config env/kernel-config
install -Dm644 arthur/files/etc/sysctl.d/99-openclash-neo.conf files/etc/sysctl.d/99-openclash-neo.conf
install -Dm755 arthur/files/etc/uci-defaults/95-arthur-zram files/etc/uci-defaults/95-arthur-zram
install -Dm755 arthur/files/etc/uci-defaults/zz-arthur-apk-feeds files/etc/uci-defaults/zz-arthur-apk-feeds
install -Dm755 arthur/files/usr/sbin/arthur-status files/usr/sbin/arthur-status
cp arthur/wired.config .config
make defconfig
if ! grep -qx 'CONFIG_PACKAGE_luci-app-store=y' .config; then
    grep -E 'PACKAGE_(luci-app-store|luci-lib-taskd|luci-compat|luci-lua-runtime|mount-utils|tar|libuci-lua|curl)(=| )' .config || true
    grep -A25 -E 'config PACKAGE_luci-app-store$' tmp/.config-package.in || true
    grep -A16 '^Package: luci-app-store$' tmp/.packageinfo || true
    grep -i 'luci-app-store' tmp/info/.files-packageinfo-* || true
fi
python3 arthur/check.py
