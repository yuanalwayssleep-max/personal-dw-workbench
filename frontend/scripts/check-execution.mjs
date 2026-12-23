// 以独立 Vue 作用域模拟执行抽屉，控制流结束、轮询响应和页面可见性。
import assert from "node:assert/strict";
import { createRenderer, effectScope, h } from "vue";
import { createPinia, disposePinia } from "pinia";

export async function checkExecution(server) {
  const { useExecutionMonitor } = await server.ssrLoadModule("/src/modules/development/execution/useExecutionMonitor.ts");
  const { useTaskExecution } = await server.ssrLoadModule("/src/modules/development/execution/useTaskExecution.ts");
  const { developmentApi: api } = await server.ssrLoadModule("/src/modules/development/api/development.ts");
  const original = { ...api };
  const scope = effectScope();
  const tick = () => new Promise(resolve => setImmediate(resolve));
  const task = { id: "a", revision: 1, status: "running", current_stage: "development",
    stages: [
      { code: "analysis", status: "completed", attempts: [], steps: [{ code: "product", status: "running",
        attempts: [{ number: 1, status: "completed", events: [] }, { number: 2, status: "running", events: [] }] }] },
      { code: "development", status: "pending", attempts: [{ number: 1, status: "completed", events: [] }] },
    ] };
  const status = { ...task, current_analysis_step: null, node: "product", attempt: 2 };
  const updates = [];
  const reads = [];
  const streams = [];
  const page = (...ids) => ({ type: "events", items: ids.map(id => ({ id })), nextAfterId: ids.at(-1), hasMore: false });
  const visible = value => {
    document.hidden = !value;
    document.dispatchEvent(new Event("visibilitychange"));
  };
  const previous = globalThis.document;
  globalThis.document = new EventTarget();
  try {
    api.get = (_, signal) => new Promise(resolve => reads.push({ resolve, signal }));
    api.stream = async function* (id, node, number, revision, cursor, signal) {
      streams.push({ signal, cursor, node, number });
      yield page(1, 2, 2);
      await new Promise(resolve => signal.addEventListener("abort", resolve, { once: true }));
      yield page(99);
    };
    api.status = async () => ({ ...status, lastEventId: 3 });
    api.events = async (_, node, number, cursor) => {
      assert.deepEqual([node, number], ["product", 2]);
      assert.equal(cursor, 2);
      return page(2, 3);
    };
    const monitor = scope.run(() => useExecutionMonitor("a", value => updates.push(value.status)));
    const stale = monitor.loadDetail();
    const current = monitor.loadDetail();
    assert(reads[0].signal.aborted);
    reads[1].resolve(task);
    await current;
    reads[0].resolve({ ...task, revision: 0 });
    await stale;
    await tick();
    const round = monitor.detail.value.stages[0].steps[0].attempts[1];
    assert.deepEqual([streams[0].node, streams[0].number], ["product", 2]);
    assert.equal(monitor.active.value.stage.code, "analysis");
    assert.equal(monitor.active.value.step.code, "product");
    assert.equal(monitor.detail.value.revision, 1);
    assert.deepEqual(round.events.map(e => e.id), [1, 2]);
    visible(false);
    assert(streams[0].signal.aborted);
    visible(true);
    await tick();
    assert.deepEqual(streams.map(s => s.cursor), [0, 3]);
    assert.deepEqual(round.events.map(e => e.id), [1, 2, 3]);

    // 连接意外关闭时立即增量同步，冷却期内不反复重连。
    let attempts = 0;
    api.stream = async function* () { attempts++; throw new Error("offline"); };
    api.status = async () => ({ ...status, lastEventId: 4 });
    api.events = async () => page(3, 4);
    const refresh = monitor.loadDetail();
    reads[2].resolve(task);
    await refresh;
    await tick();
    assert.equal(round.last_event_id, 4);
    assert.equal(attempts, 1);
    api.status = async () => ({ ...task, status: "completed" });
    visible(false);
    visible(true);
    await tick();
    reads[3].resolve({ ...task, status: "completed" });
    await tick();
    assert.deepEqual(updates, ["completed"]);
    assert.equal(monitor.active.value, undefined);
    const pending = monitor.loadDetail();
    scope.stop();
    assert(reads[4].signal.aborted);
    reads[4].resolve(task);
    await pending;
    assert.equal(monitor.running.value, false);
    // 首次打开执行面板跟随重跑节点。用户随后主动选择其他阶段，刷新不得覆盖选择。
    const pinia = createPinia();
    const renderer = createRenderer({ createElement: () => ({}), insert() {}, remove() {} });
    const rerun = structuredClone(task);
    Object.assign(rerun.stages[0].steps[0], { code: "technical", name: "技术方案设计" });
    api.get = async () => structuredClone(rerun);
    api.stream = async function* (_, node, number, revision, cursor, signal) {
      streams.push({ signal, node, number });
      await new Promise(resolve => signal.addEventListener("abort", resolve, { once: true }));
    };
    let panel;
    const app = renderer.createApp({ setup() {
      panel = useTaskExecution({ taskId: "a" }, () => {}, () => {}, () => {});
      return () => h("div");
    } });
    try {
      app.use(pinia).mount({});
      await tick();
      assert.equal(panel.stageCode.value, "analysis");
      assert.equal(panel.analysisCode.value, "technical");
      assert.equal(panel.currentNodeText.value, "需求分析 / 技术方案设计");
      assert.equal(streams.at(-1).node, "technical");
      panel.chooseStage("development");
      await panel.loadDetail();
      assert.equal(panel.stageCode.value, "development");
      const count = streams.length;
      rerun.stages[0].steps[0].attempts.at(-1).status = "completed";
      rerun.stages[1].status = "running";
      await panel.loadDetail();
      assert.equal(streams.length, count, "三步开发不订阅历史轮次");
    } finally {
      app.unmount();
      disposePinia(pinia);
    }
    console.log("重开面板定位、独立重跑、执行详情乱序、日志去重、隐藏恢复、断线降级及卸载清理通过");
  } finally {
    scope.stop();
    Object.assign(api, original);
    if (previous === undefined) delete globalThis.document;
    else globalThis.document = previous;
  }
}
