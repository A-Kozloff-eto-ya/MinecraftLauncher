const {chromium} = require('playwright');
const {resolve} = require('node:path');
const {mkdirSync} = require('node:fs');
process.chdir(resolve(__dirname, '../..'));
mkdirSync('build/ui-tests', {recursive:true});
const launchOptions = {headless:true};
if(process.env.CHROME_PATH) launchOptions.executablePath=process.env.CHROME_PATH;
const {createServer} = require('node:http');
const {extname,sep} = require('node:path');
const {readFile} = require('node:fs/promises');
const root=resolve('desktop_ui');
const mime={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp','.ttf':'font/ttf','.otf':'font/otf'};
function uiServer(){
 return createServer(async(req,res)=>{
  try{
   const path=resolve(root,new URL(req.url,'http://fixture').pathname.slice(1)||'index.html');
   const type=mime[extname(path)];
   if(!path.startsWith(root+sep)||!type)return res.writeHead(404).end();
   const bytes=await readFile(path);
   res.writeHead(200,{'Content-Type':type}).end(bytes);
  }catch{res.writeHead(404).end();}
 });
}
module.exports = {chromium, launchOptions, uiServer};
