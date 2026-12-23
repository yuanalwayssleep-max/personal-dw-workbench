-- 修正旧自动任务写入的 completed；只有最后一次设计更新之后的归档才有效。
-- 不改写节点、正文或历史版本，可重复执行。
UPDATE t_req_requirement r SET status = 'idle', revision = revision + 1
WHERE r.status = 'completed' AND NOT EXISTS (
  SELECT 1 FROM t_req_requirement_event a
  WHERE a.requirement_id = r.id AND a.event_type = 'archive'
    AND NOT EXISTS (
      SELECT 1 FROM t_req_requirement_event e
      WHERE e.requirement_id = r.id AND e.id > a.id
        AND e.event_type IN ('update', 'pipeline', 'generate')
    )
);
COMMENT ON COLUMN t_req_requirement.status IS '需求状态：idle未完成、running执行中、completed归档完成、failed执行失败、archived历史归档';
