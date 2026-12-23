import { createApp } from "vue";
import { createPinia } from "pinia";
import "element-plus/es/components/base/style/css";
import "element-plus/es/components/message/style/css";
import "element-plus/es/components/message-box/style/css";
import "@/shared/styles/layout.css";
import { router } from "@/app/router";
import App from "./App.vue";

createApp(App).use(createPinia()).use(router).mount("#app");
