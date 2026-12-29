import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {transform,build} from 'esbuild';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
async function component(relative,run){
 const dir=await mkdtemp(fileURLToPath(new URL('../.ui-test-',import.meta.url)));
 try{
  const input=(await readFile(new URL('../src/'+relative,import.meta.url),'utf8')).replace(/^import\s+['"].+?\.css['"];\s*$/gm,'');
  const {code}=await transform(input,{loader:'tsx',jsx:'automatic',format:'esm'});
  const file=join(dir,'component.mjs');await writeFile(file,code);
  await run(await import(pathToFileURL(file).href));
 }finally{await rm(dir,{recursive:true,force:true})}
}
const items=[{id:1,name:'Ampoule longue 100 W',category:'Éclairage',stock:'Qté dispo : 1 500 PCS',price:'600 F',unit:'PCS',available:true,blocked:false},{id:2,name:'Produit épuisé',category:'Général',stock:'Qté dispo : 0 PCS',price:'500 F',unit:'PCS',available:false,blocked:true}];
test('list and card views preserve price, units, stock and disabled products',async()=>component('components/ProductPickerResults.tsx',m=>{
 for(const view of ['list','cards']){
   const html=renderToStaticMarkup(createElement(m.default,{items,view,selected:0,onHover:()=>{},onSelect:()=>{}}));
   assert.match(html,new RegExp('product-picker-'+view));assert.match(html,/Ampoule longue 100 W/);assert.match(html,/1 500 PCS/);assert.match(html,/600 F/);assert.match(html,/\/PCS/);assert.match(html,/id="pos-result-2"[^>]*disabled/);
 }
}));
test('view switch reports current preference accessibly',async()=>component('components/ProductPickerResults.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.ProductViewSwitch,{view:'cards',onChange:()=>{}}));assert.match(html,/aria-pressed="false"[^>]*title="Affichage en liste"/);assert.match(html,/aria-pressed="true"[^>]*title="Affichage en cartes"/);
}));
test('seller navigation respects assigned permissions and does not show administrative screens',async()=>component('components/SellerNavigation.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.default,{user:{username:'vendeur',name:'Test',role:'Vendeur',is_owner:false,permissions:['sales.create','cash.manage_own']},page:'pos',onNavigate:()=>{}}));
 assert.match(html,/Point de vente/);assert.match(html,/Ma caisse/);assert.match(html,/aria-current="page"/);assert.doesNotMatch(html,/Mes ventes|Proformas|Paramètres|Employés|Achats|Rapports/);
}));
test('document tables retain native table semantics inside a keyboard-accessible scroll region',async()=>component('DocumentPreview.tsx',m=>{
 const value='14\u202f000\u202f000';
 const html=renderToStaticMarkup(createElement(m.DocumentTable,{className:'document-line-table document-commercial-table'},createElement('thead',null,createElement('tr',null,createElement('th',null,'Montant (F)'))),createElement('tbody',null,createElement('tr',null,createElement('td',{className:'doc-line-number'},value)))));
 assert.match(html,/role="region" aria-label="Tableau du document" tabindex="0"/);
 assert.match(html,/<table class="document-line-table document-commercial-table">/);
 assert.match(html,/<th>Montant \(F\)<\/th>/);
 assert.ok(html.includes(value));
}));
test('password fields are masked by default and expose an accessible independent toggle',async()=>component('components/PasswordField.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.default,{label:'Nouveau mot de passe',value:'test-only',autoComplete:'new-password',onChange:()=>{}}));
 assert.match(html,/type="password"/);
 assert.match(html,/autocomplete="new-password"/i);
 assert.match(html,/aria-label="Afficher nouveau mot de passe" aria-pressed="false"/);
 assert.match(html,/<button type="button"/);
}));
test('debtor navigation is visible only with client access',async()=>component('components/SellerNavigation.tsx',m=>{
 for(const permissions of [[],['clients.view']]){
   const html=renderToStaticMarkup(createElement(m.default,{user:{username:'seller',is_owner:false,permissions},page:'debtors',onNavigate:()=>{}}));
   assert.equal(html.includes('Débiteurs'),permissions.includes('clients.view'));
 }
}));
test('shared sidebar account offers direct active profile link and logout',async()=>component('components/SidebarAccount.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.default,{profileActive:true,onProfile:()=>{},onLogout:()=>{},logoutBusy:false}));
 assert.match(html,/title="Mon profil" aria-current="page"/);
 assert.match(html,/title="Déconnexion"/);
}));
test('installation panel explains browser fallback instead of promising unsupported installation',async()=>component('components/PwaStatus.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.InstallAppPanel));
 assert.match(html,/Installer EMOSTOCK/);
 assert.match(html,/Comment installer/);
 assert.match(html,/Connexion sécurisée nécessaire/);
 assert.match(html,/Les opérations commerciales exigent une connexion au serveur/);
}));
test('login has a compact short-viewport layout without locking page height',async()=>{
 const css=await readFile(new URL('../src/styles/login.css',import.meta.url),'utf8');
 assert.match(css,/max-height:\s*820px/);
 assert.match(css,/\.login-brand\s*\{\s*flex-direction:\s*row/);
 assert.match(css,/min-height:\s*100dvh/);
 assert.doesNotMatch(css,/(?:^|[;{])\s*height\s*:\s*100dvh/);
 assert.match(css,/max-height:\s*520px[\s\S]*?justify-content:\s*flex-start/);
});
test('login autofill matches the field surface and text in both themes without disabling credential managers',async()=>{
 const css=await readFile(new URL('../src/styles/login.css',import.meta.url),'utf8');
 assert.match(css,/\.login-screen\s*\{[^}]*--login-field-surface:\s*var\(--bg\)/);
 assert.match(css,/\.login-form \.input-wrap\s*\{[^}]*background:\s*var\(--login-field-surface\)/);
 assert.match(css,/\.login-form \.input-wrap:focus-within\s*\{[^}]*--login-field-surface:\s*var\(--panel\)[^}]*border-color:\s*var\(--accent\)/);
 const autofill=css.match(/\.login-form \.input-wrap input:is\(:autofill,\s*:-webkit-autofill\)\s*\{([^}]*)\}/)?.[1];
 assert.ok(autofill);
 assert.match(autofill,/-webkit-box-shadow:\s*0 0 0 1000px var\(--login-field-surface\) inset/);
 assert.match(autofill,/(?:^|\n)\s*box-shadow:\s*0 0 0 1000px var\(--login-field-surface\) inset/);
 assert.match(autofill,/-webkit-text-fill-color:\s*var\(--text\)/);
 assert.match(autofill,/caret-color:\s*var\(--text\)/);
 const app=await readFile(new URL('../src/App.tsx',import.meta.url),'utf8');
 assert.match(app,/autoComplete="username"/);
 assert.match(app,/autoComplete="current-password"/);
 assert.match(app,/autoComplete="new-password"/);
 assert.match(app,/autoComplete="one-time-code"/);
});
test('login photo is optional and decorative',async()=>component('components/LoginBackground.tsx',async m=>{
 assert.equal(renderToStaticMarkup(createElement(m.default,{url:null})),'');
 const html=renderToStaticMarkup(createElement(m.default,{url:'/api/login-background/?v=example'}));
 assert.match(html,/class="login-backdrop" aria-hidden="true"/);
 assert.match(html,/src="\/api\/login-background\/\?v=example" alt=""/);
 const css=await readFile(new URL('../src/styles/login.css',import.meta.url),'utf8');
 assert.match(css,/\.login-backdrop img\s*\{[^}]*width:\s*100%;[^}]*height:\s*100%;[^}]*object-fit:\s*cover/);
}));

