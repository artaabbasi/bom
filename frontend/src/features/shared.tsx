import React from "react";
export type Row = Record<string, any>;
export type Api = (
  path: string,
  method?: string,
  data?: any,
  blob?: boolean,
  signal?: AbortSignal,
) => Promise<any>;
export const count = (value: number) => value.toLocaleString("fa-IR");
export { displayNumber as decimal } from "./number-format";
export function Glyph({ name = "tree" }: { name?: string }) {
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
      {name === "categories" ? (
        <>
          <rect x="3" y="3" width="7" height="7" rx="2" />
          <rect x="14" y="3" width="7" height="7" rx="2" />
          <rect x="3" y="14" width="7" height="7" rx="2" />
          <rect x="14" y="14" width="7" height="7" rx="2" />
        </>
      ) : name === "tree" ? (
        <>
          <rect x="9" y="2" width="6" height="5" rx="1" />
          <path d="M12 7v5M4 17v-5h16v5" />
          <rect x="1" y="17" width="6" height="5" rx="1" />
          <rect x="17" y="17" width="6" height="5" rx="1" />
        </>
      ) : name === "folder" ? (
        <path d="M3 5h6l2 3h10v12H3z" />
      ) : name === "box" ? (
        <>
          <path d="m12 3 9 5-9 5-9-5 9-5ZM3 8v9l9 5 9-5V8M12 13v9" />
        </>
      ) : name === "chevron" ? (
        <path d="m9 5 7 7-7 7" />
      ) : name === "shield" ? (
        <>
          <path d="M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z" />
          <path d="m8 12 3 3 5-6" />
        </>
      ) : name === "clock" ? (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 6v6l4 2" />
        </>
      ) : name === "device" ? (
        <>
          <rect x="2" y="3" width="20" height="14" rx="2" />
          <path d="M12 17v4M8 21h8" />
        </>
      ) : (
        <>
          <circle cx="12" cy="8" r="4" />
          <path d="M4 22v-3a8 8 0 0 1 16 0v3" />
        </>
      )}
    </svg>
  );
}
export function FeatureError({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <div className="notice error" role="alert">
      <span>{message}</span>
      <button onClick={retry}>تلاش مجدد</button>
    </div>
  );
}
export function FeatureEmpty({ title, text }: { title: string; text: string }) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Glyph />
      </span>
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}
