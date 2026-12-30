// The library and the reader of the phone page (put into the page by app/remote.py, after remote.js). It shows what the computer sends and keeps nothing:
// no storage, no cache; the pictures of the pages next to the open one are held only while the reader is open.
const LIB={tab:"remote",books:null,hits:null,asked:"",known:-1,beat:0};
const RD={open:false,name:"",title:"",pages:[],at:0,z:1,x:0,y:0,look:{text:false,night:false,size:19},slides:new Map(),hl:"",hits:[],later:0,pre:null,marks:[],colour:"yellow",words:new Map(),list:"contents"};
const COLOURS=["yellow","green","blue","pink"];
const ES=s=>String(s??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const icon=d=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const IC={remote:"M8 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM12 7.5v.01M10 12h4M10 16h4",lib:"M5 4v16M9.5 4v16M14 5l4.5 14.5",back:"M15 5l-7 7 7 7",find:"M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM15.5 15.5L20 20",list:"M9 6h11M9 12h11M9 18h11M4.5 6v.01M4.5 12v.01M4.5 18v.01",night:"M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z",close:"M6 6l12 12M18 6L6 18",prev:"M14 6l-6 6 6 6",next:"M10 6l6 6-6 6",ribbon:"M7 4h10v16l-5-4-5 4z",text:"M5 6h14M5 10h14M5 14h14M5 18h9",trash:"M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",undo:"M9 7L4 12l5 5M4 12h10a5 5 0 0 1 0 10h-1"};
async function ask(path){const r=await fetch("/lib/"+path);if(r.status===401){show(true);throw new Error("code")}if(!r.ok)throw new Error(String(r.status));return r.json()}
const pic=(book,key,w)=>`/lib/page.jpg?b=${encodeURIComponent(book)}&k=${key}&w=${w}`,q1=x=>encodeURIComponent(x);
const named=(p,i)=>p&&p.label?T.page+" "+p.label:(i+1)+" "+T.of+" "+RD.pages.length;

/* ---- the two tabs: the remote stays what it was, the library is beside it */
function tab(k){LIB.tab=k;$("tRemote").classList.toggle("on",k==="remote");$("tLib").classList.toggle("on",k==="lib");for(const[b,v]of[["tRemote","remote"],["tLib","lib"]])$(b).setAttribute("aria-pressed",String(k===v));show(false);if(k==="lib")loadBooks()}
function libLabels(){
 $("tRemote").innerHTML=icon(IC.remote)+`<span>${ES(T.remote)}</span>`;$("tLib").innerHTML=icon(IC.lib)+`<span>${ES(T.views.library)}</span>`;$("lq").placeholder=T.find_books;$("lq").setAttribute("aria-label",T.find_books);
 for(const[id,k,ic]of[["rBack","back","back"],["rFind","find","find"],["rList","contents","list"],["rNight","night","night"],["rText","text","text"],["rMark","bookmark","ribbon"]]){$(id).innerHTML=icon(IC[ic]);$(id).setAttribute("aria-label",T[k])}
 $("rAa").setAttribute("aria-label",T.look);$("mkN").placeholder=T.note;$("mkN").setAttribute("aria-label",T.note);$("slide").setAttribute("aria-label",T.page);$("sMinus").setAttribute("aria-label",T.smaller);$("sPlus").setAttribute("aria-label",T.larger);
 if(LIB.books)paintBooks();if(RD.open)bars()}
/** Each look at the computer: a running scan is named on the tab, and a book that is being scanned grows while it is read. */
function libState(s){const b=$("tRemote").querySelector("span"),run=!!s.running;if(b)b.innerHTML=ES(T.remote)+(run?` <b>${s.pages}</b>`:"");
 const open=s.layout==="read"&&s.book?s.book+"|"+((s.reader||{}).at||0):"";if(open!==LIB.asked){LIB.asked=open;if(LIB.books&&LIB.tab==="lib"&&!RD.open)paintBooks()}
 if(RD.open&&++LIB.beat%3===0){loadMarks();for(const[i,el]of RD.slides)if(el.dataset.miss){el.remove();RD.slides.delete(i);make(i)}}
 if(run&&s.pages!==LIB.known){const first=LIB.known<0;LIB.known=s.pages;if(!first&&RD.open&&s.project===RD.name)grow()}}
async function loadBooks(){try{const d=await ask("books");LIB.books=d.books;Object.assign(RD.look,d.look);paintBooks()}catch(e){if(!LIB.books)$("shelf").innerHTML=`<p class="none">${ES(T.retry)}</p>`}}
const cover=(b,w)=>b.front?`<img loading="lazy" alt="" src="${pic(b.name,b.front,w)}">`:"";
function paintBooks(){
 const want=$("lq").value.trim().toLowerCase(),all=LIB.books||[],some=want?all.filter(b=>(b.title+" "+b.author+" "+b.year).toLowerCase().includes(want)):all;let h="";
 if(!want){
  const[on,at]=LIB.asked.split("|"),here=all.find(b=>b.name===on),last=all.filter(b=>b.place&&b!==here).sort((a,b)=>b.place.t-a.place.t)[0];
  if(here)h+=card(here,T.on_computer,`data-at="${at}"`,+at);if(last)h+=card(last,T.read_on,"",last.place.at)}
 if(h)h+=`<h2>${ES(T.all_books)}</h2>`;
 h+=some.length?`<div class="shelf">${some.map(b=>`<button class="bk" data-b="${ES(b.name)}"><span class="cv">${cover(b,320)}</span><b>${ES(b.title)}</b><small>${ES(b.author||b.pages+" "+T.pages)}</small>${b.place?`<div class="bar2"><i style="width:${Math.round(100*(b.place.at+1)/b.pages)}%"></i></div>`:""}</button>`).join("")}</div>`:want?"":`<p class="none">${ES(T.no_books)}</p>`;
 if(want.length>1){h+=`<h2>${ES(T.in_books)}</h2>`;
  if(LIB.hits&&LIB.hits.q===want)h+=LIB.hits.rows.length?LIB.hits.rows.map((r,i)=>`<button class="row1" data-h="${i}"><small>${ES((all.find(b=>b.name===r.project)||{title:r.project}).title)} · ${ES(T.page)} ${ES(r.page==="?"?r.index+1:r.page)}</small>${marked(r.snippet,want)}</button>`).join(""):`<p class="none">${ES(T.no_hits)}</p>`;
  else h+=`<button class="row1" id="deep">${ES(T.search_for.replace("{q}",$("lq").value.trim()))}</button>`}
 if($("shelf").innerHTML!==h)$("shelf").innerHTML=h}
const card=(b,say,more,at)=>`<button class="go" data-b="${ES(b.name)}" ${more}>${cover(b,160)}<span><small>${ES(say)}</small><b>${ES(b.title)}</b><small>${at+1} ${ES(T.of)} ${b.pages}</small></span></button>`;
function marked(text,want){const i=text.toLowerCase().indexOf(want.toLowerCase());return i<0?ES(text):ES(text.slice(0,i))+"<mark>"+ES(text.slice(i,i+want.length))+"</mark>"+ES(text.slice(i+want.length))}
async function deep(){const q=$("lq").value.trim().toLowerCase();if(q.length<2)return;const b=$("deep");if(b){b.disabled=true;b.textContent=T.loading}try{LIB.hits={q,rows:await ask("search?q="+q1(q))}}catch(e){LIB.hits={q,rows:[]}}paintBooks()}
$("tRemote").onclick=()=>tab("remote");$("tLib").onclick=()=>tab("lib");$("lq").oninput=paintBooks;$("lq").onkeydown=e=>{if(e.key==="Enter"){$("lq").blur();deep()}};
$("shelf").onclick=e=>{const h=e.target.closest("[data-h]"),b=e.target.closest("[data-b]");if(e.target.closest("#deep"))return deep();
 if(h){const r=LIB.hits.rows[+h.dataset.h];return openBook(r.project,r.index,LIB.hits.q)}if(b)openBook(b.dataset.b,b.dataset.at===undefined?null:+b.dataset.at)};

/* ---- the reader */
async function openBook(name,at=null,hl=""){let d;try{d=await ask("book?b="+q1(name))}catch(e){if(e.message!=="code")say(T.failed);return}if(!d.pages.length)return say(T.no_picture);
 Object.assign(RD,{open:true,name:d.name,title:d.title,lang:d.lang,pages:d.pages,hl,hits:[],z:1,marks:[],words:new Map()});const k=d.place?d.pages.findIndex(p=>p.key===d.place.key):0;
 RD.at=Math.min(d.pages.length-1,Math.max(0,at===null?(k<0?d.place.at:k):at));$("rd").classList.remove("hide","bare");$("rTitle").textContent=d.title;history.pushState({reader:1},"");fresh();loadMarks();keepAwake()}
function closeBook(){keepNow();markBar();RD.open=false;$("rd").classList.add("hide");$("sheet").classList.add("hide");clear();RD.pre=null;loadBooks()}
addEventListener("popstate",()=>{if(!RD.open)return;if(!$("sheet").classList.contains("hide")||MB.id){$("sheet").classList.add("hide");markBar();history.pushState({reader:1},"");return}closeBook()});
function clear(){$("stage").replaceChildren();RD.slides.clear()}
/** The book is still being scanned: new pages come in behind the open one, the place stays. */
async function grow(){try{const d=await ask("book?b="+q1(RD.name)),key=RD.pages[RD.at].key,i=d.pages.findIndex(p=>p.key===key);if(d.pages.length===RD.pages.length||!RD.open)return;RD.pages=d.pages;RD.at=Math.max(0,i);fresh()}catch(e){}}
function fresh(){$("rd").classList.toggle("text",RD.look.text);$("rd").classList.toggle("night",RD.look.night);$("rd").style.setProperty("--fs",RD.look.size+"px");clear();home();fill();place(0,false);bars()}
function home(){RD.z=1;RD.x=0;RD.y=0}
function fill(){for(let i=RD.at-1;i<=RD.at+1;i++)if(i>=0&&i<RD.pages.length&&!RD.slides.has(i))make(i);
 const n=RD.pages[RD.at+2];if(n&&!RD.look.text){RD.pre=new Image();RD.pre.src=pic(RD.name,n.key,width())}}
const width=()=>Math.min(1600,Math.ceil((innerWidth<1000?innerWidth:Math.min(innerWidth,innerHeight))*Math.min(3,devicePixelRatio||1)));
function make(i){const el=document.createElement("div"),p=RD.pages[i];el.className="slide";el.dataset.i=i;RD.slides.set(i,el);el.style.transform=`translateX(calc(${(i-RD.at)*100}% + ${(i-RD.at)*24}px))`;$("stage").append(el);RD.look.text?setText(el,p):setPicture(el,p)}
function setPicture(el,p){const pg=document.createElement("div"),im=new Image();pg.className="pg";im.alt=named(p,+el.dataset.i);im.draggable=false;
 im.onload=()=>{if(!im.dataset.big){pg.r=im.naturalWidth/im.naturalHeight;fit(el);if(+el.dataset.i===RD.at){RD.y=room(el)[1];draw()}}};im.onerror=()=>{if(!im.dataset.big){el.innerHTML=`<p class="none">${ES(T.no_picture)}</p>`;el.dataset.miss=1}};im.src=pic(RD.name,p.key,width());pg.append(im);el.append(pg);inkPicture(el,p);
 if(RD.hl)ask(`boxes?b=${q1(RD.name)}&k=${p.key}&q=${q1(RD.hl)}`).then(d=>{const g=p.geo||[1,1,0,0];for(const[a,b,c,e]of d.boxes){const m=document.createElement("i");m.style.cssText=`left:${100*(g[2]+a*g[0])}%;top:${100*(g[3]+b*g[1])}%;width:${100*(c-a)*g[0]}%;height:${100*(e-b)*g[1]}%`;pg.append(m)}}).catch(()=>{})}
async function setText(el,p){let rows=[];try{rows=await ask(`text?b=${q1(RD.name)}&k=${p.key}`)}catch(e){}if(!el.isConnected)return;if(!rows.length)return setPicture(el,p);
 const a=document.createElement("article");a.lang=RD.lang;a.innerHTML=rows.map(r=>r.k==="heading"?`<h3>${spans(r.t)}</h3>`:`<p${r.k==="footnote"?' class="fn"':""}>${spans(r.t)}</p>`).join("");el.append(a);inkText(el,p)}
/** A paragraph, every word for itself, so that a finger can mark it; the words that were looked for stand out. */
function spans(t){const low=t.toLowerCase(),q=RD.hl.toLowerCase(),on=[];if(q)for(let k=low.indexOf(q);k>=0;k=low.indexOf(q,k+1))on.push([k,k+q.length]);
 return[...t.matchAll(/\S+\s*/g)].map(m=>`<span${on.some(([a,b])=>a<m.index+m[0].trimEnd().length&&b>m.index)?' class="hit"':""}>${ES(m[0])}</span>`).join("")}
/** Upright the whole page is on the screen, sideways it is as wide as the screen and is moved up and down. */
function fit(el){const pg=el.querySelector(".pg");if(!pg||!pg.r)return;const W=innerWidth,H=innerHeight,w=W>H&&W<1000?W:Math.min(W,H*pg.r);pg.style.width=w+"px";pg.style.height=w/pg.r+"px";el.size=[w,w/pg.r]}
function room(el){const s=el&&el.size;return s?[Math.max(0,(s[0]*RD.z-innerWidth)/2),Math.max(0,(s[1]*RD.z-innerHeight)/2)]:[0,0]}
function draw(){const el=RD.slides.get(RD.at),pg=el&&el.querySelector(".pg");if(!pg)return;const[mx,my]=room(el);RD.x=Math.min(mx,Math.max(-mx,RD.x));RD.y=Math.min(my,Math.max(-my,RD.y));pg.style.transform=`translate(${RD.x}px,${RD.y}px) scale(${RD.z})`;
 const im=pg.querySelector("img");if(RD.z>1.3&&im&&!im.dataset.big){im.dataset.big=1;const big=new Image();big.onload=()=>{im.src=big.src};big.src=pic(RD.name,RD.pages[RD.at].key,2400)}}
function place(dx,anim){$("stage").classList.toggle("anim",anim);for(const[i,el]of RD.slides)el.style.transform=`translateX(calc(${(i-RD.at)*100}% + ${(i-RD.at)*24+dx}px))`}
let tidy=0;
function turnTo(i,anim=true){i=Math.min(RD.pages.length-1,Math.max(0,i));if(i===RD.at){place(0,true);return}
 const near=Math.abs(i-RD.at)===1;RD.at=i;home();markBar();if(!near)clear();fill();if(near&&anim)$("stage").offsetWidth;place(0,near&&anim);const el=RD.slides.get(i);RD.y=room(el)[1];draw();bars();clearTimeout(tidy);
 tidy=setTimeout(()=>{for(const[k,s]of RD.slides)if(Math.abs(k-RD.at)>1){s.remove();RD.slides.delete(k)}else if(k!==RD.at){const pg=s.querySelector(".pg");if(pg)pg.style.transform=""}},280);keep()}
function keep(){clearTimeout(RD.later);RD.later=setTimeout(keepNow,900)}
/** The place is told a moment after the last turn; at once when the book is closed or the phone is put away. */
function keepNow(){if(!RD.later)return;clearTimeout(RD.later);RD.later=0;const p=RD.pages[RD.at];if(p)fetch("/lib/place",{method:"POST",keepalive:true,headers:{"X-JBS":"1","Content-Type":"application/json"},body:JSON.stringify({book:RD.name,key:p.key,at:RD.at})}).catch(()=>{})}
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden")keepNow()});
const keepLook=()=>post("/lib/place",{look:RD.look}).catch(()=>{});
function bars(){const p=RD.pages[RD.at],n=RD.pages.length;$("slide").max=n-1;$("slide").value=RD.at;$("where").textContent=p&&p.label?`${named(p,RD.at)} · ${RD.at+1} ${T.of} ${n}`:named(p,RD.at);$("rText").classList.toggle("on",RD.look.text);$("rText").setAttribute("aria-pressed",String(RD.look.text));$("rNight").classList.toggle("on",RD.look.night);$("sMinus").disabled=$("sPlus").disabled=!RD.look.text;ribbon();
 $("hitbar").classList.toggle("hide",!RD.hl);if(RD.hl){const k=RD.hits.findIndex(h=>h.i===RD.at);$("hitbar").innerHTML=`<button class="ib" id="hPrev" aria-label="${ES(T.prev)}">${icon(IC.prev)}</button><span>„${ES(RD.hl)}“ ${k>=0?k+1+"/"+RD.hits.length:RD.hits.length||""}</span><button class="ib" id="hNext" aria-label="${ES(T.next_r)}">${icon(IC.next)}</button><button class="ib" id="hEnd" aria-label="${ES(T.back)}">${icon(IC.close)}</button>`;
  $("hPrev").disabled=!RD.hits.some(h=>h.i<RD.at);$("hNext").disabled=!RD.hits.some(h=>h.i>RD.at);$("hPrev").onclick=()=>{const h=RD.hits.filter(h=>h.i<RD.at).pop();if(h)turnTo(h.i)};$("hNext").onclick=()=>{const h=RD.hits.find(h=>h.i>RD.at);if(h)turnTo(h.i)};$("hEnd").onclick=()=>{RD.hl="";RD.hits=[];fresh()}}}

/* ---- fingers: swipe to turn, two fingers or a double tap to look closer, a tap at the side turns, one in the middle shows or hides the bars */
const G={p:new Map(),axis:"",t:0,x:0,y:0,dx:0,pinch:null,edge:[true,true],tap:0,vy:0,ly:0,lt:0,run:0,hold:0};
const stage=$("stage");
stage.addEventListener("pointerdown",e=>{if(e.pointerType==="mouse"&&e.button)return;cancelAnimationFrame(G.run);G.p.set(e.pointerId,[e.clientX,e.clientY]);
 if(G.p.size===1){const[mx]=room(RD.slides.get(RD.at));Object.assign(G,{axis:"",t:e.timeStamp,x:e.clientX,y:e.clientY,ox:RD.x,oy:RD.y,dx:0,vy:0,ly:e.clientY,lt:e.timeStamp,edge:[RD.x>=mx-1,RD.x<=-mx+1]});try{if(!RD.look.text)stage.setPointerCapture(e.pointerId)}catch(_){}clearTimeout(G.hold);G.hold=setTimeout(()=>{if(!G.axis&&G.p.size===1)markBegin(e.clientX,e.clientY)},430)}
 else if(G.p.size===2&&!RD.look.text&&G.axis!=="mark"){clearTimeout(G.hold);if(G.axis==="turn")place(0,true);G.axis="pinch";const[a,b]=[...G.p.values()];G.pinch={d:Math.hypot(a[0]-b[0],a[1]-b[1])||1,z:RD.z,mx:(a[0]+b[0])/2,my:(a[1]+b[1])/2,x:RD.x,y:RD.y}}});
stage.addEventListener("pointermove",e=>{if(!G.p.has(e.pointerId))return;G.p.set(e.pointerId,[e.clientX,e.clientY]);if(G.axis==="mark")return markTo(e.clientX,e.clientY);
 if(G.axis==="pinch"){if(G.p.size<2)return;const[a,b]=[...G.p.values()],c=G.pinch,z=Math.min(5,Math.max(1,c.z*Math.hypot(a[0]-b[0],a[1]-b[1])/c.d)),mx=(a[0]+b[0])/2,my=(a[1]+b[1])/2,f=z/c.z,cx=innerWidth/2,cy=innerHeight/2;RD.z=z;RD.x=mx-cx-(c.mx-cx-c.x)*f;RD.y=my-cy-(c.my-cy-c.y)*f;draw();return}
 const dx=e.clientX-G.x,dy=e.clientY-G.y;if(!G.axis){if(Math.hypot(dx,dy)<9)return;clearTimeout(G.hold);const side=Math.abs(dx)>Math.abs(dy);G.axis=side&&(dx>0?G.edge[0]:G.edge[1])?"turn":RD.look.text?"none":"pan";if(G.axis!=="turn")$("rd").classList.add("bare")}
 if(G.axis==="turn"){const end=dx>0?RD.at===0:RD.at===RD.pages.length-1;G.dx=end?dx*.25:dx;place(G.dx,false)}
 else if(G.axis==="pan"){const dt=e.timeStamp-G.lt;if(dt>0)G.vy=.7*((e.clientY-G.ly)/dt)+.3*G.vy;G.ly=e.clientY;G.lt=e.timeStamp;RD.x=G.ox+dx;RD.y=G.oy+dy;draw()}});
function up(e,lost){if(!G.p.has(e.pointerId))return;G.p.delete(e.pointerId);clearTimeout(G.hold);if(G.axis==="mark"){if(!G.p.size){G.axis="";markEnd(lost)}return}if(G.axis==="pinch"){if(!G.p.size&&RD.z<1.05){home();RD.y=room(RD.slides.get(RD.at))[1];draw()}return}if(G.p.size)return;
 if(G.axis==="turn"){const v=G.dx/Math.max(1,e.timeStamp-G.t),far=Math.abs(G.dx)>innerWidth*.22||(Math.abs(v)>.35&&Math.abs(G.dx)>24);if(!lost&&far&&(RD.at-Math.sign(G.dx))>=0&&(RD.at-Math.sign(G.dx))<RD.pages.length){$("rd").classList.add("bare");turnTo(RD.at-Math.sign(G.dx))}else place(0,true);return}
 if(G.axis==="pan"){let v=G.vy*16;const go=()=>{v*=.94;RD.y+=v;draw();if(Math.abs(v)>.4)G.run=requestAnimationFrame(go)};if(e.timeStamp-G.lt<60)go();return}
 if(lost||G.axis||e.timeStamp-G.t>500)return;tapped(e.clientX,e.clientY,e.timeStamp)}
stage.addEventListener("pointerup",e=>up(e,false));stage.addEventListener("pointercancel",e=>up(e,true));
let tapT=0;
function tapped(x,y,t){if(MB.id)return markBar();const hit=markAt(x,y);if(hit)return markBar(hit);const side=x/innerWidth;if(RD.z===1&&(side<.2||side>.8)){$("rd").classList.add("bare");turnTo(RD.at+(side<.2?-1:1));return}
 if(!RD.look.text&&t-G.tap<300){clearTimeout(tapT);G.tap=0;const cx=innerWidth/2,cy=innerHeight/2;if(RD.z>1){home();RD.y=room(RD.slides.get(RD.at))[1]}else{RD.x=(x-cx)*-1.4;RD.y=(y-cy)*-1.4+RD.y*2.4;RD.z=2.4}draw();return}
 G.tap=t;clearTimeout(tapT);tapT=setTimeout(()=>$("rd").classList.toggle("bare"),RD.look.text?0:260)}
for(const n of["gesturestart","contextmenu"])$("rd").addEventListener(n,e=>e.preventDefault());
addEventListener("resize",()=>{if(!RD.open)return;home();for(const el of RD.slides.values())fit(el);RD.y=room(RD.slides.get(RD.at))[1];draw()});
addEventListener("keydown",e=>{if(!RD.open||!$("sheet").classList.contains("hide")||e.target.tagName==="INPUT")return;if(e.key==="b"||e.key==="B")$("rMark").click();else if(e.key==="ArrowRight"||e.key==="PageDown")turnTo(RD.at+1);else if(e.key==="ArrowLeft"||e.key==="PageUp")turnTo(RD.at-1);else if(e.key==="Escape")history.back()});

/* ---- the bars */
$("rBack").onclick=()=>history.back();
$("rNight").onclick=()=>{RD.look.night=!RD.look.night;$("rd").classList.toggle("night",RD.look.night);bars();keepLook()};
$("rAa").onclick=()=>{const h=$("sizes").classList.toggle("hide");$("rAa").setAttribute("aria-expanded",String(!h));$("rAa").classList.toggle("on",!h)};
$("rText").onclick=()=>{RD.look.text=!RD.look.text;fresh();keepLook()};
const sized=n=>{RD.look.size=Math.min(34,Math.max(13,RD.look.size+n));$("rd").style.setProperty("--fs",RD.look.size+"px");keepLook()};$("sMinus").onclick=()=>sized(-2);$("sPlus").onclick=()=>sized(2);
let bubT=0;
$("slide").oninput=()=>{const i=+$("slide").value,p=RD.pages[i];$("bub").classList.remove("hide");$("bubT").textContent=named(p,i);clearTimeout(bubT);bubT=setTimeout(()=>{$("bubI").src=pic(RD.name,p.key,160)},70)};
$("slide").onchange=()=>{clearTimeout(bubT);$("bub").classList.add("hide");turnTo(+$("slide").value,false)};
function sheet(head,body){$("sheet").innerHTML=`<div>${head}<button class="ib" id="shX" aria-label="${ES(T.back)}">${icon(IC.close)}</button></div><div id="list">${body}</div>`;$("sheet").classList.remove("hide");markBar();$("shX").onclick=()=>$("sheet").classList.add("hide")}
const goPos=pos=>{const i=RD.pages.findIndex(p=>p.pos===pos);$("sheet").classList.add("hide");if(i>=0)turnTo(i,false)};
/** The contents and what the reader put into the book, side by side in one sheet. */
$("rList").onclick=()=>listing(RD.list);
async function listing(what){RD.list=what;const mine=what==="marks";sheet(`<div class="seg" id="lsT"><button data-l="contents" class="${mine?"":"on"}">${ES(T.contents)}</button><button data-l="marks" class="${mine?"on":""}">${ES(T.marks)}${RD.marks.length?" "+RD.marks.length:""}</button></div>`,"");
 $("lsT").onclick=e=>{const b=e.target.closest("[data-l]");if(b)listing(b.dataset.l)};
 if(mine){const gone=new Set(),rows=RD.marks.slice(),draw1=()=>{$("list").innerHTML=rows.map((m,i)=>`<div class="mrow${gone.has(m.id)?" gone":""}"><button class="row1 lv" data-i="${i}">${m.kind==="page"?icon(IC.ribbon):`<i class="dot ${m.color}"></i>`}<span><q>${ES(m.text||T.bookmark)}</q>${m.note?`<em>${ES(m.note)}</em>`:""}</span><small>${ES(m.label||RD.pages.findIndex(p=>p.key===m.key)+1)}</small></button><button class="ib" data-x="${i}" aria-label="${ES(gone.has(m.id)?T.undo:T.remove)}">${icon(gone.has(m.id)?IC.undo:IC.trash)}</button></div>`).join("")||`<p class="none">${ES(T.no_marks)}</p>`};draw1();
  $("list").onclick=async e=>{const x=e.target.closest("[data-x]"),b=e.target.closest("[data-i]");if(x){const m=rows[+x.dataset.x],back=gone.has(m.id);if(await markDo({action:back?"restore":"remove",id:m.id})){back?gone.delete(m.id):gone.add(m.id);draw1()}return}
   if(b&&!gone.has(rows[+b.dataset.i].id)){const i=RD.pages.findIndex(p=>p.key===rows[+b.dataset.i].key);$("sheet").classList.add("hide");if(i>=0)turnTo(i,false)}};return}
 $("list").innerHTML=`<p class="none">${ES(T.loading)}</p>`;let rows=[];try{rows=(await ask("contents?b="+q1(RD.name))).filter(r=>r.pos)}catch(e){}if(RD.list!=="contents"||!$("lsT"))return;const here=RD.pages[RD.at].pos;let on=-1;rows.forEach((r,i)=>{if(r.pos<=here)on=i});
 $("list").innerHTML=rows.length?rows.map((r,i)=>`<button class="row1 lv" data-p="${r.pos}" style="padding-left:${4+(r.level-1)*16}px;${i===on?"font-weight:700":""}"><span>${ES(r.text)}</span><small>${ES(r.label)}</small></button>`).join(""):`<p class="none">${ES(T.no_contents)}</p>`;
 $("list").onclick=e=>{const b=e.target.closest("[data-p]");if(b)goPos(+b.dataset.p)};const c=$("list").children[on];if(c&&on>0)c.scrollIntoView({block:"center"})}
$("where").onclick=()=>{sheet(`<input id="gq" inputmode="text" enterkeyhint="go" autocomplete="off" placeholder="${ES(T.go_page)}" aria-label="${ES(T.go_page)}">`,"");$("gq").focus();
 $("gq").onkeydown=e=>{if(e.key!=="Enter")return;const q=$("gq").value.trim().toLowerCase();if(!q)return;let i=RD.pages.findIndex(p=>String(p.label||"").toLowerCase()===q);if(i<0&&!RD.pages.some(p=>p.label)&&/^\d+$/.test(q))i=Math.min(RD.pages.length,+q)-1;
  if(i<0){$("list").innerHTML=`<p class="none">${ES(T.no_hits)}</p>`;return}$("gq").blur();$("sheet").classList.add("hide");turnTo(i,false)}};
$("rFind").onclick=()=>{sheet(`<input id="fq" type="search" enterkeyhint="search" placeholder="${ES(T.find)}" aria-label="${ES(T.find)}" value="${ES(RD.hl)}">`,"");$("fq").focus();
 $("fq").onkeydown=async e=>{if(e.key!=="Enter")return;const q=$("fq").value.trim();if(q.length<2)return;$("fq").blur();$("list").innerHTML=`<p class="none">${ES(T.loading)}</p>`;let rows=[];try{rows=await ask(`find?b=${q1(RD.name)}&q=${q1(q)}`)}catch(e){}
  const hits=rows.map(r=>({i:RD.pages.findIndex(p=>p.key===r.key),n:r.count+r.tables+r.formulas})).filter(h=>h.i>=0).sort((a,b)=>a.i-b.i);if(!$("list"))return;
  $("list").innerHTML=hits.length?hits.map((h,k)=>`<button class="row1 lv" data-k="${k}"><span>${ES(named(RD.pages[h.i],h.i))}</span><small>${h.n}</small></button>`).join(""):`<p class="none">${ES(T.no_hits)}</p>`;
  $("list").onclick=e=>{const b=e.target.closest("[data-k]");if(!b)return;RD.hl=q;RD.hits=hits;RD.at=hits[+b.dataset.k].i;$("sheet").classList.add("hide");fresh();keep()}}};

/* ---- bookmarks and marked words: kept with the book on the computer, the same ones its reader shows. A finger that rests on a word marks it, moving on takes more. */
const MB={id:"",from:-1,to:-1,el:null};
async function loadMarks(){const name=RD.name;try{const d=await ask("marks?b="+q1(name));if(RD.open&&RD.name===name)gotMarks(d.marks)}catch(e){}}
function gotMarks(list){if(JSON.stringify(list)===JSON.stringify(RD.marks))return;RD.marks=list;for(const[i,el]of RD.slides)RD.look.text&&el.querySelector("article")?inkText(el,RD.pages[i]):inkPicture(el,RD.pages[i]);ribbon()}
/** Tells the computer; true when it is done. */
async function markDo(body){let c=0,d={};try{[c,d]=await post("/lib/mark",{book:RD.name,...body})}catch(e){}if(c===401){show(true);return null}if(c!==200){say(T.failed);return null}gotMarks(d.marks);return d.id}
const onPage=(p,kind)=>RD.marks.filter(m=>m.key===p.key&&m.kind===kind);
function ribbon(){const p=RD.pages[RD.at];if(!p)return;const on=onPage(p,"page").length>0,n=RD.pages.length;$("rMark").classList.toggle("on",on);$("rMark").setAttribute("aria-pressed",String(on));
 const at=new Map(RD.pages.map((x,i)=>[x.key,i])),h=[...new Set(RD.marks.map(m=>at.get(m.key)))].filter(i=>i>=0).map(i=>`<i style="left:calc(8px + (100% - 16px)*${n>1?i/(n-1):0})"></i>`).join("");if($("ticks").innerHTML!==h)$("ticks").innerHTML=h}
$("rMark").onclick=async()=>{const p=RD.pages[RD.at],had=onPage(p,"page")[0];if(navigator.vibrate)navigator.vibrate(12);await markDo(had?{action:"remove",id:had.id}:{action:"add",kind:"page",key:p.key})};
const bar1=(p,b,cls,id)=>{const g=p.geo||[1,1,0,0],m=document.createElement("u");m.className="mk "+cls;if(id)m.dataset.id=id;m.style.cssText=`left:${100*(g[2]+b[0]*g[0])}%;top:${100*(g[3]+b[1]*g[1])}%;width:${100*(b[2]-b[0])*g[0]}%;height:${100*(b[3]-b[1])*g[1]}%`;return m};
function inkPicture(el,p){const pg=el.querySelector(".pg");if(!pg)return;pg.querySelectorAll(".mk,.rib").forEach(x=>x.remove());for(const m of onPage(p,"text"))for(const b of m.boxes||[])pg.append(bar1(p,b,m.color+(m.note?" noted":""),m.id));if(onPage(p,"page").length){const s=document.createElement("s");s.className="rib";pg.append(s)}}
const bare=s=>s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,"");
/** The run of words that reads like `text`: line ends and hyphens of the print do not count. */
function runOf(ws,text,near){let all="";const at=[],want=bare(text);ws.forEach((w,i)=>{const s=bare(w);all+=s;for(let k=0;k<s.length;k++)at.push(i)});if(!want)return null;let best=null;for(let k=all.indexOf(want);k>=0;k=all.indexOf(want,k+1)){const r=[at[k],at[k+want.length-1]];if(!best||Math.abs(r[0]-near)<Math.abs(best[0]-near))best=r}return best}
function inkText(el,p){const all=[...el.querySelectorAll("article span")];if(!all.length)return;for(const s of all){s.classList.remove(...COLOURS,"noted");delete s.dataset.id}const ws=all.map(s=>s.textContent);
 for(const m of onPage(p,"text")){const r=runOf(ws,m.text,m.from);if(r)for(let i=r[0];i<=r[1];i++){all[i].classList.add(m.color);if(m.note)all[i].classList.add("noted");all[i].dataset.id=m.id}}
 el.querySelector("article").classList.toggle("ribbed",onPage(p,"page").length>0)}
