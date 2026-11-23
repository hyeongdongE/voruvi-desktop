const fs=require('node:fs'),path=require('node:path');
function testPython({env=process.env,platform=process.platform,repo=path.resolve(__dirname,'../../..'),exists=fs.existsSync}={}){if(env.TEST_PYTHON)return env.TEST_PYTHON;const candidate=path.join(repo,platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');return exists(candidate)?candidate:platform==='win32'?'python':'python3';}
module.exports={testPython};
