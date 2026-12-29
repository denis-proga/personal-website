import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {KNOWN,provinceProblem} from '../src/pages/ITDesk/serviceArea.mjs';

test('only the four Catalan provinces are served in person',()=>{
  for(const name of ['Barcelona',' BARCELONA ','Girona','Gerona','Tarragona','Lleida','Lérida',''])assert.equal(provinceProblem(name),'',name);
  for(const name of ['Madrid','Valencia','València','Huesca','Illes Balears'])assert.equal(provinceProblem(name),'provinceNotServed',name);
  for(const name of ['Bar','Bcn','Paris'])assert.equal(provinceProblem(name),'provinceUnknown',name);
});
test('the list matches the server vocabulary',async()=>{
  const source=await readFile(new URL('../../backend/itdesk/location_search.py',import.meta.url),'utf8');
  const block=source.match(/PROVINCES = \(([\s\S]*?)\n\)/)[1];
  const names=[...block.matchAll(/'([^']*)'/g)].map(m=>m[1]).join('').split(/[|/]/)
    .map(name=>name.toLowerCase().normalize('NFKD').replace(/\p{M}/gu,'').trim());
  assert.deepEqual([...KNOWN].sort(),[...new Set(names)].sort());
});
test('all languages explain an address outside the area',async()=>{
  for(const lang of ['ru','uk','en','es','de']){
    const it=JSON.parse(await readFile(new URL(`../src/i18n/locales/${lang}.json`,import.meta.url),'utf8')).it;
    for(const text of [it.areaTitle,it.areaText,it.validation.provinceUnknown,it.validation.provinceNotServed])assert.ok(text?.length>5,lang);
  }
});
