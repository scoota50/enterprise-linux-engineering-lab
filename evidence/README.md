# Evidence index

Evidence exists to prove **what was actually observed**, not to decorate the repository.

## Captured artifacts

| File | Provenance | Supports |
| --- | --- | --- |
| [`baseline-client-connectivity.png`](baseline-client-connectivity.png) | Screenshot supplied during the lab, 2026-11-27 | ICMP and HTTP 200 from `rhel-02` to `rhel-01`, before later faults |
| [`inc-002-directory-inspection.png`](inc-002-directory-inspection.png) | Screenshot supplied during INC-002, 2026-11-29 | `index.html` symlink under the Nginx document root |

These screenshots are baseline/investigation evidence, not screenshots of every remediation step.

## Future evidence checklist

- [ ] Before/after service state and configuration verification (redacted)
- [ ] Relevant log excerpts with timestamps and minimal sensitive information
- [ ] Independent test from the affected client
- [ ] Rollback/recovery verification
- [ ] Evidence index entries linked by the corresponding incident report

**Sanitization:** Do not publish subscription IDs, public IPs, private keys, identity information, tokens, full cloud resource URLs, or unrelated log data. Internal lab IPs visible in existing screenshots are private addresses from this disposable environment.
