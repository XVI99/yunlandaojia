// Exercise the real TypeScript request wrapper with Axios adapters; no servers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { test } = require('node:test');

const frontend = path.resolve(__dirname, '../jzo2o-front/jzo2o-yunying');
const frontendRequire = createRequire(path.join(frontend, 'package.json'));
const ts = frontendRequire('typescript');
const axios = frontendRequire('axios');
const store = { requestList: [], addRequestList() {}, addRequestListRes() {} };
const loaded = new Map();

function loadSource(relative) {
  const filename = path.join(frontend, relative);
  if (loaded.has(filename)) return loaded.get(filename);
  const code = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true
    }
  }).outputText;
  const module = { exports: {} };
  const localRequire = (name) => {
    if (name === '@/store') return { useSettingStore: () => store };
    if (name === '@/utils/index') return { uuid: () => 'test', getUrlParams: () => ({}) };
    if (name.startsWith('.')) {
      return loadSource(path.relative(frontend, path.resolve(path.dirname(filename), name + '.ts')));
    }
    return frontendRequire(name);
  };
  new Function('require', 'module', 'exports', 'window', code)(
    localRequire, module, module.exports, { location: { origin: 'http://localhost:3000' } }
  );
  loaded.set(filename, module.exports);
  return module.exports;
}

const { AxiosCanceler, getPendingUrl } = loadSource('src/utils/request/AxiosCancel.ts');
const { VAxios } = loadSource('src/utils/request/Axios.ts');
const { isExpiredSessionResponse } = loadSource('src/utils/request/session.ts');
const config = (params = {}, data) => ({ method: 'get', url: '/region/page', params, data });

test('the gateway expired-token response is recognized even with HTTP 200', () => {
  assert.equal(isExpiredSessionResponse({ code: 403, msg: '登录过期或访问被拒绝' }), true);
  for (const code of [600, 601, 602]) {
    assert.equal(isExpiredSessionResponse({ code }), true);
  }
});

test('ordinary permission and business failures do not invalidate a login', () => {
  for (const body of [undefined, { code: 200 }, { code: 403, msg: '无访问权限' },
    { code: 603, msg: '无访问权限' }, { code: 500, msg: '数据库连接失败' }]) {
    assert.equal(isExpiredSessionResponse(body), false);
  }
});

test('different region/page parameters do not cancel each other', () => {
  const canceler = new AxiosCanceler();
  const first = config({ regionId: 1, pageNo: 1 });
  const second = config({ regionId: 2, pageNo: 1 });
  const third = config({ regionId: 1, pageNo: 2 });
  [first, second, third].forEach((item) => canceler.addPending(item));
  [first, second, third].forEach((item) => assert.equal(item.cancelToken.reason, undefined));
  canceler.removeAllPending();
});

test('equivalent parameters ignore key order and cache-busting timestamps', () => {
  assert.equal(
    getPendingUrl(config({ pageNo: 1, regionId: 2, _t: 100 })),
    getPendingUrl(config({ _t: 200, regionId: 2, pageNo: 1 }))
  );
  assert.notEqual(getPendingUrl(config({}, { price: 10 })), getPendingUrl(config({}, { price: 20 })));
});

test('late completion of a canceled request does not unregister its replacement', () => {
  const canceler = new AxiosCanceler();
  const old = config({ pageNo: 1 });
  const current = config({ pageNo: 1 });
  canceler.addPending(old);
  canceler.addPending(current);
  assert.ok(axios.isCancel(old.cancelToken.reason));
  canceler.removePending(old);
  canceler.removeAllPending();
  assert.ok(axios.isCancel(current.cancelToken.reason));
});

test('completion unregisters without canceling, even after Axios serializes the body', () => {
  const canceler = new AxiosCanceler();
  const request = config({}, { price: 10 });
  canceler.addPending(request);
  request.data = JSON.stringify(request.data);
  canceler.removePending(request);
  canceler.removeAllPending();
  assert.equal(request.cancelToken.reason, undefined);
});

function harness(ignoreRepeatRequest) {
  const requests = [];
  let errors = 0;
  const client = new VAxios({
    requestOptions: { ignoreRepeatRequest },
    transform: {
      responseInterceptorsCatch(error) { errors++; return Promise.reject(error); }
    },
    adapter: (request) => new Promise((resolve, reject) => {
      request.cancelToken?.promise.then(reject);
      requests.push({
        config: request,
        resolve: () => resolve({ config: request, status: 200, statusText: 'OK', headers: {}, data: {} }),
        reject
      });
    })
  });
  return { client, requests, get errors() { return errors; } };
}

async function waitForRequests(harness, count) {
  for (let step = 0; step < 100; step++) {
    if (harness.requests.length >= count) return;
    await new Promise(setImmediate);
  }
  assert.fail(`Expected ${count} adapter calls, received ${harness.requests.length}`);
}

test('ignoreRepeatRequest=true allows two simultaneous identical requests', async () => {
  const h = harness(true);
  const first = h.client.get({ url: '/region/page' });
  const second = h.client.get({ url: '/region/page' });
  await waitForRequests(h, 2);
  assert.equal(h.requests[0].config.cancelToken, undefined);
  h.requests.forEach((request) => request.resolve());
  await Promise.all([first, second]);
});

test('explicit duplicate cancellation never reaches the retry/error hook', async () => {
  const h = harness(true);
  const options = { ignoreRepeatRequest: false };
  const first = h.client.get({ url: '/region/page' }, options).catch((error) => error);
  await waitForRequests(h, 1);
  const second = h.client.get({ url: '/region/page' }, options);
  await waitForRequests(h, 2);
  const error = await first;
  assert.ok(axios.isCancel(error));
  assert.equal(h.errors, 0);
  h.requests[1].resolve();
  await second;
});

test('a completed request is not canceled when the same query is sent again', async () => {
  const h = harness(false);
  const first = h.client.get({ url: '/region/page' });
  await waitForRequests(h, 1);
  h.requests[0].resolve();
  await first;
  const second = h.client.get({ url: '/region/page' });
  await waitForRequests(h, 2);
  assert.equal(h.requests[0].config.cancelToken.reason, undefined);
  h.requests[1].resolve();
  await second;
});

test('a genuine adapter failure reaches the error hook and releases pending state', async () => {
  const h = harness(false);
  const first = h.client.get({ url: '/region/page' }).catch((error) => error);
  await waitForRequests(h, 1);
  h.requests[0].reject(new axios.AxiosError('network failed', 'ERR_NETWORK', h.requests[0].config));
  await first;
  assert.equal(h.errors, 1);
  const second = h.client.get({ url: '/region/page' });
  await waitForRequests(h, 2);
  assert.equal(h.requests[0].config.cancelToken.reason, undefined);
  h.requests[1].resolve();
  await second;
});
