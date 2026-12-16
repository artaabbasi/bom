import {requestLeave, useUnsavedChanges} from "./view-navigation";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Api, Row, count, Glyph, FeatureEmpty, FeatureError } from "./shared";
import { catalogIndex, categoryPath, descendants, normalize } from "./catalog";
import "./catalog-tree.css";
type Item = { kind: "part" | "category"; id: number };
type Editor = {
  mode: "part" | "category" | "move";
  parent: number | null;
  item?: Row;
};

export default function ExplorerPage({
  api,
  onOpenPart,
  canEdit = false,
  onChanged,
}: {
  api: Api;
  onOpenPart: (part: Row) => void;
  canEdit?: boolean;
  onChanged?: () => void;
}) {
  const [data, setData] = useState<Row>({ categories: [], parts: [] }),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [success, setSuccess] = useState(""),
    [version, setVersion] = useState(0);
  const [query, setQuery] = useState(""),
    [status, setStatus] = useState(""),
    [open, setOpen] = useState<Set<number>>(new Set()),
    [closedSearch, setClosedSearch] = useState<Set<number>>(new Set()),
    [selected, setSelected] = useState<Row | null>(null);
  const [dragged, setDragged] = useState<Item | null>(null),
    [over, setOver] = useState<string | null>(null),
    [saving, setSaving] = useState(false),
    [editor, setEditor] = useState<Editor | null>(null),
    [formError, setFormError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null),
    initialized = useRef(false);
  const pointerDrag = useRef<{
    item: Item;
    x: number;
    y: number;
    active: boolean;
  } | null>(null);
  const [pointerPosition, setPointerPosition] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const index = useMemo(() => catalogIndex(data), [data]);
  const path = (id: number | null | undefined) =>
    categoryPath(index.categories, id);
  const pathLabel = (id: number | null | undefined) =>
    path(id)
      .map((c) => c.name)
      .join(" / ") || "بدون دسته‌بندی";
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api("/catalog", "GET", undefined, false, controller.signal)
      .then((result) => {
        setData(result);
        if (!initialized.current) {
          setOpen(
            new Set(
              result.categories
                .filter((c: Row) => c.parent_id == null)
                .map((c: Row) => c.id),
            ),
          );
          initialized.current = true;
        }
      })
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [version]);
  useEffect(() => setClosedSearch(new Set()), [query]);
  useEffect(() => {
    if (!success) return;
    const timer = setTimeout(() => setSuccess(""), 6000);
    return () => clearTimeout(timer);
  }, [success]);
  useEffect(() => {
    if (editor && !dialog.current?.open) {
      dialog.current?.showModal();
      dialog.current
        ?.querySelector<HTMLInputElement | HTMLSelectElement>("input,select")
        ?.focus();
    }
    if (!editor && dialog.current?.open) dialog.current?.close();
  }, [editor]);
  const matches = useMemo(() => {
    const text = normalize(query),
      parts = new Set<number>(),
      categories = new Set<number>();
    function includeCategory(id: number | null) {
      for (const category of categoryPath(index.categories, id))
        categories.add(category.id);
    }
    for (const part of data.parts) {
      if (status && String(part.active) !== status) continue;
      if (
        !text ||
        normalize(
          part.code +
            " " +
            part.name +
            " " +
            (part.description || "") +
            " " +
            pathLabel(part.category_id),
        ).includes(text)
      ) {
        parts.add(part.id);
        includeCategory(part.category_id);
      }
    }
    for (const category of data.categories) {
      if (!text || normalize(pathLabel(category.id)).includes(text))
        includeCategory(category.id);
    }
    return { parts, categories };
  }, [data, index, query, status]);
  function isOpen(id: number) {
    return query ? !closedSearch.has(id) : open.has(id);
  }
  function toggle(id: number) {
    if (query) {
      setClosedSearch((previous) => {
        const next = new Set(previous);
        next.has(id) ? next.delete(id) : next.add(id);
        return next;
      });
    } else
      setOpen((previous) => {
        const next = new Set(previous);
        next.has(id) ? next.delete(id) : next.add(id);
        return next;
      });
  }
  const [editorDirty,setEditorDirty]=useState(false);
  useUnsavedChanges(editorDirty && Boolean(editor));
  function create(mode: "part" | "category", parent: number | null) {
    if (saving) return;
    setEditorDirty(false);
    setFormError("");
    setEditor({ mode, parent });
  }
  function moveEditor(item: Row) {
    if (saving) return;
    setEditorDirty(false);
    setFormError("");
    setEditor({
      mode: "move",
      parent: item.kind === "category" ? item.parent_id : item.category_id,
      item,
    });
  }
  function invalidParent(item: Item, parent: number | null) {
    return (
      item.kind === "category" &&
      parent !== null &&
      descendants(index.children, item.id).has(parent)
    );
  }
  function startDrag(e: React.DragEvent, item: Item) {
    if (!canEdit || saving) {
      e.preventDefault();
      return;
    }
    e.stopPropagation();
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("application/x-bom-item", JSON.stringify(item));
    setDragged(item);
    setError("");
  }
  function pointerTarget(x: number, y: number, item: Item) {
    const element = document
      .elementFromPoint(x, y)
      ?.closest<HTMLElement>("[data-drop-key]");
    if (!element) return null;
    const key = element.dataset.dropKey!,
      parent = element.dataset.dropParent
        ? Number(element.dataset.dropParent)
        : null;
    if (
      (key === "uncategorized" && item.kind === "category") ||
      invalidParent(item, parent)
    )
      return null;
    return { key, parent };
  }
  function grip(item: Item) {
    return {
      onPointerDown: (e: React.PointerEvent<HTMLSpanElement>) => {
        if (!canEdit || saving || e.button !== 0) return;
        e.preventDefault();
        e.stopPropagation();
        e.currentTarget.setPointerCapture(e.pointerId);
        pointerDrag.current = {
          item,
          x: e.clientX,
          y: e.clientY,
          active: false,
        };
      },
      onPointerMove: (e: React.PointerEvent<HTMLSpanElement>) => {
        const drag = pointerDrag.current;
        if (!drag) return;
        if (
          !drag.active &&
          Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6
        )
          return;
        drag.active = true;
        setDragged(drag.item);
        setPointerPosition({ x: e.clientX, y: e.clientY });
        setOver(pointerTarget(e.clientX, e.clientY, drag.item)?.key ?? null);
        if (e.clientY < 45) window.scrollBy(0, -18);
        else if (e.clientY > window.innerHeight - 45) window.scrollBy(0, 18);
      },
      onPointerUp: (e: React.PointerEvent<HTMLSpanElement>) => {
        const drag = pointerDrag.current;
        pointerDrag.current = null;
        setPointerPosition(null);
        setDragged(null);
        setOver(null);
        if (!drag?.active) return;
        e.preventDefault();
        e.stopPropagation();
        const target = pointerTarget(e.clientX, e.clientY, drag.item);
        if (target) void move(drag.item, target.parent);
      },
      onPointerCancel: () => {
        pointerDrag.current = null;
        setPointerPosition(null);
        setDragged(null);
        setOver(null);
      },
    };
  }
  async function refreshAfterChange(result: Row, kind: "part" | "category") {
    try {
      const fresh = await api("/catalog");
      setData(fresh);
      const updated = (kind === "part" ? fresh.parts : fresh.categories).find(
        (row: Row) => row.id === result.id,
      );
      if (updated) setSelected({ kind, ...updated });
      const destination =
        kind === "category" ? result.parent_id : result.category_id;
      setOpen(
        (previous) =>
          new Set([
            ...previous,
            ...categoryPath(catalogIndex(fresh).categories, destination).map(
              (c) => c.id,
            ),
            ...(kind === "category" ? [result.id] : []),
          ]),
      );
    } catch {
      setError("تغییر ذخیره شد؛ برای دریافت فهرست تازه، به‌روزرسانی را بزنید.");
    }
    onChanged?.();
  }
  async function move(item: Item, parent: number | null) {
    if (invalidParent(item, parent)) {
      setError("دسته را نمی‌توان داخل خودش یا زیرشاخهٔ خودش قرار داد.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const result = await api("/catalog/move", "POST", {
        entity_type: item.kind,
        entity_id: item.id,
        parent_id: parent,
      });
      setQuery("");
      setStatus("");
      await refreshAfterChange(result, item.kind);
      setSuccess("جابه‌جایی ذخیره شد.");
      setEditor(null);
    } catch (e) {
      if (editor) setFormError((e as Error).message);
      else setError((e as Error).message);
    } finally {
      setSaving(false);
      setDragged(null);
      setOver(null);
    }
  }
  function dropTarget(parent: number | null, key: string) {
    return {
      "data-drop-key": key,
      "data-drop-parent": parent ?? "",
      onDragOver: (e: React.DragEvent) => {
        if (
          canEdit &&
          dragged &&
          !saving &&
          !(key === "uncategorized" && dragged.kind === "category") &&
          !invalidParent(dragged, parent)
        ) {
          e.preventDefault();
          e.stopPropagation();
          e.dataTransfer.dropEffect = "move";
          setOver(key);
        }
      },
      onDragLeave: (e: React.DragEvent) => {
        if (
          !(e.relatedTarget instanceof Node) ||
          !e.currentTarget.contains(e.relatedTarget)
        )
          setOver((current) => (current === key ? null : current));
      },
      onDrop: (e: React.DragEvent) => {
        e.preventDefault();
        e.stopPropagation();
        const item = dragged;
        setOver(null);
        if (
          item &&
          !saving &&
          !(key === "uncategorized" && item.kind === "category")
        )
          void move(item, parent);
      },
    };
  }
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!editor || saving) return;
    const values = Object.fromEntries(new FormData(e.currentTarget));
    if (editor.mode === "move") {
      await move(
        { kind: editor.item!.kind, id: editor.item!.id },
        values.parent_id ? Number(values.parent_id) : null,
      );
      return;
    }
    const name = String(values.name || "").trim(),
      code = String(values.code || "").trim();
    if (!name || (editor.mode === "part" && !code)) {
      setFormError("نام و کد را با متن معتبر وارد کنید.");
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      const result =
        editor.mode === "category"
          ? await api("/categories", "POST", { name, parent_id: editor.parent })
          : await api("/parts", "POST", {
              code,
              name,
              unit: values.unit,
              supply: values.supply,
              description: values.description,
              active: true,
              category_id: editor.parent,
            });
      const kind = editor.mode;
      setEditor(null);
      setQuery("");
      setStatus("");
      await refreshAfterChange(result, kind);
      setSuccess(
        kind === "part"
          ? "قطعه در دستهٔ انتخاب‌شده ایجاد شد."
          : "زیردسته ایجاد شد.",
      );
    } catch (e) {
      setFormError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  function partNode(part: Row) {
    return (
      <li key={"part-" + part.id} className="ct-item">
        <div
          className={
            "ct-row ct-part " +
            (selected?.kind === "part" && selected.id === part.id
              ? "selected"
              : "")
          }
          draggable={canEdit && !saving}
          onDragStart={(e) => startDrag(e, { kind: "part", id: part.id })}
          onDragEnd={() => {
            setDragged(null);
            setOver(null);
          }}
        >
          <span className="ct-indent" />
          {canEdit && (
            <span
              className="ct-grip"
              aria-hidden="true"
              {...grip({ kind: "part", id: part.id })}
            >
              ⠿
            </span>
          )}
          <button
            className="ct-select"
            aria-pressed={selected?.kind === "part" && selected.id === part.id}
            onClick={() => setSelected({ kind: "part", ...part })}
          >
            <span
              className={
                "node-symbol " + (part.supply === "MAKE" ? "make" : "buy")
              }
            >
              <Glyph name="box" />
            </span>
            <span>
              <strong>{part.name}</strong>
              <small>
                <bdi>{part.code}</bdi> · {part.unit}
                {!part.active ? " · آرشیو" : ""}
              </small>
            </span>
          </button>
          <span className={"badge " + (part.supply === "MAKE" ? "blue" : "")}>
            {part.supply === "MAKE" ? "ساختنی" : "خریدنی"}
          </span>
          <div className="ct-row-actions">
            {canEdit && (
              <button
                aria-label={"جابه‌جایی " + part.name}
                onClick={() => moveEditor({ kind: "part", ...part })}
              >
                جابه‌جایی
              </button>
            )}
            <button
              aria-label={"صفحه فنی " + part.name}
              onClick={() => onOpenPart(part)}
            >
              صفحه فنی ←
            </button>
          </div>
        </div>
      </li>
    );
  }
  function categoryNode(
    category: Row,
    ancestors: number[] = [],
  ): React.ReactNode {
    if (ancestors.includes(category.id)) return null;
    const categories = (index.children.get(category.id) || []).filter((c) =>
        matches.categories.has(c.id),
      ),
      parts = (index.parts.get(category.id) || []).filter((p) =>
        matches.parts.has(p.id),
      ),
      expanded = isOpen(category.id),
      key = "cat-" + category.id;
    return (
      <li key={key} className="ct-item">
        <div
          className={
            "ct-row ct-category " +
            (selected?.kind === "category" && selected.id === category.id
              ? "selected"
              : "") +
            (over === key ? " drag-over" : "")
          }
          {...dropTarget(category.id, key)}
          draggable={canEdit && !saving}
          onDragStart={(e) =>
            startDrag(e, { kind: "category", id: category.id })
          }
          onDragEnd={() => {
            setDragged(null);
            setOver(null);
          }}
        >
          <button
            className={"branch-toggle " + (expanded ? "is-open" : "")}
            aria-expanded={expanded}
            aria-label={
              (expanded ? "بستن دسته " : "باز کردن دسته ") + category.name
            }
            onClick={() => toggle(category.id)}
          >
            <Glyph name="chevron" />
          </button>
          {canEdit && (
            <span
              className="ct-grip"
              aria-hidden="true"
              {...grip({ kind: "category", id: category.id })}
            >
              ⠿
            </span>
          )}
          <button
            className="ct-select"
            aria-pressed={
              selected?.kind === "category" && selected.id === category.id
            }
            onClick={() => {
              setSelected({ kind: "category", ...category });
              if (!expanded) toggle(category.id);
            }}
          >
            <span className="ct-category-symbol">
              <Glyph name="categories" />
            </span>
            <span>
              <strong>{category.name}</strong>
              <small>
                {count(categories.length)} زیردسته · {count(parts.length)} قطعه
              </small>
            </span>
          </button>
          <div className="ct-row-actions">
            {canEdit && (
              <>
                <button
                  aria-label={"افزودن قطعه در " + category.name}
                  onClick={() => create("part", category.id)}
                >
                  + قطعه
                </button>
                <button
                  aria-label={"افزودن زیردسته در " + category.name}
                  onClick={() => create("category", category.id)}
                >
                  + زیردسته
                </button>
                <button
                  aria-label={"جابه‌جایی دسته " + category.name}
                  onClick={() => moveEditor({ kind: "category", ...category })}
                >
                  جابه‌جایی
                </button>
              </>
            )}
          </div>
        </div>
        {expanded && (
          <ul className="ct-branches">
            {categories.map((c) =>
              categoryNode(c, [...ancestors, category.id]),
            )}
            {parts.map(partNode)}
            {!categories.length && !parts.length && (
              <li className="ct-empty-branch">
                این دسته هنوز موردی مطابق فیلترها ندارد.
                {canEdit && (
                  <button
                    className="text-button"
                    onClick={() => create("part", category.id)}
                  >
                    افزودن اولین قطعه
                  </button>
                )}
              </li>
            )}
          </ul>
        )}
      </li>
    );
  }
  const uncategorized = (index.parts.get(null) || []).filter((p) =>
    matches.parts.has(p.id),
  );
  const contextCategory =
    selected?.kind === "category"
      ? selected.id
      : (selected?.category_id ?? null);
  const forbidden =
    editor?.mode === "move" && editor.item?.kind === "category"
      ? descendants(index.children, editor.item.id)
      : new Set<number>();
  return (
    <div className="catalog-tree">
      {pointerPosition && dragged && (
        <div
          className="ct-drag-ghost"
          style={{ left: pointerPosition.x + 14, top: pointerPosition.y + 14 }}
        >
          <Glyph name={dragged.kind === "category" ? "categories" : "box"} />
          <span>انتقال {dragged.kind === "category" ? "دسته" : "قطعه"}</span>
        </div>
      )}
      <section className="ct-intro">
        <span className="feature-symbol">
          <Glyph name="categories" />
        </span>
        <div>
          <span className="eyebrow">ساختار دسته‌بندی قطعات</span>
          <h2>همهٔ قطعات، در یک نمای پیوسته</h2>
          <p>
            دسته‌ها را باز کنید، قطعه بسازید و جای هر مورد را به‌سادگی تغییر
            دهید.
          </p>
        </div>
        <div className="ct-stat">
          <strong>{count(data.categories.length)}</strong>
          <small>دسته</small>
        </div>
        <div className="ct-stat">
          <strong>{count(data.parts.length)}</strong>
          <small>قطعه</small>
        </div>
      </section>
      {error && (
        <FeatureError message={error} retry={() => setVersion((n) => n + 1)} />
      )}
      {success && (
        <div className="notice success" role="status">
          {success}
        </div>
      )}
      {saving && !editor && (
        <p role="status" className="progress">
          در حال ذخیره جابه‌جایی…
        </p>
      )}
      <div className="ct-toolbar">
        <label>
          جست‌وجو در دسته‌ها و قطعات
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="کد، نام قطعه یا نام دسته…"
          />
        </label>
        <label>
          وضعیت
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">همه وضعیت‌ها</option>
            <option value="true">فعال</option>
            <option value="false">آرشیو</option>
          </select>
        </label>
        {canEdit && (
          <div className="actions">
            <button onClick={() => create("category", null)}>
              دستهٔ اصلی جدید
            </button>
            <button
              className="primary"
              onClick={() => create("part", contextCategory)}
            >
              قطعه جدید
            </button>
          </div>
        )}
      </div>
      {canEdit && (
        <div
          className={"ct-root-target " + (over === "root" ? "drag-over" : "")}
          {...dropTarget(null, "root")}
        >
          <Glyph name="categories" />
          <span>
            <strong>سطح اصلی دسته‌ها</strong>
            <small>
              {dragged
                ? "برای خارج‌کردن از دسته، اینجا رها کنید."
                : "برای انتقال دسته به سطح اصلی یا خارج‌کردن قطعه از دسته، آن را اینجا رها کنید."}
            </small>
          </span>
          <span className="ct-drag-hint">کشیدن و رهاکردن</span>
        </div>
      )}
      <div className="ct-layout">
        <section className="card ct-canvas">
          <div className="card-heading">
            <div>
              <h2>دسته‌ها و قطعات</h2>
              <span className="muted">
                {query
                  ? count(matches.parts.size) + " قطعه مطابق جست‌وجو"
                  : "قطعات برگ‌های این درخت هستند؛ مشخصات فنی جدا باز می‌شود."}
              </span>
            </div>
            <div className="actions">
              <button
                onClick={() => {
                  setOpen(new Set(data.categories.map((c: Row) => c.id)));
                  setClosedSearch(new Set());
                }}
              >
                بازکردن دسته‌ها
              </button>
              <button
                onClick={() => {
                  setOpen(new Set());
                  setClosedSearch(
                    new Set(data.categories.map((c: Row) => c.id)),
                  );
                }}
              >
                بستن دسته‌ها
              </button>
              <button
                aria-label="به‌روزرسانی درخت"
                disabled={loading || saving}
                onClick={() => setVersion((n) => n + 1)}
              >
                ↻
              </button>
            </div>
          </div>
          {loading ? (
            <div className="loading" role="status">
              در حال دریافت درخت…
            </div>
          ) : (
            <ul className="ct-roots" aria-label="درخت دسته‌ها و قطعات">
              {(index.children.get(null) || [])
                .filter((c) => matches.categories.has(c.id))
                .map((c) => categoryNode(c))}
              {(uncategorized.length > 0 || !query) && (
                <li className="ct-item">
                  <div
                    className={
                      "ct-row ct-uncategorized " +
                      (over === "uncategorized" ? "drag-over" : "")
                    }
                    {...dropTarget(null, "uncategorized")}
                  >
                    <Glyph name="box" />
                    <strong>قطعات بدون دسته‌بندی</strong>
                    <span className="count">{count(uncategorized.length)}</span>
                    {canEdit && (
                      <button onClick={() => create("part", null)}>
                        + قطعه
                      </button>
                    )}
                  </div>
                  <ul className="ct-branches">
                    {uncategorized.map(partNode)}
                    {!uncategorized.length && (
                      <li className="ct-empty-branch">
                        قطعه‌ای بدون دسته‌بندی نیست.
                      </li>
                    )}
                  </ul>
                </li>
              )}
              {!matches.categories.size && !uncategorized.length && query && (
                <li>
                  <FeatureEmpty
                    title="موردی پیدا نشد"
                    text="جست‌وجو یا وضعیت قطعات را تغییر دهید."
                  />
                </li>
              )}
            </ul>
          )}
        </section>
        <aside className="card ct-inspector">
          {selected ? (
            <>
              <div className="ct-selection-heading">
                <span className="feature-symbol">
                  <Glyph
                    name={selected.kind === "category" ? "categories" : "box"}
                  />
                </span>
                <small>
                  {selected.kind === "category"
                    ? "دسته‌بندی"
                    : selected.supply === "MAKE"
                      ? "قطعه ساختنی"
                      : "قطعه خریدنی"}
                </small>
                <h2>{selected.name}</h2>
                {selected.code && <bdi className="code">{selected.code}</bdi>}
              </div>
              <div className="ct-selection-body">
                <small>مسیر دسته‌بندی</small>
                <p>
                  {selected.kind === "category"
                    ? pathLabel(selected.id)
                    : pathLabel(selected.category_id)}
                </p>
                {selected.kind === "part" ? (
                  <>
                    <dl className="inspector-facts">
                      <div>
                        <dt>واحد</dt>
                        <dd>{selected.unit}</dd>
                      </div>
                      <div>
                        <dt>وضعیت</dt>
                        <dd>{selected.active ? "فعال" : "آرشیو"}</dd>
                      </div>
                      <div>
                        <dt>اسناد</dt>
                        <dd>{count(selected.document_count || 0)}</dd>
                      </div>
                    </dl>
                    <p>{selected.description || "توضیح فنی ثبت نشده است."}</p>
                    <button
                      className="primary"
                      onClick={() => onOpenPart(selected)}
                    >
                      باز کردن صفحه فنی
                    </button>
                  </>
                ) : canEdit ? (
                  <>
                    <button
                      className="primary"
                      onClick={() => create("part", selected.id)}
                    >
                      افزودن قطعه به این دسته
                    </button>
                    <button onClick={() => create("category", selected.id)}>
                      افزودن زیردسته
                    </button>
                  </>
                ) : null}
                {canEdit && (
                  <button onClick={() => moveEditor(selected)}>
                    جابه‌جایی {selected.kind === "category" ? "دسته" : "قطعه"}
                  </button>
                )}
              </div>
            </>
          ) : (
            <div className="inspector-placeholder">
              <span className="feature-symbol">
                <Glyph name="categories" />
              </span>
              <h3>یک دسته یا قطعه را انتخاب کنید</h3>
              <p>مشخصات و عملیات همان مورد در این بخش در دسترس است.</p>
              {canEdit && (
                <p className="help">
                  جابه‌جایی هم با کشیدن روی دستهٔ مقصد و هم با دکمهٔ «جابه‌جایی»
                  انجام می‌شود.
                </p>
              )}
            </div>
          )}
        </aside>
      </div>
      <dialog
        ref={dialog}
        className="ct-dialog"
        aria-labelledby="ct-editor-title"
        onCancel={(e) => {
          if (saving || !requestLeave()) e.preventDefault();
          else {setEditorDirty(false);setEditor(null);}
        }}
        onClose={() => {
          if (!saving) setEditor(null);
        }}
      >
        <div className="ct-dialog-heading">
          <h2 id="ct-editor-title">
            {editor?.mode === "move"
              ? "جابه‌جایی " + editor.item?.name
              : editor?.mode === "part"
                ? "قطعه جدید"
                : "دسته‌بندی جدید"}
          </h2>
          <button
            className="icon-button"
            disabled={saving}
            aria-label="بستن فرم"
            onClick={() => {if(requestLeave()){setEditorDirty(false);setEditor(null);}}}
          >
            ×
          </button>
        </div>
        {editor && (
          <form
            key={editor.mode + ":" + editor.parent + ":" + editor.item?.id}
            onChange={()=>setEditorDirty(true)}
            onSubmit={submit}
          >
            {editor.mode !== "move" && (
              <p className="help">
                ساخت در:{" "}
                {editor.parent === null
                  ? editor.mode === "category"
                    ? "سطح اصلی دسته‌ها"
                    : "بدون دسته‌بندی"
                  : pathLabel(editor.parent)}
              </p>
            )}
            {formError && (
              <div className="notice error" role="alert">
                {formError}
              </div>
            )}
            <fieldset
              className={
                editor.mode === "part" ? "form-grid" : "ct-single-form"
              }
              disabled={saving}
            >
              {editor.mode === "move" ? (
                <label>
                  دستهٔ مقصد
                  <select name="parent_id" defaultValue={editor.parent ?? ""}>
                    <option value="">
                      {editor.item?.kind === "category"
                        ? "سطح اصلی دسته‌ها"
                        : "بدون دسته‌بندی"}
                    </option>
                    {data.categories
                      .filter((c: Row) => !forbidden.has(c.id))
                      .map((c: Row) => (
                        <option key={c.id} value={c.id}>
                          {pathLabel(c.id)}
                        </option>
                      ))}
                  </select>
                </label>
              ) : (
                <>
                  {editor.mode === "part" && (
                    <label>
                      کد قطعه
                      <input name="code" required maxLength={100} dir="ltr" />
                    </label>
                  )}
                  <label>
                    {editor.mode === "part" ? "نام قطعه" : "نام دسته"}
                    <input
                      name="name"
                      required
                      maxLength={editor.mode === "part" ? 300 : 200}
                    />
                  </label>
                  {editor.mode === "part" && (
                    <>
                      <label>
                        نوع تأمین
                        <select name="supply">
                          <option value="BUY">خریدنی</option>
                          <option value="MAKE">ساختنی</option>
                        </select>
                      </label>
                      <label>
                        واحد مصرف
                        <input name="unit" required defaultValue="عدد" />
                      </label>
                      <label className="full">
                        توضیحات
                        <textarea name="description" rows={3} />
                      </label>
                    </>
                  )}
                </>
              )}
              <div className="form-actions full">
                <button className="primary">
                  {saving
                    ? "در حال ذخیره…"
                    : editor.mode === "move"
                      ? "ذخیره جابه‌جایی"
                      : editor.mode === "part"
                        ? "ایجاد قطعه"
                        : "ایجاد دسته"}
                </button>
                <button type="button" onClick={() => {if(requestLeave()){setEditorDirty(false);setEditor(null);}}}>
                  انصراف
                </button>
              </div>
            </fieldset>
          </form>
        )}
      </dialog>
    </div>
  );
}
