const assert=require('node:assert/strict'),W=require('../static/workspace.js');
assert.equal(W.routeID('workspace-os'),'os');
assert.equal(W.routeID('#workspace'),'');
assert.equal(W.routeID('trade-room'),null);
assert.equal(W.routeID('workspace-../admin'),null);
assert.equal(W.frameURL('/quant#coach','https://hazway.test'),'/quant?workspace=scanner#coach');
assert.equal(W.frameURL('/scanner#auto','https://hazway.test'),null);
assert.equal(W.frameURL('//elsewhere.example','https://hazway.test'),null);
assert.equal(W.frameURL('/api/secret?x=y','https://hazway.test'),null);
const m={id:'chart',title:'Chart',group:'Tools',href:'/quant',description:'Existing chart',native:false,owner:true,look:null};
assert.equal(W.validate({version:'hazway-workspace-v1',modules:[m,m,{...m,id:'bad',href:'//evil.tld'},{...m,id:'bad2',native:true}]}).length,1);
console.log('Workspace navigation: only canonical same-origin program destinations; native scanner views retained');

assert.equal(W.filterModules([m], 'existing chart').length,1);
assert.equal(W.filterModules([m], 'CHART tools').length,1);
assert.equal(W.filterModules([m], 'does not exist').length,0);
assert.equal(W.filterModules([m], '').length,1);
