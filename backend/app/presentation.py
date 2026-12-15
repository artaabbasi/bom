"""Display formatting only; never feed rounded values back into BOM calculations."""
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from jalaali import Jalaali

def jalali_day(day: date) -> str:
    try:
        value=Jalaali.to_jalaali(day.year,day.month,day.day)
        if value['jy']<1 or not Jalaali.is_valid_jalaali_date(value['jy'],value['jm'],value['jd']):raise ValueError()
        return f"{value['jy']:04d}/{value['jm']:02d}/{value['jd']:02d}"
    except Exception as error:
        raise ValueError('تاریخ خارج از محدوده پشتیبانی تقویم شمسی است') from error

def validate_day(day: date | None):
    if day is not None:jalali_day(day)
    return day

def dual_day(day: date | str | None) -> str:
    if not day:return 'ثبت نشده'
    if isinstance(day,str):day=date.fromisoformat(day)
    return f'شمسی: {jalali_day(day)} | میلادی: {day:%Y/%m/%d}'

def dual_date_format(day: date) -> str:
    # Keep a true Excel date while displaying its two calendar labels on two lines.
    return f'"شمسی: {jalali_day(day)}"\n"میلادی: "yyyy/mm/dd'

def display_number(value):
    if isinstance(value,bool) or not isinstance(value,(Decimal,float,int)):return value
    number=Decimal(str(value))
    with localcontext() as context:
        context.prec=max(100,number.adjusted()+10)
        rounded=number.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    return int(rounded) if rounded==rounded.to_integral_value() else float(rounded)

def dual_stamp(value:datetime|str) -> str:
    if isinstance(value,str):value=datetime.fromisoformat(value.replace('Z','+00:00'))
    value=value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return f'{dual_day(value.date())}، {value:%H:%M:%S} (UTC)'
