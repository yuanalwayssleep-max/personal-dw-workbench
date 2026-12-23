import { defineConfig } from "vite";
import Components from "unplugin-vue-components/vite";
import { ElementPlusResolver } from "unplugin-vue-components/resolvers";
import vue from "@vitejs/plugin-vue";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath, URL } from "node:url";

export default defineConfig({
  plugins: [
    vue(),
    {
      name: "workbench-preview-cache",
      configurePreviewServer({ config, middlewares }) {
        const dist = resolve(config.root, config.build.outDir);
        middlewares.use((req, res, next) => {
          const path = req.url?.split("?")[0] ?? "";
          if (path === "/" || path === "/index.html") {
            res.setHeader("Cache-Control", "no-cache");
          } else if (/^\/assets\/[\w.-]+-[\w-]{8}\.(js|css)$/.test(path) &&
                     existsSync(resolve(dist, "." + path))) {
            res.setHeader("Cache-Control", "public, max-age=31536000, immutable");
          }
          next();
        });
      },
    },
    Components({
      dirs: [],
      dts: false,
      resolvers: [ElementPlusResolver({ importStyle: "css", directives: true })],
    }),
  ],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // 配置代理
  server: {
    port: 5173,
    host: "0.0.0.0",
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    manifest: true,
    rollupOptions: {
      output: {
        // 共享模块不能从包含路由文件名的入口反向导入，否则单页发布会连带更新整站缓存。
        manualChunks(id) {
          if (/node_modules\/(?:@vue|vue|pinia|vue-router)\//.test(id) ||
              /commonjsHelpers|vite\/preload-helper|plugin-vue:export-helper/.test(id)) return "runtime";
          // 只共享消息框样式，消息框逻辑仍由用到它的页面加载。
          if (id.includes("/element-plus/es/components/message-box/style/") ||
              id.endsWith("/src/app/router/routes.ts")) return "foundation";
          if (id.endsWith("/src/app/stores/auth.ts") || id.endsWith("/src/shared/utils/safeRedirect.ts") ||
              id.includes("/node_modules/dayjs/") ||
              /element-plus\/es\/components\/(?:config-provider|message|row|text|card|icon)\//.test(id)) return "foundation";

          const style = id.match(/element-plus\/theme-chalk\/el-([\w-]+)\.css$/)?.[1];
          if (!style) return;
          if (["form", "input", "link", "alert"].includes(style)) return "forms";
          if (["menu", "dropdown", "select", "space", "scrollbar", "tag", "tooltip"].includes(style)) return "navigation";
          if (["table", "statistic", "descriptions", "skeleton", "col"].includes(style)) return "reports";
        },
      },
    },
  },
});
