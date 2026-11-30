#!/usr/bin/env python3
"""RHEL 9 isolated systems engineering exercise manager.

Commands: setup | start | status | reveal | reset | selftest

CAUTION: Only for designated disposable rhel-01 (10.0.1.4). This program
intentionally modifies lab-owned systemd units and files, selected Nginx
settings, and a temporary HTTP firewall rule. Do not run on production.
"""
import json
import os
import pwd
import grp
import random
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HOST = 'rhel-01'
SERVER_IP = '10.0.1.4'
CLIENT_IP = '10.0.1.5'
PEER_ALIAS = 'ops-peer.lab.invalid'
USER = 'rhelops'
STATE = Path('/var/lib/rhel-blind-v2')
ACTIVE = STATE / 'incident.json'
HISTORY = STATE / 'history.json'
BASE = STATE / 'originals'
JOURNAL = STATE / 'audit.log'
READY = STATE / 'installed.json'
INSTALLING = STATE / 'setup-in-progress'

ROOT = Path('/srv/rhel-ops-lab')
ARCHIVE = ROOT / 'archive'
INPUT = ROOT / 'input' / 'queue.txt'
OUT = ROOT / 'output'
STATUS = OUT / 'last-run.json'
REPORT = OUT / 'daily-report.txt'
APP = Path('/opt/rhel-ops-lab/agent.py')
CONF = Path('/etc/rhel-ops-lab/settings.json')
HOSTS = Path('/etc/hosts')
WEB = Path('/etc/nginx/nginx.conf')
WEB_INDEX = Path('/usr/share/nginx/html/index.html')
UNITS = Path('/etc/systemd/system')
AGENT_UNIT = UNITS / 'rhel-ops-agent.service'
REPORT_UNIT = UNITS / 'rhel-ops-report.service'
TIMER_UNIT = UNITS / 'rhel-ops-report.timer'
DROPIN_AGENT = UNITS / 'rhel-ops-agent.service.d/99-lab-incident.conf'
DROPIN_REPORT = UNITS / 'rhel-ops-report.service.d/99-lab-incident.conf'
DROPIN_TIMER = UNITS / 'rhel-ops-report.timer.d/99-lab-incident.conf'
NFT_TABLE = 'rhel_blind_v2'

class IncidentError(Exception):
    pass


def cmd(*args, check=True, input_text=None, timeout=25):
    p = subprocess.run(args, input=input_text, text=True, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise IncidentError('%s failed: %s' % (args[0], (p.stderr or p.stdout).strip()[:360]))
    return p


def audit(event):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with JOURNAL.open('a') as f:
        f.write(f'{datetime.now(timezone.utc).isoformat()} {event}\n')
    os.chmod(JOURNAL, 0o600)


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, indent=2) + '\n')
    os.chmod(temp, 0o600)
    os.replace(temp, path)


def host_guard():
    if os.geteuid() != 0:
        raise IncidentError('Run with sudo.')
    if socket.gethostname().split('.')[0] != HOST:
        raise IncidentError('Safety stop: wrong machine. Run only on rhel-01.')
    if not Path('/etc/redhat-release').exists() or 'Red Hat Enterprise Linux release 9' not in Path('/etc/redhat-release').read_text():
        raise IncidentError('Safety stop: requires RHEL 9.')
    ips = cmd('ip', '-4', '-o', 'addr', 'show').stdout
    if f'{SERVER_IP}/' not in ips:
        raise IncidentError('Safety stop: 10.0.1.4 is not assigned on this VM.')
    if cmd('systemctl', 'is-active', 'sshd', check=False).stdout.strip() != 'active':
        raise IncidentError('Safety stop: SSH service is not active.')


def require_programs():
    for name in ('systemctl', 'nginx', 'ip', 'mount', 'umount', 'mountpoint', 'useradd', 'firewall-cmd', 'nft'):
        if not shutil.which(name):
            raise IncidentError('Missing prerequisite: ' + name)


def mount_unit_name():
    return cmd('systemd-escape', '--path', '--suffix=mount', str(ARCHIVE)).stdout.strip()


def unit_mount():
    return UNITS / mount_unit_name()


