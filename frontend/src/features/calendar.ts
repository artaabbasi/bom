import { isValidJalaaliDate, toGregorian, toJalaali } from "jalaali-js";
export type Calendar = "jalali" | "gregorian";
export const latinDigits = (text: string) => text.replace(/[۰-۹]/g,d=>String("۰۱۲۳۴۵۶۷۸۹".indexOf(d))).replace(/[٠-٩]/g,d=>String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
const pad = (n: number) => String(n).padStart(2,"0");
const key = (y:number,m:number,d:number) => `${String(y).padStart(4,"0")}-${pad(m)}-${pad(d)}`;
function gregorian(y:number,m:number,d:number) {
  const date=new Date(0); date.setUTCHours(0,0,0,0);date.setUTCFullYear(y,m-1,d);
  if(y<1||y>9999||m<1||m>12||d<1||date.getUTCFullYear()!==y||date.getUTCMonth()+1!==m||date.getUTCDate()!==d) throw new Error("روز، ماه یا سال میلادی معتبر نیست.");
  let j;
  try {j=toJalaali(y,m,d);}catch{throw new Error("تاریخ خارج از محدوده تقویم شمسی است.");}
  if(j.jy<1||!isValidJalaaliDate(j.jy,j.jm,j.jd))throw new Error("تاریخ خارج از محدوده تقویم شمسی است.");
  return key(y,m,d);
}
export function parseCalendarDate(text:string,calendar:Calendar):string {
  if(!text.trim())return "";
  const match=/^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/.exec(latinDigits(text.trim()));
  if(!match)throw new Error("تاریخ را به شکل سال/ماه/روز وارد کنید.");
  const [y,m,d]=match.slice(1).map(Number);
  if(calendar==="gregorian")return gregorian(y,m,d);
  if(y<1||!isValidJalaaliDate(y,m,d))throw new Error("روز، ماه یا سال شمسی معتبر نیست.");
  const g=toGregorian(y,m,d);return gregorian(g.gy,g.gm,g.gd);
}
export function calendarValue(iso:string,calendar:Calendar):string {
  if(!iso)return "";
  const [y,m,d]=iso.split("-").map(Number);gregorian(y,m,d);
  if(calendar==="gregorian")return key(y,m,d).replaceAll("-","/");
  const j=toJalaali(y,m,d);return key(j.jy,j.jm,j.jd).replaceAll("-","/");
}
export function dualDate(iso:string|null|undefined):string {
  if(!iso)return "ثبت نشده";
  return `شمسی: ${calendarValue(iso,"jalali")} | میلادی: ${calendarValue(iso,"gregorian")}`;
}
export function dualTimestamp(value:string):string {
  const date=new Date(value);
  if(!Number.isFinite(date.getTime()))return value;
  const parts=new Intl.DateTimeFormat("en-US-u-ca-gregory-nu-latn",{timeZone:"Asia/Tehran",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(date);
  const at=(type:string)=>parts.find(p=>p.type===type)?.value || "";
  const iso=`${at("year")}-${at("month")}-${at("day")}`;
  return `${dualDate(iso)}، ${new Intl.DateTimeFormat("fa-IR",{timeZone:"Asia/Tehran",hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(date)} (تهران)`;
}
