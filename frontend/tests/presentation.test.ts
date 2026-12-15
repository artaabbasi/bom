import test from 'node:test';
import assert from 'node:assert/strict';
import { calendarValue, parseCalendarDate, dualDate, dualTimestamp } from '../src/features/calendar';
import { displayNumber, compactDecimal } from '../src/features/number-format';
import { changeDifferences,draftInput,requestView } from '../src/features/change-diff';

test('draft numeric inputs remove padding zeros without rounding significant digits',()=>{
  assert.equal(compactDecimal('1.000000000000000000'),'1');
  assert.equal(compactDecimal('2.500000000000000000'),'2.5');
  assert.equal(compactDecimal('0.123456789123456789'),'0.123456789123456789');
  const payload={fields:{name:'A'},bom:[{component_part_id:1,quantity:'9007199254740993.000000000000000000'}]};
  assert.equal(draftInput(payload).bom[0].quantity,'9007199254740993');
  assert.equal(payload.bom[0].quantity,'9007199254740993.000000000000000000');
});

test('review compares only modified fields, individual document metadata and BOM lines',()=>{
  const before={fields:{name:'A',active:true,category_id:null},bom:[{component_part_id:1,quantity:'1.000000000000000000',note:'same'},{component_part_id:2,quantity:'2',note:'same'}],documents:[{id:3,title:'old',kind:'PDF',drawing:'D',revision:'R1',original:'a.pdf',size:10}]};
  const after={fields:{name:'A',active:true,category_id:null},bom:[{component_part_id:2,quantity:'2.0',note:'same'},{component_part_id:1,quantity:'1',note:'same'}],documents:[{id:3,title:'new',kind:'PDF',drawing:'D',revision:'R1'}]};
  assert.deepEqual(changeDifferences(before,after),[{scope:'documents',target:'id:3',field:'title',before:'old',after:'new'}]);
  after.bom[1].quantity='1.5';after.fields.active=false;
  const changes=changeDifferences(before,after);
  assert.equal(changes.length,3);
  assert.deepEqual(changes.find(d=>d.scope==='bom'),{scope:'bom',target:1,field:'quantity',before:'1.000000000000000000',after:'1.5'});
  assert.deepEqual(changes.find(d=>d.scope==='fields'),{scope:'fields',field:'active',before:true,after:false});
});

test('added and removed relations are explicit; closed requests never expose an editor',()=>{
  const changes=changeDifferences({fields:{},bom:[{component_part_id:1,quantity:'1'}],documents:[]},{fields:{},bom:[],documents:[{upload_id:4,title:'new',kind:'PDF',drawing:'',revision:''}]});
  assert.equal(changes.length,2);
  assert.equal(changes[0].after,undefined);assert.equal(changes[1].before,undefined);
  assert.equal(requestView('draft','owner','owner').editable,true);
  assert.equal(requestView('draft','owner','reviewer').editable,false);
  for(const status of ['submitted','approved','rejected'])assert.equal(requestView(status,'owner','owner').editable,false);
  for(const status of ['approved','rejected'])assert.equal(requestView(status,'owner','reviewer').terminal,true);
});

const vectors=[['2025-03-20','1403/12/30'],['2025-03-21','1404/01/01'],['2024-03-20','1403/01/01'],['2026-12-25','1405/10/04'],['2027-01-04','1405/10/14'],['2000-02-29','1378/12/10']];
test('calendar round trips and switching preserve the exact ISO day',()=>{
  for(const [iso,jalali] of vectors){
    assert.equal(calendarValue(iso,'jalali'),jalali);
    assert.equal(parseCalendarDate(jalali,'jalali'),iso);
    for(let i=0;i<5;i++) {
      assert.equal(parseCalendarDate(calendarValue(iso,'gregorian'),'gregorian'),iso);
      assert.equal(parseCalendarDate(calendarValue(iso,'jalali'),'jalali'),iso);
    }
  }
  // Every day across the leap-year boundary, independent of the process timezone.
  for(let n=0;n<800;n++){
    const iso=new Date(Date.UTC(2023,0,1)+n*86400000).toISOString().slice(0,10);
    assert.equal(parseCalendarDate(calendarValue(iso,'jalali'),'jalali'),iso);
  }
});
test('invalid days, months and leap years are rejected',()=>{
  for(const text of ['1404/12/30','1403/07/31','1403/13/01','1403/00/01','1403/01/00','1403/01/32','9999/01/01','1403/1','abc'])assert.throws(()=>parseCalendarDate(text,'jalali'));
  for(const text of ['1900/02/29','2025/02/29','2026/04/31','2026/13/01','0000/01/01','9999/01/01'])assert.throws(()=>parseCalendarDate(text,'gregorian'));
  assert.equal(parseCalendarDate('۱۴۰۳/۱۲/۳۰','jalali'),'2025-03-20');
  assert.equal(parseCalendarDate('١٤٠٣/١٢/٣٠','jalali'),'2025-03-20');
  assert.equal(parseCalendarDate('','jalali'),'');
});
test('dates explicitly show both calendars; timestamps use the Tehran civil day',()=>{
  assert.equal(dualDate('2026-12-25'),'شمسی: 1405/10/04 | میلادی: 2026/12/25');
  assert.match(dualTimestamp('2026-12-24T21:00:00Z'),/1405\/10\/04.*2026\/12\/25/);
});
test('display rounds once to two decimals without losing large integer digits',()=>{
  for(const [input,expected] of [['1.234','۱٫۲۳'],['1.235','۱٫۲۴'],['-1.235','−۱٫۲۴'],['3.49999999999999978','۳٫۵'],['29.79999999999999898','۲۹٫۸'],['10','۱۰'],['1.005','۱٫۰۱'],['9.999','۱۰'],['0.004','۰'],['5e-3','۰٫۰۱'],['1e-18','۰'],['123456789012345678901.235','۱۲۳٬۴۵۶٬۷۸۹٬۰۱۲٬۳۴۵٬۶۷۸٬۹۰۱٫۲۴']])assert.equal(displayNumber(input),expected);
});
