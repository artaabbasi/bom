import {viewTop} from "./view-navigation";
import React, { useEffect, useRef, useState } from "react";
import { Api, Row, count, decimal, FeatureEmpty } from "./shared";
import "./production-tools.css";
import { dualDate, dualTimestamp } from "./calendar";
const date = dualTimestamp;
const dueDateText = dualDate;
export default function ReportHistory({
  api,
  version,
  admin,
  latestId,
}: {
  api: Api;
  version: number;
  admin: boolean;
  latestId?: number | null;
}) {
  const [query, setQuery] = useState(""),
    [page, setPage] = useState(1),
    [revision, setRevision] = useState(0),
    [data, setData] = useState<Row>({ items: [], total: 0 }),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [detail, setDetail] = useState<Row | null>(null),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setDetail(null);
    const timer = setTimeout(
      () =>
        api(
          "/reports/history?" +
            new URLSearchParams({ q: query, page: String(page) }),
          "GET",
          undefined,
          false,
          controller.signal,
        )
          .then(setData)
          .catch((e) => {
            if (e.name !== "AbortError") setError(e.message);
          })
          .finally(() => {
            if (!controller.signal.aborted) setLoading(false);
          }),
      200,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, page, version, revision]);
  const listScroll=useRef(0);
  async function show(id: number) {
    if(!detail)listScroll.current=window.scrollY;
    setBusy(true);
    setError("");
    try {
      setDetail(await api("/reports/history/" + id));viewTop();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (latestId) void show(latestId);
  }, [latestId]);
  async function download(id: number) {
    setBusy(true);
    setError("");
    try {
      const blob = await api(
        "/reports/history/" + id + "/excel",
        "GET",
        undefined,
        true,
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "production-report-" + id + ".xlsx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card report-history" id="production-report-history">
      <div hidden={Boolean(detail)}>
      <div className="card-heading">
        <div>
          <h2>سوابق گزارش‌ها و سفارش‌ها</h2>
          <p>
            {admin ? "گزارش‌های ثبت‌شدهٔ همه کاربران" : "گزارش‌های ثبت‌شدهٔ شما"}{" "}
            · نسخهٔ اولیهٔ هر گزارش همراه مشخصات سفارش نگهداری می‌شود.
          </p>
        </div>
        <button disabled={loading} onClick={() => setRevision((n) => n + 1)}>
          به‌روزرسانی
        </button>
      </div>
      <div className="report-history-search">
        <label>
          جست‌وجو در سوابق
          <input
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="سفارش‌دهنده، شماره سفارش، محصول یا یادداشت…"
          />
        </label>
      </div>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <div className="loading" role="status">
          در حال دریافت سوابق گزارش‌ها…
        </div>
      ) : data.items.length ? (
        <div
          className="table-scroll"
          tabIndex={0}
          aria-label="سوابق گزارش‌های تولید"
        >
          <table>
            <thead>
              <tr>
                {[
                  "گزارش / زمان",
                  "محصول",
                  "تعداد",
                  "سفارش‌دهنده",
                  "شماره سفارش",
                  "موعد تحویل",
                  "تهیه‌کننده",
                  "عملیات",
                ].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.items.map((row: Row) => (
                <tr key={row.id}>
                  <td>
                    <strong>گزارش {count(row.id)}</strong>
                    <small className="cell-description">
                      {date(row.created_at)}
                    </small>
                  </td>
                  <td>
                    {row.part_name}
                    <small className="cell-description">
                      <bdi>{row.part_code}</bdi>
                    </small>
                  </td>
                  <td>{decimal(row.quantity)}</td>
                  <td>{row.customer_name || "ثبت نشده"}</td>
                  <td>
                    <bdi>{row.order_number || "—"}</bdi>
                  </td>
                  <td>{dueDateText(row.due_date)}</td>
                  <td>
                    <bdi>{row.username}</bdi>
                  </td>
                  <td>
                    <div className="actions">
                      <button disabled={busy} onClick={() => void show(row.id)}>
                        جزئیات
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => void download(row.id)}
                      >
                        Excel ذخیره‌شده
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <FeatureEmpty
          title="هنوز گزارشی ساخته نشده است"
          text="با ساخت گزارش تولید، نتیجه و مشخصات اختیاری سفارش در این بخش نگهداری می‌شود؛ Excel را هر زمان لازم داشتید دریافت کنید."
        />
      )}
      <div className="pagination">
        <span>
          {count(data.total)} گزارش · صفحه {count(page)}
        </span>
        <div>
          <button
            disabled={loading || page === 1}
            onClick={() => setPage((n) => n - 1)}
          >
            قبلی
          </button>
          <button
            disabled={loading || page * 25 >= data.total}
            onClick={() => setPage((n) => n + 1)}
          >
            بعدی
          </button>
        </div>
      </div>
      </div>
      {detail && (
        <div className="saved-report-detail">
          <div className="section-heading">
            <h3>
              گزارش {count(detail.id)} · {detail.part_name}
            </h3>
            <button onClick={() => {setDetail(null);requestAnimationFrame(()=>window.scrollTo(0,listScroll.current));}}>بازگشت به فهرست گزارش‌ها</button>
          </div>
          <dl className="saved-order-data">
            <div>
              <dt>سفارش‌دهنده</dt>
              <dd>{detail.customer_name || "ثبت نشده"}</dd>
            </div>
            <div>
              <dt>شماره سفارش</dt>
              <dd>{detail.order_number || "ثبت نشده"}</dd>
            </div>
            <div>
              <dt>تاریخ ثبت</dt>
              <dd>{date(detail.created_at)}</dd>
            </div>
            <div>
              <dt>تعداد تولید</dt>
              <dd>{decimal(detail.quantity)}</dd>
            </div>
            <div>
              <dt>موعد تحویل</dt>
              <dd>{dueDateText(detail.due_date)}</dd>
            </div>
          </dl>
          {detail.notes && <p className="saved-order-notes">{detail.notes}</p>}
          <p className="help">
            این اطلاعات، نتیجهٔ ذخیره‌شده هنگام ساخت گزارش است؛ تغییرات بعدی BOM
            روی آن اثر نمی‌گذارد.
          </p>
          {detail.incomplete && (
            <p className="saved-report-warning">
              ساختار هنگام ثبت ناقص بوده است: {detail.result.missing.join("، ")}
            </p>
          )}
          <div
            className="table-scroll"
            tabIndex={0}
            aria-label="نیاز قطعات در گزارش ذخیره‌شده"
          >
            <table>
              <thead>
                <tr>
                  <th>کد</th>
                  <th>نام قطعه</th>
                  <th>نیاز کل</th>
                  <th>واحد</th>
                </tr>
              </thead>
              <tbody>
                {detail.result.totals.map((row: Row) => (
                  <tr key={row.code}>
                    <td>
                      <bdi>{row.code}</bdi>
                    </td>
                    <td>{row.name}</td>
                    <td>{decimal(row.total)}</td>
                    <td>{row.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
