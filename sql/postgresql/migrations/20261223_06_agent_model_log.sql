CREATE TABLE IF NOT EXISTS t_agent_model_log (
	request_id VARCHAR(36) NOT NULL,
	conversation_id INTEGER,
	provider_request_id TEXT,
	input_content BYTEA,
	output_content BYTEA,
	compression VARCHAR(16) DEFAULT 'zstd' NOT NULL,
	format_version SMALLINT DEFAULT '1' NOT NULL,
	input_size BIGINT NOT NULL,
	output_size BIGINT NOT NULL,
	compressed_size BIGINT NOT NULL,
	input_truncated BOOLEAN NOT NULL,
	output_truncated BOOLEAN NOT NULL,
	http_status SMALLINT,
	is_stream BOOLEAN NOT NULL,
	error_message TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by TEXT DEFAULT 'system' NOT NULL,
	updated_by TEXT DEFAULT 'system' NOT NULL,
	CONSTRAINT pk_agent_model_log PRIMARY KEY (request_id),
	CONSTRAINT ck_agent_model_log_sizes CHECK (input_size >= 0 AND output_size >= 0 AND compressed_size >= 0),
	CONSTRAINT fk_agent_model_log_request FOREIGN KEY(request_id) REFERENCES t_agent_model_call (request_id) ON DELETE CASCADE,
	CONSTRAINT fk_agent_model_log_conversation FOREIGN KEY(conversation_id) REFERENCES t_qa_conversation (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_agent_model_log_conversation ON t_agent_model_log (conversation_id) WHERE conversation_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_agent_model_log_created ON t_agent_model_log (created_at);
COMMENT ON TABLE t_agent_model_log IS '模型调用脱敏正文，独立于调用统计过期，随来源问答会话删除';
COMMENT ON COLUMN t_agent_model_log.request_id IS '实际模型调用唯一编号';
COMMENT ON COLUMN t_agent_model_log.conversation_id IS '来源问答会话，阻止已清除会话的延迟写入';
COMMENT ON COLUMN t_agent_model_log.provider_request_id IS '供应商响应编号';
COMMENT ON COLUMN t_agent_model_log.input_content IS '脱敏压缩的输入 JSON';
COMMENT ON COLUMN t_agent_model_log.output_content IS '脱敏压缩的输出 JSON';
COMMENT ON COLUMN t_agent_model_log.compression IS '压缩算法';
COMMENT ON COLUMN t_agent_model_log.format_version IS '正文格式版本';
COMMENT ON COLUMN t_agent_model_log.input_size IS '原始输入字节数';
COMMENT ON COLUMN t_agent_model_log.output_size IS '已接收原始输出字节数';
COMMENT ON COLUMN t_agent_model_log.compressed_size IS '正文压缩后字节总数';
COMMENT ON COLUMN t_agent_model_log.input_truncated IS '输入是否不完整';
COMMENT ON COLUMN t_agent_model_log.output_truncated IS '输出是否不完整';
COMMENT ON COLUMN t_agent_model_log.http_status IS '上游 HTTP 状态码';
COMMENT ON COLUMN t_agent_model_log.is_stream IS '是否为流式请求';
COMMENT ON COLUMN t_agent_model_log.error_message IS '不含原文的异常摘要';
COMMENT ON COLUMN t_agent_model_log.created_at IS '创建时间';
COMMENT ON COLUMN t_agent_model_log.updated_at IS '修改时间';
COMMENT ON COLUMN t_agent_model_log.created_by IS '创建人';
COMMENT ON COLUMN t_agent_model_log.updated_by IS '修改人';
