# Blind fault-injection utilities

These tools are **AI-assisted training utilities** supplied as source for transparency. Their purpose is to present reproducible, unfamiliar RHEL incidents for the engineer to investigate. They are not production-ready fault-injection software.

> **Spoiler warning:** Reading the Python source reveals the possible faults. If you're training blind, don't inspect the script until completing the exercise. Completed incident writeups also reveal past faults.

## Catalogs and status

| File | Intended environment | Catalog size | Live validation in this repository |
| --- | --- | --- | --- |
| `se001_blind_lab.py` | RHEL 9, `rhel-01`, `10.0.1.4` | 27 cases, mostly Nginx/HTTP | Two scenarios used and recovered (INC-001, INC-002) |
| `rhel_blind_lab_v2.py` | Same RHEL lab, broader synthetic workloads | Up to 36 cases | **Setup and scenarios not yet verified live** |

The number available at runtime may be lower than the catalog size because the script checks current prerequisites.

## Safety constraints

- Runs with **root privileges** and intentionally modifies selected operating-system configuration, service state, and lab-owned files.
- Hostname, RHEL release, and private IP checks are included, but are not a replacement for isolation or a snapshot/recovery strategy.
- Do not use on production, a shared server, or any machine containing valuable data.
- Only activate **one** injector at a time. Reset V1 before installing/activating V2.
- Keep SSH accessible and verify an independent recovery method before injecting.
- Do not treat the `reset` message as the sole verification: check affected services and functionality afterward.
- Injector state and audit records are kept under `/var/lib/...` on the VM. Do not upload those raw records or any private configuration to GitHub.

## V1 operations (existing module)

Run on `rhel-01` only:

```bash
sudo python3 /home/azureuser/se001_blind_lab.py status
sudo python3 /home/azureuser/se001_blind_lab.py start
sudo python3 /home/azureuser/se001_blind_lab.py reveal
sudo python3 /home/azureuser/se001_blind_lab.py reset
```

`reveal` is intended for **after** independent diagnosis and recovery, before `reset` removes the active record.

## V2 operations (prepared, not yet verified on Azure)

Transfer the script to `rhel-01`. Check the environment and read-only self-test before installation:

```bash
sudo python3 /home/azureuser/rhel_blind_lab_v2.py selftest
sudo python3 /home/azureuser/rhel_blind_lab_v2.py setup
```

Verify the installed workloads, including the lab operations agent and report timer, before activating an incident. Once the baseline is healthy:

```bash
sudo python3 /home/azureuser/rhel_blind_lab_v2.py status
sudo python3 /home/azureuser/rhel_blind_lab_v2.py start
# ... investigate and verify recovery ...
sudo python3 /home/azureuser/rhel_blind_lab_v2.py reveal
sudo python3 /home/azureuser/rhel_blind_lab_v2.py reset
```

If setup, injection, or reset fails, **stop and preserve the script's state and backups**. Investigate instead of forcing repeated runs. This tool has passed static checks, but execution against the actual VMs has not been recorded here.

## Versioning policy

- Do not silently edit a published script while an incident is active.
- Keep a changelog or commit describing any future correction to safety, behavior, or recovery logic.
- Record the exact script version used for each new incident report.
- Never publish SSH private keys, Terraform state, privileged runtime logs, or unrelated production configuration alongside the source.
