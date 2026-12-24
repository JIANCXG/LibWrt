"""Check the resolved OpenWrt configuration and the actual release payload."""
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

BOARD = 'jdcloud_re-ss-01'
DEVICE = 'CONFIG_TARGET_qualcommax_ipq60xx_DEVICE_' + BOARD
WIRELESS = re.compile(
    r'^(kmod-(ath.*|mac80211.*|cfg80211.*|mt76.*|rt2x00.*|qca-nss-drv-wifi.*)'
    r'|ath\d+k-.*|ipq-wifi-.*|wpad.*|hostapd.*|wpa-supplicant.*|wifi-scripts.*'
    r'|libiwinfo.*|rpcd-mod-iwinfo|ucode-mod-nl80211'
    r'|wireless-regdb.*|iw|iw-full|iwinfo|wpa-cli|wavemon|usteer|dawn)$'
)


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def check_packages(packages):
    bad = sorted(p for p in packages if WIRELESS.fullmatch(p))
    require(not bad, f'Wireless packages: {bad}')
    unused = {'kmod-phy-aquantia', 'kmod-phy-qca83xx', 'kmod-dsa-qca8k',
              'kmod-dsa', 'miniupnpd-iptables'} & packages
    require(not unused, f'Unwanted packages: {unused}')
    missing = {'luci-app-passwall', 'xray-core', 'luci-app-adguardhome', 'adguardhome',
               'luci-app-upnp', 'miniupnpd-nftables', 'luci-app-store', 'taskd',
               'luci-lib-taskd', 'luci-lib-xterm', 'luci-app-autoreboot',
               'luci-mod-network', 'luci-mod-status', 'rpcd-mod-luci', 'kmod-qca-ssdk',
               'kmod-qca-nss-drv', 'kmod-qca-nss-ecm', 'nss-firmware-ipq60xx',
               'kmod-qca-nss-drv-pppoe', 'kmod-qca-nss-drv-vlan-mgr',
               'luci-base', 'kmod-qca-nss-dp'} - packages
    require(not missing, f'Missing wired packages: {missing}')


def check_config(config):
    enabled = set(re.findall(r'^(CONFIG_[^=\n ]+)=y$', config, re.M))
    devices = {k for k in enabled if k.startswith('CONFIG_TARGET_') and '_DEVICE_' in k}
    require(devices == {DEVICE}, f'Unexpected device selection: {devices}')
    require('CONFIG_USE_APK' in enabled, 'APK support required for iStore')
    require('CONFIG_TARGET_MULTI_PROFILE' not in enabled, 'Multiple profiles enabled')
    require(not any(k.startswith('CONFIG_NSS_DRV_WIFI') for k in enabled), 'NSS Wi-Fi enabled')
    check_packages(set(re.findall(r'^CONFIG_PACKAGE_([^=\n ]+)=y$', config, re.M)))


def verify(folder):
    manifest, = folder.glob('*.manifest')
    check_packages({line.split()[0] for line in manifest.read_text().splitlines() if line})
    factory, = folder.glob('*-jdcloud_re-ss-01-squashfs-factory.bin')
    upgrade, = folder.glob('*-jdcloud_re-ss-01-squashfs-sysupgrade.bin')
    for image in (factory, upgrade):
        require(b'"jdcloud,re-ss-01"' in image.read_bytes()[-4096:], f'Bad metadata: {image}')
    with tarfile.open(upgrade) as archive:
        kernel, root = [archive.extractfile(f'sysupgrade-{BOARD}/{name}').read()
                        for name in ('kernel', 'root')]
    raw = factory.read_bytes()
    size = int.from_bytes(root[40:48], 'little')
    offset = 6144 * 1024
    require(raw.startswith(kernel) and 0 < len(kernel) <= offset, 'Kernel mismatch')
    require(root.startswith(b'hsqs') and 96 <= size <= len(root)
            and raw[offset:offset+size] == root[:size], 'SquashFS mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        dtb = Path(tmp) / 'board.dtb'
        fit = Path(tmp) / 'kernel.itb'
        fit.write_bytes(kernel)
        subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', '1', '-o', dtb, fit], check=True)
        tree = subprocess.check_output(['dtc', '-q', '-I', 'dtb', '-O', 'dts', dtb], text=True)
        require('jdcloud,re-ss-01' in tree, 'Wrong device tree')
        for node in ('wifi@c000000', 'remoteproc@cd00000'):
            block = re.search(r'\b' + node + r'\s*\{([^{}]*)', tree)
            require(block and 'status = "disabled";' in block[1], f'Enabled or missing: {node}')
        require('qcom,wlanredirect-enabled' not in tree and
                'qcom,wlan-dataplane-offload-enabled' not in tree, 'WLAN offload enabled')
        fs = Path(tmp) / 'root.squashfs'
        fs.write_bytes(root)
        paths = subprocess.check_output(['unsquashfs', '-ls', fs], text=True)
        bad = re.findall(r'^.*(?:/(?:ath11k|ath10k|iw|wifi|wpad|hostapd|wpa_supplicant|11-ath11k-caldata|11_fix_wifi_mac)(?:/|$)|/(?:ath11k\w*|mac80211|cfg80211)\.ko).*$', paths, re.M)
        bad += re.findall(r'^.*(?:/libiwinfo[^/]*|/rpcd/iwinfo\.so|/view/(?:network/wireless|status/(?:wireless|channel_analysis|include/60_wifi))\.js)(?:\.gz)?$', paths, re.M)
        require(not bad, f'Wireless files: {bad[:10]}')


if __name__ == '__main__':
    check_config(Path('.config').read_text())
    if len(sys.argv) > 1:
        verify(Path(sys.argv[1]))
