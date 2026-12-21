const ROWS={up:0,left:1,down:2,right:3};
const INPUTS={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0],w:[0,-1],s:[0,1],a:[-1,0],d:[1,0]};

export function walkable(map,x,y){
  const b=map.bounds,r=map.radius;
  return x>=b.left&&x<=b.right&&y>=b.top&&y<=b.bottom&&!map.obstacles.some(o=>x>o.x-r&&x<o.x+o.w+r&&y>o.y-r&&y<o.y+o.h+r);
}
export function clearPath(map,a,b){
  // 檢查整段路徑的取樣點，斜走時也要避開家具邊角。
  const steps=Math.max(1,Math.ceil(Math.hypot(b.x-a.x,b.y-a.y)/5));
  for(let i=0;i<=steps;i++)if(!walkable(map,a.x+(b.x-a.x)*i/steps,a.y+(b.y-a.y)*i/steps))return false;
  return true;
}
export function findRoute(map,start,goal){
  if(!walkable(map,goal.x,goal.y))return [];
  if(clearPath(map,start,goal))return [goal];
  // 直線被擋時，找起點與終點各自走得到的格點。格點之間用 A* 繞過障礙。
  const b=map.bounds,g=map.grid,nx=Math.floor((b.right-b.left)/g)+1,ny=Math.floor((b.bottom-b.top)/g)+1;
  const points=[];
  for(let y=0;y<ny;y++)for(let x=0;x<nx;x++){const p={x:b.left+x*g,y:b.top+y*g};if(walkable(map,p.x,p.y))points.push({id:y*nx+x,...p})}
  const nearest=(point,canReach)=>points.filter(p=>canReach(p)).sort((a,b)=>Math.hypot(a.x-point.x,a.y-point.y)-Math.hypot(b.x-point.x,b.y-point.y))[0];
  const first=nearest(start,p=>clearPath(map,start,p)),last=nearest(goal,p=>clearPath(map,p,goal));
  if(!first||!last)return [];
  const nodes=new Map(points.map(p=>[p.id,p])),open=new Set([first.id]),cost=new Map([[first.id,0]]),previous=new Map();
  let reached=false;
  while(open.size){
    let current=null,best=Infinity;
    for(const id of open){const p=nodes.get(id),score=cost.get(id)+Math.hypot(p.x-last.x,p.y-last.y);if(score<best){best=score;current=id}}
    if(current===last.id){reached=true;break}open.delete(current);
    const p=nodes.get(current),cx=current%nx,cy=Math.floor(current/nx);
    for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1],[1,1],[-1,1],[1,-1],[-1,-1]]){
      if(cx+dx<0||cx+dx>=nx||cy+dy<0||cy+dy>=ny)continue;
      const id=(cy+dy)*nx+cx+dx,next=nodes.get(id);if(!next||!clearPath(map,p,next))continue;
      const distance=cost.get(current)+Math.hypot(next.x-p.x,next.y-p.y);
      if(distance<(cost.get(id)??Infinity)){cost.set(id,distance);previous.set(id,current);open.add(id)}
    }
  }
  if(!reached)return [];
  const route=[goal];let id=last.id;
  while(id!==undefined){const p=nodes.get(id);route.unshift({x:p.x,y:p.y});id=previous.get(id)}
  // 能直接走到較遠的路點時就略過中間格點，減少沿格線轉彎。
  const smooth=[];let anchor=start,index=0;
  while(index<route.length){let end=route.length-1;while(end>index&&!clearPath(map,anchor,route[end]))end--;smooth.push(route[end]);anchor=route[end];index=end+1}
  return smooth;
}

