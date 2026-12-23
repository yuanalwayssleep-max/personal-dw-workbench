"""预览与保存共用同一份 Compose 渲染结果。变量值只经 SSH 标准输入传递。"""
from dataclasses import dataclass, field
from hashlib import sha256
import re
from secrets import token_urlsafe
import shlex

from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import select
import yaml

from app.modules.image.models import DockerImage
from app.modules.sandbox.schemas import ImageSelection, SandboxConfig, ServiceConfig

PASSWORD_KEYS = {'postgres': 'POSTGRES_PASSWORD', 'mysql': 'MYSQL_ROOT_PASSWORD', 'mariadb': 'MARIADB_ROOT_PASSWORD'}
NATIVE_SERVICES = {*PASSWORD_KEYS, 'redis', 'nginx'}


@dataclass
class Recipe:
    content: str
    services: list[dict]
    values: dict[str, str | None] = field(repr=False)


def development_services(image_ids, images, preview):
    used = set()
    for image_id in image_ids:
        repository, tag = images[image_id].rsplit(':', 1)
        kind = repository.rsplit('/', 1)[-1]
        base = re.sub('[^a-z0-9_-]', '-', kind)[:58]
        if not base[0].isalpha():
            base = 'dev-' + base
        name = base
        suffix = 2
        while name in used:
            name = f'{base[:58]}-{suffix}'
            suffix += 1
        used.add(name)
        item = ServiceConfig(serviceName=name, imageId=image_id, serviceType='development')
        if key := PASSWORD_KEYS.get(kind):
            item.environment[key] = SecretStr('preview' if preview else token_urlsafe(24))
            path = '/var/lib/mysql'
            if kind == 'postgres':
                major = re.match(r'[0-9]+', tag)
                path = '/var/lib/postgresql/data' if major and int(major[0]) < 18 else '/var/lib/postgresql'
            item.volumes = [f'{name}:{path}']
        yield item


def render(db, body: SandboxConfig | ImageSelection, previous=None, *, preview=False) -> Recipe:
    quick = isinstance(body, ImageSelection)
    ids = set(body.imageIds) if quick else {item.imageId for item in body.services}
    images = {row.id: f'{row.repository}:{row.tag}' for row in db.scalars(select(DockerImage).where(
        DockerImage.server_id == body.serverId, DockerImage.id.in_(ids)))}
    if ids != images.keys() or any(not re.fullmatch(r'[a-z0-9][a-z0-9._:/-]*:[\w.-]+', name, re.ASCII)
                                  for name in images.values()):
        raise HTTPException(409, '镜像已失效或不属于所选服务器，请刷新后重新选择')
    services, volumes, values, records = {}, {}, {}, []
    items = development_services(body.imageIds, images, preview) if quick else body.services
    for order, item in enumerate(items):
        name = item.serviceName
        image = images[item.imageId]
        repository = image.rsplit(':', 1)[0]
        # 数据库和网络服务也标为开发用途，但必须保留镜像的原生启动命令。
        dev = item.serviceType == 'development' and repository.rsplit('/', 1)[-1] not in NATIVE_SERVICES
        directory = item.workingDir or ('/workspace' if dev else '')
        command = item.command or ('sleep infinity' if dev else '')
        mounts = item.volumes or (['workspace:' + directory] if dev else [])
        config = services[name] = dict(image=image, pull_policy='never')
        if dev and (repository == 'alpine/git' or repository.endswith('/alpine/git')):
            config['entrypoint'] = []
        if directory:
            config['working_dir'] = directory
        if command:
            config['command'] = [part.replace('$', '$$') for part in shlex.split(command)]
        if item.ports:
            config['ports'] = item.ports
        if mounts:
            config['volumes'] = mounts
            for mount in mounts:
                volumes[mount.split(':')[0]] = {}
        refs = {}
        for key, secret in item.environment.items():
            ref = 'WB_' + sha256(f'{name}:{key}'.encode()).hexdigest()[:16].upper()
            if secret is None and (previous or {}).get(name, {}).get(key) != ref:
                raise HTTPException(400, f'请填写 {name} 的 {key} 变量值')
            refs[key] = ref
            values[ref] = secret.get_secret_value() if secret is not None else None
        if refs:
            config['environment'] = {key: '$' + '{' + ref + '?missing}' for key, ref in refs.items()}
        records.append(dict(service_name=name, service_type=item.serviceType, image_id=item.imageId,
                            image_name=image, working_dir=directory, command=command,
                            volumes=mounts, ports=item.ports, environment=refs, sort_order=order))
    spec = {'services': services}
    if volumes:
        spec['volumes'] = volumes
    content = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=4096)
    return Recipe(content, records, values)