async function wordsOf(p){let w=RD.words.get(p.key);if(!w){w=ask(`words?b=${q1(RD.name)}&k=${p.key}`).catch(()=>{RD.words.delete(p.key);return[]});RD.words.set(p.key,w);if(RD.words.size>6)RD.words.delete(RD.words.keys().next().value)}return w}
/** The word under (or, close to the text, next to) a place on the screen; -1: there is none. */
function wordAt(x,y,far){if(RD.look.text){const s=document.elementFromPoint(x,y),sp=s&&s.closest("article span");return sp?MB.all.indexOf(sp):-1}
 const pg=MB.el.querySelector(".pg"),r=pg.getBoundingClientRect(),g=RD.pages[RD.at].geo||[1,1,0,0],u=((x-r.left)/r.width-g[2])/g[0],v=((y-r.top)/r.height-g[3])/g[1];let best=-1,d=far?9:.02;
 MB.all.forEach((w,i)=>{const dx=Math.max(w[1]-u,0,u-w[3]),dy=Math.max(w[2]-v,0,v-w[4])*2.5,e=Math.hypot(dx,dy);if(e<d){d=e;best=i}});return best}
async function markBegin(x,y){const el=RD.slides.get(RD.at),p=RD.pages[RD.at];if(!el||MB.id)return;G.axis="mark";MB.el=el;MB.all=[];MB.from=MB.to=-1;clearTimeout(tapT);
 MB.all=RD.look.text&&el.querySelector("article")?[...el.querySelectorAll("article span")]:await wordsOf(p);if(G.axis!=="mark"||RD.pages[RD.at]!==p)return;MB.from=MB.to=wordAt(x,y,false);if(MB.from>=0&&navigator.vibrate)navigator.vibrate(15);markDraw()}
