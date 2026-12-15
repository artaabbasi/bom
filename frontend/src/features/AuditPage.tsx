import React, { useEffect, useState } from "react";
import { Api, Row, count, decimal, Glyph, FeatureEmpty, FeatureError } from "./shared";

import DateInput from "./DateInput";
import { dualDate, dualTimestamp } from "./calendar";

const entities: Row = {
  part: "قطعه",
  category: "دسته‌بندی",
  bom: "رابطه BOM",
  document: "سند",
  user: "کاربر",
  session: "نشست و ورود",
  report: "گزارش تولید",
  order: "سفارش تولید",
  catalog: "کاتالوگ قطعات",
  request: "درخواست",
  audit: "تاریخچه",
};
const actions: Row = {
  create: "ایجاد",
  update: "ویرایش",
  delete: "حذف",
  login: "ورود موفق",
  login_failed: "ورود ناموفق",
  logout: "خروج",
  denied: "دسترسی ردشده",
  failed: "عملیات ناموفق",
  preview: "پیش‌نمایش گزارش",
  export: "دریافت خروجی",
  download: "درخواست دانلود",
};
const fields: Row = {
  id: "شناسه",
  code: "کد قطعه",
  name: "نام",
  description: "توضیحات",
  unit: "واحد",
  supply: "نوع تأمین",
  active: "وضعیت",
  category_id: "دسته‌بندی",
  parent_id: "دسته والد",
  parent_part_id: "قطعه والد",
  component_part_id: "قطعه جزء",
  quantity: "مقدار مصرف",
  note: "یادداشت",
  part_id: "قطعه",
  title: "عنوان سند",
  kind: "نوع سند",
  original: "نام فایل",
  size: "حجم فایل (بایت)",
  drawing: "شماره نقشه",
  revision: "بازنگری",
  username: "نام کاربری",
  role: "سطح دسترسی",
  password: "رمز عبور",
  customer_name: "سفارش‌دهنده",
  order_number: "شماره سفارش",
  due_date: "موعد تحویل",
  stages: "مراحل تولید",
  version: "نسخه سفارش",
  notes: "یادداشت سفارش",
};
const roles: Row = {
  admin: "مدیر سیستم",
  editor: "ویرایشگر",
  viewer: "مشاهده‌گر",
};
function value(data: Row | null, key: string) {
  if (key === "password") return "محرمانه؛ مقدار ذخیره نمی‌شود";
  if (
    !data ||
    data[key] === undefined ||
    data[key] === null ||
    data[key] === ""
  )
    return "—";
  if (data[key.replace(/_id$/, "_label")])
    return data[key.replace(/_id$/, "_label")];
  if (key === "supply") return data[key] === "MAKE" ? "ساختنی" : "خریدنی";
  if (key === "active") return data[key] ? "فعال" : "آرشیو";
  if (key === "role") return roles[data[key]] || data[key];
  if (key === "due_date") return dualDate(data[key]);
  if (key === "quantity") return decimal(data[key]);
  if (key === "stages") return data[key].map((s: Row, i: number) => `مرحله ${count(i + 1)}: قطعه ${s.part_id}، مقدار ${decimal(s.quantity)}، موعد ${dualDate(s.due_date)}`).join(" / ");
  return String(data[key]);
}
function device(agent: string) {
  const os = /Android/i.test(agent)
    ? "اندروید"
    : /iPhone|iPad/i.test(agent)
      ? "iOS"
      : /Windows/i.test(agent)
        ? "ویندوز"
        : /Mac/i.test(agent)
          ? "macOS"
          : /Linux/i.test(agent)
            ? "لینوکس"
            : "سیستم‌عامل نامشخص";
  const browser = /Edg\//.test(agent)
    ? "Edge"
    : /Firefox\//.test(agent)
      ? "Firefox"
      : /Chrome\//.test(agent)
        ? "Chrome"
        : /Safari\//.test(agent)
          ? "Safari"
          : "مرورگر نامشخص";
  return agent ? `${browser} · ${os}` : "ثبت نشده (عملیات سیستمی)";
}
const stamp = dualTimestamp;

