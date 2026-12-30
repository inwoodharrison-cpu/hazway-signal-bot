const fs=require('fs'),assert=require('assert');
const html=fs.readFileSync(require('path').join(__dirname,'../scanner.html'),'utf8');
const match=html.match(/Rr=([^\n]+?),ago=/);
assert(match,'paper R formatter present');
const Rr=eval(match[1]);
assert.strictEqual(Rr(null),'—');assert.strictEqual(Rr(undefined),'—');
assert.strictEqual(Rr(0),'0.00R');assert.strictEqual(Rr(1.25),'+1.25R');
assert.strictEqual(Rr(-.5),'-0.50R');assert.strictEqual(Rr(NaN),'—');
console.log('PASS Scanner recorded unknown R is not displayed as a fabricated zero');