test('invoice AND debt limits reject excess, invalid or fractional FCFA',async()=>component('commercialLimits.ts',m=>{
 assert.match(m.paymentIssue('11000','10000','invoice',true),/Maximum autorisé/);
 assert.match(m.paymentIssue('5001','5000','debt'),/reste à payer/);
 assert.equal(m.paymentIssue('5000','5000','debt'),'');
 assert.equal(m.paymentIssue('0','5000','invoice',true),'');
 for(const value of ['0','-1','1.5','1e3','', 'abc'])assert.notEqual(m.paymentIssue(value,'5000','debt'),'');
 assert.equal(m.roundFcfaLine('0,29','50'),15);
}));
test('available stock is aggregated across unit and packaging rows with exact decimals',async()=>component('commercialLimits.ts',m=>{
 const product={id:1,name:'Ampoule',stock:'100',unit:'PCS',packagings:[{id:2,factor:'12'}]};
 const row=(quantity,pack='')=>({product,quantity,pack});
 assert.deepEqual(m.stockExcesses([row('8','2'),row('4')]),{});
 const shortage=m.stockExcesses([row('8','2'),row('5')])[1];
 assert.equal(shortage.requested,'101');assert.equal(shortage.available,'100');
 assert.match(m.stockIssue(shortage),/Demandé : 101 PCS.*Disponible : 100 PCS/);
 const decimal={id:2,name:'Câble',stock:'0.3',unit:'M',packagings:[]};
 assert.deepEqual(m.stockExcesses([{product:decimal,quantity:'0.1',pack:''},{product:decimal,quantity:'0.2',pack:''}]),{});
 assert.ok(m.stockExcesses([{product:decimal,quantity:'0.300001',pack:''}])[2]);
}));
test('commercial validation alert is accessible and not shown for valid inputs',async()=>component('components/CommercialLimitAlert.tsx',m=>{
 assert.equal(renderToStaticMarkup(createElement(m.default,{message:''})),'');
 assert.match(renderToStaticMarkup(createElement(m.default,{message:'Montant trop élevé. Maximum : 5000 F.'})),/role="alert"[^>]*>.*Montant trop élevé/);
}));
test('package purchase prices prioritize explicit amounts, round exact FCFA conversions, preserve zero and never guess missing costs',async()=>component('commercialLimits.ts',m=>{
 const product={purchase_price:'300',packagings:[
  {id:1,factor:'120',purchase_price:'33000',suggested_purchase_price:'33000'},
  {id:2,factor:'12',purchase_price:null,suggested_purchase_price:'3600'},
  {id:3,factor:'10',purchase_price:'0',suggested_purchase_price:'0'},
  {id:4,factor:'2'}
 ]};
 assert.equal(m.purchasePriceFor(product,''),'300');
 assert.equal(m.purchasePriceFor(product,'1'),'33000');
 assert.equal(m.purchasePriceFor(product,'2'),'3600');
 assert.equal(m.purchasePriceFor(product,'3'),'0');
 assert.equal(m.purchasePriceFor(product,'4'),'600');
 assert.equal(m.purchasePriceFor(product,'999'),'');
 assert.equal(m.purchasePriceFor({purchase_price:null,packagings:[{id:1,factor:'100',purchase_price:'30000'}]},'1'),'30000');
 assert.equal(m.calculatedPackPurchasePrice('300','120'),'36000');
 assert.equal(m.calculatedPackPurchasePrice('50','0,29'),'15');
 assert.equal(m.calculatedPackPurchasePrice('0','12'),'0');
 assert.equal(m.calculatedPackPurchasePrice(null,'12'),'');
 assert.equal(m.calculatedPackPurchasePrice('99999999999999','2'),'');
 assert.equal(m.calculatedPackPurchasePrice('300','0'),'');
 assert.equal(m.calculatedPackPurchasePrice('300','-2'),'');
}));

