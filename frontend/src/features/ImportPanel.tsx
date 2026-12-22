import {useUnsavedChanges} from "./view-navigation";
import "./import-panel.css";
import React, { useState } from "react";
type Folder = {
  key: string;
  kind: string;
  name: string;
  code: string;
  unit: string;
  supply: string;
};
type Doc = {
  file: File;
  node: string;
  title: string;
  kind: string;
  drawing: string;
  revision: string;
};
export default function ImportPanel({
  api,
  admin,
  partId,
  onDone,
}: {
  api: (path: string, method?: string, data?: any) => Promise<any>;
  admin: boolean;
  partId?: number;
  onDone: () => void;
}) {
  const [folders, setFolders] = useState<Folder[]>([]),
    [docs, setDocs] = useState<Doc[]>([]),
    [mode, setMode] = useState(admin ? "direct" : "draft"),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState(""),
    [confirmed, setConfirmed] = useState(false),
    [ignored, setIgnored] = useState<string[]>([]);
  useUnsavedChanges(Boolean(folders.length || docs.length));
  function add(files: FileList | File[], directory = false) {
    setConfirmed(false);
    setError("");
    const all = Array.from(files);
    const list = all.filter(f => /\.(pdf|png|jpe?g|docx|xlsx|dwg|dxf|step|stp|iges|igs)$/i.test(f.name));
    setIgnored(all.filter(f => !list.includes(f)).map(f => f.webkitRelativePath || f.name));
    const paths = new Set<string>();
    if (directory) {
      for (const f of all) {
        const pieces = f.webkitRelativePath.split("/");
        pieces.pop();
        for (let i = 1; i <= pieces.length; i++)
          paths.add(pieces.slice(0, i).join("/"));
      }
      setFolders(
        [...paths]
          .sort()
          .map((key) => ({
            key,
            kind: [...paths].some((p) => p.startsWith(key + "/"))
              ? "category"
              : "part",
            name: key.split("/").pop()!,
            code: key.split("/").pop()!,
            unit: "عدد",
            supply: "BUY",
          })),
      );
    }
    const rows = list.map((file) => ({
      file,
      node: partId
        ? "part"
        : file.webkitRelativePath.split("/").slice(0, -1).join("/"),
      title: file.name.replace(/\.[^.]+$/, ""),
      kind: "سند",
      drawing: "",
      revision: "",
    }));
    setDocs((old) => (directory ? rows : [...old, ...rows]));
    setMessage("");
  }
  async function chooseDirectory() {
    if (!(window as any).showDirectoryPicker) {
      setError(
        "برای این مرورگر از انتخاب فایل پوشه استفاده کنید؛ پوشه خالی در آن روش نمایش داده نمی‌شود.",
      );
      return;
    }
    try {
      const root = await (window as any).showDirectoryPicker();
      const paths: string[] = [];
      const files: File[] = [];
      async function walk(handle: any, path: string) {
        paths.push(path);
        for await (const child of handle.values()) {
          if (child.kind === "directory")
            await walk(child, path + "/" + child.name);
          else {
            const file = await child.getFile();
            Object.defineProperty(file, "webkitRelativePath", {
              value: path + "/" + file.name,
            });
            files.push(file);
          }
        }
      }
      await walk(root, root.name);
      add(files, true);
      setFolders(
        paths
          .sort()
          .map((key) => ({
            key,
            kind: paths.some((p) => p.startsWith(key + "/"))
              ? "category"
              : "part",
            name: key.split("/").pop()!,
            code: key.split("/").pop()!,
            unit: "عدد",
            supply: "BUY",
          })),
      );
    } catch (e) {
      if ((e as any).name !== "AbortError") setError(String(e));
    }
  }
  const update = (i: number, key: string, value: string) => {
    setConfirmed(false);
    setFolders(old => old.map((f,j) => j === i ? {...f,[key]:value} : f));
  };
  const unresolved = partId ? [] : docs.filter(d => d.node && !folders.some(f => f.key === d.node && f.kind === "part"));
  function assignDocument(d: Doc, node: string) {
    setConfirmed(false);
    setError("");
    setDocs(old => old.map(v => v === d ? {...v,node} : v));
  }
  function createDocumentPart(d: Doc) {
    const source = d.file.webkitRelativePath.split("/").slice(0,-1).join("/");
    const parent = folders.find(f => f.key === source && f.kind === "category");
    if (!parent) return;
    const stem = d.file.name.replace(/\.[^.]+$/, "");
    let key = source + "/@" + stem;
    let suffix = 2;
    while (folders.some(f => f.key === key)) key = source + "/@" + stem + "-" + suffix++;
    let code = stem.slice(0,100), serial = 2;
    while (folders.some(f => f.kind === "part" && f.code === code)) code = stem.slice(0,90) + "-" + serial++;
    setFolders(old => [...old, {key,kind:"part",name:stem,code,unit:"عدد",supply:"MAKE"}]);
    assignDocument(d,key);
  }
  const destinationEditor = (d: Doc) => <div className="imp-destination">
    <label>قطعه مقصد سند<select aria-label={"قطعه مقصد " + d.file.name} value={d.node} onChange={e => assignDocument(d,e.target.value)}>
      {unresolved.includes(d) && <option value={d.node}>نیاز به تعیین قطعه مقصد — {d.node}</option>}
      <option value="">نادیده گرفتن این سند</option>
      {folders.filter(f => f.kind === "part").map(f => <option key={f.key} value={f.key}>{f.key}</option>)}
    </select></label>
    {unresolved.includes(d) && folders.some(f => f.key === d.file.webkitRelativePath.split("/").slice(0,-1).join("/") && f.kind === "category") && <button type="button" onClick={() => createDocumentPart(d)}>ایجاد قطعه پیشنهادی برای {d.file.name}</button>}
  </div>;
  async function save() {
    if (unresolved.length) { setError("مقصد " + unresolved.length + " سند در بخش تصمیم‌های باقی‌مانده مشخص نشده است."); return; }
    if (!confirmed) { setError("ابتدا بررسی درخت را تأیید کنید."); return; }
    setBusy(true);
    setError("");
    try {
      const included = folders.filter((f) => f.kind !== "skip");
      const codes = new Set<string>();
      for (const f of included) {
        if (!f.name.trim()) throw new Error("نام لازم است: " + f.key);
        if (f.kind === "part") {
          if (!f.code.trim() || f.code.length > 100 || codes.has(f.code.trim())) throw new Error("کد قطعه باید یکتا و بین ۱ تا ۱۰۰ نویسه باشد: " + f.key);
          codes.add(f.code.trim());
          if (!f.unit.trim()) throw new Error("واحد لازم است: " + f.key);
        }
      }
      const nodes = included.map((f) => {
        let parent = f.key.split("/").slice(0, -1).join("/");
        while (parent && !included.some((p) => p.key === parent))
          parent = parent.split("/").slice(0, -1).join("/");
        if (parent && included.find(p => p.key === parent)?.kind !== "category") throw new Error("والد باید دسته باشد: " + f.key);
        return {
          key: f.key,
          parent: parent || null,
          kind: f.kind,
          fields:
            f.kind === "category"
              ? { name: f.name }
              : { name: f.name, code: f.code, unit: f.unit, supply: f.supply },
        };
      });
      const selected = docs.filter((d) => d.node);
      const form = new FormData();
      form.append(
        "manifest",
        JSON.stringify({
          mode: admin ? mode : "draft",
          part_id: partId || null,
          nodes,
          documents: selected.map(({ file, ...d }) => d),
        }),
      );
      selected.forEach((d) => form.append("files", d.file));
      const result = await api("/catalog/import", "POST", form);
      setMessage(
        result.mode === "direct"
          ? "ثبت مستقیم انجام شد."
          : "پیش‌نویس‌ها ذخیره شدند؛ در درخواست‌های تغییر، دسته‌های والد را پیش از زیرمجموعه‌ها ارسال و تأیید کنید.",
      );
      setFolders([]);
      setDocs([]);
      onDone();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const renderDocument = (d: Doc, i: number) => (
            <div className="form-grid" key={i}>
              <span>{d.file.webkitRelativePath || d.file.name}</span>
              {!partId && destinationEditor(d)}
              {["title", "kind", "drawing", "revision"].map((k) => (
                <label key={k}>
                  {
                    (
                      {
                        title: "عنوان",
                        kind: "نوع",
                        drawing: "شماره نقشه",
                        revision: "بازنگری",
                      } as any
                    )[k]
                  }
                  <input
                    value={(d as any)[k]}
                    onChange={(e) =>
                      setDocs((old) =>
                        old.map((v, j) =>
                          j === i ? { ...v, [k]: e.target.value } : v,
                        ),
                      )
                    }
                  />
                </label>
              ))}
              <button
                onClick={() => {setConfirmed(false); setDocs((old) => old.filter((_, j) => j !== i));}}
              >
                حذف از فهرست
              </button>
            </div>
  );
  return (
    <section className="card inset-form imp-panel">
      <p className="imp-steps">۱. انتخاب پوشه ← ۲. آماده‌سازی درخت و اسناد ← ۳. تأیید و ورود</p>
      <fieldset disabled={busy} onChangeCapture={e => { if ((e.target as unknown as HTMLInputElement).type !== "checkbox") setConfirmed(false); }}>
      <h3>{partId ? "بارگذاری گروهی اسناد" : "ورود از پوشه"}</h3>
      {!partId && (
        <>
          <p>
            پوشه اصلی را انتخاب کنید. درخت زیر فقط پیش‌نمایش است و هنوز چیزی ثبت نشده است. نقش دسته یا قطعه، نام، کد و مقصد اسناد را همین‌جا بررسی و ویرایش کنید. از پوشه‌ها BOM ساخته نمی‌شود.
          </p>
          <button type="button" onClick={() => void chooseDirectory()}>
            انتخاب پوشه (شامل پوشه‌های خالی)
          </button>
          <input
            aria-label="انتخاب پوشه اصلی"
            type="file"
            multiple
            {...({ webkitdirectory: "" } as any)}
            onChange={(e) => e.target.files && add(e.target.files, true)}
          />
        </>
      )}
      {partId && (
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            add(Array.from(e.dataTransfer.files));
          }}
        >
          <p>چند فایل را اینجا رها کنید یا انتخاب کنید.</p>
          <input
            aria-label="انتخاب چند سند"
            type="file"
            multiple
            onChange={(e) => e.target.files && add(e.target.files)}
          />
        </div>
      )}
      {!!unresolved.length && <section className="imp-decisions" aria-label="تصمیم‌های باقی‌مانده">
        <h4>{unresolved.length} سند نیاز به تعیین قطعه مقصد دارد</h4>
        <p>این اسناد داخل پوشه‌ای هستند که دسته یا نادیده‌گرفته‌شده است. برای هر سند قطعه مقصد را انتخاب کنید، یک قطعه پیشنهادی در دسته همان پوشه بسازید، یا صریحاً سند را نادیده بگیرید. هیچ سندی خودکار حذف نمی‌شود؛ درخت آماده‌سازی حفظ می‌شود.</p>
        <ul>{unresolved.map((d,i) => <li key={i}><strong dir="auto">{d.file.webkitRelativePath || d.file.name}</strong>{destinationEditor(d)}</li>)}</ul>
      </section>}
      {!!folders.length && (
        <>
          <button
            type="button"
            onClick={() => {setConfirmed(false);
              setFolders((old) =>
                old.map((f) => ({
                  ...f,
                  unit: f.unit || "عدد",
                  supply: f.supply || "BUY",
                  name: f.name || f.key.split("/").pop()!,
                  code: f.code || f.key.split("/").pop()!,
                })),
              );}
            }
          >
            تکمیل گروهی مقادیر خالی با پیشنهاد پوشه، عدد و خریدنی
          </button>
          <div className="imp-tree" aria-label="درخت آماده‌سازی ورود">
            {(() => {
              const branch = (f: Folder): React.ReactNode => {
                const i = folders.indexOf(f);
                return <li key={f.key}><details open><summary><strong>{f.name || f.key.split('/').pop()}</strong> · {f.kind === 'category' ? 'دسته' : f.kind === 'part' ? 'قطعه' : 'نادیده گرفته شده'}</summary>
                  <div className="imp-fields">
                    <label>نقش<select value={f.kind} onChange={e => update(i,'kind',e.target.value)}><option value="category">دسته</option><option value="part">قطعه</option><option value="skip">نادیده گرفتن</option></select></label>
                    {(['name','code','unit'] as const).map(k => <label key={k}>{({name:'نام',code:'کد یکتای قطعه',unit:'واحد'})[k]}<input disabled={f.kind !== 'part' && k !== 'name'} value={f[k]} onChange={e => update(i,k,e.target.value)}/></label>)}
                    <label>تأمین<select disabled={f.kind !== 'part'} value={f.supply} onChange={e => update(i,'supply',e.target.value)}><option value="BUY">خریدنی</option><option value="MAKE">ساختنی</option></select></label>
                  </div>
                  <small dir="auto">{f.key}</small>
                  <ul>{docs.map((d,i) => d.file.webkitRelativePath.split('/').slice(0,-1).join('/') === f.key ? <li key={i}>{renderDocument(d,i)}</li> : null)}{folders.filter(c => c.key.split('/').slice(0,-1).join('/') === f.key).map(branch)}</ul>
                </details></li>;
              };
              return <ul>{folders.filter(f => !f.key.includes('/')).map(branch)}</ul>;
            })()}
          </div>
        </>
      )}
      {!!ignored.length && <details><summary>{ignored.length} فایل پشتیبان یا با پسوند پشتیبانی‌نشده کنار گذاشته شد</summary><ul>{ignored.map((p,i) => <li key={i} dir="auto">{p}</li>)}</ul></details>}
      {!!docs.length && (
        <>
          <p>
            برای فایل‌های دسته یا مسیر مبهم، قطعه مقصد را انتخاب کنید یا «نادیده
            گرفتن» را بزنید. خطاهای تکرار مانع ثبت کل دسته می‌شوند.
          </p>
          {docs.map((d,i) => partId ? renderDocument(d,i) : null)}
        </>
      )}
      {admin && (
        <label>
          روش ذخیره
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="direct">ثبت مستقیم مدیر</option>
            <option value="draft">پیش‌نویس برای بررسی</option>
          </select>
        </label>
      )}
      {(!!folders.length || !!docs.length) && (
        <div className="imp-final"><p>{folders.filter(f => f.kind !== "skip").length} مورد و {docs.filter(d => d.node).length} سند برای ورود. خطای اعتبارسنجی مانع ثبت کل مجموعه می‌شود.</p><label><input type="checkbox" disabled={!!unresolved.length} checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> درخت، نوع موارد و مقصد اسناد را بررسی کردم؛ ورود به داده‌های اصلی را تأیید می‌کنم.</label><button className="primary" disabled={busy || !confirmed || !!unresolved.length} onClick={() => void save()}>
          {busy
            ? "در حال ثبت…"
            : mode === "direct"
              ? "ثبت مستقیم"
              : "ذخیره پیش‌نویس‌ها"}
        </button></div>
      )}
      {error && <p className="imp-error" role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      </fieldset>
    </section>
  );
}
