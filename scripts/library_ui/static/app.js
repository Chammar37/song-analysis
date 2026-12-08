const $=s=>document.querySelector(s), audio=$('#audio');
let catalog={items:[],songs:[],reviews:[],counts:{}}, collection='sounds', category='', selected=null, filtered=[], info=null, requestId=0, shown=0;
let applyingLocation=false, activeSection='', activeReview='';
let favorites=new Set();try{favorites=new Set(JSON.parse(localStorage.getItem('studio-favorites')||'[]'))}catch{}
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shortCat=c=>c.split('/').at(-1);
const fmt=n=>Number.isFinite(n)?`${Math.floor(n/60)}:${String(Math.floor(n%60)).padStart(2,'0')}`:'—';
const label=i=>i.label.replace(/\s*[-–—]?\s*Estimated Stem(?: Excerpt)?/i,'').trim();
const source=i=>`${i.artist==='Unknown artist'?'Your recording':i.artist} · ${i.title}`;
const toast=msg=>{const t=$('#toast');t.textContent=msg;t.style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.style.display='none',4000)};
async function json(url,options){const response=await fetch(url,options);const data=await response.json();if(!response.ok)throw Error(data.error||'Could not read library');return data}
function writeLocation(){
 if(applyingLocation)return;
 const params=new URLSearchParams({view:collection});
 const values={song:$('#songFilter').value,category,q:$('#search').value,sort:$('#sort').value==='recent'?'':$('#sort').value,item:selected&&(selected.collection===collection||(collection==='favorites'&&favorites.has(selected.id)))?selected.id:'',section:collection==='chords'?'':activeSection,review:collection==='chords'?activeReview:''};
 for(const [key,value] of Object.entries(values))if(value)params.set(key,value);
 history.replaceState(null,'','#'+params.toString());
}
function applyLocation(){
 const params=new URLSearchParams(location.hash.slice(1));
 const linkedItem=catalog.items.find(i=>i.id===params.get('item'));
 applyingLocation=true;
 const view=params.get('view')||linkedItem?.collection||'sounds';
 collection=['ideas','sounds','songs','stems','chords','packs','favorites'].includes(view)?view:'sounds';
 activeReview=catalog.reviews.some(r=>r.id===params.get('review'))?params.get('review'):'';
 category=params.get('category')||'';
 $('#search').value=params.get('q')||'';
 $('#sort').value=['name','artist'].includes(params.get('sort'))?params.get('sort'):'recent';
 $('#songFilter').value=params.get('song')||'';
 nav();
 if(![...$('#categoryFilter').options].some(o=>o.value===category))category='';
 activeSection=['notes','processing','waveform'].includes(params.get('section'))?params.get('section'):'';
 render(false);
 if(collection==='chords'){
  clearSelection();
  if(activeReview)document.getElementById('review-'+activeReview)?.scrollIntoView({block:'nearest'});
  applyingLocation=false;writeLocation();return;
 }
 const target=linkedItem&&filtered.some(i=>i.id===linkedItem.id)?linkedItem:filtered[0];
 if(target)selectItem(target);
 else clearSelection();
 const index=target?filtered.findIndex(i=>i.id===target.id):-1;
 while(index>=shown)appendRows();
 const section=activeSection==='notes'?$('#notes'):activeSection==='processing'?$('#processing'):activeSection==='waveform'?$('.wave-box'):null;
 if(section){if(section.tagName==='DETAILS')section.open=true;section.scrollIntoView({block:'nearest'})}
 else if(linkedItem)document.querySelector(`#rows tr[data-id="${linkedItem.id}"]`)?.scrollIntoView({block:'nearest'});
 applyingLocation=false;
 writeLocation();
 if(params.has('item')&&!linkedItem)toast('Linked file is no longer in the library.');
}
function clearSelection(){
 requestId++;selected=null;info=null;audio.pause();audio.removeAttribute('src');audio.load();
 $('#details').textContent='Select a file.';$('#playerName').textContent='No file selected';$('#playerSource').textContent='';$('#currentTime').textContent='0:00';$('#totalTime').textContent='0:00';$('#seek').value=0;
}
function nav(){
 $('#collections').innerHTML=[['ideas','My Ideas'],['sounds','Sounds'],['songs','Songs'],['stems','Stems'],['chords','Chord Reviews'],['packs','Packs'],['favorites','Favorites']].map(([key,name])=>`<button class="nav-item ${collection===key?'active':''}" data-collection="${key}" aria-pressed="${collection===key}">${name}<span class="count">${key==='favorites'?favorites.size:key==='chords'?catalog.reviews.length:catalog.counts[key]||0}</span></button>`).join('');
 const available=catalog.items.filter(i=>collection==='favorites'?favorites.has(i.id):i.collection===collection);
 const categories=[...new Set(available.map(i=>i.category))].sort();
 $('#categoryFilter').innerHTML=`<option value="">${collection==='ideas'?'All stages':collection==='packs'?'All packs':'All instruments'}</option>`+categories.map(c=>`<option value="${escape(c)}">${escape(shortCat(c))}</option>`).join('');$('#categoryFilter').value=category;
 $('#categoryFilter').disabled=categories.length<=1;
 $('#categoryFilter').hidden=collection==='chords';
 $('#sort').querySelector('[value="artist"]').hidden=collection==='chords';
 if(collection==='chords'&&$('#sort').value==='artist')$('#sort').value='name';
 $('#songFilter').hidden=['ideas','packs'].includes(collection);
 $('#categoryFilter').setAttribute('aria-label',collection==='ideas'?'Filter by stage':'Filter by instrument');
 const headings=document.querySelectorAll('thead th');headings[1].textContent=collection==='ideas'?'Idea':'Sound';headings[2].textContent=collection==='ideas'?'Project':'Source';headings[3].textContent=collection==='ideas'?'Stage':'Instrument';
}
function render(updateURL=true){
 const reviewing=collection==='chords';
 $('.shell').classList.toggle('review-view',reviewing);$('.inspector').hidden=reviewing;
 $('.table-scroll').hidden=reviewing;$('#reviewList').hidden=!reviewing;$('.player').hidden=reviewing;
 if(reviewing){renderReviews();if(updateURL!==false)writeLocation();return}
 const q=$('#search').value.toLowerCase().trim(), sid=$('#songFilter').value;
 filtered=catalog.items.filter(i=>(collection==='favorites'?favorites.has(i.id):i.collection===collection)&&(!category||category===i.category)&&(!sid||i.song_id===sid)&&(!q||[i.label,i.title,i.artist,i.category,i.filename,i.processing,i.next_step].some(v=>String(v).toLowerCase().includes(q))));
 filtered.sort((a,b)=>$('#sort').value==='name'?label(a).localeCompare(label(b)):$('#sort').value==='artist'?a.artist.localeCompare(b.artist)||a.title.localeCompare(b.title):(b.saved||'').localeCompare(a.saved||'')||a.title.localeCompare(b.title)||label(a).localeCompare(label(b)));
 const titles={ideas:'My Ideas · listen, then choose one next step',sounds:'Sounds',songs:'Songs',stems:'Stems',packs:'Packs',favorites:'Favorites'};
 $('#sectionTitle').textContent=titles[collection];$('#resultCount').textContent=filtered.length;
 $('#clearFilters').hidden=!q&&!category&&!sid;
 $('#rows').innerHTML='';shown=0;appendRows();$('#empty').hidden=filtered.length>0;
 if(updateURL!==false)writeLocation();
}
function reviewUrl(review){return '/reviews/'+review.id+'/?'+new URLSearchParams({recording:review.recording})}
function renderReviews(){
 const q=$('#search').value.trim().toLowerCase(),sid=$('#songFilter').value;
 const reviews=catalog.reviews.filter(r=>(!sid||r.song_id===sid)&&(!q||[r.title,r.subtitle,catalog.songs.find(s=>s.id===r.song_id)?.title].some(v=>String(v||'').toLowerCase().includes(q))));
 reviews.sort((a,b)=>$('#sort').value==='recent'?b.saved.localeCompare(a.saved):a.title.localeCompare(b.title));
 filtered=[];$('#sectionTitle').textContent='Chord Reviews';$('#resultCount').textContent=reviews.length;$('#clearFilters').hidden=!q&&!sid;
 $('#reviewList').innerHTML=reviews.length?'<p class="review-intro">Listen to the recording, try the detected notes, and check the chords by ear.</p><div class="review-grid">'+reviews.map(r=>{
  const song=catalog.songs.find(s=>s.id===r.song_id);
  return `<article class="review-card ${activeReview===r.id?'returned-review':''}" id="review-${r.id}"><h3>${escape(r.title)}</h3><p>${escape(r.subtitle||'Saved notes and chord playback')}</p><div class="review-actions"><a class="review-open" href="${escape(reviewUrl(r))}">Open chord review →</a>${song?`<a href="/#${new URLSearchParams({view:'songs',song:song.id})}">Song in library</a>`:''}</div></article>`;
 }).join('')+'</div>':`<p class="review-empty">${q||sid?'No chord reviews match these filters.':'No chord reviews saved yet. Ask for a chord review of a song, then find it here.'}</p>`;
}
function songReviewLinks(songId){
 const reviews=catalog.reviews.filter(r=>r.song_id===songId);
 return reviews.length?'<section class="detail-section song-reviews"><h3>Chord reviews</h3>'+reviews.map(r=>`<a href="${escape(reviewUrl(r))}">${escape(r.title)} →</a>`).join('')+'</section>':'';
}
function appendRows(){const slice=filtered.slice(shown,shown+100);shown+=slice.length;$('#rows').insertAdjacentHTML('beforeend',slice.map(i=>`<tr data-id="${i.id}" tabindex="0" aria-label="${escape(label(i)+' from '+i.title)}" class="${selected?.id===i.id?'selected':''}"><td><button class="row-play" data-play="${i.id}" aria-label="Play ${escape(label(i))}">${selected?.id===i.id&&!audio.paused?'Ⅱ':'▶'}</button></td><td><span class="sound-name" title="${escape(label(i))}">${escape(label(i))}</span></td><td><span class="sound-source" title="${escape(source(i))}">${escape(i.title)}<small>${escape(i.artist==='Unknown artist'?'Your recording':i.artist)}</small></span></td><td><span class="tag" title="${escape(i.category)}">${escape(shortCat(i.category))}</span></td><td class="time-cell">${i.start!=null&&i.end!=null?fmt(i.end-i.start):'—'}</td><td><button class="favorite ${favorites.has(i.id)?'saved':''}" data-favorite="${i.id}" aria-label="${favorites.has(i.id)?'Remove from':'Add to'} favorites" aria-pressed="${favorites.has(i.id)}">${favorites.has(i.id)?'★':'☆'}</button></td></tr>`).join(''))}
async function selectItem(item,play=false){
 if(!item)return;
 if(selected?.id===item.id){if(play)togglePlay();return}
 if(!applyingLocation)activeSection='';
 selected=item;info=null;const token=++requestId;audio.pause();audio.removeAttribute('src');audio.load();
 $('#playerName').textContent=label(item);$('#playerSource').textContent=source(item);$('#currentTime').textContent='0:00';$('#totalTime').textContent='0:00';$('#seek').value=0;
 document.querySelectorAll('#rows tr').forEach(r=>r.classList.toggle('selected',r.dataset.id===item.id));
 $('#details').innerHTML=`<h2 class="detail-title">${escape(label(item))}</h2><div class="detail-source">${escape(item.title)} · ${escape(item.artist==='Unknown artist'?'Your recording':item.artist)}</div><div class="detail-category">${escape(shortCat(item.category))}${item.estimated?' · Estimated stem':''}</div><div class="detail-buttons"><button id="reveal">Show in Finder</button><a href="/download/${item.id}" download>Download</a><button id="copyLink">Copy link</button></div><div class="wave-box"><canvas id="waveform" aria-label="Waveform — click to seek" role="img"></canvas><span class="wave-loading">Loading…</span></div><div class="wave-times"><span>${item.start!=null?'Source '+fmt(item.start)+(item.end!=null?'–'+fmt(item.end):''):''}</span><span id="waveDuration">—</span></div><dl class="detail-meta"><div><dt>Length</dt><dd id="detailDuration">…</dd></div><div><dt>Format</dt><dd>${escape(item.format)} · ${(item.size/1e6).toFixed(1)} MB</dd></div><div><dt>Sample rate</dt><dd id="detailRate">…</dd></div><div><dt>Channels</dt><dd id="detailChannels">…</dd></div></dl><div class="detail-section"><details id="processing"><summary>Processing</summary><p>${escape(item.processing||'Original file')}</p><p>${escape(item.filename)}</p></details></div><div class="detail-section" id="songNotes" ${item.song_id?'':'hidden'}><details id="notes"><summary>Song notes</summary><div class="findings" id="findings">Loading…</div></details><a class="source-link" id="sourceLink" hidden target="_blank" rel="noopener noreferrer">Original source ↗</a></div>`;
 $('#copyLink').onclick=async()=>{writeLocation();try{await navigator.clipboard.writeText(location.href);toast('Link copied')}catch{toast('Copy the address from your browser.')}};
 if(item.song_id)$('#songNotes').insertAdjacentHTML('beforebegin',songReviewLinks(item.song_id));
 if(item.collection==='ideas')ideaControls(item,token);
 for(const id of ['notes','processing']){const section=document.getElementById(id);section.ontoggle=()=>{if(!section.isConnected||token!==requestId)return;if(section.open)activeSection=id;else if(activeSection===id)activeSection='';writeLocation()}}
 writeLocation();
 $('#reveal').onclick=()=>json('/api/reveal/'+item.id,{method:'POST'}).catch(e=>toast(e.message));
 $('#waveform').onclick=e=>{if(!info?.duration)return;const rect=e.currentTarget.getBoundingClientRect();const position=Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width));if(!audio.src){audio.src='/audio/'+item.id;audio.addEventListener('loadedmetadata',()=>{audio.currentTime=position*audio.duration},{once:true})}else if(Number.isFinite(audio.duration))audio.currentTime=position*audio.duration};
 if(item.song_id){json('/api/song/'+encodeURIComponent(item.song_id)).then(data=>{if(token!==requestId)return;$('#findings').textContent=data.findings;if(data.source&&/^https?:\/\//.test(data.source)){$('#sourceLink').href=data.source;$('#sourceLink').hidden=false}}).catch(e=>{if(token===requestId)$('#findings').textContent=e.message})}else{$('#findings').textContent='This file comes from your sample packs. No song analysis is linked.'}
 json('/api/info/'+item.id).then(data=>{if(token!==requestId)return;info=data;$('#detailDuration').textContent=fmt(data.duration);const lengthCell=document.querySelector(`#rows tr[data-id="${item.id}"] .time-cell`);if(lengthCell)lengthCell.textContent=fmt(data.duration);$('#detailRate').textContent=data.sample_rate/1000+' kHz'+(data.bits?' · '+data.bits+' bit':'');$('#detailChannels').textContent=data.channels===2?'Stereo':data.channels===1?'Mono':data.channels+' channels';$('#waveDuration').textContent=fmt(data.duration);$('#totalTime').textContent=fmt(data.duration);$('.wave-loading').style.display='none';drawWave()}).catch(e=>{if(token===requestId){$('.wave-loading').textContent='Waveform unavailable';toast(e.message)}});
 if(play)startPlayback();updatePlayback();
}
async function startPlayback(){if(!selected)return;if(!audio.getAttribute('src'))audio.src='/audio/'+selected.id;$('#play').textContent='…';try{await audio.play()}catch(e){if(e.name!=='AbortError')toast('Could not play this file. Try again or open the original.')}updatePlayback()}

function ideaControls(item,token){
 const block=document.createElement('section');block.className='idea-review';
 block.innerHTML=`<p class="idea-preview-note">${item.preview_stale?'Project changed after this preview. Bounce again to hear its latest state.':'Mix preview · initial excerpt'}</p><button id="showProject" ${item.project_path?'':'disabled'}>Show source project</button><label>Stage<select id="ideaStage">${['Inbox','Develop','Parked','Finished'].map(s=>`<option ${s===item.category?'selected':''}>${s}</option>`).join('')}</select></label><label>Next session<textarea id="ideaNext" maxlength="500" rows="3" placeholder="One action: e.g. add a bass response after bar 8">${escape(item.next_step)}</textarea></label><button id="saveIdea">Save next step</button><details class="session-routine"><summary>End-of-session routine</summary><ol><li>Save the Logic project.</li><li>Bounce 20–60 seconds to My Ideas / Previews.</li><li>Name it PROJECT__preview.wav.</li><li>Write one next step here.</li></ol><p>Weekly: listen without editing. Pick at most three ideas to Develop; Park the rest for later.</p></details>`;
 $('#details').insertBefore(block,$('.wave-box'));
 $('#showProject').onclick=()=>json('/api/project/'+item.id,{method:'POST'}).catch(e=>toast(e.message));
 $('#saveIdea').onclick=async()=>{const button=$('#saveIdea');button.disabled=true;try{const body={stage:$('#ideaStage').value,next_step:$('#ideaNext').value};await json('/api/idea/'+item.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(token!==requestId)return;item.category=body.stage;item.next_step=body.next_step;if(category&&category!==body.stage)category='';nav();render();toast('Next step saved')}catch(e){toast(e.message)}finally{if(button.isConnected)button.disabled=false}};
}
function togglePlay(){if(!selected){selectItem(filtered[0],true);return}audio.paused?startPlayback():audio.pause()}
function updatePlayback(){const playing=!audio.paused;$('#play').textContent=playing?'Pause':'Play';$('#play').setAttribute('aria-label',playing?'Pause':'Play');document.querySelectorAll('[data-play]').forEach(b=>b.textContent=b.dataset.play===selected?.id&&playing?'Ⅱ':'▶')}
function drawWave(){const canvas=$('#waveform');if(!canvas||!info)return;const rect=canvas.getBoundingClientRect(),dpr=window.devicePixelRatio||1;canvas.width=rect.width*dpr;canvas.height=rect.height*dpr;const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);const width=rect.width,height=rect.height;const progress=audio.duration?audio.currentTime/audio.duration:0;const bars=Math.floor(width/3);for(let x=0;x<bars;x++){const start=Math.floor(x/bars*info.peaks.length),end=Math.max(start+1,Math.floor((x+1)/bars*info.peaks.length));const value=Math.max(...info.peaks.slice(start,end));const h=Math.max(2,value*(height-5));ctx.fillStyle=x/bars<=progress?'#c0d6eb':'#858585';ctx.fillRect(x*3,(height-h)/2,1.7,h)}}
function favorite(id){favorites.has(id)?favorites.delete(id):favorites.add(id);try{localStorage.setItem('studio-favorites',JSON.stringify([...favorites]))}catch{toast('Your browser could not save favorites. They will last for this session.')}nav();render()}
$('#collections').onclick=e=>{const b=e.target.closest('[data-collection]');if(!b)return;collection=b.dataset.collection;if(collection==='chords')clearSelection();category='';$('#songFilter').value='';nav();render()};
$('#rows').onclick=e=>{const fav=e.target.closest('[data-favorite]');if(fav){favorite(fav.dataset.favorite);return}const row=e.target.closest('[data-id]');if(row)selectItem(catalog.items.find(i=>i.id===row.dataset.id),!!e.target.closest('[data-play]'))};
$('#rows').onkeydown=e=>{if(e.target.closest('button'))return;if(e.key==='Enter'){const row=e.target.closest('[data-id]');if(row){e.preventDefault();selectItem(catalog.items.find(i=>i.id===row.dataset.id),true)}}};
$('.table-scroll').onscroll=e=>{const t=e.target;if(t.scrollTop+t.clientHeight>t.scrollHeight-180&&shown<filtered.length)appendRows()};
$('#categoryFilter').onchange=e=>{category=e.target.value;nav();render()};
$('#search').oninput=render;$('#songFilter').onchange=render;$('#sort').onchange=render;
$('#clearFilters').onclick=()=>{$('#search').value='';$('#songFilter').value='';category='';nav();render()};
$('#play').onclick=togglePlay;$('#previous').onclick=()=>navigate(-1);$('#next').onclick=()=>navigate(1);
function navigate(dir){if(!filtered.length)return;const idx=filtered.findIndex(i=>i.id===selected?.id);selectItem(filtered[(idx+dir+filtered.length)%filtered.length],true)}
$('#loop').onclick=()=>{audio.loop=!audio.loop;$('#loop').classList.toggle('on',audio.loop);$('#loop').setAttribute('aria-pressed',String(audio.loop));toast(audio.loop?'Loop on':'Loop off')};
$('#volume').oninput=e=>audio.volume=+e.target.value;audio.volume=.8;
$('#seek').oninput=e=>{if(Number.isFinite(audio.duration))audio.currentTime=+e.target.value/1000*audio.duration};
audio.onplay=updatePlayback;audio.onpause=updatePlayback;audio.onended=updatePlayback;
audio.onwaiting=()=>{$('#play').textContent='…'};audio.onplaying=updatePlayback;
audio.ontimeupdate=()=>{$('#currentTime').textContent=fmt(audio.currentTime);if(Number.isFinite(audio.duration)){$('#totalTime').textContent=fmt(audio.duration);$('#seek').value=audio.currentTime/audio.duration*1000}drawWave()};
audio.onerror=()=>{toast('Playback failed. The original file is still available.');updatePlayback()};
window.onresize=drawWave;document.onkeydown=e=>{if(e.target.closest('input,select,textarea,button,a,summary'))return;if(e.code==='Space'){e.preventDefault();togglePlay()}if(e.key==='/'){e.preventDefault();$('#search').focus()}};
async function load(refresh=false){
 try{
  const data=await json(refresh?'/api/refresh':'/api/catalog');catalog={...data,reviews:data.reviews||[]};
  $('#songFilter').innerHTML='<option value="">All songs</option>'+data.songs.sort((a,b)=>a.title.localeCompare(b.title)).map(s=>`<option value="${escape(s.id)}">${escape(s.title)}</option>`).join('');
  clearSelection();
  applyLocation();if(refresh)toast('Refreshed');
 }catch(e){toast(e.message);$('#details').textContent='Could not read your library. Make sure the local server is running.'}
}
window.addEventListener('hashchange',()=>load());
$('#refresh').onclick=async()=>{$('#refresh').disabled=true;await load(true);$('#refresh').disabled=false};
load();
