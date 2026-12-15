import React, { useEffect, useId, useRef, useState } from "react";
import { Calendar, calendarValue, parseCalendarDate } from "./calendar";
import "./date-input.css";

export default function DateInput({value,onChange,label,required=false,disabled=false,onValidityChange}:{value:string;onChange:(value:string)=>void;label:string;required?:boolean;disabled?:boolean;onValidityChange?:(valid:boolean)=>void}) {
  const [calendar,setCalendar]=useState<Calendar>("jalali");
  const [draft,setDraft]=useState(()=>calendarValue(value,"jalali"));
  const [error,setError]=useState("");
  const input=useRef<HTMLInputElement>(null), id=useId();
  useEffect(()=>{
    // Keep an in-progress valid day (e.g. /1 before /14) editable without padding.
    try {if(parseCalendarDate(draft,calendar)===value)return;}catch{}
    setDraft(calendarValue(value,calendar));setError("");input.current?.setCustomValidity("");onValidityChange?.(true);
  },[value,calendar]);
  function edit(text:string) {
    setDraft(text);
    try {const iso=parseCalendarDate(text,calendar);setError("");input.current?.setCustomValidity("");onValidityChange?.(true);onChange(iso);}
    catch(e){const message=(e as Error).message;setError(message);input.current?.setCustomValidity(message);onValidityChange?.(false);}
  }
  function switchCalendar(next:Calendar) {
    try {parseCalendarDate(draft,calendar);setCalendar(next);}
    catch {input.current?.reportValidity();}
  }
  return <div className="dual-date-input">
    <div className="dual-date-heading"><label htmlFor={id}>{label}{required&&<span aria-hidden="true"> *</span>}</label></div><div className="date-entry-row"><div className="calendar-switch" role="group" aria-label={`تقویم ${label}`}><button type="button" disabled={disabled} aria-pressed={calendar==="jalali"} onClick={()=>switchCalendar("jalali")}>شمسی</button><button type="button" disabled={disabled} aria-pressed={calendar==="gregorian"} onClick={()=>switchCalendar("gregorian")}>میلادی</button></div>
    <input ref={input} id={id} type="text" inputMode="numeric" dir="ltr" value={draft} required={required} disabled={disabled} placeholder={calendar==="jalali"?"1405/10/04":"2026/12/25"} aria-invalid={Boolean(error)} aria-describedby={`${id}-help`} onChange={e=>edit(e.target.value)} /></div>
    <small id={`${id}-help`} className={error?"date-input-error":"date-equivalents"}>{error || (value ? <><span>شمسی: <bdi>{calendarValue(value,"jalali")}</bdi></span><span>میلادی: <bdi>{calendarValue(value,"gregorian")}</bdi></span></> : <span>سال / ماه / روز</span>)}</small>
  </div>;
}
