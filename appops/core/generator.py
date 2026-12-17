"""Dynamic configuration generator for Blackbox, Prometheus, Alertmanager, Loki, Tempo, Grafana, and Compose."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import yaml

RUNTIME_DIR_NAME = ".appops"


def _rewrite_localhost_for_container(base_url: str, health_path: str, mode: str) -> str:
    """Translate host localhost URLs to host.docker.internal for containerized probes/scrapes."""
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if mode in ("url", "docker", "instrumented") and host in ("127.0.0.1", "localhost", "::1"):
        port_part = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://host.docker.internal{port_part}{health_path}"
    return f"{base_url.rstrip('/')}{health_path}"


def _scrape_target_for_app(app: dict[str, Any]) -> tuple[str, str]:
    """Return (scheme, host:port) for Prometheus /metrics scraping."""
    parsed = urlparse(app["base_url"])
    host = (parsed.hostname or "").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if host in ("127.0.0.1", "localhost", "::1"):
        host = "host.docker.internal"
    elif app["mode"] == "docker" and app.get("docker", {}).get("service_name"):
        host = app["docker"]["service_name"]
        port = int(app["docker"].get("port", port))
    return parsed.scheme, f"{host}:{port}"


def generate_runtime_artifacts(
    config: dict[str, Any], root_dir: str | Path
) -> Path:
    """Generate all modular observability and Compose artifacts under .appops/."""
    root = Path(root_dir).resolve()
    rt = root / RUNTIME_DIR_NAME
    for sub in (
        "blackbox",
        "prometheus",
        "alertmanager",
        "loki",
        "alloy",
        "tempo",
        "otel",
        "grafana/provisioning/datasources",
        "grafana/provisioning/dashboards",
        "grafana/dashboards",
        "logs",
        "reports",
        "loadtest",
    ):
        (rt / sub).mkdir(parents=True, exist_ok=True)

    apps = config["applications"]
    ports = config["ports"]
    modules = config["modules"]

    # 1. Blackbox Exporter configuration (per-app probe module)
    bb_modules: dict[str, Any] = {
        "http_default": {
            "prober": "http",
            "timeout": "10s",
            "http": {
                "valid_http_versions": ["HTTP/1.0", "HTTP/1.1", "HTTP/2.0"],
                "valid_status_codes": [200],
                "method": "GET",
                "preferred_ip_protocol": "ip4",
                "follow_redirects": True,
            },
        }
    }
    for app in apps:
        http_cfg: dict[str, Any] = {
            "valid_http_versions": ["HTTP/1.0", "HTTP/1.1", "HTTP/2.0"],
            "valid_status_codes": app["expected_status"],
            "method": "GET",
            "preferred_ip_protocol": "ip4",
            "follow_redirects": True,
        }
        if app.get("keyword"):
            http_cfg["fail_if_body_not_matches_regexp"] = [str(app["keyword"])]
        bb_modules[f"http_{app['name']}"] = {
            "prober": "http",
            "timeout": f"{app['timeout_seconds']}s",
            "http": http_cfg,
        }
    (rt / "blackbox/blackbox.yml").write_text(
        yaml.safe_dump({"modules": bb_modules}, sort_keys=False), encoding="utf-8"
    )

    # 2. Prometheus configuration
    scrape_configs: list[dict[str, Any]] = [
        {
            "job_name": "prometheus",
            "static_configs": [{"targets": ["127.0.0.1:9090"]}],
        }
    ]
    for app in apps:
        probe_target = _rewrite_localhost_for_container(
            app["base_url"], app["health_path"], app["mode"]
        )
        scrape_configs.append(
            {
                "job_name": f"blackbox-{app['name']}",
                "scrape_interval": f"{app['interval_seconds']}s",
                "metrics_path": "/probe",
                "params": {"module": [f"http_{app['name']}"]},
                "static_configs": [
                    {
                        "targets": [probe_target],
                        "labels": {
                            "app": app["name"],
                            "app_type": app["type"],
                            "mode": app["mode"],
                            "target_scope": app["target_scope"],
                        },
                    }
                ],
                "relabel_configs": [
                    {"source_labels": ["__address__"], "target_label": "__param_target"},
                    {"source_labels": ["__param_target"], "target_label": "instance"},
                    {"target_label": "__address__", "replacement": "blackbox:9115"},
                ],
            }
        )
        if app.get("metrics_path"):
            scheme, host_port = _scrape_target_for_app(app)
            scrape_configs.append(
                {
                    "job_name": f"metrics-{app['name']}",
                    "scrape_interval": f"{app['interval_seconds']}s",
                    "scheme": scheme,
                    "metrics_path": app["metrics_path"],
                    "static_configs": [
                        {
                            "targets": [host_port],
                            "labels": {
                                "app": app["name"],
                                "app_type": app["type"],
                                "mode": app["mode"],
                            },
                        }
                    ],
                }
            )

    prom_cfg = {
        "global": {"scrape_interval": "5s", "evaluation_interval": "5s"},
        "alerting": {"alertmanagers": [{"static_configs": [{"targets": ["alertmanager:9093"]}]}]},
        "rule_files": ["/etc/prometheus/appops_alerts.yml"],
        "scrape_configs": scrape_configs,
    }
    (rt / "prometheus/prometheus.yml").write_text(
        yaml.safe_dump(prom_cfg, sort_keys=False), encoding="utf-8"
    )

    # 3. Reusable Prometheus Alert & Training SLO Rules
    rules_groups = [
        {
            "name": "appops-availability-and-tls",
            "rules": [
                {
                    "alert": "AppEndpointDown",
                    "expr": 'probe_success{job=~"blackbox-.*"} == 0',
                    "for": "20s",
                    "labels": {"severity": "critical"},
                    "annotations": {
                        "summary": "Application {{ $labels.app }} endpoint probe failed",
                        "description": "Blackbox HTTP probe failed for {{ $labels.instance }}. Check app health, DNS, and logs.",
                    },
                },
                {
                    "alert": "AppHighLatency",
                    "expr": 'probe_duration_seconds{job=~"blackbox-.*"} > 1.5',
                    "for": "30s",
                    "labels": {"severity": "warning"},
                    "annotations": {
                        "summary": "Application {{ $labels.app }} response latency > 1.5s",
                        "description": "Measured probe latency is {{ $value }}s.",
                    },
                },
                {
                    "alert": "AppTLSCertExpiringSoon",
                    "expr": '(probe_ssl_earliest_cert_expiry{job=~"blackbox-.*"} - time()) / 86400 < 14 and probe_ssl_earliest_cert_expiry{job=~"blackbox-.*"} > 0',
                    "for": "5m",
                    "labels": {"severity": "warning"},
                    "annotations": {
                        "summary": "TLS certificate for {{ $labels.app }} expires in < 14 days",
                        "description": "Renew the TLS certificate before expiration.",
                    },
                },
                {
                    "alert": "AppMetricsScrapeDown",
                    "expr": 'up{job=~"metrics-.*"} == 0',
                    "for": "30s",
                    "labels": {"severity": "warning"},
                    "annotations": {
                        "summary": "Prometheus cannot scrape /metrics from {{ $labels.app }}",
                        "description": "Verify the target process and metrics endpoint are reachable.",
                    },
                },
            ],
        },
        {
            "name": "appops-sre-training-slo",
            "rules": [
                {
                    "record": "appops:availability:ratio_rate5m",
                    "expr": 'avg by (app) (avg_over_time(probe_success{job=~"blackbox-.*"}[5m]))',
                },
                {
                    "record": "appops:http_requests:rate5m",
                    "expr": "sum by (app) (rate(http_requests_total[5m]))",
                },
                {
                    "record": "appops:http_errors:rate5m",
                    "expr": 'sum by (app) (rate(http_requests_total{status=~"5.."}[5m])) or (appops:http_requests:rate5m * 0)',
                },
                {
                    "record": "appops:latency:p95_5m",
                    "expr": "histogram_quantile(0.95, sum by (app, le) (rate(http_request_duration_seconds_bucket[5m])))",
                },
                {
                    "alert": "AppTrainingSLOBurnFast",
                    "expr": '((1 - appops:availability:ratio_rate5m) > (14.4 * 0.01))',
                    "for": "30s",
                    "labels": {"severity": "critical", "slo": "training-99pct-7d"},
                    "annotations": {
                        "summary": "Fast availability budget burn (>14.4x) for {{ $labels.app }}",
                        "description": "Illustrative 99% training SLO burn exceeded 14.4x over 5m.",
                    },
                },
            ],
        },
    ]
    (rt / "prometheus/appops_alerts.yml").write_text(
        yaml.safe_dump({"groups": rules_groups}, sort_keys=False), encoding="utf-8"
    )

    # 4. Alertmanager local-only config
    am_cfg = {
        "route": {
            "receiver": "local-only",
            "group_wait": "5s",
            "group_interval": "30s",
            "repeat_interval": "4h",
        },
        "receivers": [{"name": "local-only"}],
    }
    (rt / "alertmanager/alertmanager.yml").write_text(
        yaml.safe_dump(am_cfg, sort_keys=False), encoding="utf-8"
    )

    # 5. Loki, Alloy, Tempo, OTel Collector configs
    loki_cfg = {
        "auth_enabled": False,
        "server": {"http_listen_port": 3100, "grpc_listen_port": 9096},
        "common": {
            "instance_addr": "127.0.0.1",
            "path_prefix": "/tmp/loki",
            "storage": {
                "filesystem": {
                    "chunks_directory": "/tmp/loki/chunks",
                    "rules_directory": "/tmp/loki/rules",
                }
            },
            "replication_factor": 1,
            "ring": {"kvstore": {"store": "inmemory"}},
        },
        "schema_config": {
            "configs": [
                {
                    "from": "2024-04-01",
                    "store": "tsdb",
                    "object_store": "filesystem",
                    "schema": "v13",
                    "index": {"prefix": "index_", "period": "24h"},
                }
            ]
        },
        "limits_config": {"allow_structured_metadata": True, "retention_period": "24h"},
    }
    (rt / "loki/loki-config.yaml").write_text(
        yaml.safe_dump(loki_cfg, sort_keys=False), encoding="utf-8"
    )

    alloy_cfg = """local.file_match "appops_logs" {
  path_targets = [{"__path__" = "/var/log/appops/*.jsonl", "job" = "appops-local"}]
  sync_period  = "5s"
}

