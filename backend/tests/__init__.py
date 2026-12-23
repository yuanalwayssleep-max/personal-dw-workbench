"""在应用配置和连接池创建之前锁定测试环境。"""
import os
import sys

_config = sys.modules.get("app.core.config")
if _config is not None and _config.settings.app_env != "dev":
    raise RuntimeError("已加载生产配置，请在独立进程中设置 APP_ENV=dev 后运行测试")
os.environ["APP_ENV"] = "dev"
