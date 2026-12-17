# Kubernetes Platform & Network Security Guide

## 1. Two Isolated Clusters

- **`kind-incident-lab`:** Preserved core Phase 9/10 cluster.
- **`kind-incident-lab-advanced`:** Dedicated cluster created with [kind-config.yaml](../advanced/k8s/kind-config.yaml) (`disableDefaultCNI: true`, `podSubnet: 192.168.0.0/16`) and **Calico `v3.33.1`**.

## 2. Why Calico CNI Was Required for NetworkPolicy

Default `kindnet` in `kind` accepts `NetworkPolicy` YAML objects into etcd **without enforcing packet drops**. Replacing default CNI with **Calico `v3.33.1`** enables real kernel/eBPF/iptables `NetworkPolicy` enforcement.

### Verified Permitted vs. Denied Enforcement ([03-k8s-calico-helm-kustomize.txt](../advanced/evidence/03-k8s-calico-helm-kustomize.txt))

- **Permitted pod (`access=allowed-client`, `192.168.48.76`):** `GET http://adv-app:8000/health` returned **`ALLOW_HTTP=200 {"status":"ok"}`**.
- **Denied pod (`access=denied-client`, `192.168.48.77`):** `GET http://adv-app:8000/health` failed with **`URLError: <urlopen error timed out>`**.

## 3. Hardening Implemented Across Helm & Kustomize

- **Least-privilege identity:** Dedicated `ServiceAccount` (`automountServiceAccountToken: false`), namespace-scoped `Role` (`get` on named ConfigMap only), `RoleBinding`.
- **Pod Security:** `runAsNonRoot: true`, `runAsUser: 65534`, `fsGroup: 65534`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`.
- **Availability & Governance:** `ResourceQuota`, `LimitRange`, `PodDisruptionBudget` (`minAvailable: 1`), `RollingUpdate` (`maxUnavailable: 0`), `startupProbe`, `readinessProbe` (`/health`), `livenessProbe` (`/metrics`), `PersistentVolumeClaim` (`64Mi`), and `HorizontalPodAutoscaler` *(note: HPA shows `cpu: <unknown>/80%` because `metrics-server` is not installed by default in `kind`)*.

## 4. Kubernetes Networking Troubleshooting Checklist

1. Check active context first: `kubectl config current-context`.
2. Verify Service endpoints exist (`kubectl -n <ns> get endpoints <svc>`); `0/1 Ready` readiness failures drop endpoints without restarting pods (`RESTARTS=0`).
3. Verify `coredns` and `calico-node` pods in `kube-system` are `Running`.
4. Test ingress/egress with short-lived labeled pods (`access=allowed-client` vs `access=denied-client`) to isolate DNS vs `NetworkPolicy` vs application failure.
