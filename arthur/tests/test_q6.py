"""Verify the wired board override and the compiled Q6/NSS memory checks."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from arthur import check


DTS = '''/dts-v1/;
/ {
    compatible = "jdcloud,re-ss-01", "qcom,ipq6018";
    reserved-memory {
        nss: memory@40000000 { reg = <0 0x40000000 0 0x1000000>; no-map; };
        q6_region: memory@4ab00000 { reg = <0 0x4ab00000 0 0x3700000>; no-map; };
    };
    soc@0 {
        nss-common { memory-region = <&nss>; };
        nss@40000000 { qcom,load-addr = <0x40000000>; };
        wifi@c000000 { status = "disabled"; };
        remoteproc@cd00000 { status = "disabled"; memory-region = <&q6_region>; };
    };
};
'''


class Q6Test(unittest.TestCase):
    def test_release_requires_disabled_q6_and_unchanged_nss(self):
        values = {
            '/': {'compatible': 'jdcloud,re-ss-01 qcom,ipq6018'},
            check.Q6: {'status': 'disabled', 'reg': '0 4ab00000 0 3700000', 'phandle': '1b', 'no-map': ''},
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
            check.check_board('wired')
            with patch.dict(values[check.Q6]):
                del values[check.Q6]['status']
                with self.assertRaises(SystemExit):
                    check.check_board('still-reserved')
            for node, prop, value in [(check.NSS, 'reg', '0 40000000 0 800000'),
                                      (check.NSS, 'status', 'disabled'),
                                      ('/soc@0/remoteproc@cd00000', 'status', 'okay'),
                                      (check.Q6, 'reg', '0 4ab00000 0 5500000'),
                                      ('/soc@0/nss-common', 'memory-region', '1b'),
                                      ('/soc@0/wifi@c000000', 'status', 'okay')]:
                with self.subTest(node=node, prop=prop), patch.dict(values[node], {prop: value}):
                    with self.assertRaises(SystemExit):
                        check.check_board('bad')
            tree += 'memory-region = <0x23 0x1b>;\n'
            with self.assertRaisesRegex(SystemExit, 'consumer'):
                check.check_board('extra')

    @unittest.skipUnless(shutil.which('dtc') and shutil.which('fdtget'),
                         'requires device-tree-compiler')
    def test_board_override_with_dtc(self):
        source = Path('target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq6000-re-ss-01.dts')
        override, = re.findall(r'&q6_region\s*\{[^{}]*\};', source.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            dtb = Path(tmp) / 'board.dtb'
            subprocess.run(['dtc', '-q', '-I', 'dts', '-O', 'dtb', '-o', dtb],
                           input=DTS + override, text=True, check=True)
            check.check_board(dtb)
