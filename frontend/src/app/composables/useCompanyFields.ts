/**
 * 【文件说明】提供公司下拉框和关联项目多选框的配置。
 * 【上游调用】知识库、模型管理和环境管理页面
 * 【模块依赖】composables/useWorkspaceOptions
 * 【应用场景】按公司限定可选项目，切换公司时清理无效关联。
 */
import { useWorkspaceOptions } from "@/app/composables/useWorkspaceOptions";

interface Scope {
  company_name: string | null;
  project_ids: string[];
  project_names: string[];
}

export function useCompanyFields(
  label: string,
  emptyText: string,
  options: { general?: boolean; required?: boolean } = {},
) {
  const workspace = useWorkspaceOptions();
  const projects = (form: Scope) => workspace.managedProjects.filter((p) => p.companyName === form.company_name);
  const companyField = {
    key: "company_name",
    type: "select",
    label: "所属公司",
    required: !options.general,
    emptyLabel: options.general ? "通用" : undefined,
    get initial() {
      return options.general ? "" : (workspace.companyOptions[0] ?? "");
    },
    get options() {
      return workspace.companyOptions;
    },
    onChange(form: Scope) {
      const allowed = new Set(projects(form).map((p) => p.id));
      form.project_ids = form.project_ids.filter((id) => allowed.has(id));
    },
  } as const;
  const projectField = {
    key: "project_ids",
    type: "checkbox",
    label,
    required: options.required,
    requiredMessage: "至少选择一个所属项目",
    options: (form: Scope) => projects(form).map((p) => ({ value: p.id, label: p.name })),
    emptyText: (form: Scope) => (form.company_name && options.general ? "当前公司暂无项目。" : emptyText),
    detail: (form: Scope) => form.project_names.join("、") || (options.general ? "全部项目或未指定项目" : "-"),
  } as const;
  return { companyField, projectField };
}
