// One run, loopback only. No credentials, file access, shell execution or remote listener.
const http=require('node:http'),{randomBytes,timingSafeEqual}=require('node:crypto');
async function createBridge({permission,coordinate,active=()=>true}){
 // Resolve from the packaged Electron worker's CommonJS loader, including app.asar.
 const {McpServer}=require('@modelcontextprotocol/sdk/server/mcp.js');
 const {StreamableHTTPServerTransport}=require('@modelcontextprotocol/sdk/server/streamableHttp.js');
 const {z}=require('zod');
 const token=randomBytes(32).toString('hex'),seen=new Set(),connections=new Set(),controllers=new Set();let closed=false,inflight=0;
 const server=http.createServer(async(req,res)=>{
  const deny=status=>{req.resume();res.writeHead(status);res.end();};
  if(closed||req.url!=='/mcp'||req.method!=='POST')return deny(405);
  const authorization=Buffer.from(req.headers.authorization||''),expected=Buffer.from('Bearer '+token);
  if(authorization.length!==expected.length||!timingSafeEqual(authorization,expected)||req.headers.origin)return deny(403);
  if(!String(req.headers['content-type']).startsWith('application/json'))return deny(415);
  if(inflight>=8)return deny(429);
  inflight++;const controller=new AbortController();controllers.add(controller);res.once('close',()=>controller.abort());let mcp,transport;
  try{
   let bytes=0,body='';req.setEncoding('utf8');
   for await(const chunk of req){bytes+=Buffer.byteLength(chunk);if(bytes>1024*1024){res.writeHead(413);res.end();return;}body+=chunk;}
   let message;try{message=JSON.parse(body);}catch{return deny(400);}
   if(!message||typeof message!=='object'||Array.isArray(message))return deny(400);
   if(message.method==='tools/call'){
    if(!active()||controller.signal.aborted)return deny(409);
    const id=JSON.stringify(message.id);if(!['string','number'].includes(typeof message.id)||seen.has(id)||seen.size>=4096)return deny(409);seen.add(id);
   }
   mcp=new McpServer({name:'voruvi-local-host',version:'1.0.0'});
   mcp.registerTool('permission',{description:'Answer an official Claude Code permission prompt through the current Voruvi user approval. This tool does not execute anything.',inputSchema:{tool_name:z.string().min(1).max(200),input:z.record(z.string(),z.unknown())}},async(input,extra)=>{
    if(!active()||controller.signal.aborted||extra.signal.aborted)return {content:[{type:'text',text:JSON.stringify({behavior:'deny',message:'This execution has ended.'})}]};
    // Interaction-required tools cannot be approved by a CLI MCP permission host.
    const value=input.tool_name==='AskUserQuestion'?{behavior:'deny',message:'Ask the user in the conversation instead; this CLI permission host cannot answer interactive dialogs.'}:await permission(input,controller.signal);
    return {content:[{type:'text',text:JSON.stringify(active()&&!controller.signal.aborted?value:{behavior:'deny',message:'This execution has ended.'})}]};
   });
   if(coordinate)mcp.registerTool('coordinate',{description:require('./local-team-tools.cjs').description,inputSchema:{op:z.enum(['context','ask','inbox','reply']),to:z.string().max(100).optional(),message:z.string().max(4000).optional(),questionId:z.string().max(100).optional()}},async input=>{
    const value=active()&&!controller.signal.aborted?await coordinate(input):{error:'This execution has ended.'};return {content:[{type:'text',text:JSON.stringify(value)}],...(value.error?{isError:true}:{})};
   });
   transport=new StreamableHTTPServerTransport({sessionIdGenerator:undefined,enableJsonResponse:true});await mcp.connect(transport);await transport.handleRequest(req,res,message);
   if(!res.writableEnded)await new Promise(resolve=>{if(res.destroyed)return resolve();res.once('close',resolve);res.once('finish',resolve);});
  }catch{if(!res.headersSent)res.writeHead(400);res.end();}
  finally{inflight--;controllers.delete(controller);await transport?.close().catch(()=>{});await mcp?.close().catch(()=>{});}
 });
 server.on('connection',socket=>{connections.add(socket);socket.once('close',()=>connections.delete(socket));});
 server.headersTimeout=5000;server.requestTimeout=30000;server.maxConnections=32;
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
 return {config:{type:'http',url:`http://127.0.0.1:${server.address().port}/mcp`,headers:{Authorization:'Bearer '+token},timeout:600000},
  close:async()=>{if(closed)return;closed=true;for(const c of controllers)c.abort();const done=new Promise(resolve=>server.close(resolve));for(const socket of connections)socket.destroy();await done;}};
}
module.exports={createBridge};
