(function(root,factory){"use strict";const api=factory();if(typeof module!=="undefined"&&module.exports)module.exports=api;root.AIOffice2DLocalization=api})(typeof globalThis!=="undefined"?globalThis:this,function(){"use strict";
const DEFAULT_LOCALE="ko-KR";
const MESSAGES=Object.freeze({
 "ko-KR":Object.freeze({
  "scene.loading":"2D AI 오피스를 불러오는 중…",
  "scene.status":"2D AI 오피스 · 직원 {actors}명 · 실제 작업 중 {working}명",
  "scene.aria":"2D AI 오피스. 탭하여 선택하고 드래그와 핀치로 이동합니다.",
  "status.available":"대기 중","status.working":"작업 중","status.ready":"작업 대기",
  "status.running":"엔지니어링","status.verifying":"테스트 랩","status.reviewing":"리뷰 룸",
  "status.blocked":"차단 · 복구","status.approval":"사람 승인","department.product_analysis":"제품·분석","department.design":"디자인","department.engineering":"엔지니어링","department.quality_security":"품질·보안","department.operations_documentation":"운영·문서",
  "detail.task":"업무 #{id}","review.fixture":"검토용 canonical fixture · 실제 회사 상태 아님"
 }),
 "en-US":Object.freeze({"status.available":"Available","status.working":"Working","department.product_analysis":"Product & Analysis","department.design":"Design","department.engineering":"Engineering","department.quality_security":"Quality & Security","department.operations_documentation":"Operations & Documentation"})
});
function translate(key,values={},locale=DEFAULT_LOCALE){const table=MESSAGES[locale]||MESSAGES[DEFAULT_LOCALE],fallback=MESSAGES[DEFAULT_LOCALE];let text=table[key]||fallback[key]||key;for(const [name,value] of Object.entries(values))text=text.replaceAll(`{${name}}`,String(value));return text}
return{DEFAULT_LOCALE,MESSAGES,translate};
});
