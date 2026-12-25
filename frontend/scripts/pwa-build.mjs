import { createHash } from 'node:crypto';
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

// Compile the exact allowlist from content-hashed public JS/CSS. No API paths.
const dir = new URL('../dist/', import.meta.url);
const assets = (await readdir(new URL('assets/',dir))).filter(name=>/\.(js|css)$/.test(name)).sort();
const paths = assets.map(name=>'/assets/'+name);
const hash = createHash('sha256');
const files = ['sw.js','offline.html','offline.css','icon-192.png','icon-512.png',...assets.map(name=>join('assets',name))];
for (const file of files) hash.update(file).update(await readFile(new URL(file,dir)));
const version=hash.digest('hex').slice(0,20);
const template=await readFile(new URL('sw.js',dir),'utf8');
if(!template.includes('__EMOSTOCK_BUILD__') || !template.includes('/*__EMOSTOCK_ASSETS__*/ []')) throw new Error('PWA worker template missing');
await writeFile(new URL('sw.js',dir),template.replace('__EMOSTOCK_BUILD__',version).replace('/*__EMOSTOCK_ASSETS__*/ []',JSON.stringify(paths)));
console.log('PWA : version '+version+', '+paths.length+' assets statiques autorisés.');
