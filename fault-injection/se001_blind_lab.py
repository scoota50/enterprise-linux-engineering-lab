#!/usr/bin/env python3
"""Isolated RHEL 9 fault lab. Never run outside the designated test VM.

Usage: sudo python3 se001_blind_lab.py start|reset|status|reveal
"""

import json
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Bound to the user's disposable two-VM RHEL training environment.
HOST = "rhel-01"
HOST_IP = "10.0.1.4"
CLIENT_IP = "10.0.1.5"
CONFIG = Path("/etc/nginx/nginx.conf")
WEBROOT = Path("/usr/share/nginx/html")
INDEX = WEBROOT / "index.html"
AUTH_FILE = Path("/etc/nginx/.se001-lab-auth")
STATE_DIR = Path("/var/lib/se001-blind-lab")
MANIFEST = STATE_DIR / "active.json"
HISTORY = STATE_DIR / "history.json"
LOG = STATE_DIR / "events.log"
NGINX_BACKUP = STATE_DIR / "nginx.conf.backup"
INDEX_BACKUP = STATE_DIR / "index.html.backup"


class LabError(Exception):
    pass


def run(*cmd, check=True, input_text=None):
    p = subprocess.run(cmd, input=input_text, text=True, capture_output=True)
    if check and p.returncode:
        raise LabError(f"Action failed ({cmd[0]}): {p.stderr.strip() or p.stdout.strip()}")
    return p


def log(message):
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat()} {message}\n")
    os.chmod(LOG, 0o600)


def require_root_and_host():
    if os.geteuid() != 0:
        raise LabError("Use sudo.")
    if socket.gethostname().split(".")[0] != HOST:
        raise LabError("Safety check failed: this script runs only on the designated rhel-01 lab VM.")
    a = run("ip", "-4", "-o", "addr", "show")
    if f"{HOST_IP}/" not in a.stdout:
        raise LabError("Safety check failed: the designated private IP is not present.")
    release = Path("/etc/redhat-release")
    if not release.exists() or "Red Hat Enterprise Linux release 9" not in release.read_text():
        raise LabError("Safety check failed: expected Red Hat Enterprise Linux 9.")


def require_base():
    for binary in ["systemctl", "nginx", "firewall-cmd", "nft", "curl", "ip", "ping"]:
        if not shutil.which(binary):
            raise LabError(f"Required executable not found: {binary}")
    if not CONFIG.is_file() or not INDEX.is_file():
        raise LabError("Expected stock Nginx config/homepage not found. No changes made.")
    if run("systemctl", "is-active", "nginx", check=False).stdout.strip() != "active":
        raise LabError("Nginx is not running; fix the baseline before starting an incident.")
    if run("systemctl", "is-active", "firewalld", check=False).stdout.strip() != "active":
        raise LabError("Firewalld is not running; fix the baseline before starting an incident.")
    if run("firewall-cmd", "--zone=public", "--query-service=http", check=False).stdout.strip() != "yes":
        raise LabError("Expected runtime HTTP allowance missing. Restore the baseline first.")
    code = run("curl", "-sS", "--max-time", "5", "-o", "/dev/null", "-w", "%{http_code}", f"http://{HOST_IP}/", check=False)
    if code.returncode or code.stdout.strip() != "200":
        raise LabError("The lab homepage is not healthy before injection. No changes made.")
    if not re.search(r"(?m)^\s*server\s*\{", CONFIG.read_text()):
        raise LabError("Could not identify the expected server block. No changes made.")
    client = run("ping", "-c", "1", "-W", "2", CLIENT_IP, check=False)
    if client.returncode:
        raise LabError("The designated lab client is not reachable. Start both VMs and verify their IPs first.")
    if run("nft", "list", "table", "inet", "se001_blind", check=False).returncode == 0:
        raise LabError("A leftover lab nftables table exists; investigate or use reset before proceeding.")


