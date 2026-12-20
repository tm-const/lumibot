/** Start an isolated synthetic server with ephemeral auth; never print or persist its token. */
import {spawn} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {mkdir,open,access} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
const root=fileURLToPath(new URL('../../',import.meta.url));
const token=randomBytes(32).toString('hex');
const state=resolve(root,'.cache/phase6/e2e-'+Date.now());
await mkdir(resolve(root,'artifacts/phase6'),{recursive:true});
const log=await open(resolve(root,'artifacts/phase6/server.log'),'w');
const port='8766';
const env={...process.env,QUANT_TERMINAL_ADMIN_TOKEN:token,QUANT_TERMINAL_TEST_TOKEN:token,
 QUANT_TERMINAL_TEST_URL:'http://127.0.0.1:'+port,PYTHON_DOTENV_DISABLED:'1',LUMIBOT_DISABLE_DOTENV:'1',
 MPLCONFIGDIR:resolve(root,'.matplotlib'),XDG_CACHE_HOME:resolve(root,'.cache'),
 LUMIBOT_CACHE_FOLDER:resolve(root,'.cache/lumibot')};
if(!env.PLAYWRIGHT_CHROMIUM_EXECUTABLE&&process.platform==='darwin'){
 const candidate='/Applications/Brave Browser.app/Contents/MacOS/Brave Browser';
 try{await access(candidate);env.PLAYWRIGHT_CHROMIUM_EXECUTABLE=candidate}catch{}
}
const server=spawn(resolve(root,'.venv/bin/python'),['-m','quant_lab.terminal','--demo','--state-dir',state,'--port',port],{cwd:root,env,stdio:['ignore',log.fd,log.fd]});
try{
 let ready=false;
 for(let n=0;n<240;n++){
  if(server.exitCode!==null)throw new Error('Synthetic server stopped; inspect artifacts/phase6/server.log');
  try{const response=await fetch(env.QUANT_TERMINAL_TEST_URL+'/api/v1/system/health');if(response.ok){ready=true;break}}catch{}
  await new Promise(r=>setTimeout(r,250));
 }
 if(!ready)throw new Error('Synthetic server startup timed out');
 const args=process.argv.slice(2);
 const test=spawn(resolve(root,'terminal/node_modules/.bin/playwright'),['test',...args],{cwd:resolve(root,'terminal'),env,stdio:'inherit'});
 const code=await new Promise(r=>test.on('exit',r));process.exitCode=code??1;
}finally{server.kill('SIGTERM');await new Promise(r=>setTimeout(r,500));if(server.exitCode===null)server.kill('SIGKILL');await log.close()}