test('receipt limits use exact decimal comparison and scanners increment one packaging',async()=>component('commercialLimits.ts',m=>{
 assert.equal(m.receiptQuantityIssue('','40'),'');
 assert.equal(m.receiptQuantityIssue('0','40'),'');
 assert.equal(m.receiptQuantityIssue('40','40'),'');
 assert.match(m.receiptQuantityIssue('40.000001','40'),/supérieure/);
 assert.equal(m.receiptQuantityIssue('0,3','0.3'),'');
 for(const invalid of ['-1','1e2','abc','0.0000001'])assert.notEqual(m.receiptQuantityIssue(invalid,'40'),'');
 assert.equal(m.incrementScannedQuantity(''),'1');
 assert.equal(m.incrementScannedQuantity('0,25'),'1.25');
 assert.equal(m.incrementScannedQuantity('999999999999'),null);
 assert.equal(m.priceBelowCost('35000','36000'),true);
 assert.equal(m.priceBelowCost('35000','32000'),false);
 assert.equal(m.priceBelowCost('35000',null),false);
}));

async function bundledComponent(relative,run){
 const dir=await mkdtemp(fileURLToPath(new URL('../.ui-test-',import.meta.url)));
 try{
  const file=join(dir,'bundle.mjs');
  await build({entryPoints:[fileURLToPath(new URL('../src/'+relative,import.meta.url))],outfile:file,bundle:true,format:'esm',platform:'node',jsx:'automatic',external:['react','react-dom','react/jsx-runtime','sweetalert2','lucide-react'],loader:{'.css':'empty'}});
  await run(await import(pathToFileURL(file).href));
 }finally{await rm(dir,{recursive:true,force:true})}
}
test('mass catalogue offers Excel and purchase prices only with assigned permissions',async()=>bundledComponent('components/CatalogMaintenance.tsx',m=>{
 const base={username:'employee',name:'Test',role:'Employé',is_owner:false};
 const props={categories:[],onBack:()=>{},onSaved:()=>{}};
 const employee=renderToStaticMarkup(createElement(m.default,{...props,user:{...base,permissions:['products.edit','products.view']}}));
 assert.match(employee,/Ajout groupé/);assert.match(employee,/Vérifier le lot/);
 assert.doesNotMatch(employee,/Maintenance Excel|Prix d’achat commun|Prix de vente commun/);
 const owner=renderToStaticMarkup(createElement(m.default,{...props,user:{...base,is_owner:true,permissions:[]}}));
 assert.match(owner,/Maintenance Excel/);assert.match(owner,/Prix d’achat commun/);assert.match(owner,/Prix de vente commun/);
}));
test('quick packaging creation respects price permissions and identifies the product',async()=>bundledComponent('components/QuickPackaging.tsx',m=>{
 const props={product:{id:1,name:'Ampoule',unit:'PCS'},onClose:()=>{},onSaved:()=>{}};
 const html=renderToStaticMarkup(createElement(m.default,{...props,user:{is_owner:false,permissions:['products.view','products.edit']}}));
 assert.match(html,/Nouveau conditionnement/);assert.match(html,/Ampoule/);assert.match(html,/Coefficient/);
 assert.doesNotMatch(html,/Prix d’achat|Prix de vente/);
 assert.match(renderToStaticMarkup(createElement(m.default,{...props,user:{is_owner:true,permissions:[]}})),/Prix d’achat/);
}));

