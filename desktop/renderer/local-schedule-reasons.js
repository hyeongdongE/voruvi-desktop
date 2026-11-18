(function(root){
 const rows={
  NONE:['',''],PAUSED_BY_USER:['직접 멈춘 예약이에요.','같은 조건으로 재개하면 다음 예약부터 실행해요.'],
  RESTART_REVIEW:['앱 종료 전 작업의 완료 여부를 확인해야 해요.','이전 작업 기록을 확인한 뒤 재개해 주세요.'],
  EXPIRED:['예약 기간이 끝났어요.','현재 자료와 권한으로 새 예약을 준비해 주세요.'],
  TIME_ZONE_CHANGED:['컴퓨터의 시간대가 바뀌었어요.','원하는 현지 시각으로 새 예약을 준비해 주세요.'],
  EXPIRED_OR_ZONE_CHANGED:['예약 기간 또는 시간대가 달라졌어요.','현재 자료와 권한으로 새 예약을 준비해 주세요.'],
  MISSED_SLOT_SKIPPED:['예약 시각이 지나 이번 실행은 건너뛰었어요.','앱을 켜 두면 다음 예약 시각에 실행해요.'],
  MISSED_OR_BUSY_SLOT_SKIPPED:['놓쳤거나 다른 작업 중이던 예약은 건너뛰었어요.','다음 예약 시각을 확인해 주세요.'],
  WORKSPACE_BUSY:['다른 작업이 진행 중이라 이번 예약을 건너뛰었어요.','다음 예약 시각을 확인해 주세요.'],
  PERMISSION_CHANGED:['프로젝트 실행 권한이 달라졌어요.','프로젝트 설정을 확인하고 새 예약을 준비해 주세요.'],
  FILES_OR_RULES_CHANGED:['자료 또는 작업 규칙이 달라졌어요.','현재 자료와 검사 방법을 확인하고 새 예약을 준비해 주세요.'],
  INPUT_CHANGED:['선택한 자료의 구조나 파일이 달라졌어요.','파일과 열 구성을 확인하고 새 예약을 준비해 주세요.'],
  PREVIOUS_PROCESS_RUNNING:['이전 AI 작업이 아직 종료되지 않았어요.','작업 기록에서 종료 상태를 확인해 주세요.'],
  HISTORY_CAPACITY:['작업 기록 보관 한도에 가까워 예약을 멈췄어요.','기존 기록을 보존한 상태로 저장 공간을 확인해 주세요.'],
  CHECK_FAILED:['실행 결과가 검사를 통과하지 못했어요.','작업 보기에서 실패한 검사와 변경 내용을 확인해 주세요.'],
  EXECUTION_FAILED:['AI 작업이 완료되지 않았어요.','작업 보기에서 실패 또는 중단 이유를 확인해 주세요.'],
  RESULT_REVIEW:['완료를 확정할 검사 근거가 부족해요.','작업 보기에서 검사 상태를 확인해 주세요.'],
  BINDING_REVIEW:['예약과 작업 기록의 연결을 확인해야 해요.','기존 기록을 확인하기 전에는 재실행하지 않아요.'],
  NEEDS_INPUT:['실행 전에 추가 정보가 필요해요.','작업 보기를 열어 필요한 정보를 확인해 주세요.'],
  INPUT_OR_EXECUTION_REVIEW:['자료나 이전 실행을 확인해야 해요.','기존 기록을 확인한 뒤 예약을 다시 준비해 주세요.'],
  RUN_LIMIT_REACHED:['설정한 실행 횟수를 모두 사용했어요.','계속하려면 새 예약을 준비해 주세요.'],
  RESTORED_PAUSED:['보관한 예약을 멈춘 상태로 복원했어요.','현재 자료와 권한을 확인한 뒤 재개해 주세요.'],
  ARCHIVED:['예약을 보관했어요. 실행 이력은 유지돼요.','복원해도 자동으로 실행되지 않아요.']
 };
 function info(record){const code=record.reasonCode||record.reason,copy=Object.hasOwn(rows,code)?rows[code]:record.state==='ATTENTION'?rows.INPUT_OR_EXECUTION_REVIEW:rows.NONE,I=root.SupervisorI18n||{text:v=>v};return {message:I.text(copy[0]),next:I.text(copy[1])};}
 const value=Object.freeze({codes:Object.freeze(Object.keys(rows)),info});if(typeof module==='object'&&module.exports)module.exports=value;else root.SupervisorScheduleReasons=value;
})(globalThis);
