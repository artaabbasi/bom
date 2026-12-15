import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
import DateInput from '../src/features/DateInput';
function Check(){const [day,setDay]=useState('2026-12-25');return <main style={{maxWidth:650,margin:'60px auto',fontFamily:'Tahoma'}}><h1>بررسی ورودی تاریخ</h1><form><DateInput value={day} onChange={setDay} label="موعد تولید" required/><p>روز ذخیره‌شده: <bdi>{day}</bdi></p><button>کنترل اعتبار</button></form></main>}
createRoot(document.getElementById('root')!).render(<Check/>);
