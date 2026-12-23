// 通过 Vite 加载项目源码，使用内存适配器，不连接真实服务。
import { checkExecution } from "./check-execution.mjs";
import { checkDataQa } from "./check-data-qa.mjs";
import { checkWorkspace } from "./check-workspace.mjs";
import { checkPageState } from "./check-page-state.mjs";
import assert from "node:assert/strict";
import axios, { AxiosError } from "axios";
import { effectScope } from "vue";
import { createServer } from "vite";

const storage = new Map();
Object.defineProperty(globalThis, "sessionStorage", { value: {
  getItem: key => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: key => storage.delete(key),
} });
let respond;
axios.defaults.adapter = async config => {
  const { status = 200, data } = await respond(config);
  const response = { config, status, data, headers: {}, statusText: "" };
  if (!config.validateStatus(status)) throw new AxiosError("http", undefined, config, {}, response);
  return response;
};
const server = await createServer({ server: { middlewareMode: true, hmr: false, watch: null }, optimizeDeps: { noDiscovery: true } });
try {
  const api = await server.ssrLoadModule("/src/shared/http/client.ts");
  const { useResource } = await server.ssrLoadModule("/src/shared/composables/useResource.ts");
  const { servers } = await server.ssrLoadModule("/src/modules/environment/api/servers.ts");
  api.setAccessToken("test");
  respond = config => {
    assert.equal(config.headers.get("Authorization"), "Bearer test");
    assert.equal(config.baseURL, "/api/v1");
    assert.equal(config.timeout, 30000);
    return { data: { code: 0, data: { items: [1] } } };
  };
  assert.deepEqual(await api.getItems("/test"), [1]);
  const { listCodeRepoOptions } = await server.ssrLoadModule("/src/modules/projects/index.ts");
  const repo = { id: 9, repoUrl: "https://example.com/group/repo.git", defaultBranch: "dev_app" };
  respond = config => {
    const url = new URL(config.url, "http://local");
    assert.equal(url.pathname, "/code-repo");
    assert.deepEqual(Object.fromEntries(url.searchParams), { keyword: "数仓 & 开发", page: "1", size: "100" });
    return { data: { code: 0, data: { list: [{ ...repo, hasAccessToken: true, syncStatus: "SUCCESS" }], total: 1 } } };
  };
  assert.deepEqual(await listCodeRepoOptions("数仓 & 开发", new AbortController().signal), [repo]);
  await assert.rejects(listCodeRepoOptions("", AbortSignal.abort()), api.isRequestCanceled);
  for (const path of ["/api/test", "/api/v1/test", "//example.invalid/test"]) {
    await assert.rejects(api.apiGet(path), /站内资源路径/);
  }
  respond = () => ({ data: { code: 123, message: "业务异常" } });
  await assert.rejects(api.apiPost("/test", {}), { code: 123, message: "业务异常" });
  await assert.rejects(servers.options(), { code: 123 });
  respond = () => ({ data: { code: 0, data: null } });
  assert.equal(await api.apiGet("/test"), null);
  respond = () => ({ status: 204 });
  await api.apiDelete("/test");
  respond = () => ({ status: 422, data: { detail: [{ msg: "字段错误" }] } });
  await assert.rejects(api.apiPut("/test", {}), { message: "字段错误" });
  respond = () => ({ status: 403 });
  const access = [];
  api.setAccessErrorHandler(async status => {
    access.push(status);
    await new Promise(resolve => setTimeout(resolve, 5));
  });
  await Promise.all([1, 2].map(id => assert.rejects(api.apiGet(`/test/${id}`))));
  assert.deepEqual(access, [403]);
  respond = () => {
    api.setAccessToken("new");
    return { status: 401 };
  };
  await assert.rejects(api.apiGet("/test"));
  assert.deepEqual(access, [403]);
  respond = () => ({ status: 401 });
  await Promise.all([1, 2].map(id => assert.rejects(api.apiGet(`/test/${id}`))));
  assert.deepEqual(access, [403, 401]);

  const controller = new AbortController();
  const canceled = api.apiGet("/test", undefined, controller.signal);
  controller.abort();
  await assert.rejects(canceled, api.isRequestCanceled);
  respond = () => { throw new AxiosError("timeout", "ECONNABORTED"); };
  await assert.rejects(api.apiGet("/test"), /请求超时/);
  respond = () => ({ data: { code: 0 } });
  await assert.rejects(api.apiGet("/test"), /缺少数据/);

  let calls = 0;
  respond = () => ({ data: { code: 0, data: { list: [++calls] } } });
  const [a, b] = await Promise.all([api.apiGet("/same"), api.apiGetRaw("/same", 30000)]);
  a.list.push(2);
  assert.deepEqual(b.data.list, [1]);
  assert.equal(calls, 1);
  await Promise.all([api.apiGet("/same"), api.apiGet("/same", 500), api.apiGet("/same?q=1"),
    api.apiPost("/same", {}), api.apiPost("/same", {})]);
  assert.equal(calls, 6);
  respond = () => { throw new AxiosError("network", "ERR_NETWORK"); };
  await assert.rejects(api.apiGet("/same"), e => api.requestErrorMessage(e, "") === "网络连接失败，请检查网络后重试");
  assert.equal(api.requestErrorMessage(new Error("internal"), "失败"), "失败");

  const held = [];
  const tick = () => new Promise(resolve => setImmediate(resolve));
  respond = config => config.method === "post" ? { data: { code: 0, data: null } }
    : new Promise(resolve => held.push({ signal: config.signal, finish: data => resolve({ data: { code: 0, data } }) }));
  const read = controller => api.apiGet("/same", undefined, controller?.signal);
  const one = new AbortController(), two = new AbortController();
  const first = assert.rejects(read(one), api.isRequestCanceled);
  const second = assert.rejects(read(two), api.isRequestCanceled);
  await tick();
  assert.equal(held.length, 1);
  one.abort();
  await first;
  assert(!held[0].signal.aborted);
  two.abort();
  const before = read();
  await second;
  assert(held[0].signal.aborted);
  held[0].finish(0);
  await api.apiPost("/write", {});
  const after = read();
  await tick();
  assert.equal(held.length, 3);
  held[1].finish(1);
  assert.equal(await before, 1);
  const joined = read();
  held[2].finish(2);
  assert.deepEqual(await Promise.all([after, joined]), [2, 2]);
  const oldSession = assert.rejects(read(), api.isRequestCanceled);
  await tick();
  api.setAccessToken("next");
  await oldSession;
  assert(held[3].signal.aborted);
  held[3].finish(3);

  const scope = effectScope();
  const reads = [];
  const resource = scope.run(() => useResource(signal =>
    new Promise(resolve => reads.push({ signal, resolve })), [], false));
  const old = resource.load();
  assert.equal(old, resource.load());
  const latest = resource.refresh();
  assert(reads[0].signal.aborted);
  reads[1].resolve(["new"]);
  await latest;
  reads[0].resolve(["old"]);
  await old;
  assert.deepEqual(resource.data.value, ["new"]);
  const last = resource.load();
  scope.stop();
  assert(reads[2].signal.aborted);
  reads[2].resolve([]);
  await last;
  assert.deepEqual(resource.data.value, ["new"]);
  await checkExecution(server);
  await checkWorkspace(server, api, handler => { respond = handler; });
  await checkPageState(server, handler => { respond = handler; });
  await checkDataQa(server, api, handler => { respond = handler; });
  console.log("HTTP 响应、访问控制、请求合并、取消及乱序保护通过");
} finally {
  await server.close();
}
