# Enterprise Linux Systems Engineering Lab

**A scenario-driven RHEL 9 engineering portfolio focused on diagnosis, recovery, system behavior, and operational reliability.**

This is an ongoing, self-directed lab—not a completed claim of Linux mastery. The goal is to move beyond successfully running administration commands and demonstrate how I investigate unfamiliar failures, explain the underlying behavior, implement safe corrections, and verify that services and dependent systems actually recover.

The lab uses two Red Hat Enterprise Linux virtual machines in Microsoft Azure. One hosts controlled services and workloads; the other acts as an independent client for testing. An isolated fault injector introduces an unknown failure, which I investigate without receiving the technical cause in advance.

> **Project principle:** A successful command or a green status indicator is not proof of recovery. I close an incident only after the intended functionality has been tested from the appropriate point of view.

## Project at a glance

| Area | Current implementation |
| --- | --- |
| Specialization | Enterprise Linux systems engineering, RHEL 9 |
| Environment | Microsoft Azure, East US 2, two RHEL 9 VMs, private VNet |
| Server under test | `rhel-01` (`10.0.1.4`, Standard_B2s, 64 GiB OS disk) |
| Independent client / SSH jump host | `rhel-02` (`10.0.1.5`, Standard_B1ms, 64 GiB OS disk) |
| Workloads | Nginx, background operations worker, systemd reporting timer, and lab archive (V2 setup completed) |
| Investigation tools used | `systemctl`, `journalctl`, `ss`, `curl`, `firewall-cmd`, `nft`, `ip`, and standard Linux utilities |
| Blind scenarios available in scripts | 27 in V1; up to 36 in V2, subject to environment checks |
| Incidents completed and reviewed | **3** |
| Current status | V2 setup and baseline checks completed; INC-003 resolved and documented; non-web V2 incidents pending |

## Why this project exists

A company relies on infrastructure that must remain secure, observable, recoverable, and understandable. A systems engineer needs more than a collection of configuration recipes. They must be able to:

1. Establish an accurate baseline before making changes.
2. Separate an observed symptom from a plausible root cause.
3. Examine the interaction between the operating system, services, networking, permissions, and security controls.
4. Apply a correction that addresses the cause rather than hiding the symptom.
5. Verify the result from the perspective of the affected client or operational workload.
6. Document the evidence, decisions, risks, and prevention opportunities.

This repository documents that process through practical incidents, rather than treating a successful installation as the end of a project.

## Environment and architecture

```mermaid
flowchart LR
    ENG["Engineering workstation<br/>PowerShell / OpenSSH"]
    subgraph AZ["Azure · East US 2 · rg-1-masterlinux"]
        subgraph VNET["vnet-1-masterlinux · 10.0.0.0/16"]
            subgraph SUB["snet-linux · 10.0.1.0/24"]
                CLIENT["rhel-02 · 10.0.1.5<br/>RHEL 9 · test client / jump host"]
                SERVER["rhel-01 · 10.0.1.4<br/>RHEL 9 · service and operations lab"]
            end
        end
    end
    ENG -->|"Restricted SSH to temporary public IP"| CLIENT
    CLIENT -->|"Private SSH / HTTP / connectivity tests"| SERVER
```

**Traffic design.** Both VMs have private IP addresses. Terraform can attach a temporary Standard public IP to `rhel-02` for native SSH access; an NSG rule permits TCP/22 from the engineer's designated source IPv4 CIDR, and OpenSSH `ProxyJump` provides access to `rhel-01` without exposing a public IP on that VM. The NSG is associated with the shared subnet, so this rule is subnet-scoped rather than NIC-specific. This is a lab access pattern, not a production-ready security architecture. RHEL firewalld provides an additional layer of host-based filtering.

**Outbound networking.** The lab subnet is currently configured with `default_outbound_access_enabled = true` for convenience. This is a temporary lab decision, not the preferred production egress design.

**Cost controls.** Compute resources are deallocated outside lab sessions. Managed disks and any allocated Standard public IP can continue to cost money; deallocation alone is not a zero-cost state. [Operational commands](docs/operations.md) and [design decisions](docs/decisions.md) are documented separately.

## How blind incidents work

The **customer report** describes observable impact without disclosing the failed component or an injected configuration change. The engineer begins with client-side behavior, investigates whichever systems the evidence implicates, and determines the repair. Only after functional verification is the injected condition revealed and compared with the investigation notes.

```mermaid
flowchart LR
    A["Known-good baseline"] --> B["Blind fault injection"]
    B --> C["Customer symptom report"]
    C --> D["Evidence and hypotheses"]
    D --> E["Controlled remediation"]
    E --> F{"Independent recovery test"}
    F -->|"Fails"| D
    F -->|"Passes"| G["Reveal / review / reset"]
    G --> H["Incident documentation"]
```

The injector is an **AI-assisted training utility**, not the accomplishment being claimed. The portfolio evidence is the independent troubleshooting process and validated results. See [fault-injection/README.md](fault-injection/README.md) for important safety and scope limitations.

## Incident register

| Incident | Customer-visible impact | Engineering outcome | Record |
| --- | --- | --- | --- |
| INC-001 | Internal application unavailable | Recovered service activation and verified remote HTTP response | [Incident report](incidents/INC-001.md) |
| INC-002 | Application returned unexpected behavior | Corrected response handling and verified the expected page, not just an HTTP status | [Incident report](incidents/INC-002.md) |
| INC-003 | Internal portal redirected to a retired endpoint | Removed unexpected redirect, verified client response and matching content hashes | [Incident report](incidents/INC-003.md) |
| INC-004 onward | Pending blind scenarios | Not yet completed or documented | [Incident template](incidents/INC-TEMPLATE.md) |

