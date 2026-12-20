# 数仓工作台前端

项目使用 Vite、Vue 3、TypeScript、Pinia、Vue Router 和 Element Plus。跨目录导入时可以用 `@/` 指向 `src/`。

## 目录结构

```text
src/
├── api/                 # Axios 客户端和各业务模块的接口
├── assets/              # 预留给图片、字体等静态资源
├── components/          # 跨页面复用的组件
│   ├── entity/          # 通用列表、表单、筛选和更新记录
│   └── import-export/   # 文件上传、导出和预览
├── composables/         # 可复用的响应式逻辑
├── directives/          # 预留给 Vue 自定义指令
├── layouts/             # 工作台顶栏、侧边栏和标签页
├── router/              # 路由、页面标题和菜单分组
├── stores/              # Pinia 共享状态
├── styles/              # 全局排版和响应式布局
├── types/               # API 数据和通用组件的类型定义
├── utils/               # 表格列、文件处理等工具函数
├── views/               # 按业务模块划分的页面
│   ├── admin/           # 用户审核、启禁用和重置密码
│   ├── auth/            # 登录、注册和忘记密码
│   ├── home/            # 工作台
│   ├── incidents/       # 问题卡片、回溯时间线及专用组件
│   ├── knowledge/       # 规范标准、业务口径和指标体系
│   ├── modeling/        # 模型和 SQL 管理
│   ├── requirement/     # 需求分析
│   └── settings/        # 公司、项目和环境管理
├── App.vue              # 根布局、全局错误提示和路由出口
├── env.d.ts             # Vite 和 Element Plus 类型声明
└── main.ts              # 挂载应用并注册插件
```

## 页面与状态管理

- `router/routes.ts` 定义页面路径、懒加载组件、标题和菜单分组。`layouts/AppShell.vue` 生成导航，`composables/usePageTabs.ts` 根据当前路由维护标签页。
- 使用 Hash 路由。未登录访问业务页面时进入 `/#/login`，登录成功后返回原页面，未指定目标时进入工作台。新成员通过 `/#/register` 注册，管理员在左侧「系统设置 → 用户管理」中审核账号。
- `router/index.ts` 控制访问权限。令牌仅保存在当前标签页的 `sessionStorage` 中，刷新时通过 `/auth/me` 确认身份。生产环境使用 HTTPS，服务端会话固定 8 小时。
- `stores/workspace.ts` 加载工作台数据，维护公司和项目选择，并按当前范围筛选环境、问题、SQL 资产和笔记。
- 进入“模型开发 → SQL管理”即可查看常用 SQL 列表和 CodeMirror 编辑器。配置工作环境后，可保存、搜索、收藏和另存 SQL。保存只写入后端的 `sql_asset`，不会执行语句。
- 表单值、筛选条件和分页保留在相应页面中。通用逻辑由 `useEntityForm`、`useManagementList` 和 `useEntityActions` 提供。
- 页面专用组件与业务模块放在一起，例如 `views/incidents/components/IncidentForm.vue`。多个业务模块共用的组件放在 `components/`。
- Element Plus 使用简体中文和官方默认主题。基础布局见 `styles/layout.css`。

## 本地运行

首次开放注册前，按[后端部署说明](../backend/README.md)完成账号表初始化，并通过 `bootstrap_admin.py` 设置管理员密码。前端没有默认密码。

在仓库的 `frontend` 目录执行以下命令。

```bash
npm install
npm run dev
```

开发服务器默认地址为 `http://127.0.0.1:5173`。联调时请先启动后端。`vite.config.ts` 将 `/api` 请求代理到 `http://127.0.0.1:8000`。所有后端请求共用 `src/api/client.ts` 中的 Axios 实例，统一使用 `/api/v1` 前缀。请求层提取响应中的 `data`，并通过响应拦截器处理后端错误信息。

## 构建

```bash
npm run build
```

该命令先运行 `vue-tsc` 类型检查，再由 Vite 将生产文件写入 `dist/`。
