#!/bin/sh
# Optional, read-only preflight for an Arthur sysupgrade archive on the router.
set -eu
fail() { echo "$*" >&2; exit 1; }
[ "$#" -eq 1 ] && [ -f "$1" ] || fail "Usage: sh check-space.sh /tmp/...-sysupgrade.bin"
[ "$(cat /tmp/sysinfo/board_name)" = jdcloud,re-ss-01 ] || fail "Not RE-SS-01"
[ "$(wc -c < "$1")" -le 100000000 ] || fail "Image exceeds 100 MB"

sectors() {
    found=
    for part in /sys/block/mmcblk*/mmcblk*p*; do
        [ -r "$part/uevent" ] && grep -qx "PARTNAME=$1" "$part/uevent" || continue
        [ -z "$found" ] || fail "Ambiguous $1 partition"
        found=$(cat "$part/size")
    done
    case "$found" in ''|*[!0-9]*) fail "Missing or invalid $1 partition";; esac
    echo "$found"
}

dir=sysupgrade-jdcloud_re-ss-01
tar tf "$1" "$dir/kernel" "$dir/root" >/dev/null || fail "Invalid archive"
kernel=$(tar xOf "$1" "$dir/kernel" | wc -c)
root=$(tar xOf "$1" "$dir/root" | wc -c)
[ "$kernel" -gt 0 ] && [ "$root" -gt 0 ] || fail "Empty payload"
kpart=$(sectors 0:HLOS)
rpart=$(sectors rootfs)
[ "$kernel" -le "$((12 * 1024 * 1024))" ] && [ "$kernel" -le "$((kpart * 512))" ] || fail "Kernel too large"
# Match emmc_upgrade_tar's 64 KiB alignment and eight-sector wipe.
free=$((rpart * 512 - (root + 65535) / 65536 * 65536))
[ "$free" -ge 4096 ] || fail "Insufficient rootfs capacity"
echo "Bytes left after aligned root image: $free"
echo "Check backup and overlay space separately. No data written."
