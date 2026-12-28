'use strict';
const byId = id => document.getElementById(id);
const reasons = {
  HEADER:'거래처, 주문번호, 주문행, 금액 네 개의 열 이름을 확인하세요.',
  FORMAT:'CSV 형식 또는 열 개수를 확인하세요.',
  EMPTY:'제목 아래에 데이터가 필요합니다.',
  KEY:'거래처, 주문번호, 주문행의 빈 값이나 앞뒤 공백을 확인하세요.',
  AMOUNT:'금액은 쉼표와 통화 기호 없이 정수 12자리, 소수 2자리 이내로 입력하세요.',
  LIMIT:'최대 8개 파일, 합계 1.5 MiB, 5,000행까지 선택할 수 있습니다.',
  CHANGED:'파일이 변경됐습니다. 다시 선택하세요.',
  ENCODING:'UTF-8 또는 CP949로 저장한 CSV를 선택하세요.',
  ENGINE:'검사 엔진을 실행하지 못했습니다. 배포 폴더 전체를 확인하세요.'
};
function node(parent,tag,text,style) {
  const el=document.createElement(tag);
  el.textContent=text;
  if(style)el.className=style;
  parent.append(el);
  return el;
}
function render(data) {
  const panel=byId('report');
  panel.replaceChildren();
  document.body.dataset.state=data.state;
  const heading=node(panel,'div','','heading');
  const blocked=data.state==='BLOCKED';
  node(heading,'h2',blocked?'검사를 완료하지 못했습니다':data.names.length+'개 파일 · '+data.rows+'행');
  node(heading,'span',{REVIEW:'중복 후보 '+data.held+'행',READY:'중복 없음',BLOCKED:'입력 확인'}[data.state],'status');
  if(blocked){
    const pos=data.file ? data.names[data.file-1]+(data.row?' · '+data.row+'번째 레코드':'')+'  ' : '';
    node(panel,'p',pos+(reasons[data.reason]||'파일을 열 수 없습니다. 파일을 다시 선택하세요.'),'notice');
    return;
  }
  const metrics=node(panel,'div','','metrics');
  for(const [name,amount] of [['전체 금액',data.total],['중복 제외 후보',data.candidate],['검토 보류',data.pending]]){
    const cell=node(metrics,'div','','metric');
    node(cell,'p',name);
    const [whole,fraction]=amount.split('.');
    node(cell,'strong',BigInt(whole).toLocaleString('ko-KR').replace(/^0$/,whole==='-0'?'-0':'0')+'.'+fraction);
  }
  node(panel,'p',data.held ? '거래처·주문번호·주문행이 같은 행을 모두 보류했습니다. 원본에서 확인하세요.'+
    (data.held>10?' 처음 10건만 표시합니다.':'') : '거래처·주문번호·주문행 기준으로 중복이 없습니다.','notice');
  data.names.forEach((name,i)=>{
    const row=node(panel,'div','','source');
    node(row,'span',name);
    const hits=data.examples.filter(x=>x.file===i+1).map(x=>x.row);
    node(row,'span',hits.length?'검토할 레코드 '+hits.join(', '):data.held>10?'':'중복 없음');
  });
}
for (const action of ['example','pick']) byId(action).onclick=async()=>{
  const controls=document.querySelectorAll('button');
  controls.forEach(b=>b.disabled=true);
  try {const data=await window.sales[action]();if(data)render(data);}
  catch {render({state:'BLOCKED',reason:'ENGINE'});}
  finally {controls.forEach(b=>b.disabled=false);}
};
