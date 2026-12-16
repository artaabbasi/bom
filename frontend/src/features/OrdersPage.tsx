import {requestLeave, useUnsavedChanges, viewTop} from "./view-navigation";
import {compactDecimal} from "./number-format";
import React, { useEffect, useRef, useState } from "react";
import { Api, Row, count, decimal } from "./shared";
import ProductSelector from "./ProductSelector";
import "./orders.css";
import DateInput from "./DateInput";
import { dualDate } from "./calendar";

type Stage = { key: number; part_id: string; quantity: string; due_date: string; label: string };
const dueText = dualDate;
function NeedsTable({ rows }: { rows: Row[] }) {
  const [supply, setSupply] = useState("BUY");
  const filtered = rows.filter(r => !supply || r.supply === supply);
  return <>
    <div className="order-need-filter"><label>نمایش نیازها <select value={supply} onChange={e => setSupply(e.target.value)}><option value="BUY">مواد و قطعات خریدنی</option><option value="MAKE">اجزای ساختنی</option><option value="">همه اجزا</option></select></label><span>{count(filtered.length)} قلم</span></div>
    <div className="order-table-scroll"><table><thead><tr><th>کد جزء</th><th>نام جزء</th><th>نوع تأمین</th><th>مقدار مورد نیاز</th><th>واحد</th><th>هشدار</th></tr></thead><tbody>{filtered.map(r => <tr key={r.code}><td><bdi>{r.code}</bdi></td><td>{r.name}</td><td>{r.supply === "BUY" ? "خریدنی" : "ساختنی"}</td><td className="order-number">{decimal(r.total)}</td><td>{r.unit}</td><td>{r.warning || "—"}</td></tr>)}</tbody></table></div>
  </>;
}
function NeedsMatrix({result}:{result:Row}) {
  const [supply,setSupply]=useState("BUY");
  const buckets=result.by_date;
  const lookup=new Map<string,Map<string,string>>(buckets.map((b:Row)=>[b.due_date,new Map(b.totals.map((r:Row)=>[r.code,r.total]))]));
  return <><div className="order-need-filter"><label>نمایش نیازها <select value={supply} onChange={e=>setSupply(e.target.value)}><option value="BUY">مواد و قطعات خریدنی</option><option value="MAKE">اجزای ساختنی</option><option value="">همه اجزا</option></select></label></div><div className="order-table-scroll order-matrix"><table><thead><tr><th>کد و نام جزء</th><th>واحد</th>{buckets.map((b:Row)=><th key={b.due_date}>{dueText(b.due_date)}</th>)}<th className="order-matrix-total">جمع کل سفارش</th></tr></thead><tbody>{result.totals.filter((r:Row)=>!supply||r.supply===supply).map((r:Row)=><tr key={r.code}><td><strong>{r.name}</strong><small><bdi>{r.code}</bdi>{r.warning&&<> — {r.warning}</>}</small></td><td>{r.unit}</td>{buckets.map((b:Row)=><td key={b.due_date} className="order-number">{decimal(lookup.get(b.due_date)?.get(r.code)||"0")}</td>)}<td className="order-number order-matrix-total">{decimal(r.total)}</td></tr>)}</tbody></table></div></>;
}
export default function OrdersPage({ api, admin }: { api: Api; admin: boolean }) {
  const sequence = useRef(1);
  const blank = (): Stage => ({ key: sequence.current++, part_id: "", quantity: "10", due_date: "", label: "" });
  const [stages, setStages] = useState<Stage[]>(() => [blank()]);
  const [form, setForm] = useState({ order_number: "", title: "", customer_name: "", notes: "" });
  const [editing, setEditing] = useState<Row | null>(null), [result, setResult] = useState<Row | null>(null);
  const [orders, setOrders] = useState<Row>({ items: [], total: 0 });
  const [query, setQuery] = useState(""), [page, setPage] = useState(1), [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false), [loading, setLoading] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  const [tab, setTab] = useState("total"), [dirty, setDirty] = useState(false);
  const [editorOpen,setEditorOpen]=useState(false);
  const listScroll=useRef(0);
  useUnsavedChanges(dirty);
  const editor = useRef<HTMLElement>(null);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true);
    const timer = setTimeout(() => { api("/orders?" + new URLSearchParams({ q: query, page: String(page) }), "GET", undefined, false, controller.signal).then(setOrders).catch(e => { if (e.name !== "AbortError") setError(e.message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); }); }, 200);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, page, refresh]);
  function changed() { setDirty(true); setResult(null); setMessage(""); }
  function updateStage(key: number, patch: Partial<Stage>) { changed(); setStages(previous => previous.map(s => s.key === key ? { ...s, ...patch } : s)); }
  async function act(work: () => Promise<void>) { setBusy(true); setError(""); setMessage(""); try { await work(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } }
  function reset() { setEditing(null); setForm({ order_number: "", title: "", customer_name: "", notes: "" }); setStages([blank()]); setResult(null); setDirty(false); setMessage("");setError(""); }
  async function open(id: number) {
    if(!requestLeave())return;
    listScroll.current=window.scrollY;
    await act(async () => { const order = await api("/orders/" + id); setEditing(order); setForm({ order_number: order.order_number, title: order.title, customer_name: order.customer_name, notes: order.notes }); setStages(order.stages.map((s: Row) => ({ ...s, key: sequence.current++, part_id: String(s.part_id), quantity: compactDecimal(s.quantity) }))); setResult(order.result); setDirty(false); setTab("total"); setEditorOpen(true);viewTop(); });
  }
  async function download(order: Row) {
    await act(async () => { const blob = await api(`/orders/${order.id}/excel`, "GET", undefined, true); const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = `production-order-${order.id}-v${order.version}.xlsx`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); });
  }
  const payload = () => ({ ...form, stages: stages.map(({ key, ...s }) => ({ ...s, part_id: Number(s.part_id) })), ...(editing ? { version: editing.version } : {}) });
  return <div className="orders-workspace">
    <section hidden={!editorOpen} className="card orders-editor" ref={editor} aria-label="تعریف سفارش و مراحل تولید">
      <div className="card-heading"><div><span className="order-eyebrow">سفارش و برنامه تولید</span><h2>{editing ? `ویرایش سفارش ${editing.order_number}` : "سفارش جدید"}</h2><p>هر ردیف، مقدار یک محصول برای یک موعد تولید است. برای تقسیم یک محصول بین چند موعد، مرحله اضافه کنید.</p></div><button type="button" disabled={busy} onClick={()=>{if(requestLeave()){reset();setEditorOpen(false);requestAnimationFrame(()=>window.scrollTo(0,listScroll.current));}}}>بازگشت به فهرست سفارش‌ها</button></div>
      {error && <div role="alert" className="order-error">{error}</div>}
      {message && <div role="status" className="order-message">{message}</div>}
      <form onSubmit={e => { e.preventDefault(); if (stages.some(s => !s.part_id)) { setError("محصول همه مراحل را انتخاب کنید."); return; } const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value"); void act(async () => { if (action === "preview") { setResult(await api("/orders/preview", "POST", payload())); setTab("total"); setMessage("پیش‌نمایش محاسبه شد؛ برای نگهداری سفارش، ذخیره را بزنید."); } else { const saved = await api("/orders" + (editing ? "/" + editing.id : ""), editing ? "PUT" : "POST", payload()); setEditing(saved);setResult(saved.result);setDirty(false);setRefresh(r => r + 1);setMessage("سفارش و محاسبات آن ذخیره شد. Excel همین نسخه آماده دریافت است."); } }); }}>
        <fieldset disabled={busy} className="order-fields"><legend>مشخصات سفارش</legend><div className="order-meta-grid">
          <label>شماره سفارش<input required maxLength={100} value={form.order_number} placeholder="مثلاً PO-1405-025" onChange={e => {changed();setForm({ ...form, order_number: e.target.value });}} /></label>
          <label>عنوان سفارش<input required maxLength={200} value={form.title} placeholder="مثلاً تولید ارت‌سوئیچ برای پروژه تابلو" onChange={e => {changed();setForm({ ...form, title: e.target.value });}} /></label>
          <label>سفارش‌دهنده<input maxLength={200} value={form.customer_name} onChange={e => {changed();setForm({ ...form, customer_name: e.target.value });}} /></label>
        </div><label>یادداشت سفارش<textarea maxLength={2000} rows={2} value={form.notes} onChange={e => {changed();setForm({ ...form, notes: e.target.value });}} /></label></fieldset>
        <div className="order-stages-heading"><h3>مراحل تولید <span>{count(stages.length)}</span></h3><span>محصول، مقدار و موعد هر مرحله مستقل است.</span></div>
        <div className="order-stages">{stages.map((s, i) => <fieldset disabled={busy} className="order-stage" key={s.key}><legend>مرحله {count(i + 1)}</legend><div className="order-stage-product"><ProductSelector api={api} value={s.part_id} onChange={value => updateStage(s.key, { part_id: value })} /></div><div className="order-stage-inputs">
          <label>عنوان مرحله<input maxLength={100} value={s.label} placeholder={`مرحله ${count(i + 1)}`} onChange={e => updateStage(s.key, { label: e.target.value })} /></label>
          <label>مقدار تولید<input required type="number" min="0.000000000000000001" step="any" value={s.quantity} onChange={e => updateStage(s.key, { quantity: e.target.value })} /></label>
          <DateInput label="موعد تولید" required value={s.due_date} onChange={value => updateStage(s.key, { due_date: value })} />
          </div><div className="order-stage-actions"><button type="button" onClick={() => {changed();setStages(previous => [...previous, { ...s, key: sequence.current++ }]);}} disabled={stages.length >= 100}>تکثیر مرحله</button><button type="button" className="danger" disabled={stages.length === 1} onClick={() => {changed();setStages(previous => previous.filter(x => x.key !== s.key));}}>حذف مرحله</button></div>
        </fieldset>)}</div>
        <div className="order-form-actions"><button type="button" disabled={busy || stages.length >= 100} onClick={() => {changed();setStages(previous => [...previous, blank()]);}}>+ افزودن محصول یا مرحله</button><div><button type="submit" name="action" value="preview" disabled={busy}>محاسبه پیش‌نمایش</button><button type="submit" name="action" value="save" className="primary" disabled={busy}>{busy ? "در حال انجام…" : editing ? "ذخیره تغییرات سفارش" : "ذخیره سفارش"}</button></div></div>
        {editing && <p className="order-snapshot-note">نسخه {count(editing.version)} ذخیره شده است. ذخیره تغییرات، نیازها را از BOM فعلی دوباره محاسبه می‌کند.{dirty ? " تغییرات فعلی هنوز ذخیره نشده‌اند." : ""}</p>}
      </form>
    </section>
    {editorOpen && result && <section className="card order-results"><div className="card-heading"><div><h2>نیاز ناخالص سفارش</h2></div>{editing && !dirty && <button className="primary" disabled={busy} onClick={() => void download(editing)}>دریافت Excel سفارش</button>}</div>
      {result.incomplete && <div className="order-error" role="alert">BOM ناقص برای: {result.missing.join("، ")}</div>}
      <div className="order-products">{result.products.map((p: Row) => <div key={p.part_id}><span>{p.name}</span><strong>{decimal(p.quantity)} <small>{p.unit}</small></strong><bdi>{p.code}</bdi></div>)}</div>
      <div className="order-result-tabs" role="tablist" aria-label="نمای نیاز سفارش"><button type="button" role="tab" aria-selected={tab === "total"} onClick={() => setTab("total")}>جمع کل سفارش</button><button type="button" role="tab" aria-selected={tab === "dates"} onClick={() => setTab("dates")}>به تفکیک موعد ({count(result.by_date.length)})</button><button type="button" role="tab" aria-selected={tab === "stages"} onClick={() => setTab("stages")}>به تفکیک مرحله</button></div>
      {tab === "total" && <NeedsMatrix result={result} />}
      {tab === "dates" && result.by_date.map((bucket: Row) => <details className="order-date-bucket" key={bucket.due_date} open><summary>موعد تولید: {dueText(bucket.due_date)}</summary>{bucket.products?.map((p:Row)=><details className="order-product-bucket" key={p.code} open><summary>{p.name} — {decimal(p.quantity)} {p.unit} <bdi>{p.code}</bdi></summary>{p.sections.map((section:Row)=><details className="order-section-bucket" key={section.code}><summary>{section.name} — {decimal(section.quantity)} {section.unit}<bdi>{section.code}</bdi></summary><NeedsTable rows={section.totals} /></details>)}</details>) || <NeedsTable rows={bucket.totals}/>}</details>)}
      {tab === "stages" && result.stages.map((s: Row) => <details className="order-date-bucket" key={s.index}><summary>مرحله {count(s.index)}: {s.label || s.name} — {decimal(s.quantity)} {s.unit} — {dueText(s.due_date)}</summary><p>{s.name} <bdi>{s.code}</bdi></p><NeedsTable rows={s.totals} /></details>)}
    </section>}
    <section hidden={editorOpen} className="card orders-history"><div className="card-heading"><div><h2>سفارش‌های ذخیره‌شده</h2><p>{admin ? "سفارش‌های همه کاربران" : "سفارش‌های شما"}؛ برای تغییر محصول، مقدار یا موعد، سفارش را باز کنید.</p></div><button className="primary" disabled={busy} onClick={()=>{if(requestLeave()){listScroll.current=window.scrollY;reset();setEditorOpen(true);viewTop();}}}>سفارش جدید</button><button disabled={busy || loading} onClick={() => setRefresh(r => r + 1)}>به‌روزرسانی</button></div>
      {error && !editorOpen && <p role="alert">{error}</p>}<label className="orders-search">جست‌وجوی سفارش<input value={query} placeholder="شماره، عنوان یا سفارش‌دهنده" onChange={e => {setQuery(e.target.value);setPage(1);}} /></label>
      {loading ? <p role="status">در حال دریافت سفارش‌ها…</p> : orders.items.length ? <div className="order-table-scroll"><table><thead><tr><th>شماره سفارش</th><th>عنوان و سفارش‌دهنده</th><th>مراحل</th><th>بازه موعد تولید</th><th>نسخه</th><th>عملیات</th></tr></thead><tbody>{orders.items.map((o: Row) => <tr key={o.id}><td><bdi>{o.order_number}</bdi></td><td><strong>{o.title}</strong><small>{o.customer_name || "—"}</small></td><td>{count(o.stage_count)}</td><td>{dueText(o.first_due_date)}{o.last_due_date !== o.first_due_date && <> تا {dueText(o.last_due_date)}</>}</td><td>{count(o.version)}</td><td><div className="order-row-actions"><button disabled={busy} onClick={() => void open(o.id)}>بازکردن و ویرایش</button><button disabled={busy} onClick={() => void download(o)}>Excel</button></div></td></tr>)}</tbody></table></div> : <p className="order-empty">سفارشی یافت نشد. برای تعریف مراحل، «سفارش جدید» را بزنید.</p>}
      <div className="order-pagination"><span>{count(orders.total)} سفارش</span><button disabled={page === 1 || loading} onClick={() => setPage(p => p - 1)}>قبلی</button><span>صفحه {count(page)}</span><button disabled={page * 25 >= orders.total || loading} onClick={() => setPage(p => p + 1)}>بعدی</button></div>
    </section>
  </div>;
}
