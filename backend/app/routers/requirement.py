from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy.orm import Session, sessionmaker
from app.core.dependencies import get_requirement_agent
from app.core.database import get_db
from app.core.response import ok
from app.schemas.requirement import NodeCode, RequirementCreate, RequirementCommand, RequirementUpdate, RequirementMetadata
from app.services.requirement_service import RequirementService
from app.services.requirement_templates import FLOW_TEMPLATES
from app.services.requirement_pipeline_service import RequirementPipelineService
from app.services.requirement_generation_service import RequirementGenerationService
from app.schemas.requirement import RequirementAdvice
from app.schemas.requirement import RequirementRename
from typing import Literal

router = APIRouter(prefix='/requirements', tags=['requirement'])
service = RequirementService()
pipeline = RequirementPipelineService()


def schedule_pipeline(background, db, agent, result, event_id):
    if event_id is not None:
        background.add_task(pipeline.run, sessionmaker(bind=db.get_bind(), expire_on_commit=False),
            agent, result['id'], event_id)
    return ok(result)


@router.get('/templates')
def templates():
    return ok({'items': [{key: value for key, value in item.items() if key != 'checks'} for item in FLOW_TEMPLATES]})


@router.get('')
def list_requirements(company_name: str, project_id: str | None = None, keyword: str | None = None,
    status: str | None = None, node: NodeCode | None = None,
    category: Literal['business', 'data', 'technical'] | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return ok(service.list(db, company_name, project_id, keyword, status, node, page, page_size, category))


@router.post('')
def create_requirement(payload: RequirementCreate, background: BackgroundTasks, request: Request,
    db: Session = Depends(get_db)):
    if not payload.idea.strip():
        return ok(service.create(db, payload))
    agent = get_requirement_agent(request)
    result, event_id = pipeline.create_with_prompt(db, payload)
    return schedule_pipeline(background, db, agent, result, event_id)


@router.get('/{requirement_id}')
def get_requirement(requirement_id: int, db: Session = Depends(get_db)):
    return ok(service.detail(db, requirement_id))


@router.put('/{requirement_id}')
def update_metadata(requirement_id: int, payload: RequirementMetadata, db: Session = Depends(get_db)):
    return ok(service.command(db, requirement_id, None, 'metadata', payload))


@router.put('/{requirement_id}/title')
def rename_requirement(requirement_id: int, payload: RequirementRename, db: Session = Depends(get_db)):
    return ok(service.command(db, requirement_id, None, 'rename', payload))


@router.delete('/{requirement_id}')
def delete_requirement(requirement_id: int, expected_revision: int = Query(..., ge=1),
    operator: str = Query(..., min_length=1, max_length=100, pattern=r'\S'),
    idempotency_key: str = Query(..., min_length=1, max_length=100, pattern=r'\S'),
    db: Session = Depends(get_db)):
    payload = RequirementCommand(expected_revision=expected_revision, operator=operator, idempotency_key=idempotency_key)
    return ok(service.command(db, requirement_id, None, 'delete', payload))


@router.get('/{requirement_id}/nodes/{code}')
def get_node(requirement_id: int, code: NodeCode, db: Session = Depends(get_db)):
    result = service.detail(db, requirement_id)
    return ok(next(node for node in result['nodes'] if node['node_code'] == code))


@router.post('/{requirement_id}/nodes/{code}/update')
def update_node(requirement_id: int, code: NodeCode, payload: RequirementUpdate, background: BackgroundTasks,
    db: Session = Depends(get_db), agent=Depends(get_requirement_agent)):
    result, event_id = pipeline.start(db, requirement_id, code, payload)
    return schedule_pipeline(background, db, agent, result, event_id)


@router.post('/{requirement_id}/archive')
def archive(requirement_id: int, payload: RequirementCommand, db: Session = Depends(get_db)):
    return ok(service.command(db, requirement_id, None, 'archive', payload))


@router.post('/{requirement_id}/nodes/{code}/advice')
async def apply_advice(requirement_id: int, code: NodeCode, payload: RequirementAdvice,
    db: Session = Depends(get_db), agent=Depends(get_requirement_agent)):
    return ok(await RequirementGenerationService().generate(db, agent, requirement_id,
        code, payload, advice=True))


@router.get('/{requirement_id}/nodes/{code}/versions')
def versions(requirement_id: int, code: NodeCode, db: Session = Depends(get_db)):
    return ok({'items': service.versions(db, requirement_id, code)})


@router.get('/{requirement_id}/versions/{version_id}')
def version(requirement_id: int, version_id: int, db: Session = Depends(get_db)):
    return ok(service.version(db, requirement_id, version_id))


@router.get('/{requirement_id}/events')
def events(requirement_id: int, db: Session = Depends(get_db)):
    return ok({'items': service.events(db, requirement_id)})
