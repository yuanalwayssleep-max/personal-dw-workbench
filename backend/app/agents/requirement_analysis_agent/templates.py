"""文档章节模板；旧检查项仅兼容历史数据。"""
import re
from typing import TypedDict


def section(key: str, title: str, hint: str) -> "Section":
    return {"key": key, "title": title, "hint": hint}


class Section(TypedDict):
    key: str
    title: str
    hint: str


class BaseTemplate(TypedDict):
    code: str
    name: str
    output_name: str
    input_label: str
    sections: list[Section]
    checks: dict[str, str]


class Template(BaseTemplate):
    version: int


LEGACY_TEMPLATES: list[BaseTemplate] = [
    {
        "code": "product_design", "name": "产品设计", "output_name": "产品设计文档",
        "input_label": "需求想法", "sections": [
            section("background", "背景与问题", "描述现状、痛点与提出原因。"),
            section("goals", "业务目标", "说明使用对象、目标与预期改善。"),
            section("scope", "需求范围", "用PR-001等编号列出需求，明确不包含的内容。"),
            section("workflow", "业务流程", "记录操作顺序、输入输出与异常分支。"),
            section("interaction", "页面与交互", "字段、按钮、空态和错误态；无页面请说明原因。"),
            section("definitions", "指标与口径", "统计范围、时间、退款与去重规则；不涉及时说明原因。"),
            section("outcomes", "预期业务结果", "描述业务上希望达到的可观察结果。"),
            section("questions", "待确认事项", "列出问题及处理结论；无未决项写“无”。"),
        ],
        "checks": {"scope_clear": "目标与范围明确", "definitions_confirmed": "关键口径已确认", "no_blockers": "阻塞性问题已解决"},
    },
    {
        "code": "technical_solution", "name": "技术方案设计", "output_name": "技术方案文档",
        "input_label": "最新产品设计文档", "sections": [
            section("mapping", "产品需求与方案映射", "用TD-001等编号对应产品需求PR编号。"),
            section("impact", "现状与影响分析", "涉及的页面、服务、模型和上下游依赖。"),
            section("models", "数据来源与模型设计", "来源、目标、分层、粒度、字段与关联键。"),
            section("schema", "表结构方案", "字段、约束、索引和迁移设计；无变更说明原因。"),
            section("apis", "接口方案", "方法、路径、请求、响应与错误；无接口变更说明原因。"),
            section("processing", "数据加工方案", "过滤、关联、聚合、去重、增量与补数；不涉及说明原因。"),
            section("dependencies", "调度与依赖", "执行顺序、周期与数据到齐条件；不涉及说明原因。"),
            section("quality", "技术约束与质量目标", "指标、阈值和适用条件，避免只写性能良好。"),
            section("risks", "风险与应对", "风险、限制、应对方案；无阻塞问题需明确。"),
        ],
        "checks": {"requirements_covered": "覆盖全部产品需求", "design_consistent": "粒度口径与方案一致", "no_blockers": "质量目标明确且无阻塞问题"},
    },
    {
        "code": "acceptance_criteria", "name": "验收标准设计", "output_name": "验收标准文档",
        "input_label": "最新产品设计文档 + 技术方案文档", "sections": [
            section("basis", "文档依据与范围", "写明输入版本、包含与排除的验收范围。"),
            section("preparation", "验收准备", "约定环境、数据样本、账号和准备步骤。"),
            section("functional", "功能验收标准", "按PR编号说明场景、预期行为与通过条件。"),
            section("data", "数据与口径标准", "粒度、空值、重复、精度、边界和容差；不涉及说明原因。"),
            section("api_errors", "接口与异常标准", "参数错误、空数据与依赖异常；不涉及说明原因。"),
            section("nonfunctional", "非功能标准", "性能/兼容性阈值、测量条件和方法；不涉及说明原因。"),
            section("items", "验收条目明细", "AC-001：来源PR/TD、前置条件、步骤、预期、判定及证据要求；不填实际执行结果。"),
            section("coverage", "覆盖关系", "产品需求PR → 技术方案TD → 验收条目AC，检查遗漏。"),
            section("completion", "完成条件与待确认项", "必满足项、允许偏差、例外处理及未决项结论。"),
        ],
        "checks": {"requirements_covered": "产品与技术要求均已覆盖", "criteria_measurable": "验证方法与判定条件明确", "input_versions_consistent": "两份输入版本一致，无未决冲突"},
    },
]
# 新文档统一使用精简版；旧模板仅用于读取已有草稿和Checkpoint。
TEMPLATE_VERSION = 2
TEMPLATES: list[Template] = [
    {
        "code": "product_design", "name": "产品设计", "output_name": "产品设计文档",
        "version": TEMPLATE_VERSION, "input_label": "需求想法",
        "sections": [
            section("goals", "需求目标", "简要说明要解决什么问题、期望达到什么结果。"),
            section("scope", "需求范围", "列出本次要实现的功能和明确不做的内容，待确认问题就地标注。"),
            section("workflow", "功能流程", "说明用户如何操作、页面如何响应，包含关键异常情况。"),
        ],
        "checks": {"scope_clear": "目标与范围明确", "definitions_confirmed": "关键口径已确认", "no_blockers": "阻塞性问题已解决"},
    },
    {
        "code": "technical_solution", "name": "技术方案设计", "output_name": "技术方案文档",
        "version": TEMPLATE_VERSION, "input_label": "最新产品设计文档",
        "sections": [
            section("solution", "实现方案", "简要说明整体实现思路、涉及哪些前后端模块。"),
            section("data_design", "数据与接口设计", "说明涉及的表、字段、加工逻辑和接口；无变更时简要说明。"),
            section("risks", "影响与风险", "说明对现有功能的影响、主要风险和待确认问题。"),
        ],
        "checks": {"requirements_covered": "覆盖全部产品需求", "design_consistent": "粒度口径与方案一致", "no_blockers": "质量目标明确且无阻塞问题"},
    },
    {
        "code": "acceptance_criteria", "name": "验收标准设计", "output_name": "验收标准文档",
        "version": TEMPLATE_VERSION, "input_label": "最新产品设计文档 + 技术方案文档",
        "sections": [
            section("preparation", "验收范围与准备", "简要说明验收哪些功能、需要准备什么环境和数据。"),
            section("items", "验收条目", "仅用四列表格：编号、验收项、操作步骤、预期结果。编号如AC-001，不填实际执行结果。"),
            section("completion", "通过标准", "说明满足哪些条件才算完成、哪些问题不能放行。"),
        ],
        "checks": {"requirements_covered": "产品与技术要求均已覆盖", "criteria_measurable": "验证方法与判定条件明确", "input_versions_consistent": "两份输入版本一致，无未决冲突"},
    },
]
CODES = [item['code'] for item in TEMPLATES]
PROPOSAL_CODE = 'requirement_proposal'
PROPOSAL_TEMPLATE: Template = {
    'code': PROPOSAL_CODE, 'name': '需求提出', 'output_name': '需求提示词',
    'version': TEMPLATE_VERSION, 'input_label': '需求想法',
    'sections': [section('prompt', '需求提示词', '描述希望实现的功能、业务背景和约束，更新后自动执行后续三个设计节点。')],
    'checks': {},
}
FLOW_CODES = [PROPOSAL_CODE, *CODES]
FLOW_TEMPLATES = [PROPOSAL_TEMPLATE, *TEMPLATES]
TEMPLATE_MAP = {item['code']: item for item in TEMPLATES}
TEMPLATE_MAP[PROPOSAL_CODE] = PROPOSAL_TEMPLATE
LEGACY_MAP = {item['code']: item for item in LEGACY_TEMPLATES}