test('bulk product entry places the full-width add action after all rows and before validation',async()=>bundledComponent('Catalog.tsx',async m=>{
 const opts={categories:[{id:1,name:'Général',active:true}],units:[{id:1,code:'PCS',name:'Pièce',allows_decimal:false,active:true}]};
 const rights={create:true,edit:true,archive:true,import:true,purchaseView:true,purchaseEdit:true,saleEdit:true};
 const props={opts,rights,onBack:()=>{},onSaved:()=>{}};
 for(const excel of [false,true]){
  const html=renderToStaticMarkup(createElement(m.BulkEditor,{...props,excel}));
  assert.equal((html.match(/Ajouter une ligne/g)||[]).length,1);
  const add=html.indexOf('class="secondary bulk-add-line"');
  assert.ok(add>0);
  assert.ok(add<html.indexOf('Vérifier les lignes'));
  assert.ok(add<html.indexOf('Valider le lot'));
  assert.match(html,/class="secondary bulk-add-line" type="button"/);
  if(excel)assert.ok(add>html.indexOf('Aucune ligne importée'));
  else{
   assert.equal((html.match(/class="bulk-row"/g)||[]).length,2);
   assert.ok(add>html.lastIndexOf('class="bulk-row"'));
   assert.ok(add>html.lastIndexOf('</article>'));
  }
 }
 const css=await readFile(new URL('../src/styles/catalog.css',import.meta.url),'utf8');
 assert.match(css,/\.bulk-add-line\s*\{[^}]*width:\s*100%[^}]*min-height:\s*44px/);
}));

const draftFixture={warehouse:'1',customer:{id:7,name:'Aly',active:true,reference:'CLI-7',phone:'',address:''},cart:[{key:'line-1',product:{id:10,name:'Ampoule',reference:'AMP',category:'Éclairage',unit:'PCS',price:'600',barcode:'',stock:'100',packagings:[{id:3,name:'Carton',factor:'10',price:'5000',barcode:''}]},pack:'3',quantity:'2',price:'4800'}],mode:'custom',method:'mobile',custom:'2000',discount:'100',note:'Livraison demain',tender:'',requestKey:'same-request-id'};
const activeDraft=(key,snapshot,choice,flags={})=>({key,dirty:()=>flags.dirty??true,busy:()=>flags.busy??false,snapshot:()=>snapshot,choose:typeof choice==='function'?choice:async()=>choice,leaving:()=>{}});

test('keeping a sale restores the complete form and idempotency key after navigation, independently of proforma',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();
 const unmount=session.register(activeDraft('sale',draftFixture,'keep'));
 assert.equal(await session.leave(()=>{}),true);
 unmount();
 assert.deepEqual(session.read('sale'),draftFixture);
 assert.equal(session.has('quote:new'),false);
 const quote={...draftFixture,note:'Devis uniquement',requestKey:'quote-id'};
 const unmountQuote=session.register(activeDraft('quote:new',quote,'keep'));
 await session.leave(()=>{});unmountQuote();
 assert.deepEqual(session.read('sale'),draftFixture);
 assert.deepEqual(session.read('quote:new'),quote);
 assert.equal(session.has('quote:42'),false);
}));

