# 数仓工作台前端

[本地运行](#本地运行) · [页面与路由](src/modules/README.md) · [前端开发规范](AGENTS.md) · [项目文档](../docs/README.md)

项目使用 Vite、Vue 3、TypeScript、Pinia、Vue Router 和 Element Plus。跨目录导入时可以用 `@/` 指向 `src/`。

## 目录结构

```text
src/
├── app/                 # 路由、菜单、布局、认证与工作区
├── modules/             # 按业务组织页面、接口和类型，跨模块通过 index.ts 使用
│   ├── README.md        # 路由和页面索引
│   ├── development/     # 任务、会话、执行管理与增量日志
│   └── environment/     # 服务器、镜像、Compose 沙箱和数据库
├── shared/              # 通用组件、组合函数、HTTP、样式与工具
├── App.vue              # 根布局、全局错误提示和路由出口
├── env.d.ts             # Vite 和 Element Plus 类型声明
└── main.ts              # 挂载应用并注册插件
```

## 页面与状态管理

- `app/router/routes.ts` 定义页面路径、标题、权限和菜单分组，`app/router/index.ts` 按页面名称绑定懒加载组件。`app/layouts/AppShell.vue` 生成导航并根据当前路由定位菜单。
- 使用 Hash 路由。未登录访问业务页面时进入 `/#/login`，登录成功后返回原页面，未指定目标时进入首页。新成员通过 `/#/register` 注册，管理员在左侧「系统设置 → 用户管理」中审核账号。
- `app/router/index.ts` 控制访问权限。令牌仅保存在当前标签页的 `sessionStorage` 中，刷新时通过 `/auth/me` 确认身份。生产环境使用 HTTPS，服务端会话固定 8 小时。
- `app/stores/auth.ts` 在同一 Pinia 实例内复用同一令牌的身份验证。切换令牌或退出时取消旧请求，工作区随账号卸载，登录凭证不进入 Pinia 可序列化状态。
- `app/stores/workspace.ts` 按当前页面和弹窗的需要加载公司、项目、环境。首页、智能问答和 Agent 管理无需预取这些选项。业务页面在 setup 中调用对应的组合式函数，离页后自动解除订阅。成功结果和进行中的请求在当前账号内复用，`loadScope()` 只补读当前需要且尚未成功的选项。公司写入后用 `refreshCompanies()` 刷新三组关联数据，项目写入后用 `refreshProjects()` 刷新项目和环境。环境查询受 `environment.read` 权限控制。
- 业务模块通过 `app/composables` 访问工作区，依赖检查禁止直接导入工作区 Store。SQL 管理使用 `useEnvironmentScope` 的项目环境范围，数据库管理使用同一公司的全部环境。跨公司表单通过 `useWorkspaceOptions` 获取选项。公司和项目管理各自通过 `useCompanyManagement`、`useProjectManagement` 读取列表并刷新相关数据。
- 需求分析和代码开发通过 `app/composables/useProjectScope.ts` 读取当前公司、项目和可选项目。使用 `watch(scope.sources, ...)` 监听范围变化，异步结果写回前可用 `scope.matches(companyName, projectId)` 校验归属。编辑器在 setup 中调用 `useProjectScopeGuard(canLeave)`，作用域销毁时自动解除确认逻辑。
- 公司和项目切换复用页面的离开确认。确认期间锁定选择器，确认后重新检查目标归属和页面上下文。运行 `npm run check:http` 验证并发登录恢复、单项重试和范围切换，运行 `npm run check:boundaries` 检查依赖。
- 依赖检查解析 TypeScript 和 Vue 脚本中的导入、再导出和字面量动态导入。跨业务模块只允许引用公开入口，公共层不能依赖业务和应用层。业务模块之间的静态运行时循环依赖会使检查失败。类型和动态引用仍检查边界，但不计入运行时环。
- 从 `src/main.ts` 找不到引用路径且未登记保留用途的源文件会使边界检查失败。清理前需确认是否属于预留组件、构建插件或非常规加载入口。
- 业务模块负责准备 Blob 与文件名，统一交给 `shared/utils/downloadBlob.ts` 触发下载并释放临时地址。
- 登录后访问 `/#/modeling/sql` 可查看常用 SQL 列表和 CodeMirror 编辑器。配置工作环境后，可保存、搜索、收藏和另存 SQL。保存只写入后端的 `t_sql_asset`，不会执行语句。
- 表单值、筛选条件和分页保留在相应页面中。表单和操作复用 `useEntityForm` 和 `useEntityActions`。本地列表使用 `useManagementList`，服务端分页使用 `usePagedQuery`，翻页和重试沿用上次提交的条件。
- 页面专用组件与业务模块放在一起，例如 `modules/home/components/AgentRankingTable.vue`。多个业务模块共用的组件放在 `shared/components/`。
- Element Plus 使用简体中文和官方默认主题。基础布局见 `shared/styles/layout.css`。

## 本地运行

首次开放注册前，按[后端部署说明](../backend/README.md)完成账号表初始化，并通过 `python -m app.core.deployment --bootstrap-admin` 设置管理员密码。前端没有默认密码。

在仓库的 `frontend` 目录执行以下命令。

```bash
npm install
npm run dev
```

开发服务器默认地址为 `http://127.0.0.1:5173`。联调时请先启动后端。`vite.config.ts` 将 `/api` 请求代理到 `http://127.0.0.1:8000`。所有后端请求共用 `src/shared/http/client.ts` 中的 Axios 实例，统一使用 `/api/v1` 前缀。业务模块传入以 `/` 开头的资源路径，例如 `/sandbox-servers/options`。原始响应、文件下载和 SSE 也由客户端添加前缀。重复传入 `/api` 或 `/api/v1` 会在发送前报错。

## 构建

```bash
npm run build
```

该命令先运行 `vue-tsc` 类型检查，再由 Vite 将生产文件写入 `dist/`。

## 首屏资源与构建分析

在 frontend 目录执行 `npm run build`，再执行 `npm run analyze`。分析脚本使用 `dist/.vite/manifest.json`，统计公共入口和代表页面的 JS、CSS 静态依赖，按文件去重并计算 Gzip 大小。每个页面的统计已包含公共入口，业务页还包含工作区布局。若静态资源反向导入包含路由文件名的入口，分析脚本会列出相关文件并返回非零状态，防止单页修改导致其他页面缓存连带失效。统计不含 HTML、接口数据和交互触发的动态资源，不能替代浏览器计时。

分析脚本还检查以下组件是否保持按需加载。若组件被合并进首屏静态依赖，检查会失败。路由构建块缺少源码路径时，脚本按唯一的动态入口名称定位。页面或组件改名时，请同步更新 `scripts/analyze-build.mjs` 的 `pages` 清单。

| 页面 | 首次使用时加载 |
| --- | --- |
| 开发工作台 | 执行管理面板、新建和编辑开发任务弹窗 |

- 模板里的 Element Plus 组件和指令由 Vite 按需引入。脚本调用的消息服务、动态组件需显式引入对应样式。图标通过 `@element-plus/icons-vue` 具名导入。
- 登录页不预加载工作区布局。Vue、Pinia 与 Vue Router 独立缓存，常用表单、导航和报表组件的样式按组加载。
- SQL 编辑器和 Markdown 预览统一从 `@/shared/components/asyncEditors` 引入，首次渲染时下载。Excel 读写通过 `shared/utils/simpleXlsx.ts` 在导入、下载时加载。

## 云部署与浏览器本地缓存

生产环境将 `dist/` 用作站点根目录，在 Nginx 的 HTTPS `server` 块内引入 [workbench-cache.conf](deploy/workbench-cache.conf)。例如将该文件复制到 `/etc/nginx/snippets/` 后，合并以下配置，替换已有的同名 location。保留原来的证书、压缩、访问控制与 API 代理配置。

```nginx
root /srv/workbench/dist;
include /etc/nginx/snippets/workbench-cache.conf;
```

- `/assets/` 仅存放 Vite 生成的公开、带内容哈希的静态资源。浏览器可复用一年，实际保留时间受设备空间及浏览器清理策略影响。禁止把上传文件、私有数据或固定文件名的配置放在该路径。
- `/` 和 `/index.html` 每次重新验证，未变化时可返回 304。先上传新资源，再原子替换入口文件并更新修改时间。保留旧版哈希文件一段时间，供已打开的页面按需加载。不要手动改写构建文件名。
- 本配置仅控制静态资源。登录、查询、执行等仍需联网，敏感 API 的缓存策略由后端或代理单独设置。若已有上层 `add_header` 安全响应头，检查 Nginx 继承规则，在对应 location 同步配置。上线前执行 `nginx -t`。
- 执行日志通过 SSE 推送，使用现有 Authorization 请求头。请确保 /api/ 代理尊重后端的 `X-Accel-Buffering: no`，或对日志流路径设置 `proxy_buffering off;`。建议该路径使用 `proxy_cache off;` 和 `proxy_read_timeout 90s;`。
- 本地使用 `npm run build` 和 `npm run preview` 测试，开发模式不启用长期缓存。在浏览器中取消勾选 Disable cache，再次打开相同地址，检查静态文件是否来自磁盘或内存缓存。

## 请求与取消

- 标准 JSON 接口通过 `shared/http/client.ts` 调用。`code: 0` 返回业务数据（允许 null），非零抛出携带业务码的 `ApiBusinessError`。HTTP 错误保留 Axios 状态、字段详情及原始响应。删除兼容 204。
- 完整路径接口使用 `apiGetRaw` 等方法。标准响应交给 `shared/http/response.ts` 的 `unwrap`，仅明确支持两种格式的接口使用 `unwrapCompatible`。直接返回的业务对象、文件流及特定业务码由模块处理。
- 同一会话内，路径、查询串和有效超时相同的 JSON GET 共享在途请求，结果独立，不缓存已完成的响应。单个调用方取消只退出本次等待，全部取消时中止传输。写入成功后刷新会重新请求，切换账号会取消旧查询。认证、下载、事件流和写操作独立发送。
- GET 默认超时 30 秒，文件下载 60 秒，接口显式指定的正数超时优先。写请求不自动重试，取消客户端请求也不能撤回已受理的后台任务。
- 简单列表使用 `useResource`，相同资源的进行中查询复用 Promise。复杂查询使用 `useLatestRequest`，每个独立查询各用一个实例，调用 `start()` 中止前一次读取并取得新的 signal。同批并行读取可共享 signal，写回数据、错误和加载状态前检查 `signal.aborted`。
- `npm run check:http` 通过内存适配器检查响应格式、认证失败、超时、合并、取消和乱序保护，无需启动后端。

## 未使用代码检查

- `npm run build` 通过 TypeScript 检查未使用的局部声明和参数。跨文件导出仍需核对调用方。
- `npm run check:boundaries` 从 `src/main.ts` 追踪静态导入、类型引用和字符串字面量动态导入。新增无入口文件时检查失败。暂未上线的独立入口在 `scripts/check-boundaries.mjs` 的 `reserved` 中注明用途，接入或删除时同步移除登记。
- 菜单隐藏的页面仍通过路由加载。清理前需要核对直达链接、业务引用和页面说明。动态拼接路径或批量导入需要另行核对。

## 架构检查

在前端目录运行 `npm run check:boundaries`。依赖违规等错误返回非零状态。下列提醒带文件和行号，不改变退出状态。按[开发规范](AGENTS.md)处理本次差异，跨批次事项记入[待优化清单](../docs/architecture/前端架构待优化清单.md)。

| src/modules 下的检查范围 | 处理建议 |
| --- | --- |
| TS 和 Vue 脚本直接调用 setInterval、window.setInterval 或 globalThis.setInterval | 接口轮询复用 usePolling，界面计时核对清理 |
| 常用 HTTP 封装直接调用的首个参数以 /api 路径段开头，支持字符串及模板字符串静态前缀 | 仅传站内资源路径，避免重复前缀 |
| Vue 样式块及模板 style、height、min-height、max-height 中的 100vh 或 100dvh 减法 | 工作区使用 workspace-fill，独立浮层单独判断 |

脚本不追踪别名、运行时拼接或外部样式表。业务归属、重复分页逻辑和异步数据归属仍需人工核对。修改规则后运行 `node --test scripts/check-boundaries.test.mjs`，样例在临时目录执行。
