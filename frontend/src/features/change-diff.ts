import { compactDecimal } from "./number-format";
type Data = Record<string, any>;
export type Difference = {
  scope: "fields" | "bom" | "documents";
  target?: number | string;
  field: string;
  before: any;
  after: any;
};
const same = (a: any, b: any) =>
  JSON.stringify(a ?? "") === JSON.stringify(b ?? "");
export function draftInput(payload: Data): Data {
  return {
    ...structuredClone(payload),
    bom: (payload.bom || []).map((line: Data) => ({
      ...line,
      quantity: compactDecimal(line.quantity),
    })),
  };
}
/** Compare identities and meaningful values, never array order or server metadata. */
export function changeDifferences(
  before: Data | null | undefined,
  after: Data,
): Difference[] {
  const result: Difference[] = [];
  for (const field of new Set([
    ...Object.keys(before?.fields || {}),
    ...Object.keys(after.fields || {}),
  ])) {
    const a = before?.fields?.[field],
      b = after.fields?.[field];
    if (!same(a, b))
      result.push({ scope: "fields", field, before: a, after: b });
  }
  for (const scope of ["bom", "documents"] as const) {
    const identity = (x: Data) =>
      scope === "bom"
        ? String(x.component_part_id)
        : x.id
          ? "id:" + x.id
          : "upload:" + x.upload_id;
    const old = new Map<string, Data>(
      (before?.[scope] || []).map((x: Data) => [identity(x), x]),
    );
    const next = new Map<string, Data>(
      (after[scope] || []).map((x: Data) => [identity(x), x]),
    );
    for (const id of new Set([...old.keys(), ...next.keys()])) {
      const a = old.get(id),
        b = next.get(id),
        target = scope === "bom" ? (b || a)!.component_part_id : id;
      if (!a || !b) {
        result.push({ scope, target, field: "entry", before: a, after: b });
        continue;
      }
      const fields =
        scope === "bom"
          ? ["quantity", "note"]
          : ["title", "kind", "drawing", "revision"];
      for (const field of fields) {
        const x = field === "quantity" ? compactDecimal(a[field]) : a[field];
        const y = field === "quantity" ? compactDecimal(b[field]) : b[field];
        if (!same(x, y))
          result.push({
            scope,
            target,
            field,
            before: a[field],
            after: b[field],
          });
      }
    }
  }
  return result;
}

export function requestView(status: string, owner: string, username: string) {
  return {
    editable: status === "draft" && owner === username,
    terminal: status === "approved" || status === "rejected",
  };
}
