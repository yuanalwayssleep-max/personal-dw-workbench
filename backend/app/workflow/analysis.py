"""需求分析节点的文档命名、历史轮次展示和有效版本选择。"""
import re

from app.workflow.definition import ANALYSIS_STEPS

DOCUMENT_SUFFIXES = {code: '_' + suffix for code, _, suffix in ANALYSIS_STEPS}


def analysis_filename(title: str, code: str) -> str:
    """标题只能构成单个文件名，按 UTF-8 字节数为完整后缀留出空间。"""
    suffix = DOCUMENT_SUFFIXES[code]
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', '_', title).strip(' .')
    prefix = safe.encode('utf-8')[:255 - len(suffix.encode('utf-8'))].decode('utf-8', errors='ignore')
    return (prefix or '未命名需求') + suffix


def analysis_steps(title):
    return [dict(code=code, name=name, filename=analysis_filename(title, code), status='pending', attempts=[])
            for code, name, _ in ANALYSIS_STEPS]


def public_step(title, step):
    # 旧轮次只有节点上的原文件名。仅在响应中补齐，避免重跑时改写旧记录。
    attempts = [a if 'filename' in a else a | {'filename': step['filename']} for a in step['attempts']]
    filename = attempts[-1]['filename'] if attempts else analysis_filename(title, step['code'])
    return step | dict(filename=filename, attempts=attempts)


def valid_document(attempt):
    """流程状态投影仅携带正文非空标记，执行快照按实际正文判断。"""
    if attempt['status'] != 'completed':
        return False
    if 'has_document' in attempt:
        return attempt['has_document']
    return bool((attempt.get('document_markdown') or '').strip())


def latest_document(step):
    """跳过失败、阻塞和空白轮次。当前流程能否推进仍由各节点的状态校验决定。"""
    return next((a for a in reversed(step['attempts']) if valid_document(a)), None)


def analysis_documents(task):
    """按阶段取最近一次已确认的完整文档，跳过失败的独立重跑。"""
    documents = []
    for step in task['stages'][0]['steps']:
        record = latest_document(step)
        if record:
            documents.append(dict(stage=step['name'], filename=record.get('filename', step['filename']),
                                  document_markdown=record['document_markdown']))
    return documents
