"""工作台四阶段和现有子节点的唯一编码、显示名及步骤定义。"""
STAGES = [('analysis', '需求分析'), ('development', '代码开发'), ('testing', '测试验证'), ('release', '上线发布')]
ANALYSIS_STEPS = [('product', '产品设计', '产品文档.md'),
                  ('technical', '技术方案设计', '技术方案.md'),
                  ('acceptance', '验收标准设计', '验收标准.md')]

TYPES = ('DEV_PREPARE', 'CODING', 'SELF_CHECK')
NAMES = ('沙箱准备', '代码开发', '开发联调')
STEPS = {
    'DEV_PREPARE': ('项目容器与工作区校验', 'Git 检查', '检出最新代码', '准备依赖'),
    'CODING': ('检查工作区', '自研 Agent 编码', '采集代码改动'),
    'SELF_CHECK': ('检查工作区', '单元测试'),
}
