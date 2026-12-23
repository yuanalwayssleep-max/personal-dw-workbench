/**
 * 【文件说明】定义管理页的查询、表格、表单和接口参数。
 * 【上游调用】管理页公共组件、useManagementList、useEntityForm、types/entitySchema、utils/tableColumns
 * 【模块依赖】types/api、types/importExport
 * 【应用场景】用业务数据类型检查字段名、记录标识和提交内容。
 */
import type { EntityHistoryEntry } from "./api";
import type { SheetConfig } from "./importExport";

export type ManagementMode = "list" | "create" | "detail" | "edit" | "history";

export interface ManagementColumn<Row> {
  header: string;
  getValue: (row: Row) => string | number | null | undefined;
}

export interface SearchField<Row> {
  label: string;
  placeholder?: string;
  type?: "select";
  options?: string[];
  match?: "contains" | "exact";
  value: (row: Row) => string | string[];
}

type KeysOfType<T, V> = Extract<{ [K in keyof T]-?: T[K] extends V ? K : never }[keyof T], string>;

export type SelectOption = string | { label: string; value: string };

export type FormField<Form> = {
  label: string;
  required?: boolean;
  fullWidth?: boolean;
  placeholder?: string;
  lockOnEdit?: boolean;
} & (
  | { key: KeysOfType<Form, string | null | undefined>; type?: "text" | "textarea" | "password" | "link" }
  | {
      key: KeysOfType<Form, string | null | undefined>;
      type: "select";
      options: SelectOption[];
      clearable?: boolean;
      filterable?: boolean;
      emptyLabel?: string;
      onChange?: (form: Form) => void;
    }
  | {
      key: KeysOfType<Form, string[] | number[]>;
      type: "checkbox";
      options: (form: Form) => { value: string | number; label: string }[];
      emptyText: (form: Form) => string;
      detail?: (form: Form) => string;
      requiredMessage?: string;
    }
  | { type: "display"; value: (form: Form, readonly: boolean) => string }
);

export interface ManagementConfig<Row, Id extends string | number, Form = Row, Payload = Row> {
  name: string;
  can?: (action: "create" | "update" | "delete") => boolean;
  actionLabel?: string;
  listTitle: string;
  emptyText: string;
  rows: () => Row[];
  refresh: () => Promise<void>;
  rowKey: (row: Row) => Id;
  updatedAt: (row: Row) => string;
  filters: SearchField<Row>[];
  columns: ManagementColumn<Row>[];
  fields: FormField<Form>[];
  // 每次打开表单都生成独立草稿。新建时 row 为空。
  form: (row: Row | null) => Form;
  validate?: (form: Form, id: Id | null) => string | null;
  payload: (form: Form, row: Row | null) => Payload;
  deleteMessage: (row: Row) => string;
  deleteBlocked?: (row: Row) => string | undefined;
  api: {
    create: (body: Payload) => Promise<unknown>;
    update: (id: Id, body: Payload) => Promise<unknown>;
    remove: (id: Id) => Promise<void>;
    history: (id: Id) => Promise<EntityHistoryEntry[]>;
  };
  sheet?: SheetConfig<Row>;
  historyTitle?: string;
  historyEmptyText?: string;
}
