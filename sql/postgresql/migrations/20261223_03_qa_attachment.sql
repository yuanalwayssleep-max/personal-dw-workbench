-- 不修改历史消息。通过可空外键在发送事务内一次性绑定提问。
CREATE TABLE IF NOT EXISTS t_qa_attachment (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(128) NOT NULL,
    message_id INTEGER,
    position SMALLINT,
    file_name VARCHAR(255) NOT NULL,
    file_type VARCHAR(16) NOT NULL,
    mime_type VARCHAR(128) NOT NULL,
    file_size BIGINT NOT NULL,
    storage_path VARCHAR(64) NOT NULL,
    extract_status VARCHAR(16) NOT NULL,
    extract_text TEXT,
    vision_skipped BOOLEAN DEFAULT false NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT DEFAULT coalesce(nullif(current_setting('app.actor_id', true), ''), 'system') NOT NULL,
    updated_by TEXT DEFAULT coalesce(nullif(current_setting('app.actor_id', true), ''), 'system') NOT NULL,
    CONSTRAINT pk_qa_attachment PRIMARY KEY (id),
    CONSTRAINT uk_qa_attachment_message_position UNIQUE (message_id, position),
    CONSTRAINT ck_qa_attachment_position CHECK ((message_id IS NULL AND position IS NULL) OR (message_id IS NOT NULL AND position IS NOT NULL AND position BETWEEN 1 AND 3)),
    CONSTRAINT ck_qa_attachment_file_type CHECK (file_type IN ('image','file')),
    CONSTRAINT ck_qa_attachment_file_size CHECK (file_size BETWEEN 0 AND 10485760),
    CONSTRAINT ck_qa_attachment_extract_status CHECK (extract_status IN ('success','empty','failed')),
    CONSTRAINT fk_qa_attachment_message_id FOREIGN KEY(message_id) REFERENCES t_qa_message (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_qa_attachment_user_created ON t_qa_attachment (user_id, created_at);
COMMENT ON TABLE t_qa_attachment IS '智能问答单次提问附件，上传后由本人绑定一次';
COMMENT ON COLUMN t_qa_attachment.id IS '服务端生成的附件 UUID';
COMMENT ON COLUMN t_qa_attachment.user_id IS '上传用户标识';
COMMENT ON COLUMN t_qa_attachment.message_id IS '用户提问编号，未发送时为空';
COMMENT ON COLUMN t_qa_attachment.position IS '附件在本轮的顺序，从 1 开始';
COMMENT ON COLUMN t_qa_attachment.file_name IS '仅用于展示的原文件名';
COMMENT ON COLUMN t_qa_attachment.file_type IS 'image 图片或 file 文档';
COMMENT ON COLUMN t_qa_attachment.mime_type IS '经校验的存储文件媒体类型';
COMMENT ON COLUMN t_qa_attachment.file_size IS '原始文件字节数';
COMMENT ON COLUMN t_qa_attachment.storage_path IS '私有附件目录中的随机文件名';
COMMENT ON COLUMN t_qa_attachment.extract_status IS '抽取结果 success、empty 或 failed';
COMMENT ON COLUMN t_qa_attachment.extract_text IS '最多 8000 字的提问补充文本，图片为空';
COMMENT ON COLUMN t_qa_attachment.vision_skipped IS '图片未参与本轮视觉推理';
COMMENT ON COLUMN t_qa_attachment.created_at IS '上传时间';
COMMENT ON COLUMN t_qa_attachment.updated_at IS '修改时间';
COMMENT ON COLUMN t_qa_attachment.created_by IS '创建人';
COMMENT ON COLUMN t_qa_attachment.updated_by IS '修改人';
