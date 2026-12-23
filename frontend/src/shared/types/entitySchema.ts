/**
 * 【文件说明】按字段定义查询、表格、表单、唯一性约束和接口映射。
 * 【上游调用】SchemaManagementPage、知识库、系统设置和模型管理页面
 * 【模块依赖】types/management、types/importExport
 * 【应用场景】将接口记录、表单草稿和提交参数分别交给 TypeScript 校验。
 */
import type { FormField, ManagementColumn, ManagementConfig, SearchField, SelectOption } from "./management";
import type { SheetConfig } from "./importExport";

type Key<Form> = Extract<keyof Form, string>;
type TextKey<Form> = { [K in Key<Form>]-?: Form[K] extends string | null | undefined ? K : never }[Key<Form>];

type Input<Form> = {
  label: string;
  required?: boolean;
  lockOnEdit?: boolean;
  placeholder?: string;
  fullWidth?: boolean;
} & (
  | Extract<FormField<Form>, { type: "display" }>
  | { type?: "text" | "textarea" | "password" | "link" }
  | { type?: "select"; options: SelectOption[]; filterable?: boolean; clearable?: boolean; emptyLabel?: string; onChange?: (form: Form) => void }
);

type Checks<Form> = {
  label: string;
  type: "checkbox";
  required?: boolean;
  requiredMessage?: string;
  options: (form: Form) => { value: string | number; label: string }[];
  emptyText: (form: Form) => string;
  detail?: (form: Form) => string;
};

export type SchemaControl<Form> = Input<Form> | Checks<Form>;

type Field<Row, Form, K extends Key<Form>> = {
  initial?: Form[K];
  display?: (row: Row) => string;
} & (K extends keyof Row ? { read?: (row: Row) => Form[K] } : { read: (row: Row) => Form[K] }) &
  (
    | { hidden: true }
    | (Form[K] extends string[] | number[]
        ? Checks<Form>
        : Form[K] extends string | null | undefined
          ? Input<Form>
          : never)
  );

export type EntitySchema<Row, Id extends string | number, Form, Payload = Row> = Pick<
  ManagementConfig<Row, Id, Form, Payload>,
  | "name"
  | "can"
  | "actionLabel"
  | "listTitle"
  | "historyTitle"
  | "historyEmptyText"
  | "api"
  | "rows"
  | "refresh"
  | "rowKey"
  | "updatedAt"
  | "deleteBlocked"
  | "validate"
  | "payload"
> & {
  titleKey: TextKey<Form>;
  emptyText?: string;
  emptyAsNull?: boolean;
  fields: { [K in Key<Form>]-?: Field<Row, Form, K> };
  filters: (TextKey<Form> | SearchField<Row>)[];
  columns: (Key<Form> | ManagementColumn<Row>)[];
  unique?: { keys: TextKey<Form>[]; message: string }[];
  deleteMessage?: (row: Row) => string;
  sheet?: (rows: () => Row[]) => SheetConfig<Row>;
};
