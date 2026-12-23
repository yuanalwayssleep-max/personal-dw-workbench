"""核对 Agent 执行目标的 Docker 元数据。"""
import re

from app.infrastructure.docker import client as docker

CONTAINER_ID = re.compile(r'[0-9a-f]{64}')
class InspectionError(docker.DockerError):
    """无法判断容器是否存在。"""


async def inspect_container(ssh, ref, template):
    result = await docker.command(ssh, 'inspect', '--type', 'container', '--format', template, '--', ref)
    if result.exit_status == 0:
        return result.stdout.strip().split('|')
    # 只有 Docker 明确报告当前引用不存在时，才允许按缺失处理。
    if re.search(r'(?i:no such (?:container|object)):\s*' + re.escape(ref) + r'\s*$', result.stderr):
        return None
    raise InspectionError('无法核对服务器容器，请检查 Docker 后重试')
