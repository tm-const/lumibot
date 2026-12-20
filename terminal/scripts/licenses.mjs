import {readFile,readdir,writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'..');
const lock=JSON.parse(await readFile(resolve(root,'package-lock.json'),'utf8'));
const sections=['Third-party dependency notices\n\nThis application is GPL-3.0. Original dependency licenses follow.\n'];
for(const [path,metadata] of Object.entries(lock.packages)){
 if(!path||metadata.dev)continue;
 const dir=resolve(root,path);let entries=[];try{entries=await readdir(dir)}catch{continue}
 const files=entries.filter(name=>/^(license|licence|copying|notice)(\.|$)/i.test(name));
 sections.push(`\n${metadata.name??path.replace('node_modules/','')} ${metadata.version}\nLicense: ${metadata.license??'inspect upstream package'}\n`);
 for(const name of files){try{sections.push('\n'+await readFile(resolve(dir,name),'utf8'))}catch{}}
}
await mkdir(resolve(root,'public'),{recursive:true});
await writeFile(resolve(root,'public/third-party-notices.txt'),sections.join('\n'));
console.log('Dependency notices collected from installed runtime packages');
