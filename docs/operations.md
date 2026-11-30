# Lab operations runbook

These commands apply to the two-VM Azure lab described in the root README. Run Azure CLI commands from the **local Windows PowerShell terminal**, not from inside an SSH session.

## Start both VMs

```powershell
foreach ($vm in @('rhel-01', 'rhel-02')) {
    az vm start --resource-group rg-1-masterlinux --name $vm
}
```

Verify:

```powershell
az vm list --resource-group rg-1-masterlinux --show-details --query "[].{Name:name,State:powerState}" --output table
```

Once both show `VM running`, connect through the configured SSH aliases:

```powershell
ssh rhel-02
ssh rhel-01
```

These are separate workstation commands; close or use another terminal when switching sessions. The `rhel-01` alias uses the configured `ProxyJump` via `rhel-02`.

## Before starting a blind incident

1. Verify both VMs are running and SSH remains available.
2. Confirm the original Nginx baseline from `rhel-02` when working with V1.
3. If using V2, verify its operational workloads and expected report before injection.
4. Check the selected injector's `status`; do **not** run two injectors simultaneously.
5. Verify there is a known-good recovery option and that you are on the designated lab VM.

The working practice is: objective first, independent command selection, evidence before changes, and client-side verification after recovery.

## Deallocate both VMs after labbing

```powershell
foreach ($vm in @('rhel-01', 'rhel-02')) {
    az vm deallocate --resource-group rg-1-masterlinux --name $vm
}
```

Verify:

```powershell
az vm list --resource-group rg-1-masterlinux --show-details --query "[].{Name:name,State:powerState}" --output table
```

Wait for both to report `VM deallocated` before treating compute shutdown as complete.

**Billing caution:** OS disks and an allocated Standard public IP can still cost money. To remove the public IP after a session, the existing Terraform project includes an `enable_ssh_jump` variable; changing it to `false` and applying a reviewed plan should remove the temporary public IP/SSH rule. That also disables direct SSH until public access is intentionally re-enabled. Do not run Terraform from a copied portfolio folder with an empty state file.

## Incident closure

1. Capture symptoms and record investigation evidence.
2. Restore the affected function; validate it from the correct client or dependent service.
3. Compare the diagnosis with `reveal` **after** working the problem.
4. Run `reset` and check the known-good baseline again.
5. Update the incident report with facts, mistakes, and prevention ideas.
6. Deallocate VMs when finished.

## Safety and escalation

If a fault cannot be rolled back, preserve injector state and backups. Do not keep issuing `start`, manually remove state, or disable SSH to make the problem disappear. Fall back to the Azure console/VM recovery methods rather than taking the only remaining access path offline.
