"""Prepare the locked LuCI feed for RE-SS-01 before regenerating its index."""
import json
import subprocess
from pathlib import Path

feed = Path('feeds/luci')
lock = Path('arthur/feeds.lock').read_text().splitlines()
pin, = [line.split('^')[-1] for line in lock if line.startswith('src-git luci ')]


def git(*args):
    return subprocess.check_output(['git', '-C', str(feed), *args])


if git('rev-parse', 'HEAD').decode().strip() != pin:
    raise SystemExit('Unexpected LuCI revision. Check arthur/feeds.lock.')

changes = {}


def edit(name, transform):
    """Reapply safely on a reused checkout, without overwriting local edits."""
    path = feed / name
    original = git('show', f'HEAD:{name}')
    try:
        result = transform(original.decode())
    except (ValueError, KeyError, SystemExit) as error:
        raise SystemExit(f'LuCI {pin[:12]} incompatible at {name}: {error}') from error
    new = result.encode() if result is not None else None
    current = path.read_bytes() if path.exists() else None
    if current not in (original, new):
        raise SystemExit(f'Local changes in {path}. Use a clean feed checkout.')
    if current != new:
        changes[path] = new


def replace(*pairs):
    def apply(text):
        for old, new in pairs:
            if text.count(old) != 1:
                raise SystemExit(f'Unexpected LuCI source near {old!r}')
            text = text.replace(old, new)
        return text
    return apply


def cut(text, start, stop):
    first = text.index(start)
    return text[:first] + text[text.index(stop, first + len(start)):]


net = 'modules/luci-mod-network/'
status = 'modules/luci-mod-status/'
base = 'modules/luci-base/'
rpc = 'libs/rpcd-mod-luci/'
www = 'htdocs/luci-static/resources/'
acl = 'root/usr/share/rpcd/acl.d/'
menu = 'root/usr/share/luci/menu.d/'
build_dep = ('PKG_BUILD_DEPENDS:=iwinfo\n', '')

edit(net + 'Makefile', replace((' +rpcd-mod-iwinfo +luci-lib-uqr', '')))
edit(status + 'Makefile', replace((' +libiwinfo +rpcd-mod-iwinfo', ''), build_dep))
edit(rpc + 'Makefile', replace(build_dep))


def wired_rpc(text):
    text = cut(text, 'typedef const char * const iw_text_t;', 'static void\ninvoke_data_cb')
    text = cut(text, 'static void\niw_call_str(', 'struct host_hint {')
    return replace(('#include <iwinfo.h>\n', ''),
                   ('\t\tUBUS_METHOD_NOARG("getWirelessDevices", rpc_luci_get_wireless_devices),\n', ''))(text)


def wired_stats(text):
    for start, stop in [
        ('#include <dlfcn.h>', '#define STEP_COUNT'),
        ('#define DB_RD_FILE', '#define DB_CN_FILE'),
        ('struct radio_entry {', 'static int readpid('),
        ('static struct iwinfo_ops', 'static int init_directory('),
        ('static void * iw_open(', 'static int update_ifstat('),
        ('static int update_radiostat(', 'static int update_cnstat('),
        ('\tuint16_t rate;', '\tfloat lf1,'),
        ('\t/* initialize iwinfo */', '\t/* go */'),
        ('\t\t\t\tif (iw && iw_update', '\t\t\t\tfor (i = 0; i < sizeof(sysfs_stats)'),
        ('\tif (iw)\n', '\treturn 0;'),
        ('static int run_dump_radio(', 'static int run_dump_conns('),
        ("\t\t\tcase 'r':", "\t\t\tcase 'c':"),
        ('\t\t"\t%s [-t timeout] -r', '\t\t"\t%s [-t timeout] -c'),
    ]:
        text = cut(text, start, stop)
    return replace(('\tvoid *iw;\n', ''), ('t:i:r:cl', 't:i:cl'),
                   ('argv[0], argv[0], argv[0], argv[0]', 'argv[0], argv[0], argv[0]'))(text)


