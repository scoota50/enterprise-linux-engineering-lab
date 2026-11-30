# Architecture

The root [README](../README.md#environment-and-architecture) contains a Mermaid diagram of the environment as currently documented.

## Verified environment

| Component | Configuration |
| --- | --- |
| Resource group | `rg-1-masterlinux` |
| Region | East US 2 |
| VNet | `vnet-1-masterlinux`, `10.0.0.0/16` |
| Subnet | `snet-linux`, `10.0.1.0/24` |
| Server | `rhel-01`, `10.0.1.4` |
| Client | `rhel-02`, `10.0.1.5` |
| VM public access | Temporary, source-restricted SSH via `rhel-02` when enabled |

## Evidence to add

- [ ] Redacted Azure resource topology screenshot
- [ ] Diagram showing NSG scope and SSH ProxyJump path
- [ ] Redacted VM size/disk configuration captured from actual resources
- [ ] Post-deployment connectivity results

Avoid screenshots containing subscription IDs, public IPs, access keys, or personal details.
