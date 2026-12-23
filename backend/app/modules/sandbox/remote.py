"""通过纳管 SSH 连接执行固定 Compose 操作。远端错误不得暴露文件内容和环境变量。"""
import asyncio
from base64 import b64encode
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import re
import shlex

from fastapi import HTTPException

from app.infrastructure.docker import client as docker
from app.infrastructure.docker.compose import CHECK, PREAMBLE

# 固定命令由后端维护，项目和配置文件统一由 compose() 指定。
START = 'compose up -d --pull never --no-build --remove-orphans >&2\n'
STOP = 'compose stop >&2\n'
DESTROY = 'compose down --remove-orphans -v\n'

MANAGED_FILES = """
# 编辑与销毁只接管工作台写入的两个文件。
for entry in ./* ./.[!.]* ./..?*; do
    case "$entry" in ./compose.yaml|./.env) continue ;; esac
    if test -e "$entry" || test -L "$entry"; then exit 47; fi
done
"""
IDLE = MANAGED_FILES + """
active=$(docker ps -q --filter "label=com.docker.compose.project=$project")
test -z "$active" || exit 43
"""
# 临时文件与正式目录在同一文件系统，校验通过后才切换。保留上一版直到数据库提交。
STAGE = """
tmp=$(mktemp -d "./.$project.XXXXXXXX")
trap 'rm -f "$tmp/compose.yaml" "$tmp/.env"; rmdir "$tmp" 2>/dev/null || true' EXIT
IFS= read -r encoded
printf '%s' "$encoded" | base64 -d > "$tmp/compose.yaml"
cat > "$tmp/.env"
for key in $keep; do
    grep -E "^$key=" "$project/.env" >> "$tmp/.env" || exit 44
done
(cd "$tmp" && compose config -q) || exit 45
if test -n "$expected"; then
    test ! -e "$project.old" && test ! -L "$project.old" || exit 41
    mv "$project" "$project.old"
else
    test ! -e "$project" || exit 41
fi
if ! mv "$tmp" "$project"; then
    if test -n "$expected"; then mv "$project.old" "$project"; fi
    exit 46
fi
trap - EXIT
"""
MESSAGES = {
    41: '沙箱配置已在服务器上变化或目录冲突，请核对文件',
    42: '服务器上找不到沙箱目录，请核对服务器和账号',
    43: '沙箱仍有运行中的容器，请先停止并刷新状态',
    44: '服务器缺少原环境变量，请重新填写',
    45: 'Compose 配置校验失败，请检查服务参数和 Docker Compose v2',
    46: '配置保存失败，请检查服务器目录写入权限',
    47: '沙箱目录包含其他文件，请移出后重试',
}


@asynccontextmanager
async def connection(server):
    try:
        async with asyncio.timeout(100), docker.connect(server) as ssh:
            yield ssh
    except TimeoutError:
        raise HTTPException(504, '服务器操作超时，请刷新沙箱状态') from None
    except docker.REMOTE_ERRORS:
        raise HTTPException(502, '无法连接沙箱服务器，请检查 SSH 凭据及主机信任配置') from None


async def run(ssh, project, content, script, *, data='', keep=(), message='操作失败，请检查 Docker Compose v2 和服务器权限'):
    if not re.fullmatch(r'sandbox_[0-9]+_[a-f0-9]{8}', project):
        raise HTTPException(409, '沙箱项目标识无效')
    digest = sha256(content.encode()).hexdigest() if content else ''
    body = f'project={project}\nexpected={digest}\nkeep={shlex.quote(" ".join(keep))}\n' + PREAMBLE + script
    result = await ssh.run(shlex.join(['sh', '-c', body]), input=data, check=False, errors='replace')
    if result.exit_status != 0:
        raise HTTPException(409 if result.exit_status in (41, 42, 43, 47) else 502,
                            MESSAGES.get(result.exit_status, message))
    return result.stdout


async def upload(ssh, project, old_content, recipe):
    data = b64encode(recipe.content.encode()).decode() + '\n'
    data += ''.join(f"{k}='{v}'\n" for k, v in recipe.values.items() if v is not None)
    keep = [k for k, v in recipe.values.items() if v is None]
    before = '(\n' + CHECK + IDLE + ')\n' if old_content else ''
    await run(ssh, project, old_content, before + STAGE, data=data, keep=keep)


async def finalize(ssh, project, content, *, rollback=False, edited=False):
    if not rollback and not edited:
        return
    if rollback:
        script = 'rm -f compose.yaml .env\ncd ..\nrmdir "$project"\n'
        if edited:
            script += 'mv "$project.old" "$project"\n'
    else:
        script = 'cd ..\nrm -f "$project.old/compose.yaml" "$project.old/.env"\nrmdir "$project.old"\n'
    await run(ssh, project, content, CHECK + script)


async def remove(ssh, project, content, *, stop_running=False):
    guard = MANAGED_FILES if stop_running else IDLE
    await run(ssh, project, content, CHECK + guard + DESTROY + """
# 配置编辑可能已移除旧卷声明。仅处理同项目、由 Compose 管理且名称匹配的卷。
volumes=$(docker volume ls -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.volume)
for volume in $volumes; do
    case "$volume" in "${project}_"?*) docker volume rm "$volume" ;; esac
done
rm -f compose.yaml .env
cd ..
rmdir "$project"
""", message='沙箱清理未完成，请检查 Docker 权限和目录内容')


def parse_status(output, names, action="refresh"):
    try:
        # Compose v2 不同版本可能返回数组或逐行 JSON。
        rows = json.loads(output) if output.lstrip().startswith('[') else [
            json.loads(line) for line in output.splitlines() if line.strip()]
        if any(not isinstance(row, dict) or not row.get('Service') or not row.get('State') for row in rows):
            raise ValueError
        known = {row['Service']: row for row in rows}
        items = []
        for name in dict.fromkeys([*names, *known]):
            row = known.get(name, {})
            items.append(dict(serviceName=name, containerName=row.get('Name', ''), state=row.get('State', 'missing'),
                              health=row.get('Health', ''), ports=row.get('Ports') or ', '.join(
                                  f"{p['PublishedPort']}:{p['TargetPort']}" for p in row.get('Publishers') or []
                                  if p.get('PublishedPort') and p.get('TargetPort')), image=row.get('Image', '')))
        if not rows:
            return 'new', items
        if all(row['State'] in ('exited', 'created') for row in rows):
            # 143 和 137 也可能由正常的 docker compose stop 触发。
            if action != 'stop' and any(str(row.get('ExitCode') or 0) not in ('0', '143', '137') for row in rows):
                return 'error', items
            return 'stopped', items
        if set(names) == known.keys() and all(row['State'] == 'running' and row.get('Health') != 'unhealthy' for row in rows):
            return 'running', items
        return 'error', items
    except (ValueError, TypeError):
        raise HTTPException(502, '无法解析 Compose 服务状态，请检查版本') from None


async def operate(ssh, project, content, names, action):
    commands = {
        'start': START,
        'stop': STOP,
        'refresh': '', 'services': '',
    }
    output = await run(ssh, project, content, CHECK + commands[action] + 'compose ps --all --format json\n',
                       message={'start': '启动失败，请检查本地镜像、启动命令和端口占用',
                                'stop': '停止失败，请检查服务器容器状态'}.get(action, '读取服务状态失败，请检查 Docker 权限'))
    return parse_status(output, names, action)
