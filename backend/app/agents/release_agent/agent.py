"""在获准的沙箱中执行固定命令。失败、取消和超时均交回业务层，不自动重试。"""
from ...agent_engine.context import require_child
from ...agent_engine.sandbox import SandboxError, run_command

from .contracts import ReleaseResult, ReleaseRuntime, ReleaseTask


async def execute(task: ReleaseTask, runtime: ReleaseRuntime) -> ReleaseResult:
    require_child(f"release:{task.action}")
    box, commands = runtime.box, runtime.commands

    async def run(name: str, argv: list[str]) -> str:
        return await run_command(box, name, argv, runtime.clean, runtime.record)

    # 独立任务仅交付补丁，不产生可供工作台发布的版本凭据。
    if task.entry == "agent_task" and task.action == "regression":
        return ReleaseResult(await run("回归测试", commands.regression))
    if task.entry != "workbench" or task.action not in ("regression", "deploy"):
        raise SandboxError("当前入口不允许执行该动作")

    tree = runtime.read_tree
    if tree is None or not task.commit:
        raise SandboxError('缺少代码树校验能力或提交版本')
    current = await tree(box, task.commit)
    if not current or current != task.tree or current != task.unit_tree:
        raise SandboxError("当前代码尚未通过单元测试，请重新开发和自测")
    if task.action == "regression":
        summary = await run("回归测试", commands.regression)
        if await tree(box, task.commit) != current:
            raise SandboxError("回归测试改变了代码，禁止发布")
        return ReleaseResult(summary, current)

    if task.tested_tree != current:
        raise SandboxError("待发布版本与回归测试版本不符")
    if (not task.repo_id or commands.repo_id != task.repo_id or not commands.target
            or commands.target != task.target or not commands.deploy or not commands.health):
        raise SandboxError("请配置项目允许发布的仓库、目标、部署命令和健康检查")
    await run("部署", commands.deploy)
    await run("发布后健康检查", commands.health)
    return ReleaseResult("部署和健康检查通过")
