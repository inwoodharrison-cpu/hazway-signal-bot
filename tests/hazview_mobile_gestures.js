const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('quant/chart.js','utf8');
const handlers={}, canvas={addEventListener:(k,f)=>handlers[k]=f,style:{},getBoundingClientRect:()=>({left:0,top:0}),getContext:()=>({}),setAttribute(){}};
const document={createElement:()=>canvas},ResizeObserver=class{observe(){}},requestAnimationFrame=()=>1;
const C=eval(src+'\nChart'), c=new C({append(){}},{});
c.W=390;c.d={t:Array.from({length:10000},(_,i)=>i)};c.hit=()=>null;
function touch(type,pointerId,clientX){handlers['pointer'+type]({pointerId,clientX,clientY:50,pointerType:'touch'})}
const at=x=>c.off-(c.pw-x)/c.w;
const anchor=at(150);touch('down',1,100);touch('down',2,200);touch('move',2,250);
assert.ok(Math.abs(at(175)-anchor)<1e-6);
touch('up',2,250);const previous=c.off;touch('move',1,100);assert.equal(c.off,previous);
touch('move',1,110);assert.ok(Math.abs(c.off-previous+10/c.w)<1e-6);touch('cancel',1,110);assert.equal(c.pt.size,0);
console.log('Pinch anchor, handoff, pan and cancel passed')