# 同名字段沿用原值，其余旧章节合并至对应精简章节，不改写已提交历史正文。
LEGACY_GROUPS = {
    "product_design": {
        "goals": ["background", "goals", "outcomes"],
        "scope": ["scope", "definitions", "questions"],
        "workflow": ["workflow", "interaction"],
    },
    "technical_solution": {
        "solution": ["solution", "mapping", "dependencies"],
        "data_design": ["data_design", "models", "schema", "apis", "processing"],
        "risks": ["risks", "impact", "quality"],
    },
    "acceptance_criteria": {
        "preparation": ["basis", "preparation"],
        "items": ["items", "functional", "data", "api_errors", "nonfunctional", "coverage"],
        "completion": ["completion"],
    },
}


def normalize_sections(code: str, sections: dict[str, str], *, strict=False) -> dict[str, str]:
    if code == PROPOSAL_CODE:
        if strict and set(sections) - {'prompt'}:
            raise ValueError('需求提出仅支持需求提示词章节')
        return {'prompt': sections['prompt']} if sections.get('prompt', '').strip() else {}
    titles = {part['key']: part['title'] for part in LEGACY_MAP[code]['sections']}
    groups = LEGACY_GROUPS[code]
    known = {key for keys in groups.values() for key in keys}
    unknown = set(sections) - known
    if unknown and strict:
        raise ValueError("存在不属于当前文档的章节")
    result = {}
    for target, keys in groups.items():
        parts = [(key, sections[key]) for key in keys if sections.get(key, '').strip()]
        if parts:
            result[target] = parts[0][1] if len(parts) == 1 else '\n\n'.join(
                f"**{titles.get(key, key)}**\n\n{value}" for key, value in parts
            )
    if unknown:
        target = next(reversed(groups))
        extra = '\n\n'.join(f"**{key}**\n\n{sections[key]}" for key in sections if key in unknown)
        result[target] = '\n\n'.join(filter(None, [result.get(target, ''), extra]))
    return result


def incomplete_sections(code: str, sections: dict[str, str]) -> list[str]:
    """主 Agent 审核与业务版本保存共用正文完整性规则。"""
    return [part['title'] for part in TEMPLATE_MAP[code]['sections']
            if re.sub(r'[\s。.!！?？…#-]', '', sections.get(part['key'], '')).lower()
            in ('', '待补充', '待填写', 'todo', 'tbd', '暂无')]


def render_document(code: str, sections: dict[str, str]) -> str:
    template = TEMPLATE_MAP[code]
    normalized = normalize_sections(code, sections)
    return '# ' + template['output_name'] + '\n\n' + '\n\n'.join(
        '## ' + part['title'] + '\n\n' + normalized.get(part['key'], '')
        for part in template['sections']
    ) + '\n'
