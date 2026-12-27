"""Check the resolved OpenWrt configuration and the actual release payload."""
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

MAX_IMAGE_BYTES = 100_000_000
KERNEL_BYTES = 6 * 1024 * 1024
BOARD = 'jdcloud_re-ss-01'
Q6 = '/reserved-memory/memory@4ab00000'
NSS = '/reserved-memory/memory@40000000'
DEVICE = 'CONFIG_TARGET_qualcommax_ipq60xx_DEVICE_' + BOARD
OVERLAY = ('etc/sysctl.d/99-openclash-neo.conf', 'etc/uci-defaults/95-arthur-zram',
           'etc/uci-defaults/zz-arthur-apk-feeds', 'usr/sbin/arthur-status')
ZRAM_OPTIONS = {'SWAP', 'ZRAM_BACKEND_LZO', 'ZRAM_BACKEND_LZ4', 'ZRAM_BACKEND_ZSTD'}
WIRELESS = re.compile(
    r'^(kmod-(ath.*|mac80211.*|cfg80211.*|mt76.*|rt2x00.*|qca-nss-drv-wifi.*)'
    r'|ath\d+k-.*|ipq-wifi-.*|wpad.*|hostapd.*|wpa-supplicant.*|wifi-scripts.*'
    r'|libiwinfo.*|rpcd-mod-iwinfo|ucode-mod-nl80211'
    r'|wireless-regdb.*|iw|iw-full|iwinfo|wpa-cli|wavemon|usteer|dawn)$'
)
NSS_WIFI_CLIENTS = {'kmod-qca-nss-drv-gre', 'kmod-qca-nss-drv-mirror',
                    'kmod-qca-nss-drv-eogremgr'}
OPENCLASH_NEO_DEPS = {
    'bash', 'ca-bundle', 'curl', 'dnsmasq-full', 'flock', 'ip-full',
    'kmod-inet-diag', 'kmod-nft-tproxy', 'kmod-tun', 'libc', 'luci-compat',
    'ruby', 'ruby-base64', 'ruby-digest', 'ruby-fileutils', 'ruby-gems',
    'ruby-json', 'ruby-open3', 'ruby-openssl', 'ruby-securerandom',
    'ruby-socket', 'ruby-tempfile', 'ruby-timeout', 'ruby-uri', 'ruby-yaml',
    'ruby-zlib', 'unzip',
}


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def check_packages(packages):
    missing = sorted(OPENCLASH_NEO_DEPS - packages)
    require(not missing, f'Missing OpenClash Neo 0.48.2.6 dependencies: {missing}')
    bad = sorted(p for p in packages if WIRELESS.fullmatch(p))
    require(not bad, f'Wireless packages: {bad}')
    unused = ({'kmod-phy-aquantia', 'kmod-phy-qca83xx', 'kmod-dsa-qca8k',
               'kmod-dsa', 'miniupnpd-iptables', 'luci-app-adguardhome', 'adguardhome',
               'htop', 'iperf3', 'libiperf3'} | NSS_WIFI_CLIENTS) & packages
    require(not unused, f'Unwanted packages: {unused}')
    missing = {'v2ray-geoip', 'v2ray-geosite', 'geoview',
               'kmod-usb3', 'kmod-usb-dwc3-qcom', 'kmod-usb-storage', 'automount',
               'kmod-qca-nss-drv-bridge-mgr', 'luci-app-passwall', 'xray-core',
               'luci-app-upnp', 'miniupnpd-nftables', 'luci-app-store', 'taskd',
               'luci-app-samba4', 'samba4-server', 'wsdd2', 'avahi-dbus-daemon',
               'kmod-zram', 'zram-swap',
               'luci-lib-taskd', 'luci-lib-xterm', 'luci-app-autoreboot',
               'luci-mod-network', 'luci-mod-status', 'rpcd-mod-luci', 'kmod-qca-ssdk',
               'kmod-qca-nss-drv', 'kmod-qca-nss-ecm', 'nss-firmware-ipq60xx',
               'kmod-qca-nss-drv-pppoe', 'kmod-qca-nss-drv-vlan-mgr',
               'luci-base', 'luci-theme-argon', 'kmod-qca-nss-dp'} - packages
    require(not missing, f'Missing wired packages: {missing}')


