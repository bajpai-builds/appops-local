# Java / Spring Boot Integration

Download the official `opentelemetry-javaagent.jar` from OpenTelemetry releases (Apache-2.0) and start your JAR:

```bash
java -javaagent:opentelemetry-javaagent.jar \
  -Dotel.service.name=my-java-app \
  -Dotel.exporter.otlp.endpoint=http://127.0.0.1:4318 \
  -Dotel.exporter.otlp.protocol=http/protobuf \
  -jar target/app.jar
```

For Spring Boot Actuator metrics, enable `/actuator/prometheus` via `micrometer-registry-prometheus` and pass `--metrics-path /actuator/prometheus` to `appops add`.
