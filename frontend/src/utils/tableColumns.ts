import type { ManagementColumn } from "@/types/management";

export function textColumn<Row>(
  header: string,
  getValue: (row: Row) => string | number | null | undefined,
): ManagementColumn<Row> {
  return { header, getValue };
}
