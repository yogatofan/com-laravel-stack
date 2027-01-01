import http from 'k6/http';
import exec from 'k6/execution';
import { Counter, Gauge, Trend } from 'k6/metrics';

const base = __ENV.BASE_URL;
const mode = __ENV.MODE;
const duration = Number(__ENV.DURATION_SECONDS);
const timeout = Number(__ENV.TIMEOUT_SECONDS);
const totalVus = Number(__ENV.MAX_VUS_TOTAL);
const vuBudgetSeconds = Number(__ENV.VU_BUDGET_SECONDS);
const minVus = Number(__ENV.MIN_VUS_PER_ENDPOINT);
const targetRates = {
  ping: Number(__ENV.PING_RPS || 0),
  read: Number(__ENV.READ_RPS || 0),
  write: Number(__ENV.WRITE_RPS || 0),
};
const closedOp = __ENV.CLOSED_OP;
const closedVus = Number(__ENV.CLOSED_VUS || 0);
const phase = __ENV.PHASE;
const runKey = __ENV.RUN_KEY;
const summaryPath = __ENV.SUMMARY_PATH;
const latencyThresholds = [100, 200, 500];

if (!base || !summaryPath || !runKey || !Number.isFinite(duration) || duration <= 0) {
  throw new Error('Required benchmark environment is missing');
}

const operations = Object.keys(targetRates);
const metrics = Object.fromEntries(operations.map(op => [op, {
  started: new Counter(op + '_started'),
  completed: new Counter(op + '_completed'),
  successful: new Counter(op + '_successful'),
  invalid: new Counter(op + '_invalid'),
  allLatency: new Trend(op + '_latency_all_ms', true),
  successLatency: new Trend(op + '_latency_success_ms', true),
  timely: Object.fromEntries(latencyThresholds.map(ms => [ms, new Counter(op + '_timely_' + ms)])),
}]));
const startTime = new Gauge('measurement_start_epoch_ms');
let recordedStart = false;

function scenarios() {
  if (mode === 'closed') {
    if (!operations.includes(closedOp) || closedVus < 1) throw new Error('Invalid closed workload');
    return { [closedOp]: { executor: 'constant-vus', vus: closedVus, duration: duration + 's',
      exec: closedOp, gracefulStop: (timeout + 1) + 's' } };
  }
  if (mode !== 'open') throw new Error('MODE must be closed or open');
  const active = operations.filter(op => targetRates[op] > 0);
  const total = active.reduce((sum, op) => sum + targetRates[op], 0);
  if (!total || totalVus < active.length * minVus) throw new Error('Invalid open workload VU budget');
  const remaining = totalVus - active.length * minVus;
  return Object.fromEntries(active.map(op => {
    const rate = targetRates[op];
    const cap = minVus + Math.floor(remaining * rate / total);
    const allocated = Math.min(cap, Math.max(minVus, Math.ceil(rate * vuBudgetSeconds)));
    return [op, {
      executor: 'constant-arrival-rate', rate, timeUnit: '1s', duration: duration + 's',
      preAllocatedVUs: allocated, maxVUs: allocated, exec: op, gracefulStop: (timeout + 1) + 's',
    }];
  }));
}

const selectedScenarios = scenarios();

export const options = {
  scenarios: selectedScenarios,
  thresholds: Object.fromEntries(Object.keys(selectedScenarios).map(op => [
    "dropped_iterations{scenario:" + op + "}", ["count>=0"],
  ])),
  discardResponseBodies: false,
  noConnectionReuse: false,
  noVUConnectionReuse: false,
  maxRedirects: 0,
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  systemTags: ['status', 'method', 'name', 'scenario', 'error_code', 'expected_response'],
};

const params = {
  headers: { 'Accept': 'application/json', 'Content-Type': 'application/json', 'Accept-Encoding': 'identity' },
  timeout: timeout + 's',
};

function validResponse(op, response) {
  try {
    if (op === 'ping') return response.status === 200 && response.json().status === 'ok';
    if (op === 'write') return response.status === 201 && Number.isSafeInteger(response.json().id);
    if (response.status !== 200) return false;
    const users = response.json();
    return Array.isArray(users) && users.length === 20 &&
      Number.isSafeInteger(users[0].id) && typeof users[0].name === 'string' &&
      typeof users[0].email === 'string' && typeof users[0].created_at === 'string';
  } catch (_) {
    return false;
  }
}

function request(op) {
  if (!recordedStart) {
    startTime.add(exec.scenario.startTime);
    recordedStart = true;
  }
  const m = metrics[op];
  m.started.add(1);
  let response;
  if (op === 'write') {
    const ordinal = String(exec.scenario.iterationInTest).padStart(12, '0');
    const stamp = runKey + '-' + phase + '-' + ordinal;
    response = http.post(base + '/api/users', JSON.stringify({
      name: 'Benchmark User ' + ordinal,
      email: stamp + '@benchmark.test',
    }), params);
  } else {
    response = http.get(base + (op === 'ping' ? '/api/ping' : '/api/users'), params);
  }

  const valid = validResponse(op, response);
  const ms = response.timings.duration;
  m.completed.add(1);
  m.successful.add(valid ? 1 : 0);
  m.invalid.add(valid ? 0 : 1);
  m.allLatency.add(ms);
  if (valid) m.successLatency.add(ms);
  for (const threshold of latencyThresholds) {
    m.timely[threshold].add(valid && ms <= threshold ? 1 : 0);
  }
}

export function ping() { request('ping'); }
export function read() { request('read'); }
export function write() { request('write'); }

export function handleSummary(data) {
  return {
    [summaryPath]: JSON.stringify({
      schema: 1, mode, phase, duration, targetRates, closedOp, closedVus,
      scenarios: options.scenarios, metrics: data.metrics, state: data.state,
    }, null, 2),
  };
}