def check_config(config):
    enabled = set(re.findall(r'^(CONFIG_[^=\n ]+)=y$', config, re.M))
    devices = {k for k in enabled if k.startswith('CONFIG_TARGET_') and '_DEVICE_' in k}
    require(devices == {DEVICE}, f'Unexpected device selection: {devices}')
    require('CONFIG_CCACHE' in enabled, 'ccache disabled after defconfig')
    require('CONFIG_USE_APK' in enabled, 'APK support required for iStore')
    require(not {'CONFIG_FEED_istore', 'CONFIG_FEED_video'} & enabled,
            'Unavailable iStore or video APK index enabled')
    missing = {'CONFIG_KERNEL_' + name for name in ZRAM_OPTIONS} - enabled
    require(not missing, f'Missing swap or compression options: {sorted(missing)}')
    require('CONFIG_TARGET_MULTI_PROFILE' not in enabled, 'Multiple profiles enabled')
    require(not any(k.startswith('CONFIG_NSS_DRV_WIFI') for k in enabled), 'NSS Wi-Fi enabled')
    modules = set(re.findall(r'^CONFIG_PACKAGE_([^=\n ]+)=m$', config, re.M))
    require(not (NSS_WIFI_CLIENTS & modules), 'NSS GRE, Mirror and EoGRE must be disabled')
    check_packages(set(re.findall(r'^CONFIG_PACKAGE_([^=\n ]+)=y$', config, re.M)))


def check_kernel(text):
    active = set(re.findall(r'^CONFIG_(\w+)=[ym]$', text, re.M))
    forbidden = {'QCA808X_PHY', 'QCOM_Q6V5_WCSS', 'QCOM_Q6V5_WCSS_SEC',
                 'ATH11K', 'ATH11K_AHB', 'ATH11K_PCI'} & active
    require(not forbidden, f'Unexpected kernel drivers: {forbidden}')
    require('CONFIG_QCA807X_PHY=y' in text.splitlines(), 'Missing QCA8075 driver')
    missing = (ZRAM_OPTIONS | {'ZRAM', 'ZSMALLOC'}) - active
    require(not missing, f'Missing kernel swap support: {sorted(missing)}')
    require('ZRAM_WRITEBACK' not in active, 'ZRAM must not write back to storage')


def check_staging():
    paths = [(Path('arthur/kernel.config'), Path('env/kernel-config'))]
    paths += [(Path('arthur/files') / p, Path('files') / p) for p in OVERLAY]
    for source, dest in paths:
        require(dest.is_file() and dest.read_bytes() == source.read_bytes(),
                f'Missing or stale {dest}. Run bash arthur/prepare.sh first.')
    require(os.access('files/usr/sbin/arthur-status', os.X_OK), 'arthur-status is not executable')


def check_repositories(distfeeds, compat):
    def active(data):
        return {line.strip() for line in data.decode().splitlines()
                if line.strip() and not line.lstrip().startswith('#')}

    feeds = active(distfeeds)
    require(not any(url.endswith(('/istore/packages.adb', '/video/packages.adb')) for url in feeds),
            'Unavailable iStore or video APK index in distfeeds.list')
    for repo in ('base', 'luci', 'packages', 'routing', 'telephony'):
        suffix = f'/packages/aarch64_cortex-a53/{repo}/packages.adb'
        require(any(url.endswith(suffix) for url in feeds), f'Missing APK feed: {repo}')
    require(any(url.endswith('/targets/qualcommax/ipq60xx/packages/packages.adb') for url in feeds),
            'Missing target APK feed')
    require('https://istore.istoreos.com/repo-apk/all/compat/packages.adb' in active(compat),
            'Missing iStore compatibility feed')


