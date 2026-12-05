// Presentation only: no persistence, backend calls, paths, credentials or policy.
const english=Object.freeze({
 '문서 및 데이터':'Documents and data',
 'Voruvi — 로컬 개발':'Voruvi — Local development','프로젝트 폴더 선택':'Select project folder','참고 자료 선택':'Select reference files','UTF-8 참고 자료':'UTF-8 reference files','Raw 출처 기록 내보내기':'Export raw source records','출처 기록 JSON':'Source records JSON','도구에서 처리할 CSV 선택':'Select CSV files for this tool','CSV 자료':'CSV files','새 CSV 결과 저장':'Save a new CSV result','CSV 결과':'CSV result','로컬에서 처리할 파일 선택 · 외부 전송 없음':'Choose local files · no external transfer','파일 도구 지원 형식':'Supported file types','새 결과 파일 저장 · 기존 파일 보존':'Save a new result · preserve existing files','문제 신고 요약을 새 파일로 저장 · 기존 파일 보존':'Export support summary · preserve existing files','전체 로컬 기록 내보내기 · 프롬프트와 대화 포함':'Export all local records · includes prompts and conversations','작업 성과 요약 내보내기 · 코드와 대화 제외':'Export work summary · excludes code and conversations','Voruvi — 백그라운드 실행':'Voruvi — running in background','Voruvi 열기':'Open Voruvi','작업을 중단하고 종료':'Stop work and quit','실행 종료 확인 필요':'Check shutdown status','AI 프로세스 종료를 확인하지 못했습니다. 앱을 열어 두고 실행 상태를 확인해 주세요.':'Unable to confirm the AI process stopped. Keep the app open and check its status.'
});
class NativeLanguage{
 constructor(changed=()=>{}){this.language='en';this.changed=changed;}
 set(value){if(!['en','ko'].includes(value))throw new TypeError('Unsupported interface language');this.language=value;this.changed();return {language:value};}
 text(value){return this.language==='ko'?value:(english[value]??value);}
}
module.exports={NativeLanguage};