function paintRoom(canvas,map){
  const c=canvas.getContext('2d');c.imageSmoothingEnabled=false;
  const r=(x,y,w,h,color)=>{c.fillStyle=color;c.fillRect(x,y,w,h)};
  r(0,0,960,560,'#735033');
  for(let y=192;y<560;y+=32){r(0,y,960,3,'#4e3526');for(let x=((y/32)%2)*80;x<960;x+=160)r(x,y,3,32,'#5d3e29')}
  r(0,0,960,146,'#493329');
  for(let y=10;y<146;y+=28)for(let x=(y%56?0:-40);x<960;x+=84){r(x,y,80,25,'#543a2b');r(x+3,y+3,74,2,'#60412e')}
  r(0,0,960,12,'#94683e');r(0,142,960,9,'#a47442');r(0,151,960,5,'#34261e');
  [26,304,648,920].forEach(x=>{r(x,0,12,158,'#805632');r(x+3,0,3,158,'#a17241')});
  [124,732].forEach(x=>{r(x,24,100,92,'#2e241e');r(x+7,31,86,77,'#a77c43');r(x+13,37,74,64,'#d4ad64');r(x+47,31,6,77,'#5b402b');r(x+7,65,86,6,'#5b402b');r(x-6,116,112,8,'#a87843')});
  r(437,20,4,11,'#bc9554');r(408,31,64,53,'#bc8b4b');r(414,37,52,41,'#735037');r(429,45,22,18,'#e2bd78');r(425,42,5,8,'#e2bd78');r(450,42,5,8,'#e2bd78');r(434,63,12,7,'#e2bd78');
  [354,600].forEach(x=>{r(x,88,6,24,'#39291e');r(x-4,80,14,14,'#da9e49');r(x,72,6,16,'#f4d182')});
  // The bar stays outside the walkable floor.
  r(152,154,608,49,'#4b3222');r(142,142,628,17,'#c28c4a');r(145,145,621,4,'#e0ae64');
  for(let x=168;x<748;x+=76){r(x,166,61,29,'#704b2e');r(x+4,169,53,3,'#93643a')}
  [196,570,693].forEach(x=>{r(x,130,14,12,'#e9c786');r(x+14,132,5,7,'#bd9555');r(x+3,132,3,8,'#fff0b4')});r(398,133,36,7,'#d3b17a');
  // Furnishings match the collision rectangles in tavern-map.json.
  const table=map.obstacles[0];r(table.x+5,table.y+10,table.w,table.h,'#3e2c20');r(table.x,table.y,table.w,table.h,'#c08b4d');
  for(let y=table.y+5;y<table.y+table.h-5;y+=17){r(table.x+5,y,table.w-10,14,'#966337');r(table.x+9,y+2,table.w-18,2,'#ac7741')}
  r(table.x+63,table.y-27,48,21,'#9a693d');r(table.x+166,table.y-27,48,21,'#9a693d');r(table.x+63,table.y+table.h+8,48,21,'#9a693d');r(table.x+166,table.y+table.h+8,48,21,'#9a693d');
  [390,546].forEach(x=>{r(x,328,12,17,'#e0bc78');r(x+12,331,5,10,'#7a4f2b');r(x+2,329,4,12,'#ffe2a0')});r(451,341,55,22,'#d0af73');r(457,346,43,3,'#95713f');
  const barrel=map.obstacles[1];r(barrel.x+4,barrel.y,barrel.w-8,barrel.h,'#8a5d34');r(barrel.x,barrel.y+8,barrel.w,barrel.h-16,'#9e713f');[barrel.y+12,barrel.y+46].forEach(y=>r(barrel.x,y,barrel.w,6,'#493e30'));r(barrel.x+9,barrel.y+4,barrel.w-18,4,'#ba8a4e');
  const fire=map.obstacles[2];r(fire.x,fire.y,fire.w,fire.h,'#988168');r(fire.x+11,fire.y+15,fire.w-22,fire.h-15,'#2e251e');r(fire.x-6,fire.y-7,fire.w+12,10,'#bd9b70');
  r(fire.x+23,fire.y+40,33,14,'#d8853b');r(fire.x+30,fire.y+24,13,29,'#edac4e');r(fire.x+39,fire.y+36,10,18,'#ffe399');r(fire.x+50,fire.y+31,7,21,'#c86c32');
  r(810,461,89,39,'#947047');r(816,467,77,27,'#ae8753');r(823,471,63,3,'#d5ac6a');
  for(const [x,y] of [[136,486],[755,273],[655,493],[258,240]]){r(x,y,8,2,'#956943');r(x+13,y+6,4,2,'#5e402c')}
}

