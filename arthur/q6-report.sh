#!/bin/sh
# Read-only snapshots for comparing two boots. Never read physical memory.
dt=/sys/firmware/devicetree/base
[ -r "$dt/compatible" ] || dt=/proc/device-tree
compatible=$(tr '\000' '\n' < "$dt/compatible") || exit 1
if [ "$(printf '%s\n' "$compatible" | head -n 1)" != jdcloud,re-ss-01 ]; then
	echo "Expected JDCloud RE-SS-01" >&2
	exit 1
fi
printf 'compatible=%s\n' "$(printf '%s' "$compatible" | tr '\n' ' ')"

show_node() {
	local node="$1" status=default prop
	if [ ! -d "$node" ]; then
		printf '%s missing\n' "$node"
		return
	fi
	[ ! -r "$node/status" ] || status=$(tr -d '\000' < "$node/status")
	printf '%s status=%s' "$node" "$status"
	[ ! -e "$node/no-map" ] || printf ' no-map'
	for prop in reg phandle memory-region; do
		[ -r "$node/$prop" ] || continue
		# DT cells use big endian byte order, independent of the CPU.
		printf ' %s=' "$prop"
		hexdump -v -e '4/1 "%02x" " "' "$node/$prop" || exit 1
	done
	printf '\n'
}

for node in "$dt"/reserved-memory/*; do
	[ ! -d "$node" ] || show_node "$node"
done
for name in remoteproc@cd00000 wifi@c000000 nss-common nss@40000000; do
	show_node "$dt/soc@0/$name"
done
awk '/^(MemTotal|MemAvailable):/ {print}' /proc/meminfo
if [ -r /proc/iomem ]; then
	awk '/^[ \t]*[0-9a-fA-F]+-[0-9a-fA-F]+ : (System RAM|reserved)$/ {print}' /proc/iomem
fi

# Only extract address ranges and counts, never full log lines or boot args.
dmesg 2>/dev/null | awk '
	/Kernel command line:/ {next}
	/OF: reserved mem:|Reserved memory:/ {
		if (n++ < 24 && match($0, /0x[0-9a-fA-F]+(\.\.|-)0x[0-9a-fA-F]+/))
			print "boot_reserved=" substr($0, RSTART, RLENGTH)
	}
	/[Nn][Ss][Ss]/ && /firmware|Firmware/ {fw++}
	END {printf "visible_reserved_messages=%d visible_nss_firmware_messages=%d\n", n, fw}
'