The incident reports contain **post-incident** technical details and therefore intentionally reveal the causes of **completed** exercises. If you are following along with a blind exercise, don't read the completed reports until after attempting it.

## Demonstrated engineering skills

- **Linux service management:** Distinguished *enabled*, *active*, and *runtime-masked* systemd states during INC-001.
- **Network and application validation:** Verified service listeners and HTTP responses from a separate RHEL client, rather than relying only on local checks.
- **Configuration investigation:** Traced unexpected HTTP responses to Nginx redirect directives during INC-002 and INC-003.
- **Change safety:** Learned to preserve a rollback copy and validate Nginx configuration **before** reloading it.
- **Correctness over appearance:** Detected that HTTP `200 OK` with a two-byte body was not the expected homepage, then repaired the configuration.
- **Operational rigor:** Kept observations, hypotheses, changes, and recovery checks separate in the incident writeups.
- **Persistence and content integrity:** Retested a fault after a VM restart and compared server/client HTML SHA-256 hashes during INC-003.

These are exercises completed so far—not a claim of comprehensive production expertise or tested high availability.

## Repository structure

```text
MasterLinux/                      # Local folder; GitHub repository can use a different name
├── main.tf                       # Current Terraform infrastructure
├── .terraform.lock.hcl           # Provider dependency lock file
├── README.md
├── .gitignore
├── architecture/
│   └── README.md
├── docs/
│   ├── decisions.md
│   ├── operations.md
│   └── roadmap.md
├── evidence/
│   ├── README.md
│   ├── baseline-client-connectivity.png
│   └── inc-002-directory-inspection.png
├── fault-injection/
│   ├── README.md
│   ├── se001_blind_lab.py
│   └── rhel_blind_lab_v2.py
├── incidents/
│   ├── INC-001.md
│   ├── INC-002.md
│   ├── INC-003.md
│   └── INC-TEMPLATE.md
```

## Reproducing the lab (overview)

1. Provision an isolated RHEL 9 environment with a server and a reachable test client. The scripts are **bound to the specific hostname and IP addresses** documented above; they are not generic installers.
2. Confirm the operating system, SSH recovery path, firewall zones, Nginx installation, and baseline client connectivity.
3. Review the [script safety notes](fault-injection/README.md) **before** running privileged fault injection. Do not run either script on production or a shared system.
4. Run the V2 script's read-only `selftest`, then `setup` only when the environment satisfies its prerequisites. In this portfolio, V2 `selftest`, workload setup, the reporting timer, the background worker, and an initial client HTTP test were validated on the Azure VMs.
5. Activate one exercise, investigate the reported symptom, prove recovery, reveal the injected fault, and reset the lab before the next exercise.
6. Record evidence and decisions using the [incident template](incidents/INC-TEMPLATE.md).

### Infrastructure as code

The root [`main.tf`](main.tf) contains the Azure infrastructure used for this lab: two RHEL 9 VMs, their NICs, one VNet/subnet, an NSG, and conditional public SSH access for the jump host. The existing Terraform `moved` blocks preserve earlier resource address changes; they do not represent additional VMs.

| Terraform input | Purpose |
| --- | --- |
| `subscription_id` | Selects the Azure subscription (provide locally; never commit its value) |
| `enable_ssh_jump` | Enables or disables the temporary public-IP jump-host configuration |
| `ssh_source_cidr` | Limits temporary inbound SSH to the specified source IPv4 CIDR (typically a `/32`) |

**Reproduction note:** The checked-in configuration is specific to this lab's names, region, IP space, VM sizes, and local SSH public-key path. Adjust inputs and prerequisites before deploying elsewhere. Never publish `.tfvars`, Terraform state, private SSH keys, or actual cloud credentials. Changes to the public-IP toggle must be reviewed in `terraform plan`, and disk/public-IP charges can continue after VM deallocation.

## Security and operating boundaries

- **Isolated training only.** These scripts intentionally interrupt services and modify privileged configuration.
- SSH access, management routing, and public cloud resources must be reviewed separately before a fault is activated.
- Do not publish Terraform state, `.tfvars`, private keys, secrets, tokens, or unredacted operational logs.
- Scripts include fixed lab IPs and a hostname guard; they are not portable or production-hardened.
- A successful `reset` should still be followed by service and client-side checks. Avoid using a faulty lab as the basis for the next incident.
- Do not run overlapping fault injectors. Reset V1 before installing or activating V2.

## Roadmap

The next development step is to validate V2 synthetic workloads and document the first non-web incident. Future modules will extend into dedicated LVM storage, authentication/identity integration, boot recovery, performance investigation, backup and restore testing, and configuration management. Some require additional VMs, disks, and recovery controls and will not be injected into the sole management path. See [roadmap](docs/roadmap.md).

## Attribution and authenticity

The two fault-injection Python scripts were **generated with AI assistance** and adapted for this isolated training environment. They provide randomized problems for the engineer to solve; they are not presented as independently authored Python software. The lab infrastructure configuration, lab execution, investigative decisions, remediation, verification, and incident narratives are the substance of this engineering portfolio. Any screenshots or logs added later must be authentic and clearly labeled; no outcomes are represented as observed unless actually verified.

---

**Project status:** Active learning and engineering practice. Documentation will be updated as new incidents are solved and verified.
