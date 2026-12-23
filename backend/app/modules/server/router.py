"""服务器管理，沿用业务页面登录权限。"""
from fastapi import HTTPException, Request, APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import ok
from app.modules.auth.router import require_user
from app.shared.ssh import SshTestResult
from app.modules.server.schemas import (
    ServerCreate, ServerUpdate, StatusUpdate,
    SshTestById, SshTestForm,
)
from app.modules.server.service import ServerConfigService
from app.infrastructure.ssh.client import check_password
from app.core.credentials import decrypt
from pydantic import ValidationError

router = APIRouter(tags=['servers'])
servers = ServerConfigService()


def resolve_target(
    body: SshTestById | SshTestForm, db: Session, servers: ServerConfigService,
) -> SshTestForm | SshTestResult:
    """按 ID 测试时地址、账号和密码必须来自同一条记录，禁止混用外部地址与已保存密码。"""
    if isinstance(body, SshTestForm):
        return body
    try:
        row = servers.repo.get(db, body.id)
        if row is None:
            return SshTestResult(code='INTERNAL', message='服务器不存在')
        return SshTestForm(
            host=row.host, port=row.port, username=row.account,
            password=decrypt(servers.config, row.credential),
        )
    except ValidationError:
        return SshTestResult(code='INVALID_PARAM')
    except Exception:
        # 数据库和解密异常可能包含敏感信息，只对外提供固定结果。
        return SshTestResult(code='INTERNAL')


def ssh_target(body: SshTestById | SshTestForm, db: Session = Depends(get_db)):
    # 在同步依赖中读完配置并归还数据库连接，网络等待期间不占用连接池。
    try:
        return resolve_target(body, db, servers)
    finally:
        db.close()


@router.post('/server/sshTest', response_model=SshTestResult, response_model_exclude_none=True,
             summary='使用已保存服务器或当前表单测试 SSH 密码登录')
async def ssh_test(response: Response, target=Depends(ssh_target)):
    response.headers['Cache-Control'] = 'no-store'
    if isinstance(target, SshTestResult):
        return target
    return await check_password(target)


@router.get('/sandbox-servers')
def list_servers(keyword: str | None = Query(None, max_length=128), status: int | None = Query(None, ge=0, le=1),
                 page: int = Query(1, ge=1), page_size: int = Query(20, alias='pageSize', ge=1, le=100), db: Session = Depends(get_db)):
    return ok(servers.list(db, keyword, status, page, page_size))


@router.get('/sandbox-servers/options')
def server_options(db: Session = Depends(get_db)):
    return ok({'items': servers.options(db)})


def require_reveal(request: Request, user=Depends(require_user)):
    scope = getattr(request.state, 'access', None)
    if user.role != 'admin' and (scope is None or not scope.allows('server.reveal')):
        raise HTTPException(403, '无权查看服务器凭证')


@router.post('/sandbox-servers/{record_id}/credential/reveal', dependencies=[Depends(require_reveal)])
def reveal_server_credential(record_id: int, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return ok({'credential': servers.reveal_credential(db, record_id)})


@router.post('/sandbox-servers', status_code=201)
def create_server(body: ServerCreate, actor=Depends(require_user), db: Session = Depends(get_db)):
    return ok(servers.save(db, body, actor))


@router.put('/sandbox-servers/{record_id}')
def update_server(record_id: int, body: ServerUpdate, actor=Depends(require_user), db: Session = Depends(get_db)):
    return ok(servers.save(db, body, actor, record_id))


@router.patch('/sandbox-servers/{record_id}/status')
def server_status(record_id: int, body: StatusUpdate, actor=Depends(require_user), db: Session = Depends(get_db)):
    return ok(servers.status(db, record_id, body.status, actor))


@router.delete('/sandbox-servers/{record_id}', status_code=204)
def delete_server(record_id: int, db: Session = Depends(get_db)):
    servers.remove(db, record_id)
    return Response(status_code=204)


def ssh_validation_error(errors):
    result = SshTestResult(code='INVALID_PARAM')
    return JSONResponse(content=result.model_dump(exclude_none=True), headers={'Cache-Control': 'no-store'})
