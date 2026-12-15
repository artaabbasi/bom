import { build } from 'esbuild';
import { spawnSync } from 'node:child_process';
const bundle=await build({entryPoints:['tests/presentation.test.ts'],bundle:true,write:false,platform:'node',format:'esm',target:'node22'});
for(const TZ of ['UTC','Asia/Tehran','America/Los_Angeles']) {
  console.log(`Calendar and display tests, TZ=${TZ}`);
  const result=spawnSync(process.execPath,['--input-type=module'],{input:bundle.outputFiles[0].text,encoding:'utf8',env:{...process.env,TZ}});
  process.stdout.write(result.stdout||'');process.stderr.write(result.stderr||'');
  if(result.status!==0)process.exit(result.status||1);
}
