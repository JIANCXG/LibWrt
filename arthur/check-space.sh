#!/bin/sh
# Read-only preflight, also installed as /lib/upgrade/arthur-check.
# OpenWrt ash supports pipefail. Never accept a partial count after tar fails.
set -eu
set -o pipefail
fail() { echo "$*" >&2; exit 1; }
[ "$#" -ge 1 ] && [ "$#" -le 2 ] && [ -f "$1" ] ||
    fail "Usage: sh check-space.sh /tmp/...-sysupgrade.bin [backup.tgz]"
[ "$(cat /tmp/sysinfo/board_name)" = jdcloud,re-ss-01 ] || fail "Not RE-SS-01"
image=$1
[ "$(wc -c < "$image")" -le 100000000 ] || fail "Image exceeds 100 MB"

partition() {
    found=
    for part in /sys/block/mmcblk*/mmcblk*p*; do
        [ -r "$part/uevent" ] && grep -qx "PARTNAME=$1" "$part/uevent" || continue
        [ -z "$found" ] || fail "Ambiguous $1 partition"
        found=$part
    done
    [ -n "$found" ] || fail "Missing $1 partition"
    echo "$found"
}

sectors() {
    size=$(cat "$1/size") || fail "Cannot read $1/size"
    case "$size" in ''|*[!0-9]*) fail "Invalid $1/size";; esac
    echo "$size"
}

# emmc_upgrade_tar uses the first sysupgrade directory. Reject ambiguous
# archives and check the exact members that will be written, not the filename.
dir=sysupgrade-jdcloud_re-ss-01
gz=
[ "$(head -c 2 "$image")" != "$(printf '\037\213')" ] || gz=z
tar "t${gz}f" "$image" | awk -v dir="$dir/" '
    /^sysupgrade-.*\/$/ { if ($0 != dir) bad = 1; dirs++ }
    $0 == dir "kernel" { kernels++ }
    $0 == dir "root" { roots++ }
    END { exit (bad || dirs != 1 || kernels != 1 || roots != 1) }
' || fail "Expected a RE-SS-01 sysupgrade archive with one kernel and root. Do not use Factory."
kernel=$(tar "x${gz}Of" "$image" "$dir/kernel" | wc -c) || fail "Cannot read kernel"
root=$(tar "x${gz}Of" "$image" "$dir/root" | wc -c) || fail "Cannot read rootfs"
[ "$kernel" -gt 0 ] && [ "$root" -gt 0 ] || fail "Empty payload"
kdev=$(partition 0:HLOS)
rdev=$(partition rootfs)
[ "${kdev%/*}" = "${rdev%/*}" ] || fail "Kernel and rootfs on different devices"
kpart=$(sectors "$kdev")
rpart=$(sectors "$rdev")
[ "$kernel" -le "$((6 * 1024 * 1024))" ] && [ "$kernel" -le "$((kpart * 512))" ] || fail "Kernel too large"
# emmc_upgrade_tar aligns root to 64 KiB, then wipes eight sectors or
# emmc_copy_config writes the real backup at that same offset.
free=$((rpart * 512 - (root + 65535) / 65536 * 65536))
[ "$free" -ge 4096 ] || fail "Insufficient rootfs capacity"
if [ "$#" -eq 2 ]; then
    [ -f "$2" ] && [ -s "$2" ] || fail "Missing or empty configuration backup"
    backup=$(wc -c < "$2")
    [ "$free" -ge "$backup" ] || fail "Insufficient space for configuration backup"
fi
echo "Bytes left after aligned root image: $free"
echo "Check overlay space separately. No data written."