function markTo(x,y){if(MB.from<0)return;const i=wordAt(x,y,true);if(i>=0&&i!==MB.to){MB.to=i;markDraw()}}
function markDraw(){const a=Math.min(MB.from,MB.to),b=Math.max(MB.from,MB.to);if(RD.look.text&&MB.el.querySelector("article")){MB.all.forEach((s,i)=>s.classList.toggle("picked",a>=0&&i>=a&&i<=b));return}
 const pg=MB.el.querySelector(".pg"),p=RD.pages[RD.at];if(!pg)return;pg.querySelectorAll(".picked").forEach(x=>x.remove());if(a>=0)for(const w of MB.all.slice(a,b+1))pg.append(bar1(p,w.slice(1),"picked"))}
async function markEnd(lost){const a=Math.min(MB.from,MB.to),b=Math.max(MB.from,MB.to),p=RD.pages[RD.at],el=MB.el,text=RD.look.text&&el&&el.querySelector("article");if(a>=0&&!lost){
  const id=await markDo({action:"add",key:p.key,color:RD.colour,...(text?{text:MB.all.slice(a,b+1).map(s=>s.textContent).join(" "),near:a/MB.all.length}:{from:a,to:b})});if(id&&RD.open)markBar(id)}
 if(el){el.querySelectorAll("u.picked").forEach(x=>x.remove());el.querySelectorAll("span.picked").forEach(x=>x.classList.remove("picked"))}MB.from=MB.to=-1}
