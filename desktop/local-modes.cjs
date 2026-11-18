// Task intent only. These profiles never grant permissions or declare verification PASS.
const profiles={
 AUTO:{label:'자동',instructions:'Use the existing assigned role and explicit user requirements. Report uncertainty rather than inventing requirements.',criteria:['사용자 요구사항과 산출물 대응','실제 검증 근거와 미해결 항목']},
 PLANNING:{label:'기획',instructions:'Analyze requirements, alternatives and decisions. Produce an actionable plan and identify missing or conflicting requirements. Cite available evidence. Do not implement the proposed product changes unless the user separately requests them. External research still requires normal permission.',criteria:['요구사항·모순·누락 확인','근거와 실행 가능한 계획']},
 DEVELOPMENT:{label:'개발',instructions:'Implement only your assigned code scope. Connect dependent components and run relevant public tests and regression checks. Report actual files, test exit results and unresolved defects. Independent Verification remains the host responsibility; your completion claim is not PASS.',criteria:['실제 파일과 요구사항 대응','테스트·회귀·독립 검증 Evidence']},
 DOCUMENTATION:{label:'문서',instructions:'Produce the requested documentation artifact in the approved workspace. Ground it in actual project facts and available sources. Distinguish user decisions, proposals and verified implementation. Do not change product code or claim untested features are verified.',criteria:['요청 형식의 실제 문서 산출물','프로젝트 사실·출처·누락 확인']}
};
function mode(value='AUTO'){if(!Object.hasOwn(profiles,value))throw Error('지원하지 않는 작업 Mode입니다.');return value;}
function prompt(text,value){mode(value);return value==='AUTO'?text:`[TASK_MODE ${value}]\n${profiles[value].instructions}\nCompletion guidance (not independent PASS): ${profiles[value].criteria.join('; ')}\n\n${text}`;}
module.exports={profiles,mode,prompt};
