# Advanced Disaster Recovery Guide (Velero + MinIO PVC Backup & Restore)

## 1. Key Discovery: `hostPath` vs. `local` PersistentVolumes in `kind`

- `kind`'s default `standard` StorageClass (`rancher.io/local-path`) provisions PVs as `hostPath`. Velero's File System Backup (`PodVolumeBackup` / Kopia) **skips `hostPath` volumes by design** (`pkg/podvolume/backupper.go:350`).
- Additionally, `velero.exe` (compiled for Windows) generated `DaemonSet/node-agent` with Windows backslashes (`\var\lib\kubelet\pods`), requiring a JSON patch to POSIX `/var/lib/kubelet/pods` and `/var/lib/kubelet/plugins`.
- Using a Kubernetes **`local`** PersistentVolume (`spec.local.path` + `nodeAffinity` + `local-dr-storage` StorageClass) enabled genuine Kopia `PodVolumeBackup` and `PodVolumeRestore` via MinIO.

## 2. Measured DR Metrics ([04-advanced-velero-dr.txt](../advanced/evidence/04-advanced-velero-dr.txt))

- **Schedule & Retention:** `adv-dr-schedule` configured at `@every 1h` with `--ttl 24h0m0s`.
- **Backup (`adv-dr-backup-04`):** `Completed`, `BACKUP_DURATION_SECONDS = 5.59s`; `PodVolumeBackup` (`kopia`) `32/32 bytes`.
- **Disaster Simulation:** Deleted `adv-dr-demo` namespace, deleted `dr-local-pv`, wiped `/var/local-dr-pv-src` completely, and provisioned a brand-new empty directory `/var/local-dr-pv-dst`.
- **Restore (`adv-dr-restore-04`):** `Completed`, `RESTORE_DURATION_SECONDS = 6.26s`, **`MEASURED_RTO_SECONDS = 54.34s`** (disaster delete -> running pod with restored volume). `PodVolumeRestore` (`kopia`) `32/32 bytes`.
- **Configured RPO:** **`1 hour`** (`@every 1h` schedule; `0s` data loss in this drill due to manual pre-disaster backup).
- **Data Integrity:** `PRE_BACKUP_SHA256 == POST_RESTORE_SHA256` (`95d83056322f666b1a5a53c1be224ce378da3b2cfd27446c37d5f8a9c1b1c9c2`), content `fictional-dr-payload-record-001`.

## 3. Limitations vs. Production Off-Site DR

- **Single failure domain:** MinIO runs inside the same local `kind` cluster using ephemeral `emptyDir` storage; node/cluster loss destroys MinIO itself.
- **No encryption at rest/off-site replication:** Production DR requires immutable off-site S3/Blob storage (separate region/account), KMS encryption, RBAC, and scheduled automated restore drills.