def check_runtime(fs, paths):
    def contents(path):
        return subprocess.check_output(['unsquashfs', '-cat', fs, path])

    check_repositories(contents('etc/apk/repositories.d/distfeeds.list'),
                       contents('etc/apk/repositories.d/compat.list'))
    installed = {path: contents(path) for path in OVERLAY}
    for path, data in installed.items():
        require(data == (Path('arthur/files') / path).read_bytes(),
                f'Missing or stale {path} in the firmware')
    require(b'vm.overcommit_memory = 1' in installed['etc/sysctl.d/99-openclash-neo.conf'].splitlines(),
            'Missing OpenClash Neo memory setting in the firmware')
    affinity = 'etc/init.d/set-irq-affinity'
    require(contents(affinity) == (Path('target/linux/qualcommax/base-files') / affinity).read_bytes(),
            'Unexpected packet steering script')
    for service in ('zram', 'samba4', 'wsdd2', 'qca-nss-ecm', 'qca-nss-drv',
                    'set-irq-affinity', 'smp_affinity'):
        require(re.search(r'/etc/rc\.d/S[0-9]{2}' + re.escape(service) + r'(?: -> [^\n]+)?$', paths, re.M),
                f'Missing startup link for {service}')
    samba = contents('etc/init.d/samba4')
    require(b'ARTHUR_HAS_SHARE' in samba and b'always_on' in samba, 'Missing Samba demand check')
    require(b'PROCD_RELOAD_DELAY=2000' in contents('etc/init.d/wsdd2'), 'Missing wsdd2 reload delay')


def check_size(image):
    size = image.stat().st_size
    print(f'{image.name}: {size:,} bytes, limit {MAX_IMAGE_BYTES:,}')
    require(0 < size <= MAX_IMAGE_BYTES, f'Invalid firmware size: {image.name}')


def check_kernel_size(size):
    require(0 < size <= KERNEL_BYTES, f'Invalid kernel size: {size:,} bytes (limit 6 MiB)')
    report = (f'Kernel FIT: {size:,} / {KERNEL_BYTES:,} bytes ({size / KERNEL_BYTES:.2%}), '
              f'{KERNEL_BYTES - size:,} bytes free')
    print(report)
    if size * 10 >= KERNEL_BYTES * 9:
        print(f'::warning::Kernel slot at least 90% full. {report}')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as summary:
            print(f'- {report}', file=summary)


def read_upgrade(image):
    directory = f'sysupgrade-{BOARD}'
    with tarfile.open(image) as archive:
        members = archive.getmembers()
        require([m.name for m in members if m.isdir() and m.name.startswith('sysupgrade-')]
                == [directory], 'Unexpected sysupgrade directory')
        payloads = []
        for name in ('kernel', 'root'):
            found = [m for m in members if m.name == f'{directory}/{name}']
            require(len(found) == 1 and found[0].isfile() and found[0].size > 0,
                    f'Expected one non-empty sysupgrade {name}')
            payloads.append(found[0])
        check_kernel_size(payloads[0].size)
        return [archive.extractfile(member).read() for member in payloads]


def fdt_get(blob, node, key, kind='s'):
    return subprocess.check_output(['fdtget', '-t', kind, blob, node, key], text=True).strip()


def check_board(dtb):
    """Validate the compiled DTB, including references resolved by the linker."""
    def cells(node, key):
        return [int(v, 16) for v in fdt_get(dtb, node, key, 'x').split()]

    def status(node):
        props = subprocess.check_output(['fdtget', '-p', dtb, node], text=True).split()
        return fdt_get(dtb, node, 'status') if 'status' in props else 'okay'

    require(fdt_get(dtb, '/', 'compatible').split() == ['jdcloud,re-ss-01', 'qcom,ipq6018'],
            'Wrong device tree')
    wcss = '/soc@0/remoteproc@cd00000'
    for node in (wcss, '/soc@0/wifi@c000000'):
        require(status(node) == 'disabled', f'Enabled or missing: {node}')
    for node in ('/soc@0/nss-common', '/soc@0/nss@40000000'):
        require(status(node) in ('ok', 'okay'), f'Disabled NSS node: {node}')
    require(cells('/soc@0/nss@40000000', 'qcom,load-addr') == [0x40000000],
            'Unexpected NSS load address')
    for node, address, size in ((NSS, 0x40000000, 0x01000000), (Q6, 0x4ab00000, 0x03700000)):
        require(cells(node, 'reg') == [0, address, 0, size], f'Unexpected region: {node}')
        require('no-map' in subprocess.check_output(['fdtget', '-p', dtb, node], text=True).split(),
                f'Missing no-map: {node}')
        require(status(node) in ('okay', 'ok'), f'Unexpected reservation status: {node}')
    q6 = cells(Q6, 'phandle')
    nss = cells(NSS, 'phandle')
    require(len(q6) == len(nss) == 1 and q6 != nss and q6[0] and nss[0], 'Bad memory phandles')
    require(cells(wcss, 'memory-region') == q6, 'Unexpected WCSS memory')
    require(cells('/soc@0/nss-common', 'memory-region') == nss, 'Unexpected NSS memory')
    tree = subprocess.check_output(['dtc', '-q', '-s', '-I', 'dtb', '-O', 'dts', dtb], text=True)
    require('qcom,wlanredirect-enabled' not in tree and
            'qcom,wlan-dataplane-offload-enabled' not in tree, 'WLAN offload enabled')
    # Refuse a new Q6 consumer even if the original WCSS is still disabled.
    refs = re.findall(r'^\s*memory-region\s*=\s*<([^;]+)>;', tree, re.M)
    handles = [int(v, 16) for ref in refs for v in ref.split()]
    require(handles.count(q6[0]) == 1, 'Unexpected Q6 memory consumer')