function markAt(x,y){const el=RD.slides.get(RD.at);if(!el)return"";if(RD.look.text){const s=document.elementFromPoint(x,y),sp=s&&s.closest("article [data-id]");return sp?sp.dataset.id:""}
 for(const m of el.querySelectorAll(".mk[data-id]")){const r=m.getBoundingClientRect();if(x>=r.left-4&&x<=r.right+4&&y>=r.top-4&&y<=r.bottom+4)return m.dataset.id}return""}
/** The little bar of one mark: its colour, a note, away with it. Without an id it closes (a note that was being typed is kept). */
function markBar(id=""){const old=RD.marks.find(m=>m.id===MB.id);if(old&&$("mkN").value.trim()!==(old.note||""))markDo({action:"set",id:old.id,note:$("mkN").value});MB.id=id;const m=RD.marks.find(x=>x.id===id);$("mkb").classList.toggle("hide",!m);if(!m){MB.id="";$("mkN").blur();return}
 $("mkC").innerHTML=COLOURS.map(c=>`<button class="dot ${c}${c===m.color?" on":""}" data-c="${c}" aria-label="${ES(T.colours[c])}" aria-pressed="${c===m.color}"></button>`).join("")+`<span class="sp"></span><button class="ib" data-del aria-label="${ES(T.remove)}">${icon(IC.trash)}</button><button class="ib" data-end aria-label="${ES(T.back)}">${icon(IC.close)}</button>`;$("mkN").value=m.note||""}
$("mkC").onclick=async e=>{const id=MB.id,c=e.target.closest("[data-c]");if(e.target.closest("[data-end]"))return markBar();if(e.target.closest("[data-del]")){$("mkN").value=(RD.marks.find(m=>m.id===id)||{}).note||"";markBar();return void markDo({action:"remove",id})}
 if(c){RD.colour=c.dataset.c;for(const b of $("mkC").querySelectorAll("[data-c]")){b.classList.toggle("on",b===c);b.setAttribute("aria-pressed",String(b===c))}await markDo({action:"set",id,color:RD.colour})}};
$("mkN").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();markBar()}};
stage.addEventListener("touchmove",e=>{if(G.axis==="mark"&&e.cancelable)e.preventDefault()},{passive:false});
if(window.visualViewport){const lift=()=>$("mkb").style.setProperty("--kb",Math.max(0,innerHeight-visualViewport.height-visualViewport.offsetTop)+"px");visualViewport.addEventListener("resize",lift);visualViewport.addEventListener("scroll",lift)}
tab("remote");