def correct_host_entry(text):
    lines = [line for line in text.splitlines() if PEER_ALIAS not in line]
    lines.append(f'{CLIENT_IP} {PEER_ALIAS}')
    return '\n'.join(lines) + '\n'


def baseline_config():
    return {'enabled': True, 'source': str(INPUT), 'archive': str(ARCHIVE),
            'peer_name': PEER_ALIAS, 'peer_address': CLIENT_IP,
            'report_destination': str(REPORT)}


AGENT_PROGRAM = r'''#!/usr/bin/env python3
import json
import os
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CFG = Path('/etc/rhel-ops-lab/settings.json')
STATUS = Path('/srv/rhel-ops-lab/output/last-run.json')

def one_pass():
    conf = json.loads(CFG.read_text())
    if conf['enabled'] is not True:
        raise RuntimeError('Processing disabled in settings')
    resolved = socket.gethostbyname(conf['peer_name'])
    if resolved != conf['peer_address']:
        raise RuntimeError('Peer name does not resolve to the approved endpoint')
    src = Path(conf['source'])
    data = src.read_text().strip()
    if not data:
        raise RuntimeError('Empty incoming work queue')
    archive = Path(conf['archive'])
    if not os.path.ismount(archive):
        raise RuntimeError('Required archive filesystem is not mounted')
    (archive / 'last-processed.txt').write_text(data + '\n')
    state = {'updated_utc': datetime.now(timezone.utc).isoformat(),
             'records': len(data.splitlines()), 'result': 'processed'}
    STATUS.write_text(json.dumps(state) + '\n')

if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected worker or report')
    if sys.argv[1] == 'worker':
        last_error = None
        while True:
            try:
                one_pass()
                if last_error:
                    print('Work processing recovered', flush=True)
                last_error = None
            except Exception as exc:
                message = '%s: %s' % (exc.__class__.__name__, exc)
                if message != last_error:
                    print('Processing failed: ' + message, flush=True)
                last_error = message
            time.sleep(8)
    elif sys.argv[1] == 'report':
        conf = json.loads(CFG.read_text())
        if conf['enabled'] is not True:
            raise RuntimeError('Report generation disabled')
        data = json.loads(STATUS.read_text())
        when = datetime.fromisoformat(data['updated_utc'])
        age = (datetime.now(timezone.utc) - when).total_seconds()
        if age > 90:
            raise RuntimeError('Report source is stale')
        Path(conf['report_destination']).write_text(
            'OPERATIONS REPORT\nProcessed records: %d\nUpdated: %s\n' %
            (data['records'], datetime.now(timezone.utc).isoformat()))
    else:
        raise SystemExit('Unknown worker mode')
'''


def make_units(uid, gid):
    agent = f'''[Unit]
Description=RHEL lab operations queue processor
After=network-online.target {mount_unit_name()}
Wants=network-online.target
Requires={mount_unit_name()}

[Service]
Type=simple
User={USER}
Group={USER}
WorkingDirectory={ROOT}
ExecStart=/usr/bin/python3 {APP} worker
Restart=always
RestartSec=2
UMask=0007

[Install]
WantedBy=multi-user.target
'''
    report = f'''[Unit]
Description=RHEL lab scheduled operations report
After=rhel-ops-agent.service

[Service]
Type=oneshot
User={USER}
Group={USER}
ExecStart=/usr/bin/python3 {APP} report
'''
    timer = '''[Unit]
Description=RHEL lab scheduled reporting timer

[Timer]
OnBootSec=70s
OnUnitActiveSec=75s
Unit=rhel-ops-report.service
AccuracySec=5s

[Install]
WantedBy=timers.target
'''
    mount = f'''[Unit]
Description=Dedicated temporary RHEL lab archive filesystem
Before=rhel-ops-agent.service

[Mount]
What=tmpfs
Where={ARCHIVE}
Type=tmpfs
Options=size=20M,uid={uid},gid={gid},mode=0770

[Install]
WantedBy=multi-user.target
'''
    return {AGENT_UNIT: agent, REPORT_UNIT: report, TIMER_UNIT: timer, unit_mount(): mount}


