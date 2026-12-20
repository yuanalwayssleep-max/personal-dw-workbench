from __future__ import annotations

from datetime import datetime, timedelta
import re
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import func, inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app.models.company import Company
from app.models.project import WorkspaceProject
from app.models.requirement import Requirement, RequirementNode, RequirementOutputVersion, RequirementEvent
from app.models.warehouse_model import WarehouseModel, WarehouseModelProjectLink
from app.models.model_code_logic import ModelCodeLogic
from app.models.knowledge import KnowledgeStandard, StandardProjectLink, BusinessGlossary, GlossaryProjectLink, MetricDefinition, MetricProjectLink
from app.schemas.requirement import RequirementCreate, RequirementCommand, RequirementUpdate
from app.services.requirement_templates import CODES, FLOW_CODES, PROPOSAL_CODE, TEMPLATE_MAP, render_document, normalize_sections


def serialize(row):
    return {column.key: getattr(row, column.key) for column in inspect(type(row)).columns}


GENERATION_TIMEOUT = 180


def generation_summary(event):
    if event is None:
        return None
    details = dict(event.details)
    if details.get('status') == 'running' and event.created_at < datetime.utcnow() - timedelta(seconds=GENERATION_TIMEOUT + 10):
        details.update(status='failed', message='上次生成已超时或服务中断，可重新生成。')
    return {'id': event.id, 'node_code': event.node_code, 'created_at': event.created_at, **details}



