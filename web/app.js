import {drawTavern} from '/static/tavern.js';
import {WalkRoom} from '/static/walk.js';
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const CATALOG = await fetch('/static/assets/avatar-catalog.json', {cache:'no-cache'}).then(r => {
  if(!r.ok) throw new Error('角色目錄無法載入');
  return r.json();
});
const DEFAULT=CATALOG.default, COLORS=CATALOG.colors, LABELS=CATALOG.labels, NAMES=CATALOG.names;
const INTERACTIONS=await fetch('/static/assets/interactions.json').then(r=>{if(!r.ok)throw new Error('互動選單無法載入');return r.json();});
const WALK_MAP=await fetch('/static/assets/tavern-map.json').then(r=>{if(!r.ok)throw new Error('酒館地圖無法載入');return r.json();});
function normalizeAvatar(value) {
  if(!value || ![1,DEFAULT.version].includes(value.version)) return {...DEFAULT};
  const result={version:DEFAULT.version};
  for(const [key,values] of Object.entries(CATALOG.options)) result[key]=values.includes(value[key])?value[key]:DEFAULT[key];
  if(!CATALOG.layers.shirt[result.body][result.shirt]) result.shirt=DEFAULT.shirt;
  return result;
}
let saved = {};
try { saved = JSON.parse(localStorage.getItem('bc-club-profile') || '{}'); } catch {}
const S = {profile:{name:saved.name || '',team:saved.team || 'G00',avatar:normalizeAvatar(saved.avatar)},draft:null,wardrobeTab:'appearance',options:CATALOG.options,ws:null,ready:false,rooms:[],filter:'all',directory:'',online:null,host:null,owner:false,connected:false,endpoint:'',me:null,players:{},order:[],alive:[],statuses:{},feedback:{},avatars:{},prompt:null,secret:null,turn:0,phase:'LOBBY',guesser:null,history:[],roomTitle:'遊戲房間',view:'lobby'};
Object.assign(S,{capacity:6,selectedPlayer:null,interactionUntil:0,walkOnline:false});
const imageCache = new Map(), layerCache = new Map(), renderIds = new WeakMap(), seatBubbles = new Map();
let seatSignature='', roomSignature='', interactionTimer,walking=null;
function loadImage(name) {
  if (!imageCache.has(name)) imageCache.set(name, new Promise((resolve,reject) => {
    const im = new Image(); im.onload = () => resolve(im); im.onerror = () => reject(new Error(`角色素材無法載入：${name}`)); im.src = `/static/assets/lpc/${name}.png`;
  }));
  return imageCache.get(name);
}
async function layer(name, color, frame=0, row=2) {
  const key = `${name}:${color}:${frame}:${row}`;
  if (layerCache.has(key)) return layerCache.get(key);
  const promise = (async () => {
    const im = await loadImage(name), c = document.createElement('canvas'); c.width = c.height = 64;
    const ctx = c.getContext('2d'); ctx.drawImage(im, frame*64,row*64,64,64,0,0,64,64);
    if (color) {
      const pix = ctx.getImageData(0,0,64,64), rgb = color.match(/\w\w/g).map(v => parseInt(v,16));
      for(let i=0;i<pix.data.length;i+=4) {
        if(!pix.data[i+3]) continue;
        const light = .299*pix.data[i]+.587*pix.data[i+1]+.114*pix.data[i+2];
        if(light < 42) continue;
        const shade = .22 + light/235;
        for(let j=0;j<3;j++) pix.data[i+j] = Math.min(255, rgb[j]*shade);
      }
      ctx.putImageData(pix,0,0);
    }
    return c;
  })();
  layerCache.set(key,promise); return promise;
}
async function drawAvatar(canvas, avatar = DEFAULT, pose={frame:0,row:2}) {
  if(!canvas) return;
  // 圖層非同步載入。載完時只畫這塊 Canvas 最新一次要求的造型和動作。
  const id = (renderIds.get(canvas)||0)+1; renderIds.set(canvas,id);
  const a = normalizeAvatar(avatar), L=CATALOG.layers;
  try {
    const fullOutfit=Object.hasOwn(CATALOG.fullOutfits,a.shirt);
    const lower=fullOutfit?CATALOG.fullOutfits[a.shirt]:L.bottom[a.body][a.bottom];
    const layers=[
      [L.body[a.body],COLORS[a.skin]], [L.face[a.face],COLORS[a.skin]],
      [lower,COLORS[fullOutfit?a.shirtColor:a.pantsColor]], [L.shoes[a.body][a.shoes],COLORS.black],
      [L.shirt[a.body][a.shirt],COLORS[a.shirtColor]], [L.hair[a.hair],COLORS[a.hairColor]],
      ...(L.hairExtras[a.hair]||[]).map(name=>[name,COLORS[a.hairColor]]),
      [L.hat[a.hat],COLORS[a.hatColor]]
    ];
    const parts = await Promise.all(layers.filter(([name])=>name).map(([name,color])=>layer(name,color,pose.frame,pose.row)));
    if(renderIds.get(canvas)!==id) return;
    const ctx=canvas.getContext('2d');ctx.clearRect(0,0,64,64);ctx.imageSmoothingEnabled=false;
    for(const part of parts) ctx.drawImage(part,0,0);
  } catch(e) { console.error(e); canvas.title='角色素材載入失敗'; }
}
function toast(text, level='info') {
  const node=document.createElement('div');node.className=`toast ${level}`;node.textContent=text;$('#toasts').append(node);setTimeout(()=>node.remove(),6500);
  const dialog=document.querySelector('dialog[open]');
  if(level==='error'&&dialog){let inline=$('.dialog-error',dialog);if(!inline){inline=document.createElement('div');inline.className='dialog-error';inline.setAttribute('role','alert');dialog.append(inline);}inline.textContent=text;}
}
function send(d) { if(S.ws?.readyState===WebSocket.OPEN) S.ws.send(JSON.stringify(d)); else toast('本機服務尚未連上，請確認 Python 啟動器正在執行。','error'); }
let feedbackConfirmation=null;
function confirmAction(title,text,ok='確認',prompt=null) {
  const dialog=$('#confirm-dialog');
  if(dialog.open)return Promise.resolve(false);
  return new Promise(resolve=>{
    $('#confirm-title').textContent=title;$('#confirm-text').textContent=text;$('#confirm-ok').textContent=ok;
    let settled=false;
    const finish=value=>{
      if(settled)return;
      settled=true;
      if(prompt)feedbackConfirmation=null;
      dialog.close();
      $('#confirm-ok').onclick=null;$('#confirm-cancel').onclick=null;dialog.oncancel=null;
      resolve(value);
    };
    if(prompt)feedbackConfirmation={prompt,cancel:()=>finish(false)};
    $('#confirm-ok').onclick=()=>finish(true);$('#confirm-cancel').onclick=()=>finish(false);dialog.oncancel=e=>{e.preventDefault();finish(false);};dialog.showModal();
  });
}
function feedbackIsOpen(prompt) {
  return S.connected&&S.prompt===prompt&&!prompt.submitted&&Date.now()/1000<prompt.expires;
}
function setView(view) {
  const changed=S.view!==view;
  S.view=view;$('#lobby-view').hidden=view!=='lobby';$('#game-view').hidden=view!=='game';$('#breadcrumb').textContent=view==='lobby'?'酒館大廳':'我的對局';
  walking?.setVisible(view==='game');
  $('#return-game').hidden=view==='game'||(!S.connected&&S.phase!=='OVER');
  if(changed)window.scrollTo({top:0,behavior:'instant'});
}
function resetGame() {
  // 換桌時重設玩家、表單和對局紀錄，個人設定則可帶到下一桌。
  Object.assign(S,{connected:false,me:null,capacity:6,players:{},order:[],alive:[],statuses:{},feedback:{},avatars:{},prompt:null,secret:null,turn:0,phase:'LOBBY',guesser:null,history:[],selectedPlayer:null,interactionUntil:0,walkOnline:false});
  seatBubbles.clear();seatSignature='';clearTimeout(interactionTimer);
  $('#ranking').hidden=true;$('#ranking').innerHTML='';$('#chat-log').innerHTML='';renderHistory();renderAction();renderSeats();
}
function nameOf(pid) {return S.players[pid]?.name || pid || '玩家';}
function bridgeStatus(online) {const b=$('#bridge-status');b.classList.toggle('offline',!online);b.innerHTML=`<b></b> ${online?(S.cloud?'酒館已連線':'本機已連線'):'連線中斷'}`;}
function connect() {
  S.ws=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/ws`);
  S.ws.onopen=()=>{S.ready=true;bridgeStatus(true);if(S.profile.name)send({op:'profile',...S.profile});};
  S.ws.onclose=()=>{const was=S.ready;S.ready=false;S.connected=false;S.prompt=null;S.walkOnline=false;walking?.sync({},false);bridgeStatus(false);setChatEnabled(false);renderSeats();renderAction();if(was)toast('本機連線中斷。重新連線後，需重新加入遊戲。','error');setTimeout(connect,2000);};
  S.ws.onmessage=e=>{try{event(JSON.parse(e.data));}catch(err){console.error(err);toast('有一則訊息無法顯示。','error');}};
}
function event(d) {
  // WebSocket 事件也包含房間目錄和表單。只有 protocol 封裝的是 BC 伺服器訊息。
  switch(d.event) {
    case 'hello': S.options=d.options;S.directory=d.directory;S.cloud=!!d.cloud;S.publicHost=d.public_host;$('#directory-url').value=d.directory;
      if(S.cloud){
        $('#create-network').hidden=true;$('#create-host').value=d.public_host;$('#create-port').value=15040;
        $('#create-note').textContent=`房間由酒館雲端建立，地址與埠號會自動分配。最多同時 ${d.limits.rooms} 桌，每桌最多 ${d.limits.bots} 位 AI；等候超過 ${d.limits.wait_minutes} 分鐘會關閉。關閉或重新整理房主分頁也會關閉房間。`;
        [...$('#create-bots').options].forEach(o=>{o.disabled=Number(o.value)>d.limits.bots;});
        $('#join-host').value=d.public_host;$('#join-note').textContent='可加入本站公布的房間。課程標準房間使用 5040；他組伺服器請使用本機客戶端連線。';
        $('#directory-url').disabled=true;$('#settings-form button[type="submit"]').hidden=true;
        $('#settings-note').textContent='網站已自動共用房間列表、造型與走動位置，不需設定目錄。遊戲結束後可再開新桌。';
      }
      bridgeStatus(true);renderDirectory();break;
    case 'profile':S.profile=d.profile;localStorage.setItem('bc-club-profile',JSON.stringify(S.profile));renderProfile();if(S.me){S.avatars[S.me]=S.profile.avatar;renderSeats();}toast('角色已儲存，準備上場。');$('#wardrobe-dialog').close();break;
    case 'notice':toast(d.text,d.level);$$('button[data-pending]').forEach(b=>{b.disabled=false;delete b.dataset.pending;});break;
    case 'rooms':S.rooms=d.rooms;renderRooms();break;
    case 'directory':S.directory=d.url;S.online=d.online;renderDirectory();break;
    case 'host':S.host=d.room;S.owner=d.owner;renderHost();break;
    case 'created':$('#create-dialog').close();S.roomTitle=d.room.title;join(d.room.host,d.room.port,d.room.id);break;
    case 'connection':S.connected=d.connected;if(d.connected){S.endpoint=`${d.host}:${d.port}`;setView('game');$('#game-endpoint').textContent=S.endpoint;}else if(!d.finished && S.view==='game'){toast('已離開連線，或伺服器已關閉。');}setChatEnabled(d.connected);renderSeats();renderAction();break;
    case 'left':resetGame();setView('lobby');setChatEnabled(false);break;
    case 'protocol':onProtocol(d.message);break;
    case 'prompt':S.prompt=d.prompt;renderAction();break;
    case 'secret':S.secret=d.secret;break;
    case 'avatars':S.avatars={...d.avatars,...(S.me?{[S.me]:S.profile.avatar}:{})};renderSeats();break;
    case 'walk':
      S.walkOnline=Boolean(d.online);walking?.sync(d.positions,S.walkOnline);
      $('#walk-sync').classList.toggle('online',S.walkOnline);
      {const label=S.walkOnline?'同房旅人的位置即時同步中':'目前只在本機移動；同房同步暫時無法使用。';if($('#walk-sync').textContent!==label)$('#walk-sync').textContent=label;}
      break;
  }
}
function onProtocol(m) {
  switch(m.type) {
    case 'WELCOME':S.me=m.player_id;S.avatars[S.me]=S.profile.avatar;$('#game-identity').textContent=`你是 ${m.player_id}`;addChat('system','已加入房間，打聲招呼吧。');break;
    case 'LOBBY':S.players=Object.fromEntries(m.players.map(p=>[p.id,p]));S.order=m.players.map(p=>p.id);S.capacity=m.max_players;S.alive=[...S.order];S.phase='LOBBY';break;
    case 'GAME_START':S.players=Object.fromEntries(m.players.map(p=>[p.id,p]));S.order=m.order;S.alive=[...m.order];S.capacity=m.order.length;S.phase='COMMIT';addChat('system','遊戲開始！請設定自己的答案。');break;
    // 承諾階段可能有人離場，後續座位以實際參賽名單為準。
    case 'COMMITS':S.order=m.order;S.alive=[...m.order];break;
    case 'TURN':S.phase='PLAY';S.turn=m.turn_id;S.guesser=m.guesser;S.currentGuess=null;S.alive=m.alive;S.feedback={};break;
    case 'GUESS_MADE':S.currentGuess=m.guess;break;
    case 'TURN_RESULT':
      S.currentGuess=null;
      S.feedback=Object.fromEntries(m.results.map(r=>[r.player,`${r.a}A${r.b}B`]));
      for(const [field,status] of [['eliminated','GUESSED'],['forfeited','FORFEIT'],['disqualified','DQ']])for(const id of m[field]){S.statuses[id]=status;S.alive=S.alive.filter(p=>p!==id);}
      S.history.unshift(m);renderHistory();break;
    case 'REVEALED':
      // 回合結果先顯示被猜中，後續揭示若失敗才改為取消資格。
      if(m.verdict!=='OK'){
        S.statuses[m.player]='DQ';
        S.alive=S.alive.filter(id=>id!==m.player);
      }
      addHistoryEvent(`${nameOf(m.player)} 揭示 ${m.secret??'未提供'} · ${m.verdict}`);
      break;
    case 'GAME_OVER':
      S.phase='OVER';S.guesser=null;S.prompt=null;
      for(const row of m.ranking)if(row.status==='DQ')S.statuses[row.player]='DQ';
      renderRanking(m);addChat('system','本局結束，謝謝這一桌的好對手。');break;
    case 'CHAT':addChat(nameOf(m.from),m.text);showTableBubble(m.from,m.text);break;
    case 'ERROR':toast(`${m.code}：${m.message}`, 'error');break;
  }
  renderSeats();renderGameHeading();
  // The Python bridge sends the authoritative prompt separately.
  if(['LOBBY','TURN','GUESS_MADE','TURN_RESULT','GAME_OVER'].includes(m.type))renderAction();
}
function renderProfile() {
  $('#profile-name').textContent=S.profile.name || '新朋友';$('#profile-team').textContent=S.profile.name?`${S.profile.team} · 酒館旅人`:'準備好加入酒館了嗎？';
  drawAvatar($('#profile-avatar'),S.profile.avatar);drawAvatar($('#hero-me'),S.profile.avatar);drawAvatar($('#hero-friend'),{...DEFAULT,body:'female',face:'female',hair:'pigtails',hairColor:'gold',shirt:'blouse',shirtColor:'cream',bottom:'skirt',pantsColor:'brown'});
}
function renderDirectory() {
  const n=$('#directory-note');n.classList.toggle('warning',S.online===false);
  if(S.cloud){n.textContent=S.online===false?'房間列表暫時無法更新，請稍候。':'酒館雲端 · 開桌後分享網站網址，朋友就能從列表加入。';return;}
  let local=false;try{local=['127.0.0.1','localhost'].includes(new URL(S.directory).hostname);}catch{}
  n.textContent=S.online===false?'目錄暫時無法連線，你仍可用 IP 直接加入房間。':local?'本機目錄 · 跨電腦找房，請在連線設定填入共用目錄。':'共用目錄 · 房間狀態會自動更新。';
}
function renderRooms() {
  const q=$('#room-search').value.trim().toLowerCase();
  const rooms=S.rooms.filter(r=>(S.filter!=='open'||r.phase==='LOBBY')&&r.title.toLowerCase().includes(q));
  $('#room-count').textContent=String(rooms.length).padStart(2,'0');
  const signature=JSON.stringify([q,S.filter,rooms.map(r=>[r.id,r.title,r.host,r.port,r.count,r.capacity,r.phase])]);
  if(signature===roomSignature)return;
  roomSignature=signature;
  $('#room-list').innerHTML=rooms.length?rooms.map((r,i)=>`<article class="room-row"><div class="room-number">${String(i+1).padStart(2,'0')}</div><div class="room-info"><h3>${esc(r.title)}</h3><p><span class="tiny-dot"></span>${r.phase==='LOBBY'?'等你入座':'對局進行中'}<span>${esc(r.host)}:${r.port}</span></p></div><div class="room-capacity">${r.count}<small> / ${r.capacity}</small></div><button class="outline join-room" data-id="${esc(r.id)}" ${r.phase!=='LOBBY'||r.count>=r.capacity?'disabled':''}>${r.phase==='LOBBY'?'入座 ↗':'進行中'}</button></article>`).join(''):`<div class="empty-rooms"><span class="empty-mark">♧</span><strong>${q?'沒有找到這個房間':'這一桌，等你來開。'}</strong><p>${q?'換個名字搜尋看看。':'還沒有開放的房間。邀朋友來，或先和 AI 練一局。'}</p><button class="text-button" id="empty-create">＋ 建立第一間房</button></div>`;
  $$('.join-room').forEach(b=>b.onclick=()=>{const r=S.rooms.find(r=>r.id===b.dataset.id);if(ensureProfile()){S.roomTitle=r.title;join(r.host,r.port,r.id);}});
  if($('#empty-create'))$('#empty-create').onclick=openCreate;
}
function renderHost() {
  $('#host-card').hidden=!S.host||!S.owner;
  if(!S.host)return;
  $('#host-title').textContent=S.host.title;
  $('#host-description').textContent=`${S.host.roster.length} / ${S.host.capacity} 人 · ${S.host.host}:${S.host.port}`;
  $('#start-button').disabled=S.host.phase!=='LOBBY'||S.host.roster.length<2;
  $('#close-room-button').textContent=S.host.phase==='OVER'?'結束並關閉房間':'關閉房間';
}
function renderGameHeading() {
  const labels={LOBBY:'等待中',COMMIT:'設定答案',PLAY:'對局中',END:'揭示驗證',OVER:'本局結束'};
  $('#game-phase').textContent=labels[S.phase]||'連線中';$('#turn-label').textContent=`ROUND ${String(S.turn).padStart(2,'0')}`;
  $('#game-title').textContent=S.roomTitle;
  $('#game-subtitle').textContent=S.phase==='LOBBY'?'等人時可自由走動，人數到齊後自動入座開局。':S.phase==='COMMIT'?'請設定四位數的答案。':S.phase==='OVER'?'這一局的每個猜測，都有了答案。':`第 ${S.turn} 回合 · ${nameOf(S.guesser)} 正在出招`;
}
function renderSeats() {
  const capacity=S.capacity||6, ids=S.order.filter(id=>S.players[id]);
  if(!S.players[S.selectedPlayer]||S.selectedPlayer===S.me)S.selectedPlayer=null;
  $('#table-population').textContent=`${ids.length} / ${capacity} 位旅人`;
  const wandering=Boolean(S.connected&&S.phase==='LOBBY'&&S.players[S.me]);
  $('#walk-room').hidden=!wandering;$('#fixed-table').hidden=wandering;$('#table-label').textContent=wandering?'THE TAVERN LOBBY':'THE RIDDLE TABLE';
  walking?.update({enabled:wandering,me:S.me,players:ids.map(id=>S.players[id]),avatars:S.avatars,selected:S.selectedPlayer});
  // Cosmetic polling and CHAT must not replace an animating/focused player button.
  const signature=JSON.stringify([capacity,S.me,S.phase,S.guesser,ids.map(id=>[S.players[id],S.statuses[id],S.avatars[id],S.feedback[id]])]);
  if(signature===seatSignature){renderInteractions();return;}
  seatSignature=signature;
  $('#seats').innerHTML=Array.from({length:6},(_,i)=>{
    const id=ids[i];if(!id)return `<div class="seat empty ${i>=capacity?'closed':''}"><span>${i>=capacity?'－':'＋'}</span><small>${i>=capacity?'本桌未開放':'等候旅人入座'}</small></div>`;
    const p=S.players[id],status=S.statuses[id],isMe=id===S.me, current=id===S.guesser&&S.phase==='PLAY'&&!status;
    const label=status?({GUESSED:'被猜中',FORFEIT:'已棄權',DQ:'取消資格'}[status]):current?'正在猜數字':p.kind==='ai'?'AI 玩家':'已入座';
    return `<article data-player-id="${esc(id)}" class="seat ${isMe?'me':''} ${status?'out':''} ${current?'current':''}"><span class="seat-label">SEAT ${String(i+1).padStart(2,'0')}</span><span class="seat-status">${label}</span><div class="seat-bubble" hidden></div><button class="seat-avatar-button" data-select-player="${esc(id)}" aria-label="${isMe?'調整我的造型':`向 ${esc(p.name)} 互動`}" ${isMe?'':'aria-pressed="false"'}><canvas width="64" height="64" data-player="${esc(id)}" aria-hidden="true"></canvas></button><h3 title="${esc(p.name)}">${esc(p.name)}${isMe?' · 你':''}</h3><small>${esc(p.team)} · ${S.avatars[id]?'自訂造型':'酒館造型'}</small><div class="seat-feedback">${esc(S.feedback[id]||'')}</div></article>`;
  }).join('');
  $$('canvas[data-player]').forEach(c=>drawAvatar(c,S.avatars[c.dataset.player]||DEFAULT));
  $$('[data-select-player]').forEach(b=>b.onclick=()=>{if(b.dataset.selectPlayer===S.me){openWardrobe();return;}S.selectedPlayer=S.selectedPlayer===b.dataset.selectPlayer?null:b.dataset.selectPlayer;renderInteractions();});
  for(const [pid,bubble] of seatBubbles)if(bubble.expires>Date.now())renderBubble(pid,bubble,false);
  renderInteractions();
}

function gestureIcon(action,className='gesture-icon') {
  return `<svg class="${className}" aria-hidden="true"><use href="/static/assets/tavern-icons.svg#${action}"></use></svg>`;
}
function renderInteractions() {
  const ready=Boolean(S.connected&&S.me&&S.players[S.me]),cooling=Date.now()<S.interactionUntil;
  $('#interaction-target').textContent=S.selectedPlayer?nameOf(S.selectedPlayer):'全桌玩家';
  $('#interaction-everyone').hidden=!S.selectedPlayer;
  $$('.seat[data-player-id],.walker[data-player-id]').forEach(seat=>{const selected=seat.dataset.playerId===S.selectedPlayer;seat.classList.toggle('selected',selected);const b=$('.seat-avatar-button',seat);b.disabled=!ready;if(seat.dataset.playerId!==S.me)b.setAttribute('aria-pressed',String(selected));});
  $$('.gesture-button').forEach(b=>b.disabled=!ready||cooling);
  const hint=$('#interaction-hint');hint.classList.toggle('cooling',cooling);
  hint.textContent=!ready?'入座後就能和桌邊的旅人互動。':cooling?'動作已送出，稍等一下就能再互動。':S.selectedPlayer?`下一個動作會送給 ${nameOf(S.selectedPlayer)}。`:'點選對手小人，也可以向全桌打招呼。';
}
function initInteractions() {
  $('#interaction-actions').innerHTML=Object.entries(INTERACTIONS).map(([action,info])=>`<button class="gesture-button" data-gesture="${action}" disabled>${gestureIcon(action)}${esc(info.label)}</button>`).join('');
  $$('.gesture-button').forEach(b=>b.onclick=()=>{
    if(!S.connected||Date.now()<S.interactionUntil)return;
    send({op:'action',kind:'interaction',action:b.dataset.gesture,target:S.selectedPlayer});
    S.interactionUntil=Date.now()+1500;renderInteractions();clearTimeout(interactionTimer);interactionTimer=setTimeout(renderInteractions,1550);
  });
  $('#interaction-everyone').onclick=()=>{S.selectedPlayer=null;renderInteractions();};
}
function seatFor(pid){const walkingNow=S.connected&&S.phase==='LOBBY';return $$(walkingNow?'.walker[data-player-id]':'.seat[data-player-id]').find(seat=>seat.dataset.playerId===pid);}
function findGesture(text,from) {
  for(const [action,entry] of Object.entries(INTERACTIONS)){
    if(text===entry.text)return {action,target:null};
    for(const p of Object.values(S.players))if(p.id!==from&&text===entry.targeted.replace('{name}',()=>p.name))return {action,target:p.id};
  }
  return {action:null,target:null};
}
function renderBubble(pid,bubble,animate) {
  const seat=seatFor(pid);if(!seat)return;
  const node=$('.seat-bubble',seat);node.hidden=false;node.title=bubble.text;
  node.innerHTML=`${bubble.action?gestureIcon(bubble.action,'bubble-icon'):''}<span class="bubble-text">${esc(bubble.text)}</span>`;
  if(animate&&bubble.action){
    for(const action of Object.keys(INTERACTIONS))seat.classList.remove(`emote-${action}`);
    void seat.offsetWidth;seat.classList.add(`emote-${bubble.action}`);
    const target=seatFor(bubble.target);target?.classList.add('receiving');
    setTimeout(()=>{seat.classList.remove(`emote-${bubble.action}`);target?.classList.remove('receiving');},1800);
  }
}
function showTableBubble(pid,text) {
  if(!S.players[pid]||typeof text!=='string')return;
  const bubble={text,...findGesture(text,pid),expires:Date.now()+5500};
  seatBubbles.set(pid,bubble);renderBubble(pid,bubble,true);
  setTimeout(()=>{if(seatBubbles.get(pid)!==bubble)return;seatBubbles.delete(pid);const seat=seatFor(pid);if(seat)$('.seat-bubble',seat).hidden=true;},5500);
}
function renderAction() {
  const node=$('#action-panel'),p=S.prompt;
  if(feedbackConfirmation&&!feedbackIsOpen(feedbackConfirmation.prompt))feedbackConfirmation.cancel();
  if(!S.connected&&S.phase!=='OVER') {node.innerHTML='<div class="action-heading"><h3>連線已結束</h3></div><p>回到大廳加入下一局，或重新連線這個伺服器。</p><button class="text-button" id="back-lobby">回到大廳 ↗</button>';$('#back-lobby').onclick=()=>setView('lobby');return;}
  if(!p){
    let title='爐火正暖，先逛逛吧。',desc='等朋友的時候可以在酒館走走、聊天或打聲招呼。人數到齊後會自動開局。';
    if(S.phase==='PLAY'){title=S.statuses[S.me]?'換個角度，看這一局。':`等待 ${nameOf(S.guesser)} 的下一步`;desc=S.statuses[S.me]?'你已離場，仍可觀看對局與聊天。':'仔細看每個人的回報，別人的猜測也是你的線索。';}
    if(S.phase==='PLAY'&&S.guesser===S.me&&!S.statuses[S.me]){title=S.currentGuess?`你猜了 ${S.currentGuess}`:'等待回合更新';desc=S.currentGuess?'等待其他玩家回報。':'請稍候。';}
    if(S.phase==='COMMIT'){title='等待其他玩家設定答案。';desc='揭示前，伺服器只會收到承諾值。';}
    if(S.phase==='OVER'){title='好局，謝謝招待。';desc='可回大廳找下一桌。再玩一局需要重新連線。';}
    node.innerHTML=`<div class="action-heading"><h3>${esc(title)}</h3></div><p>${esc(desc)}</p>`;return;
  }
  const disabled=p.submitted?'disabled':'';
  if(p.kind==='commit'||p.kind==='guess'){
    const commit=p.kind==='commit';
    node.innerHTML=`<div class="action-heading"><h3>${commit?'請設定自己的答案。':'輪到你猜數字了。'}</h3><span class="timer"></span></div><p>${commit?'使用四個不重複的半形數字，第一位可以是 0。':'每猜一次，其他存活玩家都會回報。'}${S.secret&&!commit?` 你的答案為 ${esc(S.secret)}`:''}</p><form class="action-form" id="number-form"><input class="number-input" id="number-value" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" minlength="4" placeholder="0 2 7 5" aria-label="${commit?'自己的答案':'猜測數字'}" required ${disabled}><button class="primary" ${disabled}>${p.submitted?'已送出，等待中…':commit?'確認答案 ✓':'送出猜測 ↗'}</button>${commit?`<button class="text-button" type="button" id="random-number" ${disabled}>隨機產生</button>`:''}</form>`;
    $('#number-form').onsubmit=e=>{e.preventDefault();const val=$('#number-value').value;if(!validNumber(val))return toast('需要四個不重複的半形數字。','error');send({op:'action',kind:p.kind,value:val});};
    if(commit)$('#random-number').onclick=()=>{$('#number-value').value=randomNumber();};
    if(!p.submitted&&S.view==='game'&&!document.querySelector('dialog[open]'))$('#number-value').focus({preventScroll:true});
  }else if(p.kind==='feedback'){
    node.innerHTML=`<div class="action-heading"><h3>對手猜了 ${esc(p.guess)}，請確認回報。</h3><span class="timer"></span></div><p>你的答案是 ${esc(S.secret)}，建議回報 ${p.a}A${p.b}B。修改數值後需要再次確認。</p><form class="action-form" id="feedback-form"><input id="feedback-a" type="number" min="0" max="4" value="${p.a}" aria-label="A 的數量" required ${disabled}><strong>A</strong><input id="feedback-b" type="number" min="0" max="4" value="${p.b}" aria-label="B 的數量" required ${disabled}><strong>B</strong><button class="primary" ${disabled}>${p.submitted?'已送出，等待中…':'確認回報 ✓'}</button></form>`;
    $('#feedback-form').onsubmit=async e=>{
      e.preventDefault();
      if(!feedbackIsOpen(p))return;
      const a=Number($('#feedback-a').value),b=Number($('#feedback-b').value);
      if(a+b>4||(a===3&&b===1))return toast('這個 A／B 組合不可能成立。','error');
      const modified=a!==p.a||b!==p.b;
      if(modified&&!await confirmAction('確認修改回報？',`實際是 ${p.a}A${p.b}B，你即將回報 ${a}A${b}B。不實回報會在驗證時被取消資格。`,'仍要送出',p))return;
      // 等確認視窗期間可能已逾時或換回合。送出前再比對目前的表單和期限。
      if(feedbackIsOpen(p))send({op:'action',kind:'feedback',a,b,confirmed:modified});
    };
  }
  tick();
}
function tick(){
  // 每次依截止時間重算秒數，避免切換分頁時倒數落後。
  const timer=$('.timer'),p=S.prompt;
  if(!timer||!p)return;
  const seconds=Math.max(0,Math.ceil(p.expires-Date.now()/1000));
  timer.textContent=`${String(seconds).padStart(2,'0')} 秒`;
  timer.classList.toggle('urgent',seconds<=10);
  if(seconds===0&&!p.submitted){
    if(feedbackConfirmation)feedbackConfirmation.cancel();
    $$('input,button',$('#action-panel')).forEach(n=>n.disabled=true);
    timer.textContent='時間到';
  }
}
function renderHistory(){const container=$('#history');if(!S.history.length){container.innerHTML='<div class="empty-history">每一次猜測，都會留下線索。</div>';return;}container.innerHTML=S.history.map(m=>m.note?`<div class="history-event">${esc(m.note)}</div>`:`<div class="history-row"><span class="history-turn">#${m.turn_id}</span><span>${esc(nameOf(m.guesser))}</span><span class="history-guess">${esc(m.guess||'跳過')}</span><div class="history-results">${m.results.map(r=>`<span>${esc(nameOf(r.player))} · ${r.a}A${r.b}B</span>`).join('')||'<span>本回合沒有回報</span>'}${m.eliminated.map(id=>`<span>${esc(nameOf(id))} 被猜中</span>`).join('')}${m.forfeited.map(id=>`<span>${esc(nameOf(id))} 棄權</span>`).join('')}${m.disqualified.map(id=>`<span>${esc(nameOf(id))} 取消資格</span>`).join('')}</div></div>`).join('');}
function addHistoryEvent(note){S.history.unshift({note});renderHistory();}
function renderRanking(m){const node=$('#ranking');node.hidden=false;node.className='ranking';node.innerHTML=`<h2>✦ 這一桌的成績單</h2>${m.ranking.map(r=>`<div class="ranking-row"><strong>${r.rank??'—'}</strong><span>${esc(nameOf(r.player))}${r.player===S.me?' · 你':''}</span><small>${{SURVIVOR:'存活到最後',GUESSED:'被猜中',FORFEIT:'棄權',DQ:'取消資格'}[r.status]||esc(r.status)}</small></div>`).join('')}${m.reason==='ABORTED'?'<p>有效玩家不足，本局未成立。</p>':''}`;}
function setChatEnabled(enabled){$('#chat-input').disabled=!enabled;$('#chat-send').disabled=!enabled;renderInteractions();}
function addChat(name,text){const node=document.createElement('div');node.className=name==='system'?'chat-system':'chat-message';if(name!=='system'){const b=document.createElement('b');b.textContent=name;node.append(b);}node.append(document.createTextNode(text));$('#chat-log').append(node);while($('#chat-log').children.length>200)$('#chat-log').firstChild.remove();$('#chat-log').scrollTop=$('#chat-log').scrollHeight;}
function validNumber(s){return /^[0-9]{4}$/.test(s)&&new Set(s).size===4;}
function randomNumber(){const digits=Array.from({length:10},(_,i)=>String(i));for(let i=9;i>0;i--){const n=new Uint32Array(1);crypto.getRandomValues(n);const j=n[0]%(i+1);[digits[i],digits[j]]=[digits[j],digits[i]];}return digits.slice(0,4).join('');}
function ensureProfile(){if(!S.profile.name){openWardrobe();toast('先給角色取個名字，再一起上場。');return false;}return true;}
async function join(host,port,roomId){if(S.connected){if(!await confirmAction('離開目前的對局？','對局中離開會被判為棄權。','離開並加入'))return;}resetGame();S.endpoint=`${host}:${port}`;setView('game');$('#game-title').textContent=S.roomTitle;$('#game-subtitle').textContent='正在連線，為你留個位置…';send({op:'join',host,port,room_id:roomId||null});}
function openCreate(){if(!ensureProfile())return;if(S.host)return toast('本機已有房間，請先關閉。','error');$('#create-title').value=`${S.profile.name} 的猜數小聚`;$('.dialog-error',$('#create-dialog'))?.remove();$('#create-dialog').showModal();}
function openWardrobe(){S.draft=normalizeAvatar(S.profile.avatar);S.wardrobeTab='appearance';$('#player-name').value=S.profile.name;$('#player-team').value=S.profile.team;$('#player-name').disabled=S.connected;$('#player-team').disabled=S.connected;renderOptions();drawAvatar($('#wardrobe-avatar'),S.draft);$('#wardrobe-dialog').showModal();}
function renderOptions(){
  const group=CATALOG.groups[S.wardrobeTab], fullOutfit=Object.hasOwn(CATALOG.fullOutfits,S.draft.shirt);
  const tabHTML=Object.entries(CATALOG.groups).map(([key,g])=>`<button type="button" class="wardrobe-tab ${S.wardrobeTab===key?'selected':''}" data-tab="${key}" aria-pressed="${S.wardrobeTab===key}">${g.label}${key==='hair'?` <small>${CATALOG.options.hair.length}</small>`:''}</button>`).join('');
  const fields=group.fields.filter(key=>!(fullOutfit&&['bottom','pantsColor'].includes(key))&&!(key==='hatColor'&&S.draft.hat==='none'));
  const optionsHTML=fields.map(key=>{
    let values=CATALOG.options[key];
    if(key==='shirt') values=values.filter(v=>CATALOG.layers.shirt[S.draft.body][v]);
    return `<div class="option-group"><label>${LABELS[key]}${key==='hair'?` · ${values.length} 種`:''}</label><div class="option-buttons">${values.map(v=>{
      const color=CATALOG.colorFields.includes(key),name=key==='body'?(v==='female'?'女性':'男性'):NAMES[v];
      return `<button type="button" class="option-button ${color?'color-button':''} ${S.draft[key]===v?'selected':''}" data-key="${key}" data-value="${v}" aria-label="${LABELS[key]}：${name}" aria-pressed="${S.draft[key]===v}" ${color?`style="background:${COLORS[v]}" title="${name}"`:''}>${color?'':name}</button>`;
    }).join('')}</div></div>`;
  }).join('');
  let note='';
  if(S.wardrobeTab==='appearance') note='女性身形另有寬袖襯衫、長袍與連身洋裝。髮型與配件可自由搭配。';
  if(S.wardrobeTab==='clothes') note=fullOutfit?'套裝已包含下身，裙襬會跟著服裝顏色一起變換。':`${S.draft.body==='female'?'女性':'男性'}服裝版型 · 換身形時會自動使用對應部件。`;
  $('#avatar-options').innerHTML=`<div class="wardrobe-tabs" aria-label="角色設定分類">${tabHTML}</div><div class="wardrobe-option-page">${optionsHTML}</div>${note?`<p class="wardrobe-note">${note}</p>`:''}`;
  $$('.wardrobe-tab').forEach(b=>b.onclick=()=>{S.wardrobeTab=b.dataset.tab;renderOptions();});
  $$('.option-button').forEach(b=>b.onclick=()=>{
    S.draft[b.dataset.key]=b.dataset.value;
    if(b.dataset.key==='body') {S.draft.face=b.dataset.value;S.draft=normalizeAvatar(S.draft);}
    renderOptions();drawAvatar($('#wardrobe-avatar'),S.draft);
  });
}
$$('.close-dialog').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$$('.tab').forEach(b=>b.onclick=()=>{$$('.tab').forEach(t=>t.classList.toggle('active',t===b));S.filter=b.dataset.filter;renderRooms();});
$('#room-search').oninput=renderRooms;
$('#hero-create').onclick=openCreate;$('#edit-avatar').onclick=openWardrobe;$('#nav-wardrobe').onclick=openWardrobe;
$('#nav-lobby').onclick=()=>setView('lobby');$('#nav-settings').onclick=()=>{$('#directory-url').value=S.directory;$('#settings-dialog').showModal();};
$('#return-game').onclick=()=>setView('game');
$('#mobile-settings').onclick=()=>{$('#directory-url').value=S.directory;$('#settings-dialog').showModal();};
$('#direct-join').onclick=()=>{if(ensureProfile())$('#join-dialog').showModal();};
$('#profile-form').onsubmit=e=>{e.preventDefault();send({op:'profile',name:$('#player-name').value.trim(),team:$('#player-team').value.trim(),avatar:S.draft});};
$('#random-avatar').onclick=()=>{
  for(const [k,values] of Object.entries(CATALOG.options))S.draft[k]=values[Math.floor(Math.random()*values.length)];
  const shirts=Object.keys(CATALOG.layers.shirt[S.draft.body]);S.draft.shirt=shirts[Math.floor(Math.random()*shirts.length)];
  S.draft.face=S.draft.body;S.draft=normalizeAvatar(S.draft);renderOptions();drawAvatar($('#wardrobe-avatar'),S.draft);
};
$('#create-form').onsubmit=e=>{e.preventDefault();const players=Number($('#create-players').value),bots=Number($('#create-bots').value);if(bots>=players)return toast('AI 數量需小於總人數，記得留一個位置給自己。','error');send({op:'create',title:$('#create-title').value.trim(),players,bots,port:Number($('#create-port').value),public_host:$('#create-host').value.trim()});};
$('#join-form').onsubmit=e=>{e.preventDefault();S.roomTitle='遠方的猜數小聚';join($('#join-host').value.trim(),Number($('#join-port').value));$('#join-dialog').close();};
$('#settings-form').onsubmit=e=>{e.preventDefault();send({op:'directory',url:$('#directory-url').value.trim()});$('#settings-dialog').close();};
$('#practice-button').onclick=()=>{if(!ensureProfile())return;if(S.host)return toast('請先關閉目前的房間。','error');send({op:'create',title:'和 AI 的雙人練習',players:2,bots:1,port:15040,public_host:'127.0.0.1'});};
$('#leave-button').onclick=async()=>{if(S.connected&&S.phase!=='LOBBY'&&S.phase!=='OVER'&&!await confirmAction('確定離開這一局？','遊戲進行中離開會被判為棄權。','離開房間'))return;send({op:'leave'});};
$('#start-button').onclick=()=>send({op:'start'});
$('#close-room-button').onclick=async()=>{if(await confirmAction('關閉你主持的房間？','房間中的所有玩家都會斷線。','關閉房間'))send({op:'close_room'});};
$('#chat-form').onsubmit=e=>{e.preventDefault();const input=$('#chat-input'),text=input.value.trim();if(text){send({op:'action',kind:'chat',text});input.value='';}};
walking=new WalkRoom({map:WALK_MAP,surface:$('#walk-surface'),canvas:$('#walk-map'),actors:$('#walk-actors'),drawAvatar,
  onMove:point=>{if(S.connected&&S.phase==='LOBBY'&&S.walkOnline)send({op:'move',...point});},
  onSelect:pid=>{if(pid===S.me){openWardrobe();return;}S.selectedPlayer=S.selectedPlayer===pid?null:pid;renderInteractions();},
  onActorCreated:pid=>{const bubble=seatBubbles.get(pid);if(bubble&&bubble.expires>Date.now())renderBubble(pid,bubble,false);}
});
drawTavern($('#tavern-banner'));initInteractions();renderInteractions();
setInterval(tick,250);renderProfile();renderRooms();renderAction();connect();