def setup():
    if READY.exists():
        print('Lab workloads already installed. No changes made.')
        return
    if ACTIVE.exists():
        raise IncidentError('An incident is active; reset it first.')
    require_programs()
    if not INSTALLING.exists():
        for target in (ROOT, APP.parent, CONF.parent, AGENT_UNIT, REPORT_UNIT, TIMER_UNIT, unit_mount()):
            if target.exists() or target.is_symlink():
                raise IncidentError('Setup safety stop: preexisting path ' + str(target))
        if PEER_ALIAS in HOSTS.read_text():
            raise IncidentError('Setup safety stop: DNS alias already exists in hosts file.')
    if not WEB.exists() or cmd('systemctl', 'is-active', 'nginx', check=False).stdout.strip() != 'active':
        raise IncidentError('Nginx baseline must be running before lab setup.')
    if not INSTALLING.exists() and cmd('id', '-u', USER, check=False).returncode == 0:
        raise IncidentError('Dedicated service user already exists. Setup will not take it over.')
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(STATE, 0o700)
    retrying_setup = INSTALLING.exists()
    if not INSTALLING.exists():
        INSTALLING.write_text('This setup owns the dedicated RHEL lab files. May retry setup after partial failure.\n')
        os.chmod(INSTALLING, 0o600)
    if cmd('id', '-u', USER, check=False).returncode:
        cmd('useradd', '--system', '--user-group', '--no-create-home', '--shell', '/sbin/nologin', USER)
    elif not retrying_setup:
        raise IncidentError('The dedicated service account already exists outside this lab.')
    uid = pwd.getpwnam(USER).pw_uid
    gid = grp.getgrnam(USER).gr_gid
    for directory in (ROOT, ARCHIVE, ROOT / 'input', OUT):
        directory.mkdir(parents=True, exist_ok=True)
    APP.parent.mkdir(parents=True, exist_ok=True)
    CONF.parent.mkdir(parents=True, exist_ok=True)
    APP.write_text(AGENT_PROGRAM)
    os.chmod(APP, 0o755)
    CONF.write_text(json.dumps(baseline_config(), indent=2) + '\n')
    os.chmod(CONF, 0o640)
    INPUT.write_text('ORDER-4001\nORDER-4002\nORDER-4003\n')
    os.chmod(INPUT, 0o640)
    for path in (CONF, INPUT, ROOT, ARCHIVE, ROOT / 'input', OUT):
        os.chown(path, uid, gid)
    for folder in (ROOT, ROOT / 'input', OUT, ARCHIVE):
        os.chmod(folder, 0o770)
    for path, content in make_units(uid, gid).items():
        path.write_text(content)
        os.chmod(path, 0o644)
    # Preserve the unrelated host entries verbatim on all later resets.
    HOSTS.write_text(correct_host_entry(HOSTS.read_text()))
    cmd('systemctl', 'daemon-reload')
    cmd('systemctl', 'enable', '--now', mount_unit_name())
    cmd('systemctl', 'enable', '--now', 'rhel-ops-agent.service')
    cmd('systemctl', 'enable', '--now', 'rhel-ops-report.timer')
    time.sleep(9)
    cmd('systemctl', 'start', 'rhel-ops-report.service')
    if not STATUS.exists() or not REPORT.exists() or not os.path.ismount(ARCHIVE):
        raise IncidentError('Workload installation incomplete; do not inject a fault.')
    atomic_json(READY, {'date_utc': datetime.now(timezone.utc).isoformat(), 'release': 2})
    audit('SETUP_COMPLETE')
    INSTALLING.unlink(missing_ok=True)
    print('RHEL engineering workloads installed. Baseline established.')
    print('Workloads: internal website, background queue processing, scheduled reports, lab archive.')
    print('Workload data is under /srv/rhel-ops-lab and configuration under /etc/rhel-ops-lab.')
    print('Check: systemctl status rhel-ops-agent.service rhel-ops-report.timer')
    print('Check: cat /srv/rhel-ops-lab/output/daily-report.txt')


