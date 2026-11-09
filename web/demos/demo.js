const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const themes = {
  town:{label:'WELCOME TO OUR LITTLE TOWN',title:'下一場冒險，<br>從這裡集合。',description:'挑一個造型，找幾位朋友。<br>一起猜出今天的幸運數字。',caption:'GREENFIELD / 集合廣場',notice:'小鎮廣播',message:'第一次來嗎？先替自己換個造型，再到房間裡跟大家打聲招呼。'},
  rpg:{label:'THE GUILD IS WAITING FOR YOU',title:'旅人，歇歇腳。<br>今晚來場對決？',description:'爐火已點亮，隊友正等著你。<br>用智慧解開四位數的謎題。',caption:'THE LUCKY BULL / 冒險者酒館',notice:'公會委託',message:'招募擅長推理的冒險者！加入一支小隊，今晚的傳說由你寫下。'},
  arcade:{label:'INSERT COIN? JUST BRING YOUR FRIENDS.',title:'玩家已就緒。<br>就差你一位！',description:'換上你的專屬造型。<br>下一個猜數字高手就是你。',caption:'NEON DISTRICT / 連線基地',notice:'系統公告',message:'PLAYER 01 已登入。找一個房間，準備挑戰你的最高紀錄。'}
};
let currentTheme='town',currentAvatar=0,toastTimer;
function toast(message){clearTimeout(toastTimer);$('#toast').textContent=message;$('#toast').hidden=false;toastTimer=setTimeout(()=>$('#toast').hidden=true,3000)}
function setTheme(theme){
  currentTheme=Object.hasOwn(themes,theme)?theme:'town';
  document.body.dataset.theme=currentTheme;
  $$('.theme-switch button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.theme===currentTheme)));
  const t=themes[currentTheme];$('#hero-label').textContent=t.label;$('#hero-title').innerHTML=t.title;$('#hero-description').innerHTML=t.description;$('#scene-caption').textContent=t.caption;$('.notice b').textContent=t.notice;$('#notice-copy').textContent=t.message;
  const url=new URL(location.href);url.searchParams.set('theme',currentTheme);history.replaceState(null,'',url);drawLandscape();
}
$$('.theme-switch button').forEach(b=>b.addEventListener('click',()=>setTheme(b.dataset.theme)));
$('#font-select').addEventListener('change',e=>{document.body.dataset.font=e.target.value;});
$$('.room-filters button').forEach(b=>b.addEventListener('click',()=>{
  $$('.room-filters button').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b))});
  $$('.room-card').forEach(card=>card.hidden=b.dataset.filter!=='all'&&card.dataset.status!==b.dataset.filter);
}));
$('#refresh').addEventListener('click',()=>toast('範例房間已更新，隊友還在等你！'));
function openRoom(name,creating){$('#dialog-title').textContent=name;$('#room-name-label').hidden=!creating;$('#room-dialog').showModal()}
$('#hero-create').addEventListener('click',()=>openRoom('建立我的房間',true));
$$('.join-room').forEach(b=>b.addEventListener('click',()=>openRoom(b.dataset.room,false)));
$('#room-dialog').addEventListener('click',e=>{if(e.target===$('#room-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}});

// The scenery uses a fixed pixel grid, without external image assets.
function drawLandscape(){
  const c=$('#landscape').getContext('2d');c.imageSmoothingEnabled=false;
  const rect=(x,y,w,h,color)=>{c.fillStyle=color;c.fillRect(x,y,w,h)};
  const poly=(points,color)=>{c.fillStyle=color;c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.closePath();c.fill()};
  const cloud=(x,y)=>{rect(x,y,40,8,'#ecf5dc');rect(x+8,y-8,24,8,'#ecf5dc');rect(x+16,y-12,12,4,'#ecf5dc')};
  function tree(x,y,scale=1){c.save();c.translate(x,y);c.scale(scale,scale);rect(-3,0,6,27,'#886c47');rect(-17,-20,34,30,'#71965a');rect(-23,-12,46,18,'#71965a');rect(-13,-28,26,10,'#8aab67');rect(-19,3,38,7,'#567c4b');rect(2,10,3,10,'#65573c');c.restore()}
  if(currentTheme==='town'){
    rect(0,0,640,180,'#c5e4dd');cloud(45,30);cloud(298,26);cloud(565,35);
    poly([[0,108],[80,72],[160,103],[245,70],[310,94],[402,68],[485,89],[567,62],[640,97],[640,180],[0,180]],'#a5c99b');
    poly([[0,125],[90,98],[185,121],[300,101],[405,116],[520,91],[640,115],[640,180],[0,180]],'#95ba7b');
    rect(0,137,640,43,'#8fab68');rect(0,137,640,3,'#bdd58a');
    poly([[365,129],[421,129],[454,180],[303,180]],'#ddcb94');rect(341,155,91,3,'#c6b57f');
    rect(467,82,102,56,'#e9d5a3');rect(462,81,112,6,'#78584c');poly([[454,82],[470,68],[478,68],[490,56],[550,56],[562,68],[572,68],[585,82]],'#a9604d');
    rect(475,70,89,4,'#bd795c');rect(493,62,52,4,'#c58a65');rect(512,105,20,33,'#795d48');rect(516,108,12,30,'#504f40');rect(482,99,18,17,'#a6c8ba');rect(541,99,18,17,'#a6c8ba');rect(490,99,2,17,'#776548');rect(549,99,2,17,'#776548');rect(560,46,8,23,'#8d6855');
    tree(603,108,1.5);tree(315,116,1.1);tree(588,150,.6);tree(450,127,.7);
    rect(365,103,4,27,'#836446');rect(352,96,32,16,'#a98253');rect(356,100,24,3,'#d6bf82');rect(356,106,14,2,'#655c3b');
    for(let i=0;i<35;i++){let x=(i*71+13)%640,y=145+(i*17)%31;if(x>310&&x<445)continue;rect(x,y,2,3,'#657f4d');if(i%3===0){rect(x-1,y-2,4,3,i%2?'#efd18c':'#f3e7bd');rect(x,y-1,2,1,'#d49759')}}
    // A quiet pond at the far right.
    poly([[554,170],[565,159],[614,159],[633,170],[640,180],[542,180]],'#8ebeb1');rect(573,164,24,2,'#c4d9b8');rect(609,174,18,2,'#c4d9b8');
  }else if(currentTheme==='rpg'){
    rect(0,0,640,180,'#3d2c24');
    for(let y=0;y<130;y+=18)for(let x=-30+(y%36?18:0);x<640;x+=42){rect(x,y,40,16,'#493329');rect(x+2,y+2,36,1,'#54392d')}
    rect(0,0,640,8,'#745137');rect(0,68,640,6,'#6a4832');rect(0,74,640,3,'#2b211d');
    [302,454,610].forEach(x=>{rect(x,0,11,140,'#765037');rect(x+3,0,2,140,'#8b6140')});
    rect(0,138,640,42,'#6b4d34');for(let y=140;y<180;y+=12){rect(0,y,640,2,'#473425');for(let x=(y%24)*12;x<640;x+=88)rect(x,y,2,12,'#4e3928')}
    // Amber windows and a hearth.
    [336,500].forEach(x=>{rect(x,32,49,60,'#251f1c');rect(x+4,37,41,50,'#af8248');rect(x+8,41,33,41,'#d3ab63');rect(x+23,37,3,50,'#4d3927');rect(x+4,58,41,4,'#4d3927');rect(x-3,90,55,5,'#8a5f3b')});
    rect(548,92,56,48,'#8b7760');rect(555,103,41,37,'#28211d');rect(541,88,70,7,'#a18b6c');rect(555,135,40,5,'#5d3e2b');poly([[565,134],[563,123],[570,125],[575,111],[583,122],[587,116],[592,134]],'#d88b42');poly([[572,134],[577,121],[582,127],[584,134]],'#f6cf79');
    // Hanging guild sign, bar and stools.
    rect(420,12,4,13,'#b28b55');rect(397,23,52,31,'#91613b');rect(401,27,44,23,'#b1854b');poly([[417,29],[428,34],[426,43],[420,48],[413,43],[410,34]],'#dbc17d');rect(416,34,9,3,'#795137');
    rect(386,113,132,10,'#a47946');rect(392,123,120,20,'#573c2b');rect(403,143,6,14,'#32291f');rect(491,143,6,14,'#32291f');[410,448,486].forEach(x=>{rect(x,147,20,5,'#956a3d');rect(x+4,152,3,12,'#4d3728');rect(x+14,152,3,12,'#4d3728')});
    [321,462].forEach(x=>{rect(x,84,3,18,'#ad8149');rect(x-3,79,9,8,'#e6ac55');rect(x,75,4,7,'#ffda80')});
    rect(396,106,6,7,'#cdb681');rect(500,104,6,9,'#cdb681');rect(434,107,15,3,'#c3aa74');
  }else{
    rect(0,0,640,180,'#18172f');rect(0,110,640,70,'#211a3b');
    for(let i=0;i<65;i++)rect((i*73+7)%640,(i*19+5)%95,1,1,i%3?'#615c8d':'#c8a4de');
    rect(512,23,35,35,'#8769a3');rect(508,30,43,20,'#8769a3');rect(508,40,43,3,'#b68bbd');rect(518,31,35,3,'#b68bbd');
    for(let i=0;i<11;i++){const x=280+i*35,h=35+(i*29)%60;rect(x,115-h,30,h,'#2c284b');rect(x+4,117-h,22,2,'#58466c');for(let y=122-h;y<110;y+=10)for(let z=0;z<3;z++)if((i+y+z)%3)rect(x+4+z*8,y,3,4,i%2?'#9a638f':'#527690')}
    rect(0,119,640,2,'#805eac');for(let y=125;y<180;y+=10)rect(0,y,640,1,'#62417d');for(let x=80;x<900;x+=80)poly([[400,120],[x,180],[x+1,180]],'#62417d');
    // Neon arcade entrance, with pixel marquee.
    rect(443,61,147,70,'#302a4c');rect(448,66,137,62,'#171c34');rect(439,55,155,14,'#c174b7');rect(443,58,147,8,'#34264c');rect(450,60,90,3,'#f4b4cc');rect(548,60,34,3,'#9aeecc');
    rect(454,77,46,49,'#684483');rect(458,81,38,38,'#25324c');rect(460,84,34,3,'#7dd2cb');rect(505,77,67,49,'#555083');rect(510,82,57,44,'#211c39');rect(537,82,3,44,'#7973a0');
    rect(438,127,156,5,'#8e6aa7');rect(449,133,135,3,'#55356c');
    // Two little arcade cabinets.
    [335,383].forEach((x,i)=>{rect(x,97,28,36,i?'#7c5599':'#548b91');rect(x+3,100,22,18,'#1b2239');rect(x+5,102,18,13,i?'#d59aca':'#a8e78d');rect(x-2,119,32,6,'#b890c7');rect(x+3,125,23,16,'#4b3e68');rect(x+7,118,2,4,'#e5c2db');rect(x+19,121,3,2,'#e9dd85')});
    rect(603,72,4,66,'#8460a8');rect(596,64,18,14,'#b3e2ce');rect(599,67,12,8,'#e4fbdc');
  }
}

// Render the existing LPC avatar layers; this demo does not change saved profiles.
const catalog=await fetch('../assets/avatar-catalog.json').then(r=>{if(!r.ok)throw Error('角色目錄載入失敗');return r.json()});
const samples=[
  {...catalog.default,body:'female',face:'female',hair:'long_straight',hairColor:'brown',shirt:'dress',shirtColor:'pink',hat:'tiara',hatColor:'gold'},
  {...catalog.default,body:'female',face:'female',hair:'pigtails',hairColor:'gold',shirt:'blouse',shirtColor:'cream',bottom:'skirt',pantsColor:'teal'},
  {...catalog.default,hair:'messy',hairColor:'silver',shirt:'longsleeve',shirtColor:'purple',hat:'wizard',hatColor:'purple'},
  {...catalog.default,hair:'curly_short',hairColor:'black',shirt:'buttoned',shirtColor:'blue',skin:'warm'}
];
const imageCache=new Map(),partCache=new Map();
async function part(name,color){
  const key=name+color;if(partCache.has(key))return partCache.get(key);
  const promise=(async()=>{if(!imageCache.has(name))imageCache.set(name,new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(Error('角色圖層載入失敗：'+name));img.src='../assets/lpc/'+name+'.png'}));
    const img=await imageCache.get(name),cv=document.createElement('canvas');cv.width=cv.height=64;const ctx=cv.getContext('2d');ctx.drawImage(img,0,128,64,64,0,0,64,64);
    if(color){const pix=ctx.getImageData(0,0,64,64),rgb=color.match(/\w\w/g).map(v=>parseInt(v,16));for(let i=0;i<pix.data.length;i+=4){if(!pix.data[i+3])continue;const light=.299*pix.data[i]+.587*pix.data[i+1]+.114*pix.data[i+2];if(light<42)continue;for(let j=0;j<3;j++)pix.data[i+j]=Math.min(255,rgb[j]*(.22+light/235))}ctx.putImageData(pix,0,0)}return cv})();partCache.set(key,promise);return promise;
}
async function renderAvatar(canvas){
  const a=samples[Number(canvas.dataset.avatar)===0?currentAvatar:Number(canvas.dataset.avatar)],L=catalog.layers,C=catalog.colors,full=Object.hasOwn(catalog.fullOutfits,a.shirt);
  const layers=[[L.body[a.body],C[a.skin]],[L.face[a.face],C[a.skin]],[full?catalog.fullOutfits[a.shirt]:L.bottom[a.body][a.bottom],C[full?a.shirtColor:a.pantsColor]],[L.shoes[a.body][a.shoes],C.black],[L.shirt[a.body][a.shirt],C[a.shirtColor]],[L.hair[a.hair],C[a.hairColor]],...(L.hairExtras[a.hair]||[]).map(n=>[n,C[a.hairColor]]),[L.hat[a.hat],C[a.hatColor]]];
  const parts=await Promise.all(layers.filter(([name])=>name).map(([name,color])=>part(name,color))),ctx=canvas.getContext('2d');ctx.clearRect(0,0,64,64);parts.forEach(p=>ctx.drawImage(p,0,0));
}
$('#change-avatar').addEventListener('click',async()=>{currentAvatar=(currentAvatar+1)%samples.length;await Promise.all($$('.avatar[data-avatar="0"]').map(renderAvatar));toast('換好了！這個造型也很適合你。')});
setTheme(new URLSearchParams(location.search).get('theme'));
try{await Promise.all($$('.avatar').map(renderAvatar))}catch(error){toast(error.message);console.error(error)}
