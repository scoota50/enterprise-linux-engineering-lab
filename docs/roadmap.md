# Engineering mastery roadmap

This is a capability roadmap, not a promise of completed experience. Every milestone must have independent validation and an incident report or equivalent engineering record.

| Phase | Scope | Status | Evidence needed |
| --- | --- | --- | --- |
| 1 | RHEL boot/kernel and systemd fundamentals | In progress | Post-upgrade checks, recovery reasoning |
| 2 | Two-machine networking and HTTP troubleshooting | Two blind incidents complete | Independent client tests, root cause, recovery |
| 3 | Broader RHEL operations workload / V2 injection | Prepared, **not yet verified live** | Successful setup and baseline, non-web incident |
| 4 | Storage engineering with dedicated scratch disks | Planned | LVM, XFS, mounts, filesystem repair and safe recovery |
| 5 | Identity and authentication | Planned | PAM, SSSD, Kerberos/LDAP in an isolated identity lab |
| 6 | Security depth | Planned | SELinux and nftables investigation with rule-path evidence |
| 7 | Performance and observability | Planned | CPU/memory/I/O bottlenecks, logs, metrics, validation |
| 8 | Backup, recovery, reliability | Planned | Restore test, RPO/RTO reasoning, failure-safe procedures |
| 9 | Controlled configuration management | Planned | Drift detection, auditability, repeatability without skipping diagnosis |

## Advancement standard

Do not mark a topic complete solely because a configuration command succeeded. Demonstrate the ability to explain the mechanism, recognize abnormal behavior, recover safely, and prove the required service or workload functions again.

## Next portfolio update

1. Verify installation of the V2 synthetic workloads on the real lab VMs.
2. Establish baseline outputs from both machines.
3. Complete the first blind non-web incident.
4. Document the results in `incidents/INC-003.md` using the template.
5. Add evidence without exposing secrets or falsely claiming tests that were not run.