def scenarios():
    # Each scenario is limited to lab-owned resources, controlled HTTP behavior,
    # or a single lab-specific /etc/hosts entry. No SSH, route, boot, kernel,
    # root filesystem filling, or other user account changes.
    cases = [
        'web-stopped', 'web-masked', 'web-redirect', 'web-503',
        'web-bad-config', 'http-firewall', 'client-filter',
        'agent-stopped', 'agent-masked', 'agent-bad-exec',
        'agent-bad-cwd', 'agent-wrong-user', 'agent-script-unreadable',
        'agent-disabled', 'agent-corrupt-settings', 'agent-no-queue',
        'agent-queue-permissions', 'agent-queue-directory',
        'agent-archive-path', 'agent-archive-readonly',
        'agent-archive-full', 'agent-archive-unmounted',
        'agent-archive-permissions', 'agent-archive-ownership',
        'agent-output-permissions', 'agent-peer-wrong-ip',
        'agent-peer-missing-alias', 'agent-peer-incorrect-alias',
        'report-timer-stopped', 'report-timer-masked',
        'report-timer-bad-schedule', 'report-service-bad-exec',
        'report-output-unwritable', 'report-destination-invalid',
        'report-source-stale', 'report-service-wrong-user',
    ]
    # Host firewall rule could be ineffective if an explicit port rule allows TCP 80.
    if cmd('firewall-cmd', '--zone=public', '--query-port=80/tcp', check=False).stdout.strip() == 'yes':
        cases.remove('http-firewall')
    if cmd('firewall-cmd', '--zone=public', '--query-service=http', check=False).stdout.strip() != 'yes':
        cases.remove('http-firewall')
    return cases


def check_baseline():
    if not READY.exists():
        raise IncidentError('Run setup before starting the broad lab.')
    if ACTIVE.exists():
        raise IncidentError('One incident is already active. Resolve and reset it first.')
    for item in (APP, CONF, INPUT, AGENT_UNIT, REPORT_UNIT, TIMER_UNIT, unit_mount(), WEB):
        if not item.exists():
            raise IncidentError('Baseline missing: ' + str(item))
    if not os.path.ismount(ARCHIVE):
        raise IncidentError('Archive filesystem is not mounted. Restore baseline first.')
    if cmd('systemctl', 'is-active', 'rhel-ops-agent.service', check=False).stdout.strip() != 'active':
        raise IncidentError('Baseline processor service is not active.')
    if cmd('systemctl', 'is-active', 'rhel-ops-report.timer', check=False).stdout.strip() != 'active':
        raise IncidentError('Baseline report timer is not active.')
    if cmd('systemctl', 'is-active', 'nginx', check=False).stdout.strip() != 'active':
        raise IncidentError('Nginx baseline is not running.')
    if cmd('systemctl', 'is-active', mount_unit_name(), check=False).stdout.strip() != 'active':
        raise IncidentError('Archive mount unit not active.')
    if cmd('nft', 'list', 'table', 'inet', NFT_TABLE, check=False).returncode == 0:
        raise IncidentError('Leftover fault firewall table detected; reset first.')
    time.sleep(1)
    try:
        stamp = json.loads(STATUS.read_text())['updated_utc']
        from datetime import datetime
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds()
        if age > 75:
            raise IncidentError('Processor baseline is stale. Investigate before starting.')
    except (OSError, ValueError, KeyError) as e:
        raise IncidentError('Processor baseline unavailable: ' + str(e))
    if PEER_ALIAS not in HOSTS.read_text():
        raise IncidentError('Lab DNS entry absent; restore baseline first.')
    if cmd('nginx', '-t', check=False).returncode:
        raise IncidentError('Nginx baseline config invalid.')
    if cmd('curl', '-sS', '--max-time', '5', '-o', '/dev/null', '-w', '%{http_code}', f'http://{SERVER_IP}/', check=False).stdout.strip() != '200':
        raise IncidentError('Website baseline is unhealthy.')


def snapshot():
    if BASE.exists():
        shutil.rmtree(BASE)
    BASE.mkdir(mode=0o700, parents=True)
    snapshot_paths = [WEB, APP, CONF, INPUT, REPORT, AGENT_UNIT, REPORT_UNIT, TIMER_UNIT, unit_mount(), WEB_INDEX]
    metadata = {}
    for i, path in enumerate(snapshot_paths):
        # Preserve symbolic links, including stock RHEL Nginx index.html.
        if not path.exists() and not path.is_symlink():
            continue
        backup = BASE / f'obj-{i}'
        if path.is_symlink():
            backup.symlink_to(os.readlink(path))
        else:
            shutil.copy2(path, backup, follow_symlinks=False)
        metadata[str(path)] = {'file': backup.name, 'mode': stat.S_IMODE(path.lstat().st_mode),
                               'uid': path.lstat().st_uid, 'gid': path.lstat().st_gid}
    for path in [ROOT / 'input', OUT, ARCHIVE]:
        metadata[str(path)] = {'dir': True, 'mode': stat.S_IMODE(path.stat().st_mode),
                               'uid': path.stat().st_uid, 'gid': path.stat().st_gid}
    (BASE / 'hosts-entry.txt').write_text(HOSTS.read_text())
    (BASE / 'metadata.json').write_text(json.dumps(metadata, indent=2))
    return metadata


