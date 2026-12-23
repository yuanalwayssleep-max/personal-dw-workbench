"""校验设计报告，将脱敏正文和证据写入本轮快照，由工作台事务统一保存。"""


def apply_report(attempt, report, clean):
    attempt.update(status=report['status'], summary=clean(report['summary']),
                   evidence=[clean(value) for value in report['evidence']])
    if 'filename' not in attempt:
        return
    document = report.get('document_markdown')
    questions = report.get('questions')
    if (not isinstance(document, str) or len(document) > 200000
            or not isinstance(questions, list) or not all(isinstance(q, str) for q in questions)):
        raise RuntimeError('设计报告缺少有效的 Markdown 正文或待补充问题清单')
    attempt['questions'] = [clean(q.strip()) for q in questions if q.strip()]
    if document.strip():
        attempt['document_markdown'] = clean(document.strip()) + '\n'
    if report['status'] == 'completed' and (not document.strip() or attempt['questions']):
        attempt.update(status='blocked', summary='设计文档为空或仍有待补充问题，请补齐后重新执行')
