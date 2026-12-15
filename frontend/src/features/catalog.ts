import { Row } from "./shared";
export const normalize = (text: string) =>
  text.toLocaleLowerCase().replace(/ي/g, "ی").replace(/ك/g, "ک").trim();
export function catalogIndex(data: Row) {
  const categories = new Map<number, Row>(
    data.categories.map((c: Row) => [c.id, c]),
  );
  const children = new Map<number | null, Row[]>(),
    parts = new Map<number | null, Row[]>();
  for (const category of data.categories) {
    const key = category.parent_id ?? null;
    children.set(key, [...(children.get(key) || []), category]);
  }
  for (const part of data.parts) {
    const key = part.category_id ?? null;
    parts.set(key, [...(parts.get(key) || []), part]);
  }
  return { categories, children, parts };
}
export function categoryPath(
  categories: Map<number, Row>,
  id: number | null | undefined,
) {
  const result: Row[] = [],
    seen = new Set<number>();
  let next = id;
  while (next != null && !seen.has(next)) {
    seen.add(next);
    const category = categories.get(next);
    if (!category) break;
    result.unshift(category);
    next = category.parent_id;
  }
  return result;
}
export function descendants(children: Map<number | null, Row[]>, id: number) {
  const found = new Set<number>([id]),
    stack = [id];
  while (stack.length) {
    for (const category of children.get(stack.pop()!) || []) {
      if (!found.has(category.id)) {
        found.add(category.id);
        stack.push(category.id);
      }
    }
  }
  return found;
}
