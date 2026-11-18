// Only known data actions; no paths, code, URLs, Provider or billing authority.
const fields={
 'import.pick':[],'import.sheet':['sheet'],'import.create':['token','title','opId','types','layout'],
 'tool.list':[],'tool.get':['toolId'],'tool.query':['toolId','search','viewId','condition','sort','deleted','offset'],
 'row.write':['toolId','rowId','values','epoch','opId'],'row.delete':['toolId','rowId','deleted','epoch','opId'],
 'change.preview':['toolId','request','operations','revision','epoch'],'change.apply':['toolId','token','opId'],
 'tool.history':['toolId'],'tool.restore':['toolId','target','revision','epoch','opId'],'tool.save':['toolId'],
};
function validateData(payload){
 let bytes=0,nodes=0;
 const charge=n=>{bytes+=n;if(bytes>256000)throw Error('입력이 너무 큽니다.');};
 const string=value=>{
  if(value.length>256000)throw Error('입력이 너무 큽니다.');charge(2);
  for(let i=0;i<value.length;i++){
   const c=value.charCodeAt(i);
   if(c<32)charge(6);else if(c===34||c===92)charge(2);else if(c<128)charge(1);else if(c<2048)charge(2);
   else if(c>=0xd800&&c<=0xdbff&&i+1<value.length&&value.charCodeAt(i+1)>=0xdc00&&value.charCodeAt(i+1)<=0xdfff){charge(4);i++;}
   else if(c>=0xd800&&c<=0xdfff)charge(6);else charge(3);
  }
 };
 const valid=(value,depth=0)=>{
  if(depth>16||++nodes>4096)throw Error('입력 구조가 너무 큽니다.');
  if(value===null||typeof value==='boolean'){charge(5);return;}if(typeof value==='string'){string(value);return;}
  if(typeof value==='number'&&Number.isFinite(value)){charge(32);return;}
  if(!value||typeof value!=='object'||(!Array.isArray(value)&&Object.getPrototypeOf(value)!==Object.prototype))throw Error('저장할 수 없는 입력 값입니다.');
  charge(2);
  if(Array.isArray(value)){
   if(value.length>64)throw Error('한 번에 바꿀 항목이 너무 많습니다.');
   for(let i=0;i<value.length;i++){charge(1);valid(Object.hasOwn(value,i)?value[i]:null,depth+1);}
  }else{
   let count=0;for(const key in value){if(!Object.hasOwn(value,key))continue;if(++count>64)throw Error('한 번에 입력할 항목이 너무 많습니다.');charge(2);string(key);valid(value[key],depth+1);}
  }
 };
 valid(payload);
 return payload;
}
function validatePersonalAction(action,payload){
 if(typeof action!=='string'||!Object.hasOwn(fields,action)||!payload||typeof payload!=='object'||Array.isArray(payload))throw Error('지원하지 않는 요청입니다.');
 for(const key in payload)if(Object.hasOwn(payload,key)&&!fields[action].includes(key))throw Error('지원하지 않는 요청입니다.');
 return validateData(payload);
}
module.exports={validatePersonalAction,validateData};
