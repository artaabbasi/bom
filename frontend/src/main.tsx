import {requestLeave, useUnsavedChanges, viewTop} from "./features/view-navigation";
import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import "./features/features.css";
import AuditPage from "./features/AuditPage";
import ImportPanel from "./features/ImportPanel";
import ExplorerPage from "./features/ExplorerPage";
import ProductSelector from "./features/ProductSelector";
import ReportHistory from "./features/ReportHistory";
import ChangesPage from "./features/ChangesPage";
import OrdersPage from "./features/OrdersPage";
import DateInput from "./features/DateInput";
import { compactDecimal, displayNumber } from "./features/number-format";

type Row = Record<string, any>;
type Part = {
  id: number;
  code: string;
  name: string;
  unit: string;
  supply: string;
  active: boolean;
  category_id?: number;
  description?: string;
};
type Category = { id: number; name: string; parent_id: number | null };
type Auth = { token?: string; username?: string; role?: string };
const API = (import.meta as any).env.VITE_API_URL || "http://localhost:8000";
const routes: Record<string, string> = {
  parts: "قطعات",
  categories: "دسته‌بندی‌ها",
  explorer: "نمای درختی",
  reports: "سفارش و تولید",
  changes: "درخواست‌های تغییر",
  audit: "تاریخچه فعالیت‌ها",
  users: "کاربران",
};
const roleNames: Record<string, string> = {
  admin: "مدیر سیستم",
  editor: "ویرایشگر",
  viewer: "مشاهده‌گر",
};
const supplyName = (s: string) => (s === "MAKE" ? "ساختنی" : "خریدنی");
function deviceId() {
  try {
    let id = localStorage.getItem("bom-device-id");
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem("bom-device-id", id);
    }
    return id;
  } catch {
    return "";
  }
}
const browserDeviceId = deviceId();
// Keep Decimal strings exact, including very small quantities and large totals.
const number = displayNumber;
function savedAuth(): Auth {
  try {
    return JSON.parse(sessionStorage.getItem("auth") || "{}");
  } catch {
    return {};
  }
}
function route() {
  const key = location.pathname.split("/")[1];
  return key in routes ? key : "parts";
}
function Icon({ name = "box" }: { name?: string }) {
  const paths: Record<string, React.ReactNode> = {
    box: (
      <>
        <path d="m12 3 9 5-9 5-9-5 9-5Z" />
        <path d="M3 8v9l9 5 9-5V8M12 13v9M7 5.8l9 5" />
      </>
    ),
    categories: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="2" />
        <rect x="14" y="3" width="7" height="7" rx="2" />
        <rect x="3" y="14" width="7" height="7" rx="2" />
        <rect x="14" y="14" width="7" height="7" rx="2" />
      </>
    ),
    reports: (
      <>
        <path d="M5 3h10l4 4v14H5zM14 3v5h5M9 17v-4M13 17v-7" />
      </>
    ),
    users: (
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3 21v-3a6 6 0 0 1 12 0v3M17 5a3 3 0 0 1 0 6M18 15a5 5 0 0 1 3 5" />
      </>
    ),
    search: (
      <>
        <circle cx="10" cy="10" r="6" />
        <path d="m15 15 6 6" />
      </>
    ),
    plus: <path d="M12 5v14M5 12h14" />,
    explorer: (
      <>
        <rect x="9" y="2" width="6" height="5" rx="1" />
        <path d="M12 7v5M4 17v-5h16v5" />
        <rect x="1" y="17" width="6" height="5" rx="1" />
        <rect x="17" y="17" width="6" height="5" rx="1" />
      </>
    ),
    audit: (
      <>
        <path d="M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z" />
        <path d="m8 12 3 3 5-6" />
      </>
    ),
    back: <path d="m10 5 7 7-7 7M17 12H3" />,
    logout: (
      <>
        <path d="M10 4H4v16h6M9 12h12m-5-5 5 5-5 5" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    file: (
      <>
        <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6" />
      </>
    ),
  };
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] || paths.box}
    </svg>
  );
}
function Empty({ title, text }: { title: string; text?: string }) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Icon />
      </span>
      <h3>{title}</h3>
      {text && <p>{text}</p>}
    </div>
  );
}
function Badge({
  children,
  tone = "",
}: {
  children: React.ReactNode;
  tone?: string;
}) {
  return <span className={"badge " + tone}>{children}</span>;
}
function Table({
  headers,
  children,
}: {
  headers: string[];
  children: React.ReactNode;
}) {
  return (
    <div className="table-scroll" tabIndex={0} aria-label="جدول داده‌ها">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th scope="col" key={h}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function formData(e: React.FormEvent<HTMLFormElement>) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget));
}
function partData(d: Row) {
  return {
    ...d,
    active: d.active === "true",
    category_id: d.category_id ? Number(d.category_id) : null,
  };
}

