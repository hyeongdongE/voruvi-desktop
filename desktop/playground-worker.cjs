const pdf=require('./playground/pdf-tools.cjs'),{PDFDocument}=require('./playground/pdf-lib.cjs'),{cleanText}=require('./playground/text-tools.cjs');
process.once('message',async({tool,inputs,ranges})=>{try{let bytes,pageCount=null;
 if(tool==='merge'){const r=await pdf.mergePdfs(inputs.map(x=>new Uint8Array(x.bytes)),{maxPages:200});bytes=r.bytes;pageCount=r.pageCount;}
 else if(tool==='extract'){const info=await pdf.inspectPdfPages(new Uint8Array(inputs[0].bytes));if(info.length>200)throw Error('PDF 200페이지 한도를 넘었습니다.');const indices=pdf.parsePageRanges(ranges[0],info.length);[bytes]=await pdf.splitPdfByRanges(new Uint8Array(inputs[0].bytes),ranges);pageCount=indices.length;}
 else if(tool==='images'){for(const x of inputs){const b=Buffer.from(x.bytes);if(b.length<24||b.readUInt32BE(16)*b.readUInt32BE(20)>12000000)throw Error('PNG 이미지 1,200만 픽셀 한도를 확인해 주세요.');}const r=await pdf.createPdfFromImages(inputs.map(x=>({bytes:new Uint8Array(x.bytes),mimeType:'image/png'})),{pageSize:'a4',orientation:'portrait',marginPoints:24});bytes=r.bytes;pageCount=r.pageCount;}
 else if(tool==='text'){const value=new TextDecoder('utf-8',{fatal:true}).decode(inputs[0].bytes);if(value.includes('\0'))throw Error('UTF-8 텍스트 파일을 선택해 주세요.');bytes=Buffer.from(cleanText(value,{normalizeLineEndings:true,trimTrailingWhitespace:true,collapseBlankLines:true,removeDuplicateLines:false}),'utf8');}
 else throw Error('지원하지 않는 파일 작업입니다.');
 const checks=[{label:tool==='text'?'UTF-8 결과 재열기':'PDF 결과 재열기',passed:true}];
 if(tool==='text')new TextDecoder('utf-8',{fatal:true}).decode(bytes);else{const reopened=await PDFDocument.load(bytes,{updateMetadata:false});if(reopened.getPageCount()!==pageCount||pageCount<1||pageCount>200)throw Error('결과 페이지 수 검사가 실패했습니다.');checks.push({label:`결과 ${pageCount}페이지 확인`,passed:true});}
 process.send({ok:true,bytes:Buffer.from(bytes),pageCount,checks},()=>process.exit(0));
 }catch(error){process.send({ok:false,message:error.message},()=>process.exit(0));}});