export class WalkRoom {
  constructor({map,surface,canvas,actors,onMove,onSelect,onActorCreated,drawAvatar}){
    Object.assign(this,{map,surface,canvas,root:actors,onMove,onSelect,onActorCreated,drawAvatar});
    this.actors=new Map();this.positions={};this.keys=new Set();this.route=[];this.enabled=false;this.visible=true;this.online=false;this.lastSend=0;this.lastSent='';this.lastFrame=0;
    this.reduceMotion=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    canvas.width=map.width;canvas.height=map.height;paintRoom(canvas,map);
    surface.addEventListener('pointerdown',e=>{
      if(e.target.closest('.walker')||!this.active())return;
      const box=surface.getBoundingClientRect(),goal={x:(e.clientX-box.left)/box.width*map.width,y:(e.clientY-box.top)/box.height*map.height};
      surface.focus({preventScroll:true});this.keys.clear();const me=this.actors.get(this.me);if(!me)return;
      this.route=findRoute(map,me,goal);const marker=document.querySelector('#walk-destination');
      marker.hidden=!this.route.length;if(this.route.length){marker.style.left=`${goal.x/map.width*100}%`;marker.style.top=`${goal.y/map.height*100}%`}
      document.querySelector('#walk-tip').textContent=this.route.length?'走過去囉！點選其他旅人也可以互動。':'請點可通行的木地板，桌子與吧台旁要繞著走。';
    });
    window.addEventListener('keydown',e=>{const key=e.key.length===1?e.key.toLowerCase():e.key;if(!INPUTS[key]||e.ctrlKey||e.metaKey||e.altKey||!this.active()||this.editing(e.target))return;e.preventDefault();if(!this.keys.has(key)){this.route=[];this.nudge(INPUTS[key],3)}this.keys.add(key)});
    window.addEventListener('keyup',e=>this.keys.delete(e.key.length===1?e.key.toLowerCase():e.key));
    window.addEventListener('blur',()=>this.stop());document.addEventListener('visibilitychange',()=>{if(document.hidden)this.stop()});
    document.querySelectorAll('[data-walk-key]').forEach(button=>{
      button.addEventListener('pointerdown',e=>{if(!this.active())return;e.preventDefault();button.setPointerCapture(e.pointerId);this.route=[];const key=button.dataset.walkKey;this.keys.add(key);this.nudge(INPUTS[key],12)});
      for(const event of ['pointerup','pointercancel','lostpointercapture'])button.addEventListener(event,()=>this.keys.delete(button.dataset.walkKey));
    });
    requestAnimationFrame(time=>this.frame(time));
  }
  editing(element){return element?.matches('input,textarea,select,[contenteditable="true"]')}
  active(){return this.enabled&&this.visible&&!document.hidden&&!document.querySelector('dialog[open]')}
  setVisible(value){this.visible=value;if(!value)this.stop()}
  stop(){this.keys.clear();this.route=[];const marker=document.querySelector('#walk-destination');if(marker)marker.hidden=true}
  update({enabled,me,players,avatars,selected}){
    this.enabled=enabled;this.me=me;if(!enabled)this.stop();
    if(!players.length){this.positions={};this.lastSent='';}
    const ids=new Set(players.map(p=>p.id));
    for(const [id,actor] of this.actors)if(!ids.has(id)){actor.node.remove();this.actors.delete(id)}
    players.forEach((p,i)=>{
      let actor=this.actors.get(p.id);
      if(!actor){
        const node=document.createElement('div');node.className='walker';node.dataset.playerId=p.id;
        const bubble=document.createElement('div');bubble.className='seat-bubble';bubble.hidden=true;
        const button=document.createElement('button');button.className='walker-button seat-avatar-button';
        const cv=document.createElement('canvas');cv.width=cv.height=64;cv.setAttribute('aria-hidden','true');button.append(cv);
        const name=document.createElement('span');name.className='walker-name';node.append(bubble,button,name);this.root.append(node);
        button.addEventListener('click',()=>this.onSelect(p.id));
        const position=this.positions[p.id]||this.map.spawns[i%this.map.spawns.length];actor={...position,direction:position.direction||'down',moving:false,target:{...position},node,button,canvas:cv,name,lastRemote:0,pose:''};this.actors.set(p.id,actor);this.onActorCreated(p.id);
      }
      actor.name.textContent=p.name+(p.id===me?' · 你':'');actor.name.title=p.name;actor.avatar=avatars[p.id];
      actor.node.classList.toggle('me',p.id===me);actor.node.classList.toggle('selected',p.id===selected);
      actor.button.setAttribute('aria-label',p.id===me?'調整我的造型':`向 ${p.name} 互動`);actor.button.disabled=!enabled;
      if(p.id!==me)actor.button.setAttribute('aria-pressed',String(p.id===selected));
    });
  }
  sync(positions,online){
    this.online=online;
    if(positions&&Object.keys(positions).length===0)this.positions={};
    for(const [id,point] of Object.entries(positions||{})){
      if(!point||!Number.isFinite(point.x)||!Number.isFinite(point.y)||!walkable(this.map,point.x,point.y)||!Object.hasOwn(ROWS,point.direction))continue;
      this.positions[id]={...point};
      const actor=this.actors.get(id);if(!actor)continue;
      // 自己先依輸入移動，差距太大才校正。其他角色把新座標當成動畫的下一個目標。
      if(id===this.me){if(Math.hypot(actor.x-point.x,actor.y-point.y)>55){actor.x=point.x;actor.y=point.y;this.stop()}}
      else{actor.target={...point};actor.direction=point.direction;actor.remoteMoving=Boolean(point.moving);actor.lastRemote=performance.now()}
    }
  }
  nudge(vector,distance){
    const me=this.actors.get(this.me);if(!me)return;
    const length=Math.hypot(...vector);if(!length)return;
    // 正規化方向，斜走和直走才會用相同速度。碰到障礙時，逐軸測試是否能貼邊移動。
    const dx=vector[0]/length*distance,dy=vector[1]/length*distance,goal={x:me.x+dx,y:me.y+dy};
    if(clearPath(this.map,me,goal)){me.x=goal.x;me.y=goal.y}
    else{const horizontal={x:goal.x,y:me.y};if(clearPath(this.map,me,horizontal))me.x=horizontal.x;const vertical={x:me.x,y:goal.y};if(clearPath(this.map,me,vertical))me.y=vertical.y}
    me.direction=Math.abs(dx)>Math.abs(dy)?dx>0?'right':'left':dy>0?'down':'up';
  }
  frame(time){
    const dt=Math.min(.25,(time-(this.lastFrame||time))/1000);this.lastFrame=time;
    const self=this.actors.get(this.me),active=this.active();
    if(!active)this.stop();
    if(self&&active){
      const before={x:self.x,y:self.y};let dx=0,dy=0;
      for(const key of this.keys){dx+=INPUTS[key][0];dy+=INPUTS[key][1]}
      if(dx||dy)this.nudge([dx,dy],this.map.speed*dt);
      else if(this.route.length){const goal=this.route[0],distance=Math.hypot(goal.x-self.x,goal.y-self.y);if(distance<=this.map.speed*dt){self.x=goal.x;self.y=goal.y;this.route.shift()}else this.nudge([goal.x-self.x,goal.y-self.y],this.map.speed*dt);if(!this.route.length)document.querySelector('#walk-destination').hidden=true}
      self.moving=Math.hypot(self.x-before.x,self.y-before.y)>.05;
    }else if(self)self.moving=false;
    // 動畫逐幀更新，網路送座標有間隔，而且只在位置或動作變更時通知。
    if(self&&this.enabled&&this.online&&time-this.lastSend>=100){
      const data={x:Math.round(self.x*10)/10,y:Math.round(self.y*10)/10,direction:self.direction,moving:self.moving},signature=JSON.stringify(data);
      if(signature!==this.lastSent){this.onMove(data);this.lastSent=signature;this.lastSend=time}
    }
    if(this.enabled&&this.visible)for(const [id,actor] of this.actors){
      if(id!==this.me){const dx=actor.target.x-actor.x,dy=actor.target.y-actor.y;actor.x+=dx*Math.min(1,dt*14);actor.y+=dy*Math.min(1,dt*14);actor.moving=Math.hypot(dx,dy)>.6||(actor.remoteMoving&&time-actor.lastRemote<400)}
      actor.node.style.left=`${actor.x/this.map.width*100}%`;actor.node.style.top=`${actor.y/this.map.height*100}%`;actor.node.style.zIndex=String(Math.round(actor.y));
      actor.node.classList.toggle('edge-left',actor.x<this.map.width*.15);actor.node.classList.toggle('edge-right',actor.x>this.map.width*.85);
      const frame=actor.moving&&!this.reduceMotion?1+Math.floor(time/100)%8:0,row=ROWS[actor.direction],pose=JSON.stringify([actor.avatar,frame,row]);
      if(pose!==actor.pose){actor.pose=pose;this.drawAvatar(actor.canvas,actor.avatar,{frame,row})}
    }
    requestAnimationFrame(next=>this.frame(next));
  }
}
