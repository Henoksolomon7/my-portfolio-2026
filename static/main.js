/* ---------- Content from the database ---------- */
const res=await fetch(window.SLUG?`/api/portfolio/${encodeURIComponent(window.SLUG)}`:"/api/portfolio");
if(!res.ok){document.querySelector("h1").textContent=res.status===404?"This portfolio is not available.":"Content could not load. Refresh to try again.";throw new Error(res.status);}
const DATA=await res.json();
document.title=`${DATA.profile.fullName} | ${DATA.profile.title}`;
DATA.projects=DATA.projects.map(p=>({...p,c:DATA.categories.indexOf(p.category)}));
DATA.experience=DATA.experience.map(e=>[e.dates,e.role,e.summary]);
DATA.tools=DATA.tools.map(g=>[g.group,g.items.map(t=>[t.name,t.level])]);
DATA.services=DATA.services.map(s=>[s.icon,s.title,s.description]);
DATA.contacts=DATA.contacts.map(c=>[c.icon,c.label,c.value,c.url]);

/* ---------- Rendering ---------- */
const $=s=>document.querySelector(s), P=DATA.profile;
const esc=v=>String(v).replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`);
const fill=(sel,list,fn)=>$(sel).innerHTML=list.map(fn).join("");
const driveId=u=>(/drive\.google\.com\/file\/d\/([\w-]+)/.exec(u||"")||[])[1];
const ytId=u=>(/youtube\.com\/watch\?v=([\w-]{11})/.exec(u||"")||[])[1];
const embed=u=>driveId(u)||ytId(u);
const picture=u=>driveId(u)?`https://drive.google.com/thumbnail?id=${driveId(u)}&sz=w1000`:ytId(u)?`https://i.ytimg.com/vi/${ytId(u)}/hqdefault.jpg`:u;
const media=(url,c1="#ff5c35",c2="#2a1710")=>url?`<img class="media" src="${esc(picture(url))}" alt="" loading="lazy" referrerpolicy="no-referrer">`:`<span class="media" style="--c1:${esc(c1)};--c2:${esc(c2)}"></span>`;
const player=url=>driveId(url)?`<iframe class="media" src="https://drive.google.com/file/d/${driveId(url)}/preview" title="Video player" allow="autoplay; fullscreen" allowfullscreen></iframe>`:ytId(url)?`<iframe class="media" src="https://www.youtube-nocookie.com/embed/${ytId(url)}?rel=0&playsinline=1" title="Video player" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>`:`<video class="media" src="${esc(url)}" controls playsinline></video>`;

