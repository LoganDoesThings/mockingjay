"use strict";
const $=s=>document.querySelector(s);
const token=$('meta[name="mockingjay-token"]').content;
let history=[],offset=0,sourceID="",sourceOffset=0,sourceTotal=0,busy=false,loaded=0;
function element(tag,text,className){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e}
function note(text){$("#notice").textContent=text}
async function api(path,data={}){
  const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-Mockingjay-Token":token},body:JSON.stringify(data),cache:"no-store"});
  const d=await r.json();if(!r.ok)throw new Error(d.error||"Request failed.");return d;
}
async function refresh(){
  try{const v=await api("status");$("#model").textContent=v.model;$("#system-model").textContent=v.model;
  $("#source-count").textContent=v.sources.toLocaleString();$("#chunk-count").textContent=v.chunks.toLocaleString();$("#approved-count").textContent=v.reviewed.toLocaleString();$("#index-count").textContent=v.indexed.toLocaleString();
  $("#system-search").textContent=v.search_configured?"Configured — explicit only":"Not configured";$("#search-service").textContent=v.search_configured?"Search service configured. Queries may be forwarded to external engines.":"Set MOCKINGJAY_SEARCH_URL to a locally running SearXNG service, then restart.";$("#research-send").disabled=!v.search_configured;$("#cloud-status").textContent=v.cloud_configured?"Configured — explicit only":"Not configured";$("#semantic-status").textContent=v.semantic?"Enabled · "+v.indexed+" indexed":"Keyword retrieval";
  const c=$("#categories");c.replaceChildren();for(const row of v.categories){const line=element("div",undefined,"setting");line.append(element("span",row.category),element("b",row.sources+" sources · "+row.reviewed+" approved"));c.append(line)}if(!v.categories.length)c.append(element("p","No imported collections yet.","muted"));
  }catch(e){note(e.message)}
}
function navigate(page){
  document.querySelectorAll(".page").forEach(x=>x.classList.toggle("active",x.id===page));document.querySelectorAll(".nav").forEach(x=>x.classList.toggle("active",x.dataset.page===page));
  $("#location").textContent={chat:"Conversation",memory:"Memory library",research:"Web research",system:"System"}[page];if(page==="memory"){offset=0;loadMemories()}refresh()
}
document.querySelectorAll(".nav").forEach(x=>x.addEventListener("click",()=>navigate(x.dataset.page)));
function bubble(role,text,refs=[]){
  const welcome=$(".welcome");if(welcome)welcome.remove();const b=element("div",undefined,"bubble "+(role==="You"?"user":"assistant"));b.append(element("span",role,"speaker"),element("div",text));
  if(refs.length){const p=element("div","Retrieved local sources:","refs");for(const r of refs)p.append(element("div","[M:"+r.id+"] "+r.title+" · "+(r.date||"undated")));b.append(p)}
  $("#messages").append(b);$("#messages").scrollTop=$("#messages").scrollHeight
}
document.querySelectorAll(".suggestions button").forEach(x=>x.addEventListener("click",()=>{$("#prompt").value=x.textContent;$("#prompt").focus()}));
document.querySelectorAll('input[name="mode"]').forEach(x=>x.addEventListener("change",()=>{$("#route-note").textContent=x.value==="cloud"?"Only the confirmed prompt is sent to the provider.":"Uses approved memories locally."}));
$("#clear-chat").addEventListener("click",()=>{if(busy)return;history=[];$("#messages").replaceChildren(element("div","New conversation. What would you like to work on?","welcome"));note("Conversation cleared.")});
$("#chat-form").addEventListener("submit",async e=>{
 e.preventDefault();if(busy)return;const prompt=$("#prompt").value.trim();if(!prompt)return;const mode=$('input[name="mode"]:checked').value;
 if(mode==="cloud"&&!confirm("Send only this prompt to your configured cloud provider? Do not include private information."))return;
 busy=true;$("#send").disabled=true;$("#clear-chat").disabled=true;$("#prompt").value="";bubble("You",prompt);note("Mockingjay is thinking…");
 try{const d=await api(mode==="cloud"?"cloud":"chat",mode==="cloud"?{prompt,confirmed:true}:{prompt,history:history.slice(-6)});bubble(mode==="cloud"?"Mockingjay · cloud":"Mockingjay",d.answer,d.sources);if(mode==="local"){history.push({role:"user",content:prompt},{role:"assistant",content:d.answer.slice(0,6000)});history=history.slice(-6)}note(mode==="cloud"?"Cloud response received.":"Local response received.")}
 catch(e){bubble("System",e.message);note("No automatic cloud fallback was used.")}
 finally{busy=false;$("#send").disabled=false;$("#clear-chat").disabled=false;$("#prompt").focus()}
});
async function loadMemories(){
 const list=$("#memory-list");list.replaceChildren(element("p","Loading…","muted"));
 const q=$("#search-query").value.trim(),mode=$("#search-mode").value,c=$("#candidate-only").checked;
 try{const d=mode==="content"&&q?await api("search",{query:q,candidates:c}):await api("sources",{query:q,offset,candidates:c});let rows=d.rows;
 if(mode==="content"&&q){const uniq=new Map();for(const r of rows){if(!uniq.has(r.source_id))uniq.set(r.source_id,r)}rows=[...uniq.values()];if(c)rows=rows.filter(r=>!r.reviewed)}
 loaded=rows.length;list.replaceChildren();
 for(const r of rows){const b=element("button",undefined,"memory-row");const title=element("div");title.append(element("strong",r.title),element("small",[r.category,r.date||"Undated",r.chunks? r.chunks+" chunks":r.text?.slice(0,100)].filter(Boolean).join(" · ")));const yes=r.chunks?r.approved===r.chunks:!!r.reviewed;b.append(title,element("span",yes?"Approved":"Candidate","state"+(yes?" approved":"")));b.addEventListener("click",()=>openSource(r.source_id));list.append(b)}
 if(!rows.length)list.append(element("p","No matching sources. Import a private JSONL file using the CLI, or add a memory.","muted"));
 $("#page-label").textContent=mode==="content"&&q?loaded+" matching sources":"Page "+(Math.floor(offset/30)+1);
 $("#previous").disabled=offset===0||mode==="content";$("#next").disabled=loaded<30||mode==="content";
 }catch(e){list.replaceChildren(element("p",e.message,"muted"))}
}
$("#search-form").addEventListener("submit",e=>{e.preventDefault();offset=0;loadMemories()});$("#previous").addEventListener("click",()=>{offset=Math.max(0,offset-30);loadMemories()});$("#next").addEventListener("click",()=>{offset+=30;loadMemories()});
async function openSource(id,reset=true){
 if(reset){sourceID=id;sourceOffset=0}
 try{const d=await api("source",{source_id:sourceID,offset:sourceOffset});const rs=d.rows;if(!rs.length){sourceOffset=Math.max(0,sourceOffset-30);$("#source-next").disabled=true;note("No more chunks.");return}
 sourceTotal=rs.length;$("#source-title").textContent=rs[0].title;$("#source-info").textContent=[rs[0].source,rs[0].attribution,rs[0].date||"Undated",rs[0].source_id].join(" · ");$("#source-body").replaceChildren();
 for(const r of rs){const c=element("div",undefined,"chunk");c.append(element("small","[M:"+r.id+"] · "+(r.reviewed?"Approved":"Candidate")),element("div",r.text));$("#source-body").append(c)}
 $("#source-prev").disabled=sourceOffset===0;$("#source-next").disabled=sourceTotal<30;$("#approve-source").disabled=rs.every(r=>r.reviewed);
 if(!$("#source-dialog").open)$("#source-dialog").showModal()
 }catch(e){note(e.message)}
}
$("#source-prev").addEventListener("click",()=>{sourceOffset=Math.max(0,sourceOffset-30);openSource(sourceID,false)});$("#source-next").addEventListener("click",()=>{sourceOffset+=30;openSource(sourceID,false)});
async function changeSource(action){const msg=action==="approve"?"Approve the entire source for local AI retrieval? Review all pages and authorship first.":"Remove the entire source and its index from local memory? Original archives and backups remain.";if(!confirm(msg))return;try{const d=await api(action,{source_id:sourceID,confirmed:true});$("#source-dialog").close();note(d.changed+" chunks "+(action==="approve"?"approved.":"removed."));refresh();loadMemories()}catch(e){note(e.message)}}
$("#approve-source").addEventListener("click",()=>changeSource("approve"));$("#forget-source").addEventListener("click",()=>changeSource("forget"));
document.querySelectorAll("[data-close]").forEach(b=>b.addEventListener("click",()=>$("#"+b.dataset.close).close()));
$("#remember-open").addEventListener("click",()=>$("#remember-dialog").showModal());
$("#remember-form").addEventListener("submit",async e=>{e.preventDefault();try{const d=await api("remember",{title:$("#memory-title").value,text:$("#memory-text").value});$("#remember-dialog").close();e.target.reset();note(d.changed+" memory chunks saved.");refresh();loadMemories()}catch(e){note(e.message)}});
refresh();

$("#research-form").addEventListener("submit",async e=>{e.preventDefault();const query=$("#research-query").value.trim();if(!query||!confirm("Send these exact search terms to your configured search service? Search engines may receive them."))return;const target=$("#research-list");target.replaceChildren(element("p","Searching…","muted"));$("#research-send").disabled=true;try{const d=await api("research",{query,confirmed:true});target.replaceChildren();d.rows.forEach((r,i)=>{const b=element("div",undefined,"result");const u=new URL(r.url);if(!["https:","http:"].includes(u.protocol))return;const a=element("a","[W:"+ (i+1) +"] "+r.title);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";b.append(a,element("p",r.snippet),element("small",r.url));target.append(b)});if(!d.rows.length)target.append(element("p","No results returned.","muted"));}catch(e){target.replaceChildren(element("p",e.message,"muted"))}finally{$("#research-send").disabled=false}});
