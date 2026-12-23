"""开发工作台与需求分析 Agent 的节点映射及文档转换。"""
import re

from .templates import TEMPLATE_MAP, render_document

NODE_CODES = {
    'product': 'product_design',
    'technical': 'technical_solution',
    'acceptance': 'acceptance_criteria',
    'analysis': 'product_design',  # 旧任务允许单独重跑需求分析父节点，结果仅作复核摘要。
}


def analysis_report(node, sections):
    """仅转换已审核的章节，不执行模型调用。"""
    code = NODE_CODES[node]
    document = render_document(code, sections)
    questions = re.findall(r'(?m)^[ \t>*#-]*阻塞信息[*]*[：:][ \t]*([^\n]+)', document)
    title = TEMPLATE_MAP[code]['output_name']
    return dict(status='blocked' if questions else 'completed', questions=questions,
                summary=document if node == 'analysis' else ('存在待补充问题' if questions else title + '已生成'),
                evidence=[part['title'] for part in TEMPLATE_MAP[code]['sections']], document_markdown=document)
