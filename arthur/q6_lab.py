"""Build an isolated pair of RAM-boot FITs from the wired Arthur initramfs."""
import filecmp
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from arthur.check import BOARD, Q6, check_board, fdt_get, require

CONFIG = 'config@cp03-c2'
LOAD = 0x41000000
BOOTLOADER = 0x4a100000


def unpack(fit, directory):
    def get(node, prop, kind='s'):
        return fdt_get(fit, node, prop, kind)

    require(get('/configurations', 'default') == CONFIG and
            get('/configurations/' + CONFIG, 'kernel') == 'kernel-1' and
            get('/configurations/' + CONFIG, 'fdt') == 'fdt-1', 'Unexpected FIT configuration')
    kernel = '/images/kernel-1'
    require(get(kernel, 'arch') == 'arm64' and get(kernel, 'compression') == 'gzip' and
            all(int(get(kernel, k, 'x'), 16) == LOAD for k in ('load', 'entry')),
            'Unexpected FIT architecture, compression or kernel address')
    outputs = directory / 'Image.gz', directory / 'board.dtb'
    for index, path in enumerate(outputs):
        subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', str(index), '-o', path, fit], check=True)
    return outputs


def check_ram_kernel(kernel, built_image):
    with gzip.open(kernel, 'rb') as stream:
        image = stream.read(BOOTLOADER - LOAD + 1)
    size = int.from_bytes(image[16:24], 'little')
    require(image[56:60] == b'ARM\x64' and 0 < size <= BOOTLOADER - LOAD
            and len(image) <= BOOTLOADER - LOAD, 'Invalid ARM64 image or overlap with bootloader')
    require(image == built_image.read_bytes(), 'FIT does not contain the built Image-initramfs')
    print(f'ARM64 Image: {len(image):,} bytes, header image_size: {size:,} bytes')


def build_pair(source, built_image, out):
    # Never patch the shared DTS, the original FIT or the release directory.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        kernel, board = unpack(source, work)
        check_ram_kernel(kernel, built_image)
        original = check_board(board)
        trial = work / 'q6-trial.itb'
        its = work / 'trial.its'
        subprocess.run(['fdtput', '-t', 's', board, Q6, 'status', 'disabled'], check=True)
        subprocess.run(['sh', 'scripts/mkits.sh', '-D', BOARD, '-A', 'arm64', '-C', 'gzip',
                        '-c', CONFIG, '-a', hex(LOAD), '-e', hex(LOAD), '-v', '6.12-q6-ram-test',
                        '-k', kernel, '-d', board, '-o', its], check=True)
        subprocess.run(['mkimage', '-f', its, trial], check=True)

        verify = work / 'verify'
        verify.mkdir()
        other_kernel, other_board = unpack(trial, verify)
        require(filecmp.cmp(kernel, other_kernel, shallow=False), 'RAM kernels differ')
        check_board(other_board, q6_trial=True)
        # Undo the one opt-in change on the extracted copy and compare the entire tree.
        subprocess.run(['fdtput', '-d', other_board, Q6, 'status'], check=True)
        require(check_board(other_board) == original, 'Unexpected changes outside Q6 status')

        out.mkdir()
        shutil.copyfile(source, out / 'A-arthur-initramfs-reserved.itb')
        shutil.copyfile(trial, out / 'B-arthur-initramfs-q6-trial.itb')
        for name in ('q6-report.sh', 'Q6.md'):
            shutil.copyfile(Path('arthur') / name, out / name)
        with (out / 'sha256sums').open('w') as sums:
            for path in sorted(out.iterdir()):
                if path.name != 'sha256sums':
                    print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name, sep='  ', file=sums)


if __name__ == '__main__':
    outdir = Path('bin/targets/qualcommax/ipq60xx')
    source, = outdir.glob(f'*-{BOARD}-initramfs-uImage.itb')
    built_image, = Path('build_dir').glob('target-*/linux-qualcommax_ipq60xx/Image-initramfs*')
    build_pair(source, built_image, Path(sys.argv[1]))