class RequirementService:
    def get(self, db: Session, requirement_id: int, lock=False, include_deleted=False) -> Requirement:
        stmt = select(Requirement).where(Requirement.id == requirement_id)
        if not include_deleted:
            stmt = stmt.where(Requirement.deleted_at.is_(None))
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = db.scalar(stmt)
        if row is None:
            raise HTTPException(404, '需求不存在')
        return row

    def nodes(self, db, requirement_id):
        return list(db.scalars(select(RequirementNode).where(RequirementNode.requirement_id == requirement_id).order_by(RequirementNode.sort_order)))

    def summary(self, db, req):
        company = db.get(Company, req.company_id)
        project = db.get(WorkspaceProject, req.project_id)
        return {
            'id': req.id, 'number': f'REQ-{req.id:06d}', 'title': req.title, 'owner': req.owner,
            'category': req.category,
            'company_id': req.company_id, 'company_name': company.company_name,
            'project_id': req.project_id, 'project_name': project.project_name,
            'status': req.status, 'current_node': req.current_node, 'revision': req.revision,
            'due_date': req.due_date, 'created_at': req.created_at, 'updated_at': req.updated_at,
        }

    def detail(self, db, requirement_id):
        req = self.get(db, requirement_id)
        result = {**self.summary(db, req), 'background': req.background, 'idea': req.idea, 'nodes': []}
        pipeline = db.scalar(select(RequirementEvent).where(RequirementEvent.requirement_id == req.id,
            RequirementEvent.event_type == 'pipeline').order_by(RequirementEvent.id.desc()).limit(1))
        result['pipeline'] = {**pipeline.details, 'id': pipeline.id} if pipeline else None
        if pipeline and pipeline.details.get('status') == 'running' and pipeline.created_at < datetime.utcnow() - timedelta(seconds=GENERATION_TIMEOUT * 3 + 60):
            result['pipeline'].update(status='failed', message='自动设计任务已超时或中断，请重新提交需求提示词。')
        for node in self.nodes(db, req.id):
            data = serialize(node)
            data.pop('approved_output_version_id', None)  # 旧审批指针仅保留在数据库历史中。
            data['draft_sections'] = normalize_sections(node.node_code, node.draft_sections)
            version = db.get(RequirementOutputVersion, node.current_output_version_id) if node.current_output_version_id else None
            data['current_version'] = serialize(version) if version else None
            latest_generation = db.scalar(select(RequirementEvent).where(
                RequirementEvent.requirement_id == req.id, RequirementEvent.node_code == node.node_code,
                RequirementEvent.event_type == 'generate').order_by(RequirementEvent.id.desc()).limit(1))
            data['generation'] = generation_summary(latest_generation)
            result['nodes'].append(data)
        if pipeline and any(n['generation'] and n['generation'].get('advice')
                and n['generation']['id'] > pipeline.id for n in result['nodes']):
            result['pipeline'] = None
        return result

    def list(self, db, company_name, project_id, keyword, status, node, page, page_size, category=None):
        stmt = select(Requirement).join(Company, Company.id == Requirement.company_id)
        stmt = stmt.where(Company.company_name == company_name, Requirement.deleted_at.is_(None))
        if category:
            stmt = stmt.where(Requirement.category == category)
        if project_id:
            stmt = stmt.where(Requirement.project_id == project_id)
        if keyword:
            term = keyword.strip()
            stmt = stmt.where(Requirement.title.icontains(term, autoescape=True))
        if status:
            stmt = stmt.where(Requirement.status == status)
        if node:
            stmt = stmt.where(Requirement.current_node == node)
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        completed_total = db.scalar(select(func.count()).select_from(
            stmt.where(Requirement.status.in_(['completed', 'archived'])).subquery()))
        rows = db.scalars(stmt.order_by(Requirement.updated_at.desc(), Requirement.id.desc()).offset((page-1)*page_size).limit(page_size))
        return {'items': [self.summary(db, row) for row in rows], 'total': total,
            'completed_total': completed_total, 'page': page, 'page_size': page_size}

    def create(self, db, payload: RequirementCreate):
        req, _ = self.get_or_create(db, payload)
        db.commit()
        return self.detail(db, req.id)

    def get_or_create(self, db, payload: RequirementCreate) -> tuple[Requirement, bool]:
        """创建需求和节点，由调用方在同一事务内决定是否启动设计。"""
        data = payload.model_dump(mode='json')
        company = db.scalar(select(Company).where(Company.company_name == payload.company_name))
        project = db.get(WorkspaceProject, payload.project_id)
        if not company or not project or project.company_id != company.id:
            raise HTTPException(400, '请选择当前公司下有效的项目')
        # 并发重试时，只有实际插入需求的请求可以创建节点和调度任务。
        stmt = insert(Requirement).values(
            company_id=company.id, project_id=project.id, title=payload.title, owner=payload.owner.strip() or "需求发起人",
            background=payload.background, idea=payload.idea, due_date=data['due_date'], category=payload.category,
            create_key=payload.idempotency_key, create_payload=data,
        ).on_conflict_do_nothing(index_elements=[Requirement.create_key]).returning(Requirement)
        req = db.scalar(stmt)
        if req is None:
            existing = db.scalar(select(Requirement).where(Requirement.create_key == payload.idempotency_key))
            if existing.create_payload != data:
                raise HTTPException(409, '幂等标识已用于其他创建内容')
            return existing, False
        for index, code in enumerate(FLOW_CODES):
            db.add(RequirementNode(requirement_id=req.id, node_code=code, sort_order=index+1,
                status='idle',
                input_snapshot={'idea': req.idea, 'background': req.background, 'documents': []} if index == 0 else {},
                draft_sections={'prompt': req.idea} if index == 0 and req.idea else {}, resource_snapshot=[]))
        db.add(RequirementEvent(requirement_id=req.id, event_type='created', operator=req.owner,
            details={'title': req.title}, idempotency_key=payload.idempotency_key, request_payload=data))
        db.flush()
        return req, True

    def current_inputs(self, db, req, code):
        if code == PROPOSAL_CODE:
            return {'idea': req.idea, 'background': req.background, 'documents': []}
        needed = FLOW_CODES[:FLOW_CODES.index(code)]
        nodes = {n.node_code: n for n in self.nodes(db, req.id)}
        documents = []
        for source in needed:
            node = nodes[source]
            if node.status != 'completed' or not node.current_output_version_id:
                raise HTTPException(409, '前置节点尚未完成，请先更新前置节点')
            version = db.get(RequirementOutputVersion, node.current_output_version_id)
            if version is None or version.node_id != node.id:
                raise HTTPException(409, '前置文档版本不一致')
            expected = {key: nodes[key].current_output_version_id for key in FLOW_CODES[:FLOW_CODES.index(source)]}
            if nodes[PROPOSAL_CODE].input_snapshot.get('legacy_backfill') and PROPOSAL_CODE not in self.input_ids(version.input_snapshot):
                expected.pop(PROPOSAL_CODE, None)
            if source != PROPOSAL_CODE and self.input_ids(version.input_snapshot) != expected:
                raise HTTPException(409, '上游文档版本已变化，请从前置节点重新更新')
            documents.append({'node_code': source, 'id': version.id, 'version_no': version.version_no,
                'name': TEMPLATE_MAP[source]['output_name'], 'content': version.content})
        return {'documents': documents}

    @staticmethod
    def input_ids(snapshot):
        return {item['node_code']: item['id'] for item in snapshot.get('documents', [])}

    def resources(self, db, req, refs, previous):
        existing = {(item['kind'], item['id']): item for item in previous}
        out = []
        seen = set()
        mapping = {
            'model': (WarehouseModel, WarehouseModelProjectLink, 'model_id', 'model_code'),
            'standard': (KnowledgeStandard, StandardProjectLink, 'standard_id', 'standard_name'),
            'glossary': (BusinessGlossary, GlossaryProjectLink, 'glossary_id', 'glossary_name'),
            'metric': (MetricDefinition, MetricProjectLink, 'metric_id', 'metric_name'),
        }
        for ref in refs:
            key = ref.kind, ref.id
            if key in seen:
                continue
            seen.add(key)
            if key in existing:
                out.append(existing[key])
                continue
            cls, link, id_col, name_col = mapping[ref.kind]
            row = db.get(cls, ref.id)
            if not row or row.company_id not in (None, req.company_id):
                raise HTTPException(400, '引用资源不存在或不属于当前公司')
            projects = set(db.scalars(select(link.project_id).where(getattr(link, id_col) == ref.id)))
            if (projects and req.project_id not in projects) or (ref.kind == 'model' and req.project_id not in projects):
                raise HTTPException(400, '引用资源不适用于当前项目')
            # 留存使用时的正文与元数据，后续资源编辑不改变历史版本依据。
            content = serialize(row)
            if ref.kind == 'model':
                content['processing_logic'] = db.scalar(select(ModelCodeLogic.processing_logic).where(ModelCodeLogic.model_name == row.model_code))
            # JSON快照中的日期统一为ISO字符串。
            content = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in content.items()}
            out.append({'kind': ref.kind, 'id': ref.id, 'name': getattr(row, name_col), 'snapshot': content})
        return out

    def ensure_available(self, db, req):
        if req.status == 'archived':
            raise HTTPException(409, '已归档需求只读')
        active = db.scalar(select(RequirementEvent).where(
            RequirementEvent.requirement_id == req.id,
            RequirementEvent.event_type.in_(['pipeline', 'generate']),
            RequirementEvent.details['status'].as_string() == 'running',
            RequirementEvent.created_at > datetime.utcnow() - timedelta(seconds=GENERATION_TIMEOUT * 3 + 60)))
        if active:
            raise HTTPException(409, '需求正在自动执行，请等待完成后再更新')

    def validate_sections(self, code, sections):
        try:
            normalized = normalize_sections(code, sections, strict=True)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if any(len(value) > 100000 for value in sections.values()):
            raise HTTPException(400, '单章节内容不能超过10万字符')
        missing = [part['title'] for part in TEMPLATE_MAP[code]['sections']
            if re.sub(r'[\s。.!！?？…#-]', '', normalized.get(part['key'], '')).lower()
            in ('', '待补充', '待填写', 'todo', 'tbd', '暂无')]
        if missing:
            raise HTTPException(400, '请补全章节：' + '、'.join(missing))
        return normalized

    def write_version(self, db, req, node, sections, inputs, operator):
        version = RequirementOutputVersion(
            node_id=node.id,
            version_no=(db.scalar(select(func.max(RequirementOutputVersion.version_no)).where(
                RequirementOutputVersion.node_id == node.id)) or 0) + 1,
            sections=sections, content=render_document(node.node_code, sections),
            input_snapshot=inputs, resource_snapshot=node.resource_snapshot,
            supplementary_materials=node.supplementary_materials, created_by=operator)
        db.add(version)
        db.flush()
        node.draft_sections = sections
        node.input_snapshot = inputs
        node.current_output_version_id = version.id
        node.status = 'completed'
        return version

    def update_node(self, db, req, code, payload: RequirementUpdate):
        if req.revision != payload.expected_revision:
            raise HTTPException(409, '需求版本已变化，请保留本地修改并重新加载')
        self.ensure_available(db, req)
        node = next(n for n in self.nodes(db, req.id) if n.node_code == code)
        if node.current_output_version_id != payload.output_version_id:
            raise HTTPException(409, '文档版本已变化，请重新加载')
        sections = self.validate_sections(code, payload.sections)
        inputs = self.current_inputs(db, req, code)
        node.supplementary_materials = payload.supplementary_materials
        node.resource_snapshot = self.resources(db, req, payload.resources, node.resource_snapshot)
        version = self.write_version(db, req, node, sections, inputs, payload.operator)
        if code == PROPOSAL_CODE:
            req.idea = sections['prompt']
        following = self.nodes(db, req.id)[node.sort_order:]
        for later in following:
            later.status = 'queued'
        req.revision += 1
        req.updated_at = datetime.utcnow()
        # 节点完成不等于需求完成；只有归档操作可以将需求标记为 completed。
        req.status = 'running' if following else 'idle'
        req.current_node = following[0].node_code if following else code
        db.add(RequirementEvent(requirement_id=req.id, node_code=code, event_type='update',
            operator=payload.operator, idempotency_key=uuid4().hex,
            request_payload=payload.model_dump(mode='json'),
            details={'version_id': version.id, 'following': [n.node_code for n in following]}))
        db.flush()
        return following

    def command(self, db, requirement_id, code, action, payload: RequirementCommand, *, commit=True):
        if action not in ('rename', 'delete', 'metadata', 'archive'):
            raise HTTPException(400, '仅支持更新节点文本，旧审批操作已移除')
        req = self.get(db, requirement_id, lock=True, include_deleted=action == 'delete')
        data = payload.model_dump(mode='json')
        previous = db.scalar(select(RequirementEvent).where(
            RequirementEvent.requirement_id == req.id, RequirementEvent.idempotency_key == payload.idempotency_key))
        if previous:
            if previous.request_payload != data or previous.event_type != action:
                raise HTTPException(409, '幂等标识已用于其他操作')
            return {'id': req.id, 'deleted': True} if action == 'delete' else self.detail(db, req.id)
        if req.deleted_at:
            raise HTTPException(404, '需求已删除')
        if req.revision != payload.expected_revision:
            raise HTTPException(409, '需求已被其他页面修改，请重新加载')
        if req.status == 'archived' and action not in ('rename', 'delete'):
            raise HTTPException(409, '已归档需求只读')
        # 已归档需求仍可改名和软删除；其他需求在后台运行时禁止并发写入。
        if req.status != 'archived':
            self.ensure_available(db, req)
        details = {}
        if action == 'rename':
            details = {'previous_title': req.title, 'title': payload.title}
            req.title = payload.title
        elif action == 'delete':
            req.deleted_at = datetime.utcnow()
            details = {'title': req.title, 'soft_delete': True}
        elif action == 'metadata':
            req.title, req.owner = payload.title, payload.owner
            req.due_date = data['due_date']
        elif action == 'archive':
            details = {'previous_status': req.status, 'status': 'completed'}
            req.status = 'completed'
        req.revision += 1
        req.updated_at = datetime.utcnow()
        db.add(RequirementEvent(requirement_id=req.id, node_code=code, event_type=action,
            operator=payload.operator, details=details, idempotency_key=payload.idempotency_key, request_payload=data))
        if commit:
            db.commit()
        else:
            db.flush()
        return {'id': req.id, 'deleted': True} if action == 'delete' else self.detail(db, req.id)

    def versions(self, db, requirement_id, code):
        self.get(db, requirement_id)
        node = db.scalar(select(RequirementNode).where(RequirementNode.requirement_id == requirement_id,
            RequirementNode.node_code == code))
        return [dict(id=v.id, version_no=v.version_no, created_by=v.created_by, created_at=v.created_at)
            for v in db.scalars(select(RequirementOutputVersion).where(
                RequirementOutputVersion.node_id == node.id).order_by(RequirementOutputVersion.version_no.desc()))]

    def version(self, db, requirement_id, version_id):
        self.get(db, requirement_id)
        row = db.scalar(select(RequirementOutputVersion).join(RequirementNode, RequirementNode.id == RequirementOutputVersion.node_id)
            .where(RequirementNode.requirement_id == requirement_id, RequirementOutputVersion.id == version_id))
        if row is None:
            raise HTTPException(404, '文档版本不存在')
        return serialize(row)

    def events(self, db, requirement_id):
        self.get(db, requirement_id)
        return [{key: value for key, value in serialize(row).items() if key != 'request_payload'}
            for row in db.scalars(select(RequirementEvent).where(
                RequirementEvent.requirement_id == requirement_id).order_by(RequirementEvent.id.desc()))]
