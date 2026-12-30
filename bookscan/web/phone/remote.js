// The Companion page: the code, the look at the computer once a second, and the remote. The library and the reader are in phone.js, which comes after this file.
const $=i=>document.getElementById(i);let T=L.en,curLang="",S={},lastCaps=-1,wake=null;
/** The last capture: its photo and its straightened pages; `held`: a finger lies on the picture and wants to see the other one. */
const SH={id:null,sig:"",held:false,timer:0,known:false};
const BIG=()=>Math.min(screen.width,screen.height)>=600?"big_l":"big_s";
const ACTS={trigger:"next",undo:"undo",retake:"retake",newdoc:"newdoc",page_prev:"prev",page_next:"next_r",page_prev10:"prev10",page_next10:"next10",page_first:"first",page_last:"last",loupe:"loupe",scroll_up:"up",scroll_down:"down",scroll_top:"top",scroll_end:"end",raw_toggle:"raw",size_cycle:"size"};
const PATHS={trigger:"M4 8h3l1.5-2.5h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1zM12 9.8a3.4 3.4 0 1 1 0 6.8 3.4 3.4 0 0 1 0-6.8z",undo:"M9 7L4 12l5 5M4 12h10a5 5 0 0 1 0 10h-1",retake:"M20 11a8 8 0 1 0-2 6M20 5v6h-6",newdoc:"M6 3h8l4 4v14H6zM12 10.500v7M8.500 14h7",pause:"M8.500 5v14M15.500 5v14",resume:"M8 5l11 7-11 7z",
 page_prev:"M15 5l-7 7 7 7",page_next:"M9 5l7 7-7 7",page_first:"M18 6l-6 6 6 6M7 6v12",page_last:"M6 6l6 6-6 6M17 6v12",page_prev10:"M12 6l-6 6 6 6M19 6l-6 6 6 6",page_next10:"M12 6l6 6-6 6M5 6l6 6-6 6",loupe:"M10.500 4a6.500 6.500 0 1 1 0 13 6.500 6.500 0 0 1 0-13zM15.500 15.500L20 20M10.500 8v5M8 10.500h5",single:"M12 6v14M12 6C9 4 6 4 3 5v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1z",
 scroll_up:"M5 15l7-7 7 7",scroll_down:"M5 9l7 7 7-7",scroll_top:"M6 14l6-6 6 6M6 4h12",scroll_end:"M6 10l6 6 6-6M6 20h12",raw_toggle:"M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4",size_cycle:"M4 4h7v7H4zM15 4h5v5h-5zM15 13h5v7h-5zM4 15h7v5H4z",look:"M4 4h16v7H4zM4 15h7v5H4zM15 15h5v5h-5z"};
