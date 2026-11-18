// Window-level shell metadata. Keep the installed app/data identity unchanged.
const APP_ID='local.ai-supervisor.desktop';
function quote(value){return '"'+value.replace(/(\\*)"/g,'$1$1\\"').replace(/(\\+)$/,'$1$1')+'"';}
function apply(window,{platform,iconPath,argv,isPackaged=false}){if(platform!=='win32')return;window.setAppDetails({appId:APP_ID,appIconPath:isPackaged?argv[0]:iconPath,appIconIndex:0,relaunchDisplayName:'Voruvi',relaunchCommand:argv.map(quote).join(' ')});}
module.exports={APP_ID,apply};
