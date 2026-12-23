-- 仅新增可空元数据，历史调用不根据提示词猜测阶段。
ALTER TABLE t_agent_model_call
    ADD COLUMN IF NOT EXISTS call_stage VARCHAR(64),
    ADD COLUMN IF NOT EXISTS business_node VARCHAR(64);
COMMENT ON COLUMN t_agent_model_call.call_stage IS '实际请求发生时的调用阶段，历史未记录时为空';
COMMENT ON COLUMN t_agent_model_call.business_node IS '正在生成或复核的业务节点编码，无对应节点时为空';