def save_baseline():
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(STATE_DIR, 0o700)
    shutil.copy2(CONFIG, NGINX_BACKUP)
    shutil.copy2(INDEX, INDEX_BACKUP)
    baseline = {
        "started": datetime.now(timezone.utc).isoformat(),
        "index_mode": stat.S_IMODE(INDEX.stat().st_mode),
        "root_mode": stat.S_IMODE(WEBROOT.stat().st_mode),
        "nginx_enabled": run("systemctl", "is-enabled", "nginx", check=False).stdout.strip(),
        "http_runtime_allowed": run("firewall-cmd", "--zone=public", "--query-service=http", check=False).stdout.strip() == "yes",
        "selected": "pending"
    }
    MANIFEST.write_text(json.dumps(baseline))
    os.chmod(MANIFEST, 0o600)
    return baseline


def update_manifest(obj):
    MANIFEST.write_text(json.dumps(obj))
    os.chmod(MANIFEST, 0o600)


def insert_at_server(stanza):
    original = NGINX_BACKUP.read_text()
    # Insert in the first uncommented server block; no accidental text substitutions.
    pattern = re.compile(r"(?m)^(\s*server\s*\{)")
    if not pattern.search(original):
        raise LabError("Expected Nginx server block no longer present.")
    new_text = pattern.sub(lambda m: m.group(1) + "\n" + stanza + "\n", original, count=1)
    CONFIG.write_text(new_text)
    run("nginx", "-t")
    run("systemctl", "reload", "nginx")


def change_listen(new_listen):
    original = NGINX_BACKUP.read_text()
    count = 0
    # The stock RHEL config has a default IPv4 listener plus a default IPv6 listener.
    text, n = re.subn(r"(?m)^(\s*)listen\s+80\s+default_server\s*;", r"\1listen " + new_listen + ";", original, count=1)
    count += n
    # Remove any default IPv6 listener, so an IPv4-only client sees the intended fault.
    text, n6 = re.subn(r"(?m)^\s*listen\s+\[::\]:80\s+default_server\s*;\s*\n?", "", text, count=1)
    if count != 1:
        raise LabError("Stock listener directive not found; aborted safely.")
    CONFIG.write_text(text)
    run("nginx", "-t")
    run("systemctl", "reload", "nginx")


def firewall_rich(verb):
    rule = f'rule family="ipv4" source address="{CLIENT_IP}/32" port port="80" protocol="tcp" {verb}'
    run("firewall-cmd", "--zone=public", "--add-rich-rule=" + rule)


def nft_rule(chain, match):
    script = (
        "add table inet se001_blind\n"
        f"add chain inet se001_blind {chain} {{ type filter hook {chain} priority -100; policy accept; }}\n"
        f"add rule inet se001_blind {chain} {match}\n"
    )
    run("nft", "-f", "-", input_text=script)


