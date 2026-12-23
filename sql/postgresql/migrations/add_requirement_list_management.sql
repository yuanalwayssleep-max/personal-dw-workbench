-- 现有需求初始化为业务需求；软删除保留文档、版本与确认记录。
ALTER TABLE t_req_requirement ADD COLUMN IF NOT EXISTS category VARCHAR(16) NOT NULL DEFAULT 'business';
ALTER TABLE t_req_requirement ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE t_req_requirement DROP CONSTRAINT IF EXISTS ck_requirement_category;
ALTER TABLE t_req_requirement ADD CONSTRAINT ck_requirement_category CHECK (category IN ('business', 'data', 'technical'));
COMMENT ON COLUMN t_req_requirement.category IS '需求分类：business业务需求、data数据需求、technical技术需求';
COMMENT ON COLUMN t_req_requirement.deleted_at IS '软删除时间，非空表示已从需求列表移除';
