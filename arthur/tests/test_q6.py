"""Exercise the Q6 release guard and round-trip a tiny RAM-only FIT on Linux."""
import gzip
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from arthur import check, q6_lab


DTS = '''/dts-v1/;
/ {
    compatible = "jdcloud,re-ss-01", "qcom,ipq6018";
    reserved-memory {
        nss: memory@40000000 { reg = <0 0x40000000 0 0x1000000>; no-map; };
        q6: memory@4ab00000 { reg = <0 0x4ab00000 0 0x3700000>; no-map; };
    };
    soc@0 {
        nss-common { memory-region = <&nss>; };
        nss@40000000 { qcom,load-addr = <0x40000000>; };
        wifi@c000000 { status = "disabled"; };
        remoteproc@cd00000 { status = "disabled"; memory-region = <&q6>; };
    };
};
'''


class Q6Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.image = self.base / 'Image-initramfs'
        self.kernel = self.base / 'Image.gz'
        self.header = bytearray(1024)
        self.header[16:24] = len(self.header).to_bytes(8, 'little')
        self.header[56:60] = b'ARM\x64'
        self.image.write_bytes(self.header)
        self.kernel.write_bytes(gzip.compress(self.header))

    def test_wrong_kernel_and_reserved_overlap(self):
        q6_lab.check_ram_kernel(self.kernel, self.image)
        self.image.write_bytes(b'wrong kernel')
        with self.assertRaisesRegex(SystemExit, 'Image-initramfs'):
            q6_lab.check_ram_kernel(self.kernel, self.image)
        self.header[16:24] = (q6_lab.BOOTLOADER - q6_lab.LOAD + 1).to_bytes(8, 'little')
        self.image.write_bytes(self.header)
        self.kernel.write_bytes(gzip.compress(self.header))
        with self.assertRaisesRegex(SystemExit, 'overlap'):
            q6_lab.check_ram_kernel(self.kernel, self.image)

    def test_release_rejects_trial_and_changes_to_nss_or_q6(self):
        values = {
            '/': {'compatible': 'jdcloud,re-ss-01 qcom,ipq6018'},
            check.Q6: {'reg': '0 4ab00000 0 3700000', 'phandle': '1b', 'no-map': ''},
            check.NSS: {'reg': '0 40000000 0 1000000', 'phandle': '23', 'no-map': ''},
            '/soc@0/wifi@c000000': {'status': 'disabled'},
            '/soc@0/remoteproc@cd00000': {'status': 'disabled', 'memory-region': '1b'},
            '/soc@0/nss-common': {'memory-region': '23'},
            '/soc@0/nss@40000000': {'qcom,load-addr': '40000000'},
        }
        tree = 'memory-region = <0x1b>;\nmemory-region = <0x23>;\n'

        def query(cmd, **kwargs):
            if cmd[0] == 'dtc':
                return tree
            if cmd[1] == '-p':
                return '\n'.join(values[cmd[-1]])
            return values[cmd[-2]][cmd[-1]]

        with patch('arthur.check.subprocess.check_output', side_effect=query):
            check.check_board('original')
            with self.assertRaises(SystemExit):
                check.check_board('original', q6_trial=True)
            values[check.Q6]['status'] = 'disabled'
            check.check_board('trial', q6_trial=True)
            with self.assertRaises(SystemExit):
                check.check_board('trial')
            for node, prop, value in [(check.NSS, 'reg', '0 40000000 0 800000'),
                                      (check.NSS, 'status', 'disabled'),
                                      (check.Q6, 'reg', '0 4ab00000 0 5500000'),
                                      ('/soc@0/nss-common', 'memory-region', '1b'),
                                      ('/soc@0/wifi@c000000', 'status', 'okay')]:
                with self.subTest(node=node, prop=prop), patch.dict(values[node], {prop: value}):
                    with self.assertRaises(SystemExit):
                        check.check_board('bad', q6_trial=True)
            tree += 'memory-region = <0x23 0x1b>;\n'
            with self.assertRaisesRegex(SystemExit, 'consumer'):
                check.check_board('extra', q6_trial=True)

    @unittest.skipUnless(all(shutil.which(t) for t in ('dtc', 'fdtget', 'fdtput', 'dumpimage', 'mkimage')),
                         'requires device-tree-compiler and u-boot-tools')
    def test_real_fit_round_trip(self):
        dtb, its, fit = (self.base / name for name in ('board.dtb', 'ram.its', 'ram.itb'))
        subprocess.run(['dtc', '-q', '-I', 'dts', '-O', 'dtb', '-o', dtb],
                       input=DTS, text=True, check=True)
        subprocess.run(['sh', 'scripts/mkits.sh', '-D', check.BOARD, '-A', 'arm64', '-C', 'gzip',
                        '-c', 'config@cp03-c2', '-a', '0x41000000', '-e', '0x41000000',
                        '-v', 'test', '-k', self.kernel, '-d', dtb, '-o', its], check=True)
        subprocess.run(['mkimage', '-f', its, fit], check=True)
        original = fit.read_bytes()
        out = self.base / 'q6-lab'
        q6_lab.build_pair(fit, self.image, out)
        self.assertEqual(fit.read_bytes(), original)
        self.assertEqual(next(out.glob('A-*.itb')).read_bytes(), original)
        self.assertNotEqual(next(out.glob('B-*.itb')).read_bytes(), original)
        self.assertFalse(list(out.glob('*.bin')))
        subprocess.run(['sha256sum', '-c', 'sha256sums'], cwd=out, check=True)
