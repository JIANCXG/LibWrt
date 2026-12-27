"""Read only synthetic device trees, proc files and kernel messages."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPORT = Path(__file__).resolve().parents[1] / 'q6-report.sh'


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.dt = self.base / 'sys/firmware/devicetree/base'
        self.dt.mkdir(parents=True)
        self.compatible = self.dt / 'compatible'

    def report(self):
        # Minimal Git Bash installations lack hexdump.
        stubs = '''
            dmesg() {
                echo 'Kernel command line: private'
                echo 'OF: reserved mem: 0x4ab00000..0x4e1fffff private'
                echo 'NSS firmware private'
            }
            if ! command -v hexdump >/dev/null; then
                hexdump() { cat "$4.hex"; }
            fi
        '''
        script = REPORT.read_text().replace('/sys/', './sys/').replace('/proc/', './proc/')
        return subprocess.run([shutil.which('bash') or 'sh', '-c', stubs + script],
                              cwd=self.base, text=True, capture_output=True)

    def test_other_device_stops_before_report(self):
        self.compatible.write_bytes(b'other,board\0qcom,ipq6018\0')
        run = self.report()
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, '')

    def test_live_tree_and_filtered_logs(self):
        self.compatible.write_bytes(b'jdcloud,re-ss-01\0qcom,ipq6018\0')
        q6 = self.dt / 'reserved-memory/memory@4ab00000'
        q6.mkdir(parents=True)
        (q6 / 'no-map').touch()
        reg = '00000000 4ab00000 00000000 03700000'
        (q6 / 'reg').write_bytes(bytes.fromhex(reg))
        (q6 / 'reg.hex').write_text(reg)
        proc = self.base / 'proc'
        proc.mkdir()
        (proc / 'meminfo').write_text('MemTotal: 400000 kB\nMemAvailable: 200000 kB\n')
        (proc / 'iomem').write_bytes(b'41000000-4a0fffff : System RAM\n4ab00000-4e1fffff : reserved\n')
        wcss = self.dt / 'soc@0/remoteproc@cd00000'
        wcss.mkdir(parents=True)
        (wcss / 'status').write_bytes(b'disabled\0')
        for status in ('default', 'disabled'):
            if status == 'disabled':
                (q6 / 'status').write_bytes(b'disabled\0')
            run = self.report()
            self.assertEqual(run.returncode, 0, run.stderr)
            for expected in (f'status={status} no-map reg={reg}', 'remoteproc@cd00000 status=disabled',
                             'MemTotal: 400000', 'MemAvailable: 200000', 'System RAM', ' : reserved',
                             'boot_reserved=0x4ab00000..0x4e1fffff', 'visible_nss_firmware_messages=1'):
                self.assertIn(expected, run.stdout)
            self.assertNotIn('private', run.stdout)
