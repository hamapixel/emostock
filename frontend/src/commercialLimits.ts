// Shared commercial limits. The server still validates every transaction.
const money=(value:number)=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0}).format(value)+' F';
export function paymentIssue(value:string|number,maximum:string|number,kind:'invoice'|'debt',allowZero=false):string{
 const amount=Number(value),limit=Number(maximum),label=kind==='debt'?'le reste à payer':'le total de la facture';
 if(!Number.isSafeInteger(limit)||limit<0)return 'Vérifiez le montant total.';
 if(Number.isFinite(amount)&&amount>limit)return 'Montant trop élevé : le versement dépasse '+label+'. Maximum autorisé : '+money(limit)+'.';
 if(!/^\d+$/.test(String(value))||!Number.isSafeInteger(amount)||amount<(allowZero?0:1))return allowZero?'Saisissez un montant entier en FCFA.':'Saisissez un montant entier positif en FCFA.';
 return '';
}

type StockProduct={id:number;name:string;stock:string;unit:string;packagings:{id:number;factor:string}[]};
type StockLine={product:StockProduct;quantity:string;pack:string};
export type StockExcess={name:string;unit:string;requested:string;available:string};
const SCALE=1000000n;
function scaled(raw:string):bigint|null{
 const normalized=raw.replace(',','.');
 if(!/^\d{1,12}(?:\.\d{1,6})?$/.test(normalized))return null;
 const [whole,fraction='']=normalized.split('.');
 return BigInt(whole)*SCALE+BigInt(fraction.padEnd(6,'0'));
}
// Match server Decimal HALF_UP for initial purchase estimates.
export function roundFcfaLine(quantity:string,price:string):number{
 const q=scaled(quantity||'0');
 if(q===null||!/^\d{1,14}$/.test(price||'0'))return NaN;
 return Number((q*BigInt(price||'0')+SCALE/2n)/SCALE);
}
function display(n:bigint){
 const whole=n/(SCALE*SCALE),fraction=String(n%(SCALE*SCALE)).padStart(12,'0').replace(/0+$/,'');
 return new Intl.NumberFormat('fr-FR').format(whole)+(fraction?','+fraction:'');
}
// Compare base quantities exactly, including split rows and fractional packaging.
export function stockExcesses(lines:StockLine[]):Record<number,StockExcess>{
 const grouped=new Map<number,{product:StockProduct;used:bigint;limit:bigint}>();
 for(const line of lines){
   const qty=scaled(line.quantity),factor=scaled(line.pack?line.product.packagings.find(p=>String(p.id)===line.pack)?.factor||'':'1'),stock=scaled(line.product.stock);
   if(qty===null||factor===null||stock===null)continue;
   const existing=grouped.get(line.product.id),limit=stock*SCALE;
   grouped.set(line.product.id,{product:line.product,used:(existing?.used||0n)+qty*factor,limit:existing&&existing.limit<limit?existing.limit:limit});
 }
 const result:Record<number,StockExcess>={};
 for(const [id,{product,used,limit}] of grouped)if(used>limit)result[id]={name:product.name,unit:product.unit,requested:display(used),available:display(limit)};
 return result;
}
export function stockIssue(excess:StockExcess){
 return 'Stock insuffisant : '+excess.name+'. Demandé : '+excess.requested+' '+excess.unit+' · Disponible : '+excess.available+' '+excess.unit+'.';
}
