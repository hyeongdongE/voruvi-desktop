// Shared, deterministic file-task descriptions and request planning. No IO or AI.
(function(root){
 'use strict';
 const fail=message=>Object.assign(new Error(message),{code:'FILE_WORK_REJECTED',status:400});
function plan(text,files){
 if(typeof text!=='string'||!text.trim()||text.length>2000)throw fail('요청을 2,000자 이내로 입력해 주세요.');
 if(!files.length||files.some(f=>!['pdf','png','text'].includes(f.kind)))throw fail('현재 PDF, PNG, UTF-8 텍스트만 지원해요. DOCX·압축·OCR는 아직 연결하지 않았어요.');
 const t=text.toLowerCase();
 if(/하지\s*마|하지\s*말|않|말고|지\s*마|안\s*합|금지|don.t|\bnot\b|\?|？|삭제|압축|요약|번역|회전|거꾸로|역순|가로|여백|흑백|먼저|앞에|뒤에|중복|remove|compress|summari|reverse|landscape|duplicate/.test(t))throw fail('한 가지 지원 작업을 명확하게 요청해 주세요. 순서는 첨부 목록에서 바꿀 수 있어요.');
 // A bounded local grammar, not a model: reject any unrecognized instruction
 // rather than silently ignoring a second action, ordering or content change.
 const remaining=t.replace(/선택한|첨부한|첨부된|순서대로|차례대로|텍스트|이미지|사진|파일|공백|빈\s*줄|줄바꿈|페이지|쪽|병합|추출|정리|변환|합쳐|합치기|합치|뽑아|뽑기|만들어|만들|바꿔|해주세요|해\s*주세요|해\s*줘|해줘|줘|하나로|하나의|모든|여러|두|이것|이\s*파일|이|개|들|만|을|를|과|와|로|의|도|좀|부탁해|pdfs?|png|texts?|files?|images?|pages?|merge|combine|extract|convert|clean|whitespace|please|these|this|the|selected|attached|into|one|together|to|[\d\s,\-!.]/g,'');
 if(remaining)throw fail('지원 범위를 벗어난 조건이 있어요. 한 가지 작업을 명확하게 적어 주세요. 예: PDF를 합쳐줘');
 let extract=/추출|뽑|extract/.test(t),merge=/합[치쳐쳐서]|병합|하나로|merge|combine/.test(t),image=/pdf/.test(t)&&/변환|만들|바꿔|convert/.test(t),clean=/정리|공백|빈\s*줄|clean|whitespace/.test(t);
 if(files.every(f=>f.kind==='pdf')&&merge&&!/변환|바꿔|convert/.test(t))image=false;
 if(files.every(f=>f.kind==='png')&&image&&!extract&&!clean)merge=false;
 if([extract,merge,image,clean].filter(Boolean).length!==1)throw fail('현재는 한 가지 파일 작업씩 지원해요.');
 if(extract&&files.length===1&&files[0].kind==='pdf'){const match=t.match(/(?:^|\s)(\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*)\s*(?:페이지|쪽|pages?)/);if(!match)throw fail('추출할 범위를 명확하게 적어 주세요. 예: 1-3페이지 추출해줘');return {tool:'extract',ranges:[match[1].replace(/\s/g,'')],label:'PDF 페이지 추출',extension:'pdf'};}
 if(merge&&files.length>=2&&files.every(f=>f.kind==='pdf'))return {tool:'merge',label:'PDF 합치기',extension:'pdf'};
 if(image&&files.every(f=>f.kind==='png'))return {tool:'images',label:'PNG를 PDF로 변환',extension:'pdf'};
 if(clean&&files.length===1&&files[0].kind==='text')return {tool:'text',label:'텍스트 공백·빈 줄 정리',extension:'txt'};
 throw fail('지원하는 요청인지 확인해 주세요. 예: PDF 합쳐줘 / 1-2페이지 추출해줘 / PNG를 PDF로 변환해줘 / 텍스트 공백 정리해줘');
}

 const tasks=Object.freeze([
  {id:'merge',label:'PDF 합치기',example:'PDF를 합쳐줘',help:'PDF 2개 이상을 첨부한 순서로 합쳐요.',kind:'pdf',min:2,max:20},
  {id:'extract',label:'PDF 페이지 추출',example:'1페이지 추출해줘',help:'PDF 1개에서 필요한 페이지를 골라요.',kind:'pdf',min:1,max:1},
  {id:'images',label:'PNG를 PDF로',example:'PNG를 PDF로 변환해줘',help:'PNG 이미지를 A4 세로 PDF로 만들어요.',kind:'png',min:1,max:20},
  {id:'text',label:'텍스트 공백 정리',example:'텍스트 공백 정리해줘',help:'UTF-8 텍스트 1개의 줄 끝 공백과 빈 줄을 정리해요.',kind:'text',min:1,max:1}
 ].map(Object.freeze));
 function choices(files=[]){
  return tasks.map(task=>{const enabled=files.length===0||(files.length>=task.min&&files.length<=task.max&&files.every(f=>f.kind===task.kind));return {...task,enabled,reason:enabled?'':task.help};});
 }
 function preview(text,files=[]){
  if(!files.length)return {ready:false,message:'파일을 선택하면 처리할 내용을 확인할 수 있어요.'};
  if(typeof text!=='string'||!text.trim())return {ready:false,message:'아래 작업 예시를 고르거나 원하는 작업을 적어 주세요.'};
  try{const p=plan(text,files);let summary;
   if(p.tool==='merge')summary=`PDF ${files.length}개를 첨부한 순서대로 합쳐 새 PDF 1개를 만들어요.`;
   if(p.tool==='extract')summary=`${p.ranges[0]}페이지를 추출해 새 PDF 1개를 만들어요.`;
   if(p.tool==='images')summary=`PNG ${files.length}개를 첨부한 순서대로 A4 세로 PDF 1개로 만들어요.`;
   if(p.tool==='text')summary='텍스트의 줄바꿈, 줄 끝 공백과 연속 빈 줄을 정리해 새 TXT 파일을 만들어요.';
   return {...p,ready:true,summary};
  }catch(error){return {ready:false,message:error.message};}
 }
 const api=Object.freeze({tasks,choices,preview,plan});
 if(typeof module==='object'&&module.exports)module.exports=api;else root.SupervisorFileTools=api;
})(globalThis);
