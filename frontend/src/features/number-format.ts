/** Display-only decimal rounding, half away from zero, without Number precision loss. */
export function compactDecimal(value:string|number|null|undefined):string {
  if(value==null)return "";
  const source=String(value);
  if(!/^[+-]?\d+(?:\.\d+)?$/.test(source))return source;
  return source.includes(".")?source.replace(/0+$/,"").replace(/\.$/,""):source;
}

export function displayNumber(value:string|number):string {
  const source=String(value), match=/^([+-]?)(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/i.exec(source);
  if(!match)return source;
  const digits=match[2]+(match[3]||""),point=match[2].length+Number(match[4]||0)+2;
  if(Math.abs(point)>1000)return source;
  let cents=point>0?BigInt(digits.slice(0,point).padEnd(point,"0")||"0"):0n;
  if(point>=0 && (digits[point]||"0")>="5")cents++;
  const integer=(cents/100n).toString(),fraction=(cents%100n).toString().padStart(2,"0").replace(/0+$/,"");
  return ((match[1]==="-"&&cents!==0n?"−":"")+integer.replace(/\B(?=(\d{3})+(?!\d))/g,"٬")+(fraction?"٫"+fraction:"")).replace(/\d/g,d=>"۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
}