loki.source.file "appops_files" {
  targets    = local.file_match.appops_logs.targets
  forward_to = [loki.process.parse_json.receiver]
}

loki.process "parse_json" {
  stage.json {
    expressions = {
      level   = "level",
      service = "service",
    }
  }
  stage.template {
    source   = "resolved_service"
    template = "{{ if .service }}{{ .service }}{{ else }}appops{{ end }}"
  }
  stage.template {
    source   = "resolved_level"
    template = "{{ if .level }}{{ ToUpper .level }}{{ else }}INFO{{ end }}"
  }
  stage.labels {
    values = {
      service = "resolved_service",
      level   = "resolved_level",
    }
  }
  forward_to = [loki.write.local_loki.receiver]
}

loki.write "local_loki" {
  endpoint {
    url = "http://loki:3100/loki/api/v1/push"
  }
}
"""
    (rt / "alloy/config.alloy").write_text(alloy_cfg, encoding="utf-8")

    tempo_cfg = {
        "stream_over_http_enabled": True,
        "server": {"http_listen_port": 3200, "grpc_listen_port": 9095},
        "distributor": {
            "receivers": {
                "otlp": {
                    "protocols": {
                        "grpc": {"endpoint": "0.0.0.0:4317"},
                        "http": {"endpoint": "0.0.0.0:4318"},
                    }
                }
            }
        },
        "storage": {
            "trace": {
                "backend": "local",
                "wal": {"path": "/var/tempo/wal"},
                "local": {"path": "/var/tempo/blocks"},
            }
        },
    }
    (rt / "tempo/tempo-config.yaml").write_text(
        yaml.safe_dump(tempo_cfg, sort_keys=False), encoding="utf-8"
    )

    otel_cfg = {
        "receivers": {
            "otlp": {
                "protocols": {
                    "grpc": {"endpoint": "0.0.0.0:4317"},
                    "http": {"endpoint": "0.0.0.0:4318"},
                }
            }
        },
        "processors": {"batch": {"timeout": "1s", "send_batch_size": 256}},
        "exporters": {"otlp/tempo": {"endpoint": "tempo:4317", "tls": {"insecure": True}}},
        "service": {
            "pipelines": {
                "traces": {
                    "receivers": ["otlp"],
                    "processors": ["batch"],
                    "exporters": ["otlp/tempo"],
                }
            }
        },
    }
    (rt / "otel/otel-collector-config.yaml").write_text(
        yaml.safe_dump(otel_cfg, sort_keys=False), encoding="utf-8"
    )

    # 6. Grafana provisioning & reusable templated dashboard
    datasources = {
        "apiVersion": 1,
        "datasources": [
            {
                "name": "Prometheus",
                "uid": "prometheus",
                "type": "prometheus",
                "access": "proxy",
                "url": "http://prometheus:9090",
                "isDefault": True,
            },
            {
                "name": "Loki",
                "uid": "loki",
                "type": "loki",
                "access": "proxy",
                "url": "http://loki:3100",
                "jsonData": {
                    "derivedFields": [
                        {
                            "datasourceUid": "tempo",
                            "matcherRegex": '"trace_id":\\s*"([0-9a-f]{32})"',
                            "name": "TraceID",
                            "url": "$${__value.raw}",
                        }
                    ]
                },
            },
            {
                "name": "Tempo",
                "uid": "tempo",
                "type": "tempo",
                "access": "proxy",
                "url": "http://tempo:3200",
                "jsonData": {
                    "tracesToLogsV2": {
                        "datasourceUid": "loki",
                        "spanStartTimeShift": "-5m",
                        "spanEndTimeShift": "5m",
                        "filterByTraceID": True,
                        "customQuery": True,
                        "query": '{job="appops-local"} | json | trace_id="$${__trace.traceId}"',
                    }
                },
            },
        ],
    }
    (rt / "grafana/provisioning/datasources/datasource.yml").write_text(
        yaml.safe_dump(datasources, sort_keys=False), encoding="utf-8"
    )

    dash_provider = {
        "apiVersion": 1,
        "providers": [
            {
                "name": "AppOpsLocal",
                "orgId": 1,
                "folder": "AppOps Local",
                "type": "file",
                "options": {"path": "/var/lib/grafana/dashboards"},
            }
        ],
    }
    (rt / "grafana/provisioning/dashboards/provider.yml").write_text(
        yaml.safe_dump(dash_provider, sort_keys=False), encoding="utf-8"
    )

    dashboard = {
        "title": f"AppOps Local — {config['project']}",
        "uid": "appops-overview",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "5s",
        "time": {"from": "now-15m", "to": "now"},
        "templating": {
            "list": [
                {
                    "name": "app",
                    "type": "query",
                    "datasource": {"type": "prometheus", "uid": "prometheus"},
                    "query": "label_values(probe_success, app)",
                    "includeAll": True,
                    "multi": True,
                    "refresh": 1,
                }
            ]
        },
        "panels": [
            {
                "id": 1,
                "title": "Endpoint Availability (probe_success)",
                "type": "timeseries",
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 0},
                "targets": [
                    {
                        "expr": 'probe_success{app=~"$app"}',
                        "legendFormat": "{{app}} ({{instance}})",
                        "refId": "A",
                    }
                ],
                "datasource": {"type": "prometheus", "uid": "prometheus"},
            },
            {
                "id": 2,
                "title": "Probe Response Latency (s)",
                "type": "timeseries",
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 0},
                "targets": [
                    {
                        "expr": 'probe_duration_seconds{app=~"$app"}',
                        "legendFormat": "{{app}}",
                        "refId": "A",
                    }
                ],
                "datasource": {"type": "prometheus", "uid": "prometheus"},
            },
            {
                "id": 3,
                "title": "HTTP Status Code Observed",
                "type": "timeseries",
                "gridPos": {"h": 8, "w": 8, "x": 0, "y": 8},
                "targets": [
                    {
                        "expr": 'probe_http_status_code{app=~"$app"}',
                        "legendFormat": "{{app}}",
                        "refId": "A",
                    }
                ],
                "datasource": {"type": "prometheus", "uid": "prometheus"},
            },
            {
                "id": 4,
                "title": "TLS Certificate Days Remaining",
                "type": "stat",
                "gridPos": {"h": 8, "w": 8, "x": 8, "y": 8},
                "targets": [
                    {
                        "expr": '(probe_ssl_earliest_cert_expiry{app=~"$app"} - time()) / 86400',
                        "legendFormat": "{{app}}",
                        "refId": "A",
                    }
                ],
                "datasource": {"type": "prometheus", "uid": "prometheus"},
            },
            {
                "id": 5,
                "title": "Application Scrape Health (up)",
                "type": "timeseries",
                "gridPos": {"h": 8, "w": 8, "x": 16, "y": 8},
                "targets": [
                    {
                        "expr": 'up{job=~"metrics-.*", app=~"$app"}',
                        "legendFormat": "{{app}}",
                        "refId": "A",
                    }
                ],
                "datasource": {"type": "prometheus", "uid": "prometheus"},
            },
            {
                "id": 6,
                "title": "Centralized Error Logs (Loki)",
                "type": "logs",
                "gridPos": {"h": 8, "w": 24, "x": 0, "y": 16},
                "targets": [
                    {"expr": '{job="appops-local"} | json', "refId": "A"}
                ],
                "datasource": {"type": "loki", "uid": "loki"},
            },
        ],
    }
    (rt / "grafana/dashboards/appops-overview.json").write_text(
        json.dumps(dashboard, indent=2), encoding="utf-8"
    )

    # 7. Modular Docker Compose stack with profiles
    networks_block: dict[str, Any] = {"appops-net": {"name": "appops-net", "driver": "bridge"}}
    app_networks = ["appops-net"]
    for app in apps:
        ext_net = (app.get("docker") or {}).get("external_network")
        if ext_net and ext_net != "appops-net" and ext_net not in networks_block:
            networks_block[ext_net] = {"external": True}
            app_networks.append(ext_net)

    compose_doc: dict[str, Any] = {
        "name": "appops-local",
        "networks": networks_block,
        "services": {
            "blackbox": {
                "image": "prom/blackbox-exporter:v0.30.0",
                "profiles": ["basic", "metrics", "logs", "tracing"],
                "user": "65534:65534",
                "command": ["--config.file=/etc/blackbox_exporter/config.yml"],
                "volumes": ["./blackbox/blackbox.yml:/etc/blackbox_exporter/config.yml:ro"],
                "ports": [f"127.0.0.1:{ports['blackbox']}:9115"],
                "extra_hosts": ["host.docker.internal:host-gateway"],
                "networks": app_networks,
                "read_only": True,
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.25",
                "mem_limit": "96m",
                "healthcheck": {
                    "test": ["CMD", "wget", "-qO-", "http://127.0.0.1:9115/-/healthy"],
                    "interval": "10s",
                    "timeout": "3s",
                    "retries": 3,
                },
            },
            "alertmanager": {
                "image": "prom/alertmanager:v0.27.0",
                "profiles": ["basic", "metrics", "logs", "tracing"],
                "command": [
                    "--config.file=/etc/alertmanager/alertmanager.yml",
                    "--storage.path=/alertmanager",
                ],
                "volumes": ["./alertmanager/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro"],
                "ports": [f"127.0.0.1:{ports['alertmanager']}:9093"],
                "networks": ["appops-net"],
                "read_only": True,
                "tmpfs": ["/alertmanager:rw,noexec,nosuid,size=32m,uid=65534,gid=65534"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.25",
                "mem_limit": "96m",
                "healthcheck": {
                    "test": ["CMD", "wget", "-qO-", "http://127.0.0.1:9093/-/healthy"],
                    "interval": "10s",
                    "timeout": "3s",
                    "retries": 3,
                },
            },
            "prometheus": {
                "image": "prom/prometheus:v2.54.1",
                "profiles": ["basic", "metrics", "logs", "tracing"],
                "command": [
                    "--config.file=/etc/prometheus/prometheus.yml",
                    "--storage.tsdb.path=/prometheus",
                    "--storage.tsdb.retention.time=7d",
                    "--web.console.libraries=/usr/share/prometheus/console_libraries",
                    "--web.console.templates=/usr/share/prometheus/consoles",
                ],
                "volumes": ["./prometheus:/etc/prometheus:ro"],
                "ports": [f"127.0.0.1:{ports['prometheus']}:9090"],
                "depends_on": {
                    "blackbox": {"condition": "service_healthy"},
                    "alertmanager": {"condition": "service_healthy"},
                },
                "extra_hosts": ["host.docker.internal:host-gateway"],
                "networks": app_networks,
                "read_only": True,
                "tmpfs": ["/prometheus:rw,noexec,nosuid,size=128m,uid=65534,gid=65534"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.50",
                "mem_limit": "256m",
                "healthcheck": {
                    "test": ["CMD", "wget", "-qO-", "http://127.0.0.1:9090/-/healthy"],
                    "interval": "10s",
                    "timeout": "3s",
                    "retries": 3,
                },
            },
            "grafana": {
                "image": "grafana/grafana:11.2.0",
                "profiles": ["basic", "metrics", "logs", "tracing"],
                "environment": {
                    "GF_SECURITY_ADMIN_USER": "admin",
                    "GF_SECURITY_ADMIN_PASSWORD": "${GF_SECURITY_ADMIN_PASSWORD:?Set GF_SECURITY_ADMIN_PASSWORD in .env}",
                    "GF_USERS_ALLOW_SIGN_UP": "false",
                },
                "volumes": [
                    "./grafana/provisioning:/etc/grafana/provisioning:ro",
                    "./grafana/dashboards:/var/lib/grafana/dashboards:ro",
                ],
                "ports": [f"127.0.0.1:{ports['grafana']}:3000"],
                "depends_on": {"prometheus": {"condition": "service_healthy"}},
                "networks": ["appops-net"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.50",
                "mem_limit": "256m",
                "healthcheck": {
                    "test": ["CMD", "wget", "-qO-", "http://127.0.0.1:3000/api/health"],
                    "interval": "10s",
                    "timeout": "3s",
                    "retries": 3,
                },
            },
            "loki": {
                "image": "grafana/loki:3.7.11",
                "profiles": ["logs"],
                "command": ["-config.file=/etc/loki/loki-config.yaml"],
                "volumes": ["./loki/loki-config.yaml:/etc/loki/loki-config.yaml:ro"],
                "ports": [f"127.0.0.1:{ports['loki']}:3100"],
                "networks": ["appops-net"],
                "read_only": True,
                "tmpfs": ["/tmp/loki:rw,noexec,nosuid,size=128m,uid=10001,gid=10001"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.50",
                "mem_limit": "256m",
            },
            "alloy": {
                "image": "grafana/alloy:v1.23.0",
                "profiles": ["logs"],
                "user": "65534:65534",
                "command": [
                    "run",
                    "/etc/alloy/config.alloy",
                    "--storage.path=/var/lib/alloy/data",
                    "--server.http.listen-addr=0.0.0.0:12345",
                ],
                "volumes": [
                    "./alloy/config.alloy:/etc/alloy/config.alloy:ro",
                    "./logs:/var/log/appops:ro",
                ],
                "ports": [f"127.0.0.1:{ports['alloy']}:12345"],
                "depends_on": {"loki": {"condition": "service_started"}},
                "networks": ["appops-net"],
                "read_only": True,
                "tmpfs": ["/var/lib/alloy:rw,noexec,nosuid,size=32m,uid=65534,gid=65534"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.25",
                "mem_limit": "192m",
            },
            "tempo": {
                "image": "grafana/tempo:3.1.2",
                "profiles": ["tracing"],
                "command": ["-config.file=/etc/tempo/tempo-config.yaml"],
                "volumes": ["./tempo/tempo-config.yaml:/etc/tempo/tempo-config.yaml:ro"],
                "ports": [f"127.0.0.1:{ports['tempo']}:3200"],
                "networks": ["appops-net"],
                "read_only": True,
                "tmpfs": ["/var/tempo:rw,noexec,nosuid,size=128m,uid=10001,gid=10001"],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.50",
                "mem_limit": "256m",
            },
            "otel-collector": {
                "image": "otel/opentelemetry-collector:0.167.0",
                "profiles": ["tracing"],
                "command": ["--config=/etc/otelcol/config.yaml"],
                "volumes": ["./otel/otel-collector-config.yaml:/etc/otelcol/config.yaml:ro"],
                "ports": [f"127.0.0.1:{ports['otel_http']}:4318"],
                "depends_on": {"tempo": {"condition": "service_started"}},
                "networks": ["appops-net"],
                "read_only": True,
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.25",
                "mem_limit": "192m",
            },
            "k6": {
                "image": "grafana/k6:2.4.0",
                "profiles": ["testing"],
                "command": ["run", "/scripts/k6_run.js"],
                "environment": {
                    "K6_VUS": "${K6_VUS:-5}",
                    "K6_DURATION": "${K6_DURATION:-10s}",
                },
                "volumes": ["./loadtest:/scripts:ro"],
                "extra_hosts": ["host.docker.internal:host-gateway"],
                "networks": app_networks,
                "read_only": True,
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "cpus": "0.50",
                "mem_limit": "256m",
            },
        },
    }

    # Include any explicit read-only application log paths mounted into Alloy
    for app in apps:
        for idx, log_path in enumerate((app.get("docker") or {}).get("log_paths", [])):
            p_obj = Path(log_path)
            if p_obj.exists():
                compose_doc["services"]["alloy"]["volumes"].append(
                    f"{p_obj.resolve()}:/var/log/appops/{app['name']}-{idx}.jsonl:ro"
                )

    (rt / "compose.yaml").write_text(
        yaml.safe_dump(compose_doc, sort_keys=False), encoding="utf-8"
    )
    return rt
