-- 审批流程迁移为自动执行；保留正文、版本及历史审批数据，可重复执行。
ALTER TABLE t_req_requirement DROP CONSTRAINT IF EXISTS ck_requirement_status;
ALTER TABLE t_req_requirement_node DROP CONSTRAINT IF EXISTS ck_requirement_node_status;
UPDATE t_req_requirement SET status = CASE status
 WHEN 'draft' THEN 'idle' WHEN 'in_progress' THEN 'idle' ELSE status END
 WHERE status IN ('draft', 'in_progress');
UPDATE t_req_requirement_node SET status = CASE
 WHEN status IN ('approved','pending_review') AND current_output_version_id IS NOT NULL THEN 'completed'
 ELSE 'idle' END
 WHERE status IN ('locked','draft','pending_review','approved','rejected','stale');
ALTER TABLE t_req_requirement ADD CONSTRAINT ck_requirement_status
 CHECK (status IN ('idle','running','completed','failed','archived'));
ALTER TABLE t_req_requirement_node ADD CONSTRAINT ck_requirement_node_status
 CHECK (status IN ('idle','queued','running','completed','failed'));
COMMENT ON COLUMN t_req_requirement.status IS '需求状态：idle未执行、running执行中、completed已完成、failed执行失败、archived已归档';
COMMENT ON COLUMN t_req_requirement_node.status IS '节点状态：idle未执行、queued待执行、running执行中、completed已完成、failed执行失败';
COMMENT ON COLUMN t_req_requirement_node.draft_sections IS '当前可编辑章节JSON对象，以模板章节key索引正文';
COMMENT ON COLUMN t_req_requirement_node.approved_output_version_id IS '历史审批版本指针，仅兼容旧数据，不参与当前流程';
COMMENT ON TABLE t_req_review IS '历史需求审批记录，仅归档保留';
