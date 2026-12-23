"""组装业务路由、鉴权依赖及各模块的错误响应契约。"""
from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute

from app.core.error_handlers import form_fields, form_response, install_error_handlers, validation_list
from app.modules.agent_architecture import router as agent_architecture
from app.modules.image import router as docker_image
from app.modules.workbench import flow_router as dev_flow
from app.modules.workbench import router as development
from app.modules.environment import database_router as env_db_connection
from app.modules.prompt import router as prompt
from app.modules.workbench import workspace_router as requirement_workspace
from app.modules.environment.database_schemas import validation_fields as connection_validation_fields
from app.modules.prompt.schemas import validation_fields as prompt_validation_fields
from app.modules.auth.router import router as auth_router, require_user
from app.modules.code_repository import router as code_repo
from app.modules.company import router as company
from app.modules.dashboard import router as dashboard
from app.modules.dashboard.collector import capture_usage
from app.modules.data_qa import attachment_router, router as data_qa
from app.modules.environment import router as environment
from app.modules.knowledge import router as knowledge
from app.modules.model_log import router as model_log
from app.modules.llm_model import router as llm_model
from app.modules.project import router as project
from app.modules.server import router as server
from app.modules.sandbox import router as sandbox
from app.modules.search import router as search
from app.modules.sql_workspace import router as sql_workspace
from app.modules.warehouse import router as warehouse_model


def register_api(app: FastAPI):
    prefix = "/api/v1"
    app.include_router(auth_router, prefix=prefix)
    resources = {
        'image': (docker_image.router, docker_image.catalog_router),
        'database': (env_db_connection.router,), 'prompt': (prompt.router,),
        'model_log': (model_log.router, agent_architecture.router),
        'llm_model': (llm_model.router,),
        'workbench': (development.router, dev_flow.router, requirement_workspace.router),
        'server': (server.router,),
        'sandbox': (sandbox.router,), 'project': (project.router,), 'company': (company.router,),
        'environment': (environment.router,), 'sql': (sql_workspace.router,),
        'knowledge': (knowledge.router,), 'warehouse': (warehouse_model.router,), 'home': (dashboard.router,),
        'qa': (data_qa.router, attachment_router.router), 'search': (search.router,),
        'repo': (code_repo.router,),
    }
    app.state.resources = {}
    for resource, router in ((key, r) for key, group in resources.items() for r in group):
        for route in router.routes:
            app.state.resources[route.endpoint] = resource
        dependencies = [Depends(require_user)]
        if router in (data_qa.router, development.router, dev_flow.router,
                      requirement_workspace.router):
            dependencies.append(Depends(capture_usage))
        app.include_router(router, prefix=prefix, dependencies=dependencies)

    # 路由级默认规则先登记，个别接口覆盖。各应用实例独立持有映射。
    handlers = {}
    for router, handler in (
        (env_db_connection.router, lambda errors: form_response(connection_validation_fields(errors))),
        (prompt.router, lambda errors: form_response(prompt_validation_fields(errors))),
        (llm_model.router, lambda errors: form_response(form_fields(errors, nested=True))),
        (sandbox.router, lambda errors: form_response(form_fields(errors, nested=True), "请检查沙箱配置")),
        (server.router, lambda errors: form_response(form_fields(errors), '表单校验失败')),
        (code_repo.router, lambda errors: validation_list(errors, status=400)),
    ):
        handlers.update({route.endpoint: handler for route in router.routes if isinstance(route, APIRoute)})
    handlers.update({
        server.ssh_test: server.ssh_validation_error,
        docker_image.pull: docker_image.validation_error,
        docker_image.delete_image: docker_image.delete_validation_error,
        docker_image.layer_detail: docker_image.catalog_validation_error,
        docker_image.list_images: docker_image.catalog_validation_error,
        development.create_task: development.validation_error,
        development.change_server: development.validation_error,
        project.create_project: project.validation_error,
        project.update_project: project.validation_error,
    })
    install_error_handlers(app, handlers)
