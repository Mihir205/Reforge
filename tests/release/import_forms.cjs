const path=require('node:path');
const {createRequire}=require('node:module');
const assert=require('node:assert/strict');
const [root,work]=process.argv.slice(2);
const load=createRequire(path.resolve(root,'package.json'));
const {chromium}=load('playwright-core');
const {buildSync}=load('esbuild');
const checks=require(path.join(work,'checks.json'));
async function test() {
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    for (const side of ['before','after']) {
      const dir=path.join(work,side);
      const from=createRequire(path.join(dir,'package.json'));
      for (const profile of Object.values(checks.profiles)) {
        const mod=from(side==='before'?profile.host:profile.destination);
        for (const key of profile.values) assert.equal(typeof mod[key],'function',key);
      }
      for (const name of checks.examples) {
        const js=buildSync({entryPoints:[path.join(dir,name)],bundle:true,write:false,
          platform:'browser',define:{'process.env.NODE_ENV':'"development"'}}).outputFiles[0].text;
        const page=await browser.newPage({offline:true});
        const errors=[];
        page.on('pageerror',e=>errors.push(e.message));
        await page.addScriptTag({content:js});
        await page.waitForFunction(()=>window.result!==undefined,null,{timeout:4000})
          .catch(()=>{throw Error(side+' '+name+': '+errors.join(', '));});
        assert.deepEqual(errors,[],name);
        assert.equal(await page.evaluate(()=>window.result),42,side+' '+name);
        await page.close();
      }
    }
    console.log(JSON.stringify({chrome:browser.version(),passed:checks.examples}));
  } finally {await browser.close();}
}
test().catch(e=>{console.error(e);process.exitCode=1;});
