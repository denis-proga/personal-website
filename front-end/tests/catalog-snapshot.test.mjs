import test from 'node:test';
import assert from 'node:assert/strict';
import { catalogueUrl, parsePublishedCatalogue, preferPublishedCatalogue, getPublishedCatalogue } from '../src/api/publishedCatalog.mjs';

const languages = ['en','ru','uk','es','de'];
const timestamp = Date.now();
const payload = () => ({
  version: 1, publishedAt: timestamp, csrf: 'secret',
  lessons: { directions: [{id:1,source:'en',target:'es',intro:'Lesson', exercises:['secret']}], slots:['secret'] },
  it: Object.fromEntries(languages.map(lang => [lang, {
    page: {heading:lang,introduction:'Intro',area:'Area',secret:'secret'},
    services: [{id:1,title:lang,audience:'both',skills:['Wi-Fi'],examples:[{title:'Project',slug:'project',secret:'secret'}],secret:'secret'}],
    cases: [{title:'Project',slug:'project',description:'Public',secret:'secret'}],
    slots:['secret'], csrf:'secret'
  }]))
});
test('CDN sibling URL is narrowly derived',()=>{
  assert.equal(catalogueUrl('https://cdn.example/raw/portfolio-data-v1.json?q=1#h'),'https://cdn.example/raw/portfolio-catalogues-v1.json');
  assert.equal(catalogueUrl('/portfolio-data-v1.json','http://127.0.0.1:4173/it'),'http://127.0.0.1:4173/portfolio-catalogues-v1.json');
  for(const url of ['http://cdn.example/portfolio-data-v1.json','https://user:pass@cdn.example/portfolio-data-v1.json','https://cdn.example/other.json','',undefined]) assert.equal(catalogueUrl(url),null);
});
test('all supported languages and lessons strip untrusted non-catalogue fields',()=>{
  for(const lang of languages){
    const record = parsePublishedCatalogue(payload(),'it',lang);
    assert.equal(record.data.services[0].title,lang);
    assert.equal(record.time,timestamp);
    assert.ok(!JSON.stringify(record).includes('secret'));
  }
  const lesson = parsePublishedCatalogue(payload(),'lessons','en');
  assert.deepEqual(lesson.data.directions[0].exercises,[]);
  assert.ok(!JSON.stringify(lesson).includes('secret'));
});
test('invalid, future and unsupported snapshots rejected; explicitly empty valid',()=>{
  for(const bad of [{...payload(),version:2},{...payload(),publishedAt:timestamp+600000},{...payload(),publishedAt:0},{}]) assert.equal(parsePublishedCatalogue(bad,'it','en'),null);
  const p=payload();
  p.it.en.services[0].skills=[{}];
  assert.equal(parsePublishedCatalogue(p,'it','en'),null);
  assert.equal(parsePublishedCatalogue(payload(),'it','fi'),null);
  p.it.en={page:null,services:[],cases:[]};
  assert.deepEqual(parsePublishedCatalogue(p,'it','en').data,p.it.en);
});
test('newest downloaded public copy wins, never overwriting confirmed live responses',()=>{
  const local={time:2,data:{}}, old={time:1,data:{}}, fresh={time:3,data:{}};
  assert.equal(preferPublishedCatalogue(local,old),local);
  assert.equal(preferPublishedCatalogue(local,fresh),fresh);
  assert.equal(preferPublishedCatalogue(null,fresh),fresh);
  assert.equal(preferPublishedCatalogue(local,null),local);
});
test('CDN request never sends credentials, handles failures, cancellation and missing configuration',async()=>{
  const configured='https://cdn.example/portfolio-data-v1.json';
  const fetcher=async (url,options)=>{
    assert.equal(url,'https://cdn.example/portfolio-catalogues-v1.json');
    assert.equal(options.credentials,'omit');
    return {ok:true,json:async()=>payload()};
  };
  assert.ok(await getPublishedCatalogue('it','en',undefined,{configured,fetcher}));
  assert.equal(await getPublishedCatalogue('it','en',undefined,{configured,fetcher:async()=>({ok:false})}),null);
  assert.equal(await getPublishedCatalogue('it','en',undefined,{configured:'',fetcher:()=>{throw Error('unexpected')}}),null);
  const controller=new AbortController();
  controller.abort();
  assert.equal(await getPublishedCatalogue('it','en',controller.signal,{configured,fetcher}),null);
  assert.equal(await getPublishedCatalogue('it','en',undefined,{configured,timeout:10,fetcher:(_, {signal})=>new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}))}),null);
});