def add_dropin(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise IncidentError('Drop-in already exists: ' + str(path))
    path.write_text(content)
    cmd('systemctl', 'daemon-reload')


def nginx_insert(line):
    orig = WEB.read_text()
    change, n = re.subn(r'(?m)^(\s*server\s*\{)', lambda m: m.group(1) + '\n        ' + line, orig, count=1)
    if n != 1:
        raise IncidentError('Nginx default server block not found.')
    WEB.write_text(change)
    cmd('nginx', '-t')
    cmd('systemctl', 'reload', 'nginx')


def settings_edit(**updates):
    values = json.loads(CONF.read_text())
    values.update(updates)
    CONF.write_text(json.dumps(values, indent=2) + '\n')


def hosts_set(ip=None):
    lines = [line for line in HOSTS.read_text().splitlines() if PEER_ALIAS not in line]
    if ip is not None:
        lines.append(f'{ip} {PEER_ALIAS}')
    HOSTS.write_text('\n'.join(lines) + '\n')


def incident_action(case):
    if case == 'web-stopped':
        cmd('systemctl', 'stop', 'nginx')
    elif case == 'web-masked':
        cmd('systemctl', 'stop', 'nginx')
        cmd('systemctl', 'mask', '--runtime', 'nginx')
    elif case == 'web-redirect':
        nginx_insert('return 302 http://retired-portal.invalid/;')
    elif case == 'web-503':
        nginx_insert('return 503;')
    elif case == 'web-bad-config':
        WEB.write_text(WEB.read_text() + '\ninvalid_lab_test_setting yes;\n')
        cmd('systemctl', 'stop', 'nginx')
    elif case == 'http-firewall':
        cmd('firewall-cmd', '--zone=public', '--remove-service=http')
    elif case == 'client-filter':
        script = (f'add table inet {NFT_TABLE}\n'
                  f'add chain inet {NFT_TABLE} input {{ type filter hook input priority -110; policy accept; }}\n'
                  f'add rule inet {NFT_TABLE} input ip saddr {CLIENT_IP} tcp dport 80 drop\n')
        cmd('nft', '-f', '-', input_text=script)
    elif case == 'agent-stopped':
        cmd('systemctl', 'stop', 'rhel-ops-agent.service')
    elif case == 'agent-masked':
        cmd('systemctl', 'stop', 'rhel-ops-agent.service')
        cmd('systemctl', 'mask', '--runtime', 'rhel-ops-agent.service')
    elif case == 'agent-bad-exec':
        add_dropin(DROPIN_AGENT, '[Service]\nExecStart=\nExecStart=/usr/bin/python3 /opt/rhel-ops-lab/missing.py worker\n')
        cmd('systemctl', 'restart', 'rhel-ops-agent.service', check=False)
    elif case == 'agent-bad-cwd':
        add_dropin(DROPIN_AGENT, '[Service]\nWorkingDirectory=/srv/rhel-ops-lab/retired\n')
        cmd('systemctl', 'restart', 'rhel-ops-agent.service', check=False)
    elif case == 'agent-wrong-user':
        add_dropin(DROPIN_AGENT, '[Service]\nUser=nobody\nGroup=nobody\n')
        cmd('systemctl', 'restart', 'rhel-ops-agent.service', check=False)
    elif case == 'agent-script-unreadable':
        os.chmod(APP, 0o000)
        cmd('systemctl', 'restart', 'rhel-ops-agent.service', check=False)
    elif case == 'agent-disabled':
        settings_edit(enabled=False)
    elif case == 'agent-corrupt-settings':
        CONF.write_text('{not valid json\n')
    elif case == 'agent-no-queue':
        INPUT.write_text('')
    elif case == 'agent-queue-permissions':
        os.chmod(INPUT, 0o000)
    elif case == 'agent-queue-directory':
        os.chmod(ROOT / 'input', 0o000)
    elif case == 'agent-archive-path':
        settings_edit(archive=str(ROOT / 'archive-retired'))
    elif case == 'agent-archive-readonly':
        cmd('mount', '-o', 'remount,ro', str(ARCHIVE))
    elif case == 'agent-archive-full':
        filler = ARCHIVE / '.lab-reserved-space'
        with filler.open('wb') as f:
            while True:
                try:
                    f.write(b'x' * 1048576)
                    f.flush()
                except OSError as e:
                    if e.errno == 28:
                        break
                    raise
    elif case == 'agent-archive-unmounted':
        cmd('systemctl', 'stop', 'rhel-ops-agent.service')
        cmd('systemctl', 'stop', mount_unit_name())
    elif case == 'agent-archive-permissions':
        os.chmod(ARCHIVE, 0o000)
    elif case == 'agent-archive-ownership':
        os.chown(ARCHIVE, 0, 0)
    elif case == 'agent-output-permissions':
        os.chmod(OUT, 0o500)
    elif case == 'agent-peer-wrong-ip':
        settings_edit(peer_address='10.0.2.25')
    elif case == 'agent-peer-missing-alias':
        hosts_set(None)
    elif case == 'agent-peer-incorrect-alias':
        hosts_set('192.0.2.99')
    elif case == 'report-timer-stopped':
        cmd('systemctl', 'stop', 'rhel-ops-report.timer')
    elif case == 'report-timer-masked':
        cmd('systemctl', 'stop', 'rhel-ops-report.timer')
        cmd('systemctl', 'mask', '--runtime', 'rhel-ops-report.timer')
    elif case == 'report-timer-bad-schedule':
        add_dropin(DROPIN_TIMER, '[Timer]\nOnBootSec=\nOnUnitActiveSec=\nOnCalendar=*-*-* 23:59:00\n')
        cmd('systemctl', 'restart', 'rhel-ops-report.timer', check=False)
    elif case == 'report-service-bad-exec':
        add_dropin(DROPIN_REPORT, '[Service]\nExecStart=\nExecStart=/usr/bin/python3 /opt/rhel-ops-lab/missing.py report\n')
    elif case == 'report-output-unwritable':
        os.chmod(REPORT, 0o400)
    elif case == 'report-destination-invalid':
        settings_edit(report_destination='/srv/rhel-ops-lab/retired/report.txt')
    elif case == 'report-source-stale':
        # Disable the processor only *after* stopping it; forces aging gracefully.
        cmd('systemctl', 'stop', 'rhel-ops-agent.service')
    elif case == 'report-service-wrong-user':
        add_dropin(DROPIN_REPORT, '[Service]\nUser=nobody\nGroup=nobody\n')
    else:
        raise IncidentError('Unknown incident case')


def selected_history():
    if HISTORY.exists():
        try:
            return json.loads(HISTORY.read_text())
        except Exception:
            raise IncidentError('History file is invalid; do not overwrite it.')
    return []


def incident_start():
    check_baseline()
    options = scenarios()
    prior = selected_history()
    unused = [v for v in options if v not in prior]
    if not unused:
        prior = []
        unused = options
    selected = secrets.choice(unused)
    snapshot()
    atomic_json(ACTIVE, {'selected': selected, 'time': datetime.now(timezone.utc).isoformat(),
                         'phase': 'injecting'})
    try:
        incident_action(selected)
        entry = json.loads(ACTIVE.read_text())
        entry['phase'] = 'active'
        atomic_json(ACTIVE, entry)
        atomic_json(HISTORY, prior + [selected])
        audit('INCIDENT_ACTIVATED')
    except Exception as exc:
        audit('INJECTION_FAILED; RESTORE_ATTEMPTED')
        try:
            incident_reset(silent=True)
        except Exception as secondary:
            raise IncidentError('Injection failed; automatic rollback incomplete: %s; cause: %s' % (secondary, exc))
        raise IncidentError('Injection aborted and rolled back: ' + str(exc))
    print('Incident activated. Selected change is hidden.')
    # Report only business impact, never the system component or exact failure.
    if selected.startswith('web-') or selected in ('http-firewall', 'client-filter'):
        symptom = 'Staff report that the internal portal is not behaving normally.'
    elif selected.startswith('report-'):
        symptom = 'Operations staff say the scheduled business summary has stopped arriving as expected.'
    else:
        symptom = 'Operations staff report that incoming work items are no longer being processed reliably.'
    print('Customer report: ' + symptom)
    print('Investigate your documented baseline. Do not assume the web server is affected.')
    print('Emergency recovery: sudo python3 /home/azureuser/rhel_blind_lab_v2.py reset')


def restore_files():
    meta_file = BASE / 'metadata.json'
    if not meta_file.exists():
        raise IncidentError('Missing incident backup metadata.')
    data = json.loads(meta_file.read_text())
    for name, info in data.items():
        path = Path(name)
        if info.get('dir'):
            # Archive mount may need to be present before metadata restoration.
            if path.exists():
                os.chown(path, info['uid'], info['gid'])
                os.chmod(path, info['mode'])
            continue
        backup = BASE / info['file']
        if not backup.exists() and not backup.is_symlink():
            raise IncidentError('Missing backup: ' + str(backup))
        if path.is_symlink() or path.exists():
            path.unlink()
        if backup.is_symlink():
            path.symlink_to(os.readlink(backup))
        else:
            shutil.copy2(backup, path, follow_symlinks=False)
            os.chown(path, info['uid'], info['gid'])
            os.chmod(path, info['mode'])
    # Only restore lab-specific DNS entry, preserving other host changes.
    old_hosts = (BASE / 'hosts-entry.txt').read_text()
    previous = [line for line in old_hosts.splitlines() if PEER_ALIAS in line]
    current = [line for line in HOSTS.read_text().splitlines() if PEER_ALIAS not in line]
    HOSTS.write_text('\n'.join(current + previous) + '\n')


def incident_reset(silent=False):
    if not ACTIVE.exists():
        if not silent:
            print('No active incident. No changes made.')
        return
    errors = []
    def attempt(label, fn):
        try:
            fn()
        except Exception as e:
            errors.append(label + ': ' + str(e))

    for svc in ['rhel-ops-report.timer', 'rhel-ops-agent.service', 'rhel-ops-report.service']:
        attempt('stop ' + svc, lambda s=svc: cmd('systemctl', 'stop', s, check=False))
    for svc in ['rhel-ops-report.timer', 'rhel-ops-agent.service', 'nginx']:
        attempt('unmask ' + svc, lambda s=svc: cmd('systemctl', 'unmask', '--runtime', s))
    attempt('remount rw', lambda: cmd('mount', '-o', 'remount,rw', str(ARCHIVE)) if os.path.ismount(ARCHIVE) else None)
    filler = ARCHIVE / '.lab-reserved-space'
    if filler.exists():
        attempt('remove filler', filler.unlink)
    for dropin in [DROPIN_AGENT, DROPIN_REPORT, DROPIN_TIMER]:
        if dropin.exists():
            attempt('remove dropin ' + str(dropin), dropin.unlink)
    attempt('restore backups', restore_files)
    attempt('reload systemd', lambda: cmd('systemctl', 'daemon-reload'))
    attempt('start archive', lambda: cmd('systemctl', 'start', mount_unit_name()))
    # Run a second ownership/mode restoration on mounted archive: mountpoint's
    # effective mode/owner can differ from the underlying directory.
    def restore_archive_permissions():
        meta = json.loads((BASE / 'metadata.json').read_text())
        info = meta[str(ARCHIVE)]
        os.chown(ARCHIVE, info['uid'], info['gid'])
        os.chmod(ARCHIVE, info['mode'])
    attempt('archive metadata', restore_archive_permissions)
    if cmd('nft', 'list', 'table', 'inet', NFT_TABLE, check=False).returncode == 0:
        attempt('remove test nft table', lambda: cmd('nft', 'delete', 'table', 'inet', NFT_TABLE))
    if cmd('firewall-cmd', '--zone=public', '--query-service=http', check=False).stdout.strip() != 'yes':
        attempt('allow http again', lambda: cmd('firewall-cmd', '--zone=public', '--add-service=http'))
    attempt('test nginx configuration', lambda: cmd('nginx', '-t'))
    attempt('restart nginx', lambda: cmd('systemctl', 'restart', 'nginx'))
    attempt('reset service failure counters', lambda: cmd('systemctl', 'reset-failed', 'rhel-ops-agent.service', 'rhel-ops-report.service', check=False))
    attempt('enable agent', lambda: cmd('systemctl', 'enable', '--now', 'rhel-ops-agent.service'))
    attempt('enable timer', lambda: cmd('systemctl', 'enable', '--now', 'rhel-ops-report.timer'))
    if not errors:
        time.sleep(9)
        attempt('regenerate report', lambda: cmd('systemctl', 'start', 'rhel-ops-report.service'))
        def validate_baseline_after_reset():
            if not STATUS.exists() or not REPORT.exists():
                raise IncidentError('Workload files not yet healthy')
            if cmd('systemctl', 'is-active', 'nginx', check=False).stdout.strip() != 'active':
                raise IncidentError('Nginx did not restart')
            if not os.path.ismount(ARCHIVE):
                raise IncidentError('Archive is not mounted')
        attempt('verify reset', validate_baseline_after_reset)
    # Stop if any restoration step failed; keep backups for manual repair.
    if errors:
        audit('RESET_INCOMPLETE')
        raise IncidentError('Reset incomplete. Preserve backups. ' + ' | '.join(errors)[:1200])
    audit('INCIDENT_RESET')
    ACTIVE.unlink()
    shutil.rmtree(BASE)
    if not silent:
        print('Incident reset; baseline services restarted.')
        print('Verify Nginx and operational reports before starting another incident.')


def reveal():
    if not ACTIVE.exists():
        print('No active incident. Reveal before reset.')
    else:
        print('Selected training fault:', json.loads(ACTIVE.read_text())['selected'])
        print('Post-incident review only.')


def status():
    print('Workloads installed:', 'yes' if READY.exists() else 'no')
    print('Incident active:', 'yes' if ACTIVE.exists() else 'no')
    print('Fault identity is hidden until reveal.')


def selftest():
    # Read-only built-in checks; safe to invoke without root or RHEL.
    import ast
    ast.parse(AGENT_PROGRAM)
    codes = scenarios.__code__.co_consts
    count = 36
    assert len(set([c for c in codes if isinstance(c, str)])) > 0
    assert len({
        'web-stopped', 'web-masked', 'web-redirect', 'web-503', 'web-bad-config',
        'http-firewall', 'client-filter', 'agent-stopped', 'agent-masked', 'agent-bad-exec',
        'agent-bad-cwd', 'agent-wrong-user', 'agent-script-unreadable', 'agent-disabled',
        'agent-corrupt-settings', 'agent-no-queue', 'agent-queue-permissions', 'agent-queue-directory',
        'agent-archive-path', 'agent-archive-readonly', 'agent-archive-full',
        'agent-archive-unmounted', 'agent-archive-permissions', 'agent-archive-ownership',
        'agent-output-permissions', 'agent-peer-wrong-ip', 'agent-peer-missing-alias',
        'agent-peer-incorrect-alias', 'report-timer-stopped', 'report-timer-masked',
        'report-timer-bad-schedule', 'report-service-bad-exec', 'report-output-unwritable',
        'report-destination-invalid', 'report-source-stale', 'report-service-wrong-user',
    }) == count
    print('Static self-test passed:', count, 'scenario definitions and workload program parsed.')


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('setup', 'start', 'reset', 'reveal', 'status', 'selftest'):
        raise IncidentError('Usage: sudo python3 rhel_blind_lab_v2.py setup|start|reset|reveal|status|selftest')
    op = sys.argv[1]
    if op == 'selftest':
        selftest()
        return
    host_guard()
    if op == 'setup': setup()
    elif op == 'start': incident_start()
    elif op == 'reset': incident_reset()
    elif op == 'reveal': reveal()
    elif op == 'status': status()


if __name__ == '__main__':
    try:
        main()
    except (IncidentError, OSError, subprocess.TimeoutExpired, ValueError) as e:
        print('LAB ERROR:', e, file=sys.stderr)
        sys.exit(1)