function App() {
  const [auth, setAuth] = useState<Auth>(savedAuth),
    [page, setPage] = useState(route);
  const [error, setError] = useState(""),
    [success, setSuccess] = useState(""),
    [busy, setBusy] = useState(false);
  const [parts, setParts] = useState<Part[]>([]),
    [cats, setCats] = useState<Category[]>([]),
    [total, setTotal] = useState(0);
  const [query, setQuery] = useState(""),
    [filters, setFilters] = useState<Row>({}),
    [listPage, setListPage] = useState(1),
    [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<Part | null>(null),
    [tab, setTab] = useState("info"),
    [lines, setLines] = useState<Row[]>([]),
    [docs, setDocs] = useState<Row[]>([]),
    [used, setUsed] = useState<Part[]>([]);
  const [creating, setCreating] = useState(false),
    [version, setVersion] = useState(0),
    [users, setUsers] = useState<Row[]>([]);
  const [target, setTarget] = useState(""),
    [quantity, setQuantity] = useState("10"),
    [report, setReport] = useState<Row | null>(null),
    [reportSource, setReportSource] = useState("");
  const [customerName, setCustomerName] = useState(""),
    [orderNumber, setOrderNumber] = useState(""),
    [orderNotes, setOrderNotes] = useState(""),
    [dueDate, setDueDate] = useState(""),
    [reportVersion, setReportVersion] = useState(0);
  const [createdReportId, setCreatedReportId] = useState<number | null>(null);
  const [categoryEdit, setCategoryEdit] = useState<Category | null>(null),
    [lineEdit, setLineEdit] = useState<Row | null>(null);
  const detailRequest = useRef(0);
  const [documentView,setDocumentView]=useState("list"),[bomForm,setBomForm]=useState(false);
  const [rootDirty,setRootDirty]=useState(false);
  const rootSubmission=useRef(false);
  const currentPage=useRef(page);currentPage.current=page;
  const [partImport,setPartImport]=useState(false),[categoryForm,setCategoryForm]=useState(false),[userForm,setUserForm]=useState(false);
  const [reportMode,setReportMode]=useState("orders");
  useUnsavedChanges(rootDirty);
  function leaveView(work:()=>void){if(requestLeave()){setRootDirty(false);work();viewTop();}}
  const [changeId,setChangeId] = useState<number>();
  const directEdit = auth.role === "admin";
  async function draft(kind:string,id?:number,payload?:Row){
    const r=await api("/changes","POST",{entity_type:kind,entity_id:id,...(payload?{payload}: {})});
    setChangeId(r.id);navigate("changes",true);
  }
  const edit = auth.role === "admin" || auth.role === "editor";
  useEffect(() => {
    setCreatedReportId(null);
    setReport(null);
    setTarget("");
    setCustomerName("");
    setOrderNumber("");
    setOrderNotes("");
    setDueDate("");
  }, [auth.username]);
  async function api(
    path: string,
    method = "GET",
    data?: any,
    blob = false,
    signal?: AbortSignal,
  ): Promise<any> {
    const r = await fetch(API + path, {
      method,
      signal,
      headers: {
        ...(browserDeviceId ? { "X-Device-ID": browserDeviceId } : {}),
        ...(auth.token ? { Authorization: "Bearer " + auth.token } : {}),
        ...(!(data instanceof FormData)
          ? { "Content-Type": "application/json" }
          : {}),
      },
      body: data
        ? data instanceof FormData
          ? data
          : JSON.stringify(data)
        : undefined,
    });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      if (r.status === 401 && auth.token) {
        sessionStorage.removeItem("auth");
        setAuth({});
      }
      throw Error(
        typeof body.detail === "string"
          ? body.detail
          : "اطلاعات ورودی معتبر نیست. فیلدهای فرم را بررسی کنید.",
      );
    }
    return blob ? r.blob() : r.json();
  }
  async function run(fn: () => Promise<any>, message = "") {
    const submitted=rootSubmission.current;rootSubmission.current=false;
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      await fn();
      if(submitted)setRootDirty(false);
      if (message) setSuccess(message);
    } catch (e) {
      setError(
        e instanceof TypeError
          ? "ارتباط با سرور برقرار نشد. دوباره تلاش کنید."
          : (e as Error).message,
      );
    } finally {
      setBusy(false);
    }
  }
  function navigate(next: string, saved=false) {
    if(!saved&&!requestLeave())return;
    setRootDirty(false);setPartImport(false);setCategoryForm(false);setUserForm(false);
    window.scrollTo({ top: 0, behavior: "instant" });
    detailRequest.current++;
    setPage(next);
    setSelected(null);
    setCreating(false);
    setError("");
    setSuccess("");
    history.pushState(null, "", "/" + next);
  }
  useEffect(() => {
    const pop = () => {
      if(!requestLeave()){history.pushState(null,"","/"+currentPage.current);return;}
      setRootDirty(false);setPartImport(false);setCategoryForm(false);setUserForm(false);
      window.scrollTo({ top: 0, behavior: "instant" });
      detailRequest.current++;
      setPage(route());
      setSelected(null);
      setCreating(false);
    };
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);
  useEffect(() => {
    history.replaceState(null, "", auth.token ? "/" + page : "/login");
  }, [auth.token]);
  useEffect(() => {
    if (!success) return;
    const timer = setTimeout(() => setSuccess(""), 5000);
    return () => clearTimeout(timer);
  }, [success]);
  useEffect(() => {
    if (!auth.token) return;
    const controller = new AbortController();
    api("/categories", "GET", undefined, false, controller.signal)
      .then(setCats)
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      });
    return () => controller.abort();
  }, [auth.token, version]);
  useEffect(() => {
    if (!auth.token || page !== "parts") return;
    const controller = new AbortController();
    setLoading(true);
    const timer = setTimeout(() => {
      api(
        "/parts?" +
          new URLSearchParams({ q: query, page: String(listPage), ...filters }),
        "GET",
        undefined,
        false,
        controller.signal,
      )
        .then((r) => {
          setParts(r.items);
          setTotal(r.total);
        })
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
  }, [auth.token, query, listPage, filters, version, page]);
  useEffect(() => {
    if (!auth.token || page !== "users" || auth.role !== "admin") return;
    const controller = new AbortController();
    api("/users", "GET", undefined, false, controller.signal)
      .then(setUsers)
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      });
    return () => controller.abort();
  }, [page, auth.token, version]);
  async function detail(p: Part, resetTab = true) {
    const request = ++detailRequest.current;
    const [fresh, bom, documents, parents] = await Promise.all([
      api("/parts/" + p.id),
      api(`/parts/${p.id}/bom`),
      api(`/parts/${p.id}/documents`),
      api(`/parts/${p.id}/where-used`),
    ]);
    if (request !== detailRequest.current) return;
    setSelected(fresh);
    setLines(bom);
    setDocs(documents);
    setUsed(parents);
    setLineEdit(null);
    if (resetTab) {setTab("info");setDocumentView("list");setBomForm(false);}
  }
  function filter(key: string, value: string) {
    setFilters((f) => {
      const next = { ...f };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
    setListPage(1);
  }
  const refresh = () => setVersion((v) => v + 1);
  const fields = (p?: Part) => (
    <>
      <label>
        کد قطعه
        <input
          name="code"
          required
          maxLength={100}
          defaultValue={p?.code}
          dir="ltr"
          placeholder="مثلاً P-100"
        />
      </label>
      <label>
        نام قطعه
        <input
          name="name"
          required
          maxLength={300}
          defaultValue={p?.name}
          placeholder="نام قابل شناسایی قطعه"
        />
      </label>
      <label>
        نوع تأمین
        <select name="supply" defaultValue={p?.supply || "BUY"}>
          <option value="BUY">خریدنی</option>
          <option value="MAKE">ساختنی</option>
        </select>
      </label>
      <label>
        واحد مصرف
        <input name="unit" required defaultValue={p?.unit || "عدد"} />
      </label>
      <label>
        دسته‌بندی
        <select name="category_id" defaultValue={p?.category_id || ""}>
          <option value="">بدون دسته‌بندی</option>
          {cats.map((c) => (
            <option key={c.id} value={c.id}>
              {categoryPath(c)}
            </option>
          ))}
        </select>
      </label>
      <label>
        وضعیت
        <select name="active" defaultValue={String(p?.active ?? true)}>
          <option value="true">فعال</option>
          <option value="false">آرشیو</option>
        </select>
      </label>
      <label className="full">
        توضیحات
        <textarea
          name="description"
          defaultValue={p?.description}
          rows={3}
          placeholder="مشخصات و نکات فنی قطعه"
        />
      </label>
    </>
  );
  function categoryPath(c: Category): string {
    const names = [c.name];
    const seen = new Set([c.id]);
    let parent = cats.find((x) => x.id === c.parent_id);
    while (parent && !seen.has(parent.id)) {
      names.unshift(parent.name);
      seen.add(parent.id);
      parent = cats.find((x) => x.id === parent!.parent_id);
    }
    return names.join(" / ");
  }
  function categoryTree(parent: number | null = null): React.ReactNode {
    return cats
      .filter((c) => c.parent_id === parent)
      .map((c) => (
        <div className="category-node" key={c.id}>
          <div className="category-row">
            <div className="identity">
              <span className="folder-icon">
                <Icon name="categories" />
              </span>
              <div>
                <strong>{c.name}</strong>
                <small>
                  {c.parent_id
                    ? "زیرمجموعهٔ " +
                      cats.find((x) => x.id === c.parent_id)?.name
                    : "دستهٔ اصلی"}
                </small>
              </div>
            </div>
            <div className="actions">
              <button
                onClick={() => {
                  setFilters({ category_id: String(c.id) });
                  setQuery("");
                  setListPage(1);
                  navigate("parts");
                }}
              >
                مشاهده قطعات
              </button>
              {edit && (
                <>
                  <button onClick={() => leaveView(()=>{setCategoryEdit(c);setCategoryForm(true);})}>
                    ویرایش و جابه‌جایی
                  </button>
                  {directEdit&&<button
                    className="danger-text"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        if (confirm(`دستهٔ «${c.name}» حذف شود؟`)) {
                          await api("/categories/" + c.id, "DELETE");
                          refresh();
                        }
                      })
                    }
                  >
                    حذف
                  </button>}
                </>
              )}
            </div>
          </div>
          <div className="category-children">{categoryTree(c.id)}</div>
        </div>
      ));
  }
  const tabs: Record<string, string> = {
    info: "مشخصات قطعه",
    bom: "اجزای مستقیم",
    used: "محل استفاده",
    docs: "مستندات",
    ...(auth.role === "admin" ? { history: "تاریخچه تغییرات" } : {}),
  };
  const notices = (
    <div className="notices">
      {error && (
        <div className="notice error" role="alert">
          <span>{error}</span>
          <button aria-label="بستن خطا" onClick={() => setError("")}>
            ×
          </button>
        </div>
      )}
      {success && (
        <div className="notice success" role="status">
          <Icon name="check" />
          {success}
        </div>
      )}
      {busy && (
        <div role="status" className="progress">
          در حال پردازش…
        </div>
      )}
    </div>
  );
  if (!auth.token)
    return (
      <div className="login-screen">
        <div className="login-brand">
          <span className="brand-mark">
            <Icon />
          </span>
          <strong>کارگاه</strong>
          <span>مدیریت مهندسی و ساخت</span>
        </div>
        <main className="login-card">
          <span className="eyebrow">فضای کار مهندسی</span>
          <h1>به کارگاه خوش آمدید</h1>
          <p>قطعات، ساختار محصول و مستندات فنی را در یک‌جا مدیریت کنید.</p>
          {notices}
          <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
            onSubmit={(e) => {
              const d = formData(e);
              void run(async () => {
                const a = await api("/auth/login", "POST", d);
                sessionStorage.setItem("auth", JSON.stringify(a));
                setAuth(a);
              });
            }}
          >
            <label>
              نام کاربری
              <input
                name="username"
                autoComplete="username"
                required
                dir="ltr"
                autoFocus
              />
            </label>
            <label>
              رمز عبور
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
                dir="ltr"
              />
            </label>
            <button className="primary" disabled={busy}>
              {busy ? "در حال ورود…" : "ورود به فضای کار"}
              <Icon name="back" />
            </button>
          </form>
        </main>
        <p className="login-footer">
          کارگاه · سامانه مدیریت قطعات و ساختار محصول
        </p>
      </div>
    );

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="/parts"
          onClick={(e) => {
            e.preventDefault();
            navigate("parts");
          }}
        >
          <span className="brand-mark">
            <Icon />
          </span>
          <span>
            <strong>کارگاه</strong>
            <small>مدیریت مهندسی و ساخت</small>
          </span>
        </a>
        <span className="nav-caption">فضای کار</span>
        <nav aria-label="منوی اصلی">
          {Object.entries(routes)
            .filter(
              ([key]) =>
                key === "changes" ? edit : !["users", "audit"].includes(key) || auth.role === "admin",
            )
            .map(([key, title]) => (
              <a
                href={"/" + key}
                key={key}
                aria-current={page === key ? "page" : undefined}
                onClick={(e) => {
                  e.preventDefault();
                  navigate(key);
                }}
              >
                <Icon name={key === "parts" ? "box" : key} />
                {title}
                {page === key && <span className="nav-dot" />}
              </a>
            ))}
        </nav>
        <div className="sidebar-note">
          <Icon name="file" />
          <strong>از قطعه تا محصول</strong>
          <p>ساختار روشن، اطلاعات دقیق، تولید مطمئن.</p>
        </div>
        <div className="account">
          <span className="avatar">
            {auth.username?.slice(0, 1).toUpperCase()}
          </span>
          <div>
            <strong>{auth.username}</strong>
            <small>{roleNames[auth.role || "viewer"]}</small>
          </div>
          <button
            className="icon-button"
            aria-label="خروج از حساب"
            onClick={() => {
              if(!requestLeave())return;
              void run(async () => {
                await api("/auth/logout", "POST");
                sessionStorage.removeItem("auth");
                setAuth({});
                setSelected(null);setRootDirty(false);
              });
            }}
          >
            <Icon name="logout" />
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span>
            فضای کار <span className="separator">/</span>{" "}
            <strong>{routes[page]}</strong>
          </span>
          <span className="workspace-label">
            <span className="status-dot" /> مدیریت قطعات و BOM
          </span>
        </header>
        <main id="main-content">
          <div className="page-heading">
            <div>
              <span className="eyebrow">
                {page === "parts" ? "کتابخانه مهندسی" : "مدیریت کارگاه"}
              </span>
              <h1>
                {page === "parts" ? selected?.name || (creating ? "تعریف قطعه جدید" : partImport ? "ورود از پوشه" : routes[page]) : page === "categories" && categoryForm ? (categoryEdit ? "ویرایش دسته‌بندی" : "دسته‌بندی جدید") : page === "users" && userForm ? "کاربر جدید" : routes[page]}
              </h1>
              <p>
                {page === "parts" ? (
                  selected ? (
                    <>
                      <bdi>{selected.code}</bdi> · {supplyName(selected.supply)}{" "}
                      · {selected.unit}
                    </>
                  ) : (
                    "همه قطعات و مجموعه‌ها؛ منظم، قابل جست‌وجو و در دسترس."
                  )
                ) : page === "categories" ? (
                  "قطعات را با دسته‌ها و زیرشاخه‌های معنادار سازمان‌دهی کنید."
                ) : page === "reports" ? (
                  "نیاز مواد و قطعات را بر اساس ساختار جاری محصول محاسبه کنید."
                ) : page === "explorer" ? (
                  "دسته‌ها و قطعات را در یک درخت یکپارچه بسازید، مرور و جابه‌جا کنید."
                ) : page === "changes" ? (
                  "پیش‌نویس‌ها، بررسی مدیر و سوابق تغییرات قطعات و دسته‌بندی‌ها."
                ) : page === "audit" ? (
                  "چه کسی، چه زمانی، از کدام مرورگر و IP، چه چیزی را تغییر داده است؟"
                ) : (
                  "کاربران و سطح دسترسی به فضای کار را مدیریت کنید."
                )}
              </p>
            </div>
            {page === "parts" &&
              (selected ? (
                <button
                  onClick={() => {
                    if(!requestLeave())return;setRootDirty(false);
                    detailRequest.current++;
                    setSelected(null);
                  }}
                >
                  <Icon name="back" />
                  بازگشت به قطعات
                </button>
              ) : (
                edit && (
                  <button
                    className="primary"
                    onClick={() => leaveView(()=>{setCreating(!creating);setPartImport(false);})}
                  >
                    <Icon name="plus" />
                    {creating ? "بازگشت به فهرست قطعات" : "قطعه جدید"}
                  </button>
                )
              ))}
          </div>
          {notices}

          {page === "parts" && !selected && edit && !creating && <div className="actions"><button onClick={()=>leaveView(()=>setPartImport(!partImport))}>{partImport?"بازگشت به فهرست قطعات":"ورود از پوشه"}</button></div>}
          {page === "parts" && !selected && partImport && edit && <ImportPanel api={api} admin={directEdit} onDone={()=>void refresh()} />}
          {page === "parts" && !selected && (
            <>
              <div className="summary-strip" hidden={creating||partImport}>
                <div>
                  <span className="summary-icon">
                    <Icon />
                  </span>
                  <div>
                    <strong>{number(total)}</strong>
                    <small>
                      {Object.keys(filters).length || query
                        ? "قطعه مطابق جست‌وجو"
                        : "قطعه در کتابخانه"}
                    </small>
                  </div>
                </div>
                <div>
                  <span className="summary-icon">
                    <Icon name="categories" />
                  </span>
                  <div>
                    <strong>{number(cats.length)}</strong>
                    <small>دسته‌بندی تعریف‌شده</small>
                  </div>
                </div>
                <p>برای مشاهده مشخصات، اجزا و مستندات، قطعه را باز کنید.</p>
              </div>
              {creating && (
                <section className="card">
                  <div className="card-heading">
                    <h2>تعریف قطعه جدید</h2>
                    <span className="muted">
                      فیلدهای کد، نام و واحد الزامی‌اند.
                    </span>
                  </div>
                  <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                    className="form-grid"
                    onSubmit={(e) => {
                      const d = formData(e);
                      void run(async () => {
                        if(!directEdit){await draft("part",undefined,{fields:partData(d),bom:[],documents:[]});return;}
                        const p = await api("/parts", "POST", partData(d));
                        setCreating(false);
                        refresh();
                        await detail(p);
                      }, directEdit?"قطعه با موفقیت ایجاد شد.":"پیش‌نویس ذخیره شد؛ برای اعمال نیاز به تأیید مدیر دارد.");
                    }}
                  >
                    {fields()}
                    <div className="form-actions full">
                      <button className="primary" disabled={busy}>
                        {directEdit?"ذخیره قطعه":"ذخیره پیش‌نویس"}
                      </button>
                      <button type="button" onClick={() => leaveView(()=>setCreating(false))}>
                        انصراف
                      </button>
                    </div>
                  </form>
                </section>
              )}
              <section className="card data-card" hidden={creating||partImport}>
                <div className="card-heading">
                  <h2>
                    فهرست قطعات <span className="count">{number(total)}</span>
                  </h2>
                  <span className="muted">{number(25)} مورد در هر صفحه</span>
                </div>
                <div className="filters">
                  <label className="search-field">
                    <span>جست‌وجوی قطعه</span>
                    <div className="search-input">
                      <Icon name="search" />
                      <input
                        placeholder="کد یا نام قطعه را جست‌وجو کنید…"
                        value={query}
                        onChange={(e) => {
                          setQuery(e.target.value);
                          setListPage(1);
                        }}
                      />
                    </div>
                  </label>
                  <label>
                    نوع تأمین
                    <select
                      value={filters.supply || ""}
                      onChange={(e) => filter("supply", e.target.value)}
                    >
                      <option value="">همه انواع</option>
                      <option value="MAKE">ساختنی</option>
                      <option value="BUY">خریدنی</option>
                    </select>
                  </label>
                  <label>
                    وضعیت
                    <select
                      value={filters.active || ""}
                      onChange={(e) => filter("active", e.target.value)}
                    >
                      <option value="">همه وضعیت‌ها</option>
                      <option value="true">فعال</option>
                      <option value="false">آرشیو</option>
                    </select>
                  </label>
                  <label>
                    دسته‌بندی
                    <select
                      value={filters.category_id || ""}
                      onChange={(e) => filter("category_id", e.target.value)}
                    >
                      <option value="">همه دسته‌ها</option>
                      {cats.map((c) => (
                        <option key={c.id} value={c.id}>
                          {categoryPath(c)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {(query || Object.keys(filters).length > 0) && (
                    <button
                      onClick={() => {
                        setQuery("");
                        setFilters({});
                        setListPage(1);
                      }}
                    >
                      پاک‌کردن
                    </button>
                  )}
                </div>
                <div aria-busy={loading}>
                  {loading ? (
                    <div className="loading" role="status">
                      در حال دریافت قطعات…
                    </div>
                  ) : parts.length ? (
                    <Table
                      headers={[
                        "کد قطعه",
                        "نام و شرح قطعه",
                        "نوع تأمین",
                        "دسته‌بندی",
                        "واحد",
                        "وضعیت",
                        "عملیات",
                      ]}
                    >
                      {parts.map((p) => (
                        <tr key={p.id}>
                          <td>
                            <bdi className="code">{p.code}</bdi>
                          </td>
                          <td>
                            <button
                              className="text-button part-name"
                              onClick={() => void run(() => detail(p))}
                            >
                              {p.name}
                            </button>
                            <small className="cell-description">
                              {p.description || "بدون توضیحات"}
                            </small>
                          </td>
                          <td>
                            <Badge tone={p.supply === "MAKE" ? "blue" : ""}>
                              {supplyName(p.supply)}
                            </Badge>
                          </td>
                          <td>
                            {cats.find((c) => c.id === p.category_id)?.name ||
                              "بدون دسته"}
                          </td>
                          <td>{p.unit}</td>
                          <td>
                            <Badge tone={p.active ? "green" : "gray"}>
                              {p.active ? "فعال" : "آرشیو"}
                            </Badge>
                          </td>
                          <td>
                            <button
                              className="text-button"
                              disabled={busy}
                              onClick={() => void run(() => detail(p))}
                            >
                              مشاهده ←
                            </button>
                          </td>
                        </tr>
                      ))}
                    </Table>
                  ) : (
                    <Empty
                      title="قطعه‌ای پیدا نشد"
                      text="عبارت جست‌وجو یا فیلترها را تغییر دهید؛ می‌توانید قطعه جدید هم تعریف کنید."
                    />
                  )}
                </div>
                <div className="pagination">
                  <span>
                    {number(total)} قطعه · صفحه {number(listPage)} از{" "}
                    {number(Math.max(1, Math.ceil(total / 25)))}
                  </span>
                  <div>
                    <button
                      disabled={listPage === 1 || loading}
                      onClick={() => setListPage((n) => n - 1)}
                    >
                      قبلی
                    </button>
                    <button
                      disabled={listPage * 25 >= total || loading}
                      onClick={() => setListPage((n) => n + 1)}
                    >
                      بعدی
                    </button>
                  </div>
                </div>
              </section>
            </>
          )}

          {page === "parts" && selected && (
            <section className="card">
              <div className="tabs" role="tablist" aria-label="جزئیات قطعه">
                {Object.entries(tabs).map(([key, title]) => (
                  <button
                    key={key}
                    role="tab"
                    id={"tab-" + key}
                    aria-controls={"panel-" + key}
                    aria-selected={tab === key}
                    tabIndex={tab === key ? 0 : -1}
                    onKeyDown={(e) => {
                      if (
                        ["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                          e.key,
                        )
                      ) {
                        e.preventDefault();
                        const keys = Object.keys(tabs);
                        const index = keys.indexOf(tab);
                        const next =
                          e.key === "Home"
                            ? keys[0]
                            : e.key === "End"
                              ? keys[keys.length - 1]
                              : keys[
                                  (index +
                                    (e.key === "ArrowLeft"
                                      ? 1
                                      : keys.length - 1)) %
                                    keys.length
                                ];
                        leaveView(()=>setTab(next));
                        document.getElementById("tab-" + next)?.focus();
                      }
                    }}
                    onClick={() => leaveView(()=>setTab(key))}
                  >
                    {title}
                    {key !== "info" && key !== "history" && (
                      <span className="count">
                        {number(
                          key === "bom"
                            ? lines.length
                            : key === "docs"
                              ? docs.length
                              : used.length,
                        )}
                      </span>
                    )}
                  </button>
                ))}
              </div>
              <div
                className="detail-content"
                role="tabpanel"
                id={"panel-" + tab}
                aria-labelledby={"tab-" + tab}
              >
                {tab === "history" && auth.role === "admin" && (
                  <AuditPage api={api} partId={selected.id} />
                )}
                {tab === "info" && (
                  <>
                    <div className="section-heading">
                      <h2>اطلاعات پایه</h2>
                      <Badge tone={selected.active ? "green" : "gray"}>
                        {selected.active ? "قطعه فعال" : "قطعه آرشیوشده"}
                      </Badge>
                    </div>
                    <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                      key={selected.id}
                      onSubmit={(e) => {
                        const d = formData(e);
                        void run(async () => {
                          if(!directEdit){
                            const r=await api("/changes","POST",{entity_type:"part",entity_id:selected.id});
                            await api("/changes/"+r.id,"PUT",{version:r.version,payload:{...r.payload,fields:partData(d)}});
                            setChangeId(r.id);navigate("changes",true);return;
                          }
                          const p = await api(
                            "/parts/" + selected.id,
                            "PUT",
                            partData(d),
                          );
                          setSelected(p);
                          refresh();
                        }, directEdit?"تغییرات قطعه ذخیره شد.":"پیش‌نویس تغییرات ذخیره شد.");
                      }}
                    >
                      <fieldset className="form-grid" disabled={!edit || busy}>
                        {fields(selected)}
                        {edit && (
                          <div className="form-actions full">
                            <button className="primary">{directEdit?"ذخیره تغییرات":"ذخیره پیش‌نویس تغییرات"}</button>
                          </div>
                        )}
                      </fieldset>
                    </form>
                  </>
                )}
                {tab === "bom" && (
                  <>
                    <div className="section-heading">
                      <div>
                        <h2>ساختار مستقیم محصول</h2>{auth.role==="editor"&&<button onClick={()=>void run(()=>draft("part",selected.id))}>ویرایش ساختار در پیش‌نویس</button>}
                        <p>
                          مقدار مصرف هر جزء برای یک واحد از «{selected.name}»
                        </p>
                      </div>
                    </div>
                    {directEdit&&selected.supply==="MAKE"&&selected.active&&<div className="actions"><button onClick={()=>leaveView(()=>{setBomForm(!bomForm);setLineEdit(null);})}>{bomForm?"بازگشت به فهرست اجزا":"افزودن جزء"}</button></div>}
                    <div hidden={bomForm}>
                    {lines.length ? (
                      <Table
                        headers={[
                          "کد جزء",
                          "نام قطعه",
                          "نوع تأمین",
                          "مقدار مصرف",
                          "واحد",
                          "یادداشت",
                          "عملیات",
                        ]}
                      >
                        {lines.map((l) => (
                          <tr key={l.id}>
                            <td>
                              <bdi className="code">{l.component.code}</bdi>
                            </td>
                            <td>
                              <button
                                className="text-button part-name"
                                onClick={() =>
                                  void run(() => detail(l.component))
                                }
                              >
                                {l.component.name}
                              </button>
                            </td>
                            <td>
                              <Badge
                                tone={
                                  l.component.supply === "MAKE" ? "blue" : ""
                                }
                              >
                                {supplyName(l.component.supply)}
                              </Badge>
                            </td>
                            <td className="numeric">{number(l.quantity)}</td>
                            <td>{l.component.unit}</td>
                            <td>{l.note || "—"}</td>
                            <td>
                              {directEdit && (
                                <div className="actions">
                                  <button onClick={() => leaveView(()=>{setLineEdit(l);setBomForm(true);})}>
                                    ویرایش
                                  </button>
                                  <button
                                    className="danger-text"
                                    disabled={busy}
                                    onClick={() =>
                                      void run(async () => {
                                        if (
                                          confirm(
                                            `رابطهٔ «${l.component.name}» از این محصول حذف شود؟`,
                                          )
                                        ) {
                                          await api("/bom/" + l.id, "DELETE");
                                          await detail(selected, false);
                                        }
                                      })
                                    }
                                  >
                                    حذف
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        ))}
                      </Table>
                    ) : (
                      <Empty
                        title="جزئی برای این قطعه تعریف نشده"
                        text={
                          selected.supply === "MAKE"
                            ? "برای تعریف اجزای محصول، دکمه افزودن جزء را بزنید."
                            : "قطعات خریدنی ساختار BOM ندارند."
                        }
                      />
                    )}
                    </div>
                    {bomForm && directEdit && selected.supply === "MAKE" && selected.active && (
                      <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                        className="inset-form"
                        key={lineEdit?.id || "new-line"}
                        onSubmit={(e) => {
                          const d = formData(e);
                          void run(async () => {
                            await api(`/parts/${selected.id}/bom`, "PUT", d);
                            await detail(selected, false);setBomForm(false);
                          }, "مقدار مصرف جزء ذخیره شد.");
                        }}
                      >
                        <div className="section-heading">
                          <h3>
                            {lineEdit
                              ? "ویرایش مقدار مصرف"
                              : "افزودن جزء به ساختار"}
                          </h3>
                          {lineEdit && (
                            <button
                              type="button"
                              onClick={() => leaveView(()=>{setLineEdit(null);setBomForm(false);})}
                            >
                              انصراف از ویرایش
                            </button>
                          )}
                        </div>
                        {lineEdit ? (
                          <label>
                            قطعه
                            <input
                              value={
                                lineEdit.component.code +
                                " — " +
                                lineEdit.component.name
                              }
                              readOnly
                            />
                            <input
                              type="hidden"
                              name="component_part_id"
                              value={lineEdit.component_part_id}
                            />
                          </label>
                        ) : (
                          <PartPicker
                            api={api}
                            label="قطعهٔ جزء"
                            name="component_part_id"
                            exclude={selected.id}
                            active
                          />
                        )}
                        <div className="form-grid">
                          <label>
                            مقدار مصرف
                            <input
                              name="quantity"
                              type="number"
                              step="any"
                              min="0.000000001"
                              required
                              defaultValue={compactDecimal(lineEdit?.quantity)}
                              placeholder="مثلاً ۲"
                            />
                          </label>
                          <label>
                            یادداشت
                            <input
                              name="note"
                              defaultValue={lineEdit?.note}
                              placeholder="توضیح اختیاری درباره مصرف"
                            />
                          </label>
                        </div>
                        <p className="help">
                          انتخاب جزء تکراری، مقدار مصرف همان رابطه را
                          به‌روزرسانی می‌کند.
                        </p>
                        <button className="primary" disabled={busy}>
                          {lineEdit ? "ذخیره مقدار مصرف" : "افزودن جزء"}
                        </button>
                      </form>
                    )}
                  </>
                )}
                {tab === "used" && (
                  <>
                    <h2>والدهای مستقیم این قطعه</h2>
                    {used.length ? (
                      <Table
                        headers={[
                          "کد والد",
                          "نام مجموعه",
                          "نوع تأمین",
                          "وضعیت",
                          "عملیات",
                        ]}
                      >
                        {used.map((p) => (
                          <tr key={p.id}>
                            <td>
                              <bdi className="code">{p.code}</bdi>
                            </td>
                            <td>{p.name}</td>
                            <td>{supplyName(p.supply)}</td>
                            <td>{p.active ? "فعال" : "آرشیو"}</td>
                            <td>
                              <button onClick={() => void run(() => detail(p))}>
                                باز کردن مجموعه ←
                              </button>
                            </td>
                          </tr>
                        ))}
                      </Table>
                    ) : (
                      <Empty
                        title="هنوز در مجموعه‌ای استفاده نشده"
                        text="این فهرست، محصولاتی را نشان می‌دهد که این قطعه جزء مستقیم آن‌هاست."
                      />
                    )}
                  </>
                )}
                {tab === "docs" && (
                  <>
                    <h2>مستندات فنی</h2>{auth.role==="editor"&&<button onClick={()=>void run(()=>draft("part",selected.id))}>ویرایش اسناد در پیش‌نویس</button>}
                    {edit&&<div className="actions">{documentView==="list"?<><button onClick={()=>leaveView(()=>setDocumentView("batch"))}>افزودن چند سند</button>{directEdit&&<button onClick={()=>leaveView(()=>setDocumentView("single"))}>افزودن سند تکی</button>}</>:<button onClick={()=>leaveView(()=>setDocumentView("list"))}>بازگشت به فهرست اسناد</button>}</div>}
                    <div hidden={documentView!=="list"}>
                    {docs.length ? (
                      <div className="document-list">
                        {docs.map((d) => (
                          <article key={d.id}>
                            <span className="document-icon">
                              <Icon name="file" />
                            </span>
                            <div className="document-info">
                              <strong>{d.title}</strong>
                              <p>
                                {d.kind} · <bdi>{d.original}</bdi> ·{" "}
                                {number(d.size / 1024)} کیلوبایت
                              </p>
                              <small>
                                شماره نقشه: {d.drawing || "—"} · بازنگری:{" "}
                                {d.revision || "—"}
                              </small>
                            </div>
                            <div className="actions">
                              <button
                                onClick={() =>
                                  void run(async () =>
                                    download(
                                      await api(
                                        `/documents/${d.id}/download`,
                                        "GET",
                                        undefined,
                                        true,
                                      ),
                                      d.original,
                                    ),
                                  )
                                }
                              >
                                دانلود
                              </button>
                              {directEdit && (
                                <>
                                  <button
                                    onClick={() =>
                                      void run(async () => {
                                        const title = prompt(
                                          "عنوان سند",
                                          d.title,
                                        );
                                        if (title) {
                                          await api(
                                            "/documents/" + d.id,
                                            "PUT",
                                            { ...d, title },
                                          );
                                          await detail(selected, false);
                                        }
                                      })
                                    }
                                  >
                                    تغییر عنوان
                                  </button>
                                  <button
                                    className="danger-text"
                                    disabled={busy}
                                    onClick={() =>
                                      void run(async () => {
                                        if (
                                          confirm(`سند «${d.title}» حذف شود؟`)
                                        ) {
                                          await api(
                                            "/documents/" + d.id,
                                            "DELETE",
                                          );
                                          await detail(selected, false);
                                        }
                                      })
                                    }
                                  >
                                    حذف
                                  </button>
                                </>
                              )}
                            </div>
                          </article>
                        ))}
                      </div>
                    ) : (
                      <Empty
                        title="سندی بارگذاری نشده"
                        text="نقشه، مشخصات فنی و روش تولید این قطعه را اینجا نگه دارید."
                      />
                    )}
                    </div>
                    {edit && documentView==="batch" && <ImportPanel api={api} admin={directEdit} partId={selected.id} onDone={()=>void detail(selected,false)} />}
                    {directEdit && documentView==="single" && (
                      <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                        className="inset-form"
                        onSubmit={(e) => {
                          e.preventDefault();
                          const form = e.currentTarget;
                          const data = new FormData(form);
                          void run(async () => {
                            await api(
                              `/parts/${selected.id}/documents`,
                              "POST",
                              data,
                            );
                            form.reset();
                            await detail(selected, false);
                          }, "سند بارگذاری شد.");
                        }}
                      >
                        <h3>بارگذاری سند جدید</h3>
                        <div className="form-grid">
                          <label>
                            عنوان سند
                            <input name="title" required />
                          </label>
                          <label>
                            نوع سند
                            <input name="kind" list="kinds" required />
                            <datalist id="kinds">
                              <option>نقشه</option>
                              <option>روش تولید</option>
                              <option>مشخصات</option>
                            </datalist>
                          </label>
                          <label>
                            شماره نقشه
                            <input name="drawing" />
                          </label>
                          <label>
                            بازنگری
                            <input name="revision" />
                          </label>
                          <label className="full">
                            فایل سند
                            <input name="file" type="file" required />
                            <span className="help">
                              حداکثر حجم پیش‌فرض: ۲۰ مگابایت · نقشه، تصویر،
                              اسناد و فایل‌های CAD
                            </span>
                          </label>
                        </div>
                        <button className="primary" disabled={busy}>
                          بارگذاری سند
                        </button>
                      </form>
                    )}
                  </>
                )}
              </div>
            </section>
          )}

          {page === "categories" && (
            <div className="management-views">
              <div className="actions">{edit&&<button onClick={()=>leaveView(()=>{setCategoryForm(!categoryForm);setCategoryEdit(null);})}>{categoryForm?"بازگشت به فهرست دسته‌ها":"دسته‌بندی جدید"}</button>}</div>
              <section hidden={categoryForm} className="card">
                <div className="card-heading">
                  <h2>درخت دسته‌بندی‌ها</h2>
                  <Badge>{number(cats.length)} دسته</Badge>
                </div>
                <div className="category-tree">
                  {cats.length ? (
                    categoryTree()
                  ) : (
                    <Empty
                      title="هنوز دسته‌ای ندارید"
                      text="برای تعریف اولین دسته، دکمه دسته‌بندی جدید را بزنید."
                    />
                  )}
                </div>
              </section>
              {edit && categoryForm && (
                <section className="card">
                  <h2>
                    {categoryEdit ? "ویرایش دسته‌بندی" : "دسته‌بندی جدید"}
                  </h2>
                  <p>برای جابه‌جایی، دستهٔ والد را انتخاب کنید.</p>
                  <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                    key={categoryEdit?.id || "new"}
                    onSubmit={(e) => {
                      const d = formData(e);
                      void run(async () => {
                        if(!directEdit){
                          if(categoryEdit){const r=await api("/changes","POST",{entity_type:"category",entity_id:categoryEdit.id});await api("/changes/"+r.id,"PUT",{version:r.version,payload:{fields:{name:d.name,parent_id:d.parent_id?Number(d.parent_id):null}}});setChangeId(r.id);navigate("changes",true);}
                          else await draft("category",undefined,{fields:{name:d.name,parent_id:d.parent_id?Number(d.parent_id):null}});
                          return;
                        }
                        await api(
                          "/categories" +
                            (categoryEdit ? "/" + categoryEdit.id : ""),
                          categoryEdit ? "PUT" : "POST",
                          {
                            ...d,
                            parent_id: d.parent_id ? Number(d.parent_id) : null,
                          },
                        );
                        setCategoryEdit(null);setCategoryForm(false);
                        refresh();
                      }, directEdit?"دسته‌بندی ذخیره شد.":"پیش‌نویس دسته‌بندی ذخیره شد.");
                    }}
                  >
                    <label>
                      نام دسته
                      <input
                        name="name"
                        required
                        defaultValue={categoryEdit?.name}
                      />
                    </label>
                    <label>
                      دستهٔ والد
                      <select
                        name="parent_id"
                        defaultValue={categoryEdit?.parent_id || ""}
                      >
                        <option value="">بدون والد (دستهٔ اصلی)</option>
                        {cats
                          .filter((c) => c.id !== categoryEdit?.id)
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {categoryPath(c)}
                            </option>
                          ))}
                      </select>
                    </label>
                    <div className="form-actions">
                      <button className="primary" disabled={busy}>
                        {directEdit?"ذخیره دسته":"ذخیره پیش‌نویس دسته"}
                      </button>
                      {categoryEdit && (
                        <button
                          type="button"
                          onClick={() => leaveView(()=>{setCategoryEdit(null);setCategoryForm(false);})}
                        >
                          انصراف
                        </button>
                      )}
                    </div>
                  </form>
                </section>
              )}
            </div>
          )}

          {page === "reports" && (
            <>
              <div className="actions" aria-label="بخش‌های سفارش و گزارش">{[["orders","سفارش‌های تولید"],["builder","گزارش تک‌محصولی جدید"],["history","سوابق گزارش‌های قبلی"]].map(([value,label])=><button key={value} aria-pressed={reportMode===value} onClick={()=>leaveView(()=>setReportMode(value))}>{label}</button>)}</div>
              <div hidden={reportMode!=="orders"}><OrdersPage api={api} admin={auth.role === "admin"} /></div>
              <div hidden={reportMode!=="builder"} className="legacy-report-tools">
              <section className="card report-config">
                <div className="card-heading">
                  <h2>ساخت گزارش تولید جدید</h2>
                  <Badge tone="blue">نیاز ناخالص</Badge>
                </div>
                <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run(async () => {
                      setReport(null);
                      const r = await api("/reports/preview", "POST", {
                        part_id: Number(target),
                        quantity,
                      });
                      setReport(r);
                      setReportSource(target + ":" + quantity);
                    });
                  }}
                >
                  <ProductSelector
                    api={api}
                    value={target}
                    onChange={(v) => {
                      setTarget(v);
                      setReport(null);
                    }}
                  />
                  <label>
                    تعداد تولید
                    <input
                      type="number"
                      min="0.000001"
                      step="any"
                      required
                      value={quantity}
                      onChange={(e) => {
                        setQuantity(e.target.value);
                        setReport(null);
                      }}
                    />
                  </label>
                  <details className="order-metadata" open>
                    <summary>
                      اطلاعات سفارش <span className="muted">اختیاری</span>
                    </summary>
                    <p className="help">
                      این اطلاعات همراه خروجی Excel و در سوابق گزارش‌ها ثبت
                      می‌شود.
                    </p>
                    <div className="form-grid">
                      <label>
                        سفارش‌دهنده / مشتری
                        <input
                          value={customerName}
                          maxLength={200}
                          onChange={(e) => setCustomerName(e.target.value)}
                          placeholder="نام شخص یا شرکت"
                        />
                      </label>
                      <label>
                        شماره سفارش / مرجع
                        <input
                          value={orderNumber}
                          maxLength={100}
                          onChange={(e) => setOrderNumber(e.target.value)}
                          placeholder="در صورت وجود"
                        />
                      </label>
                      <DateInput label="موعد تحویل" value={dueDate} onChange={setDueDate} />
                      <label className="full">
                        یادداشت سفارش
                        <textarea
                          rows={2}
                          value={orderNotes}
                          maxLength={2000}
                          onChange={(e) => setOrderNotes(e.target.value)}
                          placeholder="توضیح، پروژه یا نکات سفارش"
                        />
                      </label>
                    </div>
                  </details>
                  <div className="form-actions">
                    <button disabled={busy || !target}>
                      محاسبه و پیش‌نمایش
                    </button>
                    <button
                      className="primary"
                      type="button"
                      disabled={
                        busy ||
                        !target ||
                        !Number.isFinite(Number(quantity)) ||
                        Number(quantity) <= 0
                      }
                      onClick={() =>
                        void run(async () => {
                          const created = await api("/reports", "POST", {
                            part_id: Number(target),
                            quantity,
                            customer_name: customerName,
                            order_number: orderNumber,
                            notes: orderNotes,
                            due_date: dueDate || null,
                          });
                          setCreatedReportId(created.id);
                          setReportVersion((n) => n + 1);
                        }, "گزارش تولید ساخته شد؛ دریافت Excel از بخش سوابق گزارش‌ها در دسترس است.")
                      }
                    >
                      ساخت گزارش تولید
                    </button>
                  </div>
                </form>
                {createdReportId && (
                  <div className="created-production-report" role="status">
                    <Icon name="check" />
                    <span>گزارش {number(createdReportId)} ساخته شد.</span>
                    <a href="#production-report-history">
                      مشاهده گزارش و دریافت Excel ←
                    </a>
                  </div>
                )}
                <p className="help">
                  گزارش، نیاز مشترک در همه شاخه‌ها را جمع می‌کند. خود محصول در
                  جمع نیاز وارد نمی‌شود.
                </p>
              </section>
              {report && reportSource === target + ":" + quantity ? (
                <>
                  <div
                    className={
                      "report-status " +
                      (report.incomplete ? "warning" : "complete")
                    }
                  >
                    <Icon name={report.incomplete ? "file" : "check"} />
                    <div>
                      <strong>
                        {report.incomplete
                          ? "ساختار محصول نیاز به تکمیل دارد"
                          : "ساختار محصول کامل است"}
                      </strong>
                      <p>
                        {report.incomplete
                          ? "اجزای قطعات ساختنی زیر تعریف نشده‌اند: " +
                            report.missing.join("، ")
                          : "نیاز قطعات با ساختار فعلی محصول محاسبه شد."}
                      </p>
                    </div>
                  </div>
                  <section className="card">
                    <div className="card-heading">
                      <h2>جمع نیاز قطعات</h2>
                      <Badge>{number(report.totals.length)} قطعه</Badge>
                    </div>
                    {report.totals.length ? (
                      <Table
                        headers={[
                          "کد قطعه",
                          "نام قطعه",
                          "نوع تأمین",
                          "مقدار کل",
                          "واحد",
                          "توضیحات",
                        ]}
                      >
                        {report.totals.map((r: Row) => (
                          <tr key={r.code}>
                            <td>
                              <bdi className="code">{r.code}</bdi>
                            </td>
                            <td>
                              <strong>{r.name}</strong>
                            </td>
                            <td>{supplyName(r.supply)}</td>
                            <td className="numeric">{number(r.total)}</td>
                            <td>{r.unit}</td>
                            <td>{r.warning || "—"}</td>
                          </tr>
                        ))}
                      </Table>
                    ) : (
                      <Empty
                        title="نیازی برای اجزا محاسبه نشد"
                        text="ساختار اجزای محصول را تکمیل کنید."
                      />
                    )}
                  </section>
                  <section className="card">
                    <div className="card-heading">
                      <h2>ساختار BOM و نیاز هر شاخه</h2>
                    </div>
                    <Table
                      headers={[
                        "سطح",
                        "قطعه",
                        "مسیر کدها",
                        "ضریب مصرف",
                        "نیاز در شاخه",
                        "واحد",
                        "توضیحات",
                      ]}
                    >
                      {report.rows.map((r: Row, i: number) => (
                        <tr key={i}>
                          <td>{number(r.level)}</td>
                          <td>
                            <strong>{r.name}</strong>
                            <small className="cell-description">
                              <bdi>{r.code}</bdi>
                            </small>
                          </td>
                          <td>
                            <bdi className="path">{r.path}</bdi>
                          </td>
                          <td>{number(r.factor)}</td>
                          <td className="numeric">{number(r.need)}</td>
                          <td>{r.unit}</td>
                          <td>{r.warning || "—"}</td>
                        </tr>
                      ))}
                    </Table>
                  </section>
                </>
              ) : !createdReportId ? (
                <section className="card">
                  <Empty
                    title="گزارش تولید را آماده کنید"
                    text="یک محصول ساختنی و تعداد تولید را انتخاب کنید، سپس محاسبه را بزنید."
                  />
                </section>
              ) : null}
              </div>
              <div hidden={reportMode!=="history"}>
              <ReportHistory
                api={api}
                version={reportVersion}
                admin={auth.role === "admin"}
                latestId={createdReportId}
              />
              </div>
            </>
          )}

          {page === "users" && auth.role === "admin" && (
            <div className="management-views">
              <div className="actions"><button onClick={()=>leaveView(()=>setUserForm(!userForm))}>{userForm?"بازگشت به فهرست کاربران":"کاربر جدید"}</button></div>
              <section hidden={userForm} className="card">
                <div className="card-heading">
                  <h2>اعضای فضای کار</h2>
                  <Badge>{number(users.length)} کاربر</Badge>
                </div>
                <Table headers={["نام کاربری", "سطح دسترسی"]}>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td>
                        <strong>
                          <bdi>{u.username}</bdi>
                        </strong>
                      </td>
                      <td>
                        <Badge tone={u.role === "admin" ? "blue" : ""}>
                          {roleNames[u.role]}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </Table>
              </section>
              <section hidden={!userForm} className="card">
                <h2>کاربر جدید</h2>
                <p>سطح دسترسی متناسب با مسئولیت کاربر انتخاب شود.</p>
                <form onSubmitCapture={()=>{rootSubmission.current=true;}} onChangeCapture={() => setRootDirty(true)}
                  onSubmit={(e) => {
                    const d = formData(e);
                    const form = e.currentTarget;
                    void run(async () => {
                      await api("/users", "POST", d);
                      form.reset();setUserForm(false);
                      refresh();
                    }, "کاربر جدید ساخته شد.");
                  }}
                >
                  <label>
                    نام کاربری
                    <input
                      name="username"
                      required
                      autoComplete="off"
                      dir="ltr"
                    />
                  </label>
                  <label>
                    رمز عبور
                    <input
                      name="password"
                      type="password"
                      minLength={10}
                      required
                      autoComplete="new-password"
                      dir="ltr"
                    />
                    <span className="help">حداقل ۱۰ کاراکتر</span>
                  </label>
                  <label>
                    سطح دسترسی
                    <select name="role">
                      <option value="viewer">مشاهده‌گر</option>
                      <option value="editor">ویرایشگر</option>
                      <option value="admin">مدیر سیستم</option>
                    </select>
                  </label>
                  <p className="help">
                    مشاهده‌گر: خواندن و گزارش · ویرایشگر: مدیریت داده و اسناد ·
                    مدیر: مدیریت کاربران
                  </p>
                  <button className="primary" disabled={busy}>
                    ایجاد کاربر
                  </button>
                </form>
              </section>
            </div>
          )}
          {page === "explorer" && (
            <ExplorerPage
              api={api}
              canEdit={directEdit}
              onChanged={refresh}
              onOpenPart={(part) => {
                navigate("parts");
                void run(() => detail(part as Part));
              }}
            />
          )}
          {page === "changes" && edit && <ChangesPage key={auth.username} api={api} admin={directEdit} username={auth.username||""} initialId={changeId} onChanged={refresh} />}
          {page === "audit" && auth.role === "admin" && <AuditPage api={api} />}
          <footer className="page-footer">
            کارگاه <span>سامانه مدیریت قطعات و ساختار محصول</span>
          </footer>
        </main>
      </div>
    </div>
  );
}

