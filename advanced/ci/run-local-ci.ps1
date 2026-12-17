$ErrorActionPreference = "Stop"

function Invoke-Checked {
  param([string]$Label, [scriptblock]$Cmd)
  Write-Output "=== $Label ==="
  & $Cmd
  if ($LASTEXITCODE -ne 0) {
    throw "$Label failed with exit code $LASTEXITCODE"
  }
}

Invoke-Checked "1. Python syntax" {
  .\.venv\Scripts\python.exe -m py_compile app\app.py synthetic\probe.py advanced\app\app.py advanced\synthetic\probe.py tests\test_app.py tests\test_probe.py tests\validate_configs.py
}
Invoke-Checked "2. Python unit tests" {
  .\.venv\Scripts\python.exe -m unittest discover -s tests -v
}
Invoke-Checked "3. Static YAML/JSON & security hygiene" {
  .\.venv\Scripts\python.exe tests\validate_configs.py
}
Invoke-Checked "4. Docker Compose config quiet" {
  docker compose config --quiet
  docker compose -f advanced\compose.yaml --env-file .env --profile core --profile logging --profile tracing config --quiet
}
Invoke-Checked "5. Bandit SAST (HIGH severity gate)" {
  .\.venv-sec\Scripts\bandit.exe -r app synthetic advanced\app advanced\synthetic -lll -q
}
Invoke-Checked "6. pip-audit CVEs" {
  .\.venv-sec\Scripts\pip-audit.exe -r app\requirements.txt
  if ($LASTEXITCODE -ne 0) { return }
  .\.venv-sec\Scripts\pip-audit.exe -r advanced\app\requirements.txt
}
Invoke-Checked "7. Gitleaks secret scan" {
  .\tools\gitleaks.exe git . --no-banner --redact
}
Invoke-Checked "8. Hadolint Dockerfiles" {
  .\tools\hadolint.exe app\Dockerfile synthetic\Dockerfile advanced\app\Dockerfile advanced\synthetic\Dockerfile
}
Invoke-Checked "9. Helm lint" {
  .\tools\helm.exe lint advanced\k8s\helm\incident-lab-app
}
Invoke-Checked "10. kube-linter manifests" {
  .\tools\helm.exe template adv-app advanced\k8s\helm\incident-lab-app --namespace incident-lab-helm | Out-File -FilePath advanced\security-reports\ci-helm.yaml -Encoding utf8
  kubectl kustomize advanced\k8s\kustomize\overlays\hardened | Out-File -FilePath advanced\security-reports\ci-kustomize.yaml -Encoding utf8
  try {
    .\tools\kube-linter.exe lint k8s\ advanced\security-reports\ci-helm.yaml advanced\security-reports\ci-kustomize.yaml
  } finally {
    Remove-Item advanced\security-reports\ci-helm.yaml, advanced\security-reports\ci-kustomize.yaml -ErrorAction SilentlyContinue
  }
}

Write-Output "LOCAL CI SUITE PASSED"
