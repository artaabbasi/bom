import {useEffect, useRef} from 'react';
const eventName='bom:before-navigate';
export function requestLeave():boolean {
 return window.dispatchEvent(new Event(eventName,{cancelable:true}));
}
export function useUnsavedChanges(dirty:boolean){
 const latest=useRef(dirty);latest.current=dirty;
 useEffect(()=>{
  const leave=(event:Event)=>{if(latest.current&&!window.confirm('تغییرات ذخیره‌نشده دارید. بدون ذخیره خارج می‌شوید؟'))event.preventDefault();};
  const unload=(event:BeforeUnloadEvent)=>{if(latest.current){event.preventDefault();event.returnValue='';}};
  window.addEventListener(eventName,leave);window.addEventListener('beforeunload',unload);
  return ()=>{window.removeEventListener(eventName,leave);window.removeEventListener('beforeunload',unload);};
 },[]);
}
export function viewTop(){window.scrollTo({top:0,behavior:'instant'});}