export default function AuditPage({
  api,
  partId,
}: {
  api: Api;
  partId?: number;
}) {
  const [filters, setFilters] = useState<Row>({}),
    [query, setQuery] = useState(""),
    [page, setPage] = useState(1),
    [revision, setRevision] = useState(0);
  const [dateValidity,setDateValidity]=useState({start:true,end:true});
  const [data, setData] = useState<Row>({ items: [], total: 0, actors: 0 }),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [selected, setSelected] = useState<number | null>(null),
    [exporting, setExporting] = useState(false);
  function params() {
    const result: Row = {
      ...filters,
      ...(query ? { q: query } : {}),
      ...(partId ? { part_id: String(partId) } : {}),
    };
    if (result.start) result.start += "T00:00:00+03:30";
    if (result.end) result.end += "T23:59:59.999+03:30";
    return new URLSearchParams(result);
  }
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setSelected(null);
    const timer = setTimeout(() => {
      const queryParams = params();
      queryParams.set("page", String(page));
      api("/audit?" + queryParams, "GET", undefined, false, controller.signal)
        .then(setData)
        .catch((e) => {
          if (e.name !== "AbortError") setError(e.message);
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [filters, query, page, revision, partId]);
  function change(key: string, v: string) {
    setFilters((f) => {
      const next = { ...f };
      if (v) next[key] = v;
      else delete next[key];
      return next;
    });
    setPage(1);
  }
  async function exportCsv() {
    setExporting(true);
    setError("");
    try {
      const blob = await api(
        "/audit/export?" + params(),
        "GET",
        undefined,
        true,
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "audit-events.csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setExporting(false);
    }
  }
  return (
    <div className="audit-page">
      <div className="audit-banner">
        <span className="feature-symbol">
          <Glyph name="shield" />
        </span>
        <div>
          <h2>
            {partId ? "تاریخچه این قطعه و ارتباطات آن" : "ردپای روشن هر تغییر"}
          </h2>
          <p>
            {partId
              ? "مشخصات، روابط BOM، اسناد و گزارش‌های مرتبط با این قطعه."
              : "کاربر، زمان تهران، تغییرات قبل و بعد، IP و مشخصات مرورگر؛ در یک تاریخچهٔ فقط‌خواندنی."}
          </p>
        </div>
        <div className="actions">
          <button disabled={loading} onClick={() => setRevision((n) => n + 1)}>
            به‌روزرسانی
          </button>
          <button
            className="primary"
            disabled={exporting || loading || !data.total || !dateValidity.start || !dateValidity.end}
            onClick={() => void exportCsv()}
          >
            {exporting ? "در حال آماده‌سازی…" : "خروجی CSV"}
          </button>
        </div>
      </div>
      <div className="audit-metrics">
        <div>
          <Glyph name="clock" />
          <span>
            <strong>{loading ? "…" : count(data.total)}</strong>
            <small>رویداد مطابق فیلترها</small>
          </span>
        </div>
        <div>
          <Glyph name="user" />
          <span>
            <strong>{loading ? "…" : count(data.actors)}</strong>
            <small>عامل ثبت‌کننده</small>
          </span>
        </div>
        <div>
          <Glyph name="shield" />
          <span>
            <strong>فقط‌خواندنی</strong>
            <small>تاریخچه از زمان فعال‌سازی این قابلیت</small>
          </span>
        </div>
      </div>
      {error && (
        <FeatureError message={error} retry={() => setRevision((n) => n + 1)} />
      )}
      <section className="card">
        <div className="audit-filters">
          <label className="audit-search">
            جست‌وجو
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="نام قطعه، کاربر، IP یا شناسه مرورگر…"
            />
          </label>
          <label>
            بخش
            <select
              value={filters.entity_type || ""}
              onChange={(e) => change("entity_type", e.target.value)}
            >
              <option value="">همه بخش‌ها</option>
              {Object.entries(entities).map(([v, t]) => (
                <option key={v} value={v}>
                  {String(t)}
                </option>
              ))}
            </select>
          </label>
          <label>
            عملیات
            <select
              value={filters.action || ""}
              onChange={(e) => change("action", e.target.value)}
            >
              <option value="">همه عملیات</option>
              {Object.entries(actions).map(([v, t]) => (
                <option key={v} value={v}>
                  {String(t)}
                </option>
              ))}
            </select>
          </label>
          <label>
            نام کاربری
            <input
              value={filters.username || ""}
              onChange={(e) => change("username", e.target.value)}
              placeholder="نام دقیق"
              dir="ltr"
            />
          </label>
          <label>
            آی‌پی
            <input
              value={filters.ip || ""}
              onChange={(e) => change("ip", e.target.value)}
              placeholder="IP دقیق"
              dir="ltr"
            />
          </label>
          <DateInput label="از تاریخ (تهران)" value={filters.start || ""} onChange={value => change("start", value)} onValidityChange={valid=>setDateValidity(v=>({...v,start:valid}))}/>
          <DateInput label="تا تاریخ (تهران)" value={filters.end || ""} onChange={value => change("end", value)} onValidityChange={valid=>setDateValidity(v=>({...v,end:valid}))}/>
          {(query || Object.keys(filters).length > 0) && (
            <button
              onClick={() => {
                setFilters({});
                setQuery("");
                setPage(1);
              }}
            >
              پاک‌کردن فیلترها
            </button>
          )}
        </div>
        {loading ? (
          <div className="loading" role="status">
            در حال دریافت تاریخچه…
          </div>
        ) : data.items.length ? (
          <div className="audit-timeline">
            {data.items.map((row: Row) => (
              <article
                className={
                  "audit-event " + (selected === row.id ? "expanded" : "")
                }
                key={row.id}
              >
                <div className={"event-marker " + row.action}>
                  <Glyph
                    name={row.entity_type === "session" ? "shield" : "clock"}
                  />
                </div>
                <div className="event-body">
                  <button
                    className="event-summary"
                    aria-expanded={selected === row.id}
                    aria-controls={"event-" + row.id}
                    onClick={() =>
                      setSelected(selected === row.id ? null : row.id)
                    }
                  >
                    <span className="event-identity">
                      <span>
                        <span className={"badge action-" + row.action}>
                          {actions[row.action] || row.action}
                        </span>
                        <span className="event-entity">
                          {entities[row.entity_type] || row.entity_type}
                        </span>
                      </span>
                      <strong>{row.entity_label || "رویداد سیستم"}</strong>
                      <span className="event-meta">
                        <bdi>
                          {row.username === "system"
                            ? "سیستم"
                            : row.username === "anonymous"
                              ? "کاربر احرازنشده"
                              : row.username}
                        </bdi>
                        <span>·</span>
                        <time dateTime={row.occurred_at}>
                          {stamp(row.occurred_at)}
                        </time>
                      </span>
                    </span>
                    <span className="event-origin">
                      <bdi>{row.ip_address || "محلی / سیستمی"}</bdi>
                      <small>{device(row.user_agent)}</small>
                      <span className="event-details-label">
                        {selected === row.id ? "بستن جزئیات" : "مشاهده جزئیات"}{" "}
                        <span aria-hidden="true">⌄</span>
                      </span>
                    </span>
                  </button>
                  {selected === row.id && (
                    <div className="event-detail" id={"event-" + row.id}>
                      <div className="audit-context">
                        <div>
                          <small>کاربر و سطح دسترسی</small>
                          <strong>
                            <bdi>{row.username}</bdi> ·{" "}
                            {roles[row.role] || "سیستمی / احرازنشده"}
                          </strong>
                        </div>
                        <div>
                          <small>زمان تهران</small>
                          <strong>{stamp(row.occurred_at)}</strong>
                          <small>
                            <bdi>{row.occurred_at} (UTC)</bdi>
                          </small>
                        </div>
                        <div>
                          <small>دستگاه براساس مرورگر</small>
                          <strong>{device(row.user_agent)}</strong>
                        </div>
                        <div>
                          <small>IP ثبت‌شده</small>
                          <strong>
                            <bdi>{row.ip_address || "ثبت نشده"}</bdi>
                          </strong>
                        </div>
                        <div className="wide">
                          <small>شناسه مرورگر</small>
                          <code>
                            {row.device_id || "در این درخواست ارسال نشده"}
                          </code>
                        </div>
                        <div className="wide">
                          <small>شناسه درخواست</small>
                          <code>{row.request_id || "عملیات سیستمی"}</code>
                        </div>
                        <div className="wide">
                          <small>مسیر و روش درخواست</small>
                          <code>
                            {row.method} {row.path || "CLI / عملیات سیستمی"}
                          </code>
                        </div>
                        <div className="wide">
                          <small>User-Agent</small>
                          <code>{row.user_agent || "ثبت نشده"}</code>
                        </div>
                      </div>
                      {row.changed_fields.length > 0 ? (
                        <>
                          <h3>چه چیزی تغییر کرده؟</h3>
                          <div
                            className="table-scroll"
                            tabIndex={0}
                            aria-label="مقایسه تغییرات"
                          >
                            <table className="diff-table">
                              <thead>
                                <tr>
                                  <th>فیلد</th>
                                  <th>قبل از تغییر</th>
                                  <th>بعد از تغییر</th>
                                </tr>
                              </thead>
                              <tbody>
                                {row.changed_fields
                                  .filter((f: string) => f !== "id")
                                  .map((field: string) => (
                                    <tr key={field}>
                                      <th scope="row">
                                        {fields[field] || field}
                                      </th>
                                      <td className="diff-before">
                                        {value(row.before, field)}
                                      </td>
                                      <td className="diff-after">
                                        {value(row.after, field)}
                                      </td>
                                    </tr>
                                  ))}
                              </tbody>
                            </table>
                          </div>
                        </>
                      ) : (
                        <p className="help">
                          این رویداد تغییری در مشخصات رکورد ایجاد نکرده است.
                        </p>
                      )}
                      {Object.keys(row.details).length > 0 && (
                        <div className="event-extra">
                          {Object.entries(row.details).map(([key, v]) => (
                            <span key={key}>
                              {(
                                {
                                  status_code: "کد پاسخ",
                                  part_id: "شناسه قطعه",
                                  quantity: "تعداد تولید",
                                  original: "نام فایل",
                                  count: "تعداد رویداد",
                                  report_id: "شماره گزارش",
                                  customer_name: "سفارش‌دهنده",
                                  order_number: "شماره سفارش",
                                } as Row
                              )[key] || key}
                              : <bdi>{String(v)}</bdi>
                            </span>
                          ))}
                        </div>
                      )}
                      <p className="help">
                        رویداد #{count(row.id)} ·{" "}
                        {row.source === "api"
                          ? "ثبت از پنل / API"
                          : "ثبت سیستمی"}{" "}
                        · شناسه رکورد: <bdi>{row.entity_id || "—"}</bdi>
                      </p>
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <FeatureEmpty
            title="رویدادی پیدا نشد"
            text="ثبت تاریخچه از زمان فعال‌سازی شروع می‌شود. در صورت نیاز، فیلترها را تغییر دهید."
          />
        )}
        <div className="pagination">
          <span>
            {count(data.total)} رویداد · صفحه {count(page)} از{" "}
            {count(Math.max(1, Math.ceil(data.total / 25)))}
          </span>
          <div>
            <button
              disabled={loading || page === 1}
              onClick={() => setPage((p) => p - 1)}
            >
              قبلی
            </button>
            <button
              disabled={loading || page * 25 >= data.total}
              onClick={() => setPage((p) => p + 1)}
            >
              بعدی
            </button>
          </div>
        </div>
      </section>
      <p className="help audit-footnote">
        شناسه مرورگر به همین پروفایل مرورگر مربوط است. IP ممکن است متعلق به شبکه
        مشترک یا پراکسی باشد. اطلاعات مرورگر، هویت قطعی سخت‌افزار نیست.
      </p>
    </div>
  );
}
