"""Run the read-only check against synthetic eMMC layouts, never real devices."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from arthur import check


TOP = Path(__file__).resolve().parents[2]
PLATFORM = TOP / 'target/linux/qualcommax/ipq60xx/base-files/lib/upgrade/platform.sh'
DIRECTORY = f'sysupgrade-{check.BOARD}/'
SHELL = shutil.which('bash') or 'sh'


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.image = self.base / 'image.bin'
        self.board = self.base / 'board_name'
        self.board.write_text('jdcloud,re-ss-01\n')
        self.partition(0, 1, '0:HLOS', 12288)
        self.partition(0, 2, 'rootfs', 136)
        # Map only the two read-only paths. No test overrides in the firmware.
        script = (TOP / 'arthur/check-space.sh').read_text()
        script = script.replace('/tmp/sysinfo/board_name', 'board_name')
        script = script.replace('/sys/block/', 'block/')
        (self.base / 'arthur-check').write_text(script, newline='\n')

    def partition(self, disk, part, label, sectors):
        dev = self.base / f'block/mmcblk{disk}/mmcblk{disk}p{part}'
        dev.mkdir(parents=True, exist_ok=True)
        (dev / 'uevent').write_text(f'PARTNAME={label}\n', newline='\n')
        (dev / 'size').write_text(f'{sectors}\n', newline='\n')

    def archive(self, kernel=1024, root=65536, extra=(), gzip=False):
        with tarfile.open(self.image, 'w:gz' if gzip else 'w') as archive:
            for path, size in [(DIRECTORY, 0), (DIRECTORY + 'kernel', kernel),
                               (DIRECTORY + 'root', root), *extra]:
                if size is None:
                    continue
                member = tarfile.TarInfo(path)
                if path.endswith('/'):
                    member.type = tarfile.DIRTYPE
                member.size = size
                archive.addfile(member, io.BytesIO(b'x' * size))

    def preflight(self, ok, *args):
        proc = subprocess.run([SHELL, 'arthur-check', self.image.name, *args],
                              cwd=self.base, capture_output=True, text=True)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr + proc.stdout)

    def test_valid_and_compressed(self):
        for gz in (False, True):
            self.archive(gzip=gz)
            self.preflight(True)
        self.board.write_text('jdcloud,re-cs-02')
        self.preflight(False)

    def test_factory_and_invalid_archives(self):
        self.image.write_bytes(b'\xd0\x0d\xfe\xed' + bytes(4096) + b'"jdcloud,re-ss-01"')
        self.preflight(False)
        for args in [dict(kernel=None), dict(root=None), dict(kernel=0), dict(root=0),
                     dict(extra=[(DIRECTORY + 'root', 512)]),
                     dict(extra=[(DIRECTORY + 'kernel', 512)]),
                     dict(extra=[('sysupgrade-other/', 0)])]:
            with self.subTest(args=args):
                self.archive(**args)
                self.preflight(False)
                with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
                    check.read_upgrade(self.image)

    def test_kernel_limits(self):
        self.archive(kernel=check.KERNEL_BYTES)
        self.preflight(True)
        self.partition(0, 1, '0:HLOS', 12287)
        self.preflight(False)
        self.partition(0, 1, '0:HLOS', 24576)
        self.archive(kernel=check.KERNEL_BYTES + 1)
        self.preflight(False)

    def test_root_alignment_wipe_and_backup(self):
        self.archive(root=65537)
        self.partition(0, 2, 'rootfs', 263)
        self.preflight(False)
        self.partition(0, 2, 'rootfs', 264)
        self.preflight(True)
        for n in (0, 4096, 4097):
            (self.base / 'backup.tgz').write_bytes(bytes(n))
            self.preflight(n == 4096, 'backup.tgz')

    def test_missing_ambiguous_or_split_partitions(self):
        self.archive()
        self.partition(0, 2, 'other', 136)
        self.preflight(False)
        self.partition(1, 1, 'rootfs', 136)
        self.preflight(False)
        self.partition(0, 2, 'rootfs', 136)
        self.preflight(False)

    def test_platform_routing(self):
        # No firmware writers are sourced. Use fixture files instead of block devices.
        platform = PLATFORM.read_text().replace('[ -b ', '[ -f ')
        (self.base / 'platform.sh').write_text(platform, newline='\n')
        harness = '''
            board_name() { cat board_name; }
            find_mmc_part() { echo board_name; }
            sh() {
                [ "$1" = /lib/upgrade/arthur-check ] || exit 2
                shift
                command "$0" arthur-check "$@"
            }
            emmc_upgrade_tar() { echo "tar $CI_KERNPART $CI_ROOTPART"; }
            emmc_do_upgrade() { echo generic; }
            . ./platform.sh
        '''

        def run(command, status=0):
            result = subprocess.run([SHELL, '-c', harness + command, SHELL], cwd=self.base,
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, status, result.stderr)
            return result.stdout.strip()

        self.archive()
        run('find_mmc_part() { return 1; }; platform_check_image image.bin', 74)
        self.assertEqual(run('platform_do_upgrade image.bin'), 'tar 0:HLOS rootfs')
        (self.base / 'large.tgz').write_bytes(bytes(4097))
        run('platform_check_backup image.bin large.tgz', 74)
        self.assertEqual(run('UPGRADE_BACKUP=large.tgz; platform_do_upgrade image.bin', 1), '')
        self.image.write_bytes(b'not a sysupgrade archive')
        run('platform_check_image image.bin', 74)
        self.board.write_text('jdcloud,re-cs-02')
        run('platform_check_image image.bin')
        self.assertEqual(run('platform_do_upgrade image.bin'), 'generic')

    def test_backup_hook_runs_before_handoff(self):
        text = (TOP / 'package/base-files/files/sbin/sysupgrade').read_text()
        hook = text[text.index('if [ -n "$CONF_IMAGE" ]; then'):text.index('install_bin /sbin/upgraded')]
        # Run only the backup decision block. All file-producing operations are stubbed.
        harness = '''
            IMAGE=image.bin CONF_TAR=test.tgz CONF_IMAGE=
            ask_bool() { [ "$1" = 1 ]; }
            get_magic_word() { echo 1f8b; }
            get_image() { echo supplied; }
            create_backup_archive() { echo generated > "$1"; }
            platform_check_backup() { echo "$1 $(cat "$2")"; return 74; }
        '''
        for opts, status, output in [
                ('SAVE_CONFIG=1 TEST=0', 1, 'image.bin generated'),
                ('SAVE_CONFIG=1 TEST=1', 0, ''),
                ('SAVE_CONFIG=0 TEST=0', 0, ''),
                ('SAVE_CONFIG=1 TEST=1 CONF_IMAGE=custom.tgz', 1, 'image.bin supplied')]:
            (self.base / 'test.tgz').write_bytes(b'stale')
            p = subprocess.run([SHELL, '-c', harness + opts + '\n' + hook], cwd=self.base,
                               text=True, capture_output=True)
            self.assertEqual((p.returncode, p.stdout.strip()), (status, output), p.stderr)

    def test_kernel_summary_warning_and_limit(self):
        summary = self.base / 'summary'
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                check.check_kernel_size(5528868)
                self.assertNotIn('::warning::', output.getvalue())
                check.check_kernel_size(check.KERNEL_BYTES * 9 // 10 + 1)
                self.assertIn('::warning::', output.getvalue())
                with self.assertRaises(SystemExit):
                    check.check_kernel_size(check.KERNEL_BYTES + 1)
        self.assertIn('762,588 bytes free', summary.read_text())
