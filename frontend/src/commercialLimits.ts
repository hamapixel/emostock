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
// Catalogue suggestion. Match server Decimal HALF_UP and the 14-digit FCFA limit.
export function calculatedPackPurchasePrice(base:string|null|undefined,factor:string):string{
 const q=scaled(factor);
 if(q===null||q<=0n||base==null||!/^\d{1,14}(?:[.,]0+)?$/.test(base))return '';
 const value=(q*BigInt(base.split(/[.,]/)[0])+SCALE/2n)/SCALE;
 return value<100000000000000n?String(value):'';
}
type PurchaseProduct={purchase_price?:string|null;packagings:{id:number;factor:string;purchase_price?:string|null;suggested_purchase_price?:string|null}[]};
export function purchasePriceFor(product:PurchaseProduct|null,pack:string):string{
 if(!product)return '';
 if(!pack)return product.purchase_price??'';
 const p=product.packagings.find(x=>String(x.id)===pack);
 if(!p)return '';
 // An explicitly stored zero is valid, unlike a missing price.
 if(p.purchase_price!=null&&p.purchase_price!=='')return p.purchase_price;
 return p.suggested_purchase_price===undefined?calculatedPackPurchasePrice(product.purchase_price,p.factor):p.suggested_purchase_price??'';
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

// A receipt can omit/zero a line, but cannot silently ignore malformed or excess quantities.
export function receiptQuantityIssue(value:string,remaining:string):string{
 if(value.trim()==='')return '';
 const q=scaled(value),limit=scaled(remaining);
 if(q===null||limit===null)return 'Saisissez une quantité positive valide (6 décimales maximum).';
 if(q>limit)return 'Quantité supérieure au reliquat disponible : '+remaining.replace('.',',')+'.';
 return '';
}
export function incrementScannedQuantity(value:string):string|null{
 const q=scaled(value||'0');
 if(q===null||q+SCALE>=1000000000000n*SCALE)return null;
 const n=q+SCALE,whole=n/SCALE,dec=String(n%SCALE).padStart(6,'0').replace(/0+$/,'');
 return String(whole)+(dec?'.'+dec:'');
}

// A warning, not a prohibition: a shop may deliberately discount below cost.
export function priceBelowCost(sale:string|null|undefined,cost:string|null|undefined):boolean{
 return !!sale&&!!cost&&/^\d{1,14}$/.test(sale)&&/^\d{1,14}$/.test(cost)&&BigInt(sale)<BigInt(cost);
}
