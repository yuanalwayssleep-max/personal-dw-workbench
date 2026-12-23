// 复用 check-http 的内存适配器和 Vite 模块实例，不读取真实账号或工作区。
import assert from "node:assert/strict";
import { createPinia, disposePinia } from "pinia";
import { createApp, effectScope, isReadonly, watch } from "vue";

export async function checkWorkspace(server, api, mock) {
  const { useAuthStore, restoreSession } = await server.ssrLoadModule("/src/app/stores/auth.ts");
  const { useWorkspaceStore } = await server.ssrLoadModule("/src/app/stores/workspace.ts");
  const pinia = createPinia();
  const app = createApp({}).use(pinia);
  const auth = useAuthStore(pinia);
  const restore = () => app.runWithContext(restoreSession);
  const ok = data => ({ data: { code: 0, data } });
  const profiles = [];
  mock(config => new Promise(resolve => profiles.push({ config, resolve })));
  api.setAccessToken("first-token");
  const first = Promise.all([restore(), restore()]);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(profiles.length, 1);
  assert.equal(profiles[0].config.url, "/auth/me");
  api.setAccessToken("second-token");
  const second = restore();
  await new Promise(resolve => setImmediate(resolve));
  assert(profiles[0].config.signal.aborted);
  profiles[1].resolve(ok({ id: 2, role: "user", permissions: ["environment.read", "qa.read", "home.read"] }));
  await second;
  profiles[0].resolve(ok({ id: 1, role: "admin" }));
  await first;
  await restore();
  assert.equal(auth.user.id, 2);
  assert.equal(profiles.length, 2);
  assert(!JSON.stringify(pinia.state.value).includes("second-token"));

  const { menuSections } = await server.ssrLoadModule("/src/app/router/menu.ts");
  assert.deepEqual(menuSections(auth.can).flatMap(section => section.items.map(page => page.name)), ["home", "data_qa"]);
  assert(!auth.can("server.reveal"));
  assert(menuSections(permission => permission === "users.read")[0].items[0].name === "admin-users");
  const workspace = useWorkspaceStore(pinia);
  const data = {
    "/companies": [{ companyName: "A" }, { companyName: "B" }],
    "/projects": [
      { id: "a", companyName: "A", environmentIds: [1] },
      { id: "b", companyName: "B", environmentIds: [2] },
    ],
    "/environments": [{ id: 1, company_name: "A" }, { id: 2, company_name: "B" }, { id: 3, company_name: "A" }],
  };
  const calls = [];
  mock(({ url }) => {
    calls.push(url);
    if (url === "/projects" && calls.filter(x => x === url).length === 1) return { status: 500 };
    return ok({ items: data[url] });
  });
  const { useEnvironmentScope } = await server.ssrLoadModule("/src/app/composables/useEnvironmentScope.ts");
  const { useWorkspaceOptions, useCompanyManagement, useProjectManagement } =
    await server.ssrLoadModule("/src/app/composables/useWorkspaceOptions.ts");
  const page = effectScope();
  const mount = use => page.run(() => app.runWithContext(use));
  await workspace.loadScope();
  assert.deepEqual(calls, [], "无业务调用方时不预取工作区");
  const companies = mount(useCompanyManagement);
  await workspace.loadScope();
  assert.deepEqual(calls, ["/companies"]);
  const env = mount(useEnvironmentScope);
  const options = mount(useWorkspaceOptions);
  const projects = mount(useProjectManagement);
  await Promise.all([workspace.loadScope(), workspace.loadScope()]);
  assert.equal(calls.length, 3);
  assert(workspace.error);
  assert.deepEqual(env.scopedEnvironments, []);
  assert(env.error);
  await env.loadScope();
  await workspace.loadScope();
  assert.deepEqual(calls.slice(3), ["/projects"]);
  assert.equal(env.defaultEnvironmentId, 1);
  assert(isReadonly(env.scopedEnvironments));
  assert.deepEqual(env.companyEnvironments.map(row => row.id), [1, 3]);
  assert(env.includes(1) && !env.includes(3) && !env.includes(2));
  assert(isReadonly(options.managedProjects));
  assert.deepEqual(options.managedProjects.map(row => row.id), ["a", "b"]);
  assert.equal(projects.rows().length, 2);
  assert.equal(companies.rows().length, 2);
  assert.deepEqual(options.companyOptions, ["A", "B"]);
  assert(!("refresh" in options));
  await workspace.switchScope("project", "b");
  assert.equal(workspace.activeProjectId, "a");

  const { useProjectScope, useProjectScopeGuard } = await server.ssrLoadModule("/src/app/composables/useProjectScope.ts");
  const scope = mount(useProjectScope);
  assert(isReadonly(scope.companyProjects));
  assert(isReadonly(scope.activeProject));
  assert(scope.matches("A", "a"));
  assert(!scope.matches("B", "a"));
  assert(!scope.matches("A", "b"));
  assert(!("switchScope" in scope));
  const changes = [];
  const stop = watch(scope.sources, pair => changes.push(pair));
  const dialog = effectScope();
  dialog.run(() => app.runWithContext(() => useProjectScopeGuard(async () => false)));
  await workspace.switchScope("company", "B");
  assert(scope.matches("A", "a"));
  dialog.stop();
  assert(await workspace.canLeaveWorkspace());

  let confirm;
  let prompts = 0;
  const release = workspace.registerScopeGuard(() => new Promise(resolve => {
    prompts++;
    confirm = resolve;
  }));
  const waiting = workspace.switchScope("company", "B");
  await workspace.switchScope("company", "B");
  assert.equal(prompts, 1);
  confirm(false);
  await waiting;
  assert.equal(workspace.activeCompanyName, "A");
  const outdated = workspace.switchScope("company", "B");
  release();
  confirm(true);
  await outdated;
  assert.equal(workspace.activeCompanyName, "A");
  await workspace.switchScope("company", "B");
  assert.equal(workspace.activeProjectId, "b");
  assert.deepEqual([...workspace.scopedEnvironmentIds], [2]);
  assert.equal(calls.length, 4);
  assert.equal(env.defaultEnvironmentId, 2);
  assert.deepEqual(env.companyEnvironments.map(row => row.id), [2]);
  assert(env.includes(2) && !env.includes(1));
  await projects.refresh();
  assert.deepEqual(calls.slice(4).sort(), ["/environments", "/projects"]);
  await companies.refresh();
  assert.deepEqual(calls.slice(6).sort(), ["/companies", "/environments", "/projects"]);
  assert.deepEqual(changes, [["B", "b"]]);
  assert(!scope.matches("A", "a"));
  assert(scope.matches("B", "b"));
  assert.equal(scope.activeProject.id, "b");
  stop();
  page.stop();
  // 跨页面打开新建任务时只需要公司和项目，环境失败不会污染弹窗和首页。
  mock(({ url }) => {
    calls.push(url);
    return url === "/environments" ? { status: 500 } : ok({ items: data[url] });
  });
  const taskDialog = effectScope();
  taskDialog.run(() => app.runWithContext(useWorkspaceOptions));
  const projectPage = effectScope();
  const management = projectPage.run(() => app.runWithContext(useProjectManagement));
  await management.refresh();
  assert(workspace.error);
  projectPage.stop();
  assert(!workspace.error);
  calls.length = 0;
  await workspace.loadScope();
  assert.deepEqual(calls, []);
  taskDialog.stop();
  const retry = effectScope();
  retry.run(() => app.runWithContext(useEnvironmentScope));
  await workspace.loadScope();
  assert.deepEqual(calls, ["/environments"]);
  retry.stop();
  assert(!workspace.error);
  auth.clear();
  assert.equal(auth.user, null);
  assert.equal(api.getAccessToken(), null);
  workspace.$dispose();
  delete pinia.state.value.workspace;
  auth.user = { id: 3, permissions: ["company.read", "project.read", "home.read"] };
  const limited = useWorkspaceStore(pinia);
  calls.length = 0;
  mock(({ url }) => {
    calls.push(url);
    return ok({ items: [] });
  });
  // 按需加载。即使页面请求环境范围，也只允许读取该账号有权访问的选项。
  const limitedPage = effectScope();
  limitedPage.run(() => app.runWithContext(useEnvironmentScope));
  await limited.loadScope();
  await limited.loadScope();
  await limited.refreshProjects();
  assert.deepEqual(calls, ["/companies", "/projects", "/projects"]);
  assert.deepEqual(limited.managedEnvironments, []);
  limitedPage.stop();
  auth.user = { id: 1, permissions: ["*"] };
  assert(auth.can("server.reveal") && auth.can("users.read"));
  disposePinia(pinia);
  console.log("账号恢复去重、选项按需加载、失败重试、页面隔离及离开确认通过");
}
