# Local Kubernetes Integration (`kind`)

AppOps Local can monitor NodePort / `kubectl port-forward` endpoints on `127.0.0.1` (`--scope local`) or cluster workloads forwarding OTLP traces to `http://host.docker.internal:4318`.

See `k8s/` for the core Kubernetes deployment manifests and `advanced/k8s/` for the Helm chart, Kustomize overlays, Calico NetworkPolicies, and Velero/MinIO disaster recovery setup.