const draw_=d=>`<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
function face(id,text,path){const h=draw_(PATHS[path||id])+`<span>${ES(text)}</span>`,b=$(id);if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h}}
function setLang(code){const c=(code||navigator.language||"en").slice(0,2);if(c===curLang)return;curLang=c;T=L[c]||L.en;document.documentElement.lang=L[c]?c:"en";labels()}
function labels(){$("beta").textContent="Companion · "+T.beta;$("lc").textContent=T.code;$("go").textContent=T.go;$("calm").setAttribute("aria-label",T.calm);
 for(const k in ACTS)face(k,T[ACTS[k]]);$("shift").textContent=T.shift;$("more").textContent=T.more;$("hint").textContent=T.hold;$("wait").textContent=T.not_flat;
 const[ph,fl]=$("kind").children,[au,ma]=$("auto").children;ph.textContent=T.photo;fl.textContent=T.flat;au.textContent=T.auto;ma.textContent=T.manual;
 $("look").innerHTML=draw_(PATHS.look);$("look").setAttribute("aria-label",T.large);$("look").title=T.large;libLabels();if(S&&S.layout)paint(S)}
async function post(path,body){const r=await fetch(path,{method:"POST",headers:{"X-JBS":"1","Content-Type":"application/json"},body:JSON.stringify(body||{})});return[r.status,await r.json().catch(()=>({}))]}
let sayT=0;function say(text){$("say").textContent=text;$("say").classList.remove("hide");clearTimeout(sayT);sayT=setTimeout(()=>$("say").classList.add("hide"),2600)}
function show(login){document.body.classList.toggle("locked",login);$("login").classList.toggle("hide",!login);$("main").classList.toggle("hide",login||LIB.tab!=="remote");$("lib").classList.toggle("hide",login||LIB.tab!=="lib");$("look").classList.toggle("hide",LIB.tab!=="remote")}
/** The look somebody chose on this kind of device: large buttons or not, the photo or the pages. It is kept on the computer. */
function looks(){const big=!!RD.look[BIG()];document.body.classList.toggle("simple",big);$("look").setAttribute("aria-pressed",String(big))}
let lookAsked=false;async function askLook(){if(lookAsked)return;lookAsked=true;try{Object.assign(RD.look,await ask("look"));looks();shotView()}catch(e){lookAsked=false}}

const SCAN_BTNS=["trigger","undo","retake","pause","mode","newdoc"];
function paint(s){S=s;show(false);setLang(s.lang);askLook();const mode=s.layout||(s.running?"scan":"other"),run=!!s.running,on=mode==="scan",own=mode==="read"||mode==="pages";$("proj").textContent=run?s.project.replace(/_/g," "):(s.view&&T.views[s.view]||"");
 document.body.classList.toggle("scan",!own);document.body.classList.toggle("live",on);
 $("lay-scan").classList.toggle("hide",own);$("lay-read").classList.toggle("hide",mode!=="read");$("lay-pages").classList.toggle("hide",mode!=="pages");$("lay-scan").classList.toggle("ghost",!on);
 let big="",sub="",cls="";
 if(on){big=s.paused?T.paused:s.pages+" "+T.pages;sub=[s.status,(s.hints||[])[0]].filter(Boolean).join(" · ");cls=(s.error||s.level==="bad")?"bad":(s.paused||s.level==="warn"||(s.hints&&s.hints.length))?"warn":"ok"}
 else if(mode==="read"){const r=s.reader||{};big=r.total?(r.at+1)+" "+T.of+" "+r.total:T.reading;sub=r.total?T.page+" "+(r.label||r.at+1):""}
 else if(mode==="pages"){big=T.views.pages;sub=""}
 else if(mode==="scan_idle"){big=T.none;sub=T.scan_idle}
 else {big=s.computer?T.none:T.closed;sub=s.computer?T.other.replace("{view}",T.views[s.view]||s.view||"-"):""}
 $("big").textContent=big;$("sub").textContent=sub;$("st").className=cls;if(!on&&!own){$("idleB").textContent=mode==="scan_idle"?sub:big;$("idleS").textContent=mode==="scan_idle"?"":sub}
 // the scan buttons keep their places; in other views they stay but are greyed
 face("pause",s.paused?T.resume:T.pause,s.paused?"resume":"pause");$("mode").textContent=s.mode==="auto"?T.manual:T.auto;for(const b of $("auto").children){const y=on&&b.dataset.m==="mode_"+s.mode;b.classList.toggle("on",y);b.setAttribute("aria-pressed",String(y));b.disabled=!on}
 for(const k of SCAN_BTNS)$(k).disabled=!on;if(on)$("undo").disabled=$("retake").disabled=!(s.captures>0);$("shift").classList.toggle("hide",!on||!s.shift);document.body.classList.toggle("turning",on&&!!s.shift);
 const r=s.reader||{},first=!!r.total&&r.at<=0,last=!!r.total&&r.at>=r.total-1;face("single",r.single?T.spread:T.single);$("loupe").classList.toggle("on",!!r.loupe);
 for(const k of["page_prev","page_prev10","page_first"])$(k).disabled=first;for(const k of["page_next","page_next10","page_last"])$(k).disabled=last;
 const c=s.calm,cb=$("calm");cb.classList.toggle("hide",!c||own);
 if(c){const pos=m=>Math.min(1,Math.log1p(Math.max(0,m))/Math.log1p(c.on*2.2));cb.style.setProperty("--a",(100*pos(c.off))+"%");cb.style.setProperty("--bb",(100*pos(c.on))+"%");cb.style.setProperty("--p",(100*pos(c.m))+"%")}
 const j=s.job,jb=$("job");jb.classList.toggle("hide",!j);if(j)jb.firstChild.style.setProperty("--w",j.pct+"%");
 if(run&&lastCaps>=0&&s.captures>lastCaps&&navigator.vibrate)navigator.vibrate(60);lastCaps=run?s.captures:-1;shot(s);libState(s)}

/* ---- the last capture */
function shot(s){const id=s.running&&s.last||null;
 if(id!==SH.id){SH.id=id;SH.sig="";SH.held=false;$("flats").innerHTML="";if(id)$("last").src="/last.jpg?"+id;else $("last").removeAttribute("src")}
 const made=(id&&s.shot&&s.shot.id===id?s.shot.pages:[]).filter(p=>p.made),sig=made.map(p=>p.key+p.made).join();
 if(id&&sig!==SH.sig){SH.sig=sig;$("flats").innerHTML=made.map(p=>`<img alt="${ES(p.label?T.page+" "+p.label:T.flat)}" src="${pic(s.project,p.key,800)}&v=${p.made}">`).join("")}
 shotView()}
function shotView(){const box=$("shot"),flat=!!RD.look.flat!==SH.held,there=!!$("flats").children.length;
 box.dataset.v=!SH.id?(S.running?"none":"idle"):!flat?"photo":there?"flat":SH.held?"wait":"photo";                 // (not straightened yet: the photo stands there until the pages come)
 $("kind").classList.toggle("hide",!SH.id);[...$("kind").children].forEach((b,i)=>{const y=!!i===!!RD.look.flat;b.classList.toggle("on",y);b.setAttribute("aria-pressed",String(y))});$("hint").classList.toggle("hide",!SH.id||SH.known);box.classList.toggle("held",SH.held)}
$("last").onload=$("last").onerror=e=>e.target.classList.toggle("gone",e.type==="error");
{const box=$("shot"),lift=()=>{clearTimeout(SH.timer);if(SH.held){SH.held=false;shotView()}};
 box.addEventListener("pointerdown",e=>{if(!SH.id||e.button||e.target.closest("button"))return;clearTimeout(SH.timer);SH.timer=setTimeout(()=>{SH.held=SH.known=true;if(navigator.vibrate)navigator.vibrate(12);shotView()},170);try{box.setPointerCapture(e.pointerId)}catch(_){}});
 for(const n of["pointerup","pointercancel","lostpointercapture"])box.addEventListener(n,lift);box.addEventListener("contextmenu",e=>e.preventDefault())}
$("kind").onclick=e=>{const b=e.target.closest("[data-f]");if(!b)return;RD.look.flat=b.dataset.f==="1";shotView();keepLook()};
$("look").onclick=()=>{RD.look[BIG()]=!RD.look[BIG()];looks();keepLook()};
$("more").onclick=()=>{const f=$("lay-scan").classList.toggle("flip");$("more").setAttribute("aria-pressed",String(f))};

let fails=0;
function bye(closing){$("byeT").textContent=closing?T.closing:T.bye;$("byeP").textContent=T.byehint;$("byeS").textContent=T.retry;$("bye").classList.remove("hide")}
async function poll(){try{const r=await fetch("/state");fails=0;$("bye").classList.add("hide");if(r.status===401){lookAsked=false;show(true);return}const d=await r.json();if(d.closing){paint(d);bye(true);return}paint(d)}catch(e){fails++;$("sub").textContent="...";if(fails>=3)bye(false)}}
async function act(a){let c=0,d={};try{[c,d]=await post("/do",{action:a})}catch(e){}if(c===401){show(true);return}if(d.layout!==undefined||d.running!==undefined)paint(d);else say(T.failed)}
for(const k of[...Object.keys(ACTS),"single"])$(k).onclick=()=>act(k);
$("shift").onclick=()=>act("skip_shift");$("auto").onclick=e=>{const b=e.target.closest("[data-m]");if(b&&!b.classList.contains("on"))act(b.dataset.m)};
$("pause").onclick=()=>act(S.paused?"resume":"pause");$("mode").onclick=()=>act(S.mode==="auto"?"mode_manual":"mode_auto");
$("go").onclick=async()=>{let c=0,d={};try{[c,d]=await post("/login",{pin:$("pin").value})}catch(e){}if(c===200){$("err").textContent="";$("pin").value="";$("pin").blur();poll()}else $("err").textContent=c===401?T.wrong:(d.error||T.failed)};
$("pin").onkeydown=e=>{if(e.key==="Enter")$("go").click()};
async function keepAwake(){try{if("wakeLock" in navigator)wake=await navigator.wakeLock.request("screen")}catch(e){}}
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"){keepAwake();poll()}});
