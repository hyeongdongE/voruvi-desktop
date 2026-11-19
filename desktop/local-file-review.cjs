const path=require('node:path');
const {BoundaryError}=require('./security.cjs');
function reviewPath(file){
 if(typeof file!=='string'||!file||file.length>4096||path.isAbsolute(file)||/[\x00-\x1f:]/.test(file)||file.replaceAll('\\','/').split('/').some(p=>!p||p==='.'||p==='..'||p.toLowerCase()==='.git'))throw new BoundaryError('현재 작업 공간의 변경 파일을 선택해 주세요.');
 return file;
}
module.exports={reviewPath};
