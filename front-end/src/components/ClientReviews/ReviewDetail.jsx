import {useLayoutEffect,useRef} from 'react';

// Native dialog preserves keyboard focus/escape/backdrop behavior. Transform
// only the dialog, not the underlying page or the list's scroll position.
export default function ReviewDetail({selection,item,t,children,onClose}) {
  const ref=useRef(null), animation=useRef(null), closing=useRef(false);
  const closeRef=useRef(onClose);
  closeRef.current=onClose;
  function geometry(dialog,source) {
    if(!source?.isConnected || !source.getClientRects().length ||
      !dialog.animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return null;
    const a=source.getBoundingClientRect(),b=dialog.getBoundingClientRect();
    if(!a.width||!a.height||!b.width||!b.height||a.bottom<=0||a.top>=innerHeight) return null;
    return {transform:`translate(${a.left-b.left}px,${a.top-b.top}px) scale(${a.width/b.width},${a.height/b.height})`,opacity:.7};
  }
  function finish() {
    const dialog=ref.current;
    animation.current?.cancel();animation.current=null;
    if(dialog?.open)dialog.close();
    dialog?.classList.remove('is-closing');
    closeRef.current();
  }
  function close() {
    if(closing.current)return;
    const dialog=ref.current;
    if(!dialog?.open){finish();return;}
    closing.current=true;
    animation.current?.cancel();animation.current=null;
    const target=geometry(dialog,selection?.source);
    if(!target){finish();return;}
    dialog.classList.add('is-closing');
    const motion=dialog.animate([{transform:'none',opacity:1},target],
      {duration:280,easing:'cubic-bezier(.4,0,.2,1)',fill:'forwards'});
    animation.current=motion;
    motion.finished.then(()=>{if(animation.current===motion)finish();}).catch(()=>{});
  }
  useLayoutEffect(()=>{
    if(!selection || !item)return;
    const dialog=ref.current;
    closing.current=false;
    dialog.showModal();
    const start=geometry(dialog,selection.source);
    if(start){
      const motion=dialog.animate([start,{transform:'none',opacity:1}],
        {duration:340,easing:'cubic-bezier(.2,.8,.2,1)'});
      animation.current=motion;
      motion.finished.then(()=>{if(animation.current===motion)animation.current=null;}).catch(()=>{});
    }
    return ()=>{
      animation.current?.cancel();animation.current=null;
      dialog.classList.remove('is-closing');
      if(dialog.open)dialog.close();
      const trigger=selection.source?.querySelector('.dc-review-hit');
      if(trigger?.isConnected)trigger.focus({preventScroll:true});
    };
  // Selection identity is stable across an authoritative refresh.
  },[selection]); // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(()=>{
    if(selection&&!item)finish();
  },[selection,item]); // eslint-disable-line react-hooks/exhaustive-deps
  if(!selection)return null;
  return <dialog ref={ref} className="dc-review-detail-dialog" aria-label={t('reviews.detailTitle')}
    onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===ref.current)close();}}>
    {item&&<div className="dc-review-detail-content">
      <header><h2>{t('reviews.detailTitle')}</h2><button autoFocus type="button" className="dc-reviews-close" aria-label={t('lessons.close')} onClick={close}>×</button></header>
      {children}
    </div>}
  </dialog>;
}