test('discard erases only that draft; staying cancels navigation and clean screens never prompt',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();let navigations=0,prompts=0;
 const navigate=()=>navigations++;
 for(const key of ['sale','quote:new']){const off=session.register(activeDraft(key,draftFixture,'keep'));await session.leave(navigate);off()}
 let off=session.register(activeDraft('sale',draftFixture,'stay'));assert.equal(await session.leave(navigate),false);off();
 assert.equal(navigations,2);assert.equal(session.has('sale'),true);
 off=session.register(activeDraft('sale',draftFixture,'discard'));assert.equal(await session.leave(navigate),true);off();
 assert.equal(session.has('sale'),false);assert.equal(session.has('quote:new'),true);
 off=session.register(activeDraft('sale',draftFixture,async()=>{prompts++;return 'stay'},{dirty:false}));
 assert.equal(await session.leave(navigate),true);assert.equal(prompts,0);off();
}));

test('busy validation and concurrent navigation cannot lose or duplicate a draft',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();let count=0;
 let off=session.register(activeDraft('sale',draftFixture,'keep',{busy:true}));
 assert.equal(await session.leave(()=>count++),false);off();
 let resolve;
 off=session.register(activeDraft('sale',draftFixture,()=>new Promise(r=>{resolve=r})));
 const pending=session.leave(()=>count++);
 assert.equal(await session.leave(()=>count++),false);
 resolve('keep');assert.equal(await pending,true);off();
 assert.equal(count,1);assert.equal(session.has('sale'),true);
 // The POS removes the draft only after the backend confirms a successful write.
 session.remove('sale');assert.equal(session.hasWork,false);
}));

test('logout alerts about retained drafts, clears them on success and leaves them intact on cancel or failure',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();const off=session.register(activeDraft('sale',draftFixture,'keep'));await session.leave(()=>{});off();
 let signedOut=0;
 assert.equal(await session.end(async hasWork=>{assert.equal(hasWork,true);return false},async()=>{signedOut++}),false);assert.equal(session.hasWork,true);
 await assert.rejects(session.end(async()=>true,async()=>{throw Error('network')}));assert.equal(session.hasWork,true);
 assert.equal(await session.end(async()=>true,async()=>{signedOut++}),true);
 assert.equal(signedOut,1);assert.equal(session.hasWork,false);assert.equal(new m.PosDraftSession().has('sale'),false);
}));

