-- 新增需求提出节点；重复执行不会重排已有四节点需求或修改历史文档。
ALTER TABLE t_req_requirement_node DROP CONSTRAINT IF EXISTS ck_requirement_node_code;
ALTER TABLE t_req_requirement_node ADD CONSTRAINT ck_requirement_node_code
  CHECK (node_code IN ('requirement_proposal','product_design','technical_solution','acceptance_criteria'));

UPDATE t_req_requirement_node n SET sort_order = sort_order + 1
WHERE NOT EXISTS (SELECT 1 FROM t_req_requirement_node p
  WHERE p.requirement_id = n.requirement_id AND p.node_code = 'requirement_proposal');

INSERT INTO t_req_requirement_node (requirement_id, node_code, sort_order, status, draft_sections,
  supplementary_materials, input_snapshot, resource_snapshot)
SELECT r.id, 'requirement_proposal', 1, 'completed',
  json_build_object('prompt', COALESCE(NULLIF(r.idea, ''), r.title)), '',
  json_build_object('legacy_backfill', true, 'documents', json_build_array()), json_build_array()
FROM t_req_requirement r WHERE NOT EXISTS (SELECT 1 FROM t_req_requirement_node n
  WHERE n.requirement_id = r.id AND n.node_code = 'requirement_proposal');

INSERT INTO t_req_output_version (node_id, version_no, sections, content, input_snapshot,
  resource_snapshot, supplementary_materials, created_by, created_at)
SELECT n.id, 1, n.draft_sections,
  '# 需求提示词' || E'\n\n## 需求提示词\n\n' || (n.draft_sections->>'prompt'),
  n.input_snapshot, json_build_array(), '', '历史数据迁移', CURRENT_TIMESTAMP
FROM t_req_requirement_node n WHERE n.node_code = 'requirement_proposal' AND n.status = 'completed'
  AND n.current_output_version_id IS NULL;

UPDATE t_req_requirement_node n SET current_output_version_id = v.id
FROM t_req_output_version v WHERE v.node_id = n.id AND n.node_code = 'requirement_proposal'
  AND n.status = 'completed' AND n.current_output_version_id IS NULL;

COMMENT ON COLUMN t_req_requirement_node.sort_order IS '节点顺序：1需求提出、2产品设计、3技术方案设计、4验收标准设计';
COMMENT ON COLUMN t_req_requirement.current_node IS '当前节点：requirement_proposal、product_design、technical_solution、acceptance_criteria';
