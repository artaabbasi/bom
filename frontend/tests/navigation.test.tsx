import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
const dom=new JSDOM('<!doctype html><html><body></body></html>',{url:'http://localhost'});
for(const key of ['window','document','HTMLElement','HTMLInputElement','HTMLSelectElement','Event','MouseEvent','File','FormData','BeforeUnloadEvent']) Object.defineProperty(globalThis,key,{value:(dom.window as any)[key],configurable:true});
Object.defineProperty(globalThis,'navigator',{value:dom.window.navigator,configurable:true});
(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
(globalThis as any).requestAnimationFrame=(fn:()=>void)=>{fn();return 0;};
window.scrollTo=()=>{};HTMLElement.prototype.scrollIntoView=()=>{};
const React=await import('react');
const {createRoot}=await import('react-dom/client');
const {act}=React;
const {default:ChangesPage}=await import('../src/features/ChangesPage');
const {default:OrdersPage}=await import('../src/features/OrdersPage');
const {default:ImportPanel}=await import('../src/features/ImportPanel');
const {requestLeave}=await import('../src/features/view-navigation');
async function mount(Component:any,props:any){const host=document.createElement('div');document.body.append(host);const root=createRoot(host);await act(async()=>{root.render(React.createElement(Component,props));});return {host,close:async()=>{await act(async()=>root.unmount());host.remove();}};}
function button(host:Element,text:string){const target=Array.from(host.querySelectorAll('button')).find(b=>b.textContent===text);assert.ok(target,'button '+text);return target;}
async function click(target:Element){await act(async()=>{target.dispatchEvent(new MouseEvent('click',{bubbles:true}));});}
async function input(target:HTMLInputElement|HTMLSelectElement,value:string){await act(async()=>{Object.getOwnPropertyDescriptor(target instanceof HTMLSelectElement?HTMLSelectElement.prototype:HTMLInputElement.prototype,'value')!.set!.call(target,value);target.dispatchEvent(new Event(target instanceof HTMLSelectElement?'change':'input',{bubbles:true}));});}
const row={id:1,entity_type:'part',entity_id:null,owner_name:'editor',status:'draft',version:1,note:'',payload:{fields:{code:'P',name:'Part',unit:'عدد',supply:'BUY',active:true,category_id:null,description:''},bom:[],documents:[]},before:null,events:[]};
test('requests open a separate detail view, retain list filter, and guard unsaved edits',async()=>{
 const screen=await mount(ChangesPage,{api:async(path:string)=>path==='/catalog'?{parts:[],categories:[]}:path==='/changes/1'?structuredClone(row):[structuredClone(row)],admin:false,username:'editor',onChanged:()=>{}});
 try{
 const filter=screen.host.querySelector('.change-filter select') as HTMLSelectElement;await input(filter,'draft');
 await click(button(screen.host,'بازکردن'));
 assert.equal((screen.host.querySelector('.changes-workspace > section') as HTMLElement).hidden,true);
 assert.ok(screen.host.querySelector('.change-detail'));
 const name=Array.from(screen.host.querySelectorAll('input')).find(i=>i.value==='Part')!;await input(name,'Unsaved');
 window.confirm=()=>false;
 assert.equal(requestLeave(),false);
 const unloading=new Event('beforeunload',{cancelable:true});assert.equal(window.dispatchEvent(unloading),false);
 await click(button(screen.host,'بازگشت به فهرست درخواست‌ها'));assert.ok(screen.host.querySelector('.change-detail'));
 window.confirm=()=>true;await click(button(screen.host,'بازگشت به فهرست درخواست‌ها'));
 assert.equal(screen.host.querySelector('.change-detail'),null);assert.equal(filter.value,'draft');
 assert.equal((screen.host.querySelector('.changes-workspace > section') as HTMLElement).hidden,false);
 }finally{await screen.close();}
});
test('orders start with list, open isolated create view, keep search and guard changed stages',async()=>{
 const screen=await mount(OrdersPage,{api:async(path:string)=>path==="/catalog"?{parts:[],categories:[]}:({items:[],total:0}),admin:true});
 try{
 await act(async()=>{await new Promise(r=>setTimeout(r,250));});
 const search=screen.host.querySelector('.orders-search input') as HTMLInputElement;await input(search,'customer filter');
 await click(button(screen.host,'سفارش جدید'));
 assert.equal((screen.host.querySelector('.orders-history') as HTMLElement).hidden,true);
 assert.equal((screen.host.querySelector('.orders-editor') as HTMLElement).hidden,false);
 const quantity=screen.host.querySelector('input[type="number"]') as HTMLInputElement;await input(quantity,'12');
 window.confirm=()=>false;await click(button(screen.host,'بازگشت به فهرست سفارش‌ها'));assert.equal((screen.host.querySelector('.orders-history') as HTMLElement).hidden,true);
 window.confirm=()=>true;await click(button(screen.host,'بازگشت به فهرست سفارش‌ها'));
 assert.equal(search.value,'customer filter');assert.equal((screen.host.querySelector('.orders-history') as HTMLElement).hidden,false);
 }finally{await screen.close();}
});
test('multi-file drop sends independently edited metadata together and forces editor draft',async()=>{
 let submitted:any;let count=0;
 const screen=await mount(ImportPanel,{api:async(path:string,method:string,body:FormData)=>{submitted=JSON.parse(String(body.get('manifest')));assert.equal(body.getAll('files').length,2);return {mode:'draft'};},admin:false,partId:7,onDone:()=>count++});
 try{
 const drop=Array.from(screen.host.querySelectorAll('div')).find(d=>d.textContent?.includes('چند فایل را اینجا رها کنید'))!;
 const event=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(event,'dataTransfer',{value:{files:[new File(['one'],'one.pdf'),new File(['two'],'two.pdf')]}});
 await act(async()=>{drop.dispatchEvent(event);});
 const fields=Array.from(screen.host.querySelectorAll('label input')) as HTMLInputElement[];assert.equal(fields.length,8);
 await input(fields[0],'First drawing');await input(fields[2],'D-01');await input(fields[3],'A');await input(fields[4],'Second specification');await input(fields[7],'B');
 assert.equal(screen.host.querySelector('select'),null);
 await click(button(screen.host,'ذخیره پیش‌نویس‌ها'));
 assert.equal(submitted.mode,'draft');assert.equal(submitted.part_id,7);
 assert.equal(submitted.documents[0].title,'First drawing');assert.equal(submitted.documents[0].drawing,'D-01');assert.equal(submitted.documents[0].revision,'A');assert.equal(submitted.documents[1].revision,'B');assert.equal(count,1);
 }finally{await screen.close();}
});