def verify(folder):
    factory, = folder.glob('*-jdcloud_re-ss-01-squashfs-factory.bin')
    upgrade, = folder.glob('*-jdcloud_re-ss-01-squashfs-sysupgrade.bin')
    for image in (factory, upgrade):
        check_size(image)
        with image.open('rb') as stream:
            stream.seek(max(0, image.stat().st_size - 4096))
            tail = stream.read()
        require(b'"jdcloud,re-ss-01"' in tail, f'Bad metadata: {image}')
    manifest, = folder.glob('*.manifest')
    check_packages({line.split()[0] for line in manifest.read_text().splitlines() if line.strip()})
    kernel, root = read_upgrade(upgrade)
    raw = factory.read_bytes()
    size = int.from_bytes(root[40:48], 'little')
    offset = KERNEL_BYTES
    require(raw.startswith(kernel), 'Kernel mismatch')
    require(root.startswith(b'hsqs') and 96 <= size <= len(root)
            and raw[offset:offset+size] == root[:size], 'SquashFS mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        dtb = Path(tmp) / 'board.dtb'
        fit = Path(tmp) / 'kernel.itb'
        fit.write_bytes(kernel)
        subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', '1', '-o', dtb, fit], check=True)
        check_board(dtb)
        fs = Path(tmp) / 'root.squashfs'
        fs.write_bytes(root)
        preflight = subprocess.check_output(['unsquashfs', '-cat', fs, 'lib/upgrade/arthur-check'])
        require(preflight == Path('arthur/check-space.sh').read_bytes(),
                'Missing or stale Arthur upgrade check in the firmware')
        boot = subprocess.check_output(['unsquashfs', '-cat', fs, 'etc/init.d/boot'])
        require(b'[ -x /sbin/wifi ] && /sbin/wifi config' in boot, 'Unguarded Wi-Fi startup')
        paths = subprocess.check_output(['unsquashfs', '-ls', fs], text=True)
        check_runtime(fs, paths)
        require('/etc/rc.button/rfkill' not in paths and '/etc/rc.button/reset' in paths,
                'Expected the reset button without a wireless switch')
        bad = re.findall(r'^.*(?:/(?:ath11k|ath10k|iw|wifi|wpad|hostapd|wpa_supplicant|11-ath11k-caldata|11_fix_wifi_mac)(?:/|$)|/(?:ath11k\w*|mac80211|cfg80211)\.ko).*$', paths, re.M)
        bad += re.findall(r'^.*(?:/libiwinfo[^/]*|/rpcd/iwinfo\.so|/view/(?:network/wireless|status/(?:wireless|channel_analysis|include/60_wifi))\.js)(?:\.gz)?$', paths, re.M)
        require(not bad, f'Wireless files: {bad[:10]}')


if __name__ == '__main__':
    check_config(Path('.config').read_text())
    check_staging()
    if len(sys.argv) > 1:
        kernel_configs = list(Path('build_dir').glob(
            'target-*/linux-qualcommax_ipq60xx/linux-6.12.*/.config'))
        require(len(kernel_configs) == 1, f'Expected one built kernel config: {kernel_configs}')
        check_kernel(kernel_configs[0].read_text())
        verify(Path(sys.argv[1]))