function PartPicker({
  api,
  label,
  name,
  exclude,
  active,
  make,
  value,
  onChange,
  onSearch,
}: {
  api: (
    path: string,
    method?: string,
    data?: any,
    blob?: boolean,
    signal?: AbortSignal,
  ) => Promise<any>;
  label: string;
  name: string;
  exclude?: number;
  active?: boolean;
  make?: boolean;
  value?: string;
  onChange?: (v: string) => void;
  onSearch?: () => void;
}) {
  const [query, setQuery] = useState(""),
    [options, setOptions] = useState<Part[]>([]),
    [picked, setPicked] = useState(""),
    [loading, setLoading] = useState(true),
    [total, setTotal] = useState(0),
    [error, setError] = useState("");
  const selected = value ?? picked;
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setOptions([]);
    setError("");
    const timer = setTimeout(() => {
      api(
        "/parts?" +
          new URLSearchParams({
            q: query,
            size: "100",
            ...(active ? { active: "true" } : {}),
            ...(make ? { supply: "MAKE" } : {}),
          }),
        "GET",
        undefined,
        false,
        controller.signal,
      )
        .then((r) => {
          setOptions(r.items.filter((p: Part) => p.id !== exclude));
          setTotal(r.total);
        })
        .catch((e) => {
          if (e.name !== "AbortError")
            setError("دریافت فهرست قطعات ناموفق بود. دوباره جست‌وجو کنید.");
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, exclude, active, make]);
  return (
    <div className="part-picker">
      <label>
        جست‌وجوی {label}
        <input
          type="search"
          value={query}
          placeholder="کد یا نام قطعه…"
          onChange={(e) => {
            setQuery(e.target.value);
            setPicked("");
            onChange?.("");
            onSearch?.();
          }}
        />
      </label>
      <label>
        {label}
        <select
          name={name}
          required
          value={selected}
          disabled={loading}
          onChange={(e) => {
            setPicked(e.target.value);
            onChange?.(e.target.value);
          }}
        >
          <option value="">
            {loading
              ? "در حال دریافت…"
              : options.length
                ? "یک قطعه انتخاب کنید"
                : "قطعه‌ای یافت نشد"}
          </option>
          {options.map((p) => (
            <option key={p.id} value={p.id}>
              {p.code} — {p.name} ({p.unit})
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      {total > 100 && (
        <p className="help">
          ۱۰۰ نتیجهٔ اول نمایش داده می‌شود؛ برای یافتن قطعه، نام یا کد دقیق‌تری
          وارد کنید.
        </p>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