document.querySelectorAll("[data-bind]").forEach(el=>el.textContent=P[el.dataset.bind]);
$("h1").innerHTML=P.headline.split(" ").map(w=>`<span class="word">${esc(w)}</span>`).join(" ");
const links=[["home","Home"],["work","Work"],["about","About"],["skills","Tools & Skills"],["contact","Contact"]];
const navHTML=links.map(([id,t])=>`<a href="#${id}">${t}</a>`).join("");
$("#nav").innerHTML=navHTML+'<a class="btn primary" href="#contact">Let’s Work Together</a>';
$("#footNav").innerHTML=navHTML;
$("#reel").innerHTML=(P.reelUrl&&!embed(P.reelUrl)?`<video class="media" src="${esc(P.reelUrl)}" autoplay muted loop playsinline></video>`:media(P.reelUrl||""))+'<button class="play" aria-label="Play showreel"><i data-lucide="play"></i></button>';
$("#photo").innerHTML=media(P.photo,"#5a2a1e","#242424")+(P.photo?"":"<span>Your photograph</span>");
fill("#facts",[["Experience",P.years],["Location",P.location],["Languages",P.languages]],([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`);
fill("#experience",DATA.experience,([d,r,t])=>`<div><p>${esc(d)}</p><div><h3>${esc(r)}</h3><p>${esc(t)}</p></div></div>`);
fill("#tools",DATA.tools,([g,l])=>`<div><h3>${esc(g)}</h3><div class="chips">${l.map(([n,v])=>`<div class="chip">${esc(n)}<meter min="0" max="100" value="${+v}" aria-label="${esc(n)} skill level"></meter></div>`).join("")}</div></div>`);
fill("#serviceList",DATA.services,([i,t,d])=>`<article><i data-lucide="${esc(i)}"></i><h3>${esc(t)}</h3><p>${esc(d)}</p></article>`);
fill("#types",DATA.services,s=>`<option>${esc(s[1])}</option>`);
fill("#contacts",DATA.contacts,([i,k,v,h])=>`<li><i data-lucide="${i}"></i><a href="${esc(h)}">${k}: ${esc(v)}</a></li>`);
fill("#social",DATA.contacts.slice(2,5),([i,k,,h])=>`<a class="btn" href="${esc(h)}" aria-label="${k}"><i data-lucide="${i}"></i></a>`);
if(DATA.site){
  document.querySelectorAll("[data-site]").forEach(el=>el.textContent=DATA.site[el.dataset.site]);
  fill("#budgets",DATA.site.budgets,b=>`<option>${esc(b)}</option>`);
}
$("#year").textContent=new Date().getFullYear();

/* ---------- Portfolio filters and modal ---------- */
const motion=window.gsap&&!matchMedia("(prefers-reduced-motion: reduce)").matches;
function showProjects(filter=-1){
  fill("#grid",DATA.projects.map((p,i)=>[p,i]).filter(([p])=>filter<0||p.c===filter),([p,i])=>
    `<button class="card ${p.category==="Short-form Videos"?"short":""}" data-i="${i}"><span class="thumb">${media(p.thumbnail||(embed(p.video)?p.video:""),p.c1,p.c2)}<span class="over"><span>${esc(p.description)}</span><i data-lucide="play"></i></span></span><h3>${esc(p.title)}</h3><span class="meta"><span>${esc(DATA.categories[p.c])}</span><span>${+p.year}</span></span></button>`);
  window.lucide?.createIcons();
  if(motion){gsap.from(".card",{opacity:0,y:30,stagger:.08,duration:.6});window.ScrollTrigger&&ScrollTrigger.refresh();}
}
fill("#filters",["All Projects",...DATA.categories],(c,i)=>`<button class="btn" data-f="${i-1}" aria-pressed="${!i}">${esc(c)}</button>`);
$("#filters").onclick=e=>{
  const b=e.target.closest("button");if(!b)return;
  [...$("#filters").children].forEach(x=>x.setAttribute("aria-pressed",x===b));
  showProjects(+b.dataset.f);
};
function openModal(title,text,url,short){
  $("#mBody").innerHTML=`<div class="screen ${short?"short":""}">${url?player(url):media("")+"<span>Video coming soon</span>"}</div><h3 id="mTitle">${esc(title)}</h3><p>${esc(text)}</p>`;
  $("#modal").showModal();
}
$("#grid").onclick=e=>{const c=e.target.closest(".card");if(c){const p=DATA.projects[c.dataset.i];openModal(p.title,`${p.description} Tools used: ${p.tools}.`,p.video,p.category==="Short-form Videos");}};
$("#reel .play").onclick=()=>openModal("Showreel","A selection of recent edits and motion work.",P.reelUrl);
$("#close").onclick=()=>$("#modal").close();
$("#modal").addEventListener("close",()=>$("#mBody").innerHTML="");

/* ---------- CV, form, menu ---------- */
$("#cv").onclick=e=>P.cvUrl?location.assign(P.cvUrl):e.currentTarget.textContent="CV not added yet";
$("#form").onsubmit=async e=>{
  e.preventDefault();
  const form=e.target,out=$("#formStatus"),btn=form.querySelector("button");
  btn.disabled=true;out.textContent="Sending…";
  try{
    const r=await fetch("/api/inquiries",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...Object.fromEntries(new FormData(form)),slug:window.SLUG||""})});
    if(!r.ok)throw 0;
    form.reset();out.textContent="Inquiry sent.";
  }catch{out.textContent="Your inquiry was not sent. Check the fields and try again.";}
  btn.disabled=false;
};
const setMenu=open=>{$("#nav").classList.toggle("open",open);$("#menu").setAttribute("aria-expanded",open);};
$("#menu").onclick=()=>setMenu(!$("#nav").classList.contains("open"));
showProjects();

/* ---------- Animation ---------- */
if(motion&&window.ScrollTrigger&&window.ScrollToPlugin){
  gsap.registerPlugin(ScrollTrigger,ScrollToPlugin);
  gsap.from(".word",{yPercent:60,opacity:0,stagger:.09,duration:.9,ease:"power4.out"});
  gsap.to(".track s",{left:"100%",duration:9,ease:"none",repeat:-1});
  gsap.to("#reel .media",{yPercent:6,ease:"none",scrollTrigger:{trigger:"#reel",scrub:true}});
  gsap.utils.toArray("h2").forEach(h=>gsap.from(h,{opacity:0,y:50,duration:.8,scrollTrigger:{trigger:h,start:"top 88%"}}));
}
document.addEventListener("click",e=>{
  const a=e.target.closest('a[href^="#"]');if(!a)return;
  const target=$(a.getAttribute("href"));if(!target)return;
  e.preventDefault();setMenu(false);
  const y=target.getBoundingClientRect().top+scrollY-70;
  motion&&window.ScrollToPlugin?gsap.to(window,{scrollTo:y,duration:.9,ease:"power3.inOut"}):scrollTo(0,y);
});
