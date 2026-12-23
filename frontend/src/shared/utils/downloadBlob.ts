/**
 * 【文件说明】触发浏览器下载并回收临时对象地址。
 * 【上游调用】需求文档导出、Agent 任务详情、工作台文件列表组件
 * 【模块依赖】浏览器 Blob、URL 和下载链接
 * 【应用场景】保存本地生成的文档或接口返回的文件，文件名由调用方确定。
 */
export function downloadBlob(blob: Blob, filename: string) {
  const link = document.createElement("a");
  const url = URL.createObjectURL(blob);
  try {
    link.href = url;
    link.download = filename;
    link.click();
  } finally {
    // 留出浏览器接管下载的时间，即使点击失败也要释放对象地址。
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
