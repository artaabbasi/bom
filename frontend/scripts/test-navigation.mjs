import {build} from 'esbuild';
import {spawnSync} from 'node:child_process';
const bundle=await build({entryPoints:['tests/navigation.test.tsx'],bundle:true,packages:'external',write:false,platform:'node',format:'esm',target:'node22',loader:{'.css':'empty'}});
const result=spawnSync(process.execPath,['--input-type=module'],{input:bundle.outputFiles[0].text,encoding:'utf8'});
process.stdout.write(result.stdout||'');process.stderr.write(result.stderr||'');process.exit(result.status||0);
