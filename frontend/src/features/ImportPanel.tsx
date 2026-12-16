import {useUnsavedChanges} from "./view-navigation";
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
    [message, setMessage] = useState("");
  useUnsavedChanges(Boolean(folders.length || docs.length));
  function add(files: FileList | File[], directory = false) {
    const list = Array.from(files);
    const paths = new Set<string>();
    if (directory) {
      for (const f of list) {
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
  const update = (i: number, key: string, value: string) =>
    setFolders((old) =>
      old.map((f, j) => (j === i ? { ...f, [key]: value } : f)),
    );
  async function save() {
    setBusy(true);
    setError("");
    try {
      const included = folders.filter((f) => f.kind !== "skip");
      const nodes = included.map((f) => {
        let parent = f.key.split("/").slice(0, -1).join("/");
        while (parent && !included.some((p) => p.key === parent))
          parent = parent.split("/").slice(0, -1).join("/");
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
      const invalid = docs.find(
        (d) =>
          d.node &&
          !partId &&
          !folders.some((f) => f.key === d.node && f.kind === "part"),
      );
      if (invalid)
        throw new Error(
          "مقصد سند " +
            invalid.file.name +
            " را به قطعه تغییر دهید یا نادیده بگیرید.",
        );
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
  return (
    <section className="card inset-form">
      <h3>{partId ? "بارگذاری گروهی اسناد" : "ورود از پوشه"}</h3>
      {!partId && (
        <>
          <p>
            پوشه اصلی را انتخاب کنید. نام و کد پیشنهادی قابل ویرایش است؛ جزئیات
            را بعداً تکمیل کنید. از پوشه‌ها BOM ساخته نمی‌شود.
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
      {!!folders.length && (
        <>
          <button
            type="button"
            onClick={() =>
              setFolders((old) =>
                old.map((f) => ({
                  ...f,
                  unit: f.unit || "عدد",
                  supply: f.supply || "BUY",
                  name: f.name || f.key.split("/").pop()!,
                  code: f.code || f.key.split("/").pop()!,
                })),
              )
            }
          >
            تکمیل گروهی مقادیر خالی با پیشنهاد پوشه، عدد و خریدنی
          </button>
          <div style={{ overflowX: "auto" }}>
            <table style={{ minWidth: 1050 }}>
              <thead>
                <tr>
                  <th>مسیر درختی</th>
                  <th>نقش</th>
                  <th>نام</th>
                  <th>کد</th>
                  <th>واحد</th>
                  <th>تأمین</th>
                </tr>
              </thead>
              <tbody>
                {folders.map((f, i) => (
                  <tr key={f.key}>
                    <td
                      style={{
                        paddingInlineStart: 16 * f.key.split("/").length,
                      }}
                    >
                      {f.key}
                    </td>
                    <td>
                      <select
                        value={f.kind}
                        onChange={(e) => update(i, "kind", e.target.value)}
                      >
                        <option value="category">دسته</option>
                        <option value="part">قطعه</option>
                        <option value="skip">نادیده گرفتن</option>
                      </select>
                    </td>
                    {["name", "code", "unit"].map((k) => (
                      <td key={k}>
                        <input
                          style={{ minWidth: 130 }}
                          aria-label={k + " " + f.key}
                          disabled={f.kind !== "part" && k !== "name"}
                          value={(f as any)[k]}
                          onChange={(e) => update(i, k, e.target.value)}
                        />
                      </td>
                    ))}
                    <td>
                      <select
                        value={f.supply}
                        disabled={f.kind !== "part"}
                        onChange={(e) => update(i, "supply", e.target.value)}
                      >
                        <option value="BUY">خریدنی</option>
                        <option value="MAKE">ساختنی</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {!!docs.length && (
        <>
          <p>
            برای فایل‌های دسته یا مسیر مبهم، قطعه مقصد را انتخاب کنید یا «نادیده
            گرفتن» را بزنید. خطاهای تکرار مانع ثبت کل دسته می‌شوند.
          </p>
          {docs.map((d, i) => (
            <div className="form-grid" key={i}>
              <span>{d.file.webkitRelativePath || d.file.name}</span>
              {!partId && (
                <select
                  aria-label="قطعه مقصد سند"
                  value={d.node}
                  onChange={(e) =>
                    setDocs((old) =>
                      old.map((v, j) =>
                        j === i ? { ...v, node: e.target.value } : v,
                      ),
                    )
                  }
                >
                  <option value="">نادیده گرفتن</option>
                  {folders
                    .filter((f) => f.kind === "part")
                    .map((f) => (
                      <option key={f.key} value={f.key}>
                        {f.key}
                      </option>
                    ))}
                </select>
              )}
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
                onClick={() => setDocs((old) => old.filter((_, j) => j !== i))}
              >
                حذف از فهرست
              </button>
            </div>
          ))}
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
        <button className="primary" disabled={busy} onClick={() => void save()}>
          {busy
            ? "در حال ثبت…"
            : mode === "direct"
              ? "ثبت مستقیم"
              : "ذخیره پیش‌نویس‌ها"}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
