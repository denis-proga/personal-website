(() => {
  'use strict';
  const $ = id => document.getElementById('ac-' + id);
  const root = document.getElementById('ac');
  if (!root) return;
  let data = JSON.parse(document.getElementById('ac-initial').textContent);
  let clockOffset = Date.parse(data.now) - Date.now();
  const nowMs = () => Date.now() + clockOffset;
  const dayNames = ['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
  const formatter = new Intl.DateTimeFormat('en-CA', {timeZone:'Europe/Madrid', year:'numeric',
    month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
  const displayDate = new Intl.DateTimeFormat('ru-RU', {day:'numeric', month:'long', year:'numeric', timeZone:'UTC'});
  const labels = {work:'Работа',college:'Колледж',it:'IT-встреча',lesson:'Языковой урок',private:'Личное время'};
  const dateMs = day => Date.parse(day + 'T00:00:00Z');
  const plusDays = (day, n) => new Date(dateMs(day) + n * 86400000).toISOString().slice(0,10);
  const clock = n => String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
  const endClock = n => n === 1440 ? '00:00' : clock(n);
  const local = instant => {
    const p = Object.fromEntries(formatter.formatToParts(new Date(instant)).map(x=>[x.type,x.value]));
    return {day:p.year+'-'+p.month+'-'+p.day, minute:Number(p.hour)*60+Number(p.minute)};
  };
  const wall = (instant, day) => {
    const p = local(instant);
    return (dateMs(p.day)-dateMs(day))/86400000*1440 + p.minute;
  };
  const pos = n => (n-data.opens)/(data.closes-data.opens)*100+'%';
  const range = (el, start, end) => {
    start = Math.max(start,data.opens); end = Math.min(end,data.closes);
    if (end <= start) return false;
    el.style.top = pos(start);
    el.style.height = (end-start)/(data.closes-data.opens)*100+'%';
    return true;
  };
  const make = (tag, cls, content) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (content !== undefined) el.textContent = content;
    return el;
  };
  const add = (node, tag, cls, text) => {const el=make(tag,cls,text); node.append(el); return el;};
  let selected = new Set(), editing = null, viewing = null, busy = false, drag = null;

  function message(el, text, success=false) {
    el.hidden = !text;
    el.textContent = text || '';
    el.classList.toggle('ac-success', success);
  }
  function minutes() {
    return {start:Number($('start').value), end:Number($('end').value)};
  }
  function travel() {return Number($('travel').value);}
  function override(side) {
    const value=$('travel-'+side).value;
    return value==='' ? null : Number(value);
  }
  function sides() {return [override('before')??travel(),override('after')??travel()];}
  function eventSides(event) {return [event.travelBefore??event.travel,event.travelAfter??event.travel];}
  const travelLabel = n => ({0:'0 мин',30:'30 мин',60:'1 ч',90:'1 ч 30',120:'2 ч'}[n] || n+' мин');
  function setTravel(common,before=null,after=null) {
    $('travel').value=common;
    $('travel-before').value=before??'';
    $('travel-after').value=after??'';
    $('travel-choices').querySelectorAll('button').forEach(button=>
      button.setAttribute('aria-pressed',String(Number(button.dataset.travel)===common)));
    for(const side of ['before','after']) $('travel-'+side).options[0].textContent='Общее: '+travelLabel(common);
  }
  function kind() {return $('kind').value;}
  function setKind(value, selectedTravel, before=null,after=null) {
    $('kind').value = value;
    $('route-address-field').hidden = !['work','college','private'].includes(value);
    if($('route-address-field').hidden) $('route-address').value='';
    setTravel(selectedTravel ?? (value==='work'?30:value==='college'?60:0),before,after);
    $('kinds').querySelectorAll('button').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.kind===value)));
  }
  function populateTimes() {
    for (let n=data.opens; n<=data.closes; n+=30) {
      if(n<data.closes) $('start').append(new Option(clock(n),n));
      if(n>data.opens) $('end').append(new Option(endClock(n),n));
    }
  }
  function renderDays() {
    const now = local(nowMs());
    $('days').replaceChildren();
    data.days.forEach((day,i)=>{
      const label=add($('days'),'label','',dayNames[i].slice(0,2));
      const input=add(label,'input');
      input.type=editing!==null?'radio':'checkbox'; input.checked=selected.has(day);
      if(editing!==null) input.name='ac-edit-day';
      input.disabled=day<now.day;
      input.setAttribute('aria-label',dayNames[i]+' '+displayDate.format(dateMs(day)));
      add(label,'strong','',day.slice(-2));
      input.addEventListener('change',()=>{
        if(editing!==null) selected=new Set([day]);
        else if (input.checked) selected.add(day); else selected.delete(day);
        updateSelection();
      });
    });
  }
  function renderHeader() {
    const first=data.days[0], last=data.days[6];
    $('week-title').textContent=displayDate.format(dateMs(first))+' – '+displayDate.format(dateMs(last));
    $('week-subtitle').textContent=first<=data.today && data.today<=last ? 'Текущая неделя' : last<data.today ? 'История' : 'Будущая неделя';
    $('jump').value=first;
  }
  function markNow() {
    root.querySelectorAll('.ac-now').forEach(x=>x.remove());
    const now=local(nowMs());
    const col=root.querySelector('.ac-day-body[data-day="'+now.day+'"]');
    if(col && now.minute>=data.opens && now.minute<data.closes){
      const line=add(col,'div','ac-now');
      line.style.top=pos(now.minute);
      add(line,'span','',clock(now.minute));
    }
  }
  function renderGrid() {
    const grid=$('grid'), now=local(nowMs());
    grid.replaceChildren();
    add(grid,'div','ac-corner','30 мин');
    data.days.forEach((day,i)=>{
      const head=add(grid,'div','ac-day-head'+(day===now.day?' ac-current':''));
      add(head,'span','',dayNames[i]);
      add(head,'strong','',day.slice(-2));
    });
    const gutter=add(grid,'div','ac-gutter');
    for(let n=data.opens;n<=data.closes;n+=60) {
      const t=add(gutter,'span','ac-tick',endClock(n));
      t.style.top=n===data.opens?'8px':n===data.closes?'calc(100% - 7px)':pos(n);
    }
    data.days.forEach((day,i)=>{
      const col=add(grid,'div','ac-day-body');
      col.dataset.day=day; col.dataset.index=i;
      for(let n=data.opens;n<data.closes;n+=30){
        const past=day<now.day || (day===now.day && n<=now.minute);
        const closed=!data.workingDays.includes(i)||n<data.workOpens||n>=data.workCloses;
        const cell=add(col,'button','ac-cell'+(past?' ac-past':'')+(closed?' ac-closed':''));
        cell.type='button'; cell.dataset.minute=n; cell.disabled=past; cell.tabIndex=-1;
        cell.setAttribute('aria-label',dayNames[i]+' '+clock(n)+' – '+endClock(n+30));
        // Mouse drags use the grid pointer handler. A tap remains a one-cell selection.
        cell.addEventListener('click',e=>{
          if(e.detail===0 || !window.matchMedia('(pointer: fine)').matches) {
            startSelection(day,n,day,n);
          }
        });
      }
      data.events.forEach(event=>{
        const start=wall(event.start,day), end=wall(event.end,day);
        const [before,after]=eventSides(event);
        const travelStart=wall(new Date(Date.parse(event.start)-before*60000),day);
        const travelEnd=wall(new Date(Date.parse(event.end)+after*60000),day);
        for(const [a,b,label,duration] of [[travelStart,start,'Туда',before],[end,travelEnd,'Обратно',after]]) {
          const block=make('div','ac-travel', label+' · '+duration+' мин');
          block.dataset.kind=event.kind;
          if(range(block,a,b)) col.append(block);
        }
        const block=make('button','ac-event'+(Date.parse(event.end)<=nowMs()?' ac-past-event':''));
        if(!range(block,start,end)) return;
        block.type='button'; block.disabled=busy; block.dataset.kind=event.kind;
        if(Math.min(end,data.closes)-Math.max(start,data.opens)<=30) block.classList.add('ac-short');
        const time=clock(Math.max(start,data.opens))+'–'+endClock(Math.min(end,data.closes));
        add(block,'strong','',event.title);
        if(event.routingState==='fallback') block.classList.add('ac-route-unverified');
        add(block,'small','',time+(event.series?' · ↻':'')+(event.routingState==='fallback'?' · ⚠':''));
        block.title=event.title+' · '+event.detail+' · '+time+(event.routingState==='fallback'?' · Маршрут требует проверки':'');
        block.setAttribute('aria-label',block.title);
        block.addEventListener('click',()=>showEvent(event));
        col.append(block);
      });
    });
    markNow();
    updateSelection();
  }
  function reset(keepKind=true) {
    editing=null; viewing=null; selected.clear();
    $('form').hidden=false; $('details').hidden=true;
    $('editor-title').textContent='Новое событие';
    $('delete-wrap').hidden=true; $('delete-series').hidden=true;
    $('repeat-field').hidden=false; $('repeat').value='1';
    $('label').value=''; $('route-address').value=''; $('start').value='480'; $('end').value='720';
    setKind(keepKind?kind():'work');
    message($('error'),'');
    renderDays(); updateSelection();
  }
  function conflicts(day,start,end) {
    const [before,after]=sides();
    return data.events.some(event=>{
      if(editing===event.id) return false;
      const [otherBefore,otherAfter]=eventSides(event);
      const otherStart=wall(event.start,day),otherEnd=wall(event.end,day);
      if(end<=otherStart) return end+Math.max(after,otherBefore)>otherStart;
      if(otherEnd<=start) return otherEnd+Math.max(otherAfter,before)>start;
      return true;
    });
  }
  function updateSelection() {
    root.querySelectorAll('.ac-selection,.ac-preview-trip').forEach(x=>x.remove());
    const {start,end}=minutes(), [before,after]=sides(), now=local(nowMs());
    const valid=end>start && start-before>=data.opens && end+after<=data.closes && selected.size>0;
    const invalidDays=new Set();
    if(valid) for(const day of selected){
      const index=data.days.indexOf(day);
      const invalid = day<now.day || (day===now.day && start<=now.minute)
        || conflicts(day,start,end)
        || (['it','lesson'].includes(kind()) &&
          (!data.workingDays.includes(index) || start-before<data.workOpens || end+after>data.workCloses));
      if(invalid) invalidDays.add(day);
    }
    if(end>start && !viewing) for(const day of selected){
      const col=root.querySelector('.ac-day-body[data-day="'+day+'"]'); if(!col) continue;
      for(const [a,b,label,duration] of [[start-before,start,'Туда',before],[end,end+after,'Обратно',after]]){
        const trip=make('div','ac-travel ac-preview-trip',label+' · '+duration+' мин');
        trip.dataset.kind=kind();
        if(range(trip,a,b)) col.append(trip);
      }
      const block=make('div','ac-selection'+(!valid||invalidDays.has(day)?' ac-conflict':''),
        clock(start)+'–'+endClock(end));
      block.dataset.kind=kind();
      if(range(block,start,end)) col.append(block);
    }
    const preview=$('preview');
    preview.replaceChildren();
    if(!selected.size) add(preview,'span','','Выбери дни и время или протяни по сетке.');
    else if(!valid) add(preview,'strong','ac-preview-conflict','Проверь время события и дороги (06:00–00:00).');
    else {
      add(preview,'strong','',clock(start)+'–'+endClock(end)+' · '+(end-start)+' мин');
      add(preview,'div','', before||after ? 'Занято с '+clock(start-before)+' до '+endClock(end+after)+' с учётом дороги' : 'Без дополнительного времени на дорогу');
      add(preview,'div','',selected.size*(editing?1:Number($('repeat').value))+' событий');
      if(invalidDays.size) add(preview,'div','ac-preview-conflict','Конфликт или недоступное время: '+[...invalidDays].map(day=>day.slice(-2)).join(', ')+'. Выбери другой интервал.');
      else if(Number($('repeat').value)>1&&!editing) add(preview,'div','','При сохранении проверим все недели.');
    }
    $('save').disabled=busy||!valid||invalidDays.size>0;
    $('save').textContent=editing?'Сохранить изменения':'Заблокировать время';
  }
  function startSelection(dayA,minA,dayB,minB) {
    if(busy) return;
    if(editing||viewing) reset();
    const [a,b]=[data.days.indexOf(dayA),data.days.indexOf(dayB)].sort((x,y)=>x-y);
    selected=new Set(data.days.slice(a,b+1));
    $('start').value=Math.min(minA,minB); $('end').value=Math.max(minA,minB)+30;
    message($('error'),''); renderDays(); updateSelection();
  }
  function showEvent(event) {
    if(busy) return;
    reset();
    if(event.editable && data.days.includes(event.date) &&
        event.minute>=data.opens && event.minute+event.duration<=data.closes) {
      editing=event.id; selected=new Set([event.date]);
      $('editor-title').textContent='Редактировать событие';
      $('label').value=event.label;
      $('start').value=event.minute; $('end').value=event.minute+event.duration;
      setKind(event.kind,event.travel,event.travelBefore,event.travelAfter);
      $('route-address').value=event.routeAddress||'';
      $('repeat-field').hidden=true; $('delete-wrap').hidden=false;
      $('delete-series').hidden=!event.series;
      renderDays(); updateSelection();
    } else {
      viewing=event.id;
      $('editor-title').textContent='Информация о событии';
      $('form').hidden=true;
      const detail=$('details'); detail.hidden=false; detail.replaceChildren();
      add(detail,'h3','',event.title);
      add(detail,'div','',event.detail);
      if(event.routeAddress) add(detail,'div','',event.routeAddress);
      add(detail,'div','',displayDate.format(dateMs(event.date))+' · '+clock(event.minute)+'–'+(local(event.end).day===event.date?clock(local(event.end).minute):displayDate.format(dateMs(local(event.end).day))+' '+clock(local(event.end).minute)));
      const [before,after]=eventSides(event);
      add(detail,'div','',before||after?'Туда: '+travelLabel(before)+' · Обратно: '+travelLabel(after):'Без дороги');
      if(event.routingState) {
        const labels={computed:'Резерв рассчитан (Google Maps · общественный транспорт)',fallback:'⚠ Маршрут не проверен полностью. Проверьте дорогу вручную.',manual:'Резерв скорректирован владельцем'};
        add(detail,'strong',event.routingState==='fallback'?'ac-route-warning':'',labels[event.routingState]||'');
        const adjust=add(detail,'a','','Настроить резерв дороги →'); adjust.href=event.extend||event.link;
      }
      if(event.completion) {
        if(event.completion.state==='done') add(detail,'strong','ac-completed','✓ Выполнение подтверждено');
        else if(Date.parse(event.end)<=nowMs()) {
          const complete=add(detail,'button','ac-primary ac-complete','✓ Подтвердить выполнение');
          complete.type='button';
          complete.addEventListener('click',()=>mutate('complete',event));
          add(detail,'small','','После подтверждения клиент сможет оставить отзыв, если запись позволяет это.');
        } else add(detail,'small','','Выполнение можно подтвердить после окончания встречи.');
      }
      const link=add(detail,'a','','Открыть в админке →'); link.href=event.link;
      if(event.extend) {const extend=add(detail,'a','','Продлить встречу →'); extend.href=event.extend;}
      if(event.deleteLink) {const remove=add(detail,'a','','Удалить интервал и связанные записи…'); remove.href=event.deleteLink;}
    }
  }

  // Pointer capture keeps a drag continuous across the overlay and across days.
  $('grid').addEventListener('pointerdown',e=>{
    const cell=e.target.closest('.ac-cell');
    if(busy || e.button!==0 || e.pointerType==='touch'||!cell||cell.disabled) return;
    e.preventDefault();
    const day=cell.parentElement.dataset.day, minute=Number(cell.dataset.minute);
    drag={day,minute,pointer:e.pointerId,lastDay:day,lastMinute:minute};
    $('grid').setPointerCapture(e.pointerId);
    startSelection(day,minute,day,minute);
  });
  $('grid').addEventListener('pointermove',e=>{
    if(!drag||drag.pointer!==e.pointerId) return;
    const columns=[...root.querySelectorAll('.ac-day-body')];
    const col=columns.find(x=>{const r=x.getBoundingClientRect();return e.clientX>=r.left&&e.clientX<r.right;});
    if(!col) return;
    const r=col.getBoundingClientRect(), fraction=(e.clientY-r.top)/r.height;
    const minute=Math.max(data.opens,Math.min(data.closes-30,data.opens+Math.floor(fraction*36)*30));
    if(drag.lastDay===col.dataset.day&&drag.lastMinute===minute)return;
    drag.lastDay=col.dataset.day; drag.lastMinute=minute;
    startSelection(drag.day,drag.minute,col.dataset.day,minute);
  });
  for(const name of ['pointerup','pointercancel','lostpointercapture']) $('grid').addEventListener(name,()=>{drag=null;});

  function lock(value) {
    busy=value;
    root.setAttribute('aria-busy',String(value));
    root.querySelectorAll('.ac-event,.ac-complete').forEach(el=>el.disabled=value);
    for(const id of ['prev','next','today','jump','refresh','reset','delete','delete-series']) $(id).disabled=value;
    root.querySelectorAll('#ac-kinds button,#ac-travel-choices button,#ac-form select,#ac-form input,#ac-form .ac-days input').forEach(el=>{
      if(el.type!=='hidden') el.disabled=value;
    });
    if(!value) renderDays();
    updateSelection();
  }
  async function load(day,notice='') {
    if(busy) return;
    lock(true); message($('load-error'),'');
    try{
      const response=await fetch(root.dataset.url+'?week='+encodeURIComponent(day),{cache:'no-store',credentials:'same-origin'});
      if(!response.ok) throw Error('Не удалось получить расписание. Попробуй обновить страницу.');
      const next=await response.json();
      data=next; clockOffset=Date.parse(data.now)-Date.now(); reset(); renderHeader(); renderGrid();
      if(notice) message($('load-error'),notice,true);
    }catch(error){message($('load-error'),error.message||'Ошибка загрузки.');}
    finally{lock(false);}
  }
  async function mutate(action,event=null) {
    if(busy) return;
    if(action==='delete'&&!window.confirm('Удалить выбранное событие и освободить время?')) return;
    if(action==='delete_series'&&!window.confirm('Удалить все будущие события этой серии? Прошедшие события останутся.')) return;
    if(action==='complete'&&!window.confirm('Подтвердить, что встреча действительно состоялась?')) return;
    const {start,end}=minutes();
    const payload=action==='complete'?{action,id:event.id,kind:event.completion.kind,completionId:event.completion.id,expectedStart:event.start,expectedDuration:event.duration}:{action,id:editing,dates:[...selected],kind:kind(),label:$('label').value,routeAddress:$('route-address-field').hidden?'':$('route-address').value,start,end,travel:travel(),travelBefore:override('before'),travelAfter:override('after'),weeks:Number($('repeat').value)};
    const errorNode=$(action==='complete'?'load-error':'error');
    lock(true); message(errorNode,'');
    let done=null;
    try{
      const response=await fetch(root.dataset.saveUrl,{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value},
        body:JSON.stringify(payload)});
      const result=await response.json();
      if(!response.ok||!result.ok) throw Error(result.error||'Изменения не сохранены.');
      done=result.count;
    } catch(error) {
      message(errorNode,error.message||'Не удалось сохранить. Обнови расписание перед повтором.');
    } finally {lock(false);}
    if(done!==null) {
      // Refresh before further editing; a failed refresh must not allow a
      // second submission of the already-saved event.
      reset();
      await load(data.weekStart,action==='complete'?'Выполнение подтверждено.':(action.startsWith('delete')?'Удалено событий: ':'Сохранено событий: ')+done);
    }
  }
  $('prev').addEventListener('click',()=>load(plusDays(data.weekStart,-7)));
  $('next').addEventListener('click',()=>load(plusDays(data.weekStart,7)));
  $('today').addEventListener('click',()=>load(local(nowMs()).day));
  $('jump').addEventListener('change',()=>{if($('jump').value)load($('jump').value);});
  $('refresh').addEventListener('click',()=>load(data.weekStart));
  $('reset').addEventListener('click',()=>reset());
  $('kinds').addEventListener('click',e=>{
    const button=e.target.closest('button[data-kind]');
    if(button&&!busy){if(viewing)reset();if(button.dataset.kind!==kind())setKind(button.dataset.kind);updateSelection();}
  });
  $('kind').addEventListener('change',()=>{setKind(kind());updateSelection();});
  $('travel-choices').addEventListener('click',e=>{
    const button=e.target.closest('button[data-travel]');
    if(button&&!busy){setTravel(Number(button.dataset.travel));updateSelection();}
  });
  for(const id of ['start','end','travel-before','travel-after','repeat']) $(id).addEventListener('change',updateSelection);
  $('form').addEventListener('submit',e=>{e.preventDefault();if(!$('save').disabled)mutate(editing?'edit':'create');});
  $('delete').addEventListener('click',()=>mutate('delete'));
  $('delete-series').addEventListener('click',()=>mutate('delete_series'));
  populateTimes(); reset(false); renderHeader(); renderGrid();
  setInterval(()=>{
    if(drag||busy)return;
    const now=local(nowMs());
    root.querySelectorAll('.ac-day-body').forEach(col=>col.querySelectorAll('.ac-cell').forEach(cell=>{
      const past=col.dataset.day<now.day||(col.dataset.day===now.day&&Number(cell.dataset.minute)<=now.minute);
      cell.disabled=past; cell.classList.toggle('ac-past',past);
    }));
    markNow(); updateSelection();
  },30000);
})();
