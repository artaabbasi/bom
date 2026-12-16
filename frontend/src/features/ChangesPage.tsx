import {requestLeave, useUnsavedChanges, viewTop} from "./view-navigation";
import React, { useEffect, useRef, useState } from "react";
import { Api, Row, decimal } from "./shared";
import { dualTimestamp as formatTimestamp } from "./calendar";
import "./changes.css";
import {
  changeDifferences,
  draftInput,
  requestView,
  Difference,
} from "./change-diff";

const statuses: Row = {
  draft: "پیش‌نویس",
  submitted: "در انتظار بررسی",
  approved: "تأییدشده",
  rejected: "ردشده",
};
const labels: Row = {
  code: "کد",
  name: "نام",
  description: "توضیحات",
  unit: "واحد",
  supply: "نوع تأمین",
  active: "فعال",
  category_id: "دسته‌بندی",
  parent_id: "والد",
  bom: "اجزای مستقیم",
  documents: "اسناد",
};
const actions: Row = {
  draft_created: "ایجاد پیش‌نویس",
  draft_saved: "ذخیره پیش‌نویس",
  submitted: "ارسال برای بررسی",
  approved: "تأیید و اعمال",
  rejected: "رد درخواست",
  direct: "ثبت مستقیم مدیر",
  file_staged: "افزودن فایل به پیش‌نویس",
};