def install_fault(case):
    # No faults alter SSH (22/tcp), the VM's NIC, routing, DNS, or Azure resources.
    if case == "nginx-stopped":
        run("systemctl", "stop", "nginx")
    elif case == "nginx-masked":
        run("systemctl", "stop", "nginx")
        run("systemctl", "mask", "--runtime", "nginx")
    elif case == "config-invalid":
        CONFIG.write_text(NGINX_BACKUP.read_text() + "\ninvalid_blind_lab_directive on;\n")
        run("systemctl", "stop", "nginx")
    elif case == "loopback-only":
        change_listen("127.0.0.1:80 default_server")
    elif case == "unexpected-port":
        change_listen("8081 default_server")
    elif case == "temporary-error":
        insert_at_server("        return 503;")
    elif case == "access-denied":
        insert_at_server("        return 403;")
    elif case == "missing-route":
        insert_at_server("        location = / { try_files /__se001_nonexistent_page__ =404; }")
    elif case == "abrupt-close":
        insert_at_server("        return 444;")
    elif case == "external-redirect":
        insert_at_server("        return 302 http://internal-legacy.invalid/;")
    elif case == "upstream-unreachable":
        insert_at_server("        location = / { proxy_pass http://127.0.0.1:65534; }")
    elif case == "rewrite-loop":
        insert_at_server("        location = / { rewrite ^ /__loop_one last; }\n        location = /__loop_one { rewrite ^ /__loop_two last; }\n        location = /__loop_two { rewrite ^ /__loop_one last; }")
    elif case == "basic-auth":
        AUTH_FILE.write_text("labuser:$apr1$abcdefgh$gJbg8yS4h2sxxwzEjsGhB0\n")
        os.chmod(AUTH_FILE, 0o644)
        insert_at_server(f'        auth_basic "Restricted";\n        auth_basic_user_file {AUTH_FILE};')
    elif case == "specific-client-denied":
        insert_at_server(f"        deny {CLIENT_IP};")
    elif case == "head-not-allowed":
        insert_at_server('        if ($request_method = HEAD) { return 405; }')
    elif case == "unexpected-host":
        insert_at_server(f'        if ($host = "{HOST_IP}") {{ return 421; }}')
    elif case == "missing-web-root":
        insert_at_server("        location = / { root /var/lib/se001-blind-lab/no-such-document-root; }")
    elif case == "unreadable-index":
        os.chmod(INDEX, 0o000)
    elif case == "untraversable-root":
        os.chmod(WEBROOT, 0o000)
    elif case == "selinux-document-context":
        run("chcon", "-t", "user_home_t", str(INDEX))
    elif case == "unexpected-content":
        INDEX.write_text("<html><title>Maintenance</title><body><h1>Maintenance page</h1><p>Please try again later.</p></body></html>\n")
        os.chmod(INDEX, 0o644)
    elif case == "runtime-http-denied":
        run("firewall-cmd", "--zone=public", "--remove-service=http")
    elif case == "client-drop":
        firewall_rich("drop")
    elif case == "client-reject":
        firewall_rich("reject")
    elif case == "extra-input-filter":
        nft_rule("input", f"ip saddr {CLIENT_IP} tcp dport 80 drop")
    elif case == "extra-output-filter":
        nft_rule("output", f"ip daddr {CLIENT_IP} tcp sport 80 drop")
    elif case == "tcp-reset-filter":
        nft_rule("input", f"ip saddr {CLIENT_IP} tcp dport 80 reject with tcp reset")
    else:
        raise LabError("No applicable scenario selected.")


CASES = [
    "nginx-stopped", "nginx-masked", "config-invalid", "loopback-only",
    "unexpected-port", "temporary-error", "access-denied", "missing-route",
    "abrupt-close", "external-redirect", "upstream-unreachable", "rewrite-loop",
    "basic-auth", "specific-client-denied", "head-not-allowed", "unexpected-host",
    "missing-web-root", "unreadable-index", "untraversable-root",
    "selinux-document-context", "unexpected-content", "runtime-http-denied",
    "client-drop", "client-reject", "extra-input-filter", "extra-output-filter",
    "tcp-reset-filter"
]


def eligible():
    options = list(CASES)
    if run("getenforce", check=False).stdout.strip() != "Enforcing":
        options.remove("selinux-document-context")
    # The runtime service-removal exercise would have no effect if port 80
    # is separately allowed by an explicit port rule.
    if run("firewall-cmd", "--zone=public", "--query-port=80/tcp", check=False).stdout.strip() == "yes":
        options.remove("runtime-http-denied")
    return options


def history_list():
    if HISTORY.exists():
        try:
            return json.loads(HISTORY.read_text())
        except (json.JSONDecodeError, OSError):
            return []
    return []