test('logout always confirms even when there are no commercial drafts',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();
 let confirmations=0,signedOut=0;
 assert.equal(await session.end(async hasWork=>{assert.equal(hasWork,false);confirmations++;return false},async()=>{signedOut++}),false);
 assert.equal(signedOut,0);
 assert.equal(await session.end(async hasWork=>{assert.equal(hasWork,false);confirmations++;return true},async()=>{signedOut++}),true);
 assert.equal(confirmations,2);assert.equal(signedOut,1);
}));
test('logout prevents duplicate prompts and protects a busy commercial operation',async()=>component('posDrafts.ts',async m=>{
 const session=new m.PosDraftSession();
 let resolve,signedOut=0,prompts=0;
 const flags={dirty:false,busy:false};
 const off=session.register(activeDraft('sale',draftFixture,'keep',flags));
 const pending=session.end(hasWork=>{assert.equal(hasWork,false);prompts++;return new Promise(r=>{resolve=r})},async()=>{signedOut++});
 assert.equal(await session.end(async()=>{prompts++;return true},async()=>{signedOut++}),false);
 flags.busy=true;
 resolve(true);
 assert.equal(await pending,false);
 assert.equal(await session.end(async()=>{prompts++;return true},async()=>{signedOut++}),false);
 assert.equal(prompts,1);assert.equal(signedOut,0);off();
 assert.equal(await session.end(async()=>true,async()=>{signedOut++}),true);
 assert.equal(signedOut,1);
}));
test('shared logout confirmation has explicit safe choices and draft-aware text',async()=>{
 const source=await readFile(new URL('../src/App.tsx',import.meta.url),'utf8');
 assert.match(source,/drafts\.end\(async hasWork=>/);
 assert.match(source,/text:hasWork\?'Les brouillons non validés seront effacés/);
 assert.match(source,/confirmButtonText:'Se déconnecter'/);
 assert.match(source,/cancelButtonText:'Rester connecté'/);
 assert.match(source,/showCancelButton:true/);
 assert.match(source,/focusCancel:true/);
});
test('resumed stock refresh preserves manual prices and quantities, identifies missing products and packaging',async()=>component('posDrafts.ts',m=>{
 const [line]=draftFixture.cart;
 const [updated]=m.refreshDraftLines([line],[{...line.product,stock:'12',price:'900',packagings:[]}]);
 assert.equal(updated.quantity,'2');assert.equal(updated.price,'4800');assert.equal(updated.pack,'3');
 assert.equal(updated.product.stock,'12');assert.equal(updated.product.packagings[0].archived,true);
 assert.equal(m.refreshDraftLines([line],[])[0].product.active,false);
}));

test('POS really renders the restored cart, customer, prices, discount and payment fields, or a clean empty form after discard',async()=>bundledComponent('Sales.tsx',m=>{
 const original=globalThis.matchMedia;
 globalThis.matchMedia=()=>({matches:false});
 try{
  const options={warehouses:[{id:1,name:'Dépôt principal'}],categories:[],units:[],today:'2026-12-28',methods:{cash:'Espèces',mobile:'Mobile Money'},sellers:[],cash:{id:1,reference:'CAI-1',overdue:false}};
  const props={options,user:{name:'Vendeur',is_owner:true,permissions:[]},onCash:()=>{},onExit:()=>{},refresh:()=>{},themeControl:null};
  const sale=renderToStaticMarkup(createElement(m.POS,{...props,drafts:{read:key=>key==='sale'?draftFixture:undefined}}));
  assert.match(sale,/Aly/);assert.match(sale,/Ampoule/);assert.match(sale,/Carton/);assert.match(sale,/value="4800"/);assert.match(sale,/value="2"/);assert.match(sale,/value="100"/);assert.match(sale,/value="2000"/);assert.match(sale,/value="mobile" selected/);assert.match(sale,/Livraison demain/);
  assert.match(sale,/Vérification des produits du brouillon/);assert.match(sale,/class="primary pos-validate" disabled/);
  const empty=renderToStaticMarkup(createElement(m.POS,{...props,drafts:{read:()=>undefined}}));
  assert.match(empty,/Panier vide/);assert.doesNotMatch(empty,/Livraison demain|Ampoule/);
  const quote=renderToStaticMarkup(createElement(m.POS,{...props,onQuoted:()=>{},drafts:{read:key=>key==='quote:new'?{...draftFixture,note:'Devis distinct'}:undefined}}));
  assert.match(quote,/Nouvelle proforma/);assert.match(quote,/Devis distinct/);assert.doesNotMatch(quote,/Montant versé/);
 }finally{if(original)globalThis.matchMedia=original;else delete globalThis.matchMedia}
}));

test('API binds authenticated requests to their tab session and blocks an old tab after account change',async()=>component('api.ts',async m=>{
 const original={fetch:globalThis.fetch,window:globalThis.window,document:globalThis.document};
 const calls=[],events=[];
 const responses=[
  new Response(JSON.stringify({user:{username:'seller'}}),{headers:{'X-Emostock-Session':'seller-session'}}),
  new Response(JSON.stringify({ok:true})),
  new Response(JSON.stringify({ok:true}),{headers:{'X-Emostock-Session':'rotated-session'}}),
  new Response(JSON.stringify({code:'session_changed',detail:'Session modifiée'}),{status:409}),
 ];
 globalThis.fetch=async(url,options)=>{calls.push({url,options});return responses.shift()};
 globalThis.document={cookie:'csrftoken=test-csrf'};
 globalThis.window={dispatchEvent:event=>events.push(event.type)};
 try{
  await m.api('/bootstrap/');
  assert.equal(calls[0].options.headers['X-Emostock-Session'],undefined);
  await m.api('/sales/documents/',{request_key:'draft-key'});
  assert.equal(calls[1].options.headers['X-Emostock-Session'],'seller-session');
  assert.equal(calls[1].options.headers['X-CSRFToken'],'test-csrf');
  await m.api('/account/password/',{});
  assert.equal(calls[2].options.headers['X-Emostock-Session'],'seller-session');
  await assert.rejects(m.apiResponse('/reports/overview/'),/session a changé/i);
  assert.equal(calls[3].options.headers['X-Emostock-Session'],'rotated-session');
  assert.deepEqual(events,['emostock-session-changed']);
  await assert.rejects(m.api('/sales/documents/',{}),/session a changé/i);
  assert.equal(calls.length,4);
 }finally{
  globalThis.fetch=original.fetch;
  if(original.window===undefined)delete globalThis.window;else globalThis.window=original.window;
  if(original.document===undefined)delete globalThis.document;else globalThis.document=original.document;
 }
}));

test('API releases the previous session on successful logout, then binds the next login independently',async()=>component('api.ts',async m=>{
 const original={fetch:globalThis.fetch,document:globalThis.document};
 const calls=[];
 const reply=(value,session)=>new Response(JSON.stringify(value),{headers:session?{'X-Emostock-Session':session}:{}});
 const responses=[reply({user:{}},'first'),reply({ok:true}),reply({user:{}},'second'),reply({ok:true})];
 globalThis.fetch=async(url,options)=>{calls.push(options.headers);return responses.shift()};
 globalThis.document={cookie:'csrftoken=abc'};
 try{
  await m.api('/bootstrap/');
  await m.api('/auth/logout/',{});
  await m.api('/auth/login/',{});
  await m.api('/sales/options/');
  assert.deepEqual(calls.map(h=>h['X-Emostock-Session']),[undefined,'first',undefined,'second']);
 }finally{globalThis.fetch=original.fetch;if(original.document===undefined)delete globalThis.document;else globalThis.document=original.document}
}));

test('private avatar fallback displays account initials without a public image URL',async()=>bundledComponent('components/UserAvatar.tsx',m=>{
 const user={username:'owner',name:'BT SARL',role:'Propriétaire',is_owner:true,permissions:[]};
 for(const avatar_url of [null,'/api/account/avatar/?v='+'a'.repeat(64)]){
  const html=renderToStaticMarkup(createElement(m.default,{user:{...user,avatar_url},className:'personal-avatar'}));
  assert.match(html,/class="user-avatar personal-avatar" aria-hidden="true">BS</);
  assert.doesNotMatch(html,/<img|\/api\/account\/avatar/);
 }
}));
test('avatar actions permit upload and replacement or removal with explicit mobile-friendly controls',async()=>component('components/AvatarActions.tsx',m=>{
 const props={busy:false,disabled:false,onFile:()=>{},onRemove:()=>{}};
 const empty=renderToStaticMarkup(createElement(m.default,{...props,hasPhoto:false}));
 assert.match(empty,/Ajouter une photo/);
 assert.match(empty,/accept="image\/jpeg,image\/png,image\/webp"/);
 assert.doesNotMatch(empty,/Retirer/);
 const filled=renderToStaticMarkup(createElement(m.default,{...props,hasPhoto:true}));
 assert.match(filled,/Modifier la photo/);assert.match(filled,/Retirer/);
 assert.match(renderToStaticMarkup(createElement(m.default,{...props,hasPhoto:true,busy:true})),/aria-busy="true"/);
 assert.equal(m.validateAvatar({type:'image/jpeg',size:m.MAX_AVATAR_BYTES}),'');
 assert.ok(m.validateAvatar({type:'image/svg+xml',size:100}));
 assert.ok(m.validateAvatar({type:'image/png',size:m.MAX_AVATAR_BYTES+1}));
}));


test('packaging name is an aligned free-text input without a dropdown until typing',async()=>bundledComponent('components/PackagingNameSelect.tsx',m=>{
 const props={value:'Fardeau spécial 24',onChange:()=>{}};
 const html=renderToStaticMarkup(createElement(m.default,props));
 assert.match(html,/<input type="text"/);
 assert.match(html,/class="input-wrap pack-name-choice"/);
 assert.match(html,/role="combobox"/);
 assert.match(html,/aria-expanded="false"/);
 assert.doesNotMatch(html,/role="listbox"/);
 assert.match(html,/lucide-box/);
 assert.match(html,/aria-label="Libellé du conditionnement"/);
 assert.match(html,/value="Fardeau spécial 24"/);
 assert.match(html,/autoComplete="off"/i);
 assert.doesNotMatch(html,/<select|<option|<datalist|\slist=/);
 assert.match(html,/maxLength="60"/i);
 assert.match(renderToStaticMarkup(createElement(m.default,{...props,disabled:true})),/disabled=""/);
}));
test('packaging suggestions are short, typed, unique and never impose a label',async()=>bundledComponent('components/PackagingNameSelect.tsx',m=>{
 const labels=['Fardeau','Fardeau de 24','fardeau DE 24','Sac','Fardeau de 50'];
 assert.deepEqual(m.matchingLabels(labels,''),[]);
 assert.deepEqual(m.matchingLabels(labels,'Fardeau'),['Fardeau de 24','Fardeau de 50']);
 assert.deepEqual(m.matchingLabels(labels,'sac'),[]);
 assert.deepEqual(m.matchingLabels(labels,'absent'),[]);
 assert.equal(m.matchingLabels(Array.from({length:9},(_,i)=>'Lot '+i),'lot').length,5);
 const html=renderToStaticMarkup(createElement(m.PackagingLabelSuggestions,{id:'suggestions',items:['Fardeau','Fardeau de 24'],active:1,onChoose:()=>{}}));
 assert.match(html,/role="listbox"/);
 assert.match(html,/id="suggestions-1" role="option" aria-selected="true"/);
 assert.doesNotMatch(html,/<select|<datalist/);
}));
test('quick product creation offers optional packagings and preserves price permissions',async()=>bundledComponent('Sales.tsx',m=>{
 const options={categories:[{id:1,name:'Général'}],units:[{id:1,code:'PCS',name:'Pièce'}]};
 const props={options,canPrice:false,canPurchase:false,onClose:()=>{},onSaved:()=>{}};
 const html=renderToStaticMarkup(createElement(m.ProductForm,props));
 assert.match(html,/Conditionnements \(facultatif\)/);
 assert.match(html,/Ajouter un conditionnement/);
 assert.doesNotMatch(html,/Prix d’achat|Prix de vente/);
}));

test('product editor keeps archived definitions out of the main form and exposes edit actions',async()=>bundledComponent('Catalog.tsx',m=>{
 const opts={categories:[{id:1,name:'Général',active:true}],units:[{id:1,code:'PCS',name:'Pièce',allows_decimal:false,active:true}]};
 const rights={create:true,edit:true,archive:true,import:true,purchaseView:true,purchaseEdit:true,saleEdit:true};
 const product={id:1,reference:'A',name:'Produit exemple',category_id:1,unit_id:1,description:'',low_stock_threshold:'0',barcode:'',updated_at:'2026-12-28',packagings:[{id:1,name:'Paquet',factor:'12',barcode:'',active:true},{id:2,name:'Paquet',factor:'100',barcode:'',active:false}]};
 const html=renderToStaticMarkup(createElement(m.ProductEditor,{opts,rights,product,onBack:()=>{},onSaved:()=>{}}));
 assert.match(html,/Voir les archives/);
 assert.equal((html.match(/class="pack-row"/g)||[]).length,1);
 assert.match(html,/Modifier<\/button>/);
 assert.match(html,/Ajouter un conditionnement/);
}));

test('notification tabs distinguish read and unread and mark all is an explicit action',async()=>bundledComponent('components/NotificationCenter.tsx',m=>{
 const html=renderToStaticMarkup(createElement(m.NotificationFilters,{view:'unread',unread:12,read:3,onChange:()=>{},onMarkAll:()=>{},disabled:false}));
 assert.match(html,/aria-pressed="true">Non lues <span>12/);
 assert.match(html,/aria-pressed="false">Lues <span>3/);
 assert.match(html,/Tout marquer comme lu/);
 const read=renderToStaticMarkup(createElement(m.NotificationFilters,{view:'read',unread:0,read:15,onChange:()=>{},onMarkAll:()=>{},disabled:false}));
 assert.match(read,/aria-pressed="true">Lues <span>15/);
 assert.doesNotMatch(read,/Tout marquer comme lu/);
}));
test('notification reading action is separate from opening details and resolved history is preserved',async()=>bundledComponent('components/NotificationCenter.tsx',m=>{
 const base={id:1,source:'stock',kind:'out',product:'Ampoule',warehouse:'Dépôt principal',quantity:'0',threshold:'10',unit:'PCS',date:'2026-12-29T09:00:00Z',read_at:null,active:true};
 const props={onDetails:()=>{},onRead:()=>{},disabled:false};
 const unread=renderToStaticMarkup(createElement(m.NotificationRow,{...props,alert:base}));
 assert.match(unread,/Non lue/);
 assert.match(unread,/Marquer comme lue : Rupture de stock · Ampoule/);
 assert.equal((unread.match(/<button /g)||[]).length,2);
 const read=renderToStaticMarkup(createElement(m.NotificationRow,{...props,alert:{...base,read_at:'2026-12-29T12:00:00Z',active:false}}));
 assert.match(read,/Résolue/);
 assert.match(read,/notification-read-date/);
 assert.doesNotMatch(read,/Marquer comme lue/);
 assert.equal((read.match(/<button /g)||[]).length,1);
}));
