from harness import *
import time, sys
M=str(S/"media")+"/"
JS=r"""async ([seed,n,mode])=>{
 let r=seed; const rnd=()=>{r=(r*1103515245+12345)&0x7fffffff;return r/0x7fffffff}, pick=a=>a[Math.floor(rnd()*a.length)];
 const src=P.clips.filter(c=>c.src).map(c=>clone(c)); const bad=[]; const names=[];
 const check=(what)=>{ const main=onRow(mainRow()); let at=0; for(const c of main){ if(Math.abs(c.start-at)>1e-3) bad.push(what+': gap in main '+c.start+' vs '+at); at+=c.len; }
  for(const c of P.clips){ if(!(c.len>0)||!isFinite(c.start)||c.start<-1e-6||!isFinite(c.in)) bad.push(what+': bad clip '+JSON.stringify([c.kind,c.start,c.len,c.in]));
   if(c.kind==='sound'&&c.row>=0||c.kind!=='sound'&&c.row<0) bad.push(what+': wrong row '+c.kind+c.row);
   const f=facts.get(c.src); if(f&&(c.kind==='video'||c.kind==='sound')&&(c.in<-1e-3||c.in+c.len*c.speed>f.duration+0.1)) bad.push(what+': outside its file '+JSON.stringify([c.in,c.len,c.speed,f.duration]));
   for(const k of c.keys||[]) if(!KEYED.every(q=>isFinite(k[q]))||!isFinite(k.t)) bad.push(what+': bad key'); 
   for(const o of P.clips) if(o!==c&&o.row===c.row&&o.id===c.id) bad.push('same id');
   for(const o of P.clips) if(o!==c&&o.row===c.row&&o.start<end(c)-2e-3&&end(o)>c.start+2e-3) bad.push(what+': overlap in row '+c.row); } };
 const ptr=(c,d,row)=>{ const y=(rows.find(q=>q.r===row)?.y??30)+5, top=$('inner').getBoundingClientRect().top; return {clientX:0,clientY:top+y}; };
 for(let i=0;i<n;i++){ const c=P.clips.length?pick(P.clips):null; sel=new Set(c?[c.id]:[]); T=rnd()*total(); let what;
  const acts={ split:()=>{split()}, trimR:()=>{trim(c,'r',(rnd()-.6)*4);commit()}, trimL:()=>{trim(c,'l',(rnd()-.4)*4);commit()}, move:()=>{layout();moveClip(c,(rnd()-.5)*8,ptr(c,0,c.kind==='sound'?-1-Math.floor(rnd()*3):Math.floor(rnd()*4)));commit()},
   speed:()=>{ if(c.kind==='video'||c.kind==='sound'){setSpeed(c,pick([.25,.5,1,2,4]));commit()} }, del:()=>{ if(P.clips.length>3) remove() }, cut:()=>{ const a=rnd()*total(),b=a+rnd()*2; if(total()>4){range=[a,Math.min(b,total())]; if(rnd()<.6) sel=new Set(); if(range[1]-range[0]>.05) cutOut(rnd()<.3); else range=null;} },
   keep:()=>{ if(total()>12&&rnd()<.3){range=[1,total()-1];keepOnly()} }, dup:()=>{ if(P.clips.length<14) copyPaste(c) }, add:()=>{ if(P.clips.length<14){ put_({...clone(pick(src)),id:newId(),from:undefined},rnd()<.5?'main':'over');commit()} }, text:()=>{ if(P.clips.length<14){addText();document.activeElement.blur()} },
   key:()=>{ if(isSeen(c)){ c.keys=[...(c.keys||[]),{t:rnd()*c.len,x:rnd(),y:rnd(),s:.2+rnd(),r:0,e:0}].sort((a,b)=>a.t-b.t);commit()} }, undo:()=>step(past,future), redo:()=>step(future,past), detach:()=>{ if(c.kind==='video'&&P.clips.length<14) detach(c) }, punch:()=>{ if(isSeen(c)) punch(c) } };
  what=pick(Object.keys(acts)); if(!c&&!['add','text','undo','redo'].includes(what)) continue; names.push(what);
  if(mode==='sound'&&['text','key','punch','detach'].includes(what)) continue;
  try{acts[what]()}catch(e){bad.push(what+' threw '+e.message+' '+(e.stack||'').split('\n')[1])}
  check(what); if(bad.length) return {i,bad:bad.slice(0,4),last:names.slice(-4)}; if(i%150===0) await new Promise(q=>setTimeout(q,0)); }
 let u=0; while(past.length>1&&u<400){step(past,future);u++} check('undone'); return {ok:n,clips:P.clips.length,bad};
}"""
for mode,files in (("video",["clip1.webm","clip2.webm","face.png","song.mp3"]),("sound",["song.mp3"])):
    r=Run("video-editor",(1280,820)); g=r.g; r.do("arrive",[M+f for f in files]); g.wait_for_function(f"P.clips.length==={len(files)}"); time.sleep(.5)
    for seed in range(1,int(sys.argv[1])+1):
        x=g.evaluate(JS,[seed*7919,1500,mode])
        if not x.get("ok") or x["bad"]: print(mode,"seed",seed,x); break
    else: print(mode,"fine:",int(sys.argv[1])*1500,"edits")
    time.sleep(.5); r.end()
