/**
 * 【文件说明】检查任务切换、查询恢复、日志窗口和分页状态。
 * 【上游调用】scripts/check-http.mjs
 * 【模块依赖】Vue、Pinia、Vue Router、Vite 和内存请求适配器
 * 【应用场景】模拟网络中断、页面隐藏和乱序响应，不连接真实服务。
 */
import assert from "node:assert/strict";
import { createRenderer, h, ref } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import { createPinia, disposePinia } from "pinia";

const tick = () => new Promise(resolve => setImmediate(resolve));
const ok = data => ({ data: { code: 0, data } });
const renderer = createRenderer({ createElement: () => ({}), insert() {}, remove() {} });

export async function checkPageState(server, mock) {
  const load = path => server.ssrLoadModule("/src/" + path + ".ts");
  const { useAuthStore } = await load("app/stores/auth");
  const { useDevelopmentSelection } = await load("modules/development/pages/useDevelopmentSelection");
  const { useDevelopmentFlow } = await load("modules/development/execution/useDevelopmentFlow");
  const { useDevelopmentSubStages } = await load("modules/development/execution/useDevelopmentSubStages");
  const { useDockerImagePullStore } = await load("modules/environment/images/dockerImagePulls");
  const { usePagedQuery } = await load("shared/composables/usePagedQuery");
  const { userAdminApi } = await load("app/api/auth");
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { name: "development_workbench", path: "/development", component: {} },
  ] });
  await router.push("/development?from=test");
  const pinia = createPinia();
  let app;
  function mount(setup) {
    app?.unmount();
    let value;
    app = renderer.createApp({ setup() { value = setup(); return () => h("div"); } });
    app.use(pinia).use(router).mount({});
    return value;
  }
  const original = { document: globalThis.document, setTimeout, clearTimeout };
  globalThis.document = new EventTarget();
  const timers = new Map();
  globalThis.setTimeout = (run, delay, ...args) => {
    if (delay < 1000 || delay == null) return original.setTimeout(run, delay, ...args);
    const id = Symbol();
    timers.set(id, { run, delay });
    return id;
  };
  globalThis.clearTimeout = id => { if (!timers.delete(id)) original.clearTimeout(id); };
  async function advance(ms) {
    assert.deepEqual([...timers.values()].map(item => item.delay), [ms]);
    const [[id, timer]] = timers;
    timers.delete(id);
    timer.run();
    await tick();
  }
  async function hidden(value) {
    document.hidden = value;
    document.dispatchEvent(new Event("visibilitychange"));
    await tick();
  }
  try {
    const pending = [];
    const hold = config => new Promise(resolve => pending.push({ config, resolve }));
    mock(hold);
    const rows = ref([]);
    const selection = mount(() => useDevelopmentSelection(rows, ref(false)));
    const auth = app.runWithContext(useAuthStore);
    auth.user = { id: 1, permissions: ["*"] };
    rows.value = [{ id: "a", name: "任务 A" }, { id: "b", name: "任务 B" }];
    await tick();
    assert.deepEqual(router.currentRoute.value.query, { from: "test", task: "a" });
    await router.push("/development?task=other");
    await tick();
    assert.equal(pending[0].config.url, "/development/tasks/other");
    await router.push("/development?task=b");
    await tick();
    assert(pending[0].config.signal.aborted);
    pending.shift().resolve(ok({ id: "other", name: "旧标题" }));
    rows.value = [];
    await tick();
    assert.equal(selection.selectedId.value, "b");
    assert.equal(selection.selectedName.value, "任务 B");

    let calls = 0, finished = 0;
    mock(() => {
      calls++;
      if (calls === 2 || calls === 3) return { status: 503 };
      const running = calls < 5;
      return ok({ runningCount: Number(running), list: [{ nodeId: "product", status: running ? "RUNNING" : "SUCCESS" }] });
    });
    const flow = mount(() => useDevelopmentFlow("a", () => {}, () => finished++));
    await tick();
    await advance(10000);
    assert(flow.error.value);
    assert.equal(flow.nodes.value[0].status, "RUNNING");
    await advance(20000);
    await advance(30000);
    assert(!flow.error.value);
    await advance(10000);
    assert.equal(finished, 1);
    assert.equal(timers.size, 0);
    mock(() => ({ status: 404 }));
    await flow.load();
    assert(flow.error.value);
    assert.equal(timers.size, 0);

    let round = 1;
    const offsets = [];
    mock(({ url }) => {
      const current = { status: "SUCCESS", taskId: round, canTrigger: true };
      if (url.includes("/status?")) return ok({ DEV_PREPARE: current, CODING: { status: "PENDING" }, SELF_CHECK: { status: "PENDING" } });
      if (url.includes("/latest?")) return ok(current);
      const offset = Number(new URL(url, "http://local").searchParams.get("offset"));
      offsets.push(offset);
      const logText = round === 2 ? "新轮次" : offset ? "结尾" : "中".repeat(65536);
      return ok({ logText, nextOffset: offset + Buffer.byteLength(logText), eof: !!offset || round === 2 });
    });
    const stages = mount(() => useDevelopmentSubStages({ task: { id: "a" } }, () => {}));
    await tick();
    assert(stages.logTruncated.value);
    assert.equal(stages.log.value.length, 65536);
    assert(stages.log.value.endsWith("结尾"));
    round++;
    await stages.refresh();
    assert.deepEqual(offsets, [0, 65536 * 3, 0]);
    assert.equal(stages.log.value, "新轮次");
    assert(!stages.logTruncated.value);

    const pull = { taskId: 3, createdBy: 2, status: "running", successCount: 0 };
    mock(() => ok({ list: [pull], pageSize: 20, total: 1 }));
    const images = mount(useDockerImagePullStore);
    await images.refresh();
    mount(() => null);
    await hidden(true);
    assert.equal(timers.size, 0);
    let attempts = 0;
    mock(() => ++attempts < 3 ? { status: 500 } : ok({ ...pull, status: "success", successCount: 1 }));
    await hidden(false);
    assert(images.error);
    await advance(6000);
    await advance(12000);
    assert.equal(images.pending.length, 0);
    assert.equal(images.catalogVersion, 1);
    assert.equal(timers.size, 0);
    mock(hold);
    const read = images.refresh();
    await tick();
    auth.user = null;
    assert(pending[0].config.signal.aborted);
    pending.shift().resolve(ok({ list: [pull], pageSize: 20, total: 1 }));
    await read;
    assert.deepEqual(images.tasks, []);
    assert.equal(timers.size, 0);

    const users = mount(() => usePagedQuery({
      initial: () => ({ username: "", status: "pending" }),
      normalize: draft => ({ ...draft }), query: userAdminApi.list, message: () => "查询失败",
    }));
    await tick();
    users.draft.value.username = "submitted";
    const search = users.search();
    await tick();
    assert(pending[0].config.signal.aborted);
    pending.shift().resolve(ok({ items: [], total: 0 }));
    pending.shift().resolve(ok({ items: [{ id: 1 }], total: 21 }));
    await search;
    users.draft.value.username = "unsaved";
    const pages = [];
    mock(({ url }) => {
      const params = new URL(url, "http://local").searchParams;
      pages.push([params.get("username"), params.get("page")]);
      return ok({ items: [], total: 20 });
    });
    await users.loadPage(2);
    assert.deepEqual(pages, [["submitted", "2"], ["submitted", "1"]]);
    assert.equal(users.page.value, 1);
    console.log("任务选择、断网恢复、日志截断与轮次、跨页镜像轮询、分页快照和末页回退通过");
  } finally {
    app?.unmount();
    disposePinia(pinia);
    Object.assign(globalThis, original);
    if (original.document === undefined) delete globalThis.document;
  }
}
