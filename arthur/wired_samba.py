"""Keep the locked Samba and discovery services reloadable even when idle."""
import subprocess
from pathlib import Path


def replace_once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError(f'expected one occurrence of {anchor!r}')
    return text.replace(anchor, replacement)


def samba(text):
    # ash locals in start_service are visible in the config_foreach callbacks.
    # Follow the upstream share validation exactly. A mount may appear later.
    valid = '\t[ -z "$name" ] || [ -z "$path" ] && return\n'
    text = replace_once(text, valid, valid + '\tARTHUR_HAS_SHARE=1\n')
    header = 'smb_header() {\n'
    text = replace_once(text, header, header +
                        '\tconfig_get_bool ARTHUR_ALWAYS_ON "$1" always_on 0\n')
    return replace_once(text, 'start_service() {\n\tinit_config\n', '''start_service() {
	local ARTHUR_HAS_SHARE=0 ARTHUR_ALWAYS_ON=0
	init_config

	# Return an empty instance set, keeping procd triggers for the first share.
	# Don't suppress a custom smb.conf, template, or domain service.
	if [ "$ARTHUR_HAS_SHARE" = 0 ] && [ "$ARTHUR_ALWAYS_ON" = 0 ] &&
	   [ ! -x /usr/sbin/samba ] && [ ! -x /usr/sbin/winbindd ] &&
	   [ "$(readlink /etc/samba/smb.conf)" = /var/etc/smb.conf ] &&
	   cmp -s /etc/samba/smb.conf.template /rom/etc/samba/smb.conf.template; then
		return 0
	fi
''')


def discovery(text):
    # Leave the upstream daemon checks for Samba 3/4 and ksmbd intact.
    return replace_once(text, 'service_triggers() {\n\t# PROCD_RELOAD_DELAY=1000',
                        'service_triggers() {\n\t# Recheck after Samba reloads.\n'
                        '\tlocal PROCD_RELOAD_DELAY=2000')


def prepare(feed, pin):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(feed), *args])

    if git('rev-parse', 'HEAD').decode().strip() != pin:
        raise SystemExit('Unexpected packages revision. Check arthur/feeds.lock.')
    changes = {}
    for name, transform in [('net/samba4/files/samba.init', samba),
                            ('net/wsdd2/files/wsdd2.init', discovery)]:
        path = feed / name
        source = git('show', f'HEAD:{name}')
        try:
            result = transform(source.decode()).encode()
        except ValueError as error:
            raise SystemExit(f'Incompatible packages {pin[:12]} at {name}: {error}') from error
        current = path.read_bytes() if path.is_file() else None
        if current == result:
            continue
        if current != source:
            raise SystemExit(f'Local changes in {path}. Use a clean feed checkout.')
        changes[path] = result

    for path, content in changes.items():
        path.write_bytes(content)
    print(f'Arthur Samba: {len(changes)} files updated')


if __name__ == '__main__':
    lock = Path('arthur/feeds.lock').read_text().splitlines()
    pin, = [line.split('^')[-1] for line in lock if line.startswith('src-git packages ')]
    prepare(Path('feeds/packages'), pin)