def wired_network(text):
    text = cut(text, 'const callLuciWirelessDevices =', 'const callLuciBoardJSON =')
    text = cut(text, 'const callIwinfoAssoclist =', 'const callNetworkInterfaceDump =')
    # Keep empty results for shared LuCI API callers and preserve Promise.all order.
    return replace(('L.resolveDefault(callLuciWirelessDevices(), {})', '{}'),
                   ("const hasWifi = L.hasSystemFeature('wifi');", 'const hasWifi = false;'),
                   ('callIwinfoScan(this.sid)', 'Promise.resolve([])'),
                   ('callIwinfoAssoclist(vlan.getIfname())', 'Promise.resolve([])'),
                   ('callIwinfoAssoclist(this.getIfname())', 'Promise.resolve([])'))(text)


edit(rpc + 'src/luci.c', wired_rpc)
edit(status + 'src/luci-bwc.c', wired_stats)
edit(status + 'src/Makefile', replace((' $^ -ldl', ' $^')))
edit(base + www + 'network.js', wired_network)


def prune(*keys):
    def apply(text):
        data = json.loads(text)
        for key in keys:
            del data[key]
        for role in data.values():
            for mode in ('read', 'write'):
                section = role.get(mode, {})
                section.get('file', {}).pop('/sbin/wifi', None)
                ubus = section.get('ubus', {})
                for obj in ('hostapd.*', 'iwinfo'):
                    ubus.pop(obj, None)
                methods = ubus.get('luci-rpc', [])
                if 'getWirelessDevices' in methods:
                    methods.remove('getWirelessDevices')
                if 'wireless' in section.get('uci', []):
                    section['uci'].remove('wireless')
        return json.dumps(data, indent='\t', ensure_ascii=False) + '\n'
    return apply


edit(net + menu + 'luci-mod-network.json', prune('admin/network/wireless'))
edit(status + menu + 'luci-mod-status.json',
     prune('admin/status/channel_analysis', 'admin/status/realtime/wireless'))
edit(base + acl + 'luci-base.json', prune())
edit(net + acl + 'luci-mod-network.json', prune())
edit(status + acl + 'luci-mod-status-index.json', prune('luci-mod-status-index-wifi'))
edit(status + acl + 'luci-mod-status.json', prune('luci-mod-status-channel_analysis'))

for name in [
    net + 'root/usr/share/ucitrack/luci-mod-network-wireless.json',
    net + www + 'view/network/wireless.js',
    status + www + 'view/status/channel_analysis.js',
    status + www + 'view/status/include/60_wifi.js',
    status + www + 'view/status/wireless.js',
    status + www + 'svg/channel_analysis.svg',
    status + www + 'svg/wifirate.svg',
    status + www + 'svg/wireless.svg',
]:
    edit(name, lambda _: None)

# Check all edits before touching the checkout. A feed refresh must not remove
# wired interface management or the three non-radio realtime graphs.
for page in ['bandwidth', 'connections', 'load']:
    if not (feed / status / www / 'view/status' / (page + '.js')).is_file():
        raise SystemExit(f'Missing wired LuCI view: {page}')
for name, required in [
    (rpc + 'src/luci.c', ['getNetworkDevices', 'getHostHints']),
    (status + 'src/luci-bwc.c', ['run_dump_ifname', 'run_dump_conns', 'run_dump_load']),
    (base + www + 'network.js', ['callNetworkInterfaceDump', 'callLuciNetworkDevices']),
    (net + 'Makefile', ['+luci-base']),
    (status + 'Makefile', ['+luci-base']),
    (rpc + 'Makefile', ['rpcd-mod-luci']),
]:
    path = feed / name
    text = (changes[path] if path in changes else path.read_bytes()).decode()
    if (any(token not in text for token in required) or 'getWirelessDevices' in text
            or ('iwinfo' in text and not name.endswith('.js'))):
        raise SystemExit(f'Unexpected wired LuCI result: {name}')

for path, content in changes.items():
    if content is None:
        path.unlink()
    else:
        path.write_bytes(content)
print(f'Wired LuCI: {len(changes)} files updated')
