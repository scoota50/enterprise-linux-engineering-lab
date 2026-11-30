# Architecture and engineering decision record

Documented decisions reflect the lab as actually built and the changes reported during the sessions. This is not an assertion that these choices are universally optimal for production.

## ADR-001 — Focus on one operating-system discipline

**Decision:** Use RHEL 9 as the primary specialization rather than splitting effort among unrelated DevOps tools.

**Reason:** The current learning objective is strong Linux systems engineering judgment: root cause analysis, service internals, security, recovery, and reproducible evidence.

**Tradeoff:** Less immediate focus on CI/CD and cloud-native application delivery.

## ADR-002 — Use Azure for the lab

**Decision:** Run two Azure RHEL VMs instead of relying on local virtualization.

**Reason:** Established comfort with Azure and the ability to create/deallocate systems for short sessions.

**Tradeoff:** Compute, OS licensing, disks, and network resources may incur costs; recovery and root-console workflows differ from local hypervisor access.

## ADR-003 — Separate server and client

**Decision:** Use `rhel-01` (`10.0.1.4`) as the service host and `rhel-02` (`10.0.1.5`) as the independent client.

**Reason:** Tests from the same host cannot prove remote network access. A second VM provides packet-path evidence and application-layer validation from another system.

**Tradeoff:** Additional VM and disk costs and a larger lab surface to manage.

## ADR-004 — Source-restricted SSH jump host

**Decision:** Use a temporary public IP on `rhel-02` and SSH `ProxyJump` to access the private `rhel-01` VM. Keep the private key on the workstation.

**Reason:** The browser-hosted Bastion session repeatedly disconnected, and native SSH offers a stable workflow for the lab.

**Tradeoff:** A public-IP resource and source-restricted NSG rule require cost and exposure management. Public IPs are temporary lab access aids, not an application endpoint.

## ADR-005 — Blind incident injection

**Decision:** Introduce faults without disclosing the affected layer to the engineer. Require independent evidence, remediation, verification, and review.

**Reason:** Knowing the fault in advance removes much of the diagnostic challenge and produces weaker evidence of independent understanding.

**Tradeoff:** A generator cannot guarantee a failure's exact behavior on every host. The injector must have rollback safeguards and its untested scope must be stated.

## ADR-006 — Separate the portfolio from live Terraform state

**Decision:** Publish documentation and source safely; add the true deployed Terraform source only after removing machine-specific state and secrets.

**Reason:** Avoid leaks and avoid creating a second unsynchronized Terraform working directory that might attempt duplicate infrastructure.

**Tradeoff:** The infrastructure folder initially documents the environment rather than providing a deployable reproduction.
