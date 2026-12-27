"""Run the wired profile's shell scripts with synthetic procfs and sysfs."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from arthur import check


TOP = Path(__file__).resolve().parents[2]
FILES = TOP / 'arthur/files'
AFFINITY = TOP / 'target/linux/qualcommax/base-files/etc/init.d/set-irq-affinity'
DEFAULTS = FILES / 'etc/uci-defaults/95-arthur-zram'
STATUS = FILES / 'usr/sbin/arthur-status'
APK_DEFAULTS = FILES / 'etc/uci-defaults/zz-arthur-apk-feeds'
MIRROR = 'https://mirrors.vsean.net/openwrt/releases/25.12-SNAPSHOT'
PKGS = MIRROR + '/packages/aarch64_cortex-a53/'
DISTFEEDS = '\n'.join([MIRROR + '/targets/qualcommax/ipq60xx/packages/packages.adb'] +
                      [PKGS + name + '/packages.adb' for name in
                       ('base', 'luci', 'packages', 'routing', 'telephony')])
COMPAT = 'https://istore.istoreos.com/repo-apk/all/compat/packages.adb'
SHELL = shutil.which('bash') or 'sh'


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def write(self, path, value):
        file = self.base / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value + '\n', newline='\n')
        return file

    def run_script(self, path, before='', after='', *args):
        # Never direct tests to real kernel controls.
        script = path.read_text().replace('/sys/class/', './sys/class/').replace('/sys/block/', './sys/block/')
        script = script.replace('/sys/kernel/', './sys/kernel/').replace('/proc/', './proc/')
        return subprocess.check_output([SHELL, '-c', before + '\n' + script + '\n' + after,
                                        path.name, *args], cwd=self.base, text=True)

    def test_arthur_keeps_ecm_receive_policy_on_all_ports(self):
        global_rfs = self.write('proc/sys/net/core/rps_sock_flow_entries', '0')
        rx, tx = [], []
        for dev in ('wan', 'lan1', 'lan2', 'lan3'):
            queues = f'sys/class/net/{dev}/queues'
            rx.append(self.write(queues + '/rx-0/rps_cpus', '0'))
            rx.append(self.write(queues + '/rx-0/rps_flow_cnt', '0'))
            tx.append(self.write(queues + '/tx-0/xps_cpus', '0'))
        tx.append(self.write('sys/class/net/lan2/queues/tx-1/xps_cpus', '0'))
        self.run_script(AFFINITY, 'board_name() { echo jdcloud,re-ss-01; }', 'start; start')
        for file in [global_rfs, *rx]:
            self.assertEqual(file.read_text().strip(), '0')
        for file in tx:
            self.assertEqual(file.read_text().strip(), 'f')

    def test_other_board_keeps_original_settings(self):
        q = 'sys/class/net/eth0/queues'
        mask = self.write(q + '/rx-0/rps_cpus', '0')
        flows = self.write(q + '/rx-0/rps_flow_cnt', '0')
        self.write(q + '/tx-0/xps_cpus', '0')
        global_rfs = self.write('proc/sys/net/core/rps_sock_flow_entries', '0')
        self.run_script(AFFINITY, 'board_name() { echo other; }; jsonfilter() { echo eth0; }', 'start')
        self.assertEqual([p.read_text().strip() for p in (mask, flows, global_rfs)],
                         ['f', '8192', '65535'])

    def test_zram_default_only_if_unset(self):
        mock = '''
            uci() {
                [ "$1" = -q ] && shift
                case "$1" in
                    get) [ "$2" = 'system.@system[0].zram_size_mb' ] && [ -f existing ] ;;
                    set) echo "$2" ;;
                    *) exit 2 ;;
                esac
            }
        '''
        self.assertEqual(self.run_script(DEFAULTS, mock).strip(), 'system.@system[0].zram_size_mb=64')
        self.write('existing', '128')
        self.assertEqual(self.run_script(DEFAULTS, mock), '')

    def test_kernel_swap_required_without_flash_writeback(self):
        config = 'CONFIG_QCA807X_PHY=y\nCONFIG_ZRAM=m\nCONFIG_ZSMALLOC=m\n'
        config += ''.join(f'CONFIG_{option}=y\n' for option in check.ZRAM_OPTIONS)
        check.check_kernel(config)
        with self.assertRaises(SystemExit):
            check.check_kernel(config.replace('CONFIG_SWAP=y', ''))
        with self.assertRaises(SystemExit):
            check.check_kernel(config + 'CONFIG_ZRAM_WRITEBACK=y\n')

    def test_status_handles_empty_zram_and_short_lived_processes(self):
        self.write('proc/meminfo', 'MemAvailable: 102400 kB\nSwapFree: 65532 kB')
        self.write('proc/vmstat', 'oom_kill 1')
        self.write('sys/block/zram0/mm_stat', '0 0 0 0 0 0 0 0 0')
        self.write('sys/class/net/wan/queues/rx-0/rps_cpus', '0')
        self.write('sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count', '21')
        self.write('proc/15/comm', 'ruby')
        self.write('proc/16/comm', 'mihomo')
        self.write('proc/16/status', 'VmRSS: 17000 kB')
        self.write('proc/16/cmdline', 'private')
        output = self.run_script(STATUS, 'sleep() { echo "MemAvailable: 51200 kB" > proc/meminfo; }',
                                 '', '2')
        self.assertIn('wan.rx-0.rps_cpus=0', output)
        self.assertIn('ecm_ipv4_accelerated=21', output)
        self.assertIn('min_available_kib=51200', output)
        self.assertIn('ram_bytes=0', output)
        self.assertIn('mihomo[16].rss_kib=17000', output)
        self.assertNotIn('private', output)

    def test_upgrade_removes_only_stale_apk_urls(self):
        old = PKGS + 'video/packages.adb'
        original = PKGS.replace('mirrors.vsean.net/openwrt', 'downloads.immortalwrt.org')
        keep = '\n'.join([DISTFEEDS, '# ' + old, old.replace('25.12-SNAPSHOT', '25.12.1'),
                          old.replace('mirrors.vsean.net', 'example.org')])
        folder = 'etc/apk/repositories.d/'
        dist = self.write(folder + 'distfeeds.list', keep + '\n' + old + '\n' + original + 'istore/packages.adb')
        compat = self.write(folder + 'compat.list', COMPAT)
        custom = self.write(folder + 'customfeeds.list', old)
        script = APK_DEFAULTS.read_text().replace('/etc/apk/', './etc/apk/')
        for _ in range(2):
            subprocess.run([SHELL, '-c', script], cwd=self.base, check=True)
            self.assertEqual(dist.read_text(), keep + '\n')
            self.assertEqual(compat.read_text(), COMPAT + '\n')
            self.assertEqual(custom.read_text(), old + '\n')

    def test_apk_repository_checks(self):
        check.check_repositories(DISTFEEDS.encode(), COMPAT.encode())
        for name in ('istore', 'video'):
            with self.assertRaises(SystemExit):
                check.check_repositories((DISTFEEDS + '\n' + PKGS + name + '/packages.adb').encode(),
                                         COMPAT.encode())
        with self.assertRaises(SystemExit):
            check.check_repositories(DISTFEEDS.encode(), b'')
        with self.assertRaises(SystemExit):
            check.check_repositories(DISTFEEDS.replace('/luci/', '/missing/').encode(), COMPAT.encode())

    def test_firmware_requires_on_demand_services_and_startup_links(self):
        data = {p: (FILES / p).read_bytes() for p in check.OVERLAY}
        data.update({'etc/apk/repositories.d/distfeeds.list': DISTFEEDS.encode(),
                     'etc/apk/repositories.d/compat.list': COMPAT.encode(),
                     'etc/init.d/set-irq-affinity': AFFINITY.read_bytes(),
                     'etc/init.d/samba4': b'ARTHUR_HAS_SHARE always_on',
                     'etc/init.d/wsdd2': b'PROCD_RELOAD_DELAY=2000'})
        paths = '\n'.join(f'squashfs-root/etc/rc.d/S99{service}' for service in (
            'zram', 'samba4', 'wsdd2', 'qca-nss-ecm', 'qca-nss-drv', 'set-irq-affinity', 'smp_affinity'))
        with patch('arthur.check.subprocess.check_output', side_effect=lambda args: data[args[-1]]):
            check.check_runtime('fixture', paths)
            check.check_runtime('fixture', paths.replace('S99zram', 'S15zram -> ../init.d/zram'))
            with self.assertRaises(SystemExit):
                check.check_runtime('fixture', paths.replace('S99zram', ''))
            data['etc/init.d/samba4'] = b'unmodified upstream'
            with self.assertRaises(SystemExit):
                check.check_runtime('fixture', paths)
