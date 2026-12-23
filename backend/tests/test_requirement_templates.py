"""精简模板及旧草稿、Checkpoint模型的兼容性。"""
from unittest import TestCase
from unittest.mock import patch

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import ValidationError
from app.agents.requirement_analysis_agent import output
from app.agents.requirement_analysis_agent.templates import (
    TEMPLATES, LEGACY_TEMPLATES, TEMPLATE_MAP, normalize_sections, render_document,
)


class RequirementTemplateTest(TestCase):
    def test_three_sections_and_exact_titles(self):
        expected = {
            'product_design': ['需求目标', '需求范围', '功能流程'],
            'technical_solution': ['实现方案', '数据与接口设计', '影响与风险'],
            'acceptance_criteria': ['验收范围与准备', '验收条目', '通过标准'],
        }
        for template in TEMPLATES:
            code = template['code']
            self.assertEqual(template['version'], 2)
            self.assertEqual([p['title'] for p in template['sections']], expected[code])
            sections = {p['key']: p['title']+'示例正文' for p in template['sections']}
            doc = output.OUTPUT_MODELS[code].model_validate({'node_code': code, 'sections': sections})
            self.assertEqual(set(doc.sections.model_dump(by_alias=True)), set(sections))
            self.assertEqual(render_document(code, sections).count('\n## '), 3)
            with self.assertRaises(ValidationError):
                output.OUTPUT_MODELS[code].model_validate({'node_code':code,'sections':{**sections,'legacy_extra':'不接受'}})

    def test_legacy_draft_merge_preserves_all_content_and_is_idempotent(self):
        for template in LEGACY_TEMPLATES:
            code = template['code']
            sections = {p['key']: '原始内容-'+p['key'] for p in template['sections']}
            merged = normalize_sections(code, sections)
            self.assertEqual(set(merged),{p['key'] for p in TEMPLATE_MAP[code]['sections']})
            for value in sections.values():self.assertIn(value,'\n'.join(merged.values()))
            self.assertEqual(normalize_sections(code, merged), merged)
            self.assertEqual(normalize_sections(code, sections, strict=True), merged)
        with self.assertRaises(ValueError):normalize_sections('product_design',{'unknown':'正文'},strict=True)

    def test_checkpoints_from_previous_packages_are_readable(self):
        serializer = JsonPlusSerializer(allowed_msgpack_modules=output.CHECKPOINT_TYPES)
        for code, model in output.OUTPUT_MODELS.items():
            sections = {p['key']: '历史内容' for p in TEMPLATE_MAP[code]['sections']}
            doc = model(node_code=code, sections=sections)
            for module in ('app.agents.require_agent.output', 'app.agents.requirement.output'):
                with self.subTest(code=code, module=module):
                    with patch.object(model, '__module__', module), patch.object(type(doc.sections), '__module__', module):
                        payload = serializer.dumps_typed(doc)
                    self.assertIn(module.encode(), payload[1])
                    self.assertEqual(serializer.loads_typed(payload), doc)

    def test_old_checkpoint_models_remain_readable(self):
        serializer=JsonPlusSerializer(allowed_msgpack_modules=output.CHECKPOINT_TYPES)
        for template in LEGACY_TEMPLATES:
            code=template['code']
            name=''.join(word.title() for word in code.split('_'))+'Document'
            old=getattr(output,name).model_validate({'node_code':code,'sections':{p['key']:'旧记忆-'+p['key'] for p in template['sections']}})
            restored=serializer.loads_typed(serializer.dumps_typed(old))
            self.assertIsInstance(restored,getattr(output,name))
            self.assertEqual(restored.model_dump(by_alias=True),old.model_dump(by_alias=True))
            self.assertNotEqual(type(restored),output.OUTPUT_MODELS[code])
