import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Api, Row, count, Glyph, FeatureEmpty } from "./shared";
import { catalogIndex, categoryPath, descendants, normalize } from "./catalog";
import "./production-tools.css";
export default function ProductSelector({
  api,
  value,
  onChange,
}: {
  api: Api;
  value: string;
  onChange: (value: string) => void;
}) {
  const [data, setData] = useState<Row>({ categories: [], parts: [] }),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [revision, setRevision] = useState(0);
  const [opened, setOpened] = useState(false),
    [query, setQuery] = useState(""),
    [category, setCategory] = useState<number | null>(null),
    [archived, setArchived] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null),
    search = useRef<HTMLInputElement>(null),
    id = useId();
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api("/catalog", "GET", undefined, false, controller.signal)
      .then(setData)
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [revision]);
  useEffect(() => {
    if (opened && !dialog.current?.open) {
      dialog.current?.showModal();
      search.current?.focus();
    }
    if (!opened && dialog.current?.open) dialog.current?.close();
  }, [opened]);
  const index = useMemo(() => catalogIndex(data), [data]);
  const label = (id: number | null | undefined) =>
    categoryPath(index.categories, id)
      .map((c) => c.name)
      .join(" / ") || "بدون دسته‌بندی";
  const selected = data.parts.find((p: Row) => String(p.id) === value);
  const items = useMemo(() => {
    const allowed =
        category === null ? null : descendants(index.children, category),
      text = normalize(query);
    return data.parts.filter(
      (p: Row) =>
        p.supply === "MAKE" &&
        (archived || p.active) &&
        (!allowed || allowed.has(p.category_id)) &&
        (!text ||
          normalize(
            p.code + " " + p.name + " " + label(p.category_id),
          ).includes(text)),
    );
  }, [data, index, category, query, archived]);
  const folders = query
    ? data.categories.filter((c: Row) =>
        normalize(label(c.id)).includes(normalize(query)),
      )
    : index.children.get(category) || [];
  function enter(id: number | null) {
    setCategory(id);
    setQuery("");
  }
  return (
    <div className="product-selector">
      <label htmlFor={id}>محصول یا مجموعهٔ ساختنی</label>
      <button
        type="button"
        id={id}
        className={"product-selector-trigger " + (selected ? "has-value" : "")}
        aria-haspopup="dialog"
        onClick={() => setOpened(true)}
      >
        <span className="node-symbol make">
          <Glyph name="box" />
        </span>
        <span>
          {selected ? (
            <>
              <strong>{selected.name}</strong>
              <small>
                <bdi>{selected.code}</bdi> · {label(selected.category_id)}
              </small>
            </>
          ) : (
            <>
              <strong>انتخاب محصول برای تولید</strong>
              <small>جست‌وجوی نام قطعه، کد یا دسته‌بندی</small>
            </>
          )}
        </span>
        <span className="product-select-chevron" aria-hidden="true">
          ⌄
        </span>
      </button>
      <dialog
        ref={dialog}
        className="product-picker-dialog"
        aria-labelledby={id + "-title"}
        onCancel={() => setOpened(false)}
        onClose={() => setOpened(false)}
      >
        <div className="product-picker-heading">
          <div>
            <span className="eyebrow">کتابخانه محصولات ساختنی</span>
            <h2 id={id + "-title"}>محصول مورد نظر را انتخاب کنید</h2>
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="بستن انتخاب‌گر محصول"
            onClick={() => setOpened(false)}
          >
            ×
          </button>
        </div>
        <div className="product-picker-search">
          <label>
            جست‌وجوی قطعه یا دسته‌بندی
            <input
              ref={search}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="مثلاً نام محصول، کد یا نام دسته…"
            />
          </label>
          <label className="picker-archive">
            <input
              type="checkbox"
              checked={archived}
              onChange={(e) => setArchived(e.target.checked)}
            />
            نمایش قطعات آرشیو
          </label>
        </div>
        <nav className="product-picker-path" aria-label="مسیر انتخاب محصول">
          <button type="button" onClick={() => enter(null)}>
            همه دسته‌ها
          </button>
          {categoryPath(index.categories, category).map((c) => (
            <React.Fragment key={c.id}>
              <span>/</span>
              <button
                type="button"
                aria-current={c.id === category ? "location" : undefined}
                onClick={() => enter(c.id)}
              >
                {c.name}
              </button>
            </React.Fragment>
          ))}
        </nav>
        {error ? (
          <div className="notice error" role="alert">
            {error}
            <button type="button" onClick={() => setRevision((n) => n + 1)}>
              تلاش مجدد
            </button>
          </div>
        ) : loading ? (
          <div className="loading" role="status">
            در حال دریافت محصولات…
          </div>
        ) : (
          <>
            <div
              className="product-picker-categories"
              aria-label="دسته‌های قابل انتخاب"
            >
              {folders.map((c: Row) => (
                <button type="button" key={c.id} onClick={() => enter(c.id)}>
                  <Glyph name="categories" />
                  <span>{c.name}</span>
                  <small>←</small>
                </button>
              ))}
            </div>
            <div className="product-picker-list-heading">
              <strong>
                {query ? "نتیجهٔ جست‌وجو" : "محصولات این شاخه و زیردسته‌ها"}
              </strong>
              <span>{count(items.length)} محصول</span>
            </div>
            <div className="product-picker-results">
              {items.length ? (
                items.map((p: Row) => (
                  <button
                    type="button"
                    className={
                      "product-option " +
                      (String(p.id) === value ? "selected" : "")
                    }
                    key={p.id}
                    aria-pressed={String(p.id) === value}
                    onClick={() => {
                      onChange(String(p.id));
                      setOpened(false);
                    }}
                  >
                    <span className="node-symbol make">
                      <Glyph name="box" />
                    </span>
                    <span>
                      <strong>{p.name}</strong>
                      <small>
                        <bdi>{p.code}</bdi> · {p.unit} · {label(p.category_id)}
                      </small>
                    </span>
                    <span className="badge blue">
                      {String(p.id) === value ? "انتخاب‌شده" : "انتخاب"}
                    </span>
                  </button>
                ))
              ) : (
                <FeatureEmpty
                  title="محصول ساختنی پیدا نشد"
                  text="دسته یا عبارت جست‌وجو را تغییر دهید. تنها محصولات ساختنی قابل انتخاب هستند."
                />
              )}
            </div>
          </>
        )}
      </dialog>
    </div>
  );
}
