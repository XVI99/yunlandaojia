/* Executes the four clients' real API modules against the running gateway. This is not a browser/UI test. */
const fs=require('fs'),path=require('path'),vm=require('vm'),crypto=require('crypto');
const root=path.resolve(__dirname,'..'),cfg=JSON.parse(fs.readFileSync(path.join(root,'.runtime/runtime.json'),'utf8'));
const ts=require(path.join(root,'jzo2o-front/jzo2o-yunying/node_modules/typescript'));
function token(id,type){const enc=o=>Buffer.from(JSON.stringify(o)).toString('base64url');const body=enc({alg:'HS256',typ:'JWT'})+'.'+enc({user:{id,userType:type,name:'Y29udHJhY3QtdGVzdA=='},exp:Math.floor(Date.now()/1000)+3600});return body+'.'+crypto.createHmac('sha256',cfg[type===4?'COURSE_OPERATION_JWT_KEY':'COURSE_CUSTOMER_JWT_KEY']).update(body).digest('base64url');}
async function load(relative,id,type,typescript=false){
 const jwt=token(id,type);let requests=0;const send=async o=>{let url=o.url.startsWith('/api/')?'http://127.0.0.1:11500'+o.url.slice(4):o.url.startsWith('http')?o.url:'http://127.0.0.1:11500'+o.url;const method=(o.method||'GET').toUpperCase();const data=o.params||o.data||{};if(method==='GET'&&Object.keys(data).length)url+=(url.includes('?')?'&':'?')+new URLSearchParams(data);requests++;const response=await fetch(url,{method,headers:{Authorization:jwt,'Content-Type':'application/json'},body:method==='GET'?undefined:JSON.stringify(data),signal:AbortSignal.timeout(20000)});const json=await response.json();if(!response.ok||json.code!==200)throw Error(`${method} ${new URL(url).pathname}: ${response.status}, code=${json.code}`);return {statusCode:response.status,data:json};};
 const quiet={log(){},error:console.error,warn(){}};
 const context=vm.createContext({console:quiet,setTimeout,clearTimeout,getCurrentPages:()=>[{route:'pages/login/index'}],uni:{getStorageSync:()=>jwt,showToast(){},navigateTo(){},redirectTo(){},removeStorageSync(){},request(o){const promise=send(o).then(res=>{o.success?.(res);return res;});promise.catch(e=>o.fail?.(e));return promise;}}});
 const cache=new Map();async function module(file){file=path.resolve(file);if(cache.has(file))return cache.get(file);let source=fs.readFileSync(file,'utf8');if(file.endsWith('.ts'))source=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2020}}).outputText;const mod=new vm.SourceTextModule(source,{context,identifier:file});cache.set(file,mod);await mod.link(async(spec,parent)=>{if(spec==='@/utils/request'){const adapter={};for(const method of ['get','post','put','delete'])adapter[method]=async o=>(await send({...o,method})).data;return new vm.SyntheticModule(['request'],function(){this.setExport('request',adapter);},{context});}let full=path.resolve(path.dirname(parent.identifier),spec);if(!path.extname(full))full+='.js';return module(full);});return mod;}
 const mod=await module(path.join(root,relative));await mod.evaluate();return {api:mod.namespace,count:()=>requests};
}
(async()=>{const results=[];
 for(const [name,file,id,type,fn,args] of [
 ['consumer','jzo2o-front/jzo2o-consumer/pages/api/order.js',9911001,1,'getOrderList',[{pageNo:1,pageSize:5}]],
 ['worker','jzo2o-front/jzo2o-provider-personal/pages/api/order.js',9922001,2,'getOrder',[]],
 ['agency','jzo2o-front/jzo2o-provider-agency/src/api/service.ts',9923000,3,'serviceOrderList',[{pageNo:1,pageSize:5}]],
 ['operation','jzo2o-front/jzo2o-yunying/src/api/order.ts',1,4,'getOrderList',[{pageNo:1,pageSize:5}]]
 ]){const client=await load(file,id,type);const response=await client.api[fn](...args);const value=name==='consumer'?response.data:response;if(value.code!==200||!Array.isArray(value.data.list))throw Error(name+' response shape');
 if(name==='worker'){const second=await client.api.getOrder(undefined,2);if(second.data.pageNo!==2||second.data.list.some(row=>value.data.list.some(first=>first.id===row.id)))throw Error('worker pagination repeated first page');}
 results.push({client:name,actual_api_module:true,live_gateway:true,requests:client.count(),passed:true});console.log(name,'PASS');}
 const operations=await load('jzo2o-front/jzo2o-yunying/src/api/detail.ts',1,4);const stats=await operations.api.getDashBoardData({});if(!Array.isArray(stats.data.ordersTrend))throw Error('missing trend');
 const result={cases:results,dashboard_statistics:true,scope:'Real API module/gateway integration; no browser interaction asserted.',generated_at:new Date().toISOString()};fs.writeFileSync(path.join(root,'.runtime/client-contract-results.json'),JSON.stringify(result,null,2));
})().catch(e=>{console.error(e.stack||e);process.exit(1);});

