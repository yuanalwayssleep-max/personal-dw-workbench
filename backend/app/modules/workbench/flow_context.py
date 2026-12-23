"""冻结项目绑定与技术方案版本，后台执行不持有业务库连接。"""
from dataclasses import dataclass, field

from fastapi import HTTPException

from app.infrastructure.docker.client import SandboxError
from app.modules.code_repository.models import CodeRepo
from app.modules.code_repository.service import CodeRepoService
from app.infrastructure.docker.project_workspace import ProjectSandbox
from app.modules.sandbox.project_workspace import project_sandbox
from app.modules.workbench.workspace import error
from app.workflow.analysis import valid_document


class FlowFailure(SandboxError):
    """只包含可公开的失败原因。"""


@dataclass(frozen=True)
class FlowContext:
    tech_id: str
    sandbox: ProjectSandbox
    token: str = field(default='', repr=False)


def resolve_context(db, task, config, *, check_only=False):
    tech = next((s for s in task['stages'][0]['steps'] if s['code'] == 'technical'), None)
    doc = tech['attempts'][-1] if tech and tech['status'] == 'completed' and tech['attempts'] else None
    if (not doc or not valid_document(doc)
            or not task.get('project_id') or not task.get('repo_id')):
        raise error(400, 'MISSING_CONTEXT', '需先关联技术方案与项目仓库')
    repo = db.get(CodeRepo, task['repo_id'])
    if not repo or repo.repo_url != task['repo_url'] or repo.default_branch != task['branch']:
        raise error(409, 'REPO_CHANGED', '登记仓库或分支已变化，请重新选择仓库')
    try:
        sandbox = project_sandbox(db, task['project_id'], config)
    except HTTPException as exc:
        raise error(exc.status_code, 'SANDBOX_UNAVAILABLE', exc.detail) from None
    if sandbox.server.id != task.get('dev_server_id'):
        raise error(409, 'SANDBOX_UNAVAILABLE', '任务开发服务器与项目沙箱不匹配，请重新选择开发服务器')
    if sandbox.commands.repo_id != repo.id:
        raise error(409, 'REPO_CHANGED', '仓库与项目配置不匹配')
    token = '' if check_only else CodeRepoService(config).credential(repo)
    return FlowContext(f"doc-technical-{doc['number']}", sandbox, token)