def start():
    if MANIFEST.exists():
        raise LabError("An incident is already active. Investigate it, then use 'reset' before another.")
    require_base()
    cases = eligible()
    previous = history_list()
    not_seen = [c for c in cases if c not in previous]
    if not not_seen:
        previous = []
        not_seen = cases
    chosen = secrets.choice(not_seen)
    baseline = save_baseline()
    baseline["selected"] = chosen
    update_manifest(baseline)
    try:
        install_fault(chosen)
        # Check that the relevant condition was actually applied, when readily testable.
        if chosen in ("nginx-stopped", "nginx-masked", "config-invalid"):
            if run("systemctl", "is-active", "nginx", check=False).stdout.strip() == "active":
                raise LabError("Service disruption could not be confirmed")
        log("INCIDENT_ARMED")  # Deliberately does not disclose selected case.
        HISTORY.write_text(json.dumps(previous + [chosen]))
        os.chmod(HISTORY, 0o600)
    except Exception:
        recover(silent=True)
        raise
    print("Incident deployed on the isolated lab server.")
    print("Investigate independently from rhel-02 and/or rhel-01.")
    print("Selected condition is intentionally not displayed.")
    print("Emergency recovery: sudo python3 se001_blind_lab.py reset")


def recover(silent=False):
    # Clean only artifacts this lab owns; never touch SSH or Azure networking.
    if not MANIFEST.exists():
        if not silent:
            print("No active incident to reset.")
        return
    state = json.loads(MANIFEST.read_text())
    problems = []

    def attempt(fn):
        try:
            fn()
        except Exception as exc:
            problems.append(str(exc))

    attempt(lambda: run("systemctl", "unmask", "--runtime", "nginx"))
    if NGINX_BACKUP.exists():
        attempt(lambda: shutil.copy2(NGINX_BACKUP, CONFIG))
    if INDEX_BACKUP.exists():
        attempt(lambda: shutil.copy2(INDEX_BACKUP, INDEX))
    if INDEX.exists():
        attempt(lambda: os.chmod(INDEX, state.get("index_mode", 0o644)))
    if WEBROOT.exists():
        attempt(lambda: os.chmod(WEBROOT, state.get("root_mode", 0o755)))
    # Restore the packaging-provided SELinux label if policy and tool are available.
    if shutil.which("restorecon") and INDEX.exists():
        attempt(lambda: run("restorecon", "-F", str(INDEX)))
    if AUTH_FILE.exists():
        attempt(lambda: AUTH_FILE.unlink())
    if run("nft", "list", "table", "inet", "se001_blind", check=False).returncode == 0:
        attempt(lambda: run("nft", "delete", "table", "inet", "se001_blind"))
    if run("systemctl", "is-active", "firewalld", check=False).stdout.strip() == "active":
        for verb in ("drop", "reject"):
            rule = f'rule family="ipv4" source address="{CLIENT_IP}/32" port port="80" protocol="tcp" {verb}'
            if run("firewall-cmd", "--zone=public", "--query-rich-rule=" + rule, check=False).returncode == 0:
                attempt(lambda r=rule: run("firewall-cmd", "--zone=public", "--remove-rich-rule=" + r))
        if state.get("http_runtime_allowed"):
            attempt(lambda: run("firewall-cmd", "--zone=public", "--add-service=http"))
    attempt(lambda: run("nginx", "-t"))
    attempt(lambda: run("systemctl", "restart", "nginx"))
    if problems:
        # Keep the state and backups available for recovery instead of claiming success.
        raise LabError("Reset incomplete; state preserved. Errors: " + "; ".join(problems))
    log("INCIDENT_RESET")
    MANIFEST.unlink()
    if not silent:
        print("Lab configuration restored. Verify service health from the client.")


def reveal():
    if not MANIFEST.exists():
        print("No active incident. Use 'start' to deploy one.")
        return
    info = json.loads(MANIFEST.read_text())
    print("Selected training fault:", info["selected"])
    print("This is for post-incident review only.")


def status():
    print("Active incident: " + ("yes" if MANIFEST.exists() else "no"))
    print("The scenario remains hidden until 'reveal' is requested.")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "reset", "status", "reveal"):
        raise LabError("Usage: sudo python3 se001_blind_lab.py start|reset|status|reveal")
    require_root_and_host()
    {"start": start, "reset": recover, "status": status, "reveal": reveal}[sys.argv[1]]()


if __name__ == "__main__":
    try:
        main()
    except (LabError, OSError, ValueError) as e:
        print("Lab error:", e, file=sys.stderr)
        sys.exit(1)