export default function ChangesPage({
  api,
  admin,
  username,
  initialId,
  onChanged,
}: {
  api: Api;
  admin: boolean;
  username: string;
  initialId?: number;
  onChanged: () => void;
}) {
  const [rows, setRows] = useState<Row[]>([]),
    [selected, setSelected] = useState<Row | null>(null),
    [payload, setPayload] = useState<Row>({
      fields: {},
      bom: [],
      documents: [],
    });
  const [catalog, setCatalog] = useState<Row>({ parts: [], categories: [] }),
    [status, setStatus] = useState(admin ? "submitted" : ""),
    [page, setPage] = useState(1);
  const [note, setNote] = useState(""),
    [review, setReview] = useState(""),
    [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  const editable = selected
    ? requestView(selected.status, selected.owner_name, username).editable
    : false;
  const latest = useRef({ selected, payload, note, busy });
  latest.current = { selected, payload, note, busy };
  const differences = selected
    ? changeDifferences(
        selected.before,
        selected.status === "approved" && selected.after
          ? selected.after
          : payload,
      )
    : [];
  const dirty = Boolean(selected && editable && (JSON.stringify(payload)!==JSON.stringify(draftInput(selected.payload)) || note!==selected.note));
  useUnsavedChanges(dirty || Boolean(review));
  const listScroll=useRef(0);
  const listSequence = useRef(0);
  const openSequence = useRef(0);
  function adopt(row: Row) {
    setSelected(row);
    setPayload(draftInput(row.payload));
    setNote(row.note);
    setReview("");
  }
  async function synchronize() {
    const state = latest.current;
    await load();
    if (state.selected) {
      const row = await api("/changes/" + state.selected.id);
      const current = latest.current;
      if (!current.selected || current.selected.id !== row.id) return;
      if (row.version !== current.selected.version) {
        const changed =
          JSON.stringify(current.payload) !==
            JSON.stringify(draftInput(current.selected.payload)) ||
          current.note !== current.selected.note;
        if (!changed || row.status !== "draft") {
          adopt(row);
          if (row.status === "approved") {
            setCatalog(await api("/catalog"));
            onChanged();
          }
        } else
          setMessage(
            "نسخه تازه‌ای ذخیره شده است؛ پیش از ادامه درخواست را دوباره باز کنید.",
          );
      }
    }
  }
  async function load() {
    const sequence = ++listSequence.current;
    const result = await api(
      "/changes?" + new URLSearchParams({ status, page: String(page) }),
    );
    if (sequence === listSequence.current) setRows(result);
  }
  async function open(id: number) {
    const sequence = ++openSequence.current;
    const row = await api("/changes/" + id);
    if (sequence === openSequence.current) {
      if(!latest.current.selected)listScroll.current=window.scrollY;
      adopt(row);
      viewTop();
      setError("");
    }
  }
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await fn();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void run(async () => {
      await load();
      setCatalog(await api("/catalog"));
    });
  }, [status, page]);
  useEffect(() => {
    let alive = true,
      refreshing = false;
    const refresh = async () => {
      if (
        !alive ||
        refreshing ||
        latest.current.busy ||
        document.visibilityState === "hidden"
      )
        return;
      refreshing = true;
      try {
        await synchronize();
      } catch {
      } finally {
        refreshing = false;
      }
    };
    const timer = window.setInterval(refresh, 8000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [status, page, selected?.id, username]);
  useEffect(() => {
    if (selected?.id)
      document
        .querySelector(".change-detail")
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [selected?.id]);
  useEffect(() => {
    if (initialId) void run(() => open(initialId));
  }, [initialId]);
  function field(key: string, value: any) {
    setPayload((p) => ({ ...p, fields: { ...p.fields, [key]: value } }));
  }
  async function save() {
    const r = await api("/changes/" + selected!.id, "PUT", {
      version: selected!.version,
      payload,
      note,
    });
    await open(r.id);
    await load();
    return r;
  }
  async function start(kind: string) {
    await run(async () => {
      const r = await api("/changes", "POST", { entity_type: kind });
      await open(r.id);
      await load();
    });
  }
  function value(key: string, v: any): string {
    if (v == null) return "—";
    if (key === "category_id" || key === "parent_id")
      return catalog.categories.find((c: Row) => c.id === v)?.name || String(v);
    if (key === "active") return v ? "بله" : "خیر";
    if (key === "supply") return v === "MAKE" ? "ساختنی" : "خریدنی";
    return String(v);
  }
  function relationships(data: Row | undefined, key: string) {
    if (!data?.[key]?.length) return <span className="muted">—</span>;
    return (
      <ul>
        {data[key].map((x: Row, i: number) => (
          <li key={i}>
            {key === "bom"
              ? `${catalog.parts.find((p: Row) => p.id === x.component_part_id)?.code || x.component_part_id} · ${decimal(x.quantity)} · ${x.note || ""}`
              : `${x.title} · ${x.kind} · ${x.drawing || "—"} · ${x.revision || "—"}`}
          </li>
        ))}
      </ul>
    );
  }
  function differenceLabel(d: Difference) {
    if (d.scope === "fields") return labels[d.field] || d.field;
    if (d.scope === "bom")
      return `جزء ${catalog.parts.find((p: Row) => p.id === Number(d.target))?.code || d.target} · ${d.field === "entry" ? "رابطه" : d.field === "quantity" ? "مقدار مصرف" : "یادداشت"}`;
    const target = [
      ...(selected?.before?.documents || []),
      ...(selected?.after?.documents || []),
      ...(payload.documents || []),
    ].find(
      (x: Row) => (x.id ? "id:" + x.id : "upload:" + x.upload_id) === d.target,
    );
    const caption = `سند «${target?.title || "جدید"}» · ${{ title: "عنوان", kind: "نوع سند", drawing: "شماره نقشه", revision: "بازنگری", entry: "فایل" }[d.field] || d.field}`;
    return (
      <>
        <span>{caption}</span>
        {target && (
          <button
            className="change-file-link"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const path = target.id
                  ? `/documents/${target.id}/download`
                  : `/changes/${selected!.id}/files/${target.upload_id}`;
                const blob = await api(path, "GET", undefined, true);
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = target.original || target.title;
                a.click();
                URL.revokeObjectURL(url);
              })
            }
          >
            دریافت سند
          </button>
        )}
      </>
    );
  }
  function differenceValue(d: Difference, v: any): React.ReactNode {
    if (d.scope === "fields") return value(d.field, v);
    if (v == null) return "—";
    if (d.field === "entry") return relationships({ [d.scope]: [v] }, d.scope);
    return d.field === "quantity" ? decimal(v) : v || "—";
  }
  return (
    <div className="changes-workspace">
      <section className="card" hidden={Boolean(selected)}>
        <div className="card-heading">
          <div>
            <h2>{admin ? "بررسی درخواست‌ها و تغییرات" : "درخواست‌های من"}</h2>
            <p>
              پیش‌نویس را ذخیره کنید و پس از تکمیل برای بررسی بفرستید. تا تأیید
              مدیر، اطلاعات اصلی تغییر نمی‌کند.
            </p>
          </div>
          <div className="actions">
            <button onClick={() => void start("part")} disabled={busy}>
              پیش‌نویس قطعه جدید
            </button>
            <button onClick={() => void start("category")} disabled={busy}>
              پیش‌نویس دسته جدید
            </button>
          </div>
        </div>
        <label className="change-filter">
          وضعیت
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">همه وضعیت‌ها</option>
            {Object.entries(statuses).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <div className="change-table-scroll">
          <table>
            <thead>
              <tr>
                {[
                  "درخواست",
                  "موضوع",
                  "وضعیت",
                  "ثبت‌کننده",
                  "آخرین تغییر",
                  "",
                ].map((h, i) => (
                  <th key={i}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>#{r.id}</td>
                  <td>
                    {r.payload.fields.name}
                    <small>
                      {r.entity_type === "part" ? "قطعه" : "دسته‌بندی"} ·{" "}
                      {r.direct
                        ? "ثبت مستقیم مدیر"
                        : r.before
                          ? "ویرایش"
                          : "ایجاد"}
                    </small>
                  </td>
                  <td>
                    <span className={"change-status " + r.status}>
                      {statuses[r.status]}
                    </span>
                  </td>
                  <td>{r.owner_name}</td>
                  <td>{formatTimestamp(r.updated_at)}</td>
                  <td>
                    <button onClick={() => void run(() => open(r.id))}>
                      بازکردن
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && <p className="muted">درخواستی در این فهرست نیست.</p>}
        <div className="actions">
          <button
            disabled={page === 1 || busy}
            onClick={() => setPage((p) => p - 1)}
          >
            قبلی
          </button>
          <span>صفحه {page}</span>
          <button
            disabled={rows.length < 50 || busy}
            onClick={() => setPage((p) => p + 1)}
          >
            بعدی
          </button>
          <button disabled={busy} onClick={() => void run(synchronize)}>
            به‌روزرسانی
          </button>
        </div>
      </section>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {message && (
        <div className="notice success" role="status">
          {message}
        </div>
      )}
      {selected && (
        <section className="card change-detail">
          <div className="card-heading">
            <div>
              <h2>
                درخواست #{selected.id} · {selected.payload.fields.name}
              </h2>
              <p>
                {statuses[selected.status]} · ثبت‌کننده: {selected.owner_name} ·
                نسخه {selected.version}
              </p>
            </div>
            <button disabled={busy} onClick={() => {if(requestLeave()){setSelected(null);setReview("");requestAnimationFrame(()=>window.scrollTo(0,listScroll.current));}}}>بازگشت به فهرست درخواست‌ها</button>
          </div>
          <div
            className={"change-state-banner " + selected.status}
            role="status"
          >
            <strong>{statuses[selected.status]}</strong>
            <span>
              {selected.status === "draft"
                ? editable
                  ? "اطلاعات را تکمیل و ذخیره کنید، سپس برای بررسی بفرستید."
                  : "این پیش‌نویس هنوز از طرف صاحب آن ارسال نشده است."
                : selected.status === "submitted"
                  ? "نسخه ارسالی ثابت است و منتظر تصمیم مدیر است."
                  : selected.status === "approved"
                    ? "بررسی تمام شده و تغییرات در اطلاعات اصلی اعمال شده است."
                    : "بررسی تمام شده و اطلاعات اصلی تغییر نکرده است."}
            </span>
            {selected.decided_at && (
              <small>
                بازبین: {selected.reviewer_name} ·{" "}
                {formatTimestamp(selected.decided_at)} ·{" "}
                {selected.review_note || "بدون توضیح"}
              </small>
            )}
          </div>
          {!editable && selected.note && <p>توضیح درخواست: {selected.note}</p>}
          {editable && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  await save();
                  setMessage(
                    "پیش‌نویس ذخیره شد؛ هنوز در داده اصلی اعمال نشده است.",
                  );
                });
              }}
            >
              {payload.category_request_id && <p role="note">دسته والد از درخواست #{payload.category_request_id} تعیین می‌شود. ابتدا آن درخواست را تأیید کنید؛ انتخاب دسته زیر پس از تأیید والد جایگزین می‌شود.</p>}
              <fieldset disabled={!editable || busy} className="change-fields">
                {selected.entity_type === "part" && (
                  <label>
                    کد
                    <input
                      required
                      maxLength={100}
                      value={payload.fields.code || ""}
                      dir="ltr"
                      onChange={(e) => field("code", e.target.value)}
                    />
                  </label>
                )}
                <label>
                  نام
                  <input
                    required
                    value={payload.fields.name || ""}
                    onChange={(e) => field("name", e.target.value)}
                  />
                </label>
                <label>
                  {selected.entity_type === "part" ? "دسته‌بندی" : "دسته والد"}
                  <select
                    value={
                      (selected.entity_type === "part"
                        ? payload.fields.category_id
                        : payload.fields.parent_id) || ""
                    }
                    onChange={(e) =>
                      field(
                        selected.entity_type === "part"
                          ? "category_id"
                          : "parent_id",
                        e.target.value ? Number(e.target.value) : null,
                      )
                    }
                  >
                    <option value="">بدون دسته / والد</option>
                    {catalog.categories
                      .filter(
                        (c: Row) =>
                          selected.entity_type === "part" ||
                          c.id !== selected.entity_id,
                      )
                      .map((c: Row) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                  </select>
                </label>
                {selected.entity_type === "part" && (
                  <>
                    <label>
                      واحد
                      <input
                        required
                        value={payload.fields.unit || ""}
                        onChange={(e) => field("unit", e.target.value)}
                      />
                    </label>
                    <label>
                      نوع تأمین
                      <select
                        value={payload.fields.supply}
                        onChange={(e) => field("supply", e.target.value)}
                      >
                        <option value="BUY">خریدنی</option>
                        <option value="MAKE">ساختنی</option>
                      </select>
                    </label>
                    <label>
                      وضعیت
                      <select
                        value={String(payload.fields.active)}
                        onChange={(e) =>
                          field("active", e.target.value === "true")
                        }
                      >
                        <option value="true">فعال</option>
                        <option value="false">آرشیو</option>
                      </select>
                    </label>
                    <label className="full">
                      توضیحات
                      <textarea
                        value={payload.fields.description || ""}
                        onChange={(e) => field("description", e.target.value)}
                      />
                    </label>
                  </>
                )}
                <label className="full">
                  توضیح درخواست
                  <textarea
                    maxLength={4000}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />
                </label>
              </fieldset>
              {selected.entity_type === "part" && (
                <>
                  <h3>اجزای مستقیم BOM</h3>
                  <p className="muted">
                    مقدار مصرف هر جزء برای یک واحد از این قطعه است.
                  </p>
                  <fieldset
                    disabled={!editable || busy}
                    className="change-lines"
                  >
                    {(payload.bom || []).map((l: Row, i: number) => (
                      <div className="change-line" key={i}>
                        <label>
                          جزء
                          <select
                            value={l.component_part_id || ""}
                            required
                            onChange={(e) =>
                              setPayload((p) => ({
                                ...p,
                                bom: p.bom.map((x: Row, j: number) =>
                                  i === j
                                    ? {
                                        ...x,
                                        component_part_id: Number(
                                          e.target.value,
                                        ),
                                      }
                                    : x,
                                ),
                              }))
                            }
                          >
                            <option value="">انتخاب قطعه</option>
                            {catalog.parts
                              .filter((p: Row) => p.id !== selected.entity_id)
                              .map((p: Row) => (
                                <option key={p.id} value={p.id}>
                                  {p.code} — {p.name} ({p.unit})
                                </option>
                              ))}
                          </select>
                        </label>
                        <label>
                          مقدار
                          <input
                            required
                            inputMode="decimal"
                            dir="ltr"
                            value={l.quantity}
                            onChange={(e) =>
                              setPayload((p) => ({
                                ...p,
                                bom: p.bom.map((x: Row, j: number) =>
                                  i === j
                                    ? { ...x, quantity: e.target.value }
                                    : x,
                                ),
                              }))
                            }
                          />
                        </label>
                        <label>
                          یادداشت
                          <input
                            value={l.note || ""}
                            onChange={(e) =>
                              setPayload((p) => ({
                                ...p,
                                bom: p.bom.map((x: Row, j: number) =>
                                  i === j ? { ...x, note: e.target.value } : x,
                                ),
                              }))
                            }
                          />
                        </label>
                        <button
                          type="button"
                          onClick={() =>
                            setPayload((p) => ({
                              ...p,
                              bom: p.bom.filter((_: Row, j: number) => i !== j),
                            }))
                          }
                        >
                          حذف رابطه
                        </button>
                      </div>
                    ))}
                    {editable && (
                      <button
                        type="button"
                        onClick={() =>
                          setPayload((p) => ({
                            ...p,
                            bom: [
                              ...(p.bom || []),
                              { component_part_id: 0, quantity: "1", note: "" },
                            ],
                          }))
                        }
                      >
                        + افزودن جزء
                      </button>
                    )}
                  </fieldset>
                  <h3>اسناد</h3>
                  <fieldset className="change-lines">
                    {(payload.documents || []).map((d: Row, i: number) => (
                      <div
                        className="change-doc"
                        key={d.id || "u" + d.upload_id}
                      >
                        {["title", "kind", "drawing", "revision"].map(
                          (k, j) => (
                            <label key={k}>
                              {["عنوان", "نوع سند", "شماره نقشه", "بازنگری"][j]}
                              <input
                                disabled={!editable || busy}
                                required={j < 2}
                                value={d[k]}
                                onChange={(e) =>
                                  setPayload((p) => ({
                                    ...p,
                                    documents: p.documents.map(
                                      (x: Row, n: number) =>
                                        n === i
                                          ? { ...x, [k]: e.target.value }
                                          : x,
                                    ),
                                  }))
                                }
                              />
                            </label>
                          ),
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            void run(async () => {
                              const path = d.id
                                ? `/documents/${d.id}/download`
                                : `/changes/${selected.id}/files/${d.upload_id}`;
                              const blob = await api(
                                path,
                                "GET",
                                undefined,
                                true,
                              );
                              const url = URL.createObjectURL(blob);
                              const a = document.createElement("a");
                              a.href = url;
                              a.download = d.title;
                              a.click();
                              URL.revokeObjectURL(url);
                            })
                          }
                        >
                          دریافت فایل
                        </button>
                      </div>
                    ))}
                  </fieldset>
                  {editable && (
                    <label className="change-upload">
                      افزودن فایل به پیش‌نویس
                      <input
                        type="file"
                        disabled={busy}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file)
                            void run(async () => {
                              const saved = await save();
                              const form = new FormData();
                              form.append("file", file);
                              form.append("version", String(saved.version));
                              const r = await api(
                                `/changes/${selected.id}/files`,
                                "POST",
                                form,
                              );
                              await open(r.id);
                              await load();
                              setMessage("فایل فقط در پیش‌نویس ذخیره شد.");
                            });
                          e.target.value = "";
                        }}
                      />
                    </label>
                  )}
                </>
              )}
              {editable && (
                <div className="change-footer">
                  <button className="primary" disabled={busy}>
                    ذخیره پیش‌نویس
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      const form = document.querySelector<HTMLFormElement>(
                        ".change-detail form",
                      );
                      if (!form?.reportValidity()) return;
                      void run(async () => {
                        const saved = await save();
                        await api(`/changes/${selected.id}/submit`, "POST", {
                          version: saved.version,
                        });
                        await open(saved.id);
                        await load();
                        setMessage("درخواست برای بررسی مدیر ارسال شد.");
                      });
                    }}
                  >
                    ذخیره و ارسال برای بررسی
                  </button>
                </div>
              )}
            </form>
          )}
          {selected.status === "rejected" &&
            selected.owner_name === username && (
              <button
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const r = await api("/changes", "POST", {
                      entity_type: selected.entity_type,
                      entity_id: selected.entity_id,
                    });
                    await open(r.id);
                    await load();
                  })
                }
              >
                پیش‌نویس تازه برای اصلاح
              </button>
            )}
          <h3>
            تغییرات {selected.status === "approved" ? "اعمال‌شده" : "پیشنهادی"}
          </h3>
          <div className="change-table-scroll">
            <table className="change-diff">
              <thead>
                <tr>
                  <th>مورد</th>
                  <th>قبل از درخواست</th>
                  <th>
                    {selected.status === "approved" ? "پس از اعمال" : "پیشنهاد"}
                  </th>
                </tr>
              </thead>
              <tbody>
                {differences.map((d, i) => (
                  <tr key={i} className="changed">
                    <th>{differenceLabel(d)}</th>
                    <td>{differenceValue(d, d.before)}</td>
                    <td>{differenceValue(d, d.after)}</td>
                  </tr>
                ))}
                {!differences.length && (
                  <tr>
                    <td colSpan={3}>تغییری نسبت به اطلاعات اصلی وجود ندارد.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {admin && selected.status === "submitted" && (
            <div className="change-review">
              <h3>تصمیم مدیر</h3>
              <label>
                توضیح بررسی (برای رد الزامی است)
                <textarea
                  maxLength={4000}
                  value={review}
                  onChange={(e) => setReview(e.target.value)}
                />
              </label>
              <div className="actions">
                <button
                  disabled={busy}
                  className="primary"
                  onClick={() =>
                    void run(async () => {
                      await api(`/changes/${selected.id}/approve`, "POST", {
                        version: selected.version,
                        note: review,
                      });
                      setSelected(null);
                      setReview("");
                      await load();
                      setCatalog(await api("/catalog"));
                      onChanged();
                      setMessage("درخواست تأیید و به صورت یکپارچه اعمال شد.");
                    })
                  }
                >
                  تأیید و اعمال
                </button>
                <button
                  disabled={busy || !review.trim()}
                  onClick={() =>
                    void run(async () => {
                      await api(`/changes/${selected.id}/reject`, "POST", {
                        version: selected.version,
                        note: review,
                      });
                      setSelected(null);
                      setReview("");
                      await load();
                      setMessage("درخواست رد شد؛ داده اصلی تغییر نکرد.");
                    })
                  }
                >
                  رد درخواست
                </button>
              </div>
            </div>
          )}
          <details className="change-history">
            <summary>سوابق درخواست و نسخه‌های ثبت‌شده</summary>
            <ol className="change-timeline">
              {selected.events?.map((e: Row) => (
                <li key={e.id}>
                  <strong>{actions[e.action] || e.action}</strong> ·{" "}
                  {e.actor_name}
                  <small>{formatTimestamp(e.occurred_at)}</small>
                  {e.note && <p>{e.note}</p>}
                  <details>
                    <summary>نسخه ثبت‌شده در این گام</summary>
                    <dl>
                      {Object.entries(e.payload.fields).map(([k, v]) => (
                        <React.Fragment key={k}>
                          <dt>{labels[k] || k}</dt>
                          <dd>{value(k, v)}</dd>
                        </React.Fragment>
                      ))}
                    </dl>
                    {selected.entity_type === "part" && (
                      <>
                        <h4>اجزای مستقیم</h4>
                        {relationships(e.payload, "bom")}
                        <h4>اسناد</h4>
                        {relationships(e.payload, "documents")}
                      </>
                    )}
                  </details>
                </li>
              ))}
            </ol>
          </details>
        </section>
      )}
    </div>
  );
}
