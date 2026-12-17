import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.TARGET_BASE_URL || "http://app:8000";
const VUS = Number(__ENV.K6_VUS || 10);
const DURATION = __ENV.K6_DURATION || "15s";

export const options = {
  vus: VUS,
  duration: DURATION,
  thresholds: {
    http_req_failed: ["rate<0.05"],
    http_req_duration: ["p(95)<500", "p(99)<1000"],
  },
};

export default function () {
  const healthRes = http.get(`${BASE_URL}/health`);
  check(healthRes, {
    "health status 200": (r) => r.status === 200,
  });

  const wfRes = http.get(`${BASE_URL}/api/workflow`);
  check(wfRes, {
    "workflow status 200": (r) => r.status === 200,
  });

  sleep(0.1);
}
