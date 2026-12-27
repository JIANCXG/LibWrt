"""Exercise the Arthur init guards without a running router or external feeds."""
import shutil
import subprocess
import unittest

from arthur import wired_samba


# Only the upstream callback boundaries needed by the transformation.
SAMBA = '''smb_header() {
	:
}
smb_add_share() {
	[ -z "$name" ] || [ -z "$path" ] && return
}
init_config() {
	smb_header cfg
	smb_add_share disk
}
start_service() {
	init_config
	echo smbd
}
'''


class SambaTest(unittest.TestCase):
    def shell(self, params, daemon=None):
        script = wired_samba.samba(SAMBA)
        if daemon:
            script = script.replace('/usr/sbin/' + daemon, '/bin/sh')
        script = script.replace('/usr/sbin/', './fixture-bin/')
        script += '''
            config_get_bool() {
                [ "$3" = always_on ] || exit 1
                ARTHUR_ALWAYS_ON=${override:-$4}
            }
            readlink() { [ -n "$custom" ] || echo /var/etc/smb.conf; }
            cmp() { [ "$1" = -s ] && [ -z "$template_changed" ]; }
        '''
        return subprocess.check_output([shutil.which('bash') or 'sh', '-c', script + params],
                                       text=True).splitlines()

    def test_first_and_last_share(self):
        self.assertEqual(self.shell('''
            start_service
            name=usb; start_service
            path="/mnt/data disk"; start_service
            name=; start_service
            path=; start_service
        '''), ['smbd'])

    def test_standalone_config_template_or_override(self):
        for setting in ['custom=1', 'template_changed=1', 'override=1']:
            with self.subTest(setting=setting):
                self.assertEqual(self.shell(setting + '; start_service'), ['smbd'])

    def test_domain_and_winbind_services_stay_enabled_without_shares(self):
        for daemon in ('samba', 'winbindd'):
            with self.subTest(daemon=daemon):
                self.assertEqual(self.shell('start_service', daemon), ['smbd'])

    def test_discovery_preserves_backend_checks_and_triggers(self):
        source = ('start_service() { check_backends; }\n'
                  'service_triggers() {\n\t# PROCD_RELOAD_DELAY=1000\n'
                  '\tprocd_add_reload_trigger "samba" "samba4" "ksmbd"\n}')
        result = wired_samba.discovery(source)
        self.assertIn('local PROCD_RELOAD_DELAY=2000', result)
        self.assertIn('start_service() { check_backends; }', result)
        self.assertIn('procd_add_reload_trigger "samba" "samba4" "ksmbd"', result)

    def test_changed_upstream_is_rejected(self):
        for source in (SAMBA + SAMBA, SAMBA.replace('&& return', '&& return 1')):
            with self.assertRaises(ValueError):
                wired_samba.samba(source)
