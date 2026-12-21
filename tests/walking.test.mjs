import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {walkable,clearPath,findRoute} from '../web/walk.js';
const map=JSON.parse(readFileSync(new URL('../web/assets/tavern-map.json',import.meta.url),'utf8'));
for(const point of map.spawns)assert.ok(walkable(map,point.x,point.y));
const start={x:200,y:350},goal={x:760,y:350};
assert.equal(clearPath(map,start,goal),false);
const route=findRoute(map,start,goal);assert.ok(route.length>1);assert.deepEqual(route.at(-1),goal);
let previous=start;for(const point of route){assert.ok(clearPath(map,previous,point));previous=point}
assert.deepEqual(findRoute(map,start,{x:400,y:350}),[]);
assert.deepEqual(findRoute(map,start,{x:0,y:0}),[]);
assert.deepEqual(findRoute(map,{x:200,y:460},{x:700,y:460}),[{x:700,y:460}]);
console.log('Walking routes: furniture detours, boundaries, spawns, and direct paths passed.');
