import test from 'node:test';
import assert from 'node:assert/strict';
import { calendarValue, parseCalendarDate, dualDate, dualTimestamp } from '../src/features/calendar';
import { displayNumber } from '../src/features/number-format';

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
