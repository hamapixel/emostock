import {LayoutDashboard,ShoppingCart,ReceiptText,FileText,UserRound,Wallet,Package,Boxes,BarChart3,CreditCard} from 'lucide-react';
import type {User} from '../api';

type SellerPage='dashboard'|'pos'|'sales'|'quotes'|'clients'|'debtors'|'cash'|'catalog'|'stock'|'purchases'|'reports';
export default function SellerNavigation({user,page,onNavigate}:{user:User;page:string;onNavigate:(page:SellerPage)=>void}){
 const can=(p:string)=>user.permissions.includes(p);
 const items=[
   {page:'dashboard',label:'Mon espace',icon:LayoutDashboard,show:true,active:page==='dashboard'},
   {page:'pos',label:'Point de vente',icon:ShoppingCart,show:can('sales.create'),active:page==='pos'},
   {page:'sales',label:can('sales.view_all')?'Ventes':'Mes ventes',icon:ReceiptText,show:can('sales.view_own')||can('sales.view_all'),active:page==='sales'},
   {page:'quotes',label:can('sales.view_all')?'Proformas':'Mes proformas',icon:FileText,show:can('quotes.manage'),active:page==='quotes'||page==='new-quote'},
   {page:'clients',label:'Clients',icon:UserRound,show:can('clients.view'),active:page==='clients'},
   {page:'debtors',label:'Débiteurs',icon:CreditCard,show:can('clients.view'),active:page==='debtors'},
   {page:'cash',label:can('cash.view_all')?'Caisses':'Ma caisse',icon:Wallet,show:can('cash.manage_own')||can('cash.view_all'),active:page==='cash'||page==='cash-alerts'},
   {page:'catalog',label:'Produits',icon:Package,show:can('products.view'),active:page==='catalog'},
   {page:'stock',label:'Stocks',icon:Boxes,show:can('stock.view'),active:page==='stock'||page==='stock-alerts'},
   {page:'purchases',label:'Achats',icon:ShoppingCart,show:can('purchases.view')||can('suppliers.view'),active:page==='purchases'},
   {page:'reports',label:'Rapports',icon:BarChart3,show:can('reports.view')&&(can('sales.view_own')||can('sales.view_all')),active:page==='reports'},
 ] as const;
 return <nav aria-label="Navigation du vendeur">{items.filter(item=>item.show).map(item=><button key={item.page} type="button" title={item.label} className={item.active?'active':''} aria-current={item.active?'page':undefined} onClick={()=>onNavigate(item.page)}><item.icon size={21}/><span>{item.label}</span></button>)}</nav>;
}
