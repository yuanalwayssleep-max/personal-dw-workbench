/**
 * 【文件说明】检查问答附件的上传、取消、提交和失败恢复。
 * 【上游调用】scripts/check-http.mjs
 * 【模块依赖】Vue 作用域、智能问答接口和组合式函数
 * 【应用场景】使用内存适配器验证请求和草稿，不写入实际会话或调用模型。
 */
import assert from "node:assert/strict";
import { File } from "node:buffer";
import { effectScope } from "vue";

export async function checkDataQa(server, api, mock) {
  const { useDataQa } = await server.ssrLoadModule("/src/modules/data-qa/useDataQa.ts");
  const { validateAttachment } = await server.ssrLoadModule("/src/modules/data-qa/useQaAttachments.ts");
  const { dataQa, attachmentDownloadPath } = await server.ssrLoadModule("/src/modules/data-qa/api/dataQa.ts");
  const downloadUrl = "/qa/attachment/a/download";
  assert.equal(attachmentDownloadPath({ attachmentId: "a", downloadUrl }), downloadUrl);
  assert.equal(attachmentDownloadPath({ attachmentId: "b", downloadUrl }), undefined);
  assert.equal(attachmentDownloadPath({ attachmentId: "a", downloadUrl: "https://example.invalid" + downloadUrl }), undefined);
  const ok = data => ({ data: { code: 0, data } });
  const tick = () => new Promise(resolve => setImmediate(resolve));
  const max = 10 * 1024 * 1024;
  for (const ext of ["jpg", "JPEG", "png", "pdf", "docx", "txt", "md", "xlsx"]) {
    assert.match(validateAttachment({ name: "a." + ext, size: max }, 2), /^(image|file)$/);
  }
  assert.equal(validateAttachment({ name: "a.txt", size: max + 1 }, 0), "附件大小不能超过 10MB");
  assert.match(validateAttachment({ name: "a.pdf.mp4", size: 1 }, 0), /暂不支持/);
  assert.match(validateAttachment({ name: "a.txt", size: 1 }, 3), /最多上传 3 个/);

  const previous = globalThis.document;
  globalThis.document = new EventTarget();
  const scope = effectScope();
  const pending = [];
  const posts = [];
  const conversation = { id: 1 };
  const attachment = id => ({ attachmentId: id, fileName: id + ".txt", fileType: "file", fileSize: 1 });
  const question = { id: 1, conversation_id: 1, role: "user", content: "请阅读附件内容", status: "completed" };
  const reply = { id: 2, conversation_id: 1, role: "assistant", status: "completed", content: "回答" };
  const page = { messages: [], pending_id: null, has_more: false, conversation };
  let failSend = false;
  try {
    api.setAccessToken("qa-test");
    mock(config => {
      if (config.url === "/data-qa/conversation") return ok(page);
      if (config.url === "/qa/attachment/upload") return new Promise(resolve => pending.push({ config, resolve }));
      if (config.url === "/data-qa/messages") {
        posts.push(JSON.parse(config.data));
        if (failSend) return { status: 500 };
        return ok({ conversation, question, reply, attachmentTip: "无法识别" });
      }
      throw new Error(config.url);
    });
    const qa = scope.run(useDataQa);
    await tick();
    qa.question.value = "保留文字";
    qa.attach(new File(["x"], "a.txt"));
    qa.attach(new File(["y"], "b.txt"));
    await tick();
    assert.equal(pending.length, 2);
    const first = pending[0].config;
    assert.equal(first.timeout, 60000);
    assert.equal(first.data.get("file").name, "a.txt");
    assert.equal(first.headers.get("Authorization"), "Bearer qa-test");
    first.onUploadProgress({ loaded: 1, total: 2 });
    assert.equal(qa.uploads[0].progress, 50);
    assert(!qa.canSend.value);
    await qa.send();
    assert.equal(posts.length, 0);
    qa.removeUpload(qa.uploads[0].localId);
    assert(first.signal.aborted && !pending[1].config.signal.aborted);
    pending[0].resolve(ok(attachment("a")));
    pending[1].resolve({ status: 500 });
    await tick();
    assert.equal(qa.uploads.length, 1);
    assert.equal(qa.uploads[0].status, "failed");
    assert(!qa.canSend.value);
    assert.equal(qa.question.value, "保留文字");
    qa.retryUpload(qa.uploads[0].localId);
    await tick();
    pending[2].resolve(ok({ ...attachment("b"), extractStatus: "empty" }));
    await tick();
    qa.question.value = "   ";
    assert(qa.canSend.value);
    failSend = true;
    page.messages = [{ ...question, attachmentIds: ["other"] }];
    await qa.send();
    assert.equal(qa.question.value, "   ");
    assert.equal(qa.uploads[0].uploaded.attachmentId, "b");
    assert.deepEqual(posts, [{ content: "请阅读附件内容", attachmentIds: ["b"] }]);
    failSend = false;
    const sending = qa.send();
    qa.removeUpload(qa.uploads[0].localId);
    assert.equal(qa.uploads.length, 1);
    assert(!qa.canSend.value);
    await sending;
    assert.equal(qa.uploads.length, 0);
    assert.equal(qa.messages.value[0].attachments[0].fileName, "b.txt");
    assert.equal(qa.messages.value[0].attachmentTip, "无法识别");
    assert(!qa.canSend.value);
    qa.question.value = "继续提问";
    await qa.send();
    assert.deepEqual(posts.at(-1), { content: "继续提问" });
    failSend = true;
    qa.attach(new File(["z"], "verified.txt"));
    await tick();
    pending[3].resolve(ok(attachment("verified")));
    await tick();
    page.messages = [{ ...question, id: 3, attachmentIds: ["verified"] }, { ...reply, id: 4 }];
    await qa.send();
    assert.equal(posts.length, 4);
    assert.equal(qa.uploads.length, 0);
    assert.equal(qa.messages.value[2].attachments[0].attachmentId, "verified");
    qa.attach(new File(["z"], "c.txt"));
    await tick();
    scope.stop();
    assert(pending[4].config.signal.aborted);
    pending[4].resolve(ok(attachment("c")));
    await tick();
    assert.equal(qa.uploads.length, 0);
    mock(config => {
      assert.equal(config.url, "/qa/attachment/abc/preview");
      assert.equal(config.headers.get("Authorization"), "Bearer qa-test");
      return { status: 403, data: new Blob() };
    });
    await assert.rejects(dataQa.preview("abc", new AbortController().signal), error => error.response?.status === 403);
    console.log("智能问答附件校验、进度、部分取消、失败重试、草稿隔离和鉴权预览请求通过");
  } finally {
    scope.stop();
    if (previous === undefined) delete globalThis.document;
    else globalThis.document = previous;
  }
}
