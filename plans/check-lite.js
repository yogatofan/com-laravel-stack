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
if (!base || !summaryPath || !runKey || !Number.isFinite(duration) || duration <= 0) {
  throw new Error('Required benchmark environment is missing');
}

const operations = Object.keys(targetRates);
const invalid = new Counter(closedOp + '_invalid');
const timely = new Counter(closedOp + '_timely_200');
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
  systemTags: ['scenario'],
  discardResponseBodies: false,
  noConnectionReuse: false,
  noVUConnectionReuse: false,
  maxRedirects: 0,
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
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
  if (!valid) invalid.add(1);
  else if (ms <= 200) timely.add(1);
}

export function ping() { request('ping'); }
export function read() { request('read'); }
export function write() { request('write'); }

export function handleSummary(data) {
  const m = data.metrics;
  const count = m.http_reqs.values.count;
  const errors = m[closedOp + '_invalid']?.values.count || 0;
  if (mode !== 'closed' || count !== m.iterations.values.count || !count) throw Error('Incomplete iterations');
  const counter = n => ({type:'counter',values:{count:n}});
  m[closedOp+'_started']=counter(count);
  m[closedOp+'_completed']=counter(count);
  m[closedOp+'_successful']=counter(count-errors);
  m[closedOp+'_latency_all_ms']=m.http_req_duration;
  if (!errors) m[closedOp+'_latency_success_ms']=m.http_req_duration;
  return {
    [summaryPath]: JSON.stringify({
      schema: 1, mode, phase, duration, targetRates, closedOp, closedVus,
      scenarios: options.scenarios, metrics: data.metrics, state: data.state,
    }, null, 2),
  };
}
