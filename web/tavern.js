// Original pixel scenery. Sized in logical pixels and enlarged without smoothing.
export function drawTavern(canvas) {
  if (!canvas) return;
  const c=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
  c.save();c.scale(w/640,h/180);c.imageSmoothingEnabled=false;
  const rect=(x,y,width,height,color)=>{c.fillStyle=color;c.fillRect(x,y,width,height)};
  const poly=(points,color)=>{c.fillStyle=color;c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.closePath();c.fill()};
  rect(0,0,640,180,'#3d2c24');
  for(let y=0;y<138;y+=18)for(let x=-30+(y%36?18:0);x<640;x+=42){rect(x,y,40,16,'#493329');rect(x+2,y+2,36,1,'#54392d')}
  rect(0,0,640,8,'#745137');rect(0,68,640,6,'#6a4832');rect(0,74,640,3,'#2b211d');
  [302,454,610].forEach(x=>{rect(x,0,11,140,'#765037');rect(x+3,0,2,140,'#8b6140')});
  rect(0,138,640,42,'#6b4d34');
  for(let y=140;y<180;y+=12){rect(0,y,640,2,'#473425');for(let x=(y%24)*12;x<640;x+=88)rect(x,y,2,12,'#4e3928')}
  [336,500].forEach(x=>{rect(x,32,49,60,'#251f1c');rect(x+4,37,41,50,'#af8248');rect(x+8,41,33,41,'#d3ab63');rect(x+23,37,3,50,'#4d3927');rect(x+4,58,41,4,'#4d3927');rect(x-3,90,55,5,'#8a5f3b')});
  rect(548,92,56,48,'#8b7760');rect(555,103,41,37,'#28211d');rect(541,88,70,7,'#a18b6c');rect(555,135,40,5,'#5d3e2b');poly([[565,134],[563,123],[570,125],[575,111],[583,122],[587,116],[592,134]],'#d88b42');poly([[572,134],[577,121],[582,127],[584,134]],'#f6cf79');
  rect(420,12,4,13,'#b28b55');rect(397,23,52,31,'#91613b');rect(401,27,44,23,'#b1854b');poly([[417,29],[428,34],[426,43],[420,48],[413,43],[410,34]],'#dbc17d');rect(416,34,9,3,'#795137');
  rect(386,113,132,10,'#a47946');rect(392,123,120,20,'#573c2b');rect(403,143,6,14,'#32291f');rect(491,143,6,14,'#32291f');[410,448,486].forEach(x=>{rect(x,147,20,5,'#956a3d');rect(x+4,152,3,12,'#4d3728');rect(x+14,152,3,12,'#4d3728')});
  [321,462].forEach(x=>{rect(x,84,3,18,'#ad8149');rect(x-3,79,9,8,'#e6ac55');rect(x,75,4,7,'#ffda80')});rect(396,106,6,7,'#cdb681');rect(500,104,6,9,'#cdb681');rect(434,107,15,3,'#c3aa74');
  c.restore();
}
